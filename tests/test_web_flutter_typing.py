"""A website that Flutter draws types into one input of its own, which it moves to the field with the focus a moment later.
KitchenOwl's password was added to the user name that way (kitchenowl-759, 2026-12-30)."""
import pytest

from parity.models import Action

PAGE = """<%s></%s><input aria-label="Username" id="a"><input aria-label="Password" id="b"><p id="held"></p>
<script>
  const held = {a: '', b: ''}; let editor = null;
  const leave = () => { if (editor) { const old = editor; editor = null; old.remove(); } };
  for (const id of ['a', 'b']) document.getElementById(id).addEventListener('focus', () => {
    if (!editor) setTimeout(open, 120, id);
    else { editor.focus(); setTimeout(() => { leave(); open(id); }, 120); }
  });
  function open(id) {
    leave(); const own = document.createElement('input'); editor = own; own.value = held[id]; own.className = 'flt-text-editing';
    const at = document.getElementById(id).getBoundingClientRect();  // under the field it serves, as on the real page
    own.style.cssText = `position:absolute;z-index:-1;left:${at.x}px;top:${at.y}px;width:${at.width}px;height:${at.height}px`;
    own.addEventListener('input', () => { held[id] = own.value; document.getElementById('held').textContent = JSON.stringify(held); });
    own.addEventListener('blur', () => { if (editor === own) leave(); });
    document.body.append(own); own.focus();
  }
</script>"""


@pytest.mark.parametrize("tag, held", [("flutter-view", '{"a":"tester","b":"secret"}'), ("main", None)])
def test_each_text_goes_to_its_own_field(tag, held):
    playwright = pytest.importorskip("playwright.sync_api")
    from parity.drivers.web import WebDriver
    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright.Error as exc:
            pytest.skip(str(exc))
        driver = WebDriver("http://x")
        driver._page = browser.new_page(viewport={"width": 500, "height": 400})
        driver._page.set_content(PAGE % (tag, tag))
        for name, text in (("Username", "someone else"), ("Username", "tester"), ("Password", "secret")):
            seen = driver.observe()
            driver.act(Action("type", name, element=next(e.id for e in seen.elements if e.name == name), text=text), seen)
        now = driver._page.evaluate("document.getElementById('held').textContent")
        browser.close()
    assert (now == held) == (held is not None)  # without the rule for Flutter the texts end in the wrong field
