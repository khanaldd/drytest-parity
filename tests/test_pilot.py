"""The journey pilot (pilot.py, scripts/run_pilot.py): task definitions, the independent milestone checker, the guide's
form, the stop at a verified completion, the runner's schedule and records, and the report."""

import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from helpers import FakeDriver

from parity.bugsign import validate_conditions
from parity.config import Limits, load_config
from parity.errors import ConfigError
from parity.loop import run_steps
from parity.models import COMPLETED, STEP_LIMIT, Action
from parity.pilot import (GUIDE_HEADER, Milestone, MilestoneWatch, PilotTask, check_guide, guide_lines, load_tasks,
                          render_conditions, score, web_trace)
from parity.prompts import SYSTEM_PROMPT_PILOT, system_prompt
from parity.stopping import DataWatch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def probe(data):
    return {"status": 200, "data": data}


def task(**changes):
    base = dict(journey="j", milestones=(
        Milestone("product", when=({"probe": "products", "item": [{"field": "name", "op": "==", "value": "Rice"}]},)),
        Milestone("purchase", when=({"probe": "log", "item": [{"field": "amount", "op": "==", "value": 6}]},)),
        Milestone("inspect", screen=r"Rice[\s\S]*4 Bags"),
    ), success=({"probe": "log", "count": 1},), setup=(Milestone("signed-in", screen="Stock overview"),))
    base.update(changes)
    return PilotTask(**base)


# ----- definitions -----


def test_the_pilot_sites_define_valid_tasks():
    for site in ("pilot-grocy",):
        config = load_config(ROOT / "tests/data/gui/config" / site)
        tasks = load_tasks(config.directory, set(config.service.probes))
        journeys = {journey.id for journey in config.journeys}
        assert tasks and set(tasks) <= journeys
        for item in tasks.values():
            assert len(item.milestones) >= 3


def test_malformed_conditions_are_refused():
    with pytest.raises(ValueError, match="whole number"):
        validate_conditions([{"probe": "p", "count": "abc"}])
    with pytest.raises(ValueError, match="unknown probe"):
        validate_conditions([{"probe": "stokc", "count": 1}], {"stock"})
    with pytest.raises(ValueError, match="needs a value"):
        validate_conditions([{"probe": "p", "item": [{"field": "a", "op": "=="}]}])
    with pytest.raises(ValueError, match="regular expression"):
        validate_conditions([{"probe": "p", "item": [{"field": "a", "op": "matches", "value": "("}]}])
    validate_conditions([{"probe": "p", "item": [{"field": "a", "op": "empty"}]}], {"p"})


def test_a_task_needs_three_milestones(tmp_path):
    (tmp_path / "pilot.toml").write_text('[[task]]\njourney = "j"\nmilestones = [{ id = "a", screen = "x" }]\n')
    with pytest.raises(ConfigError, match="three dependent milestones"):
        load_tasks(tmp_path)


def test_the_guide_form():
    good = "Create Rice with bags as its unit, in Pantry.\nRecord the purchase of six bags.\nUse two bags, then view the stock."
    assert check_guide(good) == []
    assert "lines" in check_guide("one line only")[0]
    assert any("words" in p for p in check_guide("\n".join(["word " * 40] * 3)))
    assert "names an address" in check_guide(good + "\nOpen http://127.0.0.1:9310/stock")
    assert "mentions a credential" in check_guide(good + "\nUse the API key first")
    assert guide_lines(good)[0] == GUIDE_HEADER and len(guide_lines(good)) == 4 and guide_lines("") == []


def test_placeholders_are_filled_from_the_runs_variables():
    rendered = render_conditions([{"probe": "p", "item": [{"field": "a", "op": "==", "value": "{bag_id}"},
                                                          {"field": "b", "op": "==", "value": "{unknown}"}]}],
                                 {"bag_id": "4"})
    assert rendered[0]["item"][0]["value"] == "4" and rendered[0]["item"][1]["value"] == "{unknown}"


# ----- the checker -----


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_milestones_count_in_order_after_the_setup():
    clock = Clock()
    used = {"input_tokens": 0, "output_tokens": 0}
    watch = MilestoneWatch(task(), {}, usage=lambda: used, clock=clock)
    state = {"products": probe([{"name": "Rice"}]), "log": probe([{"amount": 6}])}
    assert watch.after_step(1, state, "Sign in") == []  # not signed in yet: nothing counts, not even the stored data
    clock.now += 30
    used["input_tokens"] = 500
    assert watch.after_step(2, state, "Stock overview") == ["signed-in", "product", "purchase"]
    assert watch.setup_step == 2 and watch.setup_tokens == 500
    assert not watch.complete(state)
    assert watch.after_step(3, state, "Rice ... 4 Bags") == ["inspect"]
    assert watch.complete(state)
    marks = watch.to_dict(state)
    assert marks["verified"] and marks["last_reached"] == "inspect"
    assert [m["id"] for m in marks["reached"]] == ["signed-in", "product", "purchase", "inspect"]
    assert "4 Bags" in marks["reached"][-1]["screen_evidence"]


