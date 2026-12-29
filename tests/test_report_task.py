"""Report mode (report_task.py, PARITY_TASK=report): the agents get the bug report as the reporter wrote it, not the goal."""

from pathlib import Path

import pytest
from helpers import FakeDriver

from parity.config import Limits, load_config
from parity.errors import ConfigError
from parity.loop import run_steps
from parity.models import COMPLETED, Action
from parity.policy import LLMPolicy
from parity.prompts import SYSTEM_PROMPT, SYSTEM_PROMPT_REPORT, system_prompt
from parity.report_task import load_report, plain_report, report_file, report_goal, signin_part, task_mode

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "dataset"
ENTRIES = sorted(path.parent.name for path in DATASET.glob("*/bug-report.txt"))


def _blank_goals():
    import tomllib

    found = []
    for path in sorted((ROOT / "config").glob("*/journeys.toml")):
        if path.parent.name.startswith(("pilot-", "own-")):  # own-*: owned copies of pilot sites
            continue  # the journey pilot's goals are the short user goals; their sign-in is the journey's `signin`
        for journey in tomllib.loads(path.read_text(encoding="utf-8")).get("journey", []):
            if journey.get("blank"):
                found.append((path.parent.name, " ".join(str(journey.get("goal", "")).split())))
    return found


BLANK_GOALS = _blank_goals()


def report(slug):
    return plain_report(report_file(ROOT, slug).read_text(encoding="utf-8"))


def test_the_report_of_the_older_layout_is_the_title_and_the_text_only():
    text = report("nccookbook-118")
    assert text.startswith("NoSuchMethodError: addAll\n\n")
    assert "Click the + button to create the recipe" in text and "An error is thrown and displayed." in text
    # Attachments belong to the report. The archival header and comments do not.
    assert "user-images.githubusercontent.com" in text
    for left_out in ("Link:", "Fixed by", "67c20e26", "I found the issue and creating a fix", "COMMENT"):
        assert left_out not in text
    assert report("moneybuster-75").startswith("New bill - comment lost (v0.1.12)\n\n")  # the title with no project name


def test_the_report_of_the_newer_layouts_is_the_title_and_the_issue_body_only():
    komelia = report("komelia-109")
    assert komelia.startswith("[bug] In continuous reader mode") and "Keep Reading" in komelia
    assert "Comments (word for word)" not in komelia and "[image]" in komelia
    kitshn = report("kitshn-451")
    assert "much larger number" in kitshn and "Server Version" in kitshn
    for left_out in ("Fix:", "1be1de95", "joeShuff, 2026-10-03", "Fetched via"):
        assert left_out not in kitshn


@pytest.mark.parametrize("slug", ENTRIES)
def test_every_report_of_the_dataset_can_be_read_and_has_no_trace_of_the_fix_or_the_comments(slug):
    text = report(slug)
    assert len(text) > 150, f"{slug}: the report is empty or nearly"
    header = report_file(ROOT, slug).read_text(encoding="utf-8")
    for line in header.splitlines():
        # The header's own lines (the link, the fix, the copying note) are not in what the agent reads.
        if line.startswith(("Link:", "Fix:", "Fixed by:", "Copied:", "Fetched via", "Issue:", "State:")):
            assert line.strip() not in text


def test_no_report_or_an_unreadable_one_is_an_error_not_an_empty_task(tmp_path):
    with pytest.raises(ConfigError, match="no bug report for 'no-such-bug'"):
        load_report(ROOT, "no-such-bug")
    folder = tmp_path / "dataset" / "x"
    folder.mkdir(parents=True)
    (folder / "bug-report.txt").write_text("nothing in a known layout", encoding="utf-8")
    with pytest.raises(ConfigError, match="layout the tool cannot read"):
        load_report(tmp_path, "x")


def test_the_task_the_agent_reads_is_the_report_and_two_notes_of_the_test():
    goal = report_goal("Title\n\nThe text.", "ab12cd34")
    assert goal.startswith("BUG REPORT (from a user of this application, as the user wrote it)\n\nTitle\n\nThe text.")
    assert "End the name of anything you create with the code ab12cd34." in goal
    assert "use a short ordinary one of your own" in goal
    for answer in ("Pancakes", "servings", "Breakfast"):  # nothing of a goal with values
        assert answer not in goal


