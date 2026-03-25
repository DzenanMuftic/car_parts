"""
Scraper for autohub.ba car parts.

Strategy:
 1. Try the site's search endpoint with several param formats.
 2. Parse product cards with multiple CSS selector strategies.
 3. Extract name, price, availability, image, URL.
 4. Apply 20% margin to raw price.
"""

import json
import re
import time
import logging
from typing import Optional

import requests
from bs4 import BeautifulSoup, Tag

logger = logging.getLogger(__name__)

BASE_URL    = "https://www.autohub.ba"
SEARCH_URL  = f"{BASE_URL}/all-parts"
MARGIN      = 0.20   # 20 %
TIMEOUT     = 20

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,bs;q=0.8",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Referer": BASE_URL,
    "Cache-Control": "no-cache",
}

# --------------------------------------------------------------------------- #
#  Public entry point                                                          #
# --------------------------------------------------------------------------- #

def search_parts(
    brand: str,
    model: str,
    year: str,
    fuel_type: str,
    part_name: str,
) -> str:
    """Return JSON string with search results (price already includes 20% margin)."""

    query = " ".join(filter(None, [part_name, brand, model, year, fuel_type]))

    # Different parameter combinations to try
    param_sets = [
        {"search": query},
        {"q": query},
        {"keyword": query},
        {"search": part_name, "brand": brand.lower(), "model": model.lower()},
        {"term": query},
    ]

    html       = None
    used_url   = SEARCH_URL
    used_params = {}

    for params in param_sets:
        try:
            resp = requests.get(
                SEARCH_URL, params=params, headers=HEADERS, timeout=TIMEOUT
            )
            if resp.status_code == 200 and len(resp.text) > 2000:
                html        = resp.text
                used_url    = resp.url
                used_params = params
                break
        except requests.RequestException as exc:
            logger.warning("Request failed: %s", exc)
        time.sleep(0.4)

    if not html:
        # last-resort: fetch the listing page with no filters
        try:
            resp = requests.get(BASE_URL + "/all-parts", headers=HEADERS, timeout=TIMEOUT)
            if resp.status_code == 200:
                html = resp.text
        except requests.RequestException:
            pass

    if not html:
        return _error_json(query, "Could not reach autohub.ba. Check your internet connection.")

    parts = _parse_html(html)

    # Apply margin & enrich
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
            "query":         query,
            "search_url":    used_url,
            "results_count": len(parts),
            "parts":         parts[:12],
        },
        ensure_ascii=False,
    )


# --------------------------------------------------------------------------- #
#  HTML parsing                                                                #
# --------------------------------------------------------------------------- #

# Ordered list of CSS selector sets to try for product containers
_CONTAINER_SELECTORS = [
    # WooCommerce
    "li.product",
    "article.product",
    ".woocommerce-loop-product__link",
    ".products .product",
    # Generic e-commerce
    ".product-card",
    ".product-item",
    ".product-list__item",
    ".product-grid__item",
    ".catalog-item",
    ".item-card",
    ".listing-item",
    # Bootstrap / generic
    ".card.product",
    "[class*='product-card']",
    "[class*='product-item']",
    "[class*='part-item']",
    # Autohub-specific guesses
    ".parts-list__item",
    ".part-card",
    ".auto-part",
]

_NAME_SELECTORS = [
    "h2.product-title", "h2.woocommerce-loop-product__title", ".product-title",
    "h3.product-name", "h3.title", ".product-name", ".item-title",
    "h2", "h3", "h4", ".title", "[class*='title']", "[class*='name']",
]

_PRICE_SELECTORS = [
    ".woocommerce-Price-amount", "span.amount", ".price ins .amount",
    ".price", "[class*='price']", "[class*='cost']", ".sale-price",
    "[data-price]",
]

_STOCK_SELECTORS = [
    ".stock", "[class*='stock']", "[class*='availability']",
    ".availability", "[class*='dostupn']",
]

OUT_OF_STOCK_TERMS = {
    "out of stock", "nema na stanju", "rasprodano", "unavailable",
    "nije dostupno", "out-of-stock",
}


def _parse_html(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "lxml")

    # Remove scripts and style blocks
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()

    # Try JSON-LD structured data first (most reliable)
    parts = _parse_jsonld(soup)
    if parts:
        return parts

    # Try explicit product containers
    for selector in _CONTAINER_SELECTORS:
        containers = soup.select(selector)
        if len(containers) >= 1:
            parsed = [_extract_part(c) for c in containers]
            parsed = [p for p in parsed if p and p.get("name")]
            if parsed:
                return parsed

    # Fallback: scan the whole page for any price-like elements
    return _generic_parse(soup)


def _parse_jsonld(soup: BeautifulSoup) -> list[dict]:
    parts = []
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or "")
        except (json.JSONDecodeError, TypeError):
            continue

        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            if item.get("@type") not in ("Product", "ItemPage"):
                # Check if it's a ItemList
                if item.get("@type") == "ItemList":
                    for elem in item.get("itemListElement", []):
                        p = _jsonld_to_part(elem.get("item", elem))
                        if p:
                            parts.append(p)
                continue
            p = _jsonld_to_part(item)
            if p:
                parts.append(p)
    return parts


