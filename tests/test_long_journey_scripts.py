"""scripts/make_bug_folder.py and scripts/run_long_journeys.py: checkpoints, token counts, the batch's bookkeeping."""

import importlib.util
import sys
from pathlib import Path

import pytest
from test_journey_report import FOUND, LOST, make_run

from parity.journey_report import load_run

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # a dataclass needs its module registered
    spec.loader.exec_module(module)
    return module


bug_folder = _load("make_bug_folder")
batch = _load("run_long_journeys")


def test_costs_include_each_setup_log_once_and_use_wall_time(tmp_path):
    import json

    row = dict(slug="sample", alone={"run": "run1"}, journey_cost={"alone": {"steps": 5, "tokens": 100}})
    folder = tmp_path / "sample/runs/run1"
    folder.mkdir(parents=True)
    meta = dict(run="run1", started="2026-12-15 10:00:00", finished="2026-12-15 10:04:30",
                phases={"setup-android": {}})
    (folder / "run.json").write_text(json.dumps(meta), encoding="utf-8")
    assert not batch.run_costs(row, tmp_path)
    for i in (1, 2):
        setup = folder / "setup-android" / f"login-{i}"
        setup.mkdir(parents=True)
        steps = [dict(source="llm", llm_so_far={"input_tokens": j, "output_tokens": 1}) for j in (5, 10)]
        (setup / "steps.jsonl").write_text("\n".join(map(json.dumps, steps)), encoding="utf-8")
    assert batch.run_costs(row, tmp_path)["alone"] == dict(setup_steps=4, steps=9, tokens=122, seconds=270)
    (setup / "steps.jsonl").write_text(json.dumps(dict(source="llm")), encoding="utf-8")
    assert batch.run_costs(row, tmp_path)["alone"]["tokens"] is None

CHECKPOINTS = """# Some bug

## Neutral goal
Do the thing.

## Checkpoints
How each is recognised.
- Opened Milestones | web: did~click "Milestones" | app: did~^tap "btn nav milestones"
- Saw the settings screen | web: - | app: screen~Repository Settings
- Typed the title | web: - | app: did~^type "v2\\.0" into "Title"

## Confidence: high
"""


def test_checkpoints_are_read_from_bug_md():
    points = bug_folder.parse_checkpoints(CHECKPOINTS)
    assert [point.label for point in points] == ["Opened Milestones", "Saw the settings screen", "Typed the title"]
    assert points[1].web == "-" and points[1].app == "screen~Repository Settings"
    assert bug_folder.parse_checkpoints("# no section\n") == []
    with pytest.raises(ValueError, match="bad checkpoint line"):
        bug_folder.parse_checkpoints("## Checkpoints\n- only a label\n")
    with pytest.raises(ValueError, match="bad checkpoint rule"):
        bug_folder.parse_checkpoints("## Checkpoints\n- A | web: click | app: -\n")


def test_each_checkpoint_is_the_first_matching_step_after_the_one_before(tmp_path):
    folder = make_run(tmp_path, "run3", "test-android", "android", "2", "completed", FOUND, "full")
    run = load_run(folder)
    rules = [point.app for point in bug_folder.parse_checkpoints(CHECKPOINTS)]
    # FOUND: 1 My Repositories, 2 btn nav releases, 3 btn nav milestones, 4 type "v2.0" into Title, 5 done.
    assert bug_folder.checkpoint_steps(run, folder, rules) == [3, None, 4]
    # In order: a step before the previous checkpoint does not count.
    assert bug_folder.checkpoint_steps(run, folder, ['did~^type "v2\\.0"', 'did~^tap "btn nav milestones"']) == [4, None]


def test_a_screen_rule_looks_at_the_screen_the_step_led_to(tmp_path):
    folder = make_run(tmp_path, "run2", "test-android", "android", "1", "step_limit", LOST, "none")
    run = load_run(folder)
    # LOST step 2 is decided on 'Repository Settings'; that is the screen step 1 led to.
    assert bug_folder.checkpoint_step(run, folder, "screen~Repository Settings") == 1


def test_the_journeys_own_token_count_is_read_from_the_log():
    log = ("10:00:00  [android] android-login  LLM use: 11 calls, 20,000 tokens in, 500 out; no price set\n"
           "10:20:00  [android] new-product-buy  LLM use: 50 calls, 123,279 tokens in, 2,474 out; no price set\n")
    assert bug_folder.llm_use(log, "new-product-buy") == (50, 123279, 2474)
    assert bug_folder.llm_use(log, "other") is None


def test_saved_data_is_shown_short():
    state = {"stock": {"status": 200, "data": [{"product.name": "Test Product {run_tag}", "amount": 2000}]},
             "product": {"status": 200, "data": []}, "gone": {"status": 404, "data": None}}
    text = bug_folder.saved_text(state)
    assert 'stock: product.name="Test Product {run_tag}", amount=2000' in text
    assert "product: nothing" in text and "gone: (server answered 404)" in text