def test_the_task_mode_comes_from_the_environment(monkeypatch):
    monkeypatch.delenv("PARITY_TASK", raising=False)
    assert task_mode() == "goal"
    monkeypatch.setenv("PARITY_TASK", " Report ")
    assert task_mode() == "report"
    monkeypatch.setenv("PARITY_TASK", "plan")
    with pytest.raises(ConfigError):
        task_mode()


def test_the_report_prompt_differs_from_the_normal_one_in_four_lines_seven_rules_and_drops_the_notes_rule(monkeypatch):
    normal, reported = SYSTEM_PROMPT.splitlines(), SYSTEM_PROMPT_REPORT.splitlines()
    # Report mode gives no notes beside the elements and no RUN MEMORY block, so that rule is left out (2026-12-10).
    notes = [index for index, line in enumerate(normal) if line.startswith("- Some elements end with a note")]
    # Seven rules of its own, for both app runs and the website: a mode is looked for on its own screen first (2026-12-23),
    # nothing is made or set that the report does not need, a sign-in is finished first, the report's pause is kept,
    # the server comes first, a field keeps its form, and what the application damaged stays so (2026-12-29).
    own = [index for index, line in enumerate(reported) if line.startswith((
        "- Look for a mode or an option on the very screen", "- Make a record, fill a field or change a setting only if",
        "- After signing in, read the next screens", "- When the report says that something happens by itself",
        "- When the SIGN-IN block has a server", "- When a field holds more than", "- When the application itself damages"))]
    assert len(notes) == 1 and len(own) == 7 and len(normal) + 6 == len(reported)
    del normal[notes[0]]
    for index in reversed(own):
        del reported[index]
    changed = [index for index, (a, b) in enumerate(zip(normal, reported, strict=True)) if a != b]
    assert len(changed) == 4
    assert "reproduce what the bug report under GOAL describes" in reported[changed[0]]
    assert "ordinary value of your own" in reported[changed[1]] and "Never make up a password" in reported[changed[1]]
    # A report ends where its failure shows: the agent does not save again and again after the reported error.
    assert "as soon as the application shows the failure the report describes" in reported[changed[2]]
    assert "an error that the bug report does not describe" in reported[changed[2]]
    # The memory of the website is the order and the values, not the website's clicks (report_memory.py).
    assert reported[changed[3]].startswith("- The WEBSITE MEMORY block, when present")
    assert "never look for the website's links or buttons" in reported[changed[3]]
    assert system_prompt("goal") is SYSTEM_PROMPT and system_prompt("report") is SYSTEM_PROMPT_REPORT

    class Client:
        name = "stand-in"

    monkeypatch.delenv("PARITY_TASK", raising=False)
    assert LLMPolicy(Client()).system_prompt == SYSTEM_PROMPT
    monkeypatch.setenv("PARITY_TASK", "report")
    assert LLMPolicy(Client()).system_prompt == SYSTEM_PROMPT_REPORT


class Typist:
    name = "llm-stand-in"

    def __init__(self, steps):
        self.steps = list(steps)

    def next_action(self, ctx):
        return self.steps.pop(0) if self.steps else Action("done", "finish", reason="done")

    def usage(self):
        return {}


def test_in_report_mode_the_agent_may_type_a_value_the_report_does_not_give():
    def run(free):
        driver = FakeDriver()
        agent = Typist([Action("type", "title", element=0, text="Weekly summary"), Action("click", "save", element=1)])
        result = run_steps(driver=driver, policy=agent, goal="BUG REPORT\n\nSaving does not work.", hints=[],
                           log=lambda _line: None, limits=Limits(max_steps=10, max_stall=5, decision_retries=0),
                           free_values=free)
        return result, driver

    result, driver = run(True)
    assert result.status == COMPLETED and driver.title == "Weekly summary"
    refused, driver = run(False)  # as before: not given, not typed
    assert driver.title != "Weekly summary" and refused.steps[0].error.startswith("REFUSED")


# ----- a blank journey (the app and the website start signed out): the report, and the sign-in sentence of the config -----


NO_ACCOUNT = "It asks for no user name and no password"


