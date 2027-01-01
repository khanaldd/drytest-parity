"""One bug with another published tool, under the conditions of our own runs (docs/other-tools.md).

  run_other_tool.py <rebl|gui-explorer|scengen|reasoningbank> <bug> --output-dir results/actions [--recorded <folder>]

Each run starts on a server that is reset and with the app as newly installed. tool-result.json has the outcome by the same bug
rule as ours, with the steps, seconds and tokens up to it, and apart from them what went before: the sign-in, GUI-explorer's
exploration, ReasoningBank's memory step."""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts"), str(ROOT / "scripts" / "other_tools")]

from run_long_journeys import JOURNEY_RESULT, MODEL_LOST, Batch, case_mode, phone_lost, run_folder  # noqa: E402

TOOLS = ("rebl", "gui-explorer", "scengen", "reasoningbank")
RUN_S = {"explore": 4 * 3600, "test": 3 * 3600}
ATTEMPTS = 2


def outcome(results: Path, bug: str, run: str) -> dict:
    """What one recorded run comes to. The bug rule is asked again on the record, as for our own runs."""
    from make_bug_folder import bug_point, crash_point
    from parity.bugsign import load_crash, load_live
    from parity.models import RunRecord

    folder = next((results / bug / "runs" / run / "test-android").glob("*/record.json")).parent
    record = RunRecord.from_dict(json.loads((folder / "record.json").read_text(encoding="utf-8")))
    crash, live = load_crash(ROOT, bug), load_live(ROOT, bug)
    point = crash_point(record, folder, crash) if crash else bug_point(record, folder, live) if live else None
    said = record.versions
    look = point is None and live is not None and not crash and data_alone(record, folder, live)
    seconds = (datetime.fromisoformat(record.finished_at) - datetime.fromisoformat(record.started_at)).total_seconds()
    used = record.usage
    return {"run": run, "status": record.status, "message": record.message, "found": point is not None, "at": point, "look_by_hand": look,
            "steps": len(record.steps), "seconds": round(seconds, 1),
            "tokens": int(used.get("input_tokens", 0)) + int(used.get("output_tokens", 0)), "calls": int(used.get("calls", 0)),
            "failed_steps": sum(1 for step in record.steps if step.error),
            "sign_in": {key: said[f"sign_in_{key}"] for key in ("status", "steps", "s", "tokens") if f"sign_in_{key}" in said},
            "bug_shown_before_tool": said.get("bug_shown_before_tool") == "1"}


def data_alone(record, folder: Path, live) -> bool:
    """Whether the stored data shows the bug without the steps that the rule asks for. The rule knows those steps by the names our
    driver gives the controls; if a tool's record should lack one, its run has to be looked at by hand."""
    from parity.bugsign import BugWatch

    states = [(step, folder / "steps" / f"step-{step.index:02d}-state.json") for step in record.steps]
    states = [(step, json.loads(path.read_text(encoding="utf-8"))) for step, path in states if path.is_file()]
    bare = replace(live, after=(), other_ways=(), never=(),
                   others=tuple(replace(rule, after=(), other_ways=(), never=()) for rule in live.others))
    watch = BugWatch(bare, record.state_before or {}, settle_s=0)
    return any(watch.after_step([step], state) is not None for step, state in states)


