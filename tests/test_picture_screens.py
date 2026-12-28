"""Screens that list no controls (an app that draws the screen as one picture) and sideways swipes."""

import struct
from types import SimpleNamespace

from parity.drivers.android import Adb, AndroidDriver, picture_signature
from parity.drivers.android_look import with_spots
from parity.models import SCROLL_DIRECTIONS, Action, Observation, UiElement
from parity.policy import validate_action

PKG = "io.github.snd_r.komelia"
EMPTY_XML = ('<?xml version="1.0" encoding="UTF-8"?><hierarchy rotation="0"><node class="android.widget.FrameLayout" '
             f'package="{PKG}" text="" content-desc="" resource-id="" bounds="[0,0][1080,2400]" clickable="false" '
             'enabled="true" checkable="false" checked="false" scrollable="false" long-clickable="false" '
             'password="false"/></hierarchy>')


def capture(colour, width=40, height=100, clock=(0, 0, 0), header=16):
    """A raw `screencap`: one colour, with the top rows (the status bar) in `clock`'s colour."""
    head = struct.pack("<III", width, height, 1) + (b"\x00" * 4 if header == 16 else b"")
    rows = []
    for y in range(height):
        rgb = clock if y < height * 0.05 else colour
        rows.append(bytes((*rgb, 255)) * width)
    return head + b"".join(rows)


def test_the_picture_signature_sees_a_new_page_but_not_the_clock():
    red, dark_red = (200, 60, 60), (100, 30, 30)
    assert picture_signature(capture(red)) != picture_signature(capture(dark_red))
    assert picture_signature(capture(red, clock=(0, 0, 0))) == picture_signature(capture(red, clock=(255, 255, 255)))
    assert picture_signature(capture(red, header=12)) == picture_signature(capture(red))  # before Android 8
    assert picture_signature(capture(red, header=12)) != ""
    assert picture_signature(b"not a capture") == "" and picture_signature(capture(red)[:-5]) == ""


class Reader:
    """adb for a reader that turns its page on every sideways swipe and lists no controls."""

    def __init__(self):
        self.page = 0
        self.calls = []

    def __call__(self, command, capture_output=True, timeout=None):
        joined = " ".join(command[1:])
        self.calls.append(joined)
        if "uiautomator dump" in joined:
            return SimpleNamespace(returncode=0, stdout=(EMPTY_XML + "UI hierchary dumped to: /dev/tty").encode(),
                                   stderr=b"")
        if joined == "exec-out screencap":
            colour = [(200, 60, 60), (100, 30, 30), (60, 200, 60)][self.page % 3]
            return SimpleNamespace(returncode=0, stdout=capture(colour), stderr=b"")
        if "wm size" in joined:
            return SimpleNamespace(returncode=0, stdout=b"Physical size: 1080x2400\n", stderr=b"")
        if joined.startswith("shell input swipe"):
            self.page += 1
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")


def test_a_turned_page_counts_as_a_change_on_a_screen_without_controls():
    adb = Reader()
    driver = AndroidDriver(Adb(runner=adb), package=PKG, sleep=lambda _s: None, settle_timeout_s=5)
    before = driver.observe()
    assert before.elements == () and before.picture
    assert "draws this screen as one picture" in before.render()
    driver.act(Action("scroll", "next page", direction="right"), before)
    after = driver.observe()
    assert after.fingerprint() != before.fingerprint()  # the loop sees the page turn
    # "right" shows the next page: the finger moves from right to left across the middle.
    assert "shell input swipe 864 1200 216 1200 300" in adb.calls
    driver.act(Action("scroll", "previous page", direction="left"), after)
    assert "shell input swipe 216 1200 864 1200 300" in adb.calls


def test_screens_with_controls_are_not_photographed():
    adb = Reader()
    button = EMPTY_XML.replace('clickable="false"', 'clickable="true"').replace('text=""', 'text="Read"', 1)
    original = adb.__call__

    def with_a_button(command, capture_output=True, timeout=None):
        result = original(command, capture_output, timeout)
        if "uiautomator dump" in " ".join(command[1:]):
            result.stdout = (button + "UI hierchary dumped to: /dev/tty").encode()
        return result

    driver = AndroidDriver(Adb(runner=with_a_button), package=PKG, sleep=lambda _s: None, settle_timeout_s=5)
    observation = driver.observe()
    assert [e.name for e in observation.elements] == ["Read"] and observation.picture == ""
    assert "exec-out screencap" not in adb.calls and "one picture" not in observation.render()
    assert set(SCROLL_DIRECTIONS) == {"up", "down", "left", "right"}


def test_a_page_drawn_as_one_picture_can_be_tapped():
    # Komelia's reader shows its controls only after a tap on its page (komelia-109, 2026-12-22).
    adb = Reader()
    driver = AndroidDriver(Adb(runner=adb), package=PKG, sleep=lambda _s: None, settle_timeout_s=5)
    page = driver.observe()
    assert page.elements == () and [e.name for e in page.spots] == [
        "the middle of the page", "the left side of the page", "the right side of the page"]
    middle = page.spots[0]
    assert f'[{middle.id}] place "the middle of the page"' in page.render()
    tap = Action("click", "show the reader's controls", element=middle.id)
    validate_action(tap, page)
    driver.act(tap, page)
    assert "shell input tap 540 1200" in adb.calls


def test_only_a_screen_that_lists_nothing_in_its_middle_gets_places_to_tap():
    size = (1080, 2400)
    notice = UiElement(0, "clickable", "Paged Left to right", bounds=(0, 2179, 1080, 2400))
    button = UiElement(0, "button", "Save", bounds=(100, 1100, 980, 1300))
    seen = Observation("android", "app", "", (notice,), "")
    with_places = with_spots(seen, size)
    assert [e.id for e in with_places.spots] == [1, 2, 3] and with_places.fingerprint() == seen.fingerprint()
    assert "nothing is listed for the middle of this screen" in with_places.render()
    assert with_places.elements == (notice,)  # they are no controls for anything that reads the screen
    assert not with_spots(Observation("android", "app", "", (button,), ""), size).spots
    assert not with_spots(Observation("android", "app", "", (notice,), "No entries"), size).spots
