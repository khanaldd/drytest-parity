import json
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest

from parity.errors import ConfigError
from parity.journey_controller import Controller
from parity.journey_plan import compile_plan, extract, load_plan
from parity.journey_verify import fixture, inspection, load_task, spec_checks
from parity.models import Action, Observation, UiElement


SAMPLES = Path("tests/data/gui").resolve()  # a few GUI sites kept as sample data (the journeys were removed 2026-12-22)


@pytest.mark.parametrize("name", ["lnk-a-review", "lnk-b-organize"])
def test_linkding_exact_records_and_untouched_decoys(name):
    task = load_task(Path("tests/data/gui/config/pilot-linkding"), name)
    def state(spec):
        rows = json.loads(spec[0])["records"]
        return {key: dict(status=200, data=[r for r in rows if r["is_archived"] == flag])
                for key, flag in [("bookmarks", False), ("archived", True)]}
    before, after = state(task.initial), state(task.success)
    ids = fixture(task, before, {})
    assert not spec_checks(task, before, ids)["success"]
    assert all(spec_checks(task, after, ids)[m] for m in (*task.milestone_ids, "success"))
    with pytest.raises(ConfigError):
        fixture(task, after, {})
    bad = deepcopy(after)
    bad["bookmarks"]["data"][-1]["tag_names"].append("unwanted")
    assert not spec_checks(task, bad, ids)["success"]
    after["bookmarks"]["data"].pop()
    assert not spec_checks(task, after, ids)["success"]


def test_local_plan_filter_and_integrity():
    goal = "Mark every unread bookmark as read."
    obs = Observation("android", "", "", (UiElement(1, "button", "Unread"),), "", headings=("Bookmarks",))
    event = dict(context="bookmarks", action=dict(kind="click", target="Unread"), outcome="changed",
                 before=dict(area="bookmarks"), after=dict(area="bookmarks"))
    data = compile_plan(None, goal, "webguide", {"W1": event}, "scope")
    assert data["tokens"] == data["usage"]["calls"] == 0
    plan = load_plan(data, data["sha"], "scope", "webguide", goal)
    c = Controller(goal, plan)
    for _ in range(2):
        assert c.hint(obs)["selected"] == "filter:unread"
        c.update(obs, Action("click", "filter", element=1), replace(obs, text="Updated"))
    assert not c.hint(obs)["hint"]
    with pytest.raises(ValueError):
        load_plan(data, data["sha"], "wrong-scope", "webguide", goal)
    with pytest.raises(ValueError):
        compile_plan(None, goal, "docplan", {}, "scope")
    assert not extract({"W1": dict(event, error=True)}, goal)


def test_count_confirmation_in_android_text_and_unrelated_messages():
    goal = "Count 4 chickpea tins and 2 pasta packs."
    c = Controller(goal)
    form = Observation("android", "", "", (UiElement(1, "button", "Save"),), "", headings=("Inventory",))
    done = replace(form, text="Help | Stock amount of Chickpeas is now 4 Tins (-2)")
    assert c.update(form, Action("click", "save", element=1), done) == "confirmed"
    assert "inventory" not in c.done and not c.pending
    assert c.update(form, Action("click", "save", element=1), replace(
        done, text="Stock amount of Cookies is now 4 Tins (-2)")) != "confirmed"


def test_location_date_and_amount_in_same_row():
    task = load_task(Path("tests/data/gui/config/pilot-grocy"), "user-milk-crate")
    state = {"stock_entries": {"data": [dict(open=1, amount=1.0, best_before_date="2026-12-23")]}}
    row = "Shelf-stable milk 1 Carton Fridge 2026-12-23"
    other = "Shelf-stable milk 5 Cartons Pantry"
    assert inspection(task, dict(state=state, groups=[row, other]), 0, 0)
    for groups in ([row, other.replace("Pantry", "Fridge")], [row[:-10], other + " 2026-12-23"]):
        assert not inspection(task, dict(state=state, groups=groups), 0, 0)


def test_cancel_does_not_demonstrate_a_working_form():
    state = dict(area="inventory", fields=[], messages=[])
    exit_event = dict(context="inventory", before=state, after=dict(state, area="overview"),
                      action=dict(kind="click", target="Cancel"), outcome="changed")
    enter = dict(context="overview", before=dict(state, area="overview"), after=state,
                 action=dict(kind="click", target="Inventory"), outcome="changed")
    assert not extract({"W1": enter, "W2": exit_event}, "Count the pantry.")

