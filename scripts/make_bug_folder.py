"""Build one long-journey bug's dataset folder from its three runs: the website, the APK alone, the APK with website memory.

    python scripts/make_bug_folder.py --slug grocy-758 --website-run run4 --alone-run run20 --memory-run run21

The folder is dataset/<slug>/ and the site is config/<slug>/. Kept as they are: bug.md, app.txt,
apk-before.txt, apk-after.txt, bug-report.txt, journey.txt. Written: README.md (everything in one table), and the
parts of make_motivation_folder.py (apk/, llm-prompt/, memory/, logs/, tests/, summary.json).

Checkpoints come from bug.md's section "## Checkpoints", one per line, in the order of the task:

    - Saved the product | web: did~Save & return | app: did~"Save and close"

A rule is `did~<regex>`, matched against what the agent did in that step (as in the step lists: 'tap "Products"',
'type "2" into "Amount"', 'click "OK"'), or `screen~<regex>`, matched against the screen that step led to, as the
agent read it (the next step's screen). The checkpoint's step is the first step that matches; matching ignores case.
A rule `-` means the checkpoint does not apply to that platform.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from make_motivation_folder import build_folder, evidence_folder, step_times  # noqa: E402

from parity.drivers.android_device import expand_path
from parity.bugsign import LiveSignature, first_match, load_crash, load_live
from parity.compare import compare
from parity.models import CRASHED, RunRecord
from parity.state import diff_states
from run_experiment import load_signature, target_found
from parity.journey_report import STATUS_WORDS, RunView, load_run  # noqa: E402

DATASET = ROOT / "dataset"
KEEP = ("bug.md", "app.txt", "apk.txt", "apk-before.txt", "apk-after.txt", "bug-report.txt", "journey.txt")
_USE = re.compile(r"\[(?:web|android)\] (\S+)  LLM use: (\d+) calls, ([\d,]+) tokens in, ([\d,]+) out")
_AGAIN = "the device failed; restarting it and trying once more"
_REPLAY_SAME = "replay without the LLM stored the same differing data again"
_REPLAY_OTHER = "replay without the LLM stored other data"
COLUMNS = (("website", "Website"), ("alone", "APK alone"), ("memory", "APK with website memory"))


@dataclass(frozen=True)
class Checkpoint:
    label: str
    web: str  # "did~...", "screen~..." or "-"
    app: str


def parse_checkpoints(bug_md: str) -> list[Checkpoint]:
    """The checkpoints of bug.md's '## Checkpoints' section (none if there is no such section)."""
    match = re.search(r"^## Checkpoints[^\n]*\n(.*?)(?=^## |\Z)", bug_md, re.S | re.M)
    if not match:
        return []
    found = []
    for line in match.group(1).splitlines():
        line = line.strip()
        if not line.startswith("- "):
            continue
        # Fields are separated by " | "; a bare "|" inside a rule is a regex alternative ("did~Save|Create").
        parts = [part.strip() for part in re.split(r"\s+\|\s+", line[2:])]
        if len(parts) != 3 or not parts[1].startswith("web:") or not parts[2].startswith("app:"):
            raise ValueError(f"bad checkpoint line (want '- label | web: rule | app: rule'): {line}")
        web, app = parts[1][4:].strip(), parts[2][4:].strip()
        for rule in (web, app):
            if rule != "-" and not re.match(r"^(did|screen)~.+", rule):
                raise ValueError(f"bad checkpoint rule '{rule}' in: {line}")
            if rule != "-":
                re.compile(rule.split("~", 1)[1])
        found.append(Checkpoint(parts[0], web, app))
    return found


def screen_after(evidence: Path, index: int) -> str:
    """The screen step `index` led to, as the agent read it (the next step's screen); '' after the last step."""
    path = evidence / "steps" / f"step-{index + 1:02d}-screen.txt"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def checkpoint_step(run: RunView, evidence: Path, rule: str, after: int = 0) -> int | None:
    """The first step after step `after` that meets the rule, or None."""
    if rule == "-":
        return None
    kind, pattern = rule.split("~", 1)
    regex = re.compile(pattern, re.I)
    for step in run.steps:
        if step.index <= after:
            continue
        text = step.action if kind == "did" else screen_after(evidence, step.index)
        if text and regex.search(text):
            return step.index
    return None


