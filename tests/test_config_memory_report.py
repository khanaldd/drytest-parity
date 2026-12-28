import shutil
from pathlib import Path

import pytest

from parity.compare import STATE_MISMATCH, Verdict
from parity.config import load_config, render
from parity.errors import ConfigError
from parity.memory import MemoryStore, hints_from
from parity.models import COMPLETED, RunRecord, StepRecord
from parity.orchestrator import JourneyResult
from parity.report import counts, render_markdown, write_report
from parity.state import Difference, check_expectations

SHIPPED = Path(__file__).resolve().parents[1] / "config" / "gitea"


def test_shipped_configuration_loads_with_both_script_files():
    config = load_config(SHIPPED, "scripts.toml")
    assert config.service.name == "gitea"
    assert config.service.llm.model == "claude-opus-5-5"
    assert [j.id for j in config.journeys] == ["create-repo", "create-issue", "comment-issue", "close-issue", "star-repo"]
    assert {s.platform for s in config.setup} == {"web", "android"}
    for journey in config.journeys:
        assert f"{journey.id}.web" in config.scripts
    assert "web-login.web" in config.scripts
    faulty = load_config(SHIPPED, "scripts.faulty.toml")
    assert faulty.scripts["close-issue.web"] == []


def test_select_and_unknown_journey():
    config = load_config(SHIPPED)
    assert [j.id for j in config.select(["star-repo"])] == ["star-repo"]
    assert len(config.select(None)) == 5
    with pytest.raises(ConfigError, match="no journey with id 'nope'"):
        config.select(["nope"])


def test_render():
    assert render("a {x} b {y}", {"x": "1", "y": "2"}, "here") == "a 1 b 2"
    assert render("no placeholders {} {1}", {}, "here") == "no placeholders {} {1}"
    with pytest.raises(ConfigError, match=r"here: no value for placeholder \{z\}"):
        render("{z}", {}, "here")


def edited_copy(tmp_path: Path, filename: str, old: str, new: str) -> Path:
    target = tmp_path / "cfg"
    shutil.copytree(SHIPPED, target)
    path = target / filename
    text = path.read_text()
    assert old in text, f"test setup: {old!r} not found in {filename}"
    path.write_text(text.replace(old, new, 1))
    return target


@pytest.mark.parametrize(
    "filename, old, new, fragment",
    [
        ("service.toml", 'port = 3000', 'port = 3000\ncolour = "red"', "unknown key"),
        ("service.toml", 'port = 3000', 'port = "3000"', "'port' must be of type int"),
        ("service.toml", 'port = 3000', 'port = 0', "port must be between"),
        ("service.toml", 'provider = "claude"', 'provider = "other"', "provider must be one of"),
        ("service.toml", 'structured = "json_schema"', 'structured = "xml"', "structured must be one of"),
        ("service.toml", 'max_tokens = 16000', 'max_tokens = 0', "max_tokens must be at least 1"),
        ("service.toml", "decision_retries = 2", "decision_retries = 2\nmax_repeats = 1",
         "max_repeats must be between 2 and 20"),
        ("service.toml", 'effort = "medium"', 'effort = "extreme"', "effort must be one of"),
        ("service.toml", 'reset = "none"', 'reset = "wipe"', "'reset' must be"),
        ("service.toml", 'sort_by = "name"', 'sort_by = "id"', "'sort_by' must be one of the 'keep' fields"),
        ("service.toml", 'headless = true', 'headless = 1', "'headless' must be of type bool"),
        ("journeys.toml", 'id = "star-repo"', 'id = "create-repo"', "duplicate id"),
        ("journeys.toml", 'id = "star-repo"', 'id = "Star Repo"', "must use lowercase"),
        ("journeys.toml", '{ probe = "starred", args = { owner = "{owner}" } }',
         '{ probe = "starred", args = { } }', "needs args"),
        ("journeys.toml", '{ probe = "starred"', '{ probe = "galaxies"', "unknown probe"),
        ("journeys.toml", 'platform = "android"', 'platform = "ios"', "platform must be one of"),
        ("journeys.toml", 'start_path = "/tester/demo"\ngoal = "Star', 'start_path = "tester/demo"\ngoal = "Star',
         "must start with '/'"),
        ("journeys.toml", '{ probe = "repo", path = "stars_count", equals = "1" }',
         '{ probe = "issues", path = "stars_count", equals = "1" }', "does not use"),
    ],
)
def test_configuration_mistakes_are_rejected(tmp_path, filename, old, new, fragment):
    with pytest.raises(ConfigError, match=fragment):
        load_config(edited_copy(tmp_path, filename, old, new), "scripts.toml")


def test_script_for_unknown_journey_is_rejected(tmp_path):
    target = edited_copy(tmp_path, "scripts.toml", "[star-repo.web]", "[moon-repo.web]")
    with pytest.raises(ConfigError, match="unknown journey or setup id 'moon-repo'"):
        load_config(target, "scripts.toml")


