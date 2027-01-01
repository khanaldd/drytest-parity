"""The driver through the helper that stays on the device (drivers/android_agent.py), and without it when it fails."""

import dataclasses
import socket
import struct
import threading
import time
from pathlib import Path

import pytest

from parity.drivers.android import tap_point
from parity.drivers.android_agent import AgentLink, LinkError, Reading, Refused
from parity.errors import ActionError
from parity.drivers.android_look import with_spots
from parity.loop import Limits, run_steps
from parity.models import Action, Observation, UiElement
from parity.tarpit import LoopGuard
from test_android import PKG, FakeAdb, driver_with, hierarchy, node

NAME = "[40,200][1040,320]"


class FakeLink:
    """A device with one text field and one button, seen through the helper."""

    tap_lost = False

    def __init__(self, takes_text=True, shows=lambda text: text, focus=True):
        self.value, self.focused, self.sent, self.stopped, self.dead = "", False, [], False, False
        self.takes_text, self.shows, self.focus = takes_text, shows, focus

    def xml(self):
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
            "android.widget.EditText", NAME, text=self.shows(self.value), hint="Name", focusable=True, focused=self.focused)
            + node("android.widget.Button", "[40,640][1040,760]", text="Save", clickable=True)))

    def observe(self, *waits):
        if self.dead:
            raise LinkError("closed")
        return Reading(True, False, f"{PKG}/.Main", self.xml(), "")

    def where(self):
        return f"{PKG}/.Main", False

    def tap(self, x, y):
        if self.dead or self.tap_lost:
            raise LinkError("closed")
        self.sent.append(("tap", x, y))
        self.focused = self.focus and y < 400

    def key(self, code):
        self.sent.append(("key", code))

    def set_text(self, bounds, text):
        self.sent.append(("set", bounds, text))
        if not self.takes_text:
            raise Refused("the field takes no text")
        self.value = text

    def screenshot(self, path):
        """This phone gives no picture; the driver then goes on without one."""

    def finish_shot(self):
        pass

    def stop(self):
        self.stopped = True


def linked(link):
    adb = FakeAdb(dumps=[link.xml()] * 12)
    driver = driver_with(adb)
    driver._link = link
    return driver, adb


def test_a_text_is_put_in_at_once_and_read_back():
    link = FakeLink()
    driver, adb = linked(link)
    obs = driver.observe()
    field = next(e for e in obs.elements if e.role == "textbox")
    driver.act(Action("type", "name", element=field.id, text="Café 90"), obs)
    assert link.value == "Café 90" and driver.typed_check == "verified"
    assert not [c for c in link.sent if c[0] == "key"] and not [c for c in adb.calls if "input" in str(c)]


def test_nothing_is_written_while_the_field_has_no_focus():
    link = FakeLink(focus=False)
    driver, _ = linked(link)
    obs = driver.observe()
    assert driver._type_direct(next(e for e in obs.elements if e.role == "textbox"), "90") is False
    assert not [s for s in link.sent if s[0] == "set"]


def test_a_field_that_takes_no_text_this_way_is_left_to_the_keys():
    link = FakeLink(takes_text=False)
    driver, _ = linked(link)
    obs = driver.observe()
    link.focused = True
    assert driver._type_direct(next(e for e in obs.elements if e.role == "textbox"), "90") is False


def test_a_formatted_value_is_named_as_such():
    link = FakeLink(shows=lambda t: t and "$" + t + ".00")
    driver, _ = linked(link)
    obs = driver.observe()
    link.focused = True
    assert driver._type_direct(next(e for e in obs.elements if e.role == "textbox"), "145")
    assert driver.typed_check == "shown_differently"


def test_a_lost_helper_is_stopped_before_the_old_reading_and_a_lost_tap_is_not_repeated():
    link = FakeLink()
    driver, _ = linked(link)
    obs = driver.observe()
    link.tap_lost = True
    save = next(e for e in obs.elements if e.name == "Save")
    with pytest.raises(ActionError, match="not known whether the tap"):
        driver.act(Action("click", "save", element=save.id), obs)
    assert link.stopped and driver._link is None and "stopped" in driver.agent_note
    assert any(e.name == "Save" for e in driver.observe().elements)


def test_a_wide_switch_row_is_tapped_on_the_switch():
    row = UiElement(1, "switch", "Mark Paid Track the expense", bounds=(66, 1862, 1014, 1988))
    x, y = tap_point(row, [row])
    assert x > 888 and 1862 < y < 1988
    small = UiElement(1, "switch", "Wi-Fi", bounds=(900, 100, 1000, 160))
    assert tap_point(small, [small]) == (950, 130)