def test_the_batch_finds_its_bugs_and_run_folders(tmp_path):
    for slug, with_site in (("a-1", True), ("b-2", False)):
        (tmp_path / "dataset" / slug).mkdir(parents=True)
        (tmp_path / "dataset" / slug / "bug.md").write_text("# x\n", encoding="utf-8")
        if with_site:
            (tmp_path / "config" / slug).mkdir(parents=True)
            (tmp_path / "config" / slug / "service.toml").write_text("name = 'a-1'\n", encoding="utf-8")
    assert batch.bugs(tmp_path) == ["a-1"]
    output = "12:00:00  Run folder: C:\\x\\results\\a-1\\runs\\run7\n12:10:00  RESULT ...\n"
    assert batch.run_folder(output) == "run7"
    assert batch.run_folder("no folder here") is None
    (tmp_path / "config" / "a-1" / "scripts.toml").write_text("[android-login.android]\nsteps = []\n", encoding="utf-8")
    assert batch.scripted_sign_in(tmp_path, "a-1") is True
    journeys = tmp_path / "config" / "a-1" / "journeys.toml"
    journeys.write_text("[[journey]]\nid = 'x'\nblank = true\n", encoding="utf-8")
    assert batch.scripted_sign_in(tmp_path, "a-1") is False  # blank: the agent signs in as part of the task
    journeys.write_text("[[journey]]\nid = 'x'\nblank = true\n[[journey]]\nid = 'y'\n", encoding="utf-8")
    assert batch.scripted_sign_in(tmp_path, "a-1") is True


def test_results_md_counts_the_bugs_found_with_and_without_memory():
    summary = {"runs": {"website": {"ended": "finished", "steps": 16, "verdict": "reference", "run": "run4"},
                        "alone": {"ended": "gave up", "steps": 50, "verdict": "TARGET_INCOMPLETE", "run": "run20"},
                        "memory": {"ended": "finished", "steps": 50, "verdict": "STATE_MISMATCH", "run": "run21"}},
               "llm_use": {"website": [16, 30947, 789], "alone": [50, 100378, 2415], "memory": [50, 123279, 2474]}}
    summary["protocol"] = "report"
    summary["target_found"] = {"alone": "no", "memory": "yes"}
    rows = [batch.row_of("grocy-758", summary), batch.row_of("x-1", None, "server did not start (exit 1)")]
    text = batch.results_md(rows, "2026-12-05 10:00")
    assert "- Bug found by the APK alone: 0 of 1" in text
    assert "- Bug found by the APK with the website's memory: 1 of 1" in text
    assert "| 1 | grocy-758 | finished, 16 steps, reference | gave up, 50 steps, TARGET_INCOMPLETE | " in text
    assert "| no / yes |" in text
    assert "| 2 | x-1 | server did not start (exit 1) |" in text


def test_the_batch_reads_journey_results_not_the_plan_or_the_sign_in():
    plan = "12:00  pass means  REFERENCE LEARNED: the website did the task\n"
    sign_in = "12:01  [android] android-login  RESULT  SETUP OK  (signed in and saved)\n"
    assert not batch.JOURNEY_RESULT.search(plan + sign_in)
    assert batch.JOURNEY_RESULT.search(sign_in + "12:20  [android] read-volume  RESULT  STATE_MISMATCH  (x)\n")
    assert "RESULT  REFERENCE LEARNED" not in plan


def test_a_wrong_value_counts_even_when_the_run_did_not_finish():
    from types import SimpleNamespace

    unfinished = SimpleNamespace(verdict="TARGET_INCOMPLETE", differences=[
        'transactions: data.0.attributes.transactions.0.bill_name: website="Electricity" app=null'])
    nothing = SimpleNamespace(verdict="TARGET_INCOMPLETE", differences=["stock: data.length: website=1 app=0"])
    same = SimpleNamespace(verdict="PARITY_OK", differences=[])
    assert bug_folder.data_finding(unfinished) == "wrong value"
    assert bug_folder.data_finding(nothing) == "nothing stored"
    assert bug_folder.data_finding(same) == "same"


def test_results_md_counts_wrong_values_stored_by_unfinished_runs():
    run = {"ended": "failed", "steps": 50, "verdict": "TARGET_INCOMPLETE", "run": "run9"}
    summary = {"runs": {"website": dict(run, verdict="REFERENCE"), "alone": run, "memory": run},
               "data": {"alone": "nothing stored", "memory": "wrong value"}}
    row = batch.row_of("waterfly-413", summary)
    assert row["alone"]["data"] == "nothing stored" and row["memory"]["data"] == "wrong value"
    text = batch.results_md([row], "2026-12-06 10:00")
    assert "A wrong value stored, whether or not the run finished: APK alone 0, APK with website memory 1 of 1" in text
    assert "TARGET_INCOMPLETE, stored: wrong value" in text


def test_a_stage_without_a_result_is_run_once_more_and_a_verdict_is_kept(tmp_path):
    outputs = iter(["ERROR: adb timed out", "[android] j  RESULT  TARGET_INCOMPLETE", "never asked"])
    runner = batch.Batch(tmp_path, tmp_path / "batch.log")
    runner.command = lambda args, timeout_s: (0, next(outputs))
    code, output = runner.stage("x: APK test", ["./app.sh", "x"], 10, lambda out: "RESULT" in out)
    assert output.endswith("TARGET_INCOMPLETE")  # the second attempt; a verdict is never retried
    assert "attempt 2 of 2" in (tmp_path / "batch.log").read_text(encoding="utf-8")
    runner.command = lambda args, timeout_s: (1, "ERROR again")
    assert runner.stage("x: website test", ["./web.sh", "x"], 10, lambda out: False)[1] == "ERROR again"


