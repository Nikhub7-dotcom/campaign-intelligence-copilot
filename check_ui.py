"""Run after portfolio.py. Optional dev dependency: playwright."""
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome" if sys.platform == "win32" else None)
    for name, width in [("dashboard", 1360), ("mobile", 390)]:
        page = browser.new_page(viewport={"width": width, "height": 900})
        page.goto(Path("dist/index.html").resolve().as_uri())
        page.wait_for_selector(".bar", timeout=5000)
        assert page.locator(".bar").count() == 5
        assert "October (1.01" in page.locator("aside p").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=f"docs/{name}.png", full_page=True)
        page.locator(".bar").nth(3).click()
        page.wait_for_function("document.querySelectorAll('.bar').length === 37")
        page.locator("#examples button").last.click()
        page.wait_for_selector("article", state="hidden")
        assert "6268637" in page.locator("#source a").first.get_attribute("href")
        page.locator("#tools summary").click()
        page.locator("#csv").set_input_files("final_shop_6modata.csv")
        page.wait_for_selector("#analysis td")
        assert "190 records" in page.locator("#message").inner_text()
        assert "635,372.00" in page.locator("#analysis").inner_text()
        assert page.locator("#analysis tr").count() == 42
        page.locator("#clear").click()
        assert not page.locator("#analysis tr").count()
        page.close()
    browser.close()