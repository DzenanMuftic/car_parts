"""
Scraper for silux.hr car parts using Playwright (async).

Flow:
  1. Navigate to silux.hr homepage.
  2. Select brand / model / year-range from the car-picker dropdowns.
  3. Click "U redu" → "Pretraži" → type part name → Enter.
  4. If a category list appears, click each category (up to 3)
     and collect products; otherwise collect products from the current page.
  5. Extract: name, price (EUR), availability, image URL, product URL.
  6. Apply 20% margin to the raw price.
"""

import json
import re
import logging
import asyncio
import subprocess
from typing import Optional

from playwright.async_api import (
    async_playwright,
    Page,
    TimeoutError as PWTimeout,
)

logger = logging.getLogger(__name__)

BASE_URL     = "https://www.silux.hr"
MARGIN       = 0.20        # 20 %
NAV_TIMEOUT  = 30_000      # ms – page navigations
WAIT_TIMEOUT = 10_000      # ms – element interactions

# --------------------------------------------------------------------------- #
#  Public entry point (async – called from agent.py with await)               #
# --------------------------------------------------------------------------- #

# JS that reads all items from the suggestion dropdown
_JS_SUGGESTIONS = """
() => {
    const SKIP = new Set(['kategorije', 'proizvodi', 'brands', 'sve kategorije', '']);
    const SELS = [
        '.autocomplete-suggestions li',
        '.ui-autocomplete li',
        '[class*="suggest"] li',
        '[class*="autocomplete"] li',
        '[class*="dropdown"] li',
        'ul.suggestions li',
    ];
    for (const sel of SELS) {
        const els = [...document.querySelectorAll(sel)];
        if (els.length > 0) {
            const names = [];
            const seen = new Set();
            els.forEach(el => {
                const t = el.innerText.trim();
                if (t && !SKIP.has(t.toLowerCase()) && !seen.has(t)) {
                    seen.add(t);
                    names.push(t);
                }
            });
            if (names.length > 0) return names;
        }
    }
    return [];
}
"""

_JS_CATEGORIES = """
() => {
    const seen = new Set();
    const results = [];
    const links = [...document.querySelectorAll('a[href*="/proizvodi/"]')];
    for (const a of links) {
        try {
            const u = new URL(a.href);
            const parts = u.pathname.split('/').filter(Boolean);
            // Need at least /proizvodi/something (2+ path parts)
            if (parts.length < 2) continue;
            const name = a.textContent.trim();
            if (!name || name.length < 2 || seen.has(name.toLowerCase())) continue;
            // Skip generic labels
            if (['pokaži sve', 'sve', 'show all', 'all'].includes(name.toLowerCase())) continue;
            seen.add(name.toLowerCase());
            const slug = parts.slice(1).join('/');  // everything after /proizvodi/
            results.push({ name, url: u.pathname, slug });
        } catch(e) {}
    }
    return results;
}
"""


async def get_vehicle_categories(
    brand: str,
    model: str,
    year_range: str,
    silux_id: Optional[int] = None,
) -> list[dict]:
    """Return the list of part categories silux.hr offers for this vehicle.

    Each dict has: name (str), url (str like /proizvodi/rasvjeta/farovi), slug (str).
    """
    try:
        return await _fetch_categories_playwright(brand, model, year_range, silux_id)
    except Exception:
        logger.exception("Failed to fetch vehicle categories")
        return []