@pytest.mark.parametrize(("slug", "goal"), BLANK_GOALS, ids=[slug for slug, _goal in BLANK_GOALS])
def test_the_sign_in_of_every_blank_journey_is_found_and_holds_none_of_the_task(slug, goal):
    if NO_ACCOUNT in goal:  # Transmission, openHAB and the media server ask for none: the text says so and names no secret
        signin = goal.split(" Then ")[0]
        assert signin.startswith("Connect to the ") and "{server}" in signin and "<<" not in goal and "{run_tag}" not in signin
        return
    signin = signin_part(goal)
    assert signin, f"{slug}: no sign-in sentence before a 'Then ...' sentence"
    assert "<<password>>" in signin and goal.startswith(signin)
    # The task's values are all in what follows: what the agent creates holds the run's code, and none of it is given.
    assert "{run_tag}" not in signin and "Then" not in signin


def test_the_sign_in_part_is_the_sentences_before_the_first_then():
    goal = ("Sign in to the grocy server http://10.0.2.2:9250 as the user 'tester' with the password <<password>> (if the "
            "app asks for an API key instead, use <<token>>). Then create a product named 'Milk x1'. Then buy 3 of it.")
    assert signin_part(goal) == ("Sign in to the grocy server http://10.0.2.2:9250 as the user 'tester' with the password "
                                 "<<password>> (if the app asks for an API key instead, use <<token>>).")
    assert signin_part("Create a product named 'Milk'. Then buy 3 of it.") == ""  # no credential: not a sign-in
    assert signin_part("Sign in with the password <<password>> and create a product.") == ""  # no 'Then' sentence


class _Recorder:
    name = "recording stand-in"

    def __init__(self):
        self.contexts = []

    def next_action(self, ctx):
        self.contexts.append(ctx)
        return Action("done", "finish", reason="done")

    def usage(self):
        return {}


def _blank_run(tmp_path, monkeypatch, platform, driver=None):
    """One run of the blank journey of the qBitController test site, every outside part faked; the policy's first
    DecisionContext."""
    from parity import orchestrator
    from parity.config import load_config
    from parity.models import Observation, UiElement

    monkeypatch.setenv("PARITY_QBITCONTROLLER_119_TOKEN", "token-for-the-test")
    monkeypatch.setenv("PARITY_QBITCONTROLLER_119_PASSWORD", "password-for-the-test")
    config = load_config(ROOT / "tests" / "data" / "config" / "qbitcontroller-119")
    folder = tmp_path / "dataset" / "qbitcontroller-119"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "bug-report.txt").write_text(
        "Issue: https://example.invalid/issues/119\nTitle: Share ratio limit is not saved\n\nBody (word for word):\n---\n"
        "I set a share ratio limit on a torrent and it is gone afterwards.\n---\n\nComments (word for word):\n---\n"
        "maintainer: fixed in 0.8.5\n---\n", encoding="utf-8")
    app = orchestrator.App(tmp_path, config, lambda _line: None)
    policy = _Recorder()

    class Driver:
        def __init__(self):
            self.platform = platform

        def open(self):
            pass

        def versions(self):
            return {}

        def observe(self):
            return Observation(platform, "/", "app", (UiElement(0, "button", "OK"),), "")

        def act(self, action, observation):
            pass

        def crash_report(self):
            return None

        def close(self):
            pass

    monkeypatch.setattr(app, "run_fixtures", lambda *_a, **_k: None)
    monkeypatch.setattr(orchestrator, "_capture", lambda *_a: {})
    monkeypatch.setattr(orchestrator, "_settled_state", lambda *_a: {})
    monkeypatch.setattr(app, "make_driver", lambda *_a, **_k: driver or Driver())
    monkeypatch.setattr(app, "make_policy", lambda *_a, **_k: policy)
    run = orchestrator.run_journey(app, config.journey("set-ratio-limit"), platform, "scripted", None)
    assert run.status == COMPLETED and policy.contexts
    return run, policy.contexts[0]