def test_missing_config_file(tmp_path):
    with pytest.raises(ConfigError, match="config file not found"):
        load_config(tmp_path)


# ----- memory -----


def sample_run(platform="web", status=COMPLETED) -> RunRecord:
    return RunRecord(
        journey_id="create-repo", platform=platform, goal="Create a repo", params={"repo": "x"}, policy="scripted",
        status=status, message="ok",
        steps=[
            StepRecord(1, "Open the form", {"type": "click", "element": 3}, {"role": "link", "name": "New"}, "/", True),
            StepRecord(2, "Enter the name", {"type": "type", "element": 1, "text": "x"},
                       {"role": "textbox", "name": "Name"}, "/new", True),
            StepRecord(3, "Press a broken thing", {"type": "click", "element": 9}, {"role": "button", "name": "B"},
                       "/new", False, "covered"),
            StepRecord(4, "Finish", {"type": "done", "reason": "created"}, None, "/x"),
        ],
        state_before={"repo": {"status": 404, "data": None}},
        state_after={"repo": {"status": 200, "data": {"name": "x"}}},
        versions={"server": "1.0"}, usage={"calls": 4, "input_tokens": 100, "output_tokens": 20},
        started_at="2026-01-01T00:00:00Z", finished_at="2026-01-01T00:01:00Z",
    )


def test_memory_round_trip(tmp_path):
    store = MemoryStore(tmp_path / "memory")
    assert store.load_reference("create-repo") is None
    path = store.save_reference(sample_run())
    assert path == tmp_path / "memory" / "create-repo.json"
    loaded = store.load_reference("create-repo")
    assert loaded == sample_run()
    assert not list(path.parent.glob("*.tmp"))


def test_damaged_memory_file_is_reported(tmp_path):
    store = MemoryStore(tmp_path / "memory")
    store.save_reference(sample_run())
    store.path("create-repo").write_text("{ not json")
    with pytest.raises(ConfigError, match="is damaged"):
        store.load_reference("create-repo")
    store.path("create-repo").write_text('{"journey_id": "x", "surprise": 1}')
    with pytest.raises(ConfigError, match="is damaged"):
        store.load_reference("create-repo")


def test_hints_skip_failed_and_final_steps():
    assert hints_from(sample_run()) == [
        'Open the form [click on link "New"]',
        'Enter the name [type "x" on textbox "Name"]',
    ]


# ----- report -----


def test_report_lists_verdict_differences_and_steps(tmp_path):
    journey = load_config(SHIPPED).journey("create-repo")
    verdict = Verdict("create-repo", STATE_MISMATCH, "stored different data",
                      differences=[Difference("repo", "data.description", "hello", "")],
                      notes=["a note"])
    results = [JourneyResult(journey, sample_run("web"), sample_run("android"), verdict)]
    assert counts(results) == {"journeys": 1, "parity_ok": 0, "candidate_bugs": 1, "inconclusive": 0}
    text = render_markdown("gitea", "android", results)
    assert "| create-repo | STATE_MISMATCH | 4 | 4 | stored different data |" in text
    assert '- repo: data.description: reference="hello" target=""' in text
    assert '2. Enter the name [type "x" on textbox "Name"]' in text
    assert "(failed: covered)" in text
    assert "LLM use for the target run: 4 calls, 100 input tokens, 20 output tokens." in text
    folder = write_report(tmp_path / "run1" / "test-android", "gitea", "android", results)
    assert folder == tmp_path / "run1" / "test-android"
    written = (folder / "report.md").read_text(encoding="utf-8")
    assert written == text.replace(text.splitlines()[2], written.splitlines()[2])
    assert (folder / "report.json").is_file()


def test_record_goes_to_journeys_and_never_to_a_sign_in(tmp_path, monkeypatch):
    from parity.cli import _record, build_parser
    from parity.orchestrator import App

    config = load_config(SHIPPED)
    app = App(tmp_path, config, print, record=True)
    folder = tmp_path / "evidence"
    assert app.make_driver("web", "/", record_dir=folder)._record_dir == folder
    assert app.make_driver("android", "/", record_dir=folder)._record_dir == folder
    # A sign-in shows the password or the token: it is never recorded, whatever the caller asks.
    assert app.make_driver("web", "/", for_setup=True, record_dir=folder)._record_dir is None
    assert app.make_driver("android", "/", for_setup=True, record_dir=folder)._record_dir is None
    for command in (["learn"], ["test"], ["web", "gitea"], ["app", "gitea"], ["evaluate", "gitea"]):
        assert build_parser().parse_args([*command, "--record"]).record is True
        assert build_parser().parse_args(command).record is False
    monkeypatch.delenv("PARITY_RECORD", raising=False)
    assert _record(build_parser().parse_args(["learn"])) is False
    monkeypatch.setenv("PARITY_RECORD", "on")
    assert _record(build_parser().parse_args(["learn"])) is True