def test_the_picture_is_saved_in_the_background_and_the_order_of_answers_is_kept(tmp_path):
    server = socket.create_server(("127.0.0.1", 0))

    def serve():
        for _ in range(2):
            threading.Thread(target=answer, args=(server.accept()[0],), daemon=True).start()

    def answer(link):
        def send(data):
            link.sendall(struct.pack(">I", len(data)) + data)
        for line in link.makefile("r", encoding="utf-8"):
            if line.startswith("shot"):
                send(b"OK")
                send(b"\x89PNG picture")
            elif line.startswith("observe"):
                send("OK idle=1 keyboard=1 activity=a/.B\x01<x/>\x01[0,0][1,1]\tFilter\x01\x01\x01[2,2][9,9]\tBuy milk\n".encode())
            elif line.startswith("where"):
                send(b"OK keyboard=0 activity=a/.B")
            elif line.startswith("tap"):
                send(b"ERR refused")
            else:
                send(b"OK")

    class Adb:
        removed = []

        def run(self, *args, **kw):
            if args[:2] == ("forward", "--remove"):
                self.removed.append(args[2])
            return str(server.getsockname()[1]) if args[0] == "forward" else ""

        def start(self, *args):
            class Process:
                def poll(self): return None
                def wait(self, timeout=None): return 0
            return Process()

    threading.Thread(target=serve, daemon=True).start()
    link = AgentLink(Adb(), Path("x.dex"), "/data/x.dex")
    link.start()
    reading = link.observe(1, 2, 3)
    assert (reading.idle, reading.keyboard, reading.location, reading.xml) == (True, True, "a/.B", "<x/>")
    assert (reading.said, reading.beyond, reading.parts) == ("", "", "[2,2][9,9]\tBuy milk\n")
    assert reading.tips.endswith("Filter") and link.where() == ("a/.B", False)
    for n in range(3):
        link.screenshot(tmp_path / f"{n}.png")
    with pytest.raises(Refused, match="refused"):
        link.tap(1, 2)
    link.stop()
    assert all((tmp_path / f"{n}.png").read_bytes() == b"\x89PNG picture" for n in range(3)) and Adb.removed
    server.close()


def test_a_field_that_moves_with_the_keyboard_is_found_again():
    # Invoice Ninja's time sheet slid up 820 pixels between the two: the keys were used, 5 s a time (2026-12-21).
    link = FakeLink()
    driver, _ = linked(link)
    obs = driver.observe()
    link.focused, real, tries = True, link.set_text, []

    def moving(bounds, text):
        tries.append(bounds)
        if len(tries) == 1:
            raise Refused("no such field")
        real(bounds, text)

    link.set_text = moving
    assert driver._type_direct(next(e for e in obs.elements if e.role == "textbox"), "90")
    assert len(tries) == 2 and link.value == "90" and driver.typed_check == "verified"


def test_a_field_cut_off_at_the_bottom_is_moved_up_first():
    class Edge(FakeLink):
        top = 2300

        def xml(self):
            box = f"[40,{self.top}][1040,{min(self.top + 120, 2400)}]"
            return hierarchy(node("android.widget.ScrollView", "[0,0][1080,2400]", scrollable=True, children=node(
                "android.widget.EditText", box, text=self.value, hint="Task Rate", focusable=True, focused=self.focused)))

        def swipe(self, x1, y1, x2, y2, ms):
            self.sent.append(("swipe", y1 - y2))
            self.top -= y1 - y2

        def tap(self, x, y):
            self.sent.append(("tap", x, y))
            self.focused = y < 2300  # at the very bottom a tap gave it no focus

    link = Edge()
    driver, _ = linked(link)
    driver._size = (1080, 2400)
    obs = driver.observe()
    assert obs.can_scroll
    driver.act(Action("type", "rate", element=obs.elements[0].id, text="90"), obs)
    assert link.value == "90" and [s[0] for s in link.sent] == ["swipe", "tap", "set"]


class Wheel(FakeLink):
    """Android's number wheel: typed text shows at once, and the wheel takes it over with Enter."""

    def __init__(self):
        super().__init__()
        self.value, self.number = "23", "23"

    def xml(self):
        return hierarchy(node("android.widget.NumberPicker", "[40,100][1040,420]", children=node(
            "android.widget.EditText", NAME, text=self.value, rid="android:id/numberpicker_input", focusable=True,
            focused=self.focused)))

    def key(self, code):
        super().key(code)
        if code == 66:
            self.number = self.value


def test_a_number_typed_into_a_wheel_is_committed_with_enter_once():
    for submit in (False, True):
        link = Wheel()
        driver, _ = linked(link)
        obs = driver.observe()
        field = next(e for e in obs.elements if e.role == "textbox")
        driver.act(Action("type", "day", element=field.id, text="30", submit=submit), obs)
        assert link.number == "30" and [c for c in link.sent if c[0] == "key"] == [("key", 66)]


def test_a_short_message_of_the_app_is_kept_until_the_next_step():
    """A toast stands in no window's tree, and is gone before the screen has settled (MoneyBuster, 2026-12-22)."""
    class Toast(FakeLink):
        said = f"{PKG}\tAt least  one member is needed "

        def observe(self, *waits):
            return dataclasses.replace(super().observe(), said=self.said)

    driver, _ = linked(link := Toast())
    screen = driver.observe()
    assert driver.said == "At least one member is needed"
    link.said = "com.example.other\tDownload finished"
    driver.act(Action("click", "Save", element=1), screen)
    driver.observe()
    assert driver.said == ""