def test_fresh_resets_the_server_before_starting_it(tmp_path):
    (tmp_path / "docker" / "x-1").mkdir(parents=True)
    (tmp_path / "docker" / "x-1" / "compose.yml").write_text("services: {}\n", encoding="utf-8")
    calls = []

    def command(args, timeout_s):
        calls.append(args[:2])
        return (0, "") if args[1] in ("reset", "up") else (2, "no reference")

    runner = batch.Batch(tmp_path, tmp_path / "batch.log", fresh=True)
    runner.command = command
    row = runner.one("x-1")
    assert calls[:3] == [["./servers.sh", "reset"], ["./servers.sh", "up"], ["./app.sh", "x-1"]]
    assert "alone produced no journey record" in row["problem"] and row["repeat"] == 1
    plain = batch.Batch(tmp_path, tmp_path / "plain.log")
    calls.clear()
    plain.command = command
    plain.one("x-1")
    assert ["./servers.sh", "reset"] not in calls


def test_a_server_that_did_not_start_is_started_again_from_nothing(tmp_path, monkeypatch):
    """GitHub was out of reach for a minute while a recipe fetched its calendar app: the report had no memory run
    (etar-2019, 2026-12-24)."""
    (tmp_path / "docker" / "x-1").mkdir(parents=True)
    (tmp_path / "docker" / "x-1" / "compose.yml").write_text("services: {}\n", encoding="utf-8")
    pauses, calls = [], []
    monkeypatch.setattr(batch.time, "sleep", pauses.append)

    def server(failures, reset):
        calls.clear(), pauses.clear()
        runner = batch.Batch(tmp_path, tmp_path / "batch.log")

        def command(args, timeout_s):
            calls.append(args[1])
            return (3, "curl: (7) Failed to connect") if args[1] == "up" and calls.count("up") <= failures else (0, "")

        runner.command = command
        return runner.server("x-1", reset=reset)

    assert server(0, True) == "" and calls == ["reset", "up"] and pauses == []
    assert server(2, True) == "" and calls == ["reset", "up"] * 3 and pauses == [batch.SERVER_PAUSE_S] * 2
    assert "Failed to connect" in server(9, True) and calls == ["reset", "up"] * batch.SERVER_ATTEMPTS
    assert "Failed to connect" in server(9, False) and calls == ["up"]  # its data is wanted: no other try on a half-made start


def saved_website():
    from parity.models import RunRecord, StepRecord
    return RunRecord("j", "web", "Report. End with the code website.", {}, "llm", status="completed",
                     run_tag="website", versions={"task": "report", "code": "abc", "app": "v1"},
                     state_before={"items": {"status": 200, "data": []}},
                     state_after={"items": {"status": 200, "data": [{"title": "Soup"}]}},
                     steps=[StepRecord(1, "Save meal", {"type": "click"}, {"role": "button", "name": "Save"},
                                       "/meal", changed=True, stored={"items": 1})])


def test_blank_resets_the_server_before_every_run(tmp_path):
    from parity.memory import MemoryStore
    store = MemoryStore(tmp_path / "results/x-1/runs/run1/memory")
    store.save_reference(saved_website())
    (tmp_path / "docker" / "x-1").mkdir(parents=True)
    (tmp_path / "docker" / "x-1" / "compose.yml").write_text("services: {}\n", encoding="utf-8")
    calls = []

    def command(args, timeout_s):
        calls.append(args.copy())
        if args[0] == "./web.sh":
            return 0, "Run folder: C:/results/x-1/runs/run1\n[web] j  RESULT  REFERENCE LEARNED  (3 steps)"
        if args[0] == "./app.sh":
            return 0, "Run folder: C:/results/x-1/runs/run2\n[android] j  RESULT  PARITY_OK  (match)"
        return 0, ""

    runner = batch.Batch(tmp_path, tmp_path / "batch.log", blank=True)
    runner.command = command
    runner.one("x-1")  # the folder cannot be written in tmp_path; only the order of the commands matters here
    order = [call[1] if call[0] == "./servers.sh" else call[0] for call in calls]
    assert calls[8][-2:] == ["--reference-run", "run1"]
    assert "--reference-run" not in calls[2]
    assert order[:9] == ["reset", "up", "./app.sh", "reset", "up", "./web.sh", "reset", "up", "./app.sh"]
    for failure in ("empty", "unverified", "partial", "wrong-run"):
        web = saved_website()
        if failure == "empty":
            web.steps[0].stored = {}
        elif failure == "partial":
            web.status = "gave_up"
        elif failure == "unverified":
            web.expect_failures = ["failed"]
        else:
            web.state_after = web.state_before
        store.save_reference(web)
        calls.clear()
        assert "no website run was recorded" in runner.one("x-1")["problem"]
        # The website run is tried once more, on a clean server. These records hold no word for the app, as a real run's do.
        assert [call[0] for call in calls if call[0] != "./servers.sh"] == ["./app.sh", "./web.sh", "./web.sh"]
        assert sum(call[1] == "reset" for call in calls) == 3


