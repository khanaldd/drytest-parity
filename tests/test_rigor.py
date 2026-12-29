"""What makes a result trustworthy: the oracle is kept from the agent, references are confirmed,
stored data is read after it has settled, differences are replayed without the LLM, and
repeated runs are tabulated. Also the paged probes and the Docker server manager."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from helpers import element, screen
from test_guide_hosted import OTHER_TAG, TAG, web_run

from parity import orchestrator
from parity.cli import build_parser, cmd_evaluate
from parity.compare import PARITY_OK, REFERENCE_INVALID, STATE_MISMATCH, Verdict, compare
from parity.config import Limits, ProbeSpec

from parity.evaluation import row_from, seconds_between, summarize, write_csv
from parity.guide import derive_guide
from parity.loop import run_steps
from parity.memory import MemoryStore
from parity.models import COMPLETED, POLICY_ERROR, STALLED, UNSTABLE, Action, RunRecord, StepRecord
from parity.policy import ScriptedPolicy
from parity.replay import fill_script, replay_script
from parity.state import Difference, normalize

LIMITS = Limits(8, 3, 0)
BEFORE = {"p": {"status": 200, "data": []}}


def stored(shared: bool) -> dict:
    return {"p": {"status": 200, "data": [{"title": "T", "shared": shared}]}}


def record(status=COMPLETED, after=None, steps=2, **extra) -> RunRecord:
    return RunRecord(
        journey_id="j", platform="web", goal="g", params={}, policy="llm", status=status,
        steps=[StepRecord(i + 1, f"step {i + 1}", {"type": "click"}, None, "/") for i in range(steps)],
        state_before=BEFORE, state_after=after if after is not None else stored(False), **extra,
    )


# ----- the oracle is not given to the agent -----


def test_the_memory_file_view_separates_what_the_agent_reads_from_the_oracle(tmp_path):
    store = MemoryStore(tmp_path / "memory")
    path = store.save_reference(web_run(), derive_guide(web_run()))
    view = path.with_suffix(".txt").read_text(encoding="utf-8")
    assert "Stored result" not in view.split("NOT GIVEN TO THE AGENT")[0]
    assert f'- issues: a new entry: number=2, title="Bug in parity-{TAG}"' in view.split("NOT GIVEN TO THE AGENT")[1]


# ----- a reference must be reproducible on the website itself -----


def test_agreeing_website_runs_give_the_shortest_one_as_the_reference():
    long, short = record(steps=4), record(steps=2)
    reference = orchestrator._agreed_reference([long, short])
    assert reference is short and reference.confirmed_runs == 2 and reference.status == COMPLETED


def test_disagreeing_website_runs_give_no_reference():
    reference = orchestrator._agreed_reference([record(), record(after=stored(True))])
    assert reference.status == UNSTABLE
    assert "stored different data" in reference.message and "shared" in reference.message
    assert compare("j", reference, record()).kind == REFERENCE_INVALID


def test_a_failed_website_run_decides():
    failed = record(status=STALLED)
    assert orchestrator._agreed_reference([record(), failed]) is failed


# ----- stored data is read after it has stopped changing -----


def _settle(monkeypatch, readings, settle_s):
    values = iter(readings)
    monkeypatch.setattr(orchestrator, "_capture", lambda *_args: next(values))
    app = SimpleNamespace(service=SimpleNamespace(limits=Limits(5, 3, 0, settle_s=settle_s)))
    pauses: list[float] = []
    return orchestrator._settled_state(app, None, {}, "tag", sleep=pauses.append), pauses


def test_stored_data_is_read_until_two_readings_agree(monkeypatch):
    assert _settle(monkeypatch, [{"a": 1}, {"a": 2}, {"a": 2}, {"a": 3}], 6) == ({"a": 2}, [1.5, 1.5])


def test_settling_can_be_switched_off_and_has_a_limit(monkeypatch):
    assert _settle(monkeypatch, [{"a": 1}], 0) == ({"a": 1}, [])
    assert _settle(monkeypatch, [{"a": 1}, {"a": 2}, {"a": 3}, {"a": 4}], 3) == ({"a": 3}, [1.5, 1.5])


# ----- replay without the LLM -----


def test_replay_script_keeps_performed_steps_as_templates():
    field = {"role": "textbox", "name": "text field", "nth": 1}
    run = RunRecord(
        journey_id="j", platform="android", goal="g", params={"repo": f"parity-{TAG}"}, policy="llm", run_tag=TAG,
        steps=[
            StepRecord(1, "Tap the second field", {"type": "click", "element": 1}, field, "x", True),
            StepRecord(2, f"Enter parity-{TAG}", {"type": "type", "element": 1, "text": f"parity-{TAG}", "submit": True},
                       field, "x", True),
            StepRecord(3, "Broken", {"type": "click", "element": 9}, {"role": "button", "name": "B", "nth": 0}, "x",
                       False, "covered"),
            StepRecord(4, "Type the secret", {"type": "type", "element": 0, "text": "<<password>>"},
                       {"role": "textbox", "name": "text field", "nth": 0}, "x", True),
            StepRecord(5, "Scroll", {"type": "scroll", "direction": "down"}, None, "x", True),
            StepRecord(6, "Finish", {"type": "done", "reason": "ok"}, None, "x"),
        ],
    )
    script = replay_script(run)
    assert script == [
        {"action": "click", "intent": "Tap the second field", "target": "text field", "role": "textbox", "nth": 1},
        {"action": "type", "intent": "Enter {repo}", "target": "text field", "role": "textbox", "nth": 1,
         "text": "{repo}", "submit": True},
        {"action": "type", "intent": "Type the secret", "target": "text field", "role": "textbox", "nth": 0,
         "text": "<<password>>"},  # the marker stays a marker: the real value is filled in when the step runs
        {"action": "scroll", "intent": "Scroll", "direction": "down"},
    ]
    filled = fill_script(script, {"repo": f"parity-{OTHER_TAG}", "run_tag": OTHER_TAG})
    assert filled[1]["text"] == f"parity-{OTHER_TAG}" and filled[1]["intent"] == f"Enter parity-{OTHER_TAG}"


class TwoFields:
    """An app screen like Pinkt's login: two text fields without names, and an icon button without a name."""

    platform = "android"

    def __init__(self) -> None:
        self.values = ["", ""]
        self.saved: tuple[str, str] | None = None

    def observe(self):
        return screen("login", element(0, "textbox", "text field", value=self.values[0]),
                      element(1, "textbox", "text field", value=self.values[1]),
                      element(2, "clickable", ""), element(3, "clickable", "Login"))

    def act(self, action, observation) -> None:
        if action.type == "type":
            self.values[action.element] = action.text
        elif action.element == 2:
            self.saved = (self.values[0], self.values[1])

    def crash_report(self):
        return None


