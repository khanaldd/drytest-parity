"""Run folders, the live log, evidence per step, and where state and results live."""

import io
import json
from pathlib import Path

import pytest
from helpers import FakeDriver

from parity.config import Limits, load_config
from parity.errors import ConfigError
from parity.evidence import Evidence
from parity.loop import run_steps
from parity.models import Action
from parity.orchestrator import App
from parity.policy import ScriptedPolicy
from parity.runs import Results, follow, safe_name

SHIPPED = Path(__file__).resolve().parents[1] / "config" / "gitea"
LIMITS = Limits(max_steps=6, max_stall=3, decision_retries=0)


def test_runs_are_numbered_per_app_and_indexed(tmp_path):
    results = Results(tmp_path, "gitea")
    first = results.new_run(["test", "--target", "android"], {"llm": "compatible: muse"})
    second = results.new_run(["learn"], {"llm": None})
    assert (first.name, second.name) == ("run1", "run2")
    assert first.path == tmp_path / "gitea" / "runs" / "run1"
    first.record_phase("test-android", {"match": 4, "candidate_bugs": 1})
    first.finish("test-android: 4 match, 1 candidate bugs, 0 inconclusive")
    info = json.loads((first.path / "run.json").read_text(encoding="utf-8"))
    assert info["command"] == ["test", "--target", "android"]
    assert info["phases"]["test-android"]["candidate_bugs"] == 1
    assert info["outcome"].startswith("test-android: 4 match") and "finished" in info
    index = (tmp_path / "gitea" / "runs.md").read_text(encoding="utf-8")
    assert index.index("| run2 |") < index.index("| run1 |")  # newest first
    assert "| running |" in index and "4 match" in index
    assert results.latest_run() == second.path


def test_a_run_number_taken_meanwhile_is_skipped(tmp_path):
    results = Results(tmp_path, "gitea")
    (tmp_path / "gitea" / "runs" / "run1").mkdir(parents=True)
    (tmp_path / "gitea" / "runs" / "notes").mkdir()
    assert results.new_run(["learn"], {}).name == "run2"


def test_journey_folders_never_overwrite_an_earlier_attempt(tmp_path):
    run = Results(tmp_path, "gitea").new_run(["test"], {})
    first = run.journey_dir("test-android", "create-repo")
    second = run.journey_dir("test-android", "create-repo")
    assert first.name == "create-repo" and second.name == "create-repo-attempt2"
    assert safe_name("a b/c") == "a-b-c"


def test_follow_prints_the_newest_run_log(tmp_path):
    results = Results(tmp_path, "gitea")
    run = results.new_run(["learn"], {})
    run.write_log("10:00:00  [web] create-repo  step 1: ...")
    out = io.StringIO()
    calls = iter([False, True])
    follow(results, None, out, poll_s=0, stop=lambda: next(calls))
    text = out.getvalue()
    assert "===== gitea / run1 =====" in text and "[web] create-repo  step 1" in text


def test_app_logs_with_timestamps_to_terminal_and_run_log_with_secrets_blanked(tmp_path, monkeypatch):
    monkeypatch.delenv("PARITY_RESULTS", raising=False)
    monkeypatch.delenv("PARITY_STATE", raising=False)
    lines = []
    app = App(tmp_path, load_config(SHIPPED), lines.append)
    run = app.start_run(["learn", "--policy", "scripted"], "scripted")
    app.log(f"typed {app.service.account.password} into Password")
    app.finish_run("learn: 5 of 5 references learned")
    assert run.path == tmp_path / "results" / "gitea" / "runs" / "run1"
    logged = (run.path / "log.txt").read_text(encoding="utf-8")
    assert "typed ******** into Password" in logged and app.service.account.password not in logged
    assert lines[0][2] == ":" and lines[0][8:10] == "  "  # HH:MM:SS, then the message
    assert "run1 finished: learn: 5 of 5 references learned" in logged


def test_state_and_results_folders_can_be_moved(tmp_path, monkeypatch):
    monkeypatch.setenv("PARITY_STATE", str(tmp_path / "linux-state"))
    monkeypatch.setenv("PARITY_RESULTS", "out")
    app = App(tmp_path / "project", load_config(SHIPPED), print)
    assert app.state_dir == (tmp_path / "linux-state").resolve()
    assert app.data_dir == (tmp_path / "linux-state" / "gitea").resolve()
    assert app.results.root == (tmp_path / "project" / "out" / "gitea").resolve()


def test_old_memory_is_moved_into_the_results_folder(tmp_path, monkeypatch):
    monkeypatch.delenv("PARITY_RESULTS", raising=False)
    monkeypatch.delenv("PARITY_STATE", raising=False)
    old = tmp_path / ".parity" / "memory" / "gitea"
    old.mkdir(parents=True)
    (old / "create-repo.json").write_text("{}", encoding="utf-8")
    App(tmp_path, load_config(SHIPPED), print)
    assert (tmp_path / "results" / "gitea" / "memory" / "create-repo.json").is_file()
    assert not old.exists()


@pytest.mark.parametrize("value", [".parity/gitea", "../gitea", "/abs/gitea"])
def test_server_folders_must_be_names_inside_the_state_folder(tmp_path, value):
    import shutil

    target = tmp_path / "cfg"
    shutil.copytree(SHIPPED, target)
    path = target / "service.toml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('data_dir = "gitea"', f'data_dir = "{value}"'), encoding="utf-8")
    with pytest.raises(ConfigError, match="folder name inside the state folder"):
        load_config(target)


