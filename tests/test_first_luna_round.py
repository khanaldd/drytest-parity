"""What the 53 failed runs of the first round on GPT-6 Luna had in common (2026-12-31), one test per repair."""
import io

import pytest
from helpers import FakeDriver, element
from test_android import FakeAdb, driver_with, hierarchy, node
from test_android_labels import screen as labelled
from test_android_typing import taps, typing

from parity.errors import ActionError
from parity import loop, picture
from parity.bugsign import BugWatch, gate_step, parse_live
from parity.drivers.android import crash_text
from parity.drivers.android_parse import parse_hierarchy
from parity.models import Action, Observation, StepRecord, UiElement
from parity.policy import DecisionContext
from parity.prompts import build_user_prompt
from parity.tarpit import SAME_TAPS, LoopGuard

PKG = "org.example.app"


def step(index, kind, name="", text=None, **more):
    return {"index": index, "action": {"type": kind, **({"text": text} if text is not None else {}), **more},
            "target": {"role": "button", "name": name} if name else None, "error": None}


def rows(*data):
    return {"p": {"status": 200, "data": list(data)}}


# ----- typing -----


def sign_in(up=0, focus=None, values=("", "", "")):
    return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children="".join(
        node("android.widget.EditText", f"[80,{y - up}][1000,{y + 140 - up}]", text=values[i], focusable=True, focused=(focus == i))
        for i, y in enumerate((900, 1100, 1300)))))


def test_fields_without_names_keep_their_order_when_the_keyboard_moves_them():
    # piwigo-166: the form moved up by one field, and the address went into the password.
    fake = FakeAdb(dumps=[sign_in(), sign_in(), sign_in(200, 0)], echo="[80,700][1000,840]")
    driver = typing(fake, "http://10.0.2.2:9", element=0)
    assert fake.typed == "http://10.0.2.2:9" and len(taps(fake)) == 1 and driver.typed_check == "verified"


def test_the_grey_words_of_an_empty_field_are_not_its_text():
    driver = driver_with(FakeAdb(dumps=[sign_in()]))
    empty = UiElement(id=0, role="textbox", name="text field", value="example.com", actions=("type", "click"))
    driver._typing = "http://10.0.2.2:9"
    assert driver._without_grey("http://10.0.2.2:9, example.com /", empty) == "http://10.0.2.2:9"
    assert driver._without_grey("something, example.com /") == "something"  # known from now on
    assert driver._without_grey("example.com") == "" and driver._without_grey("x:9, https:// example.com /") == "x:9"
    assert driver._without_grey("Tea, milk", UiElement(id=0, role="textbox", name="text field", value="milk")) == "Tea, milk"


# ----- what the screen says -----


def test_a_control_with_a_plain_label_shows_what_was_chosen_in_it():
    # dhis2-58142: "Dropdown menu" looked the same before and after the partner was picked.
    shown = labelled(node_("widget.Button", (0, 300, 1080, 400), desc="Dropdown menu", inner=node_("widget.TextView", (10, 310, 500, 390), text="Partner A")))
    assert shown.elements[0].name == "Dropdown menu" and shown.elements[0].value == "Partner A"


def node_(cls, box, text="", desc="", inner="", **_):
    from test_android_labels import node as make
    return make(cls, box, text=text, desc=desc, click=cls.endswith("Button"), inner=inner)


def test_a_nameless_icon_is_told_by_the_words_on_its_line():
    shown = labelled(node_("widget.TextView", (40, 300, 500, 360), text="Test project"), node_("widget.ImageButton", (900, 290, 1000, 370)))
    assert 'on the line of "Test project"' in shown.elements[0].where


def test_the_texts_of_a_page_that_can_be_tapped_as_a_whole_are_shown():
    shown = parse_hierarchy(hierarchy(node("android.view.View", "[0,0][1080,2400]", children=node(
        "android.view.View", "[0,100][1080,2300]", clickable=True,
        children=node("android.widget.TextView", "[40,200][900,260]", text="Week 1: squats")))), PKG)
    assert "Week 1: squats" in shown.text


def test_a_record_that_can_be_held_says_so():
    shown = parse_hierarchy(hierarchy(node("android.view.View", "[0,0][1080,2400]", children=node(
        "android.view.View", "[0,300][1080,400]", desc="Album one", clickable=True, long_clickable=True))), PKG)
    assert "(can be held)" in shown.elements[0].describe()


