"""A form field without a linked label is named by the plain text of its own row (Invoice Ninja inv-a, 2026-12-21)."""
import pytest

from parity.drivers.web import _COLLECT_JS

FORM = """<div class="card"><h2>New Project</h2>
  <div class="row"><dt><span>Project Name</span> <span>*</span></dt><dd><div><input value="Website refresh"></div></dd></div>
  <div class="row"><dt>Budgeted Hours</dt><dd><div><input></div></dd></div>
  <div class="row"><dt>Task Rate</dt><dd><div><input></div></dd></div>
  <div class="row"><dt>Public Notes</dt><dd><div><textarea></textarea></div></dd></div>
  <div class="row"><dt>Due</dt><dd><input aria-label="Due date"></dd></div>
  <div class="row"><dt>Range</dt><dd><input><input></dd></div>
  <div class="row"><dt>Token</dt><dd><input name="token"></dd></div>
</div><div><div><input></div></div>"""


def test_unlabelled_fields_take_their_rows_text_and_labelled_ones_keep_their_name():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright.Error as exc:
            pytest.skip(str(exc))
        page = browser.new_page()
        page.set_content(FORM)
        names = [e["name"] for e in page.evaluate(_COLLECT_JS, ["data-parity", 250, []])["elements"]]
        browser.close()
    assert names[:5] == ["Project Name", "Budgeted Hours", "Task Rate", "Public Notes", "Due date"]
    # Two fields share a row: its text cannot say which is which. A field's own name still wins, and a field outside
    # any row gets no name from the form above it.
    assert names[5:] == ["", "", "token", ""]
