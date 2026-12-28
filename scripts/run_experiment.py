"""The evaluation of the memory: every bug, every memory condition, repeated, in an order that cancels drift.

    .venv/Scripts/python.exe scripts/run_experiment.py grocy-758 piwigo-270 --conditions none,local,full,trail \\
        --repeats 3 --control

For each bug: its server is started, the website runs once (the reference and the memory, `--confirm 1`), and then for
each repeat every condition runs on the buggy APK (`./app.sh <bug> --apk before --memory <level> --progress <source>`),
the server reset before each run (--blank, the default). The order of the conditions is rotated from one repeat to the
next, so that no condition always runs first or last. With --control, each condition also runs once on the fixed APK
(`--apk after`, at the first repeat): a bug is DETECTED only when the buggy APK stored different data than the website
and the fixed APK stored the same.

A condition is `level` or `level:progress`: none, local, raw, plan, full, trail, oracle; progress actions (the default:
the memory's DONE/NOW marks come from the agent's own steps) or server (from reads of the stored data: feedback from the
oracle, which is its own condition). `trail` learns the ways through the app from its own runs: its first repeat is
cold and the later ones warm, and the trails of a bug are forgotten when the experiment starts (--keep-trails keeps them).

Every run adds one row to results/experiment-<stamp>.csv (run folder, status, verdict, steps, the LLM's and the memory's
steps, restarts, tokens), and results/experiment-<stamp>.md has the table per bug and condition. A run that ends without
any result (an emulator that hung, a crash of the tool) is run once more; a run that ends with a verdict is kept, whatever
it is. Nothing else is repeated until it suits.

The website test (the reference) can use its own model settings: PARITY_WEB_LLM_<NAME> replaces PARITY_LLM_<NAME> for that
stage only (PARITY_WEB_LLM_REASONING=high, PARITY_WEB_LLM_MODEL=...). The reference must be right whatever model the app's
agent is, so it may be given a stronger setting than the model under test.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import statistics
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))


def web_stage_env(environ: dict[str, str]) -> dict[str, str]:
    """The environment of the website test: PARITY_WEB_LLM_<NAME> in place of PARITY_LLM_<NAME>."""
    out = dict(environ)
    for key, value in environ.items():
        if key.startswith("PARITY_WEB_LLM_") and value.strip():
            out["PARITY_LLM_" + key[len("PARITY_WEB_LLM_"):]] = value
    return out


def results_root(root: Path) -> Path:
    """The folder the tool writes its results to: PARITY_RESULTS (relative to the project root), else <root>/results."""
    value = os.environ.get("PARITY_RESULTS", "").strip()
    if not value:
        return root / "results"
    path = Path(os.path.expanduser(value))
    return path if path.is_absolute() else root / path

LEVELS = ("none", "local", "raw", "plan", "full", "trail", "drive", "oracle")
PROGRESS = ("actions", "server")
FIELDS = ["bug", "condition", "apk", "repeat", "run", "status", "verdict", "target_found", "steps", "llm_steps",
          "memory_steps", "restarts", "stored_steps", "tokens_in", "tokens_out", "seconds", "paths_known", "paths_total",
          "paths_learned", "code", "replay", "message", "started", "task"]
_RUN_FOLDER = re.compile(r"Run folder: .*[\\/](run\d+)\s*$", re.M)
_JOURNEY_RESULT = re.compile(r"\[(?:web|android)\] \S+  RESULT  (?!SETUP)\S")


@dataclass(frozen=True)
class Condition:
    level: str
    progress: str = "actions"

    @property
    def name(self) -> str:
        return self.level if self.progress == "actions" else f"{self.level}:{self.progress}"

    def app_args(self) -> list[str]:
        return ["--memory", self.level, "--progress", self.progress]


def parse_conditions(text: str) -> list[Condition]:
    found: list[Condition] = []
    for part in (piece.strip() for piece in text.split(",") if piece.strip()):
        level, _, progress = part.partition(":")
        progress = progress or "actions"
        if level not in LEVELS:
            raise ValueError(f"unknown memory level '{level}' (one of {', '.join(LEVELS)})")
        if progress not in PROGRESS:
            raise ValueError(f"unknown progress '{progress}' (one of {', '.join(PROGRESS)})")
        if level in ("none", "local", "raw") and progress != "actions":
            raise ValueError(f"'{part}': the level {level} has no marks, so no progress source")
        condition = Condition(level, progress)
        if condition not in found:
            found.append(condition)
    if not found:
        raise ValueError("no condition given")
    return found


def schedule(conditions: list[Condition], repeats: int, control: bool, fixed_first: bool = False
             ) -> list[tuple[int, Condition, str]]:
    """(repeat, condition, apk) in the order to run: the buggy APK for every condition at each repeat, the order
    rotated by one condition per repeat; the fixed APK once per condition after the first repeat's buggy runs. With
    `fixed_first` the fixed APK's runs come first: the version that works is tested first, and what those runs learn of
    the way through the app (the shared paths) is there for the runs on the version with the bug, as in regression
    testing, where the last good version is known."""
    plan: list[tuple[int, Condition, str]] = []
    for repeat in range(1, repeats + 1):
        turn = (repeat - 1) % len(conditions)
        rotated = conditions[turn:] + conditions[:turn]
        if control and repeat == 1 and fixed_first:
            for condition in rotated:
                plan.append((repeat, condition, "after"))
        for condition in rotated:
            plan.append((repeat, condition, "before"))
        if control and repeat == 1 and not fixed_first:
            for condition in rotated:
                plan.append((repeat, condition, "after"))
    return plan


def schedule_one_apk(conditions: list[Condition], repeats: int, apk: str) -> list[tuple[int, Condition, str]]:
    """Every condition on one APK only, `repeats` times, the order rotated by one condition per repeat."""
    plan: list[tuple[int, Condition, str]] = []
    for repeat in range(1, repeats + 1):
        turn = (repeat - 1) % len(conditions)
        for condition in conditions[turn:] + conditions[:turn]:
            plan.append((repeat, condition, apk))
    return plan


def run_folder_of(output: str) -> str | None:
    found = _RUN_FOLDER.findall(output)
    return found[-1] if found else None


def llm_failed(output: str) -> bool:
    """Whether a run ended because the LLM service failed (not because of the agent or the app): such a run says
    nothing about the memory and is run again. 2026-12-08: Muse could not open its Chrome profile (HTTP 502)."""
    return "policy_error" in output and ("API error" in output or "Muse error" in output or "could not connect" in output)


def code_versions(rows: list[dict]) -> set[str]:
    """The versions of the tool's code (eight hex digits) the rows were made with."""
    return {row["code"] for row in rows if row.get("code") not in ("-", "", None)}


