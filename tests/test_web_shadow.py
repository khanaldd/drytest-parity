"""A page that holds its content in an open shadow root: wger's routines were never listed, the menu was all the agent saw (2026-12-29)."""
import pytest

from parity.models import Action

PAGE = """<nav><a href="#t">Training</a></nav><div id="app"></div><footer><a href="#i">Imprint</a></footer>
<script>
  const root = document.getElementById('app').attachShadow({mode: 'open'});
  root.innerHTML = `<style>.card{cursor:pointer}</style><h1>Routines</h1><div class="card" id="c">Strength</div>
    <span id="n">Weight</span><input aria-labelledby="n"><div aria-hidden="true"><button>Hidden</button></div>
    <div id="inner"></div>`;
  const inner = root.getElementById('inner').attachShadow({mode: 'open'});
  inner.innerHTML = '<button>Add</button><p id="said"></p>';
  inner.querySelector('button').addEventListener('click', () => { inner.getElementById('said').textContent = 'Added'; });
</script>"""


def test_what_is_in_a_shadow_root_is_listed_read_typed_into_and_clicked():
    playwright = pytest.importorskip("playwright.sync_api")
    from parity.drivers.web import _QUIET_JS, WebDriver
    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright.Error as exc:
            pytest.skip(str(exc))
        driver = WebDriver("http://x")
        driver._page = browser.new_page(viewport={"width": 500, "height": 400})
        driver._page.set_content(PAGE)
        before = driver.observe()
        quiet = driver._page.evaluate(_QUIET_JS)
        names = [(e.role, e.name) for e in before.elements]
        assert sorted(names) == sorted([("link", "Training"), ("link", "Imprint"), ("textbox", "Weight"), ("button", "Add"),
                                        ("clickable", "Strength")])
        assert "Routines" in str(before.headings) + before.text and "Strength" in before.text and "cursor" not in before.text
        by = {e.name: e.id for e in before.elements}
        driver.act(Action("type", "weight", element=by["Weight"], text="45"), before)
        driver.act(Action("click", "add", element=by["Add"]), before)
        after = driver.observe()
        assert driver._page.evaluate(_QUIET_JS) != quiet
        browser.close()
    assert "Added" in after.text and next(e.value for e in after.elements if e.name == "Weight") == "45"
    assert after.fingerprint() != before.fingerprint()
