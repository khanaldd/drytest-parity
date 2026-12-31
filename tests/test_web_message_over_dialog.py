"""A message drawn over an open dialog reaches the agent, although the dialog hides the rest of the page from assistive programs
(BeeCount's website, 2026-12-30: "Please select a ledger from the top first" was never told)."""
import pytest

PAGE = """<body style="margin:0;pointer-events:none"><div id="root" aria-hidden="true">
<div role="alert" style="position:absolute;top:250px;left:200px;width:200px">Behind the dialog</div>
<div role="alert" aria-hidden="true" style="position:fixed;top:60px;right:10px;z-index:100;pointer-events:auto">Meant to be hidden</div>
<div style="position:fixed;top:10px;right:10px;z-index:100;pointer-events:none">%s</div></div>
<div style="position:fixed;inset:0;z-index:50;background:#0008;pointer-events:auto"></div>
<div role="dialog" style="position:fixed;top:200px;left:150px;width:300px;height:150px;z-index:51;background:#fff;pointer-events:auto">
<h2>Create Account</h2><button>Create</button></div></body>"""
TOAST = '<div role="alert" style="pointer-events:auto">Error<br>Please select a ledger first.</div>'


def test_a_message_over_a_dialog_is_read_and_one_behind_it_is_not():
    playwright = pytest.importorskip("playwright.sync_api")
    from parity.drivers.web import WebDriver
    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright.Error as exc:
            pytest.skip(str(exc))
        driver = WebDriver("http://x")
        driver._page = browser.new_page(viewport={"width": 600, "height": 500})
        driver._page.set_content(PAGE % "")
        before = driver.observe()
        driver._page.set_content(PAGE % TOAST)
        after = driver.observe()
        browser.close()
    assert before.messages == () and after.messages == ("Error Please select a ledger first.",)
    assert before.fingerprint() != after.fingerprint()  # so the step is not called one without effect
    assert [e.name for e in after.elements] == ["Create"]
