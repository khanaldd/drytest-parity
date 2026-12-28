"""Exercise the same execution and evidence path as the Android study, without a device."""
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from parity import journey_loop as loop
from parity.journeys.controller import Controller, message
from parity.journeys.evidence import transition
from parity.journeys.plan import compile_plan, public_events, load_plan
from parity.journeys.recovery import JourneyGuard
from parity.models import Action, COMPLETED, Observation, UiElement


def view(title, *items):
    return Observation("android", "", "", tuple(items), title)


def box(index, name, value=""):
    return UiElement(index, "textbox", name, actions=("type",), value=value)


def button(index, title):
    return UiElement(index, "button", title)


def decision(c, obs, setup=False):
    return c.prepare(obs, setup, "", 0, 100, 1800)


def moved(c, a, before, after, step=1):
    c.observe(step, before, a, after, "", False, True)


GOAL = "Use two cups of Beans."
FACT = dict(id="submission:W6", operation="consume", evidence_ids=["W3", "W4", "W6"],
            record="Beans", remedy="Amount", value="2", unit="Cup", location="")
ROUTE = dict(id="route:1:consume", operation="consume", evidence_ids=["W2", "W6"], remedy="Consume")
HOME = view("Stock overview", button(7, "Consume"))
FORM = view("Consume", box(0, "Product"), box(2, "Amount"))
FILLED = view("Consume", box(3, "Product", "Beans"), box(7, "Amount in Cups"), button(9, "Consume"))


def test_local_resolution_requires_verified_source_active_mode_and_real_screen():
    c = Controller(GOAL, [ROUTE, FACT])
    _, evidence, action = decision(c, HOME)
    assert action.element == 7 and evidence["memory"] and evidence["local"]
    assert evidence["memory_chars"] == 0 and not evidence["hint"]
    for alt in (Controller(GOAL), Controller(GOAL, [ROUTE], "empty"), Controller(GOAL, [ROUTE], "static"),
                Controller(GOAL, [dict(ROUTE, evidence_ids=["D2"])])):
        assert decision(alt, HOME)[2] is None
    assert decision(c, HOME, True)[2] is None
    for obs in (replace(HOME, platform="web"), view("Stock overview", button(2, "Consume"), button(3, "Consume")),
                view("Stock overview", replace(button(1, "Consume"), enabled=False)), view("Login", box(2, "Password"))):
        assert decision(c, obs)[2] is None
    for prop in ("pending", "suspended", "recovering"):
        alt = Controller(GOAL, [ROUTE])
        setattr(alt, prop, True)
        assert decision(alt, HOME)[2] is None


def test_bind_again_after_search_and_leave_commit_to_model():
    c = Controller(GOAL, [FACT])
    a = decision(c, FORM)[2]
    assert (a.type, a.text, a.element) == ("type", "Beans", 0)
    opts = view("Consume | Invalid product", UiElement(4, "option", "Beans"), box(1, "Product", "Beans"))
    moved(c, a, FORM, opts)
    a = decision(c, opts)[2]
    assert (a.type, a.element) == ("click", 4)
    moved(c, a, opts, FILLED, 2)
    a = decision(c, FILLED)[2]
    assert (a.type, a.element, a.text, a.submit) == ("type", 7, "2", False)
    complete = view("Consume", box(71, "Product", "Beans"), box(22, "Amount in Cups", "2"), button(1, "Consume"))
    moved(c, a, FILLED, complete, 3)
    assert decision(c, complete)[2] is None


@pytest.mark.parametrize("record,unit,amount", [("Green Beans", "Cups", ""), ("Beans", "Bags", ""),
                                                  ("Beans", "Cups", "6"), ("Beans", "Cups", "2")])
def test_wrong_context_and_nonempty_inputs_require_a_model(record, unit, amount):
    c = Controller(GOAL, [FACT])
    obs = view("Consume", box(1, "Product", record), box(2, "Amount in " + unit, amount), button(3, "Consume"))
    assert decision(c, obs)[2] is None