def checkpoint_steps(run: RunView, evidence: Path, rules: list[str]) -> list[int | None]:
    """Each checkpoint's step, in the task's order: a checkpoint is looked for after the last one that was reached
    (opening the purchase form before the product exists does not count as reaching the purchase checkpoint)."""
    found: list[int | None] = []
    last = 0
    for rule in rules:
        step = checkpoint_step(run, evidence, rule, last)
        found.append(step)
        if step is not None:
            last = step
    return found


def llm_use(log: str, journey: str) -> tuple[int, int, int] | None:
    """(calls, tokens in, tokens out) of the journey's own LLM use in a run log (the first 'LLM use' line).

    After a failure of the phone the journey starts again from nothing, and only that attempt counts, as for its steps and
    seconds: seven of the 198 app runs of 2026-12-30 had the tokens of the two or three calls before the failure."""
    log = log.rsplit(_AGAIN, 1)[-1]
    for match in _USE.finditer(log):
        if match.group(1) == journey:
            return int(match.group(2)), int(match.group(3).replace(",", "")), int(match.group(4).replace(",", ""))
    return None


def since_start(times: dict[int, datetime], index: int) -> str:
    if 1 not in times or index not in times:
        return ""
    seconds = int((times[index] - times[1]).total_seconds())
    return f"{seconds // 60}:{seconds % 60:02d}"


def at(times: dict[int, datetime], index: int | None) -> str:
    if index is None:
        return "never"
    when = since_start(times, index)
    return f"step {index} ({when})" if when else f"step {index}"


def saved_text(state: dict) -> str:
    """What the probes read after the run, short: 'stock: product.name=..., amount=2'."""
    parts = []
    for label, entry in state.items():
        if not isinstance(entry, dict) or entry.get("status") != 200:
            parts.append(f"{label}: (server answered {entry.get('status') if isinstance(entry, dict) else '?'})")
            continue
        data = entry.get("data")
        items = data if isinstance(data, list) else [data]
        if not items:
            parts.append(f"{label}: nothing")
            continue
        shown = []
        for item in items[:3]:
            if isinstance(item, dict):
                shown.append(", ".join(f"{key}={json.dumps(value, ensure_ascii=False)}" for key, value in item.items()))
            else:
                shown.append(json.dumps(item, ensure_ascii=False))
        more = f" (+{len(items) - 3} more)" if len(items) > 3 else ""
        parts.append(f"{label}: " + "; ".join(shown) + more)
    return "<br>".join(parts) if parts else "-"


def ending(run: RunView, times: dict[int, datetime]) -> str:
    last = run.steps[-1].index if run.steps else None
    words = "succeeded" if run.finished else "failed"
    how = STATUS_WORDS.get(run.status, run.status)
    where = at(times, last) if last is not None else "before step 1"
    detail = "" if run.finished else f": {how}" + (f" ({run.message[:160]})" if run.message else "")
    return f"**{words}** at {where}{detail}"


def data_finding(run: RunView) -> str:
    """What the app's run stored, compared with the website's, whether or not the run finished: "same", "nothing
    stored" (only missing entries), or "wrong value" (an entry stored with a different field: the bug's kind of
    difference). A run that stopped early can still have stored a wrong value (waterfly-413, 2026-12-06)."""
    if run.verdict == "PARITY_OK":
        return "same"
    paths = [d.split(":", 2)[1].strip() for d in run.differences if d.count(":") >= 2]
    if any(not path.endswith("length") for path in paths):
        return "wrong value"
    if paths:
        return "nothing stored" if run.verdict == "TARGET_INCOMPLETE" else "missing entries"
    return "-"


def verdict_text(key: str, run: RunView, log: str) -> str:
    if key == "website":
        return "the reference"
    text = run.verdict
    if run.differences:
        text += ": " + "; ".join(run.differences)[:300]
    if _REPLAY_SAME in log:
        text += "; the replay without the LLM stored the same difference again"
    elif _REPLAY_OTHER in log:
        text += "; the replay without the LLM stored other data"
    return text


def field(bug_md: str, name: str) -> str:
    match = re.search(rf"^- {re.escape(name)}:\s*(.+)$", bug_md, re.M)
    return match.group(1).strip() if match else ""


def section(bug_md: str, title: str) -> str:
    match = re.search(rf"^## {re.escape(title)}[^\n]*\n(.*?)(?=^## |\Z)", bug_md, re.S | re.M)
    return match.group(1).strip() if match else ""