class ShootingDriver(FakeDriver):
    def __init__(self):
        super().__init__()
        self.highlighted = []

    def highlight(self, action, observation):
        self.highlighted.append(action.type)

    def screenshot(self, path):
        path.write_bytes(b"\x89PNG fake")


def test_evidence_records_every_step_with_screen_screenshot_and_timing(tmp_path):
    driver = ShootingDriver()
    evidence = Evidence(tmp_path / "create-repo", lambda text: text.replace("Hello", "*****"))
    policy = ScriptedPolicy([
        {"action": "type", "target": "Title", "text": "Hello", "intent": "Enter the title"},
        {"action": "click", "target": "Save", "intent": "Save it"},
    ])
    lines = []
    result = run_steps(driver=driver, policy=policy, goal="save", hints=[], limits=LIMITS, log=lines.append,
                       recorder=evidence)
    assert result.status == "completed"
    folder = tmp_path / "create-repo"
    steps = [json.loads(line) for line in (folder / "steps.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [step["action"]["type"] for step in steps] == ["type", "click", "done"]
    assert steps[0]["action"]["text"] == "*****"  # secrets and the like are blanked in evidence
    assert steps[1]["changed"] is True and "decide_seconds" in steps[1]
    assert (folder / "steps" / "step-01.png").read_bytes().startswith(b"\x89PNG")
    assert '[0] textbox "Title"' in (folder / "steps" / "step-01-screen.txt").read_text(encoding="utf-8")
    assert driver.highlighted == ["type", "click", "done"]
    assert lines[0] == 'step 1: Enter the title [type "Hello" on textbox "Title"]'


def test_evidence_keeps_the_llm_exchange_and_survives_screenshot_failures(tmp_path):
    class Broken(FakeDriver):
        def screenshot(self, path):
            raise RuntimeError("no display")

    class Talker:
        name = "fake-llm"
        system_prompt = "You are driving a real application."

        def __init__(self):
            self.last_exchange = []

        def next_action(self, ctx):
            self.last_exchange = [{"prompt": "GOAL ...", "reply": '{"action": "done"}'}]
            return Action("done", "finish", reason="saved")

        def usage(self):
            return {}

    evidence = Evidence(tmp_path / "j", lambda text: text)
    run_steps(driver=Broken(), policy=Talker(), goal="g", hints=[], limits=LIMITS, log=lambda _l: None,
              recorder=evidence)
    llm = json.loads((tmp_path / "j" / "steps" / "step-01-llm.json").read_text(encoding="utf-8"))
    assert llm["attempts"][0]["reply"] == '{"action": "done"}'
    assert (tmp_path / "j" / "llm-system-prompt.txt").read_text(encoding="utf-8").startswith("You are driving")
    assert "no display" in (tmp_path / "j" / "evidence-errors.txt").read_text(encoding="utf-8")


def test_show_browser_can_come_from_the_env_file(monkeypatch):
    from parity.cli import _show_browser, build_parser

    args = build_parser().parse_args(["learn"])
    monkeypatch.delenv("PARITY_SHOW_BROWSER", raising=False)
    assert _show_browser(args) is False
    monkeypatch.setenv("PARITY_SHOW_BROWSER", "on")
    assert _show_browser(args) is True
    assert build_parser().parse_args(["test", "--no-screenshots"]).no_screenshots is True
    assert build_parser().parse_args(["watch", "--run", "run3"]).run == "run3"


def test_sign_in_evidence_has_no_screenshots(tmp_path):
    from parity.models import StepRecord

    app = App(tmp_path, load_config(SHIPPED), lambda _line: None)
    app.start_run(["setup", "--platform", "android"], "scripted")
    signing_in = app.new_evidence("setup-android", "android-login", screenshots=False)
    journey = app.new_evidence("test-android", "create-repo")
    driver = ShootingDriver()
    step = StepRecord(index=1, intent="type the token", action={"type": "type"}, target=None, location="x")
    signing_in.before_action(step, driver.observe(), None, driver)
    journey.before_action(step, driver.observe(), None, driver)
    assert not (signing_in.folder / "steps" / "step-01.png").exists()
    assert (signing_in.folder / "steps" / "step-01-screen.txt").exists()
    assert (journey.folder / "steps" / "step-01.png").exists()


def test_steps_record_where_the_used_element_is(tmp_path):
    # The step report draws a box around the element the agent used; the place is taken from the screen
    # the step was decided on. A step without an element (back, wait) has no place.
    from parity.models import Observation, StepRecord, UiElement

    evidence = Evidence(tmp_path / "j", lambda text: text, screenshots=False)
    screen = Observation(platform="android", location="a/.Main", title="t", text="", elements=(
        UiElement(id=0, role="button", name="Merge", bounds=(40, 1100, 1040, 1230)),
        UiElement(id=1, role="button", name="Close"),
    ))
    steps = [
        StepRecord(index=1, intent="merge", action={"type": "click", "element": 0}, target=None, location="a"),
        StepRecord(index=2, intent="close", action={"type": "click", "element": 1}, target=None, location="a"),
        StepRecord(index=3, intent="go back", action={"type": "back"}, target=None, location="a"),
    ]
    for step in steps:
        evidence.before_action(step, screen, None, None)
        evidence.after_action(step, 1.0, 2.0)
    lines = [json.loads(line) for line in (tmp_path / "j" / "steps.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [line["bounds"] for line in lines] == [[40, 1100, 1040, 1230], None, None]