async def _fetch_categories_playwright(
    brand: str, model: str, year_range: str, silux_id: Optional[int],
) -> list[dict]:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        ctx = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
        )
        page = await ctx.new_page()
        try:
            if silux_id:
                url = f"{BASE_URL}/proizvodi?car={silux_id}"
                logger.info("🌐 [Headless] Fetching categories via: %s", url)
                await page.goto(url, timeout=NAV_TIMEOUT)
                await page.wait_for_load_state("networkidle", timeout=NAV_TIMEOUT)
            else:
                await page.goto(BASE_URL, timeout=NAV_TIMEOUT)
                combos = page.get_by_role("combobox")
                await combos.nth(1).select_option(brand, timeout=WAIT_TIMEOUT)
                await page.wait_for_timeout(500)
                await combos.nth(2).select_option(model, timeout=WAIT_TIMEOUT)
                await page.wait_for_timeout(500)
                if year_range:
                    await combos.nth(3).select_option(year_range, timeout=WAIT_TIMEOUT)
                await page.get_by_role("button", name="U redu").click(timeout=WAIT_TIMEOUT)
                await page.wait_for_load_state("networkidle", timeout=NAV_TIMEOUT)

            categories = await page.evaluate(_JS_CATEGORIES)
            logger.info("🌐 [Headless] Found %d categories", len(categories))
            return categories
        except PWTimeout:
            logger.warning("🌐 [Headless] Timeout while fetching categories")
            return []
        finally:
            await browser.close()


async def search_parts(
    brand: str,
    model: str,
    year_range: str,
    part_name: str,
    silux_id: Optional[int] = None,
    category_url: Optional[str] = None,
) -> str:
    """Return JSON string with search results (price already includes 20% margin)."""
    try:
        parts = await _playwright_search(brand, model, year_range, part_name, silux_id=silux_id, category_url=category_url)
    except Exception as exc:
        logger.exception("silux.hr Playwright search failed")
        return _error_json(part_name, str(exc))

    for p in parts:
        raw = p.get("price")
        if raw:
            p["original_price"]    = raw
            p["price_with_margin"] = round(raw * (1 + MARGIN), 2)
            p["margin_percent"]    = 20
        else:
            p["original_price"]    = None
            p["price_with_margin"] = None
            p["margin_percent"]    = 20

    return json.dumps(
        {
            "success":       True,
            "query":         f"{part_name} – {brand} {model} {year_range}".strip(" –"),
            "search_url":    BASE_URL,
            "results_count": len(parts),
            "parts":         parts[:12],
        },
        ensure_ascii=False,
    )


# --------------------------------------------------------------------------- #
#  Playwright driver                                                           #
# --------------------------------------------------------------------------- #

async def _playwright_search(
    brand: str, model: str, year_range: str, part_name: str,
    silux_id: Optional[int] = None, category_url: Optional[str] = None,
) -> list[dict]:
    async with async_playwright() as pw:
        logger.info("🌐 [Chrome] Launching Chromium (headed – visible window)…")
        browser = await pw.chromium.launch(headless=False, slow_mo=400)
        ctx = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
        )
        page = await ctx.new_page()
        logger.info("🌐 [Chrome] Browser ready (1280×800)")
        try:
            return await _run(page, brand, model, year_range, part_name, silux_id=silux_id, category_url=category_url)
        except Exception:
            logger.exception("Error during Playwright page interaction")
            return []
        finally:
            logger.info("🌐 [Chrome] Closing browser")
            await browser.close()