def readme(slug: str, bug_md: str, runs: dict[str, RunView], evidence: dict[str, Path], logs: dict[str, str],
           journey: str, max_steps: int, memory_lines: int, findings: dict[str, str] | None = None) -> str:
    title = bug_md.splitlines()[0].lstrip("# ").strip() if bug_md.strip() else slug
    times = {key: step_times(log, journey) for key, log in logs.items()}
    uses = {key: llm_use(log, journey) for key, log in logs.items()}
    rows: list[list[str]] = []
    rows.append(["**What the agent got**", "the task", "the task",
                 f"the task + the website guide ({memory_lines} available lines)"])
    checkpoints = parse_checkpoints(bug_md)
    if checkpoints:
        rows.append(["**Checkpoints of the task**", "", "", ""])
        reached = {key: checkpoint_steps(runs[key], evidence[key],
                                         [point.web if key == "website" else point.app for point in checkpoints])
                   for key, _ in COLUMNS}
        for number, point in enumerate(checkpoints, start=1):
            cells = [f"{number}. {point.label}"]
            for key, _name in COLUMNS:
                rule = point.web if key == "website" else point.app
                cells.append("-" if rule == "-" else at(times[key], reached[key][number - 1]))
            rows.append(cells)
    rows.append(["**How it ended**"] + [ending(runs[key], times[key]) for key, _ in COLUMNS])
    rows.append(["**Totals**", "", "", ""])
    rows.append([f"Steps used (limit {max_steps})"] + [str(len(runs[key].steps)) for key, _ in COLUMNS])

    def use(key: str, part: int) -> str:
        found = uses[key]
        return f"{found[part]:,}" if found else "-"

    rows.append(["LLM calls (one per step)"] + [use(key, 0) for key, _ in COLUMNS])
    rows.append(["Tokens sent to the LLM"] + [use(key, 1) for key, _ in COLUMNS])
    rows.append(["Tokens received from the LLM"] + [use(key, 2) for key, _ in COLUMNS])
    per_step = []
    for key, _ in COLUMNS:
        found = uses[key]
        per_step.append(f"{found[1] // max(found[0], 1):,}" if found else "-")
    rows.append(["Tokens sent per step, on average"] + per_step)
    rows.append(["**Result**", "", "", ""])
    states = {key: json.loads((evidence[key] / "state_after.json").read_text(encoding="utf-8"))
              if (evidence[key] / "state_after.json").is_file() else {} for key, _ in COLUMNS}
    rows.append(["Saved on the server"] + [saved_text(states[key]) for key, _ in COLUMNS])
    rows.append(["Tool's verdict"] + [verdict_text(key, runs[key], logs[key]) for key, _ in COLUMNS])
    rows.append(["Stored compared with the website (finished or not)", "(reference)"]
                + [data_finding(runs[key]) for key in ("alone", "memory")])
    rows.append(["Reported bug signature matched?", "(reference)",
                 (findings or {}).get("alone", "unconfirmed"), (findings or {}).get("memory", "unconfirmed")])

    table = ["| | Website | APK alone | APK with website memory |", "|---|---|---|---|"]
    table += ["| " + " | ".join(cell.replace("|", "/") for cell in row) + " |" for row in rows]

    run_names = {key: runs[key].folder.parents[1].name for key, _ in COLUMNS}
    goal_file = evidence["alone"] / "goal.txt"
    goal = goal_file.read_text(encoding="utf-8").strip() if goal_file.is_file() else section(bug_md, "Neutral goal")
    symptom = section(bug_md, "Symptom on the server (one sentence)") or section(bug_md, "Symptom on the server")
    lines = [
        f"# {title}",
        "",
        f"- Report: {field(bug_md, 'Report') or '(see bug.md)'}",
        f"- The fix: {field(bug_md, 'Fixed in release') or field(bug_md, 'The fix') or '(see bug.md)'}",
        f"- App before the fix: {field(bug_md, 'APK before fix') or '(see apk-before.txt)'}",
        f"- Server: {field(bug_md, 'Server version') or '(see app.txt)'}",
        f"- Symptom on the server: {symptom or '(see bug.md)'}",
        "",
        "Word for word: [bug-report.txt](bug-report.txt). The journey line by line: [journey.txt](journey.txt). The bug",
        "record: [bug.md](bug.md).",
        "",
        "## The task (the same for every test, word for word)",
        "",
        f"> {goal}",
        "",
        "## Everything in one table",
        "",
        "Each cell with a step: the step number, and in brackets the time since step 1 (minutes:seconds).",
        "",
        *table,
        "",
        "\"Saved on the server\" is what the tool read from the server's API after the run, not from the screen.",
        "Tokens and times count the journey only, not the sign-in before it. One run per test.",
        "",
        "## Where to see each test",
        "",
        "| | Website | APK alone | APK with website memory |",
        "|---|---|---|---|",
        f"| Run folder | results/{slug}/runs/{run_names['website']} | results/{slug}/runs/{run_names['alone']} | "
        f"results/{slug}/runs/{run_names['memory']} |",
        "| Screenshots, every step | [2-website/](tests/screenshots/2-website/) | [1-apk-alone/](tests/screenshots/1-apk-alone/) | "
        "[3-apk-with-memory/](tests/screenshots/3-apk-with-memory/) |",
        "| Recording (tests/recordings/, not in git) | `2-website.webm` | `1-apk-alone-part*.mp4` | "
        "`3-apk-with-memory-part*.mp4` |",
        "| Log | [1-website-run-log.txt](logs/2-website-memory-apk/1-website-run-log.txt) | "
        "[run-log.txt](logs/1-apk-alone/run-log.txt) | "
        "[2-apk-with-memory-run-log.txt](logs/2-website-memory-apk/2-apk-with-memory-run-log.txt) |",
        "| Steps, one entry each | [1-website-steps.txt](logs/2-website-memory-apk/1-website-steps.txt) | "
        "[steps.txt](logs/1-apk-alone/steps.txt) | "
        "[2-apk-with-memory-steps.txt](logs/2-website-memory-apk/2-apk-with-memory-steps.txt) |",
        "| What the agent was given | the task | the task | the task + [the memory](memory/what-the-apk-agent-gets.txt) |",
        "",
        "## What is in this folder",
        "",
        "```text",
        "README.md            this page (written by scripts/make_bug_folder.py from the three runs)",
        "bug.md               the bug record: report, fix, versions, symptom, neutral goal, checkpoints",
        "bug-report.txt       the report and its comments, word for word",
        "journey.txt          the task, the app path line by line, the website path, what is passed to the app",
        "app.txt              the app, the server, the API, the account",
        "apk-before.txt       the APK with the bug (version, SHA-256, link); apk-after.txt the fixed one",
        "apk/                 the APK used (not in git) and apk.txt",
        "llm-prompt/          the LLM's fixed instructions (the same for every test) and step 1's prompt of each test",
        "memory/              what the website did, and exactly what the APK agent was given",
        "logs/                1-apk-alone/ and 2-website-memory-apk/: the run logs and one entry per step",
        "tests/               recordings/ (not in git) and screenshots/: every step, annotated",
        "summary.json         the numbers of the three runs",
        "```",
        "",
    ]
    return "\n".join(lines)