def test_the_crash_of_the_app_is_kept_from_its_first_line():
    log = "\n".join(["E AndroidRuntime: FATAL EXCEPTION: main", f"E AndroidRuntime: Process: {PKG}, PID: 7", "E AndroidRuntime: java.lang.X: no",
                     *(f"E AndroidRuntime: \tat line{n}" for n in range(200)), "E AndroidRuntime: Caused by: java.lang.Y: why"])
    kept = crash_text(log, PKG)
    assert "java.lang.X: no" in kept and "Caused by: java.lang.Y: why" in kept and "line199" not in kept
    assert crash_text("nothing here", PKG) == "nothing here"


# ----- what the agent is told -----


def page(*names, text=""):
    return Observation(platform="android", location="a", title="t", text=text, elements=tuple(element(i, "button", n) for i, n in enumerate(names)))


def record(index, name, kind="click", changed=True):
    return StepRecord(index=index, intent="", action={"type": kind}, target={"role": "button", "name": name}, location="a", changed=changed)


def test_a_form_filled_with_taps_is_not_called_empty():
    # invoiceninja-234: the item the report is about was added, and the agent was told to leave without saving.
    steps = [record(1, "New Invoice"), record(2, "Consultation")]
    told = loop._unsaved_form(page("Save", "Add"), steps)
    assert "leave this form without saving" not in told and "save it" in told
    assert "entered nothing" in loop._unsaved_form(page("Save", "Add"), steps[:1])


def test_a_tap_that_empties_a_field_is_told():
    def address(value):
        return Observation(platform="android", location="a", title="t", text="", elements=(element(0, "textbox", "Server", value=value),))
    assert loop._emptied(address("http://x"), address("")) == "Server" and loop._emptied(address(""), address("")) == ""


def test_an_icon_without_a_name_is_looked_at_closely_until_it_was_used():
    icon = Observation(platform="android", location="a", title="t", text="", elements=(UiElement(
        id=0, role="button", name="", actions=("click",), where="no label; top right"),))
    used = StepRecord(index=1, intent="", action={"type": "click"}, target={"role": "button", "name": "", "where": "no label; top right"}, location="a")
    assert loop._unknown_icon(icon, []) and not loop._unknown_icon(icon, [used]) and not loop._unknown_icon(page("Open"), [])


def test_the_loop_warning_names_what_was_not_used_yet():
    left = loop._untried(page("Open", "Members"), [record(1, "Open")])
    assert "Members" in left and "Open" not in left


def test_a_pair_of_unnamed_buttons_at_the_bottom_edges_is_told_as_page_turners():
    def notes(*spots, text="25%, Bench Press"):
        return loop._page_turners(Observation(platform="android", location="a", title="t", text=text, elements=tuple(
            UiElement(id=n, role="button", name="", actions=("click",), where=f"no label; x, {a}% across, {d}% down") for n, (a, d) in enumerate(spots))))
    told = notes((6, 5), (94, 5), (6, 95), (94, 95))
    assert set(told) == {2, 3} and "previous" in told[2] and "next" in told[3]
    assert notes((6, 95), (94, 95), text="Free | 16:9 | 3:2") == {}
    assert notes((94, 95)) == {} == notes((6, 95), (50, 95)) == notes((6, 84), (94, 95))


def test_the_loop_warning_also_names_controls_of_the_screens_passed():
    # wger: the page with the unnamed arrow was opened and closed again until the run was stopped, in eight runs (2027-01-01).
    def icon(number, where):
        return UiElement(id=number, role="button", name="", actions=("click",), where=where)
    routine = page("Full body", "Show menu")
    workout = Observation(platform="android", location="a", title="t", text="Bench Press how to do it", elements=(
        icon(0, "no label; top left"), icon(1, "no label; bottom right"), element(2, "button", "25%, Bench Press")))
    closed = StepRecord(index=2, intent="", action={"type": "click"}, target={"role": "button", "name": "", "where": "no label; top left"}, location="a")
    passed = [(1, routine), (2, workout), (3, routine), (4, workout), (5, routine)]
    told = loop._untried_before(passed, routine, [closed], 1)
    assert "bottom right" in told and "top left" not in told and "step 4" in told and "Show menu" not in told
    assert loop._untried_before(passed, routine, [closed], 5) == ""


def test_a_button_that_did_nothing_is_allowed_again_after_the_form_was_filled():
    # thunderbird-11348: Send was refused six times after the recipient had been filled in.
    guard, form = LoopGuard(), page("Send", "To")
    click = Action("click", "send", element=0)
    for n in (1, 2, 3):
        guard.record(n, form, click, form, False)
    assert guard.refuse(form, click)
    guard.record(4, form, Action("type", "to", element=1, text="a@b.c"), page("Send", "To", text="a@b.c"), True)
    assert not guard.refuse(form, click)


