"""Faults of the tool itself that failed or misled app runs on 2026-12-21, each shown on the smallest screen."""

from dataclasses import replace

import pytest

from parity.drivers.android import tap_point
from parity.drivers.android_parse import parse_hierarchy
from parity.journeys.ahead import Ahead
from parity.journeys.controller import Controller, screen
from parity.journeys.recovery import JourneyGuard
from parity.models import Action, Observation, UiElement
from parity.policy import parse_decision, validate_action
from test_ahead import item
from test_ahead import screen as shown
from test_android import PKG, hierarchy, node
from test_android_agent import FakeLink, linked


class Growing(FakeLink):
    """A dialog that grows after it was read: its button moves down, one place per reading, then stands still."""

    places = ["[600,1300][800,1400]"]

    def xml(self):
        box = self.places.pop(0) if len(self.places) > 1 else self.places[0]
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
            "android.widget.Button", "[100,100][300,200]", clickable=True)
            + node("android.widget.Button", box, clickable=True)))


def test_a_control_that_moved_since_it_was_read_is_tapped_where_it_is_now():
    link = Growing()
    driver, _ = linked(link)
    obs = driver.observe()
    link.places = ["[600,1400][800,1500]", "[600,1600][800,1700]", "[600,1700][800,1800]"]
    driver.act(Action("click", "save or spend", element=obs.elements[1].id), obs)
    assert [c for c in link.sent if c[0] == "tap"] == [("tap", 700, 1750)]


def test_a_retry_is_refused_only_when_the_control_is_where_it_was():
    def dialog(y):
        return Observation("android", "app", "", (UiElement(0, "button", "", bounds=(600, y, 800, y + 100)),), "")
    tap = Action("click", "save or spend", element=0)
    guard = JourneyGuard(3)
    guard.observe(1, dialog(1300), tap, dialog(1700), "unchanged", True)
    assert not guard.refuse(dialog(1700), tap)
    guard.observe(2, dialog(1700), tap, dialog(1700), "unchanged", True)
    assert "no visible effect" in guard.refuse(dialog(1700), tap)


def test_a_letter_is_shown_to_its_end():
    letter = "Your check-up is booked for 22 May 2025 at 10:30. " * 8 + "There is nothing to pay and no answer is needed."
    for kind, attributes in (("android.widget.TextView", dict(clickable=True)), ("android.widget.EditText", {})):
        obs = parse_hierarchy(hierarchy(node(kind, "[0,100][1080,900]", text=letter, **attributes)), PKG, "app")
        assert "no answer is needed" in screen(obs)


def test_a_plan_ends_when_a_back_button_of_the_app_leads_to_an_unknown_screen():
    form, project, tasks = shown("Back", "Task rate"), shown("Projects", "Website refresh"), shown("Tasks", "New Task")
    for landed, goes_on in ((project, True), (tasks, False)):
        ahead = Ahead()
        ahead.load([item("New Task")], project)
        ahead.load([item("New Task")], form)
        ahead.after(form, Action("click", "Back", element=0), landed, True)
        assert bool(ahead) == goes_on


def test_the_next_decision_is_told_what_the_plan_did():
    songs = shown("Add Tin Roof", "Add Copper Wire", "Done")
    ahead = Ahead()
    ahead.load([item("Add Copper Wire")], songs)
    ahead.after(songs, Action("click", "Add Tin Roof", element=0), songs, True)
    action, _ = ahead.next(songs)
    ahead.after(songs, action, songs, True)
    note = ahead.take_note()
    assert "Add Tin Roof; Click Add Copper Wire" in note and not ahead.take_note()
    ahead.after(songs, Action("click", "Done", element=2), songs, True)
    assert not ahead.take_note()  # one action: the history already says it


def form(name="", goals="", extra=()):
    fields = tuple(UiElement(i, "textbox", label, value=value, actions=("click", "type"))
                   for i, (label, value) in enumerate((("Description", name), ("Goal", goals))))
    return Observation("android", "app", "", (*fields, UiElement(2, "button", "Advanced"), UiElement(3, "button", "Save"),
                                              *extra), "")


def step(controller, n, before, action, after):
    return controller.observe(n, before, action, after, "", False, True)


def test_a_field_that_the_app_emptied_is_reported_until_it_is_filled_again():
    c = Controller("Create a plan named Cut Jan")
    filled = form("Cut Jan")
    fill = Action("type", "name", element=0, text="Cut Jan")
    step(c, 1, form(), fill, filled)
    step(c, 2, filled, Action("click", "advanced", element=2), form())
    assert c.cleared and 'emptied "Description"' in c.last and c.emptied == {"Description": "Cut Jan"}
    step(c, 3, form(), fill, filled)
    assert not c.cleared and not c.emptied