def first_signature(reference: RunRecord, run: RunRecord, folder: Path, signature: dict) -> dict | None:
    """Earliest sampled state consistent with the final signature, after its required action."""
    timing_file = folder / "steps.jsonl"
    if not timing_file.is_file():
        return None
    times = {item["step"]: item.get("observed_at") for line in timing_file.read_text(encoding="utf-8").splitlines()
             if line and (item := json.loads(line))}
    steps = []
    for step in run.steps:
        steps.append({"target": step.target, "error": step.error, "action": step.action})
        path = folder / "steps" / f"step-{step.index:02d}-state.json"
        if not path.is_file() or not times.get(step.index):
            continue
        state = json.loads(path.read_text(encoding="utf-8"))
        differences = [vars(d) for d in diff_states(reference.state_after, state)]
        if target_found("STATE_MISMATCH", differences, signature, steps) == "yes":
            elapsed = datetime.fromisoformat(times[step.index]) - datetime.fromisoformat(run.started_at)
            return {"step": step.index, "seconds": round(elapsed.total_seconds(), 2)}
    return None


def bug_point(run: RunRecord, folder: Path, live: LiveSignature) -> dict | None:
    """The first step whose stored data shows the reported bug by the live rules (bugsign.py, the same rules that end
    a run there), with the seconds and the LLM tokens (input + output) from the run's start to that step. None: the
    bug never showed. Tokens are None for runs recorded before steps.jsonl counted them."""
    states = {}
    for step in run.steps:
        path = folder / "steps" / f"step-{step.index:02d}-state.json"
        if path.is_file():
            states[step.index] = json.loads(path.read_text(encoding="utf-8"))
    steps = [{"index": step.index, "action": step.action, "target": step.target, "error": step.error}
             for step in run.steps]
    index = first_match(live, steps, states, run.state_before)
    late = None
    if index is None and run.versions.get("bug_shown_at"):
        # Seen by the tool's reading after the run's last step (bug_wait_s: the data reached the server later).
        index, late = int(run.versions["bug_shown_at"]), run.versions.get("bug_shown_s")
    return None if index is None else _point(run, folder, index, late)