def guests(value, focused=False):
    return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
        "android.widget.MultiAutoCompleteTextView", "[127,1091][1017,1363]", text=value, hint="Guests", clickable=True,
        focusable=True, focused=focused)))


@pytest.mark.parametrize("value, focused, text, typed", [
    ("", True, "alice@example.com, bob@example.com", ["alice@example.com, ", "bob@example.com, "]),
    ("&lt;alice@example.com&gt;, ", False, "bob@example.com", ["bob@example.com, "]),
    ("&lt;alice@example.com&gt;, ", True, "alice@example.com, bob@example.com", ["bob@example.com, "]),
    ("alice@example.com", True, "bob@example.com", [", ", "bob@example.com, "]),
    ("&lt;alice@example.com&gt;, ", True, "Alice@example.com", []),
])
def test_a_field_with_several_entries_gets_one_more(value, focused, text, typed):
    """The second guest replaced the first in Etar, whatever the agent tried (etar-2197, 2026-12-22)."""
    adb = FakeAdb(dumps=[guests(value, focused)] + [guests(value, True)] * 12)
    driver = driver_with(adb)
    screen = driver.observe()
    field = screen.elements[0]
    assert field.several and "typing adds to them" in field.describe()
    driver.act(Action("type", "add a guest", element=field.id, text=text, submit=True), screen)
    calls = [" ".join(call) for call in adb.calls]
    assert [c.split("input text ", 1)[1].strip("'").replace("%s", " ") for c in calls if "input text " in c] == typed
    assert not [c for c in calls if "keyevent 67" in c or "keycombination 113 29" in c]  # nothing is deleted
    taps = [c for c in calls if "input tap" in c]
    assert taps == ([] if focused or not typed else taps[:1]) and (not taps or taps[0].endswith("1005 1351"))


# ----- a control out of view -----

class LongForm(FakeLink):
    """A form whose Save button is below what is shown; `reaches`: whether the application scrolls to it."""

    def __init__(self, reaches=True, comes=True):
        super().__init__()
        self.reaches, self.comes, self.down = reaches, comes, False

    def xml(self):
        save = node("android.widget.Button", "[40,1900][1040,2020]", text="Save", clickable=True) if self.down else ""
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
            "android.widget.EditText", NAME, text=self.value, hint="Name", focusable=True, focused=self.focused) + save))

    def observe(self, *waits):
        beyond = "" if self.down else "N\tdown\tandroid.widget.Button\tce\tSave\t\t\t\t\n"
        return dataclasses.replace(super().observe(*waits), beyond="A\t[0,0][1080,2400]\tf\tScrollView\n" + beyond)

    def show(self, number, label):
        self.sent.append(("show", number, label))
        if not self.reaches:
            raise Refused("the application does not bring it into view")
        self.down = self.comes

    def swipe(self, x1, y1, x2, y2, ms):
        self.sent.append(("swipe", y1 - y2))


def press_save(link):
    driver, _ = linked(link)
    obs = driver.observe()
    save = next(e for e in obs.elements if e.name == "Save")
    assert save.beyond == "down" and save.bounds is None
    driver.act(Action("click", "save", element=save.id), obs)
    return driver


def test_a_control_out_of_view_is_scrolled_to_and_then_tapped():
    link = LongForm()
    driver = press_save(link)
    assert [c for c in link.sent if c[0] in ("show", "tap")] == [("show", 0, "Save"), ("tap", 540, 1960)]
    assert driver.brought == 1


@pytest.mark.parametrize("link", [LongForm(reaches=False), LongForm(comes=False)])
def test_a_control_that_cannot_be_brought_into_view_is_not_tapped(link):
    with pytest.raises(ActionError, match="scroll down to it first"):
        press_save(link)
    assert not [c for c in link.sent if c[0] == "tap"]


# ----- a screen that is still being built -----

class SlowStart(FakeLink):
    """After the tap on Save the app shows a bare screen for `bare` readings, then its list."""

    def __init__(self, bare):
        super().__init__()
        self.bare, self.reads = bare, 0

    def xml(self):
        if not self.sent:
            return super().xml()
        self.reads += 1
        inside = "" if self.reads <= self.bare else node("android.widget.Button", "[40,640][1040,760]", text="Add", clickable=True)
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
            "android.widget.TextView", "[0,0][1080,90]", text="Sending test request") + inside))


def after_save(link, clock):
    driver, _ = linked(link)
    obs = driver.observe()
    driver.act(Action("click", "save", element=next(e.id for e in obs.elements if e.name == "Save")), obs)
    link.reads, began = 0, clock[0]
    return driver, driver.observe(), clock[0] - began


@pytest.fixture
def clock(monkeypatch):
    now = [100.0]

    def tick():
        now[0] += 0.05
        return now[0]
    monkeypatch.setattr("parity.drivers.android.time.monotonic", tick)
    return now


def test_a_new_screen_with_nothing_to_act_on_is_read_on(clock):
    _, obs, _ = after_save(SlowStart(bare=6), clock)
    assert [e.name for e in obs.elements] == ["Add"]