def env_failed(output: str) -> bool:
    """Whether a run ended because the device or the app environment failed (the app froze, the screen could not be
    read): that says nothing about the agent, the memory or the app's bug, so the run is made again (once)."""
    return "journey ended: env_error" in output


def load_signature(root: Path, bug: str) -> dict | None:
    """The difference the bug is known to make, from dataset/<bug>/signature.json:
    {"differences": [{"label": the probe, "path": where in it, and optionally "target": the value the buggy app stores,
    "reference": the value the website stored, "target_ratio": the buggy value as a multiple of the website's}],
    "attempted": [words of the control that saves]}. `attempted`: the run must have used a control with one of these
    words, so that a bug that stores nothing is not credited to an agent that never tried to save. None when the bug has
    no signature yet."""
    path = root / "dataset" / bug / "signature.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    items = data.get("differences") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items or any(
            not isinstance(item, dict) or not {"label", "path"} <= item.keys() for item in items):
        return None
    return {"differences": items,
            **({"attempted_exact": data["attempted_exact"]} if data.get("attempted_exact") else {}),
            "attempted": [str(word).casefold() for word in data.get("attempted", [])]}


def _same_value(item: dict, difference: dict) -> bool:
    if "target" in item and difference.get("target") != item["target"]:
        return False
    if "reference" in item and difference.get("reference") != item["reference"]:
        return False
    if "target_ratio" in item:
        try:
            return float(difference["target"]) == float(difference["reference"]) * float(item["target_ratio"])
        except (KeyError, TypeError, ValueError):
            return False
    return True


