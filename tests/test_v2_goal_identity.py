"""A v2 task whose goal names its dates ({friday}) is still the same task (2026-12-20: KitchenOwl kol-b failed every run
before its first step, because the rendered goal was compared with the goal as written)."""
import tomllib
from pathlib import Path

import pytest

from parity.config import load_config, render
from parity.journey_verify import load_task
from parity.journeys.plan import compile_plan, load_plan
from parity.orchestrator import same_task_goal

CONFIGS = sorted(p for p in Path("tests/data/gui/config").glob("own-*") if (p / "pilot-v2.toml").exists())


def tasks():
    for directory in CONFIGS:
        spec = tomllib.loads((directory / "pilot-v2.toml").read_text(encoding="utf-8"))
        for journey in load_config(directory).journeys:
            if journey.blank and journey.id in spec:
                yield directory, journey


@pytest.mark.parametrize("directory,journey", list(tasks()), ids=lambda x: getattr(x, "id", getattr(x, "name", "")))
def test_every_owned_v2_journey_is_its_own_task(directory, journey):
    assert same_task_goal(journey, load_task(directory, journey.id))


def test_a_goal_with_dates_is_the_same_task_but_another_goal_is_not():
    directory = Path("tests/data/gui/config/own-kitchenowl")
    journey = next(j for j in load_config(directory).journeys if j.id == "kol-b-meal-plan")
    task = load_task(directory, journey.id)
    assert "{friday}" in journey.goal
    rendered = render(journey.goal, {"friday": "2026-12-25", "saturday": "2026-12-26"}, "goal")
    assert rendered != task.goal and same_task_goal(journey, task)

    class Other:
        goal = journey.goal.replace("Pizza", "Lasagne")

    assert not same_task_goal(Other, task)


def test_a_plan_compiled_for_the_task_goal_loads_for_it(tmp_path):
    """The website memory is compiled for the task's goal as written; the app run loads it with that same text.
    Loaded with the rendered goal it would be refused, and the memory arm would run without its memory."""
    from parity.journeys.plan import website_source
    from test_website_route import KOMGA, write_run

    goal = "Create a read list 'Crossover Event' on Friday ({friday}) with Skyline #3 and Night Shift #2."
    data = compile_plan(None, goal, "webguide", website_source(write_run(tmp_path / "web", KOMGA, saved={6, 10})), "id")
    assert data["available"]
    assert any(f["id"] == "website-steps" for f in load_plan(data, data["sha"], "id", "webguide", goal))
    with pytest.raises(Exception):
        load_plan(data, data["sha"], "id", "webguide", render(goal, {"friday": "2026-12-25"}, "goal"))


def test_a_run_recorded_with_its_dates_filled_in_is_scored():
    """2026-12-20: Tandoor tan-a reached all three milestones on the server and was still scored 'incomplete evidence',
    because the run records its goal with {saturday} filled in and the scorer compared it with the goal as written."""
    from parity.journey_verify import same_goal

    task = load_task(Path("tests/data/gui/config/own-tandoor"), "tan-a-quiche-plan")
    assert "{saturday}" in task.goal
    ids = {"saturday": "2026-12-26", "sunday": "2026-12-27"}
    assert same_goal(task.goal.replace("{saturday}", "2026-12-26"), task, ids)
    assert same_goal(task.goal, task, ids) and same_goal(None, task, ids)
    # Another date than the run's own fixture, another goal, or a date the run never looked up: not this task.
    assert not same_goal(task.goal.replace("{saturday}", "2026-12-19"), task, ids)
    assert not same_goal(task.goal.replace("quiche", "tart").replace("{saturday}", "2026-12-26"), task, ids)
    assert not same_goal(task.goal.replace("{saturday}", "2026-12-26"), task, {})