def crash_point(run: RunRecord, folder: Path, words: tuple[str, ...]) -> dict | None:
    """The step at which the app closed with the reported crash; None: it did not, or it closed with another one."""
    if run.status != CRASHED or not run.steps or not all(word in (run.crash or "") for word in words):
        return None
    point = _point(run, folder, run.steps[-1].index, None)
    if point["seconds"] is None and run.started_at and run.finished_at:  # the screen after the crash was never read
        elapsed = datetime.fromisoformat(run.finished_at) - datetime.fromisoformat(run.started_at)
        point["seconds"] = round(elapsed.total_seconds(), 2)
    return point


def _point(run: RunRecord, folder: Path, index: int, late: str | None) -> dict:
    """A step of a run with the seconds and the tokens from the run's start to it."""
    entry: dict = {}
    timing_file = folder / "steps.jsonl"
    if timing_file.is_file():
        for line in timing_file.read_text(encoding="utf-8").splitlines():
            if line.strip() and (item := json.loads(line)).get("step") == index:
                entry = item
    seconds = None
    if late is not None:
        seconds = round(float(late), 2)
    elif entry.get("observed_at") and run.started_at:
        elapsed = datetime.fromisoformat(entry["observed_at"]) - datetime.fromisoformat(run.started_at)
        seconds = round(elapsed.total_seconds(), 2)
    used = entry.get("llm_so_far") or {}
    tokens = int(used.get("input_tokens", 0)) + int(used.get("output_tokens", 0)) if used else None
    return {"step": index, "seconds": seconds, "tokens": tokens}


def model_settings(said: str | None) -> str | None:
    """A run's model settings without the account that answered: each of a bug's runs uses another one of the same model on
    purpose (PARITY_MUSE_GATEWAYS, run_long_journeys.py). Any other address is a difference."""
    for gateway in os.environ.get("PARITY_MUSE_GATEWAYS", "").split():
        said = said and re.sub(rf" at {re.escape(gateway)}(?=,|$)", " at a Muse account", said)
    return said and re.sub(r"x-muse-hold, ", "", said)


def check_report_pair(records: dict[str, RunRecord], evidence: dict[str, Path]) -> None:
    """Reject mismatched artifacts before publishing evidence as a paired report trial."""
    goal_batch = any(run.versions.get("batch_goal") for run in records.values())
    if not goal_batch and not any(run.versions.get("task") == "report" for run in records.values()):
        return  # Historical goal-based runs can still be exported.
    alone, web, guided = records["alone"], records["website"], records["memory"]
    protocol = "goal" if goal_batch else "report"
    if any(run.versions.get("task") != protocol or not run.run_tag for run in records.values()):
        raise ValueError("mixed task protocols or missing run identifiers")
    if goal_batch:
        if len({run.versions.get("batch_goal") for run in records.values()}) != 1:
            raise ValueError("the three agents received different goal templates")
    elif len({run.goal.removesuffix(f"{run.run_tag}.") for run in records.values()}) != 1:
        raise ValueError("the three agents received different issue reports")
    if alone.versions.get("app") != guided.versions.get("app") or alone.versions.get("code") != guided.versions.get("code"):
        raise ValueError("APK version or harness code changed between APK runs")
    loaded = json.loads((evidence["memory"] / "reference.json").read_text(encoding="utf-8"))
    if loaded.get("run_tag") != web.run_tag:
        raise ValueError("the guided APK used a different website run")
    if (evidence["alone"] / "reference.json").exists():
        raise ValueError("the APK-alone run had a website reference")
    metadata = [json.loads((evidence[key].parents[1] / "run.json").read_text(encoding="utf-8"))
                for key in ("alone", "memory")]
    if [entry.get("memory") for entry in metadata] != ["none", "full"]:
        raise ValueError("APK runs used unexpected memory levels")
    if model_settings(metadata[0].get("llm")) != model_settings(metadata[1].get("llm")):
        raise ValueError("model settings changed between APK runs")
    from parity.report_hints import HEADING as SHEET
    from parity.report_memory import HEADING, usable_report
    memory = evidence["memory"] / "memory-given.txt"
    lines = memory.read_text(encoding="utf-8").splitlines() if memory.is_file() else []
    # The sheet is made from any website run with steps, also where the run's data does not show what it saved (Trackhop's
    # sync into a playlist of another name); the older block needs a stored change.
    delivered = lines[:1] == [SHEET] or lines[:1] == [HEADING] and usable_report(web, task=protocol)
    # The lines given are the proof of delivery. A decision count of 0 is a run that ended before its first
    # decision (a policy error, a crash at the start): that is the arm's result, not a missing memory, and
    # refusing the folder lost the whole bug (transdroid-618, 2026-12-29).
    if not delivered or len(lines) < 2 or not any(line.strip() for line in lines[1:]):
        raise ValueError("no verified website memory delivered to the guided APK")