class Chooser:
    """A policy that picks elements by number, as the LLM does."""

    name = "chooser"

    def __init__(self, actions: list[Action]) -> None:
        self._actions = list(actions)

    def next_action(self, _ctx) -> Action:
        return self._actions.pop(0)

    def usage(self) -> dict[str, int]:
        return {}


def test_a_run_through_unnamed_elements_can_be_replayed_without_the_llm():
    first = TwoFields()
    result = run_steps(driver=first, policy=Chooser([
        Action("type", "Enter the second value", element=1, text="second"),
        Action("type", "Enter the first value", element=0, text="first"),
        Action("click", "Save", element=2),
        Action("done", "Finish", reason="saved"),
    ]), goal="type 'first' and 'second'", hints=[], limits=LIMITS, log=lambda _line: None)
    assert first.saved == ("first", "second")
    assert [step.target for step in result.steps[:3]] == [
        {"role": "textbox", "name": "text field", "nth": 1},
        {"role": "textbox", "name": "text field", "nth": 0},
        {"role": "clickable", "name": "", "nth": 0},
    ]
    run = RunRecord(journey_id="j", platform="android", goal="g", params={}, policy="chooser", steps=result.steps)
    again = TwoFields()
    replayed = run_steps(driver=again, policy=ScriptedPolicy(fill_script(replay_script(run), {})), goal="g",
                         hints=[], limits=LIMITS, log=lambda _line: None)
    assert replayed.status == COMPLETED and again.saved == ("first", "second")


def test_a_fixed_step_without_a_name_needs_a_position():
    policy = ScriptedPolicy([{"action": "click", "target": "", "role": "clickable"}])
    result = run_steps(driver=TwoFields(), policy=policy, goal="g", hints=[], limits=LIMITS, log=lambda _line: None)
    assert result.status == POLICY_ERROR and "needs a 'target'" in result.message