async def _run(
    page: Page, brand: str, model: str, year_range: str, part_name: str,
    silux_id: Optional[int] = None, category_url: Optional[str] = None,
) -> list[dict]:

    if silux_id:
        # ── Fast path: navigate directly to products page ────────────────────
        if category_url:
            # Use the exact category URL provided
            full_url = f"{BASE_URL}{category_url}?car={silux_id}"
        else:
            full_url = f"{BASE_URL}/proizvodi?car={silux_id}"

        logger.info("🌐 [Chrome] → Direct navigation: %s", full_url)
        await page.goto(full_url, timeout=NAV_TIMEOUT)
        await page.wait_for_load_state("networkidle", timeout=NAV_TIMEOUT)
        logger.info("🌐 [Chrome] ✓ Products page loaded: %s", page.url)

        # Try to extract products directly
        parts = await _scrape_products(page)
        if parts:
            logger.info("🌐 [Chrome] ✓ Extracted %d products from direct URL", len(parts))
            return parts

        if not category_url:
            # No category_url provided — try to find a matching nav link
            logger.info("🌐 [Chrome] ℹ No products on landing page — searching nav for: %r", part_name)
            found_url = await _find_category_link(page, part_name, silux_id)
            if found_url:
                logger.info("🌐 [Chrome] ▶ Navigating to matched category: %s", found_url)
                await page.goto(found_url, timeout=NAV_TIMEOUT)
                await page.wait_for_load_state("networkidle", timeout=NAV_TIMEOUT)
                parts = await _scrape_products(page)
                if parts:
                    logger.info("🌐 [Chrome] ✓ Extracted %d products from category page", len(parts))
                    return parts

        # Fall back to search box on the products page
        logger.info("🌐 [Chrome] ℹ Falling back to search box on products page")
        return await _search_via_box(page, part_name)

    else:
        # ── Slow path: homepage car picker → search box ──────────────────────
        logger.info("🌐 [Chrome] → Navigating to %s", BASE_URL)
        await page.goto(BASE_URL, timeout=NAV_TIMEOUT)
        combos = page.get_by_role("combobox")
        try:
            await combos.nth(1).select_option(brand, timeout=WAIT_TIMEOUT)
            await page.wait_for_timeout(700)
            await combos.nth(2).select_option(model, timeout=WAIT_TIMEOUT)
            await page.wait_for_timeout(700)
            await combos.nth(3).select_option(year_range, timeout=WAIT_TIMEOUT)
            await page.get_by_role("button", name="U redu").click(timeout=WAIT_TIMEOUT)
            await page.wait_for_load_state("networkidle", timeout=NAV_TIMEOUT)
        except PWTimeout:
            logger.warning("🌐 [Chrome] ⚠ Car-picker timed out — continuing anyway")
        return await _search_via_box(page, part_name)


async def _find_category_link(page: Page, part_name: str, silux_id: int) -> Optional[str]:
    """Find the nav link best matching part_name and return a full URL with car param."""
    query = part_name.lower().strip()
    result = await page.evaluate("""
        ([query, carId]) => {
            const links = [...document.querySelectorAll('a[href*="/proizvodi/"]')];
            for (const a of links) {
                try {
                    const u = new URL(a.href);
                    const slug = u.pathname.split('/').pop();
                    const text = a.textContent.trim().toLowerCase();
                    if (text === query || slug === query ||
                        text.includes(query) || query.includes(text) ||
                        slug.includes(query) || query.includes(slug)) {
                        u.searchParams.set('car', String(carId));
                        return u.toString();
                    }
                } catch(e) {}
            }
            return null;
        }
    """, [query, silux_id])
    return result


async def _search_via_box(page: Page, part_name: str) -> list[dict]:
    """Use the Pretraži search box on the current page to search for parts."""
    try:
        await page.get_by_role("button", name="Pretraži").click(timeout=WAIT_TIMEOUT)
        search_box = page.get_by_role("textbox", name="Primjer: Filter zraka")
        await search_box.fill(part_name, timeout=WAIT_TIMEOUT)
        await page.wait_for_timeout(800)
        clicked = await _pick_suggestion(page, part_name)
        if not clicked:
            await search_box.press("Enter")
        await page.wait_for_load_state("networkidle", timeout=NAV_TIMEOUT)
    except PWTimeout:
        logger.warning("🌐 [Chrome] ⚠ Search box interaction timed out")

    parts = await _scrape_products(page)
    if parts:
        return parts
    return await _collect_from_categories(page)