def test_a_stepper_pressed_again_and_again_is_mentioned():
    guard = LoopGuard()
    told = []
    for n in range(1, 3 * SAME_TAPS + 1):
        guard.record(n, page("Plus", text=str(n)), Action("click", "more", element=0), page("Plus", text=str(n + 1)), True)
        told.append(guard.often(n))
    assert [n + 1 for n, t in enumerate(told) if t] == [SAME_TAPS, 2 * SAME_TAPS, 3 * SAME_TAPS]


def prompt(goal, platform):
    return build_user_prompt(DecisionContext(goal=goal, observation=page("Open"), history=[], hints=[], feedback="", platform=platform, signin="Use 'x'.",
                                             step_index=1, max_steps=9))


def test_a_report_run_knows_the_day_and_connects_first():
    asked = prompt("BUG REPORT (from a user)", "android")
    assert "TODAY: " in asked and "connect the application to this first" in asked
    assert "TODAY: " not in prompt("Make a note", "android") and "only if the application shows" in prompt("Make a note", "android")


# ----- the rules -----


def test_a_rule_on_something_missing_waits_for_it():
    # fossify-1019: counted five seconds after the save, and the second event arrived later.
    rule = parse_live({"after": [{"click": "save"}], "when": [{"probe": "p", "count": 1}], "hold_s": 20})
    now = [0.0]
    watch = BugWatch(rule, rows(), sleep=lambda s: now.__setitem__(0, now[0] + s))
    answers = iter([rows({"a": 1}), rows({"a": 1}), rows({"a": 1}, {"a": 2})])
    steps = [step(1, "click", "Save")]
    assert watch.after_step(steps, rows({"a": 1})) and not watch.confirm(lambda: next(answers), steps)
    with pytest.raises(ValueError):
        parse_live({"when": [{"probe": "p", "count": 1}], "hold_s": 900})


def test_no_more_entries_than_before_the_step_shows_a_copy_that_failed():
    rule = parse_live({"after": [{"click": "keep both"}], "when": [{"probe": "p", "not_grown": True}]})
    steps = [step(1, "click", "Upload"), step(2, "click", "Keep both")]
    for after, shows in ((rows({"n": 1}), True), (rows({"n": 1}, {"n": 2}), False)):
        watch = BugWatch(rule, rows(), settle_s=0)
        watch.after_step(steps[:1], rows({"n": 1}))
        assert bool(watch.after_step(steps, after)) is shows


def test_a_text_typed_behind_a_mention_is_not_the_agents_own_damage():
    rule = parse_live({"never": [{"type_into": "message", "text": "Mira", "whole": True}], "when": [{"probe": "p", "count": 1}]})
    watch = BugWatch(rule, rows(), settle_s=0)
    assert watch.shows([step(1, "type", "Enter a message", "Mira Holm hello", added=True)], rows({}))
    assert not watch.shows([step(1, "type", "Enter a message", "Mira Holm hello")], rows({}))


def test_the_second_order_of_the_reports_steps_has_its_own_rule():
    rule = parse_live({"after": [{"click": "a"}], "when": [{"probe": "p", "count": 0}],
                       "or": [{"after": [{"click": "b"}], "when": [{"probe": "p", "count": 2}]}]})
    assert gate_step(rule, [step(1, "click", "b")]) == 1
    watch = BugWatch(rule, rows(), settle_s=0)
    assert watch.shows([step(1, "click", "b")], rows({}, {})) and not watch.shows([step(1, "click", "b")], rows())
    with pytest.raises(ValueError):
        parse_live({"when": [{"probe": "p", "count": 0}], "or": [{"when": []}]})


# ----- the picture -----


def test_the_picture_is_small_and_taken_only_when_wanted(monkeypatch):
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (1080, 2400)).save(out, "PNG")

    class Phone(FakeDriver):
        def picture_allowed(self):
            return True

        def screenshot(self, path):
            path.write_bytes(out.getvalue())

    monkeypatch.delenv("PARITY_PICTURE", raising=False)
    assert picture.taker(Phone()) is None
    monkeypatch.setenv("PARITY_PICTURE", "1")
    assert Image.open(io.BytesIO(picture.taker(Phone())())).size == (461, 1024)
    assert picture.taker(FakeDriver()) is None  # a phone that is no emulator is never photographed


@pytest.mark.parametrize("serial,allowed", [("emulator-5554", True), ("R58M12ABCDE", False), ("", False)])
def test_a_phone_without_a_serial_in_the_settings_is_asked_for_it(serial, allowed):
    driver = driver_with(FakeAdb(dumps=[sign_in()]))
    driver._adb.run = lambda *args, **_: serial + "\n"
    assert driver.picture_allowed() is allowed