def _attempted(words: list[str], steps: list[dict] | None) -> bool:
    """Whether a performed step used a control named with one of the words (steps: the run record's)."""
    if not words:
        return True
    if steps is None:
        return False
    for step in steps:
        target = step.get("target") or {}
        if step.get("error") is None and any(word in str(target.get("name", "")).casefold() for word in words):
            return True
    return False


def target_found(verdict_kind: str, differences: list[dict], signature: dict | None, steps: list[dict] | None = None) -> str:
    """'yes': the run stored the bug's known difference (with its value, where the signature has one) and used the control
    that saves; 'no': it stored other differences only (an agent that bought 1 where the website bought 2, a task left
    half done); 'unconfirmed': a difference, but the bug has no known signature yet (a person must say whether it is the
    bug); '-': no difference stored (or the run did not finish)."""
    if verdict_kind != "STATE_MISMATCH":
        return "-"
    if signature is None:
        return "unconfirmed"
    for item in signature["differences"]:
        if not any(d.get("label") == item["label"] and d.get("path") == item["path"] and _same_value(item, d)
                   for d in differences):
            return "no"
    exact = signature.get("attempted_exact")
    if exact and not any(step.get("error") is None and (step.get("action") or {}).get("type") == "click"
                         and str((step.get("target") or {}).get("name", "")).strip().casefold() == exact.casefold()
                         for step in steps or []):
        return "no"
    return "yes" if _attempted(signature["attempted"], steps) else "no"


def llm_answers(env_file: Path, timeout_s: int = 90) -> tuple[bool, str]:
    """Send the LLM of .env one tiny request. (True, '') when it answers, else (False, the reason). Only a service
    with PARITY_LLM_BASE_URL (muse-harness, ollama, ...) is asked; an API provider is assumed to be up."""
    import urllib.error
    import urllib.request

    settings: dict[str, str] = {}
    try:
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip().startswith("PARITY_LLM_") and value.strip():
                settings[key.strip()] = value.strip().strip('"').strip("'")
    except OSError:
        return True, ""
    # What the shell sets for this run wins over .env, as it does for the tool itself (a run on another service than
    # the one in .env, such as a model through the Wiro gateway, must ask that service).
    for key, value in os.environ.items():
        if key.startswith("PARITY_LLM_") and value.strip():
            settings[key] = value.strip()
    base = settings.get("PARITY_LLM_BASE_URL", "").rstrip("/")
    if not base:
        return True, ""
    body = json.dumps({"model": settings.get("PARITY_LLM_MODEL", ""),
                       "messages": [{"role": "user", "content": "Reply with the word ok."}]}).encode()
    request = urllib.request.Request(base + "/chat/completions", data=body, method="POST",
                                     headers={"Content-Type": "application/json",
                                              "Authorization": "Bearer " + (settings.get("PARITY_LLM_API_KEY") or "not-needed")})
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as answer:
            data = json.loads(answer.read().decode("utf-8", "replace"))
        return ("error" not in data), str(data.get("error", ""))[:200]
    except urllib.error.HTTPError as exc:
        return False, exc.read().decode("utf-8", "replace")[:200]
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return False, str(exc)[:200]


def wait_for_llm(say, env_file: Path, wait_minutes: int = 30) -> bool:
    """Wait until the LLM answers, asking once a minute for up to wait_minutes. False: it did not."""
    waited = 0
    while True:
        ok, reason = llm_answers(env_file)
        if ok:
            return True
        if waited >= wait_minutes:
            return False
        say(f"the LLM does not answer ({reason}); waiting a minute ({waited} of {wait_minutes} minutes)")
        time.sleep(60)
        waited += 1