@pytest.mark.parametrize("fills, expected", [
    (False, ["set the phone up", "empty the app", "open app", "undo the set-up"]),
    (True, ["set the phone up", "open app", "undo the set-up"]),  # the set-up has emptied the app itself, then filled it
])
def test_an_app_that_the_phone_setup_filled_is_not_emptied_again(tmp_path, monkeypatch, fills, expected):
    """jtx-1815, 2026-12-23: DAVx5 had brought the task lists into the app, then the run wiped the app's data."""
    from types import SimpleNamespace

    from parity import orchestrator
    from parity.drivers.android import AndroidDriver
    from parity.models import Observation, UiElement

    order: list[str] = []

    class Phone(AndroidDriver):
        def __init__(self):
            self.platform = "android"

        def clear_app_data(self):
            order.append("empty the app")

        def open(self):
            order.append("open app")

        versions = lambda self: {}  # noqa: E731
        observe = lambda self: Observation("android", "/", "app", (UiElement(0, "button", "OK"),), "")  # noqa: E731
        act = isolate = lambda self, *_a, **_k: None  # noqa: E731
        crash_report = close = lambda self: None  # noqa: E731

    setup = SimpleNamespace(fills_the_app=fills, start=lambda: order.append("set the phone up"),
                            stop=lambda: order.append("undo the set-up"))
    monkeypatch.setattr(orchestrator.App, "phone_setup", lambda *_a: setup)
    _blank_run(tmp_path, monkeypatch, "android", Phone())
    assert order == expected


@pytest.mark.parametrize("platform", ["web", "android"])
def test_a_blank_journey_in_report_mode_gets_the_report_and_the_sign_in_only(tmp_path, monkeypatch, platform):
    monkeypatch.setenv("PARITY_TASK", "report")
    run, ctx = _blank_run(tmp_path, monkeypatch, platform)
    assert ctx.goal.startswith("BUG REPORT (from a user of this application, as the user wrote it)\n\n"
                               "Share ratio limit is not saved\n\nI set a share ratio limit")
    assert f"End the name of anything you create with the code {run.run_tag}." in ctx.goal
    for not_given in ("Linux", "magnet", "share ratio of 2", "fixed in 0.8.5", "example.invalid"):
        assert not_given not in ctx.goal  # neither the journey's task and values nor the report's header and comments
    server = "http://10.0.2.2:9213" if platform == "android" else "http://127.0.0.1:9213"
    assert ctx.signin == (f"Connect to the qBittorrent server {server} as the user 'tester' with the password "
                          "<<password>> (if the app asks for a name for the server, call it 'Home').")
    assert run.versions["task"] == "report"


def test_a_blank_journey_given_the_goal_is_as_before(tmp_path, monkeypatch):
    monkeypatch.delenv("PARITY_TASK", raising=False)
    run, ctx = _blank_run(tmp_path, monkeypatch, "android")
    assert ctx.goal.startswith("Connect to the qBittorrent server") and f"Linux {run.run_tag}" in ctx.goal
    assert ctx.signin == ""  # the goal itself says how to sign in
    assert run.versions["task"] == "goal"


# ----- the app run with memory, given the report: everything the website's run learned, except the data it stored -----


def _two_part_guide():
    from parity.guide import Guide, GuideInput, GuidePart

    return Guide(
        result=["meal_plan: added 1 entry: servings 4"],
        done_sign="The meal plan shows Pancakes {run_tag} for dinner tomorrow",
        parts=[
            GuidePart(stores={"recipes": 1}, values=[GuideInput("Name", "Pancakes {run_tag}", "type"),
                                                     GuideInput("Servings", "4", "type")],
                      save="Save", intent="Save the recipe", path=["Recipes", "New recipe"]),
            GuidePart(stores={"meal_plan": 1}, values=[GuideInput("Day", "tomorrow", "select")],
                      save="Add to meal plan", intent="Add the recipe to the meal plan", path=["Meal plan"]),
        ])