def test_an_app_that_stays_bare_is_waited_for_once(clock):
    driver, obs, first = after_save(SlowStart(bare=10_000), clock)
    assert not obs.elements and 3.9 <= first <= 5
    driver._last_shown, began = "another screen", clock[0]
    assert not driver.observe().elements and clock[0] - began < 1


def test_a_tap_misses_a_bar_that_floats_over_the_element():
    def box(number, *bounds):
        return UiElement(id=number, role="clickable", name=str(number), bounds=bounds)
    photo, neighbour = box(1, 360, 1995, 720, 2355), box(2, 0, 1995, 360, 2355)
    bar = [box(3, 80, 2145, 185, 2257), box(4, 580, 2149, 790, 2254), box(5, 803, 2149, 1012, 2254)]
    x, y = tap_point(photo, [neighbour, photo, *bar])
    assert 360 < x < 720 and 1995 < y < 2145
    assert tap_point(photo, [neighbour, photo]) == (540, 2175)  # no bar: its middle
    row = box(6, 0, 400, 1080, 560)  # a row's own buttons are no bar
    assert tap_point(row, [row, box(7, 30, 430, 130, 530), box(8, 950, 430, 1050, 530)]) == (540, 480)


class Login(FakeLink):
    """A server address that the app checks after Enter: the next field comes only after `late` more readings."""

    def __init__(self, late, example):
        super().__init__()
        self.late, self.reads, self.example = late, None, example

    def key(self, code, meta=0):
        super().key(code)
        if code == 66:
            self.reads = 0

    def observe(self, *waits):
        if self.reads is not None:
            self.reads += 1
        return super().observe(*waits)

    def xml(self):
        account = node("android.widget.EditText", "[40,800][1040,920]", hint="Username", focusable=True)
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
            "android.widget.EditText", NAME, text=self.value, focusable=True, focused=self.focused,
            hint="Server" if self.value else "Server" + self.example)
            + (account if self.reads is not None and self.reads > self.late else "")))


@pytest.mark.parametrize("example", ["", " http://192.168.1.50:8000"])  # shown, and in the name, while the field is empty
@pytest.mark.parametrize("late, submit, listed", [(4, True, True), (10_000, True, False), (10_000, False, False)])
def test_after_enter_the_app_gets_a_moment_to_show_something_new(clock, late, submit, listed, example):
    link = Login(late, example)
    driver, _ = linked(link)
    obs = driver.observe()
    driver.act(Action("type", "server", element=obs.elements[0].id, text="http://10.0.2.2:1", submit=submit), obs)
    began = clock[0]
    seen = driver.observe()
    assert {e.name for e in seen.elements} - {e.name for e in obs.elements} >= ({"Server"} if example else set())
    assert ("Username" in [e.name for e in seen.elements]) == listed
    waited = clock[0] - began
    assert 1.4 <= waited <= 2.2 if submit and not listed else waited < 1.4
    began = clock[0]
    driver._last_shown = "another screen"
    driver.act(Action("wait", "look again"), driver.observe())
    assert driver._entered is None


class Sleeper(FakeLink):
    """A Flutter field: with its keyboard closed it says it has the focus and shows a new text, but the application gets
    neither the text nor Enter."""

    def __init__(self, box=NAME, opens=True):
        super().__init__()
        self.box, self.opens, self.keyboard, self.held, self.entered = box, opens, False, "", []

    def xml(self):
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
            "android.widget.EditText", self.box, text=self.value, hint="Server", focusable=True, focused=self.focused)))

    def where(self):
        return f"{PKG}/.Main", self.keyboard

    def tap(self, x, y):
        self.sent.append(("tap", x, y))
        self.focused, self.keyboard = True, self.opens

    def key(self, code, meta=0):
        super().key(code)
        if code == 4:
            self.keyboard = False
        elif code == 66 and self.keyboard:
            self.entered.append(self.held)

    def set_text(self, bounds, text):
        super().set_text(bounds, text)
        if self.keyboard:
            self.held = text


def test_a_field_whose_keyboard_was_closed_is_tapped_before_it_gets_a_text_or_enter():
    link = Sleeper()
    driver, _ = linked(link)
    for text, submit in (("one", False), ("two", True)):
        obs = driver.observe()
        driver.act(Action("type", "server", element=obs.elements[0].id, text=text, submit=submit), obs)
        assert link.held == text and driver.typed_check == "verified"
    assert link.entered == ["two"] and len([s for s in link.sent if s[0] == "tap"]) == 2
    driver._hide_keyboard()
    driver.act(Action("press", "confirm", text="Enter"), driver.observe())
    assert link.entered == ["two", "two"]
    taps = len([s for s in link.sent if s[0] == "tap"])
    obs = driver.observe()
    driver.act(Action("type", "again", element=obs.elements[0].id, text="three", submit=True), obs)
    assert link.entered[-1] == "three" and len([s for s in link.sent if s[0] == "tap"]) == taps  # its keyboard is open


