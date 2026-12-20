"""Chromium UI smoke test against the simulation only. No real files are cleaned."""
from pathlib import Path
from subprocess import run
import sys
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
run([sys.executable, str(ROOT / "tools" / "generate_preview.py")], check=True)
out = ROOT / "docs" / "screenshots"
out.mkdir(exist_ok=True)

with sync_playwright() as pw:
    browser = pw.chromium.launch()
    for scale, width, height in [(1,1160,830), (1.25,928,664), (1.5,890,590)]:
        page = browser.new_page(viewport={"width":width,"height":height}, device_scale_factor=scale, color_scheme="light")
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto((ROOT / "docs" / "design-preview.html").as_uri())
        expect(page.locator("#mode")).to_contain_text("SAMPLE DATA")
        expect(page.locator(".category-row")).to_have_count(7)
        expect(page.locator("#clean-button")).to_be_enabled()
        # Test controls fully within viewport at each DPI-like size.
        for selector in ("#scan-button", "#clean-button", "#theme-select"):
            r=page.locator(selector).bounding_box()
            assert r and r["x"]>=0 and r["y"]>=0 and r["x"]+r["width"]<=width+1 and r["y"]+r["height"]<=height+1, selector
        page.screenshot(path=str(out / f"light-{scale}.png"), animations="disabled")
        page.locator("#theme-select").select_option("dark")
        expect(page.locator("html")).to_have_attribute("data-theme","dark")
        page.screenshot(path=str(out / f"dark-{scale}.png"), animations="disabled")
        page.locator("#clear").click()
        expect(page.locator("#scan-button")).to_be_disabled()
        expect(page.locator("#clean-button")).to_be_disabled()
        page.locator("#defaults").click()
        page.locator("#scan-button").click()
        expect(page.locator("#status-text")).to_have_text("Scan complete", timeout=5000)
        page.locator("#clean-button").click()
        confirm=page.get_by_role("button", name="Simulate cleanup")
        expect(confirm).to_be_disabled()
        page.get_by_role("button", name="Review files", exact=False).click()
        expect(page.get_by_role("heading",name="Review files before cleanup")).to_be_visible()
        expect(page.locator(".review-file")).to_have_count(100)
        page.screenshot(path=str(out / f"review-{scale}.png"), animations="disabled")
        page.get_by_role("button",name="Next",exact=True).click()
        expect(page.locator(".review-pagination")).to_contain_text("Page 2")
        page.get_by_role("searchbox",name="Search reviewed files").fill("sample-0001.tmp")
        page.get_by_role("button",name="Search",exact=True).click()
        expect(page.locator(".review-file")).to_have_count(6)
        expect(page.locator(".review-path").first).to_contain_text("sample-0001.tmp")
        page.get_by_role("combobox",name="Filter category").select_option("user_temp")
        expect(page.locator(".review-file")).to_have_count(1)
        page.get_by_role("button",name="Back to confirmation").click()
        expect(confirm).to_be_disabled()
        page.locator("#confirm-value").fill("clean")
        expect(confirm).to_be_disabled()
        page.locator("#confirm-value").fill("CLEAN")
        expect(confirm).to_be_enabled()
        confirm.click()
        expect(page.locator("#status-text")).to_have_text("Cleanup complete", timeout=5000)
        expect(page.locator("#space-comparison")).to_be_visible()
        expect(page.locator("#space-before")).not_to_have_text("—")
        expect(page.locator("#space-after")).not_to_have_text("—")
        expect(page.get_by_role("heading",name="Cleanup complete")).to_be_visible()
        expect(page.locator(".result-category")).to_have_count(6)
        expect(page.locator(".cleanup-result")).to_contain_text("SIMULATION ONLY")
        page.screenshot(path=str(out / f"results-{scale}.png"), animations="disabled")
        page.get_by_role("button",name="Done",exact=True).click()
        expect(page.locator("#dialog-overlay")).to_be_hidden()
        page.locator("#report").click()
        expect(page.locator(".report-lines")).to_contain_text("SIMULATION ONLY")
        page.keyboard.press("Escape")
        page.locator("#scan-button").click()
        page.locator("#cancel-button").click()
        expect(page.locator("#status-text")).to_have_text("Scan cancelled", timeout=5000)
        assert not errors, errors
        page.close()
    browser.close()
print("3 viewport / scale combinations passed.")