def _jsonld_to_part(item: dict) -> Optional[dict]:
    name = item.get("name", "").strip()
    if not name:
        return None
    part: dict = {"name": name, "id": str(abs(hash(name)))}

    img = item.get("image")
    if isinstance(img, list):
        img = img[0]
    if isinstance(img, dict):
        img = img.get("url", "")
    if img:
        part["image"] = _abs_url(img)

    offers = item.get("offers", {})
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    if isinstance(offers, dict):
        price = offers.get("price")
        if price:
            part["price"]    = _to_float(str(price))
            part["currency"] = offers.get("priceCurrency", "KM")
        avail = offers.get("availability", "")
        part["available"]          = "InStock" in avail or avail == ""
        part["availability_text"]  = "In stock" if part["available"] else "Out of stock"

    url = item.get("url") or item.get("@id", "")
    if url:
        part["url"] = _abs_url(url)

    return part


def _extract_part(el: Tag) -> Optional[dict]:
    part: dict = {}

    # Name
    for sel in _NAME_SELECTORS:
        node = el.select_one(sel)
        if node:
            text = node.get_text(" ", strip=True)
            if len(text) > 3:
                part["name"] = text[:120]
                break
    if not part.get("name"):
        return None

    # Price
    for sel in _PRICE_SELECTORS:
        node = el.select_one(sel)
        if node:
            # skip strikethrough (original price)
            if node.find_parent(["del", "s"]):
                continue
            raw_text = node.get_text(" ", strip=True)
            val = _to_float(raw_text)
            if val:
                part["price"]    = val
                part["currency"] = _detect_currency(raw_text)
                break

    # data-price attribute
    if not part.get("price"):
        dp = el.get("data-price") or el.select_one("[data-price]")
        if dp:
            val = _to_float(str(dp) if isinstance(dp, str) else dp.get("data-price", ""))
            if val:
                part["price"] = val

    # Image
    for img in el.find_all("img"):
        src = (img.get("data-src") or img.get("data-lazy-src")
               or img.get("data-original") or img.get("src", ""))
        if src and "placeholder" not in src and "logo" not in src:
            part["image"] = _abs_url(src)
            break

    # Availability
    part["available"]         = True
    part["availability_text"] = "Check availability"
    for sel in _STOCK_SELECTORS:
        node = el.select_one(sel)
        if node:
            text_lower = node.get_text(" ", strip=True).lower()
            is_out     = any(t in text_lower for t in OUT_OF_STOCK_TERMS)
            part["available"]         = not is_out
            part["availability_text"] = node.get_text(" ", strip=True)
            break

    # URL
    link = el.select_one("a[href]")
    if link:
        part["url"] = _abs_url(link["href"])

    part["id"] = str(abs(hash(part["name"])))
    return part


def _generic_parse(soup: BeautifulSoup) -> list[dict]:
    """
    Last-resort parser: looks for any <a> tag that wraps both text and a price.
    """
    parts = []
    price_re = re.compile(r"\b(\d[\d\s.,]*)\s*(KM|BAM|EUR|€|\$)?\b", re.I)

    for anchor in soup.find_all("a", href=True):
        text = anchor.get_text(" ", strip=True)
        m    = price_re.search(text)
        if not m or len(text) < 8 or len(text) > 300:
            continue
        name = text[: text.find(m.group(0))].strip()[:100] or text[:60]
        price = _to_float(m.group(1))
        if not price:
            continue
        img_tag = anchor.find("img")
        img_src = ""
        if img_tag:
            img_src = _abs_url(
                img_tag.get("data-src") or img_tag.get("src", "")
            )
        parts.append(
            {
                "id":                str(abs(hash(name + str(price)))),
                "name":              name,
                "price":             price,
                "currency":          m.group(2) or "KM",
                "image":             img_src,
                "available":         True,
                "availability_text": "Check availability",
                "url":               _abs_url(anchor["href"]),
            }
        )
        if len(parts) >= 12:
            break
    return parts


# --------------------------------------------------------------------------- #
#  Helpers                                                                     #
# --------------------------------------------------------------------------- #

def _abs_url(url: str) -> str:
    if not url:
        return ""
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        return BASE_URL + url
    return url


def _to_float(text: str) -> Optional[float]:
    if not text:
        return None
    # Remove everything except digits, dots and commas
    clean = re.sub(r"[^\d.,]", "", text).strip(".,")
    if not clean:
        return None
    # European format: 1.234,56  → 1234.56
    if "," in clean and "." in clean:
        if clean.rindex(".") < clean.rindex(","):
            clean = clean.replace(".", "").replace(",", ".")
    elif "," in clean:
        # Could be 12,50 or 1.234 – check position
        if re.match(r"^\d{1,3},\d{2}$", clean):
            clean = clean.replace(",", ".")
        else:
            clean = clean.replace(",", "")
    try:
        val = float(clean)
        return val if 0 < val < 1_000_000 else None
    except ValueError:
        return None


def _detect_currency(text: str) -> str:
    for sym, code in [("€", "EUR"), ("$", "USD"), ("KM", "KM"), ("BAM", "KM"), ("EUR", "EUR")]:
        if sym in text:
            return code
    return "KM"


def _error_json(query: str, message: str) -> str:
    return json.dumps(
        {"success": False, "query": query, "message": message, "parts": []},
        ensure_ascii=False,
    )
