"""Select2 calls the text that shows its choice a "textbox"; the field that takes a text opens when it is clicked. The text for
WooCommerce's customer failed three times (woocommerce-13399, 2026-12-31)."""
import pytest

from parity.errors import ActionError
from parity.models import Action

PAGE = """<span role="textbox" id="customer" tabindex="0" style="display:block;width:200px;height:30px">Guest</span>
<div id="more"></div><script>
  document.getElementById('customer').addEventListener('click', () => {
    const more = document.getElementById('more');
    if (more.firstChild || %s) { more.replaceChildren(); return; }
    const field = document.createElement('input'); field.type = 'search'; more.append(field); field.focus();
  });
</script>"""


@pytest.mark.parametrize("dead, opened", [("false", False), ("false", True), ("true", False)])
def test_a_text_goes_into_the_field_that_opens(dead, opened):
    playwright = pytest.importorskip("playwright.sync_api")
    from parity.drivers.web import WebDriver
    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright.Error as exc:
            pytest.skip(str(exc))
        driver = WebDriver("http://x")
        driver._pw_error = playwright.Error
        driver._page = browser.new_page(viewport={"width": 500, "height": 400})
        driver._page.set_default_timeout(3000)
        driver._page.set_content(PAGE % dead)
        if opened:
            driver._page.click("#customer")  # already open: another click would close it
        seen = driver.observe()
        action = Action("type", "customer", element=next(e.id for e in seen.elements if e.role == "textbox" and e.value == "Guest"),
                        text="Mara Quill")
        if dead == "true":
            with pytest.raises(ActionError, match="not a field that takes a text"):
                driver.act(action, seen)
        else:
            driver.act(action, seen)
            assert driver._page.input_value("input") == "Mara Quill"
        browser.close()