def test_a_saved_form_that_opens_empty_again_is_not_reported():
    c = Controller("Create two plans")
    step(c, 1, form(), Action("type", "name", element=0, text="Cut Jan"), form("Cut Jan"))
    step(c, 2, form("Cut Jan"), Action("click", "save", element=3), form())
    assert not c.cleared and not c.emptied


def test_the_same_text_may_be_typed_for_every_new_record_but_not_over_and_over_in_one():
    c = Controller("Record purchases on the Visa account")
    fill = Action("type", "account", element=0, text="Visa")
    for n in range(4):
        assert not c.refuse(form(), fill)
        step(c, 2 * n + 1, form(), fill, form("Visa"))
        step(c, 2 * n + 2, form("Visa"), Action("click", "save", element=3), replace(form(), title=f"record {n}"))
    for n in range(3):
        step(c, 20 + n, form(), fill, form("Visa"))
    assert "Repeated entry" in c.refuse(form(), fill)


class Covered(FakeLink):
    """An amount field with the currency button in its middle, and a list of suggestions over the form that takes the
    first tap. Built from Waterfly III's form (fin-a and fin-c, 2026-12-21)."""

    listed, amount, focused_amount, opened = True, "", False, False

    def xml(self):
        rows = node("android.widget.EditText", "[60,250][1020,400]", text="Visa payment", hint="Title", focusable=True,
                    focused=not self.focused_amount)
        rows += node("android.widget.EditText", "[60,440][1020,590]", text=self.amount, hint="" if self.amount else "0.00",
                     focusable=True, focused=self.focused_amount)
        rows += node("android.widget.Button", "[446,452][641,578]", text="EUR", clickable=True)
        if self.listed:
            rows += node("android.view.View", "[168,400][859,540]", text="Top up for Visa", clickable=True)
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=rows))

    def tap(self, x, y):
        self.sent.append(("tap", x, y))
        if self.listed:
            self.listed = False
        elif 446 <= x <= 641 and 452 <= y <= 578:
            self.opened = True
        elif 440 <= y <= 590:
            self.focused_amount = True

    def set_text(self, bounds, text):
        self.amount = text


def test_a_text_reaches_its_field_when_the_first_tap_only_closed_a_list():
    link = Covered()
    driver, _ = linked(link)
    obs = driver.observe()
    driver.act(Action("type", "amount", element=next(e.id for e in obs.elements if e.name == "0.00"), text="513.45"), obs)
    assert link.amount == "513.45" and not link.opened and driver.typed_check == "verified"


def test_the_area_around_a_sheet_is_tapped_outside_the_sheet():
    sheet = [UiElement(i, "clickable", name, bounds=(0, 1100 + 150 * i, 1080, 1240 + 150 * i))
             for i, name in enumerate(("Play next", "Rate", "Download", "Add to playlist"), 1)]
    around = UiElement(0, "clickable", "touch outside", bounds=(0, 63, 1080, 2337))
    assert tap_point(around, [around, *sheet])[1] < 1000
    bars = [UiElement(i, "button", "x", bounds=(100 * i, 70, 100 * i + 90, 160)) for i in range(1, 5)]
    assert tap_point(around, [around, *bars]) == (540, 1200)  # a page under a toolbar is still tapped in its middle


def editor(rows):
    from test_android import FakeAdb, driver_with
    xml = hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children="".join(
        node("android.widget.TextView", f"[100,{y}][600,{y + 60}]", text=text) for text, y in rows)
        + node("android.widget.Button", "[700,2000][900,2100]", text="Save", clickable=True)))
    adb = FakeAdb(dumps=[xml] * 8)
    return driver_with(adb), adb


def test_a_row_that_is_only_text_can_be_swiped_by_its_name():
    driver, adb = editor([("Old Radio", 800), ("Copper Wire", 1000), ("Copper Wire", 1200)])
    obs = driver.observe()
    swipe = Action("scroll", "remove the second Copper Wire", direction="left", text="Copper Wire")
    validate_action(swipe, obs)  # also where the screen as a whole does not scroll
    driver.act(swipe, obs)
    assert any("input swipe 918 1230 162 1230" in str(c) for c in adb.calls)
    with pytest.raises(ValueError, match="no row"):
        validate_action(replace(swipe, text="Glass Tide"), obs)
    with pytest.raises(ValueError, match="cannot be scrolled"):
        validate_action(Action("scroll", "look", direction="left"), obs)


def test_a_control_can_be_held():
    driver, adb = editor([("Onions 300 g", 800)])
    obs = driver.observe()
    hold = Action("long_press", "open the item's options", element=obs.elements[0].id)
    validate_action(hold, obs)
    driver.act(hold, obs)
    assert any("input swipe 800 2050 800 2050 900" in str(c) for c in adb.calls)
    said = '{"intent":"hold","action":"long_press","element":0,"text":"","submit":false,"direction":"none","reason":""}'
    assert parse_decision(said).type == "long_press"
    assert parse_decision(said.replace("long_press", "scroll").replace('"text":""', '"text":"Copper Wire"').replace(
        '"none"', '"left"')) == Action("scroll", "hold", text="Copper Wire", direction="left")