def test_a_stuck_website_run_is_repeated_and_its_hints_are_used_only_if_the_second_has_none(tmp_path):
    from parity.memory import MemoryStore
    from parity.report_hints import KEY, NOTHING

    def saved(run, hints, status):
        web = saved_website()
        web.state_after, web.status = web.state_before, status
        if hints:
            web.versions[KEY] = "do\tA soup"
        elif hints is None:
            web.versions[KEY] = f"course\t{NOTHING}"
        MemoryStore(tmp_path / f"results/x-1/runs/{run}/memory").save_reference(web)

    for first, second, used in ((True, "completed", "run2"), (True, "", "run1"), (False, "stalled", "run2"), (False, "", ""),
                                (None, "", "run1"), (None, None, "run2"), (True, None, "run1"), (None, "completed", "run2")):
        saved("run1", first, "stalled")
        saved("run2", None if second is None else bool(second), second or "stalled")
        calls, website = [], iter(("run1", "run2"))

        def command(args, timeout_s):
            calls.append(args.copy())
            if args[0] == "./web.sh":
                return 0, f"Run folder: C:/results/x-1/runs/{next(website)}\n[web] j  RESULT  PARTIAL GUIDE  (stalled, 3 steps)"
            return 0, "Run folder: C:/results/x-1/runs/run3\n[android] j  RESULT  PARITY_OK  (match)"

        runner = batch.Batch(tmp_path, tmp_path / "batch.log")
        runner.command = command
        problem = runner.one("x-1")["problem"]
        given = [call[-1] for call in calls if "--reference-run" in call]
        assert given == ([used] if used else []) and ("no website run was recorded" in problem) == (not used)


def test_a_run_whose_model_went_away_is_repeated_once_in_every_arm(tmp_path):
    from parity.memory import MemoryStore
    lost = "[android] j  journey ended: policy_error (no reply from http://127.0.0.1:1/v1 within the time limit)\n"
    asleep = "[android] j  journey ended: env_error (Muse report isolation failure: no verified chat for this stage)\n"
    for number in range(1, 9):
        MemoryStore(tmp_path / f"results/x-1/runs/run{number}/memory").save_reference(saved_website())
    (tmp_path / "docker/x-1").mkdir(parents=True)
    (tmp_path / "docker/x-1/compose.yml").write_text("services: {}\n", encoding="utf-8")

    def played(broken):
        """`broken`: the text each run in turn adds to its output, "" for a run that went well."""
        calls, texts, number, picked = [], iter(broken), iter(range(1, 9)), []

        def command(args, timeout_s):
            calls.append(args.copy())
            if args[0] == "./servers.sh":
                return 0, ""
            side, result = ("web", "REFERENCE LEARNED  (3 steps)") if args[0] == "./web.sh" else ("android", "PARITY_OK  (match)")
            return 0, f"Run folder: C:/results/x-1/runs/run{next(number)}\n{next(texts, '')}[{side}] j  RESULT  {result}"

        runner = batch.Batch(tmp_path, tmp_path / "batch.log", blank=True)
        runner.command, runner.model_lost = command, lambda: picked.append(1)
        problem = runner.one("x-1")["problem"]
        runs = [call for call in calls if call[0] != "./servers.sh"]
        resets = sum(call[1] == "reset" for call in calls if call[0] == "./servers.sh")
        assert resets == len(runs)  # a repeated run starts from an empty server like every other
        return [call[0] for call in runs], [call[-1] for call in runs if "--reference-run" in call], len(picked), problem

    app, web = "./app.sh", "./web.sh"
    assert played([])[:3] == ([app, web, app], ["run2"], 0)
    assert played([lost])[:3] == ([app, app, web, app], ["run3"], 1)
    assert played(["", lost])[:3] == ([app, web, web, app], ["run3"], 1)
    assert played(["", "", lost])[:3] == ([app, web, app, app], ["run2", "run2"], 1)
    assert played(["", "", asleep])[:3] == ([app, web, app, app], ["run2", "run2"], 1)
    # Once only: a second loss is the bug's problem, not a third try.
    runs, _, picked, problem = played(["", "", asleep, asleep])
    assert runs == [app, web, app, app] and picked == 1 and "isolation failure" in problem
    # A lost run is never the arm's result, also when its last try was lost: nothing after it is run (2026-12-29).
    runs, _, _, problem = played([lost, lost])
    assert runs == [app, app] and problem == "alone: the model went away in every try"


def test_the_last_try_of_a_run_says_whether_the_phone_was_lost():
    from parity.orchestrator import DATA_CHANGED

    ended = "[android] j  journey ended: {}\n".format
    alone = "[android] j    why: APK-only evidence recorded before the website run\n"  # its result names no reason
    good, lost = ended("completed (done)"), ended("env_error (adb timed out after 30 s: shell)")
    assert batch.phone_lost(lost + alone) and batch.phone_lost(lost + ended(f"env_error ({DATA_CHANGED})") + alone)
    assert not batch.phone_lost(lost + good + alone) and not batch.phone_lost(good + alone) and not batch.phone_lost("")
    assert not batch.phone_lost(ended("env_error (APK isolation failed: unknown or external foreground (a/b))") + alone)
    assert batch.phone_lost("[android] j    why: the target run failed: adb timed out\n")