def test_web_driver_saves_one_video_per_page(tmp_path):
    from parity.drivers.web import WebDriver

    saved: list[str] = []

    class FakeVideo:
        def __init__(self, fail: bool = False):
            self.fail = fail

        def save_as(self, path: str) -> None:
            if self.fail:
                raise RuntimeError("disk full")
            saved.append(Path(path).name)

        def delete(self) -> None:
            pass

    driver = WebDriver("http://127.0.0.1:1", record_dir=tmp_path)
    (tmp_path / ".video").mkdir()
    driver._save_videos([FakeVideo(), FakeVideo(), FakeVideo(fail=True)])
    assert saved == ["recording.webm", "recording-2.webm"]
    assert [path.name for path in driver.recordings] == ["recording.webm", "recording-2.webm"]
    assert driver.recording_problems == ["could not save recording-3.webm: disk full"]
    assert not (tmp_path / ".video").exists()


def test_show_browser_overrides_headless_for_web_only(tmp_path):
    from parity.cli import build_parser
    from parity.orchestrator import App

    config = load_config(SHIPPED)
    assert config.service.web.headless is True
    assert App(tmp_path, config, print).make_driver("web", "/")._headless is True
    assert App(tmp_path, config, print, show_browser=True).make_driver("web", "/")._headless is False
    for command in (["learn"], ["test"], ["setup", "--platform", "web"], ["observe"], ["demo"]):
        assert build_parser().parse_args([*command, "--show-browser"]).show_browser is True
        assert build_parser().parse_args(command).show_browser is False


def _repo_state(repos):
    by_name = {repo["name"]: repo for repo in repos}
    target = by_name.get("parity-notes")
    return {
        "repo": {"status": 200 if target else 404,
                 "data": dict(target, archived=False, owner={"login": "tester"}) if target else None},
        "repos": {"status": 200, "data": sorted(repos, key=lambda repo: repo["name"])},
    }


CREATE_REPO_VARIABLES = {"owner": "tester", "repo": "parity-notes", "desc": "Created by a parity journey"}
NEW_REPO = {"name": "parity-notes", "description": "Created by a parity journey", "private": False}
SEED_REPO = {"name": "demo", "description": "Seed repository", "private": False}


def test_create_repo_checks_accept_a_new_repository():
    journey = load_config(SHIPPED).journey("create-repo")
    state = _repo_state([SEED_REPO, NEW_REPO])
    assert check_expectations(journey.expect, state, CREATE_REPO_VARIABLES, journey.id) == []


def test_create_repo_checks_reject_renaming_the_seed_repository():
    # What qwen3.5:4b did on 2026-11-11: it renamed 'demo' instead of creating a repository.
    journey = load_config(SHIPPED).journey("create-repo")
    state = _repo_state([NEW_REPO])
    failures = check_expectations(journey.expect, state, CREATE_REPO_VARIABLES, journey.id)
    assert any("repos.0.name" in failure for failure in failures)
    assert any("repos.1.name" in failure for failure in failures)


def test_close_issue_checks_reject_an_added_comment():
    journey = load_config(SHIPPED).journey("close-issue")
    closed = {"number": 1, "title": "Seed issue", "state": "closed", "comments": 0}
    assert check_expectations(journey.expect, {"issues": {"status": 200, "data": [closed]}}, {}, journey.id) == []
    commented = dict(closed, comments=1)
    failures = check_expectations(journey.expect, {"issues": {"status": 200, "data": [commented]}}, {}, journey.id)
    assert failures == ["issues.0.comments: expected '0', found 1"]


def test_android_files_must_exist_in_the_sites_files_folder(tmp_path):
    import shutil

    from parity.config import load_config
    from parity.errors import ConfigError

    site = tmp_path / "site"
    shutil.copytree(Path(__file__).resolve().parents[1] / "config" / "grocy-758", site)
    text = (site / "service.toml").read_text(encoding="utf-8")
    (site / "service.toml").write_text(text.replace("show_touches = true", 'show_touches = true\nfiles = ["seed.jpg"]'),
                                       encoding="utf-8")
    with pytest.raises(ConfigError, match="not in .*files: seed.jpg"):
        load_config(site)
    (site / "files").mkdir()
    (site / "files" / "seed.jpg").write_bytes(b"x")
    assert load_config(site).service.android.files == ("seed.jpg",)
    (site / "service.toml").write_text(text.replace("show_touches = true", 'show_touches = true\nfiles = ["../x"]'),
                                       encoding="utf-8")
    with pytest.raises(ConfigError, match="plain file names"):
        load_config(site)