def test_a_later_milestone_does_not_count_before_an_earlier_one():
    watch = MilestoneWatch(task(setup=()), {})
    assert watch.after_step(1, {"products": probe([]), "log": probe([{"amount": 6}])}, "Rice 4 Bags") == []
    assert watch.after_step(2, {"products": probe([{"name": "Rice"}]), "log": probe([{"amount": 6}])},
                            "Rice 4 Bags") == ["product", "purchase", "inspect"]


def test_a_milestone_cannot_combine_a_new_screen_with_old_stored_data():
    definition = task(setup=())
    product, purchase, inspect = definition.milestones
    definition = replace(definition, milestones=(product, purchase, replace(inspect, when=purchase.when)))
    watch = MilestoneWatch(definition, {})
    state = {"products": probe([{"name": "Rice"}]), "log": probe([{"amount": 6}])}
    assert watch.after_step(1, state, "another screen") == ["product", "purchase"]
    assert watch.after_step(2, None, "Rice 4 Bags") == []
    assert watch.after_step(3, state, "Rice 4 Bags") == ["inspect"]


def test_the_budget_starts_after_the_setup():
    clock = Clock()
    watch = MilestoneWatch(task(budget_decisions=3, budget_minutes=20), {}, clock=clock)
    assert watch.over_budget(50) is None  # still signing in: no budget yet
    watch.after_step(10, {}, "Stock overview")
    assert watch.over_budget(12) is None
    assert "3 decisions" in watch.over_budget(13)
    clock.now += 21 * 60
    assert "20 minutes" in watch.over_budget(11)


class Agent:
    name = "llm-stand-in"

    def __init__(self, steps):
        self.steps = list(steps)

    def next_action(self, ctx):
        return self.steps.pop(0) if self.steps else Action("done", "finish", reason="done")

    def usage(self):
        return {"calls": 1, "input_tokens": 10, "output_tokens": 1}


def test_the_run_ends_when_the_task_is_verified():
    driver = FakeDriver()
    stored = {"items": probe([])}
    watch = DataWatch(lambda: {"items": probe([{"title": driver.title}] if driver.saved else [])}, stored)
    pilot = PilotTask("j", (
        Milestone("typed", screen="Title"),
        Milestone("saved", when=({"probe": "items", "count": 1},)),
        Milestone("shown", screen="Saved: Hello"),
    ), success=({"probe": "items", "item": [{"field": "title", "op": "==", "value": "Hello"}]},))
    agent = Agent([Action("type", "title", element=0, text="Hello"), Action("click", "save", element=1),
                   Action("click", "home", element=0)])
    lines = []
    result = run_steps(driver=driver, policy=agent, goal="save Hello", hints=[], log=lines.append,
                       limits=Limits(max_steps=10, max_stall=3, decision_retries=0), watch=watch,
                       milestone_watch=MilestoneWatch(pilot, stored, usage=agent.usage), free_values=True)
    assert result.status == COMPLETED and len(result.steps) == 2 and "every milestone" in result.message
    assert any("milestone reached after step 2: shown" in line for line in lines)


def test_the_run_stops_when_the_budget_is_used_up():
    driver = FakeDriver()
    stored = {"items": probe([])}
    watch = DataWatch(lambda: stored, stored)
    pilot = PilotTask("j", tuple(Milestone(f"m{n}", screen="never") for n in range(3)), budget_decisions=2)
    agent = Agent([Action("click", "dead", element=3)] * 5)
    result = run_steps(driver=driver, policy=agent, goal="g", hints=[], log=lambda _: None,
                       limits=Limits(max_steps=10, max_stall=9, decision_retries=0), watch=watch,
                       milestone_watch=MilestoneWatch(pilot, stored), free_values=True)
    assert result.status == STEP_LIMIT and "budget of 2 decisions" in result.message


# ----- scoring an attempt -----


