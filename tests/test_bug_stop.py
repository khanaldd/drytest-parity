"""The live bug rules (bugsign.py): both APK runs end where the stored data shows the reported bug, and the batch
counts the steps, seconds and tokens to that point (make_bug_folder.bug_point, run_long_journeys.aggregate)."""

import json
import sys
from datetime import timedelta, timezone
from pathlib import Path

import pytest
from helpers import FakeDriver, element, screen

from parity.bugsign import BugWatch, first_match, gate_step, holds, load_live, parse_live, passes
from parity.config import Limits
from parity.loop import run_steps
from parity.models import COMPLETED, Action, RunRecord, StepRecord
from parity.stopping import DataWatch

ROOT = Path(__file__).resolve().parents[1]


def step(index, kind, name="", text=None, error=None):
    return {"index": index, "action": {"type": kind, **({"text": text} if text is not None else {})},
            "target": {"role": "button", "name": name} if name else None, "error": error}


def probe(data, status=200):
    return {"status": status, "data": data}


# ----- the rules -----


def test_every_live_rule_in_the_dataset_can_be_read():
    for path in sorted((ROOT / "dataset").glob("*/signature.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if "live" in data:
            assert load_live(ROOT, path.parent.name) is not None, path.parent.name


def test_malformed_rules_are_refused():
    with pytest.raises(ValueError):
        parse_live({"when": []})
    with pytest.raises(ValueError):
        parse_live({"after": [{"tap": "x"}], "when": [{"probe": "p", "count": 0}]})
    with pytest.raises(ValueError):
        parse_live({"when": [{"probe": "p", "item": [{"field": "a", "op": "is"}]}]})


def test_a_report_may_name_several_ways_to_the_bug():
    # Pinkt #335 (2026-12-23): marked as read from the bookmark's menu, by opening it, or in its editor.
    rules = parse_live({"after_any": [[{"click": "remove from"}], [{"click": "edit"}, {"click": "read later"}]],
                        "when": [{"probe": "p", "count": 1}]})
    assert gate_step(rules, [step(1, "click", "Read later"), step(2, "click", "Edit bookmark")]) is None
    assert gate_step(rules, [step(1, "click", "Edit bookmark"), step(2, "click", "Read later")]) == 2
    assert gate_step(rules, [step(1, "click", "Edit bookmark"), step(2, "click", "Remove from Read Later"), step(3, "click", "Read later")]) == 2
    for bad in ({"after": [], "after_any": [[{"click": "x"}]]}, {"after_any": []}, {"after_any": [[]]}, {"after_any": [{"click": "x"}]}):
        with pytest.raises(ValueError):
            parse_live({**bad, "when": [{"probe": "p", "count": 1}]})


# What the crawl repository's proof read from each server (proved_dataset/<bug>/verdict.json): with the bug, and without it.
PROVED = {
    "squeezer-694": ("alarms", [{"time_s": 540}], [{"time_s": 32400}]),
    "openhab-3530": ("item", {"state": "0.90000004"}, {"state": "1"}),
    "kitshn-352": ("shopping", [{"food.name": "flour"}, {"food.name": "salt"}], [{"food.name": "flour"}, {"food.name": "onion"}]),
    "moememos-399": ("attachments", [{"filename": "a.png"}, {"filename": "a.png", "memo": "memos/x"}], [{"filename": "a.png", "memo": "memos/x"}]),
    "qbitcontroller-108": ("torrents", [{"name": "a", "auto_tmm": False}], [{"name": "a", "auto_tmm": True}]),
    "pinkt-335": ("bookmarks", [{"unread": True, "stored_again_still_unread": 1}], [{"unread": False, "stored_again_still_unread": 0}]),
    "paperless-mobile-120": ("documents", [{"title": "29"}], [{"title": "Kassenbon_2023-02-23_05.29"}]),
    "shiori-49": ("bookmarks", [{"has_archive": False, "asked_archive_is_missing": True}], [{"has_archive": True, "asked_archive_is_missing": False}]),
    "capy-983": ("entries", [{"title": "Parity A", "status": "read", "unread_again": False}, {"title": "Parity B", "status": "unread", "unread_again": True}],
                 [{"title": "Parity A", "status": "read", "unread_again": False}, {"title": "Parity D", "status": "unread", "unread_again": False}]),
    "jtx-1815": ("tasks", [{"list": "parity-dst", "created": "20261224T011837Z", "moved": True, "moved_with_new_date": True}],
                 [{"list": "parity-dst", "created": "20200101T000000Z", "moved": True, "moved_with_new_date": False}]),
    "nextcloud-deck-1887": ("cards", [{"title": "Parity colour card updated", "color": "", "lost_its_color": True}],
                            [{"title": "Parity colour card updated", "color": "FF5733", "lost_its_color": False}]),
    "paperless-mobile-303": ("documents", [{"title": "a", "owner": None, "tags": []}], [{"title": "a", "owner": 3, "tags": []}, {"title": "b", "owner": None, "tags": [1]}]),
}
START = {"openhab-3530": {"state": "0"}, "pinkt-335": [{"unread": True, "stored_again_still_unread": 0}]}


@pytest.mark.parametrize("bug", PROVED)
def test_a_rule_fires_on_the_data_the_proof_read_with_the_bug_and_not_on_the_right_data(bug):
    name, wrong, right = PROVED[bug]
    steps = [step(1, "click", "Remove from Read Later")]
    watch = BugWatch(load_live(ROOT, bug), {name: probe(START.get(bug, []))}, settle_s=0)
    assert not watch.shows(steps, {name: probe(START.get(bug, []))})
    assert not watch.shows(steps, {name: probe(right)})
    assert watch.shows(steps, {name: probe(wrong)})


@pytest.mark.parametrize("bug, probe_name, first, wrong, right", [
    ("grocy-731", "entries", ("click", "Weekend", ""), {"shopping_list_id": 1, "product_id": 1}, {"shopping_list_id": 2, "product_id": 1}),
    ("nextcloud-7925", "shares", ("type", "Name, Federated Cloud ID or email address …", "guest@example.com"),
     {"path": "/Alpha T1", "share_type": 4}, {"path": "/Alpha T1/Beta T1", "share_type": 4}),
])
def test_a_wrong_place_counts_only_after_the_right_one_was_chosen(bug, probe_name, first, wrong, right):
    """An entry on the first list, or a share of the outer folder, is no bug by itself: both can be made on purpose."""
    watch = BugWatch(load_live(ROOT, bug), {probe_name: probe([])}, settle_s=0)
    chosen, sent, other = step(9, *first), step(10, "click", "Scan"), step(9, "click", "Shopping list")
    assert not watch.shows([other, sent], {probe_name: probe([wrong])})
    assert not watch.shows([chosen, sent], {probe_name: probe([right])})
    assert watch.shows([chosen, sent], {probe_name: probe([right, wrong])})


def test_unticked_boxes_count_only_after_one_was_ticked_and_the_card_saved():
    """The card starts without a ticked box, so its stored text shows the bug only after both steps (Deck #1720)."""
    card = lambda ticked: {"cards": probe([{"title": "Parity shopping card", "boxes": 3, "ticked": ticked}])}  # noqa: E731
    watch = BugWatch(load_live(ROOT, "nextcloud-deck-1720"), card(0), settle_s=0)
    ticked, saved = step(6, "click", "Buy milk"), step(8, "click", "Save")
    assert not watch.shows([ticked], card(0)) and not watch.shows([saved, ticked], card(0))
    assert not watch.shows([ticked, saved], card(1))
    assert watch.shows([ticked, saved], card(0))


def test_a_photo_with_a_number_for_a_name_counts_only_after_photos_were_chosen():
    """Les Pas #105: Android's own number of the picture is stored as its file name."""
    stored = lambda *names: {"pictures": probe([{"folder": "lespas/Holiday", "name": n, "size": 1} for n in names])}  # noqa: E731
    watch = BugWatch(load_live(ROOT, "lespas-105"), stored(), settle_s=0)
    chosen = [step(9, "click", "Photo taken on Jan 28, 2023 12:00 PM"), step(10, "click", "Done")]
    assert not watch.shows(chosen, stored()) and not watch.shows(chosen, stored("20230128_120001.jpg", "photo 2.jpg"))
    assert not watch.shows([step(9, "click", "Add photos")], stored("201.jpg"))
    assert watch.shows(chosen, stored("201.jpg", "202.jpg"))


@pytest.mark.parametrize("text, wrong", [("blubb blibli <3 testo", True), ("blubb blibli &lt;3 testo", False), ("<b>fine</b>", False)])
def test_a_raw_less_than_sign_in_the_reply_itself_is_elements_bug(text, wrong):
    """Element #1757: the quoted message before it may hold one, only the reply's own text counts."""
    body = "<mx-reply><blockquote>testo pesto <3 blabla</blockquote></mx-reply>" + text
    room = lambda *texts: {"rooms": probe([{"name": "Parity Room", "messages.chunk.*.content.formatted_body": [*texts, None]}])}  # noqa: E731
    state = room(body)
    assert BugWatch(load_live(ROOT, "element-1757"), room(), settle_s=0).shows([step(12, "click", "Reply")], state) == wrong


def test_vicus_time_counts_as_cleared_only_after_one_was_typed_and_done_was_pressed():
    """A task that is due on a day without a time is stored the same way, rightly: at the day's last second (2026-12-23)."""
    sig = load_live(ROOT, "vicu-98")
    due = lambda moment: {"tasks": probe([{"title": "Dentist", "due_date": moment, "done": False}])}  # noqa: E731
    cleared, kept = due("2026-12-25T04:59:59Z"), due("2026-12-24T18:05:00Z")
    typed = lambda text: step(12, "type", "Date and time", text)  # noqa: E731
    done = step(13, "click", "Done")
    watch = BugWatch(sig, {"tasks": probe([])}, settle_s=0)
    for words in ("Tomorrow, Dec 24, 1:05 PM", "Tomorrow, Dec 24, 1:05 p.m.", "tomorrow 1 pm", "Thu 13:05"):
        assert watch.shows([typed(words), done], cleared) and not watch.shows([typed(words), done], kept)
        assert not watch.shows([typed(words)], cleared)  # nothing is stored before Done
    assert not watch.shows([typed("Tomorrow, Dec 24"), done], cleared)  # no time was typed
    assert not watch.shows([step(4, "click", "Tomorrow"), step(5, "click", "Save task")], cleared)
    for bad in ({"click": "x", "text": "y"}, {"type_into": "x", "text": "("}):
        with pytest.raises(ValueError):
            parse_live({"after": [bad], "when": [{"probe": "p", "count": 1}]})


def test_pinkts_bookmark_counts_only_once_one_of_the_reports_ways_is_done():
    """An edit of the title stores the bookmark again too, rightly still unread: that alone is not the bug (2026-12-23)."""
    sig = load_live(ROOT, "pinkt-335")
    on, opened = step(14, "click", "Mark as read on open"), step(16, "click", "Bookmark a Saved on 23/12/26, 13:31 Private Read later")
    edit, off, save = step(17, "click", "Edit bookmark"), step(18, "click", "Read later"), step(19, "click", "")
    assert gate_step(sig, [on, edit, save]) is None and gate_step(sig, [edit, off]) is None
    assert gate_step(sig, [on, edit, save, opened]) == 16 and gate_step(sig, [edit, off, save]) == 19


def test_qbitcontrollers_rule_counts_only_after_the_layout_was_chosen_and_saved():
    """A new rule has no layout of its own, rightly: only one saved after the choice shows the bug (2026-12-23)."""
    sig = load_live(ROOT, "qbitcontroller-254")
    rule = lambda layout: {"rules": probe([{"name": "r", "layout": layout}])}  # noqa: E731
    made, chose, save = step(9, "click", "OK"), step(12, "click", "Don't create subfolder"), step(13, "click", "Save Rule")
    watch = BugWatch(sig, {"rules": probe([])}, settle_s=0)
    assert not watch.shows([made], rule(None)) and not watch.shows([made, step(11, "click", "Save Rule")], rule(None))
    assert not watch.shows([made, chose], rule(None)) and not watch.shows([made, chose, save], rule("NoSubfolder"))
    assert watch.shows([made, chose, save], rule(None))


def test_ownclouds_missing_copy_counts_only_once_keep_both_was_chosen():
    """The server without a copy looks like the start: the step that asks for the copy makes the difference."""
    sig, none = load_live(ROOT, "owncloud-4222"), {"copies": probe([])}
    copy, both = step(9, "click", "Copy here"), step(10, "click", "Keep both")
    watch = BugWatch(sig, none, settle_s=0)
    assert not watch.shows([copy], none) and watch.shows([copy, both], none)
    assert not watch.shows([copy, both], {"copies": probe([{"folder": "Parity Files 4222", "name": "parity-notes (1)"}])})


def test_tempus_playlist_counts_only_with_songs_twice_after_a_save():
    """What the crawl's proof read with the bug (seven entries) and without it (three), and the playlist before the edit."""
    sig = load_live(ROOT, "tempus-800")
    lists = lambda repeated, count: {"playlists": probe([{"name": "p", "count": count, "repeated": repeated}])}  # noqa: E731
    save = [step(8, "click", "Save"), step(18, "click", "Edit playlist"), step(20, "click", "Save")]
    watch = BugWatch(sig, {"playlists": probe([])}, settle_s=0)
    assert not watch.shows(save, lists(0, 4)) and not watch.shows(save, lists(0, 3)) and watch.shows(save, lists(3, 7))
    assert not watch.shows(save[:2], lists(3, 7))  # not saved since the editor was opened


def test_kashcals_copy_counts_only_when_the_original_kept_its_tag():
    sig = load_live(ROOT, "kashcal-363")
    events = lambda *tags: {"events": probe([{"summary": "a", "categories": tag} for tag in tags])}  # noqa: E731
    save, copy = [step(12, "click", "Save")], [step(12, "click", "Save"), step(15, "click", "Duplicate"), step(16, "click", "Save")]
    watch = BugWatch(sig, {"events": probe([])}, settle_s=0)
    assert watch.shows(copy, events("work", "")) and not watch.shows(copy, events("work", "work"))
    assert not watch.shows(copy, events("work")) and not watch.shows(copy, events("", "")) and not watch.shows(save, events("work", ""))


def test_kashcals_moved_event_counts_only_after_it_was_renamed_and_saved():
    """A move alone rightly keeps the title; the rule reads the second calendar only."""
    sig = load_live(ROOT, "kashcal-292")
    second = lambda *titles: {"events": probe([{"summary": title} for title in titles])}  # noqa: E731
    made = [step(8, "type", "Title", "Room 1"), step(10, "click", "Save")]
    renamed = [*made, step(14, "type", "Title", "Room 2 ab12cd34"), step(16, "click", "Save")]
    watch = BugWatch(sig, {"events": probe([])}, settle_s=0)
    assert not watch.shows(made, second("Room 1")) and not watch.shows(renamed[:3], second("Room 1"))
    assert not watch.shows(renamed, second()) and not watch.shows(renamed, second("Room 2 ab12cd34"))
    assert watch.shows(renamed, second("Room 1 ab12cd34"))


def test_an_article_the_agent_made_unread_itself_is_no_bug():
    """The memory run of 2026-12-30 pressed "Mark as read" on a read article, which makes it unread, and was said to have
    found the bug. Turning the pages, as the report does, still counts."""
    rules = load_live(ROOT, "capy-983")
    data = {"entries": probe([{"title": "Parity A", "status": "unread", "unread_again": True}])}
    turned = [step(1, "click", "Parity A"), step(2, "scroll")]
    pressed = [*turned, step(3, "click", "Mark as read")]
    assert BugWatch(rules, {}, settle_s=0).after_step(turned, data)
    assert BugWatch(rules, {}, settle_s=0).after_step(pressed, data) is None
    assert BugWatch(rules, {}, settle_s=0).after_step([*pressed, step(4, "scroll")], data) is None
    missed = [*turned, step(3, "click", "Mark as read", error="not on the screen")]
    assert BugWatch(rules, {}, settle_s=0).after_step(missed, data)
    with pytest.raises(ValueError):
        parse_live({"never": [{"tap": "x"}], "when": [{"probe": "entries", "count": 0}]})


def test_the_after_steps_must_come_in_order_on_distinct_steps():
    sig = parse_live({"after": [{"click": "save playlist"}, {"click": "save"}], "when": [{"probe": "p", "count": 0}]})
    # The server form's SAVE before the menu item does not count (ultrasonic-528, 2026-12-10: a bogus match at step 8).
    steps = [step(8, "click", "SAVE"), step(20, "click", "Save Playlist"), step(21, "type", "name", "x")]
    assert gate_step(sig, steps) is None
    assert gate_step(sig, [*steps, step(22, "click", "SAVE")]) == 22
    assert gate_step(sig, [step(20, "click", "Save Playlist", error="REFUSED"), step(22, "click", "SAVE")]) is None


def test_not_since_needs_the_tab_still_open():
    sig = parse_live({"after": [{"click": "tasks tab"}, {"click": "add items", "not_since": "products tab"}],
                      "when": [{"probe": "p", "count": 0}]})
    moved = [step(15, "click", "Tasks Tab 2 of 2"), step(20, "click", "Products Tab 1 of 2"), step(21, "click", "Add Items")]
    assert gate_step(sig, moved) is None
    assert gate_step(sig, [*moved, step(24, "click", "Tasks Tab 2 of 2"), step(25, "click", "Add Items")]) == 25
    assert gate_step(sig, [step(15, "click", "Tasks Tab 2 of 2"), step(16, "click", "Add Items")]) == 16


def test_type_into_and_chose():
    sig = parse_live({"after": [{"type_into": "price", "number": True}], "when": [{"probe": "p", "count": 0}]})
    assert gate_step(sig, [step(1, "type", "Price in USD", "0")]) is None
    assert gate_step(sig, [step(1, "type", "Price in USD", "4.50")]) == 1
    sig = parse_live({"after": [{"chose": "electricity"}], "when": [{"probe": "p", "count": 0}]})
    assert gate_step(sig, [step(3, "type", "Bill Name", "Electricity")]) == 3
    assert gate_step(sig, [step(3, "click", "Electricity")]) == 3


def test_tests_on_values():
    assert passes(None, "empty") and passes([None, ""], "empty") and not passes(["x"], "empty")
    assert passes("20270427T090000", "matches", r"^\d{8}T\d{6}$")
    assert not passes("20270427T080000Z", "matches", r"^\d{8}T\d{6}$")
    assert passes(2000, ">=", 100) and passes("4.0", "==", 4) and passes(["1"], "contains", "1")
    assert not passes("abc", ">", 1)


def test_a_probe_that_could_not_be_read_is_no_bug():
    cond = {"probe": "recipes", "count": 0}
    assert holds(cond, {"recipes": probe([])}, {})
    assert not holds(cond, {"recipes": probe(None, status=502)}, {})
    assert not holds(cond, {}, {})


def test_values_more_than_at_the_gate():
    sig = parse_live({"after": [{"type_into": "comment"}],
                      "when": [{"probe": "projects", "values": "bills.*.comment", "test": {"op": "empty"},
                                "more_than_at_gate": True}]})
    before = {"projects": probe([])}
    watch = BugWatch(sig, before, settle_s=0)
    old_bill = {"projects": probe([{"bills.*.comment": [None]}])}
    steps = [step(1, "click", "fab add bill")]
    assert watch.after_step(steps, old_bill) is None  # an earlier bill without a comment is no bug yet
    steps.append({"index": 2, "action": {"type": "type", "text": "Friday dinner"},
                  "target": {"role": "textbox", "name": "Comment"}, "error": None})
    assert watch.after_step(steps, old_bill) is None  # typed, not saved
    steps.append(step(3, "click", "fab edit ok"))
    assert watch.after_step(steps, {"projects": probe([{"bills.*.comment": [None, None]}])}) is not None
    kept = BugWatch(sig, before, settle_s=0)
    kept.after_step(steps[:2], old_bill)
    assert kept.after_step(steps, {"projects": probe([{"bills.*.comment": [None, "Friday dinner"]}])}) is None


def test_value_of_compares_two_fields_of_one_entry():
    cond = {"probe": "meal_plan", "item": [{"field": "servings", "op": "==", "value_of": "recipe.id"},
                                           {"field": "recipe.id", "op": "!=", "value_of": "recipe.servings"}]}
    assert holds(cond, {"meal_plan": probe([{"servings": 12.0, "recipe.id": 12, "recipe.servings": 4}])}, {})
    assert not holds(cond, {"meal_plan": probe([{"servings": 4.0, "recipe.id": 12, "recipe.servings": 4}])}, {})
    assert not holds(cond, {"meal_plan": probe([{"servings": 1.0, "recipe.id": 1, "recipe.servings": 1}])}, {})
    assert not holds(cond, {"meal_plan": probe([{"servings": 12.0, "recipe.id": 12}])}, {})


def test_confirm_reads_again_after_the_settle_time():
    sig = parse_live({"when": [{"probe": "recipes", "count": 0}]})
    slept = []
    watch = BugWatch(sig, {}, settle_s=3, sleep=slept.append)
    assert watch.confirm(lambda: {"recipes": probe([])}, [])
    assert not watch.confirm(lambda: {"recipes": probe([{"name": "late"}])}, [])  # stored a moment later: no bug
    assert not watch.confirm(lambda: None, [])
    assert slept == [3, 3, 3]


def test_first_match_looks_only_at_steps_with_a_reading():
    sig = parse_live({"after": [{"click_exact": "Create"}], "when": [{"probe": "recipes", "count": 0}]})
    steps = [step(1, "type", "Name", "x"), step(2, "click", "Create"), step(3, "click", "Create")]
    states = {1: {"recipes": probe([])}, 3: {"recipes": probe([])}}
    assert first_match(sig, steps, states, {}) == 3  # step 2 had no reading
    assert first_match(sig, steps, {**states, 2: {"recipes": probe([])}}, {}) == 2


# ----- the loop ends at the bug -----


class Agent:
    name = "llm-stand-in"

    def __init__(self, steps):
        self.steps = list(steps)

    def next_action(self, ctx):
        return self.steps.pop(0) if self.steps else Action("done", "finish", reason="done")

    def usage(self):
        return {"calls": 1, "input_tokens": 10, "output_tokens": 2}


def test_the_run_ends_when_the_stored_data_shows_the_bug():
    driver = FakeDriver()
    sig = parse_live({"after": [{"click_exact": "Save"}], "when": [{"probe": "items", "count": 0}]})
    nothing = {"items": probe([])}  # the app never stores the item: the bug
    watch = DataWatch(lambda: nothing, nothing)
    agent = Agent([Action("type", "title", element=0, text="Hello"), Action("click", "save", element=1),
                   Action("click", "look again", element=0), Action("done", "finish", reason="saved")])
    lines = []
    result = run_steps(driver=driver, policy=agent, goal="save the title Hello", hints=[], log=lines.append,
                       limits=Limits(max_steps=10, max_stall=3, decision_retries=0), watch=watch,
                       bug_watch=BugWatch(sig, nothing, settle_s=0))
    assert result.status == COMPLETED and result.bug_step == 2 and len(result.steps) == 2
    assert "reported bug" in result.message and any("ENDED BY THE TOOL after step 2" in line for line in lines)


class Crashing(FakeDriver):
    """Its app closes with a crash whenever the title is saved."""

    def __init__(self):
        super().__init__(crash_on_save=True)
        self.opened = 0

    def reopen_after_crash(self):
        self.opened += 1
        self.crashed = False


def _crash_run(watched, saves=1, stored=()):
    driver, told = Crashing(), []
    sig = parse_live({"after": [{"click_exact": "Save"}], "when": [{"probe": "items", "count": 1}]})
    before = {"items": probe([])}
    agent = Agent([a for turn in range(saves) for a in (Action("type", "title", element=0, text=f"Title {turn}"), Action("click", "save", element=1))]
                  + [Action("done", "finish", reason="saved")])
    ask = agent.next_action
    agent.next_action = lambda ctx: told.append(ctx.feedback) or ask(ctx)
    stats = {}
    result = run_steps(driver=driver, policy=agent, goal="save the title Title 0, Title 1, Title 2, Title 3", hints=[], log=lambda _: None,
                       limits=Limits(max_steps=10, max_stall=5, decision_retries=0), stats=stats,
                       watch=DataWatch(lambda: {"items": probe(list(stored))}, before),
                       bug_watch=BugWatch(sig, before, settle_s=0) if watched else None)
    return result, driver, told, stats


def test_a_crash_the_report_is_not_about_does_not_end_the_run():
    """Read You closed on the way out of a new account in three of four runs (readyou-398, 2026-12-31)."""
    result, driver, told, stats = _crash_run(True)
    assert result.status == COMPLETED and driver.opened == stats["other_crashes"] == 1
    assert "opened again" in told[2] and "go on with the report" in told[2]


@pytest.mark.parametrize("stored, asked", [([], 1), ([{"title": "Other"}], 0)])
def test_done_with_nothing_on_the_server_is_questioned_once(stored, asked):
    """The order of woocommerce-13399 was filled in, the switch looked at, and the order never created (2026-12-31)."""
    driver, told = FakeDriver(), []
    driver.platform = "android"
    sig = parse_live({"after": [{"click_exact": "Save"}], "when": [{"probe": "items", "count": 5}]})
    before = {"items": probe([])}
    agent = Agent([Action("type", "title", element=0, text="Hello")])
    ask = agent.next_action
    agent.next_action = lambda ctx: told.append(ctx.feedback) or ask(ctx)
    result = run_steps(driver=driver, policy=agent, goal="save the title Hello", hints=[], log=lambda _: None, free_values=True,
                       limits=Limits(max_steps=10, max_stall=5, decision_retries=0), watch=DataWatch(lambda: {"items": probe(stored)}, before),
                       bug_watch=BugWatch(sig, before, settle_s=0))
    assert result.status == COMPLETED and sum("holds nothing new" in f for f in told) == asked
    assert len(result.steps) == 3 + asked  # the text, done with the question about the report, done


def test_a_crash_ends_the_run_of_a_crash_bug_a_third_time_and_with_the_bug_shown():
    result, driver, _, _ = _crash_run(False)
    assert result.status == "crashed" and driver.opened == 0  # a crash bug has no rule on stored data
    result, driver, _, _ = _crash_run(True, saves=4)
    assert result.status == "crashed" and driver.opened == 2 and len(result.steps) == 6
    result, driver, _, _ = _crash_run(True, stored=[{"title": "x"}])
    assert result.status == "crashed" and result.bug_step == 2 and driver.opened == 0


def test_no_bug_no_stop():
    driver = FakeDriver()
    sig = parse_live({"after": [{"click_exact": "Save"}], "when": [{"probe": "items", "count": 0}]})
    before = {"items": probe([])}
    watch = DataWatch(lambda: {"items": probe([{"title": driver.title}] if driver.saved else [])}, before)
    agent = Agent([Action("type", "title", element=0, text="Hello"), Action("click", "save", element=1)])
    result = run_steps(driver=driver, policy=agent, goal="save the title Hello", hints=[], log=lambda _: None,
                       limits=Limits(max_steps=10, max_stall=3, decision_retries=0), watch=watch,
                       bug_watch=BugWatch(sig, before, settle_s=0))
    assert result.status == COMPLETED and result.bug_step is None and len(result.steps) == 3


# ----- after the batch: steps, seconds and tokens to the bug -----


def test_bug_point_reads_the_state_files_and_the_token_counts(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "scripts"))
    from make_bug_folder import bug_point

    sig = parse_live({"after": [{"click_exact": "Create"}], "when": [{"probe": "recipes", "count": 0}]})
    run = RunRecord(journey_id="j", platform="android", goal="g", params={}, policy="llm",
                    started_at="2026-12-10T10:00:00+00:00", run_tag="t")
    run.state_before = {"recipes": probe([])}
    run.steps = [StepRecord(index=1, intent="name", action={"type": "type", "text": "x"},
                            target={"role": "textbox", "name": "Name", "nth": 0}, location="app/.Main"),
                 StepRecord(index=2, intent="create", action={"type": "click"},
                            target={"role": "button", "name": "Create", "nth": 0}, location="app/.Main")]
    (tmp_path / "steps").mkdir()
    for index in (1, 2):
        (tmp_path / "steps" / f"step-0{index}-state.json").write_text(json.dumps({"recipes": probe([])}))
    (tmp_path / "steps.jsonl").write_text("\n".join(json.dumps(line) for line in [
        {"step": 1, "observed_at": "2026-12-10T10:00:30+00:00", "llm_so_far": {"calls": 1, "input_tokens": 900,
                                                                               "output_tokens": 50}},
        {"step": 2, "observed_at": "2026-12-10T10:01:00+00:00", "llm_so_far": {"calls": 2, "input_tokens": 1900,
                                                                               "output_tokens": 100}}]))
    assert bug_point(run, tmp_path, sig) == {"step": 2, "seconds": 60.0, "tokens": 2000}


def test_aggregate_counts_who_reached_the_bug_first():
    sys.path.insert(0, str(ROOT / "scripts"))
    from run_long_journeys import aggregate, repeat_folder

    def row(repeat, alone, memory):
        def side(step):
            return {"found": "yes" if step else "no"}
        return {"slug": "bug-1", "repeat": repeat, "alone": side(alone), "memory": side(memory),
                "first_signature": {"alone": {"step": alone, "seconds": 10.0, "tokens": 100} if alone else None,
                                    "memory": {"step": memory, "seconds": 5.0, "tokens": 50} if memory else None},
                "journey_cost": {"alone": {"steps": 30, "tokens": 300, "seconds": 60},
                                 "memory": {"steps": 20, "tokens": 200, "seconds": 40}}}

    lines = aggregate([row(1, 16, 12), row(2, None, 14), row(3, 10, 12)])
    line = next(text for text in lines if text.startswith("| bug-1 |"))
    assert "| 3 | 2 / 3 |" in line and "| 13 / 12 |" in line and line.endswith("| 2 / 1 / 0 / 0 |")
    assert repeat_folder(Path("out"), "bug-1", 2, 3) == Path("out") / "bug-1" / "repeat-2"
    assert repeat_folder(Path("out"), "bug-1", 1, 1) == Path("out") / "bug-1"


def test_steps_jsonl_counts_the_llm_use_so_far(tmp_path):
    from parity.evidence import Evidence

    evidence = Evidence(tmp_path, lambda text: text, screenshots=False)
    record = StepRecord(index=1, intent="go", action={"type": "wait"}, target=None, location="/x")
    evidence.before_action(record, screen("/x", element(0, "button", "Go")), Agent([]), driver=None)
    evidence.after_action(record, 0.1, 0.1)
    line = json.loads((tmp_path / "steps.jsonl").read_text(encoding="utf-8"))
    assert line["llm_so_far"] == {"calls": 1, "input_tokens": 10, "output_tokens": 2}


# ----- the rules corrected after the run of 2026-12-22 -----


def test_waterfly_counts_only_a_bill_picked_in_the_transactions_own_dialog():
    sig = load_live(ROOT, "waterfly-413")
    # The run with memory opened the bill Electricity in the list of bills, then typed a bill that does not exist: the
    # transaction without a bill was right, and the old rule called it the bug.
    typed = [step(14, "click", "Electricity"), step(40, "click", "Link to Bill"), step(41, "type", "Bill Name", "Test Bill x"),
             step(42, "click", "Save"), step(47, "click", "Save")]
    assert gate_step(sig, typed) is None
    picked = [step(13, "click", "Link to Bill"), step(14, "click", "Bill Name"), step(15, "click", "Electricity"), step(16, "click", "Save")]
    assert gate_step(sig, picked) == 16


def test_fossify_641_compares_the_occurrence_with_its_own_original_time():
    sig = load_live(ROOT, "fossify-641")
    steps = [step(32, "click", "Update the selected occurrence only")]

    def shows(kept):
        state = {"events": probe([{"recurrence_id": "", "kept_original_time": ""},
                                  {"recurrence_id": "20261230T130000Z", "kept_original_time": kept}])}
        return BugWatch(sig, {}).shows(steps, state)

    assert shows("yes") and not shows("no")


def test_the_calendar_adapter_compares_moments_across_time_zones(monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("adapter_641", ROOT / "docker" / "fossify-641" / "adapter.py")
    adapter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(adapter)
    # Windows has no time zone files; the adapter's container does (New York in winter).
    monkeypatch.setattr(adapter, "ZoneInfo", lambda name: timezone(timedelta(hours=-5)))

    def kept(recurrence, start):
        return adapter._parse_ics(f"BEGIN:VEVENT\nUID:a\nRECURRENCE-ID{recurrence}\nDTSTART{start}\nEND:VEVENT")[0]["kept_original_time"]

    assert kept(":20261230T150000Z", ";TZID=America/New_York:20261230T100000") == "yes"
    assert kept(":20261230T150000Z", ";TZID=America/New_York:20261230T110000") == "no"
    assert kept(";VALUE=DATE:20261230", ";VALUE=DATE:20261230") == ""


@pytest.mark.parametrize("status, report, found", [
    ("crashed", "FATAL EXCEPTION: main\njava.util.NoSuchElementException: List is empty.", True),
    ("crashed", "FATAL EXCEPTION: main\njava.lang.OutOfMemoryError", False), ("completed", None, False)])
def test_a_crash_bug_is_found_by_its_own_crash_only(tmp_path, status, report, found):
    sys.path.insert(0, str(ROOT / "scripts"))
    from make_bug_folder import crash_point
    from parity.bugsign import load_crash
    run = RunRecord("j", "android", "g", {}, "llm", status=status, crash=report, started_at="2026-12-30T10:00:00+00:00",
                    finished_at="2026-12-30T10:00:16+00:00", steps=[StepRecord(n, "", {}, None, "") for n in (1, 2)])
    point = crash_point(run, tmp_path, load_crash(ROOT, "fossify-1030"))
    assert point == ({"step": 2, "seconds": 16.0, "tokens": None} if found else None)
    assert load_crash(ROOT, "capy-983") == ()