def make(slug: str, website_run: str, alone_run: str, memory_run: str, journey: str | None = None,
         output_dir: Path | None = None, folder: Path | None = None) -> dict:
    """`folder`: where to write (one repeat of a batch: <output>/<slug>/repeat-2); default <output or dataset>/<slug>."""
    results = output_dir or ROOT / "results"
    folder = folder or (output_dir or DATASET) / slug
    if output_dir:
        folder.mkdir(parents=True, exist_ok=True)
        for name in KEEP:
            source = DATASET / slug / name
            if source.is_file() and source.resolve() != (folder / name).resolve():
                shutil.copyfile(source, folder / name)
    bug_md = (folder / "bug.md").read_text(encoding="utf-8")
    config_dir = ROOT / "config" / slug
    service = tomllib.loads((config_dir / "service.toml").read_text(encoding="utf-8"))
    journeys = tomllib.loads((config_dir / "journeys.toml").read_text(encoding="utf-8")).get("journey", [])
    journey = journey or journeys[0]["id"]
    android = service["android"]
    apk = expand_path(android["apk"])
    evidence = {"website": evidence_folder(slug, website_run, journey, results),
                "alone": evidence_folder(slug, alone_run, journey, results),
                "memory": evidence_folder(slug, memory_run, journey, results)}
    records = {key: RunRecord.from_dict(json.loads((path / "record.json").read_text(encoding="utf-8")))
               for key, path in evidence.items()}
    check_report_pair(records, evidence)
    summary = build_folder(slug, journey, website_run, alone_run, memory_run, apk, android.get("apk_url", ""), folder, results=results)
    runs = {key: load_run(path) for key, path in evidence.items()}
    logs = {key: (results / slug / "runs" / run / "log.txt").read_text(encoding="utf-8")
            for key, run in (("website", website_run), ("alone", alone_run), ("memory", memory_run))}
    memory_file = evidence["memory"] / "memory-given.txt"
    memory_lines = len(memory_file.read_text(encoding="utf-8").splitlines()) if memory_file.is_file() else 0
    max_steps = int(service.get("limits", {}).get("max_steps", 0))
    ref = records["website"]
    signature = load_signature(ROOT, slug)
    # Report mode: the agents chose their own values, so the bug is found by the live rules on each APK run's own
    # data (the rules that end the run there), not by a difference from the website's values.
    live = load_live(ROOT, slug) if ref.versions.get("task") == "report" else None
    crash = load_crash(ROOT, slug)
    findings = {}
    points: dict[str, dict | None] = {}
    for key in ("alone", "memory"):
        verdict = compare(journey, ref, records[key])
        runs[key].verdict = verdict.kind
        runs[key].differences = [d.describe() for d in verdict.differences]
        summary["runs"][key]["verdict"] = verdict.kind
        # Final probe values can retain the signature even if the agent subsequently exhausted its steps.
        kind = "STATE_MISMATCH" if verdict.kind == "TARGET_INCOMPLETE" and verdict.differences else verdict.kind
        if live is not None or crash:
            points[key] = (crash_point(records[key], evidence[key], crash) if crash else
                           bug_point(records[key], evidence[key], live))
            findings[key] = "yes" if points[key] else "no"
        elif signature is None:
            findings[key] = "unconfirmed"
        elif verdict.kind == "PARITY_OK" and records[key].status == "completed":
            findings[key] = "no"
        else:
            findings[key] = target_found(kind, verdict.to_dict()["differences"], signature, records[key].to_dict()["steps"])
    summary["bug_rule"] = "crash" if crash else "live" if live is not None else ("reference" if signature else "none")
    summary["first_signature"] = points if live is not None or crash else {
        key: first_signature(ref, records[key], evidence[key], signature)
        if findings[key] == "yes" and signature else None for key in ("alone", "memory")}
    summary["target_found"] = findings
    summary["protocol"] = "report" if ref.versions.get("task") == "report" else "goal"
    text = readme(slug, bug_md, runs, evidence, logs, journey, max_steps, memory_lines, findings)
    metrics = {}
    for key, record in records.items():
        seconds = (datetime.fromisoformat(record.finished_at) - datetime.fromisoformat(record.started_at)).total_seconds()
        usage = llm_use(logs[key], journey)
        metrics[key] = {"steps": len(record.steps), "seconds": round(seconds, 2),
                        "tokens": usage[1] + usage[2] if usage and (usage[1] or usage[2]) else None}
    summary["journey_cost"] = metrics
    if live is not None:
        from parity.report_hints import website_memory
        summary["website_memory"] = website_memory(ref)
        if summary["website_memory"] != "full":
            text += ("\nThe website run did not finish the report. " + (
                "The app had what it left.\n" if summary["website_memory"] == "partial" else "It left nothing, so the app had no memory.\n"))
    delivery = records["memory"].versions
    if "guide_decisions" in delivery:
        summary["guide_delivery"] = dict(decisions=int(delivery["guide_decisions"]), chars=int(delivery["guide_chars"]))
        if "report_hints_available" in delivery:
            counts = {k: int(delivery["report_" + k]) for k in
                      ("guided", "hints_available", "local_used", "local_available", "local_matched")}
            counts["steps"] = metrics["memory"]["steps"]
            counts["model_decisions"] = sum(s.source == "llm" for s in records["memory"].steps)
            summary["guide_delivery"].update(counts)
            text += (f"\nHints sent / available {counts['guided']} / {counts['hints_available']}. "
                     f"Local actions used / available {counts['local_used']} / {counts['local_available']}. "
                     f"Local effects matched {counts['local_matched']}.\n")
        text += (f"\nThe guided APK received website memory on {delivery['guide_decisions']} decisions "
                 f"({delivery['guide_chars']} characters across all prompts).\n")
    text += "\n## Journey cost\n\n| Run | Steps | Input + output tokens | Elapsed seconds |\n|---|---:|---:|---:|\n"
    for key, label in (("alone", "APK alone"), ("website", "Website"), ("memory", "APK with website memory")):
        cost = metrics[key]
        tokens = cost["tokens"] if cost["tokens"] is not None else "unavailable"
        text += f"| {label} | {cost['steps']} | {tokens} | {cost['seconds']:.2f} |\n"
    text += "\nFirst step whose stored data shows the reported bug (steps, seconds and tokens to it):\n"
    for key, first in summary["first_signature"].items():
        if first:
            seconds = f"{first['seconds']:.2f} seconds" if first.get("seconds") is not None else "time unknown"
            tokens = f", {first['tokens']} tokens" if first.get("tokens") is not None else ""
            result = f"step {first['step']}, {seconds}{tokens}"
        else:
            result = "the bug did not show"
        text += f"\n- {key}: {result}"
    if output_dir:
        text = text.replace(f"results/{slug}/runs/", "runs/")
    (folder / "README.md").write_bytes((text + "\n").encode("utf-8"))
    points = parse_checkpoints(bug_md)
    reached = {key: checkpoint_steps(runs[key], evidence[key],
                                     [point.web if key == "website" else point.app for point in points])
               for key, _ in COLUMNS}
    summary["checkpoints"] = {point.label: {key: reached[key][number] for key, _ in COLUMNS}
                              for number, point in enumerate(points)}
    summary["llm_use"] = {key: llm_use(logs[key], journey) for key, _ in COLUMNS}
    summary["data"] = {key: data_finding(runs[key]) for key in ("alone", "memory")}
    (folder / "summary.json").write_bytes((json.dumps(summary, indent=2) + "\n").encode("utf-8"))
    return summary