def collect(root: Path, bug: str, run: str, apk: str) -> dict:
    """What one app run left in results/<bug>/runs/<run>: how it ended, its steps, its tokens."""
    folder = results_root(root) / bug / "runs" / run
    out: dict = {"run": run, "status": "no record", "verdict": "-", "target_found": "-", "steps": 0, "llm_steps": 0,
                 "memory_steps": 0, "restarts": 0, "stored_steps": 0, "tokens_in": 0, "tokens_out": 0, "seconds": 0,
                 "paths_known": "-", "paths_total": "-", "paths_learned": "-", "code": "-", "replay": "-",
                 "message": "", "started": "", "task": "-"}
    try:
        info = json.loads((folder / "run.json").read_text(encoding="utf-8"))
        out["started"] = info.get("started", "")
        totals = info.get("llm_totals") or {}
        out["tokens_in"], out["tokens_out"] = totals.get("input_tokens", 0), totals.get("output_tokens", 0)
    except (OSError, ValueError):
        pass
    phase = "test-android-fixed" if apk == "after" else "test-android"
    for journey in sorted((folder / phase).glob("*")) if (folder / phase).is_dir() else []:
        if journey.name.endswith("-replay"):
            # The replay repeats the run's own steps without the LLM, to see whether the difference shows again. It is
            # not the run: its steps and status are not the agent's (2026-12-09: a replay that could not be carried out
            # was counted as the run's own policy_error, with the replay's 76 steps instead of the run's 95).
            try:
                out["replay"] = json.loads((journey / "record.json").read_text(encoding="utf-8")).get("status", "?")
            except (OSError, ValueError):
                out["replay"] = "no record"
            continue
        try:
            record = json.loads((journey / "record.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        steps = record.get("steps") or []
        out["status"], out["message"] = record.get("status", "?"), (record.get("message") or "")[:160]
        out["steps"] = len(steps)
        out["memory_steps"] = sum(1 for step in steps if step.get("source") == "memory")
        out["llm_steps"] = out["steps"] - out["memory_steps"]
        out["stored_steps"] = sum(1 for step in steps if step.get("stored"))
        versions = record.get("versions") or {}
        out["restarts"] = int(versions.get("restarts", 0) or 0)
        out["code"] = versions.get("code", "-")
        out["task"] = versions.get("task", "goal")  # runs made before report mode existed were given the goal
        for key in ("paths_known", "paths_total", "paths_learned"):
            out[key] = versions.get(key, "-")
        try:
            begun = datetime.fromisoformat(str(record.get("started_at", "")).replace("Z", "+00:00"))
            ended = datetime.fromisoformat(str(record.get("finished_at", "")).replace("Z", "+00:00"))
            out["seconds"] = max(0, int((ended - begun).total_seconds()))
        except ValueError:
            pass
        try:
            verdict = json.loads((journey / "verdict.json").read_text(encoding="utf-8"))
            out["verdict"] = verdict.get("kind", "-")
            out["target_found"] = target_found(out["verdict"], verdict.get("differences") or [],
                                               load_signature(root, bug), steps)
        except (OSError, ValueError):
            pass
    return out


def _found(row: dict) -> str:
    """target_found of a row; rows written before the field existed count a mismatch as unconfirmed."""
    return row.get("target_found") or ("unconfirmed" if row.get("verdict") == "STATE_MISMATCH" else "-")


def control_passes(row: dict) -> bool:
    """Whether a fixed-APK run is a clean control. Given the goal, the agent knows every value, so the fixed APK has to
    store the same data as the website (PARITY_OK). Given the bug report (task 'report'), the agent without memory
    chooses its own values and its data always differs from the website's: the control then passes when the run
    finished and did not store the bug's known difference. The same rule holds for every condition."""
    if row.get("task") == "report":
        return row.get("verdict") in ("PARITY_OK", "STATE_MISMATCH") and _found(row) != "yes"
    return row.get("verdict") == "PARITY_OK"


def summarize(rows: list[dict]) -> str:
    """The table per bug and condition. found = the buggy APK's run stored the bug's known difference (its signature,
    dataset/<bug>/signature.json); other mismatch = a different difference, or a bug with no signature yet
    (a person must say whether it is the bug); detected = found, and the fixed APK stored the same data (PARITY_OK) in
    a control run of the same condition."""
    lines = ["# Memory experiment", "",
             "completed = the agent finished (status completed); found = the buggy APK stored the bug's known difference; "
             "other mismatch = a different difference or no signature known yet; detected = found, and the fixed APK of "
             "the same condition passed as a control (given the goal: it stored the same data as the website; given "
             "the bug report: it finished without the bug's known difference).", "",
             "| Bug | Condition | Runs | Completed | Found | Other mismatch | Detected | Steps (median) | By the memory "
             "(median) | Tokens in (median) | Seconds (median) | Restarts |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    # A run that the LLM service or the device's environment ended says nothing about the memory: it is left out.
    errors = [row for row in rows if row["status"] in ("policy_error", "env_error")
              and row.get("verdict") not in ("STATE_MISMATCH", "PARITY_OK")]
    rows = [row for row in rows if row not in errors]
    keys = sorted({(row["bug"], row["condition"]) for row in rows})
    for bug, condition in keys:
        before = [row for row in rows if row["bug"] == bug and row["condition"] == condition and row["apk"] == "before"]
        after = [row for row in rows if row["bug"] == bug and row["condition"] == condition and row["apk"] == "after"]
        if not before:
            continue
        found = sum(_found(row) == "yes" for row in before)
        other = sum(_found(row) in ("no", "unconfirmed") for row in before)
        detected = (str(found) if after and all(control_passes(row) for row in after) else
                    ("no control" if not after else "control differs"))
        lines.append(
            f"| {bug} | {condition} | {len(before)} | {sum(row['status'] == 'completed' for row in before)} | "
            f"{found} | {other} | {detected} | {statistics.median(int(row['steps']) for row in before):g} | "
            f"{statistics.median(int(row['memory_steps']) for row in before):g} | "
            f"{statistics.median(int(row['tokens_in']) for row in before):,.0f} | "
            f"{statistics.median(int(row.get('seconds') or 0) for row in before):,.0f} | "
            f"{sum(int(row['restarts']) for row in before)} |")
    if errors:
        lines += ["", f"{len(errors)} run(s) ended in an LLM service or environment error and are left out: "
                      + ", ".join(f"{row['bug']} {row['run']}" for row in errors)]
    return "\n".join(lines) + "\n"


def recollect(csv_path: Path) -> int:
    """The rows of an experiment's CSV, with what each run left in results/ read again by the current rules."""
    with csv_path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        if row.get("run") and row["run"] != "-":
            row.update(collect(ROOT, row["bug"], row["run"], row["apk"]))
    out = csv_path.with_name(csv_path.stem + "-recollected.csv")
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    summary = out.with_suffix(".md")
    summary.write_text(summarize(rows), encoding="utf-8")
    print(f"{out}\n{summary}")
    return 0


def main() -> int:
    from run_long_journeys import Batch  # the same server, command and stage helpers as the long-journey batch

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("bugs", nargs="*", help="bugs to run (config/<bug>/ and docker/<bug>/ must exist)")
    parser.add_argument("--recollect", metavar="CSV", help="read the runs of an experiment's CSV again from "
                        "results/ and write CSV and summary beside it (<name>-recollected.csv/.md); runs nothing")
    parser.add_argument("--conditions", default="none,local,full,trail",
                        help="comma-separated level or level:progress (default none,local,full,trail)")
    parser.add_argument("--repeats", type=int, default=3, help="runs per bug and condition (default 3)")
    parser.add_argument("--control", action="store_true", help="also run each condition once on the fixed APK")
    parser.add_argument("--keep-server-data", action="store_true",
                        help="do not reset the server before each run (default: reset before every run)")
    parser.add_argument("--keep-trails", action="store_true", help="do not forget the trails of a bug at the start")
    parser.add_argument("--fixed-first", action="store_true",
                        help="with --control: the fixed APK's runs come first, so that what they learn of the way through "
                             "the app is there for the runs on the version with the bug")
    parser.add_argument("--allow-mixed-code", action="store_true",
                        help="go on when the tool's code changes during the experiment (default: stop, since results of "
                             "different versions of the code are not one experiment)")
    parser.add_argument("--only-apk", choices=("before", "after"),
                        help="run every condition on this APK only (before: with the bug; after: fixed), without a control")
    parser.add_argument("--dry-run", action="store_true", help="print the order of the runs and stop")
    args = parser.parse_args()
    if args.recollect:
        return recollect(Path(args.recollect))
    if not args.bugs:
        parser.error("name the bugs to run, or use --recollect")
    try:
        conditions = parse_conditions(args.conditions)
    except ValueError as exc:
        print(f"error: {exc}")
        return 2
    plan = (schedule_one_apk(conditions, args.repeats, args.only_apk) if args.only_apk
            else schedule(conditions, args.repeats, args.control, args.fixed_first))
    print(f"{len(args.bugs)} bug(s), {len(plan)} app run(s) per bug:")
    for repeat, condition, apk in plan:
        print(f"  repeat {repeat}: {condition.name:<14} {apk}")
    if args.dry_run:
        return 0
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    results = results_root(ROOT)
    results.mkdir(parents=True, exist_ok=True)
    batch = Batch(ROOT, results / f"experiment-{stamp}.log", blank=not args.keep_server_data)
    csv_path = results / f"experiment-{stamp}.csv"
    rows: list[dict] = []
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for bug in args.bugs:
            problem = batch.server(bug, reset=True)
            if problem:
                batch.say(f"{bug}: {problem}")
                continue
            if not args.keep_trails:
                for old in (results / bug / "trails").glob("*.json"):
                    old.unlink()
            if not wait_for_llm(batch.say, ROOT / ".env"):
                batch.say("the LLM did not answer for 30 minutes: the experiment is stopped")
                return 3
            app_env = dict(os.environ)
            os.environ.update(web_stage_env(app_env))
            try:
                code, output = batch.stage(f"{bug}: website test", ["./web.sh", bug, "--confirm", "1"], 3600,
                                           lambda out: "RESULT  REFERENCE LEARNED" in out and run_folder_of(out))
            finally:
                os.environ.clear()
                os.environ.update(app_env)
            if "RESULT  REFERENCE LEARNED" not in output:
                batch.say(f"{bug}: no website reference (exit {code}); skipped")
                continue
            for repeat, condition, apk in plan:
                if batch.blank:
                    problem = batch.server(bug, reset=True)
                    if problem:
                        batch.say(f"{bug}: {problem}")
                        break
                label = f"{bug}: repeat {repeat}, {condition.name}, {apk} APK"
                if not wait_for_llm(batch.say, ROOT / ".env"):
                    batch.say("the LLM did not answer for 30 minutes: the experiment is stopped (restart it; finished "
                              "rows are in the CSV)")
                    return 3
                code, output = batch.stage(
                    label, ["./app.sh", bug, "--apk", apk, *condition.app_args()], 5400,
                    lambda out: run_folder_of(out) is not None and bool(_JOURNEY_RESULT.search(out))
                    and not llm_failed(out) and not env_failed(out))
                run = run_folder_of(output)
                row = {"bug": bug, "condition": condition.name, "apk": apk, "repeat": repeat,
                       **(collect(ROOT, bug, run, apk) if run else {"run": "-", "status": "no result", "verdict": "-",
                                                                      "target_found": "-", "steps": 0, "llm_steps": 0,
                                                                      "memory_steps": 0, "restarts": 0, "stored_steps": 0,
                                                                      "tokens_in": 0, "tokens_out": 0, "seconds": 0,
                                                                      "code": "-", "message": f"exit {code}",
                                                                      "started": ""})}
                writer.writerow(row)
                handle.flush()
                rows.append(row)
                codes = code_versions(rows)
                if len(codes) > 1 and not args.allow_mixed_code:
                    batch.say(f"the tool's code changed during the experiment ({', '.join(sorted(codes))}): the "
                              "experiment is stopped; results of different versions of the code are not one experiment")
                    (results / f"experiment-{stamp}.md").write_text(summarize(rows), encoding="utf-8")
                    return 4
                batch.say(f"{label}: {row['status']}, {row['verdict']}, {row['steps']} steps "
                          f"({row['memory_steps']} by the memory), {row['tokens_in']} tokens in")
                (results / f"experiment-{stamp}.md").write_text(summarize(rows), encoding="utf-8")
            batch.command(["./servers.sh", "down", bug], 600)
    print(f"\n{csv_path}\n{results / f'experiment-{stamp}.md'}")
    return 0


if __name__ == "__main__":
    t0 = time.monotonic()
    code = main()
    print(f"finished in {int(time.monotonic() - t0) // 60} min")
    raise SystemExit(code)