def write_attempt(folder: Path, *, verified: bool, final_amount: int):
    folder.mkdir(parents=True)
    steps = [{"index": n, "action": {"type": "click"}, "target": None, "error": None} for n in range(1, 13)]
    steps.append({"index": 13, "action": {"type": "done"}, "target": None, "error": None})
    record = {"status": "completed", "message": "", "steps": steps, "state_before": {},
              "state_after": {"log": probe([{"amount": final_amount}])}, "usage": {"input_tokens": 900, "output_tokens": 100},
              "versions": {"pilot_condition": "docplan", "pilot_guide_sha": "abc", "code": "c1"},
              "started_at": "2026-12-10T10:00:00Z", "finished_at": "2026-12-10T10:05:00Z", "run_tag": "t"}
    (folder / "record.json").write_text(json.dumps(record))
    reached = [{"id": "signed-in", "setup": True, "step": 2, "seconds": 30, "tokens": 200},
               {"id": "product", "setup": False, "step": 5, "seconds": 60, "tokens": 400},
               {"id": "purchase", "setup": False, "step": 8, "seconds": 90, "tokens": 600}]
    if verified:
        reached.append({"id": "inspect", "setup": False, "step": 12, "seconds": 200, "tokens": 900})
    marks = {"reached": reached, "all_reached": verified, "setup": {"step": 2, "seconds": 30, "tokens": 200},
             "success_conditions": [{"probe": "log", "item": [{"field": "amount", "op": "==", "value": 4}]}]}
    (folder / "milestones.json").write_text(json.dumps(marks))


def test_score_counts_after_the_setup_and_needs_the_final_data(tmp_path):
    write_attempt(tmp_path / "a", verified=True, final_amount=4)
    result = score(tmp_path / "a", task())
    assert result["verified"] and result["decisions"] == 11 and result["tokens"] == 800
    assert result["milestone_steps"] == {"product": 3, "purchase": 6, "inspect": 10}
    assert result["actions"] == 10 and result["actions_total"] == 12  # actions after the sign-in, as the decisions
    assert result["condition"] == "docplan"
    write_attempt(tmp_path / "b", verified=True, final_amount=3)  # every milestone, but the final data is wrong
    assert not score(tmp_path / "b", task())["verified"]
    write_attempt(tmp_path / "c", verified=False, final_amount=4)
    assert not score(tmp_path / "c", task())["verified"] and score(tmp_path / "c", task())["last_milestone"] == "purchase"


def test_the_web_trace_uses_form_evidence_and_excludes_setup_and_keys():
    record = {"steps": [
        {"intent": "Enter tester to sign in", "action": {"type": "type", "text": "tester"}, "changed": True},
        {"intent": "Enter password", "action": {"type": "type", "text": "<<password>>"}, "changed": True},
        {"intent": "Wait for the page", "action": {"type": "wait"}, "changed": True},
        {"intent": "Name the product", "action": {"type": "type", "text": "Rice"}, "changed": True},
        {"intent": "Open suggestions", "action": {"type": "key", "text": "ArrowDown"}, "changed": True},
        {"intent": "Tap something that did nothing", "action": {"type": "click"}, "changed": False},
        {"intent": "Tap due date", "action": {"type": "click"}, "changed": False,
         "target": {"role": "textbox", "name": "A due date is required"}},
        {"intent": "No due date needed", "action": {"type": "click"}, "changed": True,
         "target": {"role": "checkbox", "name": "Never overdue"}},
        {"intent": "Save it", "action": {"type": "click"}, "changed": True},
    ]}
    assert web_trace(record, setup_step=2).splitlines() == [
        '1. Name the product (entered "Rice")',
        "2. Open suggestions",
        "3. The form indicated: A due date is required.",
        '4. Set the "Never overdue" option.',
        "5. Save it",
    ]


def test_every_condition_reads_the_same_pilot_prompt():
    assert system_prompt("pilot") is SYSTEM_PROMPT_PILOT
    assert "The GUIDE block, when present" in SYSTEM_PROMPT_PILOT
    assert "EXACT STEPS" not in SYSTEM_PROMPT_PILOT and "Some elements end with a note" not in SYSTEM_PROMPT_PILOT
    assert "typed as 6" in SYSTEM_PROMPT_PILOT


def test_stock_date_can_be_checked_against_the_date_it_was_opened():
    from parity.bugsign import holds, validate_conditions

    entry = {"opened_date": "2026-12-27 15:20:00", "best_before_date": "2027-01-06"}
    condition = {"probe": "stock", "item": [
        {"field": "best_before_date", "op": "==", "value_of": "opened_date", "offset_days": 10}
    ]}
    validate_conditions([condition], {"stock"})
    assert holds(condition, {"stock": probe([entry])}, {})
    assert not holds(condition, {"stock": probe([{**entry, "best_before_date": "2027-01-07"}])}, {})
    assert not holds(condition, {"stock": probe([{**entry, "opened_date": None}])}, {})


def test_individual_egg_units_count_an_egg_or_a_piece():
    from parity.bugsign import holds, validate_conditions

    condition = {"probe": "products", "item": [{"field": "qu_id_stock", "op": "in", "value": ["6", "2"]}]}
    validate_conditions([condition], {"products"})
    for unit in (2, 6):
        assert holds(condition, {"products": probe([{"qu_id_stock": unit}])}, {})
    assert not holds(condition, {"products": probe([{"qu_id_stock": 7}])}, {})