def test_a_run_whose_phone_stopped_answering_is_made_once_more(tmp_path):
    """2026-12-23: the emulator hung in the middle of kashcal-363's memory run, and the table showed 0 steps for it."""
    from parity.memory import MemoryStore
    hung = "[android] j    why: the target run failed: adb timed out after 30s: shell pm clear org.example\n"
    unread = "[android] j    why: the target run failed: could not dump the Android UI: cat: no such file\n"
    crashed = "[android] j    why: the target run failed: the app is not responding: Android asked 3 times in a row\n"
    for number in range(1, 9):
        MemoryStore(tmp_path / f"results/x-1/runs/run{number}/memory").save_reference(saved_website())
    (tmp_path / "docker/x-1").mkdir(parents=True)
    (tmp_path / "docker/x-1/compose.yml").write_text("services: {}\n", encoding="utf-8")

    def played(broken):
        calls, texts, number = [], iter(broken), iter(range(1, 9))

        def command(args, timeout_s):
            if args[0] == "./servers.sh":
                calls.extend(["reset"] if args[1] == "reset" else [])
                return 0, ""
            calls.append(args[0])
            side, result = ("web", "REFERENCE LEARNED  (3 steps)") if args[0] == "./web.sh" else ("android", "TARGET_ERROR  (none)")
            return 0, f"Run folder: C:/results/x-1/runs/run{next(number)}\n[{side}] j  RESULT  {result}\n{next(texts, '')}"

        runner = batch.Batch(tmp_path, tmp_path / "batch.log", blank=True)
        runner.command, runner.look_at_phone = command, lambda: calls.append("look")
        return calls, runner.one("x-1")["problem"]

    app, web = ["reset", "./app.sh"], ["reset", "./web.sh"]
    assert played([])[0] == ["look", *app, *web, "look", *app]  # each app run gets a quick phone
    assert played([hung])[0] == ["look", *app, "look", *app, *web, "look", *app]
    for text in (hung, unread):
        assert played(["", "", text])[0] == ["look", *app, *web, "look", *app, "look", *app]
    assert played(["", "", crashed])[0] == played([])[0]  # the app's own trouble is a result
    calls, problem = played(["", "", hung, hung])
    assert calls == ["look", *app, *web, "look", *app, "look", *app] and "stopped answering twice" in problem


def test_an_error_after_the_website_record_was_saved_does_not_lose_it(tmp_path):
    from parity.memory import MemoryStore
    MemoryStore(tmp_path / "results/x-1/runs/run1/memory").save_reference(saved_website())
    empty = saved_website()
    empty.status, empty.state_after = "policy_error", empty.state_before
    MemoryStore(tmp_path / "results/x-1/runs/run2/memory").save_reference(empty)
    calls, website = [], iter((("run1", 1, "REFERENCE LEARNED"), ("run2", 0, "REFERENCE NOT USABLE")))

    def command(args, timeout_s):
        calls.append(args.copy())
        if args[0] == "./web.sh":
            run, code, result = next(website)
            return code, f"Run folder: C:/results/x-1/runs/{run}\n[web] j  RESULT  {result}  (3 steps)"
        return 0, "Run folder: C:/results/x-1/runs/run3\n[android] j  RESULT  PARITY_OK  (match)"

    runner = batch.Batch(tmp_path, tmp_path / "batch.log")
    runner.command = command
    assert "guided APK skipped" not in runner.one("x-1")["problem"]
    assert [call[-1] for call in calls if "--reference-run" in call] == ["run1"]


def test_first_signature_requires_the_actual_save_and_timestamp(tmp_path):
    import json
    from parity.models import RunRecord, StepRecord

    start = {"recipes": {"status": 200, "data": []}}
    saved = {"recipes": {"status": 200, "data": [{"name": "Soup"}]}}
    signature = {"differences": [{"label": "recipes", "path": "data.length", "target": 0}],
                 "attempted": ["create"], "attempted_exact": "Create"}
    reference = RunRecord("j", "web", "", {}, "test", state_before=start, state_after=saved)
    run = RunRecord("j", "android", "", {}, "test", started_at="2026-12-10T10:00:00Z",
                    steps=[StepRecord(i, "", {"type": "click"}, {"name": name, "role": "button"}, "")
                           for i, name in enumerate(["Create recipe", "Create"], 1)])
    (tmp_path / "steps").mkdir()
    for step in run.steps:
        (tmp_path / "steps" / f"step-{step.index:02d}-state.json").write_text(json.dumps(start))
    (tmp_path / "steps.jsonl").write_text("\n".join(
        json.dumps({"step": i, "observed_at": f"2026-12-10T10:00:0{i}Z"}) for i in (1, 2)))
    assert bug_folder.first_signature(reference, run, tmp_path, signature) == {"step": 2, "seconds": 2.0}
    run.steps[-1].error = "refused"
    assert bug_folder.first_signature(reference, run, tmp_path, signature) is None

def test_missing_signatures_are_visible_outside_the_scored_denominator():
    run = {"ended": "finished", "steps": 5, "verdict": "STATE_MISMATCH"}
    summary = {"protocol": "report", "runs": dict.fromkeys(("website", "alone", "memory"), run)}
    unscored = batch.row_of("unscored", summary)
    summary["target_found"] = {"alone": "no", "memory": "yes"}
    scored = batch.row_of("scored", summary)
    text = batch.results_md([unscored, scored], "today")
    assert "1 of 1 scored pairs" in text
    assert "Completed comparisons outside the scored pairs: 1" in text
    assert "unconfirmed / unconfirmed" in text


def test_skip_done_requires_a_finished_report_summary(tmp_path):
    import json
    folder = tmp_path / "dataset" / "x"
    folder.mkdir(parents=True)
    path = folder / "summary.json"
    for incomplete in ("{", "{}", '{"protocol": "goal"}', '{"protocol": "report", "journey_cost": {}}'):
        path.write_text(incomplete)
        assert not batch.done(tmp_path, "x")
    path.write_text(json.dumps({"protocol": "report", "journey_cost": dict.fromkeys(("alone", "website", "memory"), {})}))
    assert batch.done(tmp_path, "x")