def test_do_not_retry_no_effect_or_use_an_ambiguous_draft():
    c = Controller(GOAL, [ROUTE])
    a = decision(c, HOME)[2]
    moved(c, a, HOME, HOME)
    assert decision(c, HOME)[2] is None
    assert not decision(Controller(GOAL, [FACT, dict(FACT, id="submission:W9")]), FORM)[2]
    assert not decision(Controller(GOAL, [FACT]), replace(FILLED, messages=("Not saved",)))[2]


def test_verified_new_form_and_derived_amount_are_not_answer_keys():
    goal = "For Maple set Pickup window to Evening and pay the remaining amount."
    name = box(8, "Name", "Maple")
    select = UiElement(16, "select", "Pickup window", options=("Morning", "Evening"), actions=("select",))
    submit = button(25, "Save")
    web = replace(view("Form", name, select, box(4, "Amount"), submit), platform="web")
    changed = replace(web, elements=(name, replace(select, value="Evening"), box(4, "Amount"), submit))
    filled = replace(changed, elements=(name, replace(select, value="Evening"), box(4, "Amount", "871.51"), submit))
    events = public_events([
        transition(1, goal, web, Action("select", "set", 16, "Evening"), changed, "selected"),
        transition(2, goal, changed, Action("type", "pay", 4, "871.51"), filled, "changed"),
        transition(3, goal, filled, Action("click", "save", 25), replace(filled, messages=("Saved",)), "confirmed")])
    data = compile_plan(None, goal, "webguide", events, "run")
    facts = load_plan(data, data["sha"], "run", "webguide", goal)
    assert "871.51" not in json.dumps(data)
    assert {f["operation"] for f in facts if not f["id"].startswith("editor-")} == {"other"}
    assert any(f["id"].startswith("lookup:") for f in facts)
    c = Controller(goal, facts)
    native = view("Form", name, replace(select, id=91))
    a = decision(c, native)[2]
    assert (a.element, a.type, a.text) == (91, "select", "Evening")
    blank = view("Form", name, box(3, "Amount"))
    ctx, advice, action = decision(Controller(goal, facts), blank)
    assert action is None and "calculate" in advice["hint"] and "871.51" not in message(ctx)


def test_real_loop_counts_each_local_action_and_skips_exactly_one_request(monkeypatch):
    monkeypatch.delenv("PARITY_FLIGHT", raising=False)
    monkeypatch.setattr(loop, "sample", lambda *args: [None])
    for plan, calls in (([ROUTE], 1), ([], 2)):
        screens = iter([view("Start", button(1, "Start")), HOME, FORM])
        actions, requests = [], []
        def decide(ctx):
            requests.append(ctx)
            return Action("click", "choose", ctx.observation.elements[0].id)
        driver = SimpleNamespace(observe=lambda: next(screens), act=lambda a, _: actions.append(a.element))
        policy = SimpleNamespace(next_action=decide, usage=lambda: dict(input_tokens=len(requests)*8, output_tokens=0))
        ev = SimpleNamespace(task=SimpleNamespace(signed_in=["Stock overview"], sha="test"), events=[], plan=plan,
                             variant="adaptive", to_dict=lambda _: dict(verified=len(actions) == 2))
        result = loop.run_v2(driver, policy, GOAL, SimpleNamespace(max_repeats=3, max_steps=2),
                             lambda _: None, None, None, "", None, None, ev)
        assert result.status == COMPLETED and len(result.steps) == 2 and actions == [1, 7]
        assert len(requests) == calls and ev.events[-1]["tokens"] == calls * 8
        assert ev.events[-1]["local"] == bool(plan) and ev.events[-1]["performed"]
        assert result.steps[-1].source == ("website_memory" if plan else "llm")


def test_long_cycle_detection_requires_matching_actions_and_resets_on_confirmation():
    guard = JourneyGuard(3)
    screens = [view(str(i), button(i, "Next")) for i in range(6)]
    for i in range(12):
        warning = guard.observe(i+1, screens[i%6], Action("click", "go", i%6), screens[(i+1)%6], "changed", True)
    assert warning and warning[0] == "warn"
    assert guard.observe(13, screens[0], Action("click", "go", 0), screens[1], "confirmed", True) is None