@pytest.mark.parametrize(
    "again, expected, fragment",
    [
        (record(after=stored(True)), True, "does not depend on the LLM"),
        (record(after=stored(False)), False, "was not reproduced"),
        (record(status=POLICY_ERROR, after=BEFORE, message="no element named 'Login'"), None, "could not be carried out"),
        # A replay that failed can leave the same differing data (nothing new was written); that is not a reproduction.
        (record(status=POLICY_ERROR, after=stored(True), message="no element named 'Login'"), None,
         "could not be carried out"),
    ],
)
def test_a_difference_is_replayed_and_marked(monkeypatch, again, expected, fragment):
    reference, run = record(), record(after=stored(True))
    verdict = compare("j", reference, run)
    assert verdict.kind == STATE_MISMATCH and verdict.reproduced is None
    monkeypatch.setattr(orchestrator, "run_journey", lambda *_args, **_kwargs: again)
    app = SimpleNamespace(log=lambda _line: None, new_evidence=lambda _phase, _journey: None)
    orchestrator.confirm_by_replay(app, SimpleNamespace(id="j"), "android", reference, run, verdict, "test-android")
    assert verdict.reproduced is expected
    assert fragment in verdict.notes[-1]
    assert verdict.to_dict()["reproduced"] is expected


# ----- the experiment table -----


def test_every_journey_run_is_one_row_and_the_summary_counts_runs(tmp_path):
    target = record(usage={"calls": 3, "input_tokens": 100, "output_tokens": 10},
                    started_at="2026-11-16T10:00:00Z", finished_at="2026-11-16T10:01:30Z")
    journey = SimpleNamespace(id="add")
    match = SimpleNamespace(journey=journey, target=target, verdict=Verdict("add", PARITY_OK, "same"))
    differs = SimpleNamespace(journey=journey, target=target, verdict=Verdict(
        "add", STATE_MISMATCH, "different", differences=[Difference("p", "data.0.shared", False, True)], reproduced=True))
    rows = [row_from("site", "full", 1, match), row_from("site", "full", 2, differs), row_from("site", "none", 1, differs)]
    assert (rows[0].seconds, rows[0].llm_calls, rows[0].steps, rows[0].reproduced) == (90.0, 3, 2, "")
    assert rows[1].reproduced == "yes" and rows[1].differences == "p: data.0.shared: reference=false target=true"
    table = summarize(rows)
    assert table[2] == "| add | full | 2 | 1 | 1 | 0 | 2.0 | 3.0 | 110 | 0.0000 | 90 |"
    assert table[3] == "| add | none | 1 | 0 | 1 | 0 | 2.0 | 3.0 | 110 | 0.0000 | 90 |"
    write_csv(tmp_path / "evaluation.csv", rows)
    lines = (tmp_path / "evaluation.csv").read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("site,journey,memory,repetition,verdict,reproduced") and len(lines) == 4
    assert seconds_between("not a time", "x") == 0.0


def test_evaluate_web_confirm_and_replay_options_are_registered():
    args = build_parser().parse_args(["evaluate", "linkding", "--repeat", "5", "--memory-levels", "none,full,oracle"])
    assert (args.func, args.site, args.repeat, args.memory_levels, args.replay) == (
        cmd_evaluate, "linkding", 5, "none,full,oracle", False)
    assert build_parser().parse_args(["web", "linkding", "--confirm", "2"]).confirm == 2
    assert build_parser().parse_args(["learn"]).confirm == 1
    assert build_parser().parse_args(["app", "linkding", "--no-replay"]).no_replay is True
    assert build_parser().parse_args(["test", "--replay"]).replay is True


# ----- paged probes and the Docker server manager -----


def test_a_probe_can_read_the_list_inside_a_paged_answer():
    spec = ProbeSpec("bookmarks", "/api/bookmarks/", ("url",), "url", "results")
    answer = {"count": 2, "results": [{"url": "b", "id": 2}, {"url": "a", "id": 1}]}
    assert normalize(answer, spec) == [{"url": "a"}, {"url": "b"}]
    assert normalize({"count": 0}, spec) == []