@pytest.mark.parametrize("link, taps", [(Sleeper("[0,0][1080,2400]"), 0), (Sleeper(opens=False), 1)])
def test_a_field_as_large_as_the_screen_is_not_tapped_and_a_missing_keyboard_does_not_hold_the_run_up(clock, link, taps):
    link.focused = True
    driver, _ = linked(link)
    obs, began = driver.observe(), clock[0]
    driver.act(Action("type", "date", element=obs.elements[0].id, text="12/06/2026"), obs)
    assert link.value == "12/06/2026" and len([s for s in link.sent if s[0] == "tap"]) == taps and clock[0] - began < 4


class Page(FakeLink):
    """A screen with a button at its top; `answers`: a key moves it."""

    def __init__(self, answers):
        super().__init__()
        self.answers, self.moved = answers, 0

    def xml(self):
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
            "android.widget.Button", "[40,100][1040,200]", text=f"Part {self.moved}", clickable=True)))

    def key(self, code):
        self.sent.append(("key", code))
        self.moved += self.answers


@pytest.mark.parametrize("answers,key,swipes", [(False, "PageDown", True), (True, "PageDown", False), (False, "ArrowRight", False)])
def test_a_page_key_that_changes_nothing_is_followed_by_a_swipe(answers, key, swipes):
    """PageDown did nothing in 10 of 10 tries on phones, each a step of the run (2026-12-22)."""
    link = Page(answers)
    driver, _ = linked(link)
    swiped = []
    driver._swipe = lambda *place: swiped.append(place)
    driver.act(Action("press", "go on", text=key), driver.observe())
    assert [c[0] for c in link.sent] == ["key"] and bool(swiped) == swipes


class ReaderPage(FakeLink):
    """A reader whose controls come up only after a tap on its page, as Komelia's."""

    def __init__(self):
        super().__init__()
        self.bar = False

    def xml(self):
        bar = node("android.widget.Button", "[900,60][1040,180]", text="Reader settings", clickable=True) if self.bar else ""
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=bar))

    def tap(self, x, y):
        self.sent.append(("tap", x, y))
        self.bar = self.bar or 800 < y < 1600


@pytest.mark.parametrize("kind", ["click", "long_press"])
@pytest.mark.parametrize("run_memory", [False, True])
def test_a_place_of_the_page_goes_through_the_whole_loop(monkeypatch, tmp_path, kind, run_memory):
    """The first run that tapped such a place ended with a crash after the step: only the driver had been tested
    (komelia-109, 2026-12-22)."""
    monkeypatch.setenv("PARITY_TASK", "report")
    link = ReaderPage()
    driver, _ = linked(link)
    monkeypatch.setattr("parity.drivers.android.picture_signature", lambda *a: "one page")
    driver._adb.run_bytes = lambda *a, **k: b""
    driver._swipe = lambda *place: link.tap(*place[:2])
    driver._dump = link.xml
    driver._seen_elements = True  # an app's very first screen is waited for longer
    monkeypatch.setattr("parity.drivers.android.LOADING_WAIT_S", 0.0)
    monkeypatch.setattr("parity.drivers.android.UNCHANGED_WAIT_S", 0.0)
    monkeypatch.setattr("parity.drivers.android.PLACE_WAIT_S", 0.0)
    seen = []

    class Policy:
        name, hint, planned = "scripted", 0, ()

        def next_action(self, ctx):
            seen.append(ctx.observation)
            place = next((e for e in ctx.observation.spots if "middle" in e.name), None)
            if ctx.observation.elements:
                return Action("done", "finished", reason="the controls are shown")
            return Action("wait", "look") if len(seen) == 1 else Action(kind, "show the controls", element=place.id)

    result = run_steps(driver=driver, policy=Policy(), goal="open the reader's settings", hints=[], limits=Limits(8, 4, 0),
                       log=lambda _: None, run_memory=run_memory, free_values=True)
    step = next(s for s in result.steps if s.action["type"] == kind)
    assert step.target == {"role": "place", "name": "the middle of the page", "nth": 0} and step.changed
    assert ("tap", 540, 1200) in link.sent and seen[-1].elements[0].name == "Reader settings"


def test_a_tap_on_the_page_without_effect_is_refused_the_second_time():
    page = with_spots(Observation("android", "app", "", (), "", picture="one"), (1080, 2400))
    guard, tap = LoopGuard(), Action("click", "show the controls", element=page.spots[0].id)
    assert guard.refuse(page, tap) is None
    guard.record(1, page, tap, page, False)
    assert "REFUSED" in guard.refuse(page, tap)
    assert guard.refuse(page, Action("click", "next page", element=page.spots[2].id)) is None


