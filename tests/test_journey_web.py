"""Exercise the same DOM collector used by Playwright against a synthetic long detail card."""
import pytest

from parity.drivers.web import _COLLECT_JS


def test_grouping_long_detail_card():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright.Error as exc:
            pytest.skip(str(exc))
        page = browser.new_page()
        page.set_content("""
          <div class="card-body">
             <h3><span>Rice</span></h3>
             <strong>Stock amount:</strong><span><span>4</span> <span>Bags</span></span>
             <strong>Stock value:</strong><span>$0</span>
             <div>""" + "Long other details " * 30 + """</div>
          </div>
          <div class="card-body"><h3>Oats</h3><strong>Stock amount:</strong><span>7 Bags</span></div>
          <table><thead><tr><th>Product</th><th>Group</th><th>Amount</th><th>Date</th></tr></thead>
          <tbody><tr><td>Eggs</td><td>Food</td><td>8 Eggs</td><td>Never</td></tr>
          <tr><td>Oats</td><td>Food</td><td>4 Bags</td><td>Never</td></tr></tbody></table>
          <div class="invalid-feedback">A due date is required</div>
          <div hidden class="invalid-feedback">Hidden</div>
          <input type="checkbox" required checked aria-label="Never overdue" />
        """)
        data = page.evaluate(_COLLECT_JS, ["data-parity", 250, []])
        assert "Rice Stock amount: 4 Bags" in data["groups"]
        assert "Rice Stock amount: 7 Bags" not in data["groups"]
        assert data["elements"][0]["checked"] and data["elements"][0]["required"]
        assert "A due date is required" in data["alerts"] and "Hidden" not in data["alerts"]
        assert "Eggs 8 Eggs" in data["groups"] and "Eggs 4 Bags" not in data["groups"]
        browser.close()