def _record_ownership(servers, calls):
    """These tests cover passwords and resets with a mock engine, not ownership. The real guard has its own
    regressions (tests/test_docker_ownership.py and below); here it is recorded so it must run before each mutation."""
    checks = []

    def verified(name, service, *, creating=False):
        checks.append((name, creating, len(calls)))

    servers._verify_checkout_project = verified
    return checks


def _mutations(calls):
    return [i for i, (command, _env) in enumerate(calls) if "compose" in command and ("up" in command or "down" in command)]


def test_servers_up_chooses_the_password_before_the_start_and_keeps_secrets_out_of_the_log(tmp_path):
    from parity import docker_recipes  # noqa: F401 - registers the linkding recipe
    from parity.dockersites import Servers, read_servers_env

    root = Path(__file__).resolve().parents[1]
    calls: list[tuple[list[str], dict[str, str]]] = []

    def runner(command, capture_output=True, text=True, encoding=None, errors=None, timeout=None, env=None):
        calls.append((command, dict(env or {})))
        return SimpleNamespace(returncode=0, stdout="PARITY_KEY=tok-123\n" if "exec" in command else "", stderr="")

    logs: list[str] = []
    servers = Servers(root, tmp_path / "servers.env", tmp_path / "sessions", logs.append, runner=runner,
                      http=lambda _method, _url, _headers, _body=None: (200, {}), sleep=lambda _s: None,
                      clock=lambda: 0.0)
    checks = _record_ownership(servers, calls)
    servers.up("linkding")
    assert checks == [("linkding", True, checks[0][2])] and checks[0][2] <= _mutations(calls)[0]
    values = read_servers_env(tmp_path / "servers.env")
    password = values["PARITY_LINKDING_PASSWORD"]
    assert values["PARITY_LINKDING_TOKEN"] == "tok-123" and len(password) >= 16
    started = next(env for command, env in calls if "up" in command)
    assert started["PARITY_LINKDING_PASSWORD"] == password  # the server is created with the saved password
    assert password not in "\n".join(logs) and "tok-123" not in "\n".join(logs)
    assert json.dumps(values).count(password) == 1
    calls.clear()
    servers.up("linkding")  # the account exists and its key works: nothing is created again
    assert not any("exec" in command for command, _env in calls)


@pytest.mark.parametrize(("said", "tries"), [("Error response from daemon: toomanyrequests: retry-after: 59ns", 3), ("no space left on device", 1)])
def test_a_busy_image_registry_is_asked_again_and_another_error_is_not(tmp_path, said, tries):
    from parity import docker_recipes  # noqa: F401 - registers the linkding recipe
    from parity.dockersites import Servers
    from parity.errors import EnvError

    ups, pauses = [], []

    def runner(command, **_):
        if "up" in command:
            ups.append(command)
            if len(ups) < 3:
                return SimpleNamespace(returncode=1, stdout="", stderr=said)
        return SimpleNamespace(returncode=0, stdout="PARITY_KEY=tok-123\n" if "exec" in command else "", stderr="")

    servers = Servers(Path(__file__).resolve().parents[1], tmp_path / "servers.env", tmp_path / "sessions", lambda _: None, runner=runner,
                      http=lambda _method, _url, _headers, _body=None: (200, {}), sleep=pauses.append, clock=lambda: 0.0)
    _record_ownership(servers, [])
    if tries == 1:
        with pytest.raises(EnvError, match="no space left"):
            servers.up("linkding")
    else:
        servers.up("linkding")
        assert pauses[:2] == [15, 30]
    assert len(ups) == tries


# ----- what the guide keeps from the website: the pages passed and the sign that it was done -----


def test_the_guide_keeps_the_pages_passed_and_the_done_sign():
    from parity.guide import _page

    guide = derive_guide(web_run())
    assert guide.screens == ["/r", "/r/issues", "/r/issues/new", "/r/issues/<id>"]  # no repeats, numbers hidden
    assert guide.done_sign == "created"
    assert _page("/bookmarks/12/edit?return_url=/bookmarks") == "/bookmarks/<id>/edit"
    fixed = web_run()
    fixed.policy = "scripted"  # fixed steps end with a stock sentence, which says nothing about the screen
    assert derive_guide(fixed).done_sign == ""
    app_run = web_run()
    app_run.platform = "android"  # only the website's pages are a reference
    assert derive_guide(app_run).screens == []


