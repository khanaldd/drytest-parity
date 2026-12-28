"""The tick boxes a text editor paints itself: the input is hidden and only a click on the square ticks it (Deck #1720, 2026-12-23)."""
import pytest

from parity.models import Action

# Like Nextcloud's editor: it watches its own text and draws a row anew when anything on it changes, also a mark of ours.
EDITOR = """<style>li{list-style:none;display:flex;height:30px} input{display:none} label{margin-left:27px;cursor:pointer}</style>
<h1>Card</h1><input type="checkbox" style="display:block" aria-label="Done">
<div contenteditable="true" role="textbox" aria-label="Rich-Text Editor"><ul id="list"></ul></div>
<script>
  const rows = [['Buy milk', false], ['Buy eggs', false], ['Buy bread', true]];
  const list = document.getElementById('list');
  const draw = () => { list.innerHTML = rows.map(([text, on]) => `<li data-checked="${on}"><input type="checkbox"
    contenteditable="false"><label><p style="margin:0">${text}</p></label></li>`).join(''); };
  draw();
  list.addEventListener('click', (e) => { if (e.target.tagName !== 'LI') return;
    const n = [...list.children].indexOf(e.target); rows[n][1] = !rows[n][1]; draw(); });
  new MutationObserver((all) => { if (all.some((m) => m.type === 'attributes')) draw(); })
    .observe(list, {attributes: true, subtree: true});
</script>"""


def test_a_tick_box_that_the_editor_paints_itself_is_listed_and_ticked():
    playwright = pytest.importorskip("playwright.sync_api")
    from parity.drivers.web import WebDriver
    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright.Error as exc:
            pytest.skip(str(exc))
        driver = WebDriver("http://x")
        driver._page = browser.new_page(viewport={"width": 500, "height": 400})
        driver._page.set_content(EDITOR)
        before = driver.observe()
        boxes = {e.name: e for e in before.elements if e.role == "checkbox"}
        assert {name: e.checked for name, e in boxes.items()} == {"Done": False, "Buy milk": False, "Buy eggs": False, "Buy bread": True}
        assert [e.id for e in before.elements] == list(range(len(before.elements)))
        driver.act(Action("click", "tick", element=boxes["Buy eggs"].id), before)
        after = driver.observe()
        browser.close()
    assert {e.name: e.checked for e in after.elements if e.role == "checkbox"} == {
        "Done": False, "Buy milk": False, "Buy eggs": True, "Buy bread": True}
    assert after.fingerprint() != before.fingerprint()