async def _pick_suggestion(page: Page, part_name: str) -> bool:
    """Read the autocomplete suggestion dropdown and click the best match.

    silux.hr shows a list under the search box with 'Kategorije' header
    followed by category/product name entries. We pick the entry whose text
    most closely matches the searched part name (case-insensitive substring).
    Returns True if a suggestion was clicked, False otherwise.
    """
    # Collect all visible suggestion items
    suggestions_js = """() => {
        // The dropdown is the list that appears below the search input.
        // Common selectors used by silux.hr autocomplete:
        const selectors = [
            '.autocomplete-suggestions li',
            '.ui-autocomplete li',
            '[class*="suggest"] li',
            '[class*="autocomplete"] li',
            '[class*="dropdown"] li',
            'ul.suggestions li',
        ];
        for (const sel of selectors) {
            const items = [...document.querySelectorAll(sel)];
            if (items.length > 0) {
                return items.map(el => ({
                    text: el.innerText.trim(),
                    selector: sel,
                }));
            }
        }
        // Fallback: find any visible <li> near a text input that appeared
        // after typing (heuristic: small list, items are short strings)
        return [];
    }"""

    try:
        suggestions = await page.evaluate(suggestions_js)
    except Exception:
        suggestions = []

    # Filter out header rows like "Kategorije"
    candidates = [s for s in suggestions if s["text"] and s["text"].lower() not in ("kategorije", "proizvodi", "brands")]

    if not candidates:
        logger.info("🌐 [Chrome] ℹ Suggestion dropdown: empty or not found")
        return False

    logger.info("🌐 [Chrome] ℹ Suggestion dropdown shows %d option(s):", len(candidates))
    for idx, s in enumerate(candidates):
        logger.info("🌐 [Chrome]     [%d] %s", idx + 1, s["text"])

    # Find best match: exact → starts-with → contains (all case-insensitive)
    query = part_name.lower()
    best = None
    for s in candidates:
        t = s["text"].lower()
        if t == query:
            best = s
            break
    if not best:
        for s in candidates:
            if s["text"].lower().startswith(query) or query.startswith(s["text"].lower()):
                best = s
                break
    if not best:
        for s in candidates:
            if query in s["text"].lower() or s["text"].lower() in query:
                best = s
                break
    if not best:
        # Just take the first non-header item
        best = candidates[0]

    logger.info("🌐 [Chrome] ▶ Clicking suggestion: %r", best["text"])
    try:
        # Try to click by matching visible text inside the suggestion list
        await page.locator(f'{best["selector"]}', has_text=best["text"]).first.click(timeout=WAIT_TIMEOUT)
        return True
    except PWTimeout:
        logger.warning("🌐 [Chrome] ⚠ Could not click suggestion %r", best["text"])
        return False


async def _collect_from_categories(page: Page) -> list[dict]:
    """Click each category nav link and aggregate products, up to 3 categories."""
    parts: list[dict] = []
    seen_urls: set[str] = set()

    # Try nav category links (updated selector — no #form-catlist on silux.hr)
    cat_selector = 'nav a[href*="/proizvodi/"], aside a[href*="/proizvodi/"], .sidebar a[href*="/proizvodi/"], a[href*="/proizvodi/"]'
    try:
        total_cats = min(await page.locator(cat_selector).count(), 3)
    except Exception:
        logger.info("🌐 [Chrome] ℹ No category links found — returning empty")
        return []

    logger.info("🌐 [Chrome] ▶ Found %d categor%s to explore", total_cats, "y" if total_cats == 1 else "ies")
    for i in range(total_cats):
        if len(parts) >= 12:
            break
        try:
            cat_text = await page.locator(cat_selector).nth(i).inner_text()
            logger.info("🌐 [Chrome] ▶ [cat %d/%d] Clicking: %r", i + 1, total_cats, cat_text.strip())
            await page.locator(cat_selector).nth(i).click(timeout=WAIT_TIMEOUT)
            await page.wait_for_load_state("networkidle", timeout=NAV_TIMEOUT)
            new_parts = await _scrape_products(page)
            added = 0
            for p in new_parts:
                url = p.get("url", "")
                if url not in seen_urls:
                    seen_urls.add(url)
                    parts.append(p)
                    added += 1
            logger.info("🌐 [Chrome] ✓ Extracted %d new products (total: %d)", added, len(parts))
            await page.go_back()
            await page.wait_for_load_state("networkidle", timeout=NAV_TIMEOUT)
        except PWTimeout:
            logger.warning("🌐 [Chrome] ⚠ Category %d timed out — skipping", i + 1)
            continue

    return parts[:12]


# --------------------------------------------------------------------------- #
#  Product extraction (runs JS inside the browser page)                       #
# --------------------------------------------------------------------------- #