def test_transfer_requires_both_locations_and_consumption_at_destination():
    from parity.journey_verify import replay
    task = load_task(Path("tests/data/gui/config/pilot-grocy"), "g2-yogurt-transfer")
    ok = lambda rows: dict(status=200, data=rows)
    ids = dict(yogurt_id=1, cup_id=2, pantry_id=3, fridge_id=4)
    product = dict(id=1, name="Yogurt", qu_id_stock=2, location_id=3)
    entry = lambda n, loc: dict(product_id=1, amount=n, location_id=loc)
    log = lambda op, n, loc: dict(entry(n, loc), transaction_type=op, undone=0)
    start = dict(products=ok([product]), stock_entries=ok([entry(8, 3)]), stock_log=ok([log("purchase", 8, 3)]))
    events = [log("purchase", 8, 3), log("transfer_from", -3, 3), log("transfer_to", 3, 4), log("consume", -2, 4)]
    finish = dict(start, stock_entries=ok([entry(5, 3), entry(1, 4)]), stock_log=ok(events))
    def sample(step, state, *groups):
        return dict(step=step, seconds=step, tokens=0, task_sha=task.sha, phase="task" if step>1 else "setup",
                    signed_in=True, state=state, groups=groups)
    stream = [sample(1, start), sample(2, finish, "Yogurt 5 Cups Pantry")]
    assert not replay(task, start, ids, stream, finish)["verified"]
    assert replay(task, start, ids, stream+[sample(3, finish,"Yogurt 1 Cup Fridge")], finish)["verified"]
    gap = stream+[sample(3, None), sample(4, finish,"Yogurt 1 Cup Fridge")]
    assert not replay(task, start, ids, gap, finish)["verified"]
    wrong = dict(finish, stock_log=ok(events[:3]+[log("consume", -2, 3)]))
    assert not spec_checks(task, wrong, ids)["success"]
    with pytest.raises(ConfigError):
        fixture(task, finish, ids)

def test_transfer_form_in_an_unfamiliar_client():
    def event(name, before, after):
        def screen(value):
            return dict(area="other", fields=[dict(field=name, value=value)])
        return dict(context="other", action=dict(kind="type", target=name), before=screen(before), after=screen(after))
    save = dict(context="other", action=dict(kind="click", target="Save"),
                before=dict(area="other"), after=dict(area="other", messages=["Saved"]))
    ev = dict(W1=event("Title", "", "private content"), W2=event("Category", "", "personal"), W3=save)
    facts = compile_plan(None, "Edit my record", "webguide", ev, "scope")["facts"]
    assert len(facts) == 1 and facts[0]["remedy"] == "category, title"
    assert "private content" not in str(facts)
    c = Controller("Edit my record", facts)
    obs = Observation("android", "", "", (UiElement(1, "textbox", "Title", actions=("type",)),
                                           UiElement(2, "textbox", "Category", actions=("type",))), "")
    assert c.hint(obs)["hint"] and not c.hint(replace(obs,elements=obs.elements[:1]))["hint"]
    ev["W3"] = dict(save, action=dict(kind="click", target="Cancel"))
    assert not extract(ev, "Edit my record")

def test_bulk_selection_is_observed_across_multiple_later_steps():
    goal = "Mark every unread bookmark read and add a tag to each."
    def event(kind, target="", **kw):
        return dict(context="bookmarks", action=dict(kind=kind, target=target, **kw), outcome="changed",
                    before=dict(area="bookmarks"), after=dict(area="bookmarks"))
    pick = event("click", checked_now=True, multi_checked=True)
    save = event("click", "Confirm")
    actions = [event("click", "Bulk edit"), pick, pick, event("select", option="Add tags"), save,
               pick, pick, event("select", option="Mark as read"), save]
    source = {f"W{i}": a for i, a in enumerate(actions, 1)}
    plan = compile_plan(None, goal, "webguide", source, "scope")["facts"]
    assert {f["id"] for f in plan} == {"tag-before-read", "batch:bulk edit"}
    c = Controller(goal, plan)
    obs = Observation("android", "", "", (), "All Bookmarks | 14 items")
    assert not c.hint(obs)["hint"]  # A bulk action on the web need not exist on Android.
    assert c.hint(replace(obs, text="Read Later Bookmarks | 6 items"))["selected"] == "tag-before-read"
    assert c.hint(replace(obs, text="Save bookmark | Private | Read later"))["selected"] == "tag-before-read"
    assert not extract({"W1": actions[0], "W2": pick, "W3": actions[3], "W4": save}, goal)
    source["W5"] = event("click", "Cancel")
    assert not extract(source, goal)
