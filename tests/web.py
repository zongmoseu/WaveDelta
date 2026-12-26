"""Optional headless regression for the released offline report."""

import os
import sys
import json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
with sync_playwright() as p:
    browser = p.chromium.launch(channel=os.environ.get("BROWSER_CHANNEL") or None)
    page = browser.new_page(viewport={"width": 1400, "height": 1030}, offline=True)
    page.set_default_timeout(3500)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto((root / "WaveDelta.html").as_uri())
    assert not errors, errors
    assert page.locator(".issue").count() == 4
    expect(page.locator("#rowtitle")).to_contain_text("8")
    assert page.locator("#bits i.bad").count() == 2
    if "--capture" in sys.argv:
        (root / "docs").mkdir(exist_ok=True)
        page.screenshot(path=root / "docs/workbench.png")
    page.click("#next")
    expect(page.locator("#kind .badge")).to_have_class("badge missing")
    page.keyboard.press("ArrowDown")
    expect(page.locator("#kind .badge")).to_have_class("badge extra")
    page.click("#next")
    assert page.locator("#bits i.bad").count() == 4
    page.select_option("#field", "rd")
    assert page.locator("#bits i.bad").count() == 0
    page.select_option("#radix", "bin")
    assert len(page.locator(".reading").first.inner_text()) == 3
    with page.expect_download() as saved:
        page.click("#export")
    excerpt = json.loads(saved.value.path().read_bytes())
    assert excerpt["focus"] == 31 and len(excerpt["rows"]) == 7
    page.locator("#file").set_input_files(
        {"name": "bad.json", "mimeType": "application/json", "buffer": b"{}"}
    )
    expect(page.locator("#error")).to_be_visible()
    page.locator("#file").set_input_files(root / "examples/report.json")
    expect(page.locator("#error")).to_be_hidden()
    page.select_option("#radix", "sdec")
    expect(page.locator(".reading").first).to_have_text("-10447")
    for w in [360, 390, 720, 900, 1200]:
        page.set_viewport_size({"width": w, "height": 870})
        assert page.evaluate("document.body.scrollWidth <= innerWidth"), w
    page.locator("#file").set_input_files(root / "examples/equal.json")
    expect(page.locator("#headline")).to_contain_text("通过")
    assert not errors, errors
    browser.close()
    print("VIEWER_PASS 4 differences, excerpt, signed values, JSON, 5 layouts")
