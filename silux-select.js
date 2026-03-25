import re
from playwright.sync_api import Playwright, sync_playwright, expect


def run(playwright: Playwright) -> None:
    browser = playwright.chromium.launch(headless=False)
    context = browser.new_context()
    page = context.new_page()
    page.goto("https://www.silux.hr/")
    page.get_by_role("combobox").nth(1).select_option("Volkswagen")
    page.get_by_role("combobox").nth(2).select_option("Golf")
    page.get_by_role("combobox").nth(3).select_option("2003-2008 (V)")
    page.get_by_role("button", name="U redu").click()
    page.get_by_role("button", name="Pretraži").click()
    page.get_by_role("textbox", name="Primjer: Filter zraka").click()
    page.get_by_role("textbox", name="Primjer: Filter zraka").click()
    page.get_by_role("textbox", name="Primjer: Filter zraka").fill("retrovizor")
    page.get_by_role("textbox", name="Primjer: Filter zraka").press("Enter")
    page.locator("#form-catlist").get_by_text("Retrovizori").click()
    page.get_by_text("€76,99").click()
    page.get_by_role("link", name="Više o proizvodu").nth(3).click()
    page.get_by_text("Retrovizor Volkswagen Golf V 03-, električno sklopivo, 10 pin, lijevi komad ?").click()
    page.get_by_text("- + €").first.click()
    page.get_by_text("na zalihi").first.click()
    page.get_by_text("76,99").first.click()

    # ---------------------
    context.close()
    browser.close()


with sync_playwright() as playwright:
    run(playwright)