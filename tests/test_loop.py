from helpers import FakeDriver

from parity.config import Limits
from parity.loop import run_steps
from parity.models import COMPLETED, CRASHED, GAVE_UP, POLICY_ERROR, STALLED, STEP_LIMIT, Action
from parity.policy import ScriptedPolicy

LIMITS = Limits(max_steps=6, max_stall=3, decision_retries=0)


def run(driver, policy, limits=LIMITS):
    lines = []
    result = run_steps(driver=driver, policy=policy, goal="save a title", hints=[], limits=limits, log=lines.append)
    return result, lines


def test_completed_journey_records_every_step():
    driver = FakeDriver()
    result, lines = run(driver, ScriptedPolicy([
        {"action": "type", "target": "Title", "text": "Hello"},
        {"action": "click", "target": "Save"},
    ]))
    assert result.status == COMPLETED
    assert [s.action["type"] for s in result.steps] == ["type", "click", "done"]
    assert [s.changed for s in result.steps] == [True, True, None]
    assert result.steps[0].target == {"role": "textbox", "name": "Title", "nth": 0}
    assert driver.saved and driver.title == "Hello"
    assert len(lines) == 3


def test_gave_up_carries_the_reason():
    result, _ = run(FakeDriver(), ScriptedPolicy([{"action": "fail", "reason": "blocked by a wall"}]))
    assert (result.status, result.message) == (GAVE_UP, "blocked by a wall")


def test_stalled_after_repeated_no_effect_steps():
    result, _ = run(FakeDriver(), ScriptedPolicy([{"action": "click", "target": "Dead"}] * 5))
    assert result.status == STALLED
    assert len(result.steps) == 3
    assert all(step.changed is False for step in result.steps)


def test_a_step_with_effect_resets_the_stall_counter():
    result, _ = run(FakeDriver(), ScriptedPolicy([
        {"action": "click", "target": "Dead"},
        {"action": "click", "target": "Dead"},
        {"action": "type", "target": "Title", "text": "A"},
        {"action": "click", "target": "Dead"},
        {"action": "click", "target": "Dead"},
    ]))
    assert result.status == COMPLETED


def test_step_limit():
    limits = Limits(max_steps=2, max_stall=5, decision_retries=0)
    result, _ = run(FakeDriver(), ScriptedPolicy([
        {"action": "type", "target": "Title", "text": "A"},
        {"action": "type", "target": "Title", "text": "B"},
        {"action": "type", "target": "Title", "text": "C"},
    ]), limits)
    assert result.status == STEP_LIMIT
    assert len(result.steps) == 2


def test_wait_does_not_count_as_stalling():
    result, _ = run(FakeDriver(), ScriptedPolicy([{"action": "wait"}] * 4))
    assert result.status == COMPLETED


def test_after_two_waits_in_vain_the_agent_is_told_to_do_something_else():
    """Four waits on an empty list that was there at once when it was opened anew (nextcloud-7925, 2026-12-24)."""
    class Waiter:
        name = "waiter"
        kinds = ["wait", "wait", "wait", "type", "wait", "done"]

        def __init__(self):
            self.feedbacks = []

        def next_action(self, ctx):
            self.feedbacks.append(ctx.feedback)
            kind = self.kinds[len(self.feedbacks) - 1]
            title = next(e.id for e in ctx.observation.elements if e.name == "Title")
            return Action(kind, kind, element=title, text="A") if kind == "type" else Action(kind, kind)

        def usage(self):
            return {}

    for platform, pull in (("web", False), ("android", True)):
        policy, driver = Waiter(), FakeDriver()
        driver.platform = platform
        run(driver, policy, Limits(max_steps=9, max_stall=3, decision_retries=0))
        told = ["in a row without a change" in (text or "") for text in policy.feedbacks]
        assert told == [False, False, True, True, False, False]
        assert "wait number 3" in policy.feedbacks[3] and ("scroll up" in policy.feedbacks[3]) == pull