def test_given_the_report_the_memory_holds_every_part_in_full_and_how_the_website_ended():
    lines = "\n".join(_two_part_guide().prompt_lines("full", {"run_tag": "ab12cd34"}, whole=True))
    assert 'Part 1 of 2: NOW: the website did "Save the recipe"' in lines
    assert 'Part 2 of 2: LATER: the website did "Add the recipe to the meal plan"' in lines
    for given in ('"Pancakes ab12cd34"', '"Recipes" > "New recipe"', '"Meal plan"', 'Day: "tomorrow"',
                  '(on the website: "Add to meal plan")',
                  'How the website\'s run ended, in its agent\'s words: "The meal plan shows Pancakes ab12cd34'):
        assert given in lines
    assert "servings 4" not in lines  # the stored data: it would tell the agent the default the bug gets wrong
    done = "\n".join(_two_part_guide().prompt_lines("full", {"run_tag": "ab12cd34"}, done=1, whole=True))
    assert "Part 1 of 2: DONE. Do not do it again." in done and '"Pancakes ab12cd34"' not in done.split("Part 2")[0]


def test_given_the_goal_a_later_part_is_only_named_as_before():
    lines = "\n".join(_two_part_guide().prompt_lines("full", {"run_tag": "ab12cd34"}))
    assert 'Part 2 of 2: LATER: the website did "Add the recipe to the meal plan"' in lines
    assert '"Meal plan"' not in lines and "tomorrow" not in lines and "How the website's run ended" not in lines


# ----- the control of an experiment given the report: a fixed-APK run that finished without the bug's difference -----


def test_a_control_given_the_report_passes_without_the_same_data_as_the_website():
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    import run_experiment as experiment

    passes = experiment.control_passes
    assert passes({"task": "report", "verdict": "STATE_MISMATCH", "target_found": "no"})  # its own values, no bug
    assert passes({"task": "report", "verdict": "STATE_MISMATCH", "target_found": "unconfirmed"})
    assert passes({"task": "report", "verdict": "PARITY_OK", "target_found": "-"})
    assert not passes({"task": "report", "verdict": "STATE_MISMATCH", "target_found": "yes"})  # a false alarm
    assert not passes({"task": "report", "verdict": "TARGET_INCOMPLETE", "target_found": "-"})  # not finished
    # Given the goal, as before: only the website's own data passes.
    assert passes({"task": "goal", "verdict": "PARITY_OK"}) and passes({"verdict": "PARITY_OK"})
    assert not passes({"task": "goal", "verdict": "STATE_MISMATCH", "target_found": "no"})

def test_baseline_never_reads_a_previous_web_reference(monkeypatch):
    from types import SimpleNamespace
    from parity import orchestrator
    from parity.models import RunRecord

    monkeypatch.setenv("PARITY_TASK", "report")
    def unexpected(*args):
        pytest.fail("baseline read website memory")
    app = SimpleNamespace(preflight=lambda _: None, prepare_device=lambda: None, memory_level="none",
                          memory=SimpleNamespace(load_reference=unexpected, load_guide=unexpected),
                          new_evidence=lambda *_: None, server=SimpleNamespace(stop=lambda: None),
                          log=lambda _: None, log_verdict=lambda *_: None, run=None)
    def capture(_app, journey, platform, policy, guide, *, evidence, reference):
        assert guide is None and reference is None
        return RunRecord(journey.id, platform, "report", {}, policy, status=COMPLETED)
    monkeypatch.setattr(orchestrator, "run_journey", capture)
    result, = orchestrator.test(app, (SimpleNamespace(id="x", blank=True),), "android", "llm", baseline=True)
    assert result.target.status == COMPLETED and result.reference is None


def test_partial_guide_and_full_handoff_are_distinct_from_a_scoring_reference(monkeypatch):
    from parity.compare import compare, REFERENCE_INVALID
    from parity.models import RunRecord, StepRecord
    from parity.guide import derive_guide
    from parity.orchestrator import usable_guide

    monkeypatch.setenv("PARITY_TASK", "report")
    web = RunRecord("j", "web", "report", {}, "llm", status="step_limit", versions={"task": "report"},
                    steps=[StepRecord(1, "Open recipes", {"type": "click"},
                                      {"name": "Recipes", "role": "link"}, "/", changed=True)])
    assert not usable_guide(web)  # A partial trace is inspectable, never runnable as website memory.
    assert compare("j", web, web).kind == REFERENCE_INVALID
    assert "Partial website" in "\n".join(derive_guide(web).briefing({}))
    assert "Open recipes" in "\n".join(derive_guide(web).current_route({}, 0))
    web.versions = {"task": "goal"}
    assert not usable_guide(web)