def test_opening_overview_does_not_leak_and_is_short():
    plan = [dict(ROUTE, id="route:1:create", operation="create", remedy="Products"),
            dict(ROUTE, id="route:2:consume")]
    screen = view("Stock overview", button(4, "Menu"))
    c = Controller(GOAL, plan)
    ctx, audit, local = decision(c, screen)
    assert not local and audit["memory_words"] <= 45
    assert "create then consume" not in message(ctx)  # Only the currently relevant route is offered.
    assert "WEBSITE PLAN" not in message(decision(Controller(GOAL), screen)[0])
    assert "create then consume" not in message(decision(c, screen)[0])


def test_different_screen_is_not_a_confirmed_action_and_quarantines_the_same_move():
    controller = Controller(GOAL, [ROUTE, FACT])
    action = decision(controller, HOME)[2]
    unrelated = view("Server settings", button(3, "Back"))
    moved(controller, action, HOME, unrelated)
    assert controller.execution.paused and controller.execution.last_check == "unconfirmed"
    assert not controller.execution.used
    assert decision(controller, FORM)[2] is None
    moved(controller, Action("back", "Return"), unrelated, HOME, 2)
    assert decision(controller, HOME)[2] is None


def test_receipt_bound_location_picker_only_matches_one_sufficient_row_on_the_same_record():
    goal = "Use two cups of Beans from Fridge."
    form = replace(FILLED, elements=(FILLED.elements[0], box(7, "Amount in Cups", "2"), button(5, "Location Pantry")))
    def on_sheet(sheet):
        c = Controller(goal, [dict(FACT, location="Fridge")])
        move = decision(c, form)[2]
        assert move.element == 5
        moved(c, move, form, sheet)
        return decision(c, sheet)[2]

    sheet = view("Locations | Where Beans has stock", button(19, "Fridge 3 Cups"), button(1, "Pantry 4 Cups"))
    assert on_sheet(sheet).element == 19
    assert not on_sheet(replace(sheet, text="Locations | Where Other Beans has stock"))
    assert not on_sheet(replace(sheet, elements=(*sheet.elements, button(12, "Fridge 4 Cups"))))
    assert not on_sheet(replace(sheet, elements=(button(1, "Fridge 3 Bags"),)))
    assert not on_sheet(replace(sheet, elements=(button(2, "Fridge 1 Cup"),)))


def test_unset_date_is_opened_only_after_the_bound_amount_and_never_guesses_a_value():
    date = dict(id="required-choice:consume:due-date", operation="consume", requirement="A due date is required",
                remedy="", strength="explicit", evidence_ids=["W1", "W2", "W3"])
    field = button(27, "Due date None selected")
    pending = replace(FILLED, elements=(*FILLED.elements, field))
    ready = replace(FILLED, elements=(FILLED.elements[0], box(7, "Amount in Cups", "2"), field))
    c = Controller(GOAL, [date])
    assert decision(c, pending)[2] is None
    assert not decision(c, replace(ready, text="Consume | Due date is optional"))[1]["hint"]
    assert not decision(c, replace(ready, text="Consume | Quick mode enabled"))[2]
    assert not decision(c, replace(ready, elements=(*ready.elements, replace(field, id=8))))[2]
    _, audit, move = decision(c, ready)
    assert move.element == 27 and move.type == "click" and audit["evidence_ids"] == date["evidence_ids"]
    picker = view("Due date", button(1, "Never overdue"), button(3, "Save"))
    moved(c, move, ready, picker)
    assert c.execution.last_check == "matched" and not decision(c, picker)[2]


def test_website_fact_is_bound_to_goal_even_if_another_goal_keeps_the_same_fields():
    event = dict(context="bookmarks", action=dict(kind="click", target="Unread"), outcome="changed",
                 before=dict(area="bookmarks"), after=dict(area="bookmarks"))
    goal = "Mark every unread bookmark as read."
    data = compile_plan(None, goal, "webguide", {"W1": event}, "id")
    with pytest.raises(ValueError):
        load_plan(data, data["sha"], "id", "webguide", "Archive every unread bookmark.")