def test_a_picked_product_beside_a_task_line_still_shows_the_invoice_ninja_bug():
    """Both runs picked the product on the Tasks tab, saved it as a product line and were not counted: they had added a task
    line as well (invoiceninja-234, 2027-01-01)."""
    from pathlib import Path

    from parity import bugsign

    rule = bugsign.load_live(Path(__file__).resolve().parents[1], "invoiceninja-234")
    stored = {"invoices": {"status": 200, "data": [{"line_items.*.type_id": ["1", "2"]}]}}

    def shows(*names: str) -> bool:
        steps = [{"index": n, "action": {"type": "click"}, "target": {"name": name}} for n, name in enumerate(names, 1)]
        return bugsign.BugWatch(rule, {}, settle_s=0).shows(steps, stored)

    assert shows("Tasks Tab 2 of 2", "Add Items", "Consultation $100.00", "Add", "Save")
    assert shows("Tasks (1) Tab 2 of 2", "Add Items", "Products Tab 1 of 3", "Consultation $100.00", "Add", "Save")
    assert not shows("Tasks Tab 2 of 2", "Add Items", "Dismiss", "Add Line", "Add", "Save")
    assert not shows("Tasks Tab 2 of 2", "Add Items", "Dismiss", "Products Tab 1 of 2", "Add Items", "Add", "Save")


def test_a_switch_is_called_by_the_words_of_its_line_not_by_its_name_in_the_code():
    """Findroid's "Offline Mode" was the switch "switchWidget", and the bug's rule never saw it (findroid-406, 2027-01-01)."""
    row = node("android.widget.LinearLayout", "[0,300][1080,450]", clickable=True, children=
               node("android.widget.TextView", "[60,340][600,410]", text="Offline Mode")
               + node("android.widget.Switch", "[900,330][1040,420]", checkable=True, clickable=True,
                      rid="dev.app:id/switchWidget"))
    names = [e.name for e in parse_hierarchy(hierarchy(row), "dev.app").elements if e.role == "switch"]
    assert names == ["Offline Mode"]


def test_a_later_keep_both_that_stores_nothing_shows_the_owncloud_bug():
    from pathlib import Path

    from parity import bugsign

    rule = bugsign.load_live(Path(__file__).resolve().parents[1], "owncloud-4222")

    def files(*names):
        return {"copies": {"status": 200, "data": [{"name": n} for n in names]}}

    def keep(n):
        return {"index": n, "action": {"type": "click"}, "target": {"name": "KEEP BOTH"}}

    watch = bugsign.BugWatch(rule, files(), settle_s=0)
    assert watch.after_step([keep(1)], files("Example (1).odt")) is None  # another file: the copy was stored
    assert watch.after_step([keep(1), keep(2)], files("Example (1).odt"))  # the reported one: none came


@pytest.mark.parametrize("held,text,result", [
    ("Mira Holm", " Hello", "Mira Holm Hello"), ("Mira Holm ", " Hello", "Mira Holm Hello"),
    ("Mira Holm  ", "Mira Holm hello", "Mira Holm  hello"), ("Mira Holm", "Hello", None),
    ("Mira Holm", " ", "Mira Holm "), ("Mira Holm ", " ", "Mira Holm  "),
    ("Mira\u00a0Holm", "Mira Holm hello", "Mira\u00a0Holm hello"), ("Mira\u00a0Holm ", "Mira Holm hello", "Mira\u00a0Holm hello"),
    ("Mira\u00a0Holm ", "Mira Holm ", "Mira\u00a0Holm "), ("\u200bMira Holm", "Mira Holm hello", "\u200bMira Holm hello")])
def test_a_text_with_a_space_before_it_goes_on_behind_a_mention(held, text, result):
    """"type" took the mention away each time, so the report's steps could not be done (nextcloud-talk-5420, 2027-01-01)."""
    from types import SimpleNamespace
    driver = driver_with(FakeAdb(dumps=[sign_in()]))
    field, typed = SimpleNamespace(role="textbox", value=held.strip(), focused=True), []
    driver._check_input = driver._sleep = lambda *_: None
    driver._adb.shell = lambda command, **__: typed.append(" ") or "" if command == "input keyevent 62" else ""

    def keys(count, words, element):  # as the real one: no text of spaces alone
        if not words.strip():
            raise ActionError("cannot type an empty string")
        typed.append(words)
    driver._replace_text = keys
    driver._locate = lambda _: (held + "".join(typed), field, None)
    assert driver._type_on(field, text) is (result is not None)
    assert held + "".join(typed) == (result or held)