def make_memory_only(slug: str, website_run: str, memory_run: str, journey: str | None = None,
                     output_dir: Path | None = None, folder: Path | None = None) -> dict:
    """Summary for a memory-only rerun: website reference plus APK with memory, no alone arm.

    Same verdict and found rules as make(), for the memory arm only. Nothing is invented for the
    alone arm; its keys are simply absent, and the summary says memory_only."""
    results = output_dir or ROOT / "results"
    folder = folder or (output_dir or DATASET) / slug
    if output_dir:
        folder.mkdir(parents=True, exist_ok=True)
        for name in KEEP:
            source = DATASET / slug / name
            if source.is_file() and source.resolve() != (folder / name).resolve():
                shutil.copyfile(source, folder / name)
    config_dir = ROOT / "config" / slug
    journeys = tomllib.loads((config_dir / "journeys.toml").read_text(encoding="utf-8")).get("journey", [])
    journey = journey or journeys[0]["id"]
    evidence = {"website": evidence_folder(slug, website_run, journey, results),
                "memory": evidence_folder(slug, memory_run, journey, results)}
    records = {key: RunRecord.from_dict(json.loads((path / "record.json").read_text(encoding="utf-8")))
               for key, path in evidence.items()}
    ref, record = records["website"], records["memory"]
    verdict = compare(journey, ref, record)
    signature = load_signature(ROOT, slug)
    live = load_live(ROOT, slug) if ref.versions.get("task") == "report" else None
    kind = "STATE_MISMATCH" if verdict.kind == "TARGET_INCOMPLETE" and verdict.differences else verdict.kind
    crash = load_crash(ROOT, slug)
    point = (crash_point(record, evidence["memory"], crash) if crash else
             bug_point(record, evidence["memory"], live) if live is not None else None)
    if live is not None or crash:
        found = "yes" if point else "no"
    elif signature is None:
        found = "unconfirmed"
    elif verdict.kind == "PARITY_OK" and record.status == "completed":
        found = "no"
    else:
        found = target_found(kind, verdict.to_dict()["differences"], signature, record.to_dict()["steps"])
    first = point if live is not None or crash else (
        first_signature(ref, record, evidence["memory"], signature) if found == "yes" and signature else None)
    summary = {"slug": slug, "journey": journey, "memory_only": True,
               "protocol": "report" if ref.versions.get("task") == "report" else "goal",
               "bug_rule": "crash" if crash else "live" if live is not None else ("reference" if signature else "none"),
               "runs": {}, "journey_cost": {}, "llm_use": {},
               "target_found": {"memory": found}, "first_signature": {"memory": first}}
    for key, run in (("website", website_run), ("memory", memory_run)):
        rec = records[key]
        log = (results / slug / "runs" / run / "log.txt").read_text(encoding="utf-8")
        usage = llm_use(log, journey)
        seconds = (datetime.fromisoformat(rec.finished_at) - datetime.fromisoformat(rec.started_at)).total_seconds()
        summary["runs"][key] = {"run": run, "ended": rec.status, "steps": len(rec.steps),
                                "verdict": "reference" if key == "website" else verdict.kind}
        summary["journey_cost"][key] = {"steps": len(rec.steps), "seconds": round(seconds, 2),
                                        "tokens": usage[1] + usage[2] if usage and (usage[1] or usage[2]) else None}
        summary["llm_use"][key] = usage
    if live is not None:
        from parity.report_hints import website_memory
        summary["website_memory"] = website_memory(ref)
    (folder / "summary.json").write_bytes((json.dumps(summary, indent=2) + "\n").encode("utf-8"))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--slug", required=True)
    parser.add_argument("--website-run", required=True)
    parser.add_argument("--alone-run", required=True)
    parser.add_argument("--memory-run", required=True)
    parser.add_argument("--journey", default=None)
    args = parser.parse_args()
    summary = make(args.slug, args.website_run, args.alone_run, args.memory_run, args.journey)
    print(json.dumps({key: (value["ended"], value["steps"], value["verdict"])
                      for key, value in summary["runs"].items()}, indent=1))
    print("checkpoints:", json.dumps(summary["checkpoints"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