def test_memory_stored_before_pages_were_kept_gets_them_from_its_record(tmp_path):
    store = MemoryStore(tmp_path / "memory")
    path = store.save_reference(web_run(), derive_guide(web_run()))
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["guide"]["screens"], data["guide"]["done_sign"]
    data["guide"]["plan"] = ["A step corrected by hand"]
    path.write_text(json.dumps(data), encoding="utf-8")
    guide = store.load_guide("create-issue")
    assert guide.plan == ["A step corrected by hand"]  # the hand-made correction is kept
    assert guide.screens[-1] == "/r/issues/<id>" and guide.done_sign == "created"
    path.with_suffix(".txt").write_text("stale", encoding="utf-8")
    store.refresh_view("create-issue")
    view = path.with_suffix(".txt").read_text(encoding="utf-8")
    assert "1. A step corrected by hand" in view and "How the website showed that the task was done: created" in view


# ----- token and cost tracking (tentative) -----


def test_the_price_comes_from_the_environment_and_a_local_model_is_free():
    from parity.cost import NO_PRICE_HINT, add_usage, cost_usd, describe, resolve_price
    from parity.errors import ConfigError

    usage = {"calls": 7, "input_tokens": 9130, "output_tokens": 358}
    assert resolve_price("claude", {}) is None
    assert describe(usage, None) == f"7 calls, 9,130 tokens in, 358 out; {NO_PRICE_HINT}"
    price = resolve_price("claude", {"PARITY_LLM_PRICE_IN": "3", "PARITY_LLM_PRICE_OUT": "15"})
    assert round(cost_usd(usage, price), 6) == round((9130 * 3 + 358 * 15) / 1_000_000, 6)
    assert "estimated cost $0.0328 (tentative: PARITY_LLM_PRICE_IN/PARITY_LLM_PRICE_OUT from .env)" in describe(usage, price)
    assert cost_usd(usage, resolve_price("ollama", {})) == 0.0
    assert "no charge" in resolve_price("ollama", {}).basis
    for bad in ({"PARITY_LLM_PRICE_IN": "3"}, {"PARITY_LLM_PRICE_IN": "x", "PARITY_LLM_PRICE_OUT": "1"},
                {"PARITY_LLM_PRICE_IN": "-1", "PARITY_LLM_PRICE_OUT": "1"}):
        with pytest.raises(ConfigError):
            resolve_price("claude", bad)
    total: dict = {}
    add_usage(total, usage, 0.5)
    add_usage(total, {"calls": 1, "input_tokens": 10, "output_tokens": 2}, 0.25)
    assert total == {"calls": 8, "input_tokens": 9140, "output_tokens": 360, "cost_usd": 0.75}


def test_each_journey_run_logs_its_tokens_and_adds_them_to_the_runs_totals(tmp_path, monkeypatch):
    from parity.config import load_config
    from parity.orchestrator import App, _account_llm, log_llm_total

    monkeypatch.setenv("PARITY_LLM_PRICE_IN", "2")
    monkeypatch.setenv("PARITY_LLM_PRICE_OUT", "10")
    monkeypatch.setenv("PARITY_LLM_PROVIDER", "claude")
    monkeypatch.setenv("PARITY_LLM_MODEL", "some-model")
    lines: list[str] = []
    app = App(tmp_path, load_config(Path(__file__).resolve().parents[1] / "config" / "gitea"), lines.append)
    app.start_run(["test"], "llm")
    first = record(usage={"calls": 3, "input_tokens": 1000, "output_tokens": 100})
    second = record(usage={"calls": 1, "input_tokens": 500, "output_tokens": 50})
    for run in (first, second):
        _account_llm(app, run, "llm", "[android] j")
    assert first.cost_usd == round((1000 * 2 + 100 * 10) / 1_000_000, 6) and first.cost_basis.startswith("PARITY_LLM_PRICE")
    assert any("LLM use: 3 calls, 1,000 tokens in, 100 out; estimated cost $0.0030" in line for line in lines)
    log_llm_total(app, "[test-android]", [first, second])
    assert any("[test-android]  LLM total: 4 calls, 1,500 tokens in, 150 out; estimated cost $0.0045" in line for line in lines)
    app.finish_run("done")
    assert any("LLM total for run1: 4 calls, 1,500 tokens in, 150 out; estimated cost $0.0045" in line for line in lines)
    info = json.loads((app.run.path / "run.json").read_text(encoding="utf-8"))
    assert info["llm_totals"] == {"calls": 4, "input_tokens": 1500, "output_tokens": 150, "cost_usd": 0.0045}
    assert "1,500 in / 150 out, ~$0.00" in (app.results.root / "runs.md").read_text(encoding="utf-8")
    # A replay or fixed steps use no LLM: nothing is logged for them.
    quiet = record(usage={})
    _account_llm(app, quiet, "scripted", "[android] j")
    assert quiet.cost_usd == 0.0