@pytest.mark.parametrize("platform", ["web", "android"])
def test_open_ended_journey_continues_past_old_cutoffs_and_keeps_request_deadline(monkeypatch, platform):
    monkeypatch.delenv("PARITY_FLIGHT", raising=False)
    monkeypatch.delenv("PARITY_TASK_STOP_FILE", raising=False)
    clock = SimpleNamespace(now=0.0)
    actions, requests = [], []
    def observe():
        i = len(actions)
        return Observation(platform, "", "", (button(i, "Next"),),
                           "Start" if not i else f"Signed in page {i}")
    def act(action, obs):
        actions.append(action.element)
        clock.now += 20
    def decide(policy, ctx, deadline):
        requests.append((ctx.max_steps, deadline - clock.now))
        return Action("click", "next", ctx.observation.elements[0].id)
    monkeypatch.setattr(loop, "time", SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(loop, "decision", decide)
    monkeypatch.setattr(loop, "sample", lambda *args: [None])
    driver = SimpleNamespace(observe=observe, act=act)
    ev = SimpleNamespace(task=SimpleNamespace(signed_in=["Signed in"], sha="test"), events=[],
                         plan=[], variant="adaptive", budget_policy="open_ended",
                         to_dict=lambda _: dict(verified=len(actions) == 155))
    policy = SimpleNamespace(usage=lambda: {})
    result = loop.run_v2(driver, policy, GOAL, SimpleNamespace(max_repeats=3, max_steps=150),
                         lambda _: None, None, None, "", None, None, ev)
    assert result.status == COMPLETED and len(result.steps) == 155 and clock.now > 1800
    assert requests[0][0] is not None and set(requests[1:]) == {(None, 240)}


def test_configuration_error_keeps_its_class_and_logs_the_redacted_cause(monkeypatch):
    from parity.errors import ConfigError
    from parity.models import ENV_ERROR

    monkeypatch.delenv("PARITY_FLIGHT", raising=False)
    monkeypatch.setattr(loop, "sample", lambda *args: [None])
    screens = iter([view("Start", button(1, "Start")), HOME, HOME])
    def decide(ctx):
        raise ConfigError("could not connect to http://127.0.0.1:8787/v1 with secret-token")
    driver = SimpleNamespace(observe=lambda: next(screens), act=lambda *_: None)
    policy = SimpleNamespace(next_action=decide, usage=lambda: {})
    ev = SimpleNamespace(task=SimpleNamespace(signed_in=["Stock overview"], sha="test"), events=[], plan=[],
                         variant="adaptive", to_dict=lambda _: dict(verified=False))
    lines = []
    result = loop.run_v2(driver, policy, GOAL, SimpleNamespace(max_repeats=3, max_steps=2),
                         lines.append, None, None, "", lambda t: t.replace("secret-token", "[hidden]"), None, ev)
    assert result.status == ENV_ERROR and result.steps[-1].error == "v2 configuration error"
    detail = [line for line in lines if line.startswith("configuration error detail:")]
    assert detail == ["configuration error detail: could not connect to http://127.0.0.1:8787/v1 with [hidden]"]


def test_a_done_claim_is_read_again_until_a_late_write_shows_but_never_passes_by_itself(monkeypatch):
    # Spec tasks without an inspection row settle on one read: a correct "done" whose write landed a moment later
    # ended as an unverified completion.
    from parity.journey_verify import load_task, spec_fixture

    def rows(a_arch, a_tags, b_arch, b_tags):
        return {"entries": {"status": 200, "data": [
            {"title": "Fixture A - Raised beds", "is_archived": a_arch, "tags.*.label": a_tags},
            {"title": "Fixture B - Seed inventory", "is_archived": b_arch, "tags.*.label": b_tags},
            {"title": "Fixture C - Control", "is_archived": 0, "tags.*.label": ["control"]}]}}

    before, mid = rows(0, [], 0, []), rows(1, ["greenhouse", "reviewed"], 0, [])
    done = rows(1, ["greenhouse", "reviewed"], 1, ["reviewed"])
    task = load_task(Path("tests/data/gui/config/own-wallabag"), "archive-and-tag-two")
    evaluator = SimpleNamespace(task=task, ids=spec_fixture(task, before, {}))
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr(loop, "time", SimpleNamespace(monotonic=lambda: clock.now,
                                                      sleep=lambda s: setattr(clock, "now", clock.now + s)))

    def watch(*states):
        queue = list(states)
        return SimpleNamespace(read_now=lambda: queue.pop(0) if len(queue) > 1 else queue[0])

    assert loop.sample(watch(mid, mid, done), evaluator, [], "confirmed", 6, final=True)[-1] is done
    assert loop.sample(watch(mid, done), evaluator, [], "confirmed", 6)[-1] is mid  # other steps: one read
    clock.now = 0.0
    reads = loop.sample(watch(mid), evaluator, [], "confirmed", 6, final=True)
    assert reads[-1] is mid and clock.now <= 6  # the state never came: still unverified, and bounded


def test_a_sign_in_whose_page_is_still_loading_is_read_again_before_the_task_starts(monkeypatch):
    # Komga web (2026-12-20): the dashboard after SIGN IN had not drawn "Recently added series" yet; the agent searched
    # away and the whole task ran as setup, with no state read, and ended as an unverified completion.
    monkeypatch.delenv("PARITY_FLIGHT", raising=False)
    monkeypatch.setattr(loop, "sample", lambda *args: [None])
    waits = []
    monkeypatch.setattr(loop, "time", SimpleNamespace(monotonic=lambda: 0.0, sleep=waits.append))
    login = view("Sign in", box(0, "Password"), button(1, "Sign in"))
    loading = view("Dashboard", button(2, "Libraries"))
    loaded = view("Dashboard Recently added series", button(2, "Libraries"))
    screens = iter([login, loading, loading, loaded, loaded, loaded])
    phases = []
    def decide(policy, ctx, deadline):
        return Action("click", "next", ctx.observation.elements[-1].id)
    monkeypatch.setattr(loop, "decision", decide)
    ev = SimpleNamespace(task=SimpleNamespace(signed_in=["Recently added series"], sha="test"), events=[], plan=[],
                         variant="adaptive", to_dict=lambda _: dict(verified=len(ev.events) == 2))
    driver = SimpleNamespace(observe=lambda: next(screens), act=lambda *_: None)
    result = loop.run_v2(driver, SimpleNamespace(usage=lambda: {}), GOAL, SimpleNamespace(max_repeats=3, max_steps=5),
                         lambda _: None, None, None, "", None, None, ev)
    assert [e["signed_in"] for e in ev.events][:1] == [True] and waits == [1.0, 1.0]
    assert result.status == COMPLETED and [e["phase"] for e in ev.events] == ["setup", "task"]


def test_a_failed_sign_in_is_not_waited_for(monkeypatch):
    monkeypatch.delenv("PARITY_FLIGHT", raising=False)
    monkeypatch.setattr(loop, "sample", lambda *args: [None])
    waits = []
    monkeypatch.setattr(loop, "time", SimpleNamespace(monotonic=lambda: 0.0, sleep=waits.append))
    login = view("Sign in", box(0, "Password"), button(1, "Sign in"))
    screens = iter([login] * 4)
    monkeypatch.setattr(loop, "decision", lambda p, ctx, d: Action("click", "next", 1))
    ev = SimpleNamespace(task=SimpleNamespace(signed_in=["Recently added series"], sha="test"), events=[], plan=[],
                         variant="adaptive", to_dict=lambda _: dict(verified=False))
    loop.run_v2(SimpleNamespace(observe=lambda: next(screens), act=lambda *_: None), SimpleNamespace(usage=lambda: {}),
                GOAL, SimpleNamespace(max_repeats=3, max_steps=3), lambda _: None, None, None, "", None, None, ev)
    assert waits == []