@pytest.mark.parametrize("late,waits", [(1, True), (3, True), (99, False)])
def test_a_page_that_answers_late_is_tapped_once_and_waited_for(monkeypatch, late, waits):
    """Komelia's reader answers a tap only 3.3 s after it opened; a second tap takes the answer back (12 of 12 tries on the
    phone, 2026-12-22). A notice that goes away by itself is no answer."""
    monkeypatch.setattr("parity.drivers.android.PLACE_WAIT_S", 1.0)
    monkeypatch.setattr("parity.drivers.android.picture_signature", lambda *a: "one page")

    class Late(ReaderPage):
        reads = 0

        def xml(self):
            if self.sent:
                self.reads += 1
                self.bar = self.reads > late
            if self.bar or self.sent:
                return super().xml()
            return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
                "android.view.View", "[0,2180][1080,2400]", desc="Left to right", clickable=True)))

        def tap(self, x, y):
            self.sent.append(("tap", x, y))

    link = Late()
    driver, _ = linked(link)
    driver._adb.run_bytes = lambda *a, **k: b""
    driver._seen_elements = True
    page = driver.observe()
    driver._sleep = lambda seconds: time.sleep(seconds / 10)
    driver.act(Action("click", "show the controls", element=page.spots[0].id), page)
    assert len(link.sent) == 1 and link.bar == waits


class Suggesting(FakeLink):
    """A search field whose rows show only while the keyboard is open (wger's "Search exercise to add")."""

    label, stays, rows = "Search exercise to add", False, ("Barbell Hack Squats",)

    def __init__(self):
        super().__init__()
        self.keyboard = False

    def xml(self):
        rows = self.rows if self.value and (self.keyboard or self.stays) else ()
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
            "android.widget.EditText", NAME, text=self.value, hint=self.label, focusable=True, focused=self.focused)
            + "".join(node("android.view.View", f"[40,{400 + 150 * i}][1040,{540 + 150 * i}]", desc=row, clickable=True)
                      for i, row in enumerate(rows))))

    def where(self):
        return f"{PKG}/.Main", self.keyboard

    def tap(self, x, y):
        super().tap(x, y)
        self.keyboard = self.focused

    def key(self, code):
        super().key(code)
        self.keyboard = self.keyboard and code != 4


def _search(link, text="Squats"):
    driver, _ = linked(link)
    obs = driver.observe()
    driver.act(Action("type", "find it", element=next(e.id for e in obs.elements if e.role == "textbox"), text=text), obs)
    return [e.name for e in driver.observe().elements if e.role != "textbox"], [c[0] for c in link.sent]


def test_a_list_of_suggestions_that_closed_with_the_keyboard_is_opened_again():
    link = Suggesting()  # wger-1149, by hand, 2026-12-24
    rows, sent = _search(link)
    assert rows == ["Barbell Hack Squats"] and link.keyboard and link.value == "Squats"
    assert sent == ["tap", "set", "key", "tap"]


@pytest.mark.parametrize("change", [dict(stays=True), dict(rows=()), dict(rows=("Bench Press",)), dict(label="Title")])
def test_the_keyboard_stays_closed_when_no_suggestion_was_lost(change):
    link = Suggesting()
    for key, value in change.items():
        setattr(link, key, value)
    _, sent = _search(link)
    assert sent == ["tap", "set", "key"] and not link.keyboard


class AsksItsServer(FakeLink):
    """A list whose row was tapped: the next page comes when the server has answered, and nothing says so until then."""

    def __init__(self, answer_s):
        super().__init__()
        self.answer_s, self.tapped_at = answer_s, None

    def xml(self):
        if self.tapped_at is not None and time.monotonic() - self.tapped_at >= self.answer_s:
            return hierarchy(node("android.widget.Button", "[40,300][1040,420]", text="Edit customer details", clickable=True))
        return super().xml()

    def tap(self, x, y):
        super().tap(x, y)
        self.tapped_at = time.monotonic()


def test_a_tap_whose_answer_comes_from_the_server_is_waited_for(monkeypatch):
    """WooCommerce's customer list: "no visible effect" one second after the tap, and a step was spent on waiting (2026-12-24)."""
    monkeypatch.setattr("parity.drivers.android.UNCHANGED_WAIT_S", 0.1)
    monkeypatch.setattr("parity.drivers.android.TAPPED_WAIT_S", 1.5)
    driver, _ = linked(AsksItsServer(0.7))
    driver._link.focus = False
    obs = driver.observe()
    driver.act(Action("click", "choose the customer", element=next(e.id for e in obs.elements if e.role == "button")), obs)
    assert [e.name for e in driver.observe().elements] == ["Edit customer details"]
    assert driver._tapped is False  # the next look at the same screen does not wait again


def test_only_a_tap_on_a_button_or_row_waits_longer():
    driver, _ = linked(FakeLink())
    obs = driver.observe()
    ids = {e.role: e.id for e in obs.elements}
    for action, longer in ((Action("wait", "look"), False), (Action("click", "into the field", element=ids["textbox"]), False),
                           (Action("click", "save", element=ids["button"]), True)):
        driver.act(action, obs)
        assert driver._tapped is longer, action


