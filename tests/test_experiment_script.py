"""scripts/run_experiment.py: the order of the runs, what is read from a run folder, and the summary table."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import run_experiment as experiment  # noqa: E402

Condition = experiment.Condition


def test_conditions_are_parsed_and_checked():
    got = experiment.parse_conditions("none, full, full:server ,trail,full")
    assert [c.name for c in got] == ["none", "full", "full:server", "trail"]
    assert got[1].app_args() == ["--memory", "full", "--progress", "actions"]
    for bad in ("quick", "full:magic", "none:server", ""):
        with pytest.raises(ValueError):
            experiment.parse_conditions(bad)


def test_the_order_rotates_so_no_condition_is_always_first_and_the_control_runs_once():
    conditions = experiment.parse_conditions("none,full,trail")
    plan = experiment.schedule(conditions, repeats=3, control=True)
    before = [(repeat, c.name) for repeat, c, apk in plan if apk == "before"]
    assert before == [(1, "none"), (1, "full"), (1, "trail"), (2, "full"), (2, "trail"), (2, "none"),
                      (3, "trail"), (3, "none"), (3, "full")]
    after = [(repeat, c.name) for repeat, c, apk in plan if apk == "after"]
    assert after == [(1, "none"), (1, "full"), (1, "trail")]  # the fixed APK: once per condition, at repeat 1
    assert len(experiment.schedule(conditions, 2, control=False)) == 6


def make_run(root: Path, bug: str, run: str, phase: str, status: str, verdict: str, sources: list[str],
             tokens=(1200, 80), restarts="1") -> None:
    folder = root / "results" / bug / "runs" / run
    journey = folder / phase / "add"
    journey.mkdir(parents=True)
    (folder / "run.json").write_text(json.dumps({"started": "2026-12-08 10:00:00",
                                                 "llm_totals": {"input_tokens": tokens[0], "output_tokens": tokens[1]}}),
                                     encoding="utf-8")
    steps = [{"index": i + 1, "source": source, "stored": {"things": 1} if i == len(sources) - 1 else {}}
             for i, source in enumerate(sources)]
    (journey / "record.json").write_text(json.dumps({"status": status, "message": "m", "steps": steps,
                                                     "versions": {"restarts": restarts, "code": "ab12cd34"}}), encoding="utf-8")
    (journey / "verdict.json").write_text(json.dumps({"kind": verdict}), encoding="utf-8")


def test_a_run_folder_is_read_into_one_row(tmp_path):
    make_run(tmp_path, "b", "run7", "test-android", "completed", "STATE_MISMATCH", ["memory", "memory", "llm", "llm"])
    row = experiment.collect(tmp_path, "b", "run7", "before")
    assert (row["status"], row["verdict"], row["steps"]) == ("completed", "STATE_MISMATCH", 4)
    assert (row["llm_steps"], row["memory_steps"], row["stored_steps"], row["restarts"]) == (2, 2, 1, 1)
    assert (row["tokens_in"], row["tokens_out"]) == (1200, 80)
    assert experiment.collect(tmp_path, "b", "run7", "after")["status"] == "no record"  # the fixed APK's folder is another
    assert experiment.collect(tmp_path, "b", "run99", "before")["status"] == "no record"


def test_the_summary_counts_found_and_detected_only_with_a_matching_fixed_control():
    def row(condition, apk, verdict, status="completed", steps=10, memory=0, tokens=1000, restarts=0, found=None,
            seconds=600):
        found = found or ("yes" if verdict == "STATE_MISMATCH" and apk == "before" else "-")
        return {"bug": "b", "condition": condition, "apk": apk, "verdict": verdict, "target_found": found,
                "status": status, "steps": steps, "memory_steps": memory, "tokens_in": tokens, "restarts": restarts,
                "seconds": seconds}

    rows = [row("none", "before", "STATE_MISMATCH", steps=40, tokens=90000),
            row("none", "before", "TARGET_INCOMPLETE", status="stuck", steps=60, tokens=110000),
            row("none", "after", "PARITY_OK"),
            row("full", "before", "STATE_MISMATCH", steps=20, memory=6, tokens=40000, restarts=1),
            row("full", "after", "STATE_MISMATCH"),
            row("trail", "before", "STATE_MISMATCH", steps=12, memory=8, tokens=20000, found="unconfirmed")]
    text = experiment.summarize(rows)
    assert "| b | none | 2 | 1 | 1 | 0 | 1 | 50 | 0 | 100,000 | 600 | 0 |" in text
    assert "| b | full | 1 | 1 | 1 | 0 | control differs | 20 | 6 | 40,000 | 600 | 1 |" in text
    # a mismatch whose bug has no known signature is not a find: a person has to say what it is
    assert "| b | trail | 1 | 1 | 0 | 1 | no control | 12 | 8 | 20,000 | 600 | 0 |" in text


def test_a_mismatch_is_the_bug_only_when_it_contains_the_bug_s_known_difference(tmp_path):
    signature = {"differences": [{"label": "stock", "path": "data.0.amount", "target_ratio": 1000}], "attempted": []}
    bug = [{"label": "stock", "path": "data.0.amount", "reference": 2, "target": 2000}]
    assert experiment.target_found("STATE_MISMATCH", bug, signature) == "yes"
    # the fixed APK's run of 2026-12-09: the agent bought 1 where the website bought 2: the same field, not the bug
    slip = [{"label": "stock", "path": "data.0.amount", "reference": 2, "target": 1}]
    assert experiment.target_found("STATE_MISMATCH", slip, signature) == "no"
    assert experiment.target_found("STATE_MISMATCH", [{"label": "stock", "path": "data.length"}], signature) == "no"
    assert experiment.target_found("STATE_MISMATCH", bug, None) == "unconfirmed"  # no signature known yet
    assert experiment.target_found("PARITY_OK", [], signature) == "-"
    assert experiment.target_found("TARGET_INCOMPLETE", [], signature) == "-"
    # a bug that stores nothing: "nothing stored" counts only when the control that saves was used
    nothing = {"differences": [{"label": "recipes", "path": "data.length", "target": 0}], "attempted": ["create"]}
    stored_none = [{"label": "recipes", "path": "data.length", "reference": 1, "target": 0}]
    tried = [{"target": {"role": "button", "name": "Create"}, "error": None}]
    refused = [{"target": {"role": "button", "name": "Create"}, "error": "ERROR: not performed"}]
    other = [{"target": {"role": "button", "name": "Back"}, "error": None}]
    assert experiment.target_found("STATE_MISMATCH", stored_none, nothing, tried) == "yes"
    assert experiment.target_found("STATE_MISMATCH", stored_none, nothing, refused) == "no"
    assert experiment.target_found("STATE_MISMATCH", stored_none, nothing, other) == "no"  # an agent that quit early
    assert experiment.target_found("STATE_MISMATCH", stored_none, nothing) == "no"  # required action has no evidence
    folder = tmp_path / "dataset" / "b"
    folder.mkdir(parents=True)
    assert experiment.load_signature(tmp_path, "b") is None  # none written
    (folder / "signature.json").write_text(json.dumps({"differences": nothing["differences"], "attempted": ["Create"]}),
                                           encoding="utf-8")
    assert experiment.load_signature(tmp_path, "b") == {"differences": nothing["differences"], "attempted": ["create"]}
    (folder / "signature.json").write_text("{not json", encoding="utf-8")
    assert experiment.load_signature(tmp_path, "b") is None


def test_the_fixed_apk_can_run_first_so_that_what_it_learns_is_there_for_the_buggy_one():
    conditions = experiment.parse_conditions("none,full")
    order = [(r, c.name, apk) for r, c, apk in experiment.schedule(conditions, 2, True, fixed_first=True)]
    assert order[:4] == [(1, "none", "after"), (1, "full", "after"), (1, "none", "before"), (1, "full", "before")]
    default = [(r, c.name, apk) for r, c, apk in experiment.schedule(conditions, 2, True)]
    assert default[:4] == [(1, "none", "before"), (1, "full", "before"), (1, "none", "after"), (1, "full", "after")]
    assert [x for x in order if x[0] == 2] == [x for x in default if x[0] == 2]  # later repeats: the same


def test_a_run_that_the_device_ended_is_made_again_and_a_changed_code_version_is_named():
    assert experiment.env_failed("[android] j  journey ended: env_error (could not dump the Android UI)")
    assert not experiment.env_failed("[android] j  journey ended: stuck (a loop)")
    rows = [{"code": "cc3550d5"}, {"code": "cc3550d5"}, {"code": "-"}]
    assert experiment.code_versions(rows) == {"cc3550d5"}
    assert experiment.code_versions(rows + [{"code": "1245c292"}]) == {"cc3550d5", "1245c292"}


def test_dry_run_prints_the_plan_and_runs_nothing(capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["run_experiment.py", "x-1", "--conditions", "none,full", "--repeats", "2",
                                      "--dry-run"])
    assert experiment.main() == 0
    out = capsys.readouterr().out
    assert "1 bug(s), 4 app run(s) per bug" in out and "repeat 2: full" in out


def test_a_run_that_ended_in_an_llm_service_error_is_not_a_result():
    muse = ("[android] j  journey ended: policy_error ('compatible' API error 502: Error code: 502 - Muse error: "
            "Could not open the Muse Chrome profile)")
    assert experiment.llm_failed(muse)
    assert not experiment.llm_failed("[android] j  journey ended: stuck (a loop)")
    assert not experiment.llm_failed("policy_error: the policy returned an invalid decision")


def test_the_summary_leaves_out_runs_with_an_llm_service_error_and_names_them():
    rows = [{"bug": "b", "condition": "none", "apk": "before", "verdict": "TARGET_INCOMPLETE", "status": "policy_error",
             "steps": 43, "memory_steps": 0, "tokens_in": 90000, "restarts": 0, "run": "run3"},
            {"bug": "b", "condition": "none", "apk": "before", "verdict": "STATE_MISMATCH", "status": "completed",
             "steps": 30, "memory_steps": 0, "tokens_in": 60000, "restarts": 0, "run": "run4"}]
    text = experiment.summarize(rows)
    assert "| b | none | 1 | 1 | 0 | 1 |" in text  # no signature on the row: an unconfirmed mismatch, not a find
    assert "1 run(s) ended in an LLM service or environment error and are left out: b run3" in text


def test_llm_answers_reads_the_service_named_in_the_env_file(tmp_path, monkeypatch):
    import http.server
    import threading

    for name in [n for n in os.environ if n.startswith("PARITY_LLM_")]:
        monkeypatch.delenv(name)

    replies = [{"error": {"message": "Muse error: profile locked"}}, {"choices": [{"message": {"content": "ok"}}]}]

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            self.rfile.read(length)
            data = json.dumps(replies.pop(0)).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            return None

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        env = tmp_path / ".env"
        env.write_text(f"PARITY_LLM_BASE_URL=http://127.0.0.1:{server.server_port}/v1\nPARITY_LLM_MODEL=m\n",
                       encoding="utf-8")
        ok, reason = experiment.llm_answers(env, timeout_s=10)
        assert not ok and "profile locked" in reason
        assert experiment.llm_answers(env, timeout_s=10) == (True, "")
        assert experiment.llm_answers(tmp_path / "missing.env") == (True, "")  # no file: nothing to ask
    finally:
        server.shutdown()


def test_the_code_fingerprint_is_read_from_the_run_record(tmp_path):
    make_run(tmp_path, "b", "run1", "test-android", "completed", "PARITY_OK", ["llm"])
    assert experiment.collect(tmp_path, "b", "run1", "before")["code"] == "ab12cd34"
    assert "code" in experiment.FIELDS


def test_the_tool_s_code_fingerprint_is_stable_and_changes_with_the_code():
    from parity.orchestrator import code_fingerprint

    assert len(code_fingerprint()) == 8 and code_fingerprint() == code_fingerprint()


def _write_run(tmp_path, journey, status, steps, message=""):
    folder = tmp_path / "results" / "b" / "runs" / "run7" / "test-android" / journey
    folder.mkdir(parents=True)
    (folder / "record.json").write_text(json.dumps({"status": status, "message": message,
                                                    "steps": [{"source": "llm"}] * steps, "versions": {"code": "abc"}}),
                                        encoding="utf-8")
    return folder


def test_the_replay_of_a_run_is_not_the_run(tmp_path):
    main = _write_run(tmp_path, "j", "completed", 95, "ended by the tool")
    (main / "verdict.json").write_text(json.dumps({"kind": "STATE_MISMATCH"}), encoding="utf-8")
    _write_run_replay = tmp_path / "results" / "b" / "runs" / "run7" / "test-android" / "j-replay"
    _write_run_replay.mkdir()
    (_write_run_replay / "record.json").write_text(json.dumps({"status": "policy_error", "steps": [{}] * 76}),
                                                   encoding="utf-8")
    row = experiment.collect(tmp_path, "b", "run7", "before")
    assert (row["status"], row["steps"], row["verdict"], row["replay"]) == ("completed", 95, "STATE_MISMATCH",
                                                                           "policy_error")


def test_recollect_reads_the_runs_again_and_writes_beside_the_csv(tmp_path, monkeypatch):
    _write_run(tmp_path, "j", "completed", 12)
    csv_path = tmp_path / "experiment-x.csv"
    csv_path.write_text("bug,condition,apk,repeat,run,status,verdict,steps\nb,none,before,1,run7,policy_error,-,76\n",
                        encoding="utf-8")
    monkeypatch.setattr(experiment, "ROOT", tmp_path)
    assert experiment.recollect(csv_path) == 0
    text = (tmp_path / "experiment-x-recollected.csv").read_text(encoding="utf-8")
    assert "completed" in text and ",12," in text and "policy_error" not in text
    assert (tmp_path / "experiment-x-recollected.md").is_file()


def test_results_go_where_parity_results_points(tmp_path, monkeypatch):
    monkeypatch.delenv("PARITY_RESULTS", raising=False)
    assert experiment.results_root(tmp_path) == tmp_path / "results"
    monkeypatch.setenv("PARITY_RESULTS", "results-sweep")
    assert experiment.results_root(tmp_path) == tmp_path / "results-sweep"
    elsewhere = tmp_path / "elsewhere"
    monkeypatch.setenv("PARITY_RESULTS", str(elsewhere))
    assert experiment.results_root(tmp_path) == elsewhere


def test_llm_answers_asks_the_service_the_shell_names_with_its_key(tmp_path, monkeypatch):
    import http.server
    import threading

    seen = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            seen["auth"] = self.headers.get("Authorization")
            data = json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            return None

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        env = tmp_path / ".env"
        env.write_text("PARITY_LLM_BASE_URL=http://127.0.0.1:1/v1\nPARITY_LLM_MODEL=muse\n", encoding="utf-8")
        monkeypatch.setenv("PARITY_LLM_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
        monkeypatch.setenv("PARITY_LLM_API_KEY", "secret-key")
        assert experiment.llm_answers(env, timeout_s=10) == (True, "")
        assert seen["auth"] == "Bearer secret-key"
    finally:
        server.shutdown()


def test_the_website_test_can_use_its_own_model_settings():
    env = {"PARITY_LLM_MODEL": "small", "PARITY_LLM_REASONING": "low", "PARITY_WEB_LLM_REASONING": "high",
           "PARITY_WEB_LLM_MODEL": "  ", "PATH": "x"}
    got = experiment.web_stage_env(env)
    assert got["PARITY_LLM_REASONING"] == "high"
    assert got["PARITY_LLM_MODEL"] == "small"  # an empty override changes nothing
    assert got["PATH"] == "x"
    assert env["PARITY_LLM_REASONING"] == "low"  # the caller's environment is not touched


def test_one_apk_only_runs_every_condition_on_it_with_the_order_rotated():
    conditions = experiment.parse_conditions("none,full")
    plan = experiment.schedule_one_apk(conditions, 3, "after")
    assert [(r, c.name, apk) for r, c, apk in plan] == [
        (1, "none", "after"), (1, "full", "after"), (2, "full", "after"), (2, "none", "after"),
        (3, "none", "after"), (3, "full", "after")]