@pytest.mark.parametrize("sheet,kept", [(["3. hide the first album"], False), (["3. the album, renamed to .Album"], True)])
def test_a_name_with_only_a_mark_added_is_the_websites_way_and_left_out(sheet, kept):
    from types import SimpleNamespace

    from parity.report_memory import ReportGuide
    part = lambda title, value: SimpleNamespace(title=title, exact=(("Folder name", value),), fields=(), choices=(), picks=())  # noqa: E731
    guide = SimpleNamespace(sheet=sheet, report="hide it", signin="", operations=(part("Make it", "Album a1"), part("Rename it to hide it", ".Album a1")),
                            _own_moment=lambda *_: False)
    text = "\n".join(ReportGuide.exact_card(guide))
    assert '"Album a1"' in text and (".Album a1" in text) is kept and ("to hide it" in text) is kept


def test_the_memory_names_the_reports_action_and_not_the_websites_way_round_it():
    """Les Pas's album was "renamed with a leading dot" on the website; the app refuses that and has Hide (lespas-40, 2027-01-01)."""
    from parity.report_hints import PROMPT
    assert "never what the agent did in its place" in PROMPT


@pytest.mark.parametrize("hides,taps", [(True, 2), (False, 1)])
def test_a_control_that_had_hidden_itself_is_tapped_again_when_it_is_back(hides, taps):
    """A player hides its time line while the agent thinks; the tap only brought it back (findroid-406, 2027-01-01)."""
    line = UiElement(id=0, role="slider", name="00:07", actions=("select",), bounds=(0, 2000, 1080, 2060))
    shown = Observation(platform="android", location="a", title="t", text="", elements=(line,))
    bare = Observation(platform="android", location="a", title="t", text="", elements=(
        UiElement(id=0, role="clickable", name="Show player controls", actions=("click",), bounds=(0, 0, 1080, 2400)),))
    driver, sent = driver_with(FakeAdb(dumps=[sign_in()])), []
    driver._link = object()
    driver._check_input = driver._sleep = lambda *_: None
    driver._screen_size = lambda: (1080, 2400)
    driver._tap = lambda x, y: sent.append((x, y))
    driver.peek = lambda: shown if sent or not hides else bare
    driver._slide(Action("select", "to the end", element=0, text="100%"), shown)
    driver._link = None
    assert len(sent) == taps


def test_a_control_that_emptied_a_field_keeps_that_remark():
    x = UiElement(id=3, role="button", name="", actions=("click",), where="no label; top right")
    seen = Observation(platform="android", location="a", title="t", text="", elements=(x,))
    used = StepRecord(index=1, intent="", action={"type": "click"}, target={"role": "button", "name": "", "where": x.where}, location="a")
    assert loop._clearing(seen, [used]) == {}
    used.cleared = "Server Address"
    assert "Server Address" in loop._clearing(seen, [used])[3]
    assert loop._clearing(Observation(platform="android", location="b", title="t", text="", elements=(x,)), [used]) == {}


def test_a_new_tab_that_shows_nothing_is_left_for_the_tab_before():
    """Paperless's preview of a PDF; the next scroll waited an hour (paperless-mobile-303, 2027-01-01)."""
    from types import SimpleNamespace

    from parity.drivers.web import WebDriver
    driver = WebDriver("http://127.0.0.1:1")
    first, tab = (SimpleNamespace(is_closed=lambda: False, on=lambda *_: None) for _ in range(2))
    driver._watch = lambda page: None
    driver._page = first
    assert not driver._left_dead_tab()
    driver._on_new_page(tab)
    assert driver._page is tab and driver._left_dead_tab() and driver._page is first
    assert "cannot show" in driver._dialogs[-1] and not driver._left_dead_tab()


def test_a_second_try_begins_on_a_clean_server(tmp_path):
    from test_long_journey_scripts import batch
    runner, order = batch.Batch(tmp_path, tmp_path / "batch.log"), []
    outputs = iter(["broken", "RESULT"])
    runner.command = lambda args, timeout_s: (order.append("run"), (0, next(outputs)))[1]
    runner.stage("x", ["./web.sh", "x"], 10, lambda out: "RESULT" in out, clean=lambda: order.append("reset") or "")
    assert order == ["run", "reset", "run"]
    order.clear()
    runner.command = lambda args, timeout_s: (order.append("run"), (0, "broken"))[1]
    runner.stage("x", ["./web.sh", "x"], 10, lambda out: False, clean=lambda: "the server could not be reset")
    assert order == ["run"]