def test_action_error_is_recorded_and_reported_as_feedback():
    class Recorder:
        name = "recorder"

        def __init__(self):
            self.feedbacks = []

        def next_action(self, ctx):
            self.feedbacks.append(ctx.feedback)
            if len(self.feedbacks) == 1:
                return Action("click", "press the broken button", element=2)
            return Action("done", "stop", reason="enough")

        def usage(self):
            return {}

    policy = Recorder()
    result, _ = run(FakeDriver(), policy)
    assert result.status == COMPLETED
    assert result.steps[0].error == "the element is covered by another element"
    assert policy.feedbacks[1].startswith("ERROR: the step could not be performed")


def test_scripted_policy_error_ends_the_run_as_policy_error():
    result, lines = run(FakeDriver(), ScriptedPolicy([{"action": "click", "target": "Nowhere"}], max_waits=2))
    assert result.status == POLICY_ERROR
    assert "no element named 'Nowhere'" in result.message and "waited 2 times" in result.message
    assert [step.action["type"] for step in result.steps] == ["wait", "wait"]
    assert "Wait for 'Nowhere' to appear" in lines[0]


def test_default_wait_allowance_fits_inside_the_shipped_step_limit():
    # A missing element must end with a message naming it, not with the step limit.
    from pathlib import Path

    from parity.config import load_config
    from parity.policy import SCRIPT_MAX_WAITS

    shipped = load_config(Path(__file__).resolve().parents[1] / "config" / "gitea", "scripts.toml")
    longest = max(len(steps) for steps in shipped.scripts.values())
    assert longest + SCRIPT_MAX_WAITS < shipped.service.limits.max_steps
    result, _ = run(FakeDriver(), ScriptedPolicy([{"action": "click", "target": "Nowhere"}]),
                    Limits(max_steps=SCRIPT_MAX_WAITS + 1, max_stall=3, decision_retries=0))
    assert result.status == POLICY_ERROR


def test_invalid_decision_from_a_careless_policy_is_stopped_by_the_loop():
    class Careless:
        name = "careless"

        def next_action(self, ctx):
            return Action("click", "press a disabled button", element=4)

        def usage(self):
            return {}

    driver = FakeDriver()
    result, _ = run(driver, Careless())
    assert result.status == POLICY_ERROR
    assert "is disabled" in result.message
    assert driver.actions == []  # nothing unvalidated reached the app


def test_crash_is_detected_by_the_loop_not_the_policy():
    result, _ = run(FakeDriver(crash_on_save=True), ScriptedPolicy([
        {"action": "type", "target": "Title", "text": "Hello"},
        {"action": "click", "target": "Save"},
        {"action": "click", "target": "Save"},
    ]))
    assert result.status == CRASHED
    assert result.crash == "FATAL EXCEPTION: main"
    assert len(result.steps) == 2


def test_an_environment_failure_in_the_policy_is_not_turned_into_a_policy_error():
    # A model service that keeps answering other requests is an environment failure: the
    # journey must end as inconclusive (run_journey records ENV_ERROR), not as an app difference.
    import pytest

    from parity.errors import EnvError

    class Unreachable:
        name = "unreachable"

        def next_action(self, ctx):
            raise EnvError("the service answered 5 times without this request's id")

        def usage(self):
            return {}

    with pytest.raises(EnvError, match="without this request's id"):
        run(FakeDriver(), Unreachable())


def test_a_control_without_a_name_is_remembered_by_its_place_and_by_what_it_opened():
    from parity.loop import _opened, _target_of
    from parity.models import Observation, StepRecord, UiElement
    from parity.prompts import history_lines

    form = Observation("android", "app/.A", "app", (UiElement(0, "clickable", "", where="no label; top centre, 22% down"),
                                                     UiElement(1, "button", "Create", where="bottom right")), "")
    dates = Observation("android", "app/.A", "app", (UiElement(0, "checkbox", "Today"), UiElement(1, "button", "Okay"),
                                                      UiElement(2, "button", "Create")), "")
    target = _target_of(form, form.elements[0])
    assert target["where"] == "no label; top centre, 22% down" and "where" not in _target_of(form, form.elements[1])
    target["opened"] = _opened(form, dates)
    line = history_lines([StepRecord(1, "Open the date", {"type": "click", "element": 0}, target, "app/.A", True, None)])[0]
    assert "(no label; top centre, 22% down)" in line and "which opened: Today, Okay" in line