def test_pair_checks_source_model_and_baseline_isolation(tmp_path):
    import json
    from parity.models import RunRecord

    records, evidence = {}, {}
    for key, level in (("alone", "none"), ("website", "full"), ("memory", "full")):
        folder = tmp_path / key / "phase" / "journey"
        folder.mkdir(parents=True)
        evidence[key] = folder
        platform = "web" if key == "website" else "android"
        records[key] = RunRecord("j", platform, f"Report. End with the code {key}.", {}, "llm", run_tag=key,
                                 versions={"task": "report", "code": "abc", "app": "v1"})
        (folder.parents[1] / "run.json").write_text(json.dumps({"memory": level, "llm": "model A"}))
    source = evidence["memory"] / "reference.json"
    source.write_text(json.dumps({"run_tag": "old"}))
    with pytest.raises(ValueError, match="different website run"):
        bug_folder.check_report_pair(records, evidence)
    source.write_text(json.dumps({"run_tag": "website"}))
    records["website"] = saved_website()
    with pytest.raises(ValueError, match="no verified website memory"):
        bug_folder.check_report_pair(records, evidence)
    from parity.report_memory import HEADING
    from parity.report_hints import HEADING as SHEET
    # A website run whose data shows no change still gives a sheet (trackhop-96, 2026-12-22), but not the older block.
    records["website"].state_after = records["website"].state_before
    (evidence["memory"] / "memory-given.txt").write_text(HEADING + "\n1. Save meal\n")
    with pytest.raises(ValueError, match="no verified website memory"):
        bug_folder.check_report_pair(records, evidence)
    (evidence["memory"] / "memory-given.txt").write_text(SHEET + "\n1. Save meal\n")
    bug_folder.check_report_pair(records, evidence)
    records["website"] = saved_website()
    # A guided run that ended before its first decision still had the memory given: the folder stands.
    records["memory"].versions["guide_decisions"] = "0"
    (evidence["memory"] / "memory-given.txt").write_text(SHEET + "\n1. Save meal\n")
    bug_folder.check_report_pair(records, evidence)
    del records["memory"].versions["guide_decisions"]
    for heading in (HEADING, SHEET):
        (evidence["memory"] / "memory-given.txt").write_text(heading + "\n1. Save meal\n")
        bug_folder.check_report_pair(records, evidence)
    (evidence["memory"].parents[1] / "run.json").write_text(json.dumps({"llm": "model B", "memory": "full"}))
    with pytest.raises(ValueError, match="model settings"):
        bug_folder.check_report_pair(records, evidence)
    (evidence["alone"] / "reference.json").write_text("{}")
    with pytest.raises(ValueError, match="APK-alone"):
        bug_folder.check_report_pair(records, evidence)


def test_goal_based_long_case_is_explicit_and_not_a_substitute_for_a_missing_report(tmp_path):
    record = tmp_path / "dataset" / "a-long-task" / "bug.md"
    record.parent.mkdir(parents=True)
    record.write_text("# A task\n\n- Kind: long journey, no bug report\n", encoding="utf-8")
    assert batch.case_mode(tmp_path, "a-long-task") == "goal"
    assert batch.case_mode(ROOT, "invoiceninja-234") == "report"
    assert batch.case_mode(tmp_path, "unknown") == "report"


def test_launch_retry_requires_no_task_steps_and_a_launch_error(tmp_path):
    import json

    folder = tmp_path / "example/runs/run3/test-android/one"
    folder.mkdir(parents=True)
    path = folder / "record.json"
    for status, steps, message, eligible in [
        ("env_error", [], "could not sign in: adb timed out after 60s: shell am start", True),
        ("env_error", [{"index": 1}], "adb timed out after 60s", False),
        ("completed", [], "adb timed out after 60s", False),
        ("env_error", [], "website plan missing", False),
    ]:
        path.write_text(json.dumps(dict(status=status, steps=steps, message=message)), encoding="utf-8")
        assert batch.failed_launch(tmp_path, "example", "run3") is eligible


def test_wait_for_authenticated_gateway_before_reset(monkeypatch, tmp_path):
    import os

    from muse_ready import wait_for_muse

    mark = tmp_path / "state"
    env = tmp_path / ".env"
    logs, calls, waits = [], [], []
    monkeypatch.setenv("PARITY_MUSE_READY_STATUS", str(mark))
    monkeypatch.setenv("PARITY_LLM_BASE_URL", "http://127.0.0.1:8780/v1")
    monkeypatch.setenv("PARITY_LLM_MODEL", "test-model")
    monkeypatch.setenv("PARITY_LLM_API_KEY", "obsolete")
    env.write_text("MUSE_API_KEY=old", encoding="utf-8")

    def ask(port, path, key=""):
        assert port == 8780
        if path == "/health":
            assert not key
            return 200, {"ready": bool(waits)}
        calls.append((key, path))
        if key == "old":
            return 401, {}
        return 200, {"data": [{"id": "test-model"}]}

    def pause(seconds):
        assert seconds > 0
        waits.append(seconds)
        assert len(waits) < 5
        if len(waits) == 3:
            env.write_text("MUSE_API_KEY=replacement", encoding="utf-8")

    wait_for_muse(tmp_path, logs.append, request=ask, sleep=pause)
    assert calls == [("old", "/v1/models"), ("replacement", "/v1/models")]
    assert "replacement" not in str(logs) and "old" not in str(logs)
    assert mark.read_text() == "Ready"
    assert os.environ["PARITY_LLM_API_KEY"] == "replacement"