async def _scrape_products(page: Page) -> list[dict]:
    try:
        results = await page.evaluate(_JS_EXTRACT)
        logger.info("🌐 [Chrome] ✓ JS extraction on %s → %d item(s)", page.url.split('?')[0], len(results))
        if results:
            return results
    except Exception as exc:
        logger.warning("🌐 [Chrome] ⚠ JS product extraction failed: %s", exc)

    # JS found nothing – ask Haiku to intelligently read the page
    logger.info("🤖 [Haiku] JS returned 0 items – asking Haiku to analyse page…")
    return await _haiku_extract_products(page)


async def _haiku_extract_products(page: Page) -> list[dict]:
    """Use Claude Haiku via the claude CLI to extract products from the current page."""
    base = page.url

    # Get clean text content from the product area (strip nav/scripts)
    page_text = await page.evaluate("""
        () => {
            const clone = document.body.cloneNode(true);
            clone.querySelectorAll('script,style,nav,header,footer,aside').forEach(e => e.remove());
            return clone.innerText.slice(0, 7000);
        }
    """)
    # Also grab product URLs and images via a targeted JS pass
    product_links = await page.evaluate("""
        () => {
            return [...document.querySelectorAll('a[href]')]
                .filter(a => /\/proizvod\/|\?product=|product_id/i.test(a.href))
                .slice(0, 20)
                .map(a => ({
                    url: a.href,
                    img: (a.querySelector('img') || a.closest('li,div,article')?.querySelector('img'))?.src || ''
                }));
        }
    """)

    prompt = (
        f"You are analysing a silux.hr car parts page: {base}\n\n"
        "Page text:\n"
        f"{page_text}\n\n"
        f"Known product URLs found on page: {json.dumps(product_links[:12], ensure_ascii=False)}\n\n"
        "Extract EVERY car part product listed on this page.\n"
        "Return ONLY a valid JSON array – no explanation, no markdown, just raw JSON.\n"
        'Each object must have exactly these keys:\n'
        '{"name": "full product name", "price": 12.50, "currency": "EUR", '
        '"available": true, "availability_text": "Na zalihi", '
        '"image": "https://...", "url": "https://"}\n'
        "Set price=null if not found. Return [] if truly nothing found."
    )

    loop = asyncio.get_event_loop()
    try:
        result = await loop.run_in_executor(
            None,
            lambda: subprocess.run(
                ["claude", "-p", prompt],
                capture_output=True, text=True, timeout=60,
            )
        )
        text = (result.stdout or "").strip()
        logger.info("🤖 [Haiku] Raw response (%d chars): %s…", len(text), text[:300])

        # Extract JSON array from response
        m = re.search(r'\[.*?\]', text, re.DOTALL)
        if m:
            items = json.loads(m.group())
            # Make image URLs absolute
            for it in items:
                img = it.get("image", "")
                if img and not img.startswith("http"):
                    it["image"] = ("https://www.silux.hr" + img) if img.startswith("/") else ""
            logger.info("🤖 [Haiku] Extracted %d product(s)", len(items))
            return items
        else:
            logger.warning("🤖 [Haiku] No JSON array found in response")
    except subprocess.TimeoutExpired:
        logger.warning("🤖 [Haiku] Timed out")
    except Exception as exc:
        logger.warning("🤖 [Haiku] Failed: %s", exc)
    return []