class JoinedCard(FakeLink):
    """BeeCount's card: two rows that Flutter reports as one control. Its middle is the line between them, where no touch counts."""

    label = "Cloud Service&#10;Default Mode (Offline)&#10;Sync&#10;Cloud not configured"
    refuses = False

    def __init__(self):
        super().__init__()
        self.opened = self.tap_opens = False

    def xml(self):
        if self.opened:
            return hierarchy(node("android.widget.Button", "[40,300][1040,420]", text="Self-hosted server", clickable=True))
        card = node("android.view.View", "[28,594][1051,911]", desc="CARD", clickable=True).replace("CARD", self.label)
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=card))

    def tap(self, x, y):
        super().tap(x, y)
        self.opened = self.tap_opens

    def press(self, bounds):
        self.sent.append(("press", bounds))
        if self.refuses:
            raise Refused("the control takes no click")
        self.opened = True


def _tap_card(monkeypatch, link):
    monkeypatch.setattr("parity.drivers.android.UNCHANGED_WAIT_S", 0.05)
    monkeypatch.setattr("parity.drivers.android.TAPPED_WAIT_S", 0.2)
    driver, _ = linked(link)
    obs = driver.observe()
    driver.act(Action("click", "open the cloud settings", element=obs.elements[0].id), obs)
    return [e.name for e in driver.observe().elements], [sent[0] for sent in link.sent]


def test_a_control_that_joins_several_rows_gets_its_click_when_the_tap_did_nothing(monkeypatch):
    link = JoinedCard()  # beecount-574, 2026-12-24: 9 taps without an answer, and 97 steps
    names, sent = _tap_card(monkeypatch, link)
    assert names == ["Self-hosted server"] and sent == ["tap", "press"]
    assert link.sent[-1] == ("press", (28, 594, 1051, 911))


def test_no_second_click_when_the_tap_was_answered_or_the_label_is_that_of_one_row(monkeypatch):
    link = JoinedCard()
    link.tap_opens = True
    assert _tap_card(monkeypatch, link) == (["Self-hosted server"], ["tap"])
    row = JoinedCard()
    row.label = "Data Management&#10;Import, export"
    assert _tap_card(monkeypatch, row)[1] == ["tap"]
    refusing = JoinedCard()
    refusing.refuses = True
    names, sent = _tap_card(monkeypatch, refusing)
    assert sent == ["tap", "press"] and names[0].startswith("Cloud Service")  # tried once, then it is no visible effect


def test_a_helper_that_stopped_is_started_again_after_one_reading_without_it(monkeypatch):
    from parity.drivers import android

    link, second = FakeLink(), FakeLink()
    driver, _ = linked(link)
    driver.observe()
    started = []

    def start(self):
        started.append(1)
        self._link, self.agent_note = second, ""
        return True

    monkeypatch.setattr(android.AndroidDriver, "use_agent", start)
    link.dead = True
    assert any(e.name == "Save" for e in driver.observe().elements) and link.stopped and not started  # read with adb
    driver.observe()
    assert driver._link is second and started == [1] and "started again 1 times; stopped: closed" in driver.agent_note
    driver.renewed = android.RENEWALS
    second.dead = True
    driver.observe()
    driver.observe()
    assert driver._link is None and started == [1]  # not for ever


class Stubborn(FakeLink):
    """A keyboard that Back does not close; `arrow`: its own arrow at the bottom left does."""

    def __init__(self, arrow):
        super().__init__()
        self.arrow, self.keyboard = arrow, True

    def where(self):
        return f"{PKG}/.Main", self.keyboard

    def tap(self, x, y):
        self.sent.append(("tap", x, y))
        self.keyboard = self.keyboard and not (self.arrow and x < 200 and y > 2300)

    def swipe(self, x1, y1, x2, y2, ms):
        self.sent.append(("swipe", x1, y1, x2, y2))


@pytest.mark.parametrize("arrow", [True, False])
def test_a_keyboard_that_back_does_not_close_is_never_swiped_across(clock, arrow):
    link = Stubborn(arrow)
    driver, _ = linked(link)
    driver.act(Action("scroll", "look further", direction="down"), driver.observe())
    assert link.sent[0][:2] == ("key", 4) and len([s for s in link.sent if s[0] == "key"]) == 1 and link.sent[1][0] == "tap"
    swipe = next(s for s in link.sent if s[0] == "swipe")
    assert link.keyboard is not arrow and (swipe[2] > 2400 * 0.6 if arrow else max(swipe[2], swipe[4]) < 2400 * 0.6)


class Members(FakeLink):
    """A message field that lists the members of the room for an "@", but only when a key is pressed (Element 1.1)."""

    listing, key_works = False, True

    def xml(self):
        return super().xml().replace("</hierarchy>", node(
            "android.view.View", "[40,900][1040,1040]", text="Mira Holm", clickable=True) + "</hierarchy>") if self.listing else super().xml()

    def set_text(self, bounds, text):
        super().set_text(bounds, text)
        self.listing = False


def _write(link, text):
    driver, _ = linked(link)
    shell = driver._adb.shell

    def pressed(command, **kw):
        if command.startswith("input text "):
            link.sent.append(("letter", command.split()[-1].strip("'")))
            if link.key_works:
                link.value += link.sent[-1][1]
                link.listing = "@" in link.value
        return shell(command, **kw)

    driver._adb.shell = pressed
    obs = driver.observe()
    driver.act(Action("type", "write", element=next(e.id for e in obs.elements if e.role == "textbox"), text=text), obs)
    assert driver.typed_check in ("verified", "shown_differently") and link.value == text
    return [s[-1] for s in link.sent if s[0] in ("set", "letter")], [e.name for e in driver.observe().elements]