def one_run(batch: Batch, bug: str, results: Path, phase: str, label: str) -> dict:
    """One run on a clean server; once more when the phone, the model or the sign-in failed, never for the tool's own result."""
    last = ""
    for attempt in range(1, ATTEMPTS + 1):
        if batch.look_at_phone() is False:
            return {"problem": "the phone did not answer after its restart"}
        if problem := batch.server(bug, reset=True):
            return {"problem": problem}
        batch.say(f"{bug}: {label}" + (f", attempt {attempt}: {last}" if attempt > 1 else ""))
        code, output = batch.command(["./app.sh", bug, "--apk", "before", "--no-replay", "--memory", "none", "--baseline"],
                                     RUN_S[phase])
        run = run_folder(output)
        if not run or not JOURNEY_RESULT.search(output):
            last = f"no record of the run (exit {code})"
            continue
        ends = re.findall(r"journey ended: .*", output)
        if MODEL_LOST.search(output) or phone_lost(output) or (ends and ends[-1].startswith("journey ended: env_error")):
            last = (ends[-1] if ends else "the phone or the model was lost")[:300]
            continue
        made = outcome(results, bug, run)
        if made["status"] == "policy_error" and not made["steps"]:  # it never began: a fault of the setup, not a result
            last = made["message"][:300]
            continue
        return made
    return {"problem": last}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("tool", choices=TOOLS)
    parser.add_argument("bug")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results" / "other-tools")
    parser.add_argument("--recorded", type=Path, help="reasoningbank: the unpacked result with the bug's website run")
    args = parser.parse_args()
    results = args.output_dir.resolve()
    results.mkdir(parents=True, exist_ok=True)
    batch = Batch(ROOT, results / f"other-tool-{datetime.now():%Y%m%d-%H%M%S}.log", fresh=True, blank=True, output_dir=results)
    batch.env.update(PARITY_TASK=case_mode(ROOT, args.bug), PARITY_LONG_GOAL="0", PARITY_SHARE_PATHS="off",
                     PARITY_PROGRESS="actions", PARITY_RESULTS=str(results), PARITY_TOOL="", PARITY_BANK_FILE="")
    made: dict = {"tool": args.tool, "bug": args.bug}
    place = results / args.bug
    place.mkdir(parents=True, exist_ok=True)
    if args.tool == "reasoningbank":
        bank = place / "reasoningbank.md"
        if args.recorded is None:
            parser.error("reasoningbank needs --recorded")
        done = subprocess.run([sys.executable, str(ROOT / "scripts/other_tools/bank.py"), str(args.recorded), args.bug, str(bank)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
        output = done.stdout + done.stderr
        batch.say(output.strip()[-2000:])
        if done.returncode == 0:
            batch.env["PARITY_BANK_FILE"] = str(bank)
            made["memory"] = {k: v for k, v in json.loads(bank.with_suffix(".json").read_text(encoding="utf-8")).items()
                              if k not in ("items", "thoughts")}
        else:
            made["problem"] = f"no memory items: {output.strip().splitlines()[-1:]}"
    else:
        batch.env["PARITY_TOOL"] = args.tool
    begun = time.monotonic()
    try:
        if args.tool == "gui-explorer":
            batch.env.update(PARITY_KNOWLEDGE=str(place / "knowledge"), PARITY_TOOL_PHASE="explore")
            made["exploration"] = one_run(batch, args.bug, results, "explore", "GUI-explorer explores the app")
            if "problem" in made["exploration"] or not (place / "knowledge" / "knowledge_data.pkl").is_file():
                made["problem"] = f"the exploration left nothing: {made['exploration'].get('problem') or made['exploration']['message']}"
            batch.env["PARITY_TOOL_PHASE"] = "test"
        if "problem" not in made:
            made.update(one_run(batch, args.bug, results, "test", f"{args.tool} gets the report"))
    finally:
        if (ROOT / "docker" / args.bug / "compose.yml").is_file():
            batch.command(["./servers.sh", "down", args.bug], 600)
    made["machine_minutes"] = round((time.monotonic() - begun) / 60, 1)
    (place / "tool-result.json").write_text(json.dumps(made, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if "problem" in made:
        print(f"RESULT {args.bug} {args.tool}: no result: {made['problem']}")
        return 1
    at = made["at"] or {}
    print(f"RESULT {args.bug} {args.tool}: " + (
        f"bug shown at step {at.get('step')}, {at.get('seconds')} s, {at.get('tokens')} tokens" if made["found"] else
        f"bug not shown in {made['steps']} steps, {made['seconds']} s, {made['tokens']} tokens")
        + (" LOOK BY HAND: the data shows it" if made["look_by_hand"] else "") + f" ({made['status']}: {made['message'][:200]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