def test_a_compact_route_keeps_the_current_values_and_the_later_goal():
    guide = _two_part_guide()
    guide.follow_up = ["Reopen the meal and inspect its servings"]
    guide.raw = ["Open Recipes", "Type a name", "Submit", "Open Meal plan"]
    initial = "\n".join(guide.briefing({"run_tag": "X"}))
    current = "\n".join(guide.current_route({"run_tag": "X"}, done=0))
    assert len(current) < len(initial)
    assert '"Pancakes X"' in current and "Add the recipe to the meal plan" in current
    assert "Reopen the meal" in initial and "Type a name" in initial
    assert "Reopen the meal" in "\n".join(guide.current_route({"run_tag": "X"}, done=1))

def test_stalled_stateless_prompt_keeps_the_current_checkpoint():
    guide = _two_part_guide()
    variables = {"run_tag": "X"}
    class Recorder:
        name = "test"
        def __init__(self):
            self.hints = []
        def next_action(self, ctx):
            self.hints.append("\n".join(ctx.hints))
            return (Action("click", "try", element=3) if len(self.hints) == 1
                    else Action("done", "finish", reason="done"))

    policy = Recorder()
    result = run_steps(driver=FakeDriver(), policy=policy, goal="test", hints=guide.briefing(variables),
                       memory=lambda: guide.current_route(variables, 1),
                       recovery_memory=lambda: guide.briefing(variables, done=1),
                       free_values=True, limits=Limits(max_steps=4, max_stall=3, decision_retries=0), log=lambda _: None)
    assert result.status == COMPLETED
    assert "Part 1 of 2: NOW" in policy.hints[0]
    assert "Part 1 of 2: DONE" in policy.hints[1] and "Part 2 of 2: NOW" in policy.hints[1]

@pytest.mark.parametrize("guided", [False, True])
@pytest.mark.parametrize("crash", [False, True])
def test_back_into_an_unopened_android_app_recovers_before_the_next_decision(guided, crash):
    from dataclasses import replace
    from parity.models import CRASHED

    class Phone(FakeDriver):
        platform = "android"
        location = "target.app/Main"

        def observe(self):
            return replace(super().observe(), platform=self.platform, location=self.location)

        def act(self, action, observation):
            self.location = "old.app/Login"
            self.crashed = crash

        def restart_app(self):
            self.location = "target.app/Main"

    class Policy:
        name = "llm"

        def next_action(self, ctx):
            assert ctx.observation.location == "target.app/Main"
            if ctx.step_index == 0:
                return Action("back", "return to the list")
            assert ("Back exited the test app" if ctx.step_index == 1 else "Read the report again") in ctx.feedback
            return Action("done", "record the result", reason="finished")

    stats = {}
    result = run_steps(driver=Phone(), policy=Policy(), goal="bug report", hints=["guide"] if guided else [],
                       report_route=(lambda screen, stalled: ["next part"]) if guided else None,
                       limits=Limits(max_steps=3, max_stall=2, decision_retries=0), log=lambda _: None, free_values=True, stats=stats)
    assert result.status == (CRASHED if crash else COMPLETED)
    assert stats["restarts"] == (0 if crash else 1)


def test_partial_web_route_retrieves_only_matching_details_after_a_stall():
    from helpers import element, screen
    from parity.guide import Guide, GuideInput

    page = screen("/edit", element(0, "textbox", "Servings"))
    raw = ["Switch account and view notifications", "Type Servings and submit"]
    guide = Guide(web_status="stuck", plan=["Switch account", "Open Servings"],
                  inputs=[GuideInput("Servings", "4", "type")], raw=raw,
                  avoid=["Opening notifications failed"])
    ordinary = "\n".join(guide.current_route({}, 0, page))
    blocked = "\n".join(guide.current_route({}, 0, page, stalled=True))
    assert "Partial route" in ordinary and "Open Servings" in ordinary and '"4"' in ordinary
    assert "Type Servings and submit" in blocked and "notifications" not in blocked
    assert raw[0] in "\n".join(guide.briefing({}))