# ----- several servers.sh at once must not lose each other's accounts -----


def test_concurrent_updates_of_the_servers_file_keep_every_entry(tmp_path):
    import os
    import threading
    import time

    from parity.dockersites import read_servers_env, update_servers_env

    path = tmp_path / "servers.env"
    errors: list[Exception] = []

    def work(number: int) -> None:
        try:
            for step in range(15):
                update_servers_env(path, {f"PARITY_S{number}_TOKEN{step}": f"v{number}-{step}"})
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    assert len(read_servers_env(path)) == 6 * 15
    assert not list(tmp_path.glob("*.lock")) and not list(tmp_path.glob("*.tmp"))
    update_servers_env(path, {}, remove=("PARITY_S0_TOKEN0",))
    assert "PARITY_S0_TOKEN0" not in read_servers_env(path)
    # A lock left behind by a process that died is taken over, not waited for forever.
    lock = tmp_path / "servers.env.lock"
    lock.write_text("", encoding="utf-8")
    old = time.time() - 600
    os.utime(lock, (old, old))
    update_servers_env(path, {"PARITY_NEW": "x"})
    assert read_servers_env(path)["PARITY_NEW"] == "x"


# ----- probes that only read this run's own entries -----


def test_a_tagged_probe_ignores_leftovers_of_other_runs():
    from parity.state import normalize

    spec = ProbeSpec("bookmarks", "/b", ("title", "read_progress"), "title", tagged_by="url")
    answer = [
        {"url": "http://example.test/aaaa1111", "title": "Seed article", "read_progress": 100},  # a leftover
        {"url": "http://example.test/bbbb2222", "title": "Seed article", "read_progress": 0},  # this run's
    ]
    assert normalize(answer, spec, "bbbb2222") == [{"title": "Seed article", "read_progress": 0}]
    assert len(normalize(answer, spec, "")) == 2  # no run tag (a local server): nothing is filtered
    plain = ProbeSpec("bookmarks", "/b", ("title",), "title")
    assert len(normalize(answer, plain, "bbbb2222")) == 2  # only a probe that asks for it is filtered


# ----- numbers a person cannot set exactly are compared after rounding -----


def test_a_rounded_probe_field_stores_the_nearest_step():
    from parity.state import normalize, round_number

    spec = ProbeSpec("progress", "/p", ("currentTime", "isFinished"), None, round_to=(("currentTime", 60),))
    assert normalize({"currentTime": 306.430106, "isFinished": False}, spec) == {"currentTime": 300, "isFinished": False}
    assert normalize({"currentTime": 0, "isFinished": False}, spec)["currentTime"] == 0  # unchanged stays 0
    assert normalize([{"currentTime": 61.0, "isFinished": True}], spec) == [{"currentTime": 60, "isFinished": True}]
    assert round_number(None, 60) is None and round_number("x", 60) == "x" and round_number(True, 60) is True
    assert round_number(0.26, 0.5) == 0.5


def test_the_round_option_is_checked_strictly(tmp_path):
    import shutil

    from parity.config import load_config
    from parity.errors import ConfigError

    # A copy of the lissen-502 site's config (the site was removed from the dataset on 2026-12-07).
    source = Path(__file__).resolve().parent / "data" / "round-probe"
    text = (source / "service.toml").read_bytes().decode("utf-8")
    assert "round = { currentTime = 60 }" in text
    assert dict(load_config(source).service.probes["progress"].round_to) == {"currentTime": 60}
    for number, (wrong, message) in enumerate((("round = { duration = 60 }", "must be one of the 'keep' fields"),
                                               ("round = { currentTime = 0 }", "must be a positive number"),
                                               ('round = { currentTime = "60" }', "must be a positive number"),
                                               ("round = 60", "must be a table"))):
        folder = tmp_path / str(number)
        shutil.copytree(source, folder)
        (folder / "service.toml").write_bytes(text.replace("round = { currentTime = 60 }", wrong).encode("utf-8"))
        with pytest.raises(ConfigError, match=message):
            load_config(folder)


