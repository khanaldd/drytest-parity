"""A web page drawn as one picture (Komga's web reader, 2026-12-20): turning a page must count as a change. Every
page had looked the same, page turns counted as ineffective and the loop guard stopped the verified website run."""
from io import BytesIO

import pytest

from parity.drivers.web import picture_signature_png
from parity.journeys.recovery import screen_key
from parity.models import Observation


def png(colour, spot=None):
    from PIL import Image
    image = Image.new("RGB", (320, 640), colour)
    if spot:
        for x in range(100, 220):
            for y in range(200, 440):
                image.putpixel((x, y), spot)
    out = BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def test_the_signature_tells_pages_apart_and_ignores_tiny_colour_noise():
    page_one, page_two = png((250, 250, 250), (10, 10, 10)), png((250, 250, 250), (200, 30, 30))
    assert picture_signature_png(page_one) and picture_signature_png(page_one) == picture_signature_png(page_one)
    assert picture_signature_png(page_one) != picture_signature_png(page_two)
    assert picture_signature_png(png((250, 250, 250))) == picture_signature_png(png((251, 249, 250)))
    assert picture_signature_png(b"not a picture") == ""


def test_a_picture_only_page_turn_changes_the_screen_key():
    one = Observation("web", "/book/1/read", "Komga", (), "", picture=picture_signature_png(png((0, 0, 0))))
    two = Observation("web", "/book/1/read", "Komga", (), "", picture=picture_signature_png(png((255, 255, 255))))
    assert screen_key(one) != screen_key(two)


def _browser_page():
    sync_api = pytest.importorskip("playwright.sync_api")
    playwright = sync_api.sync_playwright().start()
    try:
        browser = playwright.chromium.launch()
    except Exception as exc:  # noqa: BLE001 - no browser installed here
        playwright.stop()
        pytest.skip(f"no Chromium: {exc}")
    return playwright, browser, browser.new_page(viewport={"width": 400, "height": 600})


def test_the_browser_reads_a_picture_only_page_by_its_pixels_and_a_listed_page_without():
    from parity.drivers.web import WebDriver

    playwright, browser, page = _browser_page()
    try:
        driver = WebDriver("http://x")
        driver._page = page
        page.set_content("<html><body style='margin:0'><canvas id=c width=400 height=600></canvas><script>"
                         "const g=document.getElementById('c').getContext('2d');g.fillStyle='#123456';"
                         "g.fillRect(0,0,400,600);</script></body></html>")
        first = driver.observe()
        page.evaluate("const g=document.getElementById('c').getContext('2d');g.fillStyle='#f0e0d0';"
                      "g.fillRect(0,0,400,600)")
        second = driver.observe()
        assert not first.elements and first.picture and second.picture and first.picture != second.picture
        assert screen_key(first) != screen_key(second)
        page.set_content("<html><body><button>Read</button></body></html>")
        assert driver.observe().picture == ""
    finally:
        browser.close()
        playwright.stop()