def test_a_step_that_was_never_carried_out_does_not_end_a_run_by_itself():
    page = Observation("android", "app", "", (UiElement(0, "button", "Save"),), "")
    guard, tap = JourneyGuard(3), Action("click", "save", element=0)
    said = [guard.observe(n, page, tap, page, "unchanged", True) for n in range(1, 4)]
    assert said[-1][0] == "warn"
    for n in range(4, 7):
        last = guard.observe(n, page, Action("wait", "No valid decision"), page, "failed", False)
    assert last[0] == "stop"  # three in a row do
    guard = JourneyGuard(3)
    for n in range(1, 6):
        guard.observe(n, page, tap, page, "unchanged", True) if n < 4 else None
    assert guard.observe(7, page, Action("wait", "No valid decision"), page, "failed", False) is None


def pictures(folder, *colours):
    from PIL import Image
    for n, colour in enumerate(colours, 1):
        image = Image.new("RGB", (1080, 2400), "white")
        image.paste(colour, (300, 1000, 380, 1080))
        image.save(folder / f"{n}.png")


def test_a_switch_that_only_changes_its_picture_counts_as_changed(tmp_path):
    from shutil import copy
    from test_android import FakeAdb, driver_with
    pictures(tmp_path, "green", "red")
    switch = UiElement(0, "button", "", bounds=(280, 980, 400, 1100))
    driver = driver_with(FakeAdb())
    driver.screenshot = lambda path: copy(tmp_path / "2.png", path)
    assert driver.redrawn(tmp_path / "1.png", switch)
    assert not driver.redrawn(tmp_path / "1.png", replace(switch, role="textbox"))  # a cursor is not a change
    assert not driver.redrawn(tmp_path / "1.png", replace(switch, bounds=(0, 980, 1080, 2200)))  # a small part of it
    shots = iter(("2.png", "1.png"))  # the ripple of the tap has faded by the second picture
    driver.screenshot = lambda path: copy(tmp_path / next(shots), path)
    assert not driver.redrawn(tmp_path / "1.png", switch)
    driver.screenshot = lambda path: None  # no picture
    assert not driver.redrawn(tmp_path / "1.png", switch)


def test_a_switch_may_be_tapped_again_and_the_agent_is_told_what_happened():
    page = Observation("android", "app", "Save/Spend Money", (UiElement(0, "button", ""),), "Saved so far: 250.00")
    tap = Action("click", "Switch to spend", element=0)
    control = Controller("Spend 513.45 from the piggy bank")
    assert control.observe(1, page, tap, page, "", False, True, redrawn=lambda: True)[0] == "redrawn"
    assert "looks different" in control.last and not control.refuse(page, tap)
    assert control.observe(2, page, tap, page, "", False, True, redrawn=lambda: False)[0] == "unchanged"
    assert control.refuse(page, tap)


def test_a_hold_that_only_showed_the_labels_tooltip_is_made_beside_the_label():
    from test_android import FakeAdb, driver_with

    def planner(*more):
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=
                              node("android.view.View", "[374,349][706,681]", desc="Bolognese 12", clickable=True) + "".join(more)))
    tooltip = node("android.view.View", "[440,560][640,620]", desc="Bolognese")
    menu = node("android.view.View", "[300,700][800,800]", desc="Remove Bolognese", clickable=True)
    for opened, holds in ((tooltip, 2), (menu, 1), ("", 1)):
        adb = FakeAdb(dumps=[planner()] * 2 + [planner(opened)] * 4)
        driver = driver_with(adb)
        obs = driver.observe()
        adb.dumps[:] = [planner(), planner(opened)]
        card = next(e for e in obs.elements if e.name == "Bolognese 12")
        driver.act(Action("long_press", "remove the planned meal", element=card.id), obs)
        held = [str(c) for c in adb.calls if "input swipe" in str(c)]
        assert len(held) == holds, (opened, held)
    adb.dumps[:] = [planner(), planner(tooltip)]
    adb.calls.clear()
    driver._hold(card, 540, 515)
    assert "input swipe 423 398 423 398 900" in str(adb.calls[-1])


def test_every_agent_is_told_how_to_swipe_one_row():
    """The action was there and no prompt named it: two runs swiped the middle of the screen, the other way (2026-12-23)."""
    from parity.prompts import SYSTEM_PROMPT, SYSTEM_PROMPT_PILOT, SYSTEM_PROMPT_REPORT
    for prompt in (SYSTEM_PROMPT, SYSTEM_PROMPT_REPORT, SYSTEM_PROMPT_PILOT):
        assert "put the words the row begins with into \"text\"" in prompt and "to swipe for scroll left or right" in prompt