def test_a_second_reset_works_without_a_saved_password(tmp_path):
    # A compose file requires the account's password even for `down`; after one reset nothing is saved
    # (2026-12-07: `./servers.sh reset waterfly-255` failed the second time).
    from parity import docker_recipes  # noqa: F401 - registers the linkding recipe
    from parity.dockersites import Servers, read_servers_env

    root = Path(__file__).resolve().parents[1]
    calls: list[tuple[list[str], dict[str, str]]] = []

    def runner(command, capture_output=True, text=True, encoding=None, errors=None, timeout=None, env=None):
        calls.append((command, dict(env or {})))
        return SimpleNamespace(returncode=0, stdout="PARITY_KEY=tok-123\n" if "exec" in command else "", stderr="")

    servers = Servers(root, tmp_path / "servers.env", tmp_path / "sessions", lambda _line: None, runner=runner,
                      http=lambda _method, _url, _headers, _body=None: (200, {}), sleep=lambda _s: None,
                      clock=lambda: 0.0)
    checks = _record_ownership(servers, calls)
    servers.up("linkding")
    password = read_servers_env(tmp_path / "servers.env")["PARITY_LINKDING_PASSWORD"]
    servers.reset("linkding")
    first_down = [env for command, env in calls if "down" in command][-1]
    assert first_down["PARITY_LINKDING_PASSWORD"] == password
    assert "PARITY_LINKDING_PASSWORD" not in read_servers_env(tmp_path / "servers.env")
    servers.reset("linkding")
    second_down = [env for command, env in calls if "down" in command][-1]
    assert second_down["PARITY_LINKDING_PASSWORD"] == "reset-only"
    # Every reset verified ownership before its own compose down.
    assert [c[1] for c in checks] == [True, False, False]
    downs = [i for i, (command, _env) in enumerate(calls) if "down" in command]
    assert checks[1][2] <= downs[0] and checks[2][2] <= downs[-1] and checks[2][2] > downs[0]


@pytest.mark.parametrize("method", ["up", "down", "reset"])
def test_real_ownership_guard_refuses_cached_state_outside_the_checkout_before_any_docker_change(tmp_path, method):
    # The layout the two tests above used before they recorded the guard: the repository as the checkout, with
    # servers.env and sessions in a temporary folder outside it. The unmodified guard must refuse before Docker.
    from parity import docker_recipes  # noqa: F401 - registers the linkding recipe
    from parity.dockersites import Servers
    from parity.errors import EnvError

    calls = []

    def runner(command, **_kwargs):
        calls.append(list(command))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    root = Path(__file__).resolve().parents[1]
    env = tmp_path / "servers.env"
    env.write_text("PARITY_LINKDING_PASSWORD=outside-only\n")
    servers = Servers(root, env, tmp_path / "sessions", lambda _line: None, runner=runner,
                      http=lambda *_a: (200, {}), sleep=lambda _s: None, clock=lambda: 0.0)
    with pytest.raises(EnvError, match="cached state is outside the checkout"):
        getattr(servers, method)("linkding")
    assert not [c for c in calls if "compose" in c]
    assert env.read_text() == "PARITY_LINKDING_PASSWORD=outside-only\n"


def test_a_run_that_restarted_the_app_is_not_replayed(monkeypatch):
    reference, run = record(), record(after=stored(True))
    run.versions["restarts"] = "1"
    verdict = compare("j", reference, run)
    monkeypatch.setattr(orchestrator, "run_journey", lambda *_args, **_kwargs: pytest.fail("a replay was started"))
    app = SimpleNamespace(log=lambda _line: None, new_evidence=lambda _phase, _journey: None)
    orchestrator.confirm_by_replay(app, SimpleNamespace(id="j"), "android", reference, run, verdict, "test-android")
    assert verdict.reproduced is None and "restarted the app" in verdict.notes[-1]