@pytest.mark.parametrize("text", ["Hi @Mira", "@", "Ship it #harbour"])
def test_a_name_sign_gets_a_real_key_so_that_the_app_lists_the_names(text):
    typed, shown = _write(Members(), text)
    assert typed == [text[:-1], text[-1]]
    assert ("Mira Holm" in shown) == ("@" in text)


def test_the_agent_is_told_of_the_list_and_an_old_text_is_cleared_first():
    link = Members()
    link.value = "@Mira Holm"
    assert _write(link, "@Mira")[0] == ["", "@Mir", "a"]  # Element lists no names for a text that replaces another one
    driver, _ = linked(Members())
    driver._adb.shell = lambda command, **kw: setattr(driver._link, "listing", True) or ""
    driver._press_last("a")
    assert 'opened a list: "Mira Holm"' in driver.left_app
    driver, _ = linked(Members())
    driver._press_last("m", "Hi @Mira Holm")
    assert "the first name alone" in driver.left_app


def test_a_keyboard_that_opens_again_after_a_text_is_closed_before_the_screen_is_read():
    """Paperless Mobile hid "Test connection" that way (paperless-mobile-120, 2026-12-31)."""
    driver, _ = linked(FakeLink())
    keys, shown = [], [True]
    driver._link.where = lambda: (f"{PKG}/.Main", shown[0])
    driver._key = lambda code: keys.append(code) or shown.__setitem__(0, False)
    driver.observe()
    assert keys == []  # it was not closed by the tool: a person's way to a list under a search field
    driver._keyboard_closed = True
    driver.observe()
    assert keys == [4] and not driver._keyboard_closed


def test_a_lost_key_is_made_good_and_other_texts_go_in_at_once(clock):
    link = Members()
    link.key_works = False
    assert _write(link, "Hi @Mira")[0] == ["Hi @Mir", "a", "Hi @Mira"]
    for text in ("tester@example.test", "10:30", "Hi @Mira ", "@a\nb", "Hi @Zo\u00eb"):
        assert _write(Members(), text)[0] == [text]


class UnderKeyboard(FakeLink):
    """A form whose button is at the bottom, where the keyboard lies when it has opened again."""

    keyboard, top = True, 2200

    def xml(self):
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
            "android.widget.EditText", NAME, text=self.value, hint="Name", focusable=True, focused=True)
            + node("android.widget.Button", f"[40,{self.top}][400,{self.top + 100}]", text="Test connection", clickable=True)))

    def where(self):
        return f"{PKG}/.Main", self.keyboard

    def tap(self, x, y):
        self.sent.append(("comma" if self.keyboard and y > 1500 else "tap", x, y))

    def key(self, code):
        self.sent.append(("key", code))
        self.keyboard = self.keyboard and code != 4


@pytest.mark.parametrize("top, sent", [(2200, [("key", 4), ("tap", 220, 2250)]), (900, [("tap", 220, 950)])])
def test_a_control_under_the_keyboard_is_tapped_after_the_keyboard_is_closed(top, sent):
    link = UnderKeyboard()
    link.top = top
    driver, _ = linked(link)
    obs = driver.observe()
    driver.act(Action("click", "test", element=next(e.id for e in obs.elements if e.name == "Test connection")), obs)
    assert link.sent == sent


def sign_in_form(*fields, top=300, button="Login"):
    """A form as Piwigo draws it: a field has only its grey text as a name, and none once it is filled."""
    return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children="".join(
        node("android.widget.EditText", f"[40,{top + 160 * i}][1040,{top + 120 + 160 * i}]", text=text, hint="" if text else hint, focusable=True)
        for i, (hint, text) in enumerate(fields)) + node("android.widget.Button", "[40,1640][1040,1760]", text=button, clickable=True)))


def test_a_filled_field_keeps_telling_what_it_said_while_it_was_empty():
    link = FakeLink()
    driver, _ = linked(link)
    screen = [("example.piwigo.com", ""), ("Username", ""), ("Password", "")]
    link.xml = lambda: sign_in_form(*screen)
    driver.observe()
    screen[0] = ("example.piwigo.com", "10.0.2.2")
    driver.observe()
    screen[1] = ("Username", "tester")
    link.xml = lambda: sign_in_form(*screen, top=100)  # the keyboard has moved the form up
    server, user, password = [e for e in driver.observe().elements if e.role == "textbox"]
    assert server.name == user.name == "text field" and password.name == "Password"
    assert 'when it was empty it said "example.piwigo.com"' in server.describe() and 'when it was empty it said "Username"' in user.describe()
    link.xml = lambda: sign_in_form(("", "Lunch"), ("", "Noon"), ("", "Cafe"), button="Save event")  # another form
    assert not [e for e in driver.observe().elements if "it said" in e.where]