def test_muse_check_is_opt_in_and_never_sends_keys_to_remote_hosts(monkeypatch, tmp_path):
    from muse_ready import wait_for_muse
    from parity.errors import ConfigError
    monkeypatch.delenv("PARITY_MUSE_READY_STATUS", raising=False)
    monkeypatch.setenv("PARITY_LLM_BASE_URL", "https://example.invalid:8780/v1")
    wait_for_muse(tmp_path, None, request=None)
    monkeypatch.setenv("PARITY_MUSE_READY_STATUS", str(tmp_path / "status"))
    with pytest.raises(ConfigError):
        wait_for_muse(tmp_path, None, request=None)


def test_direct_muse_checks_login_and_keeps_the_gateway_key_local(tmp_path, monkeypatch):
    from muse_ready import wait_for_muse
    monkeypatch.setenv("PARITY_MUSE_READY_STATUS", str(tmp_path / "state"))
    monkeypatch.setenv("PARITY_LLM_BASE_URL", "http://127.0.0.1:8787/v1")
    monkeypatch.setenv("PARITY_LLM_API_KEY", "gateway-secret")
    monkeypatch.setenv("PARITY_LLM_MODEL", "test")
    calls = []

    def ask(port, path, key=""):
        assert port == 8787 and not key
        calls.append(path)
        if path == "/health":
            return 200, dict(ok=True, browserRunning=True, loggedIn=len(calls) > 1, composerReady=True)
        return 200, {"data": [{"id": "test"}]}

    wait_for_muse(tmp_path, lambda text: None, request=ask, sleep=lambda _: None)
    assert calls == ["/health", "/health", "/v1/models"]


def test_each_run_of_a_bug_uses_another_free_muse_account(monkeypatch):
    import io
    import json

    import run_long_journeys
    from run_long_journeys import free_account

    one, many, dead = "http://muse:8780/v1", "http://muse:8781/v1", "http://muse:8782/v1"
    accounts = {one: [(8787, True, 1)], many: [(8788, True, 0), (8789, True, 0), (8790, False, 0), (8791, True, 0)]}  # port, ready, busy

    def health(address, timeout):
        gateway = address.removesuffix("/health") + "/v1"
        if gateway == dead:
            raise OSError("refused")
        return io.StringIO(json.dumps({"accounts": [{"port": port, "ready": ready, "duplicate": False, "busy": busy}
                                                    for port, ready, busy in accounts[gateway]]}))

    monkeypatch.setattr(run_long_journeys.urllib.request, "urlopen", health)
    used = []
    for run in ("alone", "website", "memory"):
        used.append(free_account([one, dead, many], used, f"grocy-758 1 {run}", looks=2, pause_s=0))
    assert sorted(used) == [(many, "8788"), (many, "8789"), (many, "8791")]  # not the busy one, not the one that is signed out
    assert free_account([one, dead, many], used, "x", looks=1) == (one, "8787")  # only a busy one is left
    first = {free_account([many], [], f"{slug} 1 alone", looks=1) for slug in ("grocy-758", "etar-1686", "k9-954", "wger-790", "capy-983")}
    assert len(first) > 1
    with pytest.raises(RuntimeError, match="no Muse account is left"):
        free_account([dead], [], "x", looks=1)


def test_an_account_is_reserved_and_waited_for(monkeypatch):
    import run_long_journeys
    from run_long_journeys import held_account

    one, two, asked = "http://muse:8780/v1", "http://muse:8781/v1", []
    answers = {one: [(409, {}), (409, {})], two: [(409, {}), (200, {"account": "8788"})]}

    def call(gateway, route, body):
        asked.append((gateway, route, body))
        return (200, {}) if route == "/release" else answers[gateway].pop(0)

    monkeypatch.setattr(run_long_journeys, "gateway_call", call)
    monkeypatch.setattr(run_long_journeys, "accounts_left", lambda *_: True)
    assert held_account([one, two], [(one, "8787")], "grocy-758.1.7", pause_s=0) == (two, "8788")
    assert [route for _, route, _ in asked] == ["/release", "/release", "/hold", "/hold", "/hold", "/hold"]  # gives its own back, then waits
    assert asked[2][2] == {"name": "grocy-758.1.7", "not": ["8787"]}
    monkeypatch.setattr(run_long_journeys, "gateway_call", lambda *_: (409, {}))
    with pytest.raises(RuntimeError, match="no Muse account became free"):
        held_account([one], [], "x", wait_s=-1, pause_s=0)
    monkeypatch.setattr(run_long_journeys, "gateway_call", lambda *_: (404, {}))  # an older harness
    assert held_account([one], [], "x") is None
    import json

    monkeypatch.undo()  # the real accounts_left, not the always-yes one above
    from run_long_journeys import accounts_left

    class Health:
        def __init__(self, accounts): self.accounts = accounts
        def __enter__(self): return self
        def __exit__(self, *_): return False
        def read(self): return json.dumps({"accounts": self.accounts}).encode()

    listed = [{"port": 8797, "ready": True, "duplicate": False}, {"port": 8780, "ready": False, "duplicate": False}]
    monkeypatch.setattr(run_long_journeys.urllib.request, "urlopen", lambda *a, **k: Health(listed))
    assert accounts_left([one], [])  # a ready one is left
    assert not accounts_left([one], [(one, "8797")])  # only the signed-out one is left: no three-hour wait for it
    monkeypatch.setattr(run_long_journeys.urllib.request, "urlopen", lambda *a, **k: Health([]))
    assert accounts_left([one], [(one, "8797")])  # none listed yet: its browser is still starting
    gone = [(0, {}), (0, {}), (502, {}), (0, {}), (200, {"account": "8787"})]  # the PC slept, then the harness starts again
    monkeypatch.setattr(run_long_journeys, "gateway_call", lambda *_: gone.pop(0))
    assert held_account([one], [], "x", pause_s=0) == (one, "8787")