# JavaScript executed inside the browser – no Python imports needed here.
_JS_EXTRACT = r"""() => {
    const BASE = 'https://www.silux.hr';

    function absUrl(u) {
        if (!u) return '';
        if (u.startsWith('http')) return u;
        if (u.startsWith('//'))   return 'https:' + u;
        return BASE + (u.startsWith('/') ? '' : '/') + u;
    }

    function toFloat(text) {
        if (!text) return null;
        const m = text.replace(/[^\d.,]/g, '').match(/\d[\d.,]*/);
        if (!m) return null;
        let s = m[0];
        if (s.includes(',') && s.includes('.')) {
            if (s.lastIndexOf('.') < s.lastIndexOf(','))
                s = s.replace(/\./g, '').replace(',', '.');
        } else if (s.includes(',')) {
            s = /^\d{1,3},\d{2}$/.test(s) ? s.replace(',', '.') : s.replace(',', '');
        }
        const v = parseFloat(s);
        return (v > 0 && v < 1000000) ? v : null;
    }

    function hashId(str) {
        let h = 0;
        for (let i = 0; i < str.length; i++) h = (h * 31 + str.charCodeAt(i)) | 0;
        return String(Math.abs(h));
    }

    function extractFromCard(card) {
        // Name and URL from heading link
        const nameLink = card.querySelector('h6 a, h5 a, h4 a, h3 a');
        const name = nameLink ? nameLink.textContent.trim() : '';
        const url  = nameLink ? absUrl(nameLink.href) : '';
        if (!name || name.length < 4) return null;

        // Image: first img with silux domain src (skip brand logos)
        let imgSrc = '';
        const imgs = card.querySelectorAll('img');
        for (const img of imgs) {
            const src = img.dataset.src || img.dataset.lazySrc || img.dataset.original || img.src || '';
            if (src && !src.endsWith('gif') && !src.includes('logo')) {
                imgSrc = absUrl(src);
                break;
            }
        }

        // Price: li containing € or "cijena"
        let price = null;
        for (const li of card.querySelectorAll('li')) {
            const t = li.textContent;
            if (t.includes('€') || /cijena/i.test(t)) {
                price = toFloat(t);
                if (price) break;
            }
        }

        // Availability
        const cardText = card.textContent.toLowerCase();
        const available = cardText.includes('na zalihi') && !cardText.includes('nema na zalihi') && !cardText.includes('nije na zalihi');

        return {
            id:                hashId(name + url),
            name:              name.slice(0, 120),
            price,
            currency:          'EUR',
            available,
            availability_text: available ? 'Na zalihi' : 'Nema na zalihi',
            image:             imgSrc,
            url,
        };
    }

    // ── Strategy 1: .product-card (silux.hr product listing pages) ──────────
    const cards = [...document.querySelectorAll('.product-card')];
    if (cards.length > 0) {
        const results = [];
        const seen = new Set();
        for (const card of cards) {
            const p = extractFromCard(card);
            if (p && !seen.has(p.url)) {
                seen.add(p.url);
                results.push(p);
                if (results.length >= 12) break;
            }
        }
        if (results.length > 0) return results;
    }

    // ── Strategy 2: "Više o proizvodu" anchor text ───────────────────────────
    const detailLinks = [...document.querySelectorAll('a')].filter(a =>
        a.textContent.trim().toLowerCase().startsWith('više o proizvodu')
    );
    if (detailLinks.length > 0) {
        const results = [];
        const seen = new Set();
        for (const link of detailLinks) {
            if (seen.has(link.href)) continue;
            seen.add(link.href);
            const box = link.closest('li,article,[class*="product"],[class*="item"]')
                        || link.closest('div') || link.parentElement;
            const p = extractFromCard(box || link);
            if (p) results.push({...p, url: link.href});
            if (results.length >= 12) break;
        }
        if (results.length > 0) return results;
    }

    // ── Strategy 3: any anchor block containing a € price ───────────────────
    const fallback = [];
    const seen3 = new Set();
    for (const a of document.querySelectorAll('a[href]')) {
        if (seen3.has(a.href)) continue;
        const box  = a.closest('li,article,div') || a;
        const text = (box.innerText || '').trim();
        if (!text.includes('€') || text.length < 8 || text.length > 600) continue;
        const name = text.split('\n')[0].trim().slice(0, 120);
        if (!name || name.length < 4) continue;
        seen3.add(a.href);
        const img = box.querySelector('img');
        fallback.push({
            id:                hashId(name + a.href),
            name,
            price:             toFloat((text.match(/€\s*([\d.,]+)/) || [])[1]),
            currency:          'EUR',
            available:         true,
            availability_text: 'Provjeri dostupnost',
            image:             img ? absUrl(img.dataset.src || img.src || '') : '',
            url:               a.href,
        });
        if (fallback.length >= 12) break;
    }
    return fallback;
}"""


# --------------------------------------------------------------------------- #
#  Helpers                                                                     #
# --------------------------------------------------------------------------- #

def _error_json(query: str, message: str) -> str:
    return json.dumps(
        {"success": False, "query": query, "message": message, "parts": []},
        ensure_ascii=False,
    )