@pytest.mark.parametrize("platform", ["web", "android"])
def test_long_goal_mode_keeps_the_configured_goal_without_an_issue_report(tmp_path, monkeypatch, platform):
    monkeypatch.setenv("PARITY_TASK", "goal")
    monkeypatch.setenv("PARITY_LONG_GOAL", "1")
    run, ctx = _blank_run(tmp_path, monkeypatch, platform)
    assert run.versions["task"] == "goal" and len(run.versions["batch_goal"]) == 64
    assert f"Linux {run.run_tag}" in ctx.goal
    assert not ctx.hints


def test_per_journey_setup_defers_initial_signin_but_other_sites_still_require_it(monkeypatch):
    from types import SimpleNamespace
    from parity import orchestrator
    from parity.models import RunRecord

    checks = []
    app = SimpleNamespace(preflight=lambda _: None, prepare_device=lambda: None, memory_level="none",
                          service=SimpleNamespace(android=SimpleNamespace(sign_in_per_journey=True)),
                          check_android_setup=lambda: checks.append("check"),
                          new_evidence=lambda *_: None, server=SimpleNamespace(stop=lambda: None),
                          log=lambda _: None, log_verdict=lambda *_: None, run=None)
    def capture(_app, journey, platform, policy, guide, *, evidence, reference):
        return RunRecord(journey.id, platform, "report", {}, policy, status=COMPLETED)
    monkeypatch.setattr(orchestrator, "run_journey", capture)
    journeys = (SimpleNamespace(id="x", blank=False),)
    orchestrator.test(app, journeys, "android", "llm", baseline=True)
    assert checks == []
    app.service.android.sign_in_per_journey = False
    orchestrator.test(app, journeys, "android", "llm", baseline=True)
    assert checks == ["check"]


def test_done_is_asked_back_once_in_every_app_run_of_a_report_and_nowhere_else():
    """Invoice Ninja's run with memory reached the same end by another way than the reported one (2026-12-22)."""
    class Phone(FakeDriver):
        platform = "android"

    class Policy:
        name = "llm"

        def __init__(self):
            self.seen = []

        def next_action(self, ctx):
            self.seen.append(ctx.feedback)
            return Action("done", "record the result", reason="finished")

    def asked(driver, **options):
        policy = Policy()
        result = run_steps(driver=driver, policy=policy, goal="bug report", hints=[],
                           limits=Limits(max_steps=5, max_stall=2, decision_retries=0), log=lambda _: None, **options)
        assert result.status == COMPLETED
        return ["Read the report again" in text for text in policy.seen]

    assert asked(Phone(), free_values=True) == [False, True]
    assert asked(Phone()) == asked(FakeDriver(), free_values=True) == [False]


def test_the_app_can_be_told_to_start_in_another_way_than_the_website():
    root = Path(__file__).resolve().parents[1]
    for slug in ("fossify-641", "fossify-1019", "etar-2197"):
        journey = load_config(root / "config" / slug).journeys[0]
        web, phone = journey.signin_for("web"), journey.signin_for("android")
        assert "<<password>>" in web and "in the app" not in web.casefold() and web != phone
    same = load_config(root / "config" / "grocy-758").journeys[0]
    assert same.signin_for("web") == same.signin_for("android") == same.signin


def test_a_tap_without_effect_tells_what_the_application_marks_in_red():
    class Phone(FakeDriver):
        platform = "android"
        broken = False

        said = "At least one member is needed"

        def red_fields(self, observation):
            if self.broken:
                raise OSError("no picture")
            return ["Password", "E-mail"]

    class Policy:
        name = "llm"

        def __init__(self):
            self.seen = []

        def next_action(self, ctx):
            self.seen.append(ctx.feedback)
            return Action("click", "Save", element=3) if ctx.step_index == 0 else Action("done", "stop", reason="finished")

    for broken in (False, True):
        phone, policy = Phone(), Policy()
        phone.broken = broken
        result = run_steps(driver=phone, policy=policy, goal="bug report", hints=[],
                           limits=Limits(max_steps=3, max_stall=3, decision_retries=0), log=lambda _: None)
        assert result.status == COMPLETED and "no visible effect" in policy.seen[1]
        assert 'message for a moment: "At least one member is needed"' in policy.seen[1]
        assert ('marks in red, which the text here does not show: "Password", "E-mail"' in policy.seen[1]) == (not broken)