def test_another_account_of_the_same_model_is_no_other_setting(monkeypatch):
    one, two = "http://muse:8781/v1", "http://muse:8782/v1"

    def said(gateway, headers="x-muse-account, x-muse-hold, x-muse-thread", model="muse-spark-1.3"):
        return f"compatible: {model} at {gateway}, headers {headers}"

    same = bug_folder.model_settings
    assert same(said(one)) != same(said(two))  # no accounts were given: another address is another model
    monkeypatch.setenv("PARITY_MUSE_GATEWAYS", f"{one} {two}")
    assert same(said(one)) == same(said(two)) == same(said(two, "x-muse-account, x-muse-thread"))
    assert same(said(one)) != same(said("http://muse:9999/v1"))
    assert same(said(one)) != same(said(two, model="another"))
    assert same(said(one)) != same(said(two, "x-muse-account, x-muse-hold"))  # not each request in a new chat
    assert same(None) is None


def test_an_account_that_does_not_answer_is_left_for_another(monkeypatch):
    import run_long_journeys
    from run_long_journeys import MODEL_LOST, Batch, held_account

    gateways = [f"http://muse:{port}/v1" for port in (8781, 8782, 8783)]
    asked = []

    def call(gateway, route, body, headers=None, timeout=20):
        if route == "/hold":
            account = str(int(gateway.split(":")[2][:4]) + 7)
            return (409, {}) if account in body["not"] else (200, {"account": account})
        if route == "/v1/chat/completions":
            asked.append(headers["x-muse-account"])
            return (502, {}) if "8781" in gateway else (200, {"choices": [{"message": {"content": "READY"}}]})
        return 200, {}

    monkeypatch.setattr(run_long_journeys, "gateway_call", call)
    monkeypatch.setenv("PARITY_LLM_HEADERS", "x-muse-thread=new")
    monkeypatch.setenv("GITHUB_RUN_ID", "7")
    self, said, used = object.__new__(Batch), [], []
    self.env, self.say = {}, said.append
    self.take_account(gateways, used, "grocy-758", 1, "alone")
    assert asked == ["8788", "8788", "8789"] and used == [(gateways[1], "8789")]
    assert self.env == {"PARITY_LLM_BASE_URL": gateways[1],
                        "PARITY_LLM_HEADERS": "x-muse-thread=new;x-muse-account=8789;x-muse-hold=grocy-758.1.7"}
    assert "8788 does not answer" in said[0]
    self.take_account(gateways, used, "grocy-758", 1, "website")
    assert used[-1] == (gateways[2], "8790")
    monkeypatch.setattr(run_long_journeys, "accounts_left", lambda gateways, used: len(set(used)) < 3)
    with pytest.raises(RuntimeError, match="no Muse account is left"):
        held_account(gateways, [*used, (gateways[0], "8788")], "x", pause_s=0)
    waited, well = [], call  # the silent one is the only one left: it is asked again after a pause, and has recovered

    def pause(seconds):
        waited.append(seconds)
        monkeypatch.setattr(run_long_journeys, "gateway_call", lambda gateway, *rest, **more: well(
            gateway.replace("8781", "8782") if rest[0] == "/v1/chat/completions" else gateway, *rest, **more))

    monkeypatch.setattr(run_long_journeys.time, "sleep", pause)
    self.take_account(gateways, used, "grocy-758", 1, "memory")
    assert used[-1] == (gateways[0], "8788") and waited == [run_long_journeys.SILENT_PAUSE_S]
    assert MODEL_LOST.search("journey ended: policy_error (no reply from http://muse:8781/v1: HTTP 502: The Muse chat box is blocked")
    # A hosted API that refuses for its own reasons says nothing about the arm; a wrong reply of the model does.
    assert MODEL_LOST.search("journey ended: policy_error (the 'compatible' rate limit or quota was exceeded: slow down")
    assert MODEL_LOST.search("journey ended: policy_error ('compatible' API error 402: insufficient credit")
    assert MODEL_LOST.search("journey ended: policy_error (Claude rejected the request: Your credit balance is too low")
    assert MODEL_LOST.search("journey ended: policy_error (Claude API error 529: Overloaded")
    assert not MODEL_LOST.search("journey ended: policy_error (Claude declined to answer this step")
    assert not MODEL_LOST.search("journey ended: policy_error (no valid decision after 3 attempts at step 1: API error 402")
    assert MODEL_LOST.search("error: could not connect to http://muse:8781/v1; is the service running and the address right?")
