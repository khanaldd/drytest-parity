"""Build a motivation folder from three runs of one journey: the APK alone, the website, the APK with memory.

    python scripts/make_motivation_folder.py --site gitnex-1610 --journey open-commits \
        --website-run run1 --alone-run run2 --memory-run run3 --apk <path to the apk> --out motivation

The folder (README.md, bug-report.txt and journey.txt are kept if they are already there):

    apk/                    the APK and apk.txt (version, SHA-256, where it came from)
    llm-prompt/             the fixed instructions (the same for every test) and the first step's prompt of each test
    memory/                 what the website run did, and what is passed to the APK agent
    logs/1-apk-alone/       the run log of the APK alone, and one line per step
    logs/2-website-memory-apk/   the website run log, then the APK-with-memory run log, and their steps
    tests/recordings/       1-apk-alone-partN.mp4, 2-website.webm, 3-apk-with-memory-partN.mp4
    tests/screenshots/1-apk-alone/, 2-website/, 3-apk-with-memory/   every step, annotated
    summary.json            the numbers of the three runs (read by README.md's author)

Local paths and the private Muse chat addresses are taken out of the logs. The password and the token are
already blanked by the tool.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from parity.journey_report import (  # noqa: E402
    STATUS_WORDS,
    RunView,
    _mark,
    annotate,
    bottleneck,
    load_run,
)

SEGMENT_S = 170  # length of one screen recording piece (ScreenRecorder.SEGMENT_S)
_STEP_LINE = re.compile(r"^(\d\d:\d\d:\d\d)\s+\[(?:web|android)\] (\S+)\s+step (\d+): ")


def evidence_folder(site: str, run: str, journey: str, results: Path | None = None) -> Path:
    """The journey's evidence; of a journey that was tried again (`-attempt2`, runs.journey_dir), the last try, which gave
    the run its verdict. Until 2026-12-23 the lost first try was counted, with 0 steps (trackhop-96)."""
    base = (results or ROOT / "results") / site / "runs" / run
    found = sorted(base.glob(f"*/{journey}/record.json"))
    if not found:
        raise SystemExit(f"no evidence of journey '{journey}' in results/{site}/runs/{run}")
    first = found[0].parent
    again = [p.parent for p in first.parent.glob(f"{journey}-attempt*/record.json") if p.parent.name.rpartition("-attempt")[2].isdigit()]
    return max(again, key=lambda p: int(p.name.rpartition("-attempt")[2]), default=first)


def clean(text: str) -> str:
    """A log without local paths or private chat addresses."""
    lines = []
    for line in text.splitlines():
        if "muse.ai/thread" in line:
            continue
        line = line.replace(str(ROOT), "<project>").replace(str(Path.home()), "<home>")
        lines.append(line)
    return "\n".join(lines) + "\n"


def step_times(log: str, journey: str) -> dict[int, datetime]:
    """When each step of the journey was logged (a step is logged once it has been done).

    Only the journey's own lines count (not the sign-in's 'android-login  step N'), and only the first time a
    step number appears: after a differing run, the replay logs the same step numbers again."""
    times: dict[int, datetime] = {}
    for line in log.splitlines():
        match = _STEP_LINE.match(line)
        if match and match.group(2) == journey and int(match.group(3)) not in times:
            times[int(match.group(3))] = datetime.strptime(match.group(1), "%H:%M:%S")
    return times


def recording_places(run: RunView, log: str) -> dict[int, str]:
    """Roughly where each step is in the run's screen recording: 'part 2, 1:05'. The recording starts when the
    app is started, a few seconds before step 1 is decided; the times are about right (a few seconds)."""
    times = step_times(log, run.folder.name)
    if 1 not in times or not run.steps:
        return {}
    first = run.steps[0]
    start = times[1] - timedelta(seconds=(first.llm_s or 0) + (first.act_s or 0) + 3)
    places = {}
    for step in run.steps:
        if step.index in times:
            offset = max(0, int((times[step.index] - start).total_seconds() - (step.act_s or 0)))
            part, inside = divmod(offset, SEGMENT_S)
            places[step.index] = f"part {part + 1}, {inside // 60}:{inside % 60:02d}"
    return places


def steps_text(run: RunView, places: dict[int, str]) -> str:
    rows = [f"Steps of: {run.label}", "One line per step: what the agent did, what happened, its own words.", ""]
    for step in run.steps:
        where = f"  [recording: {places[step.index]}]" if step.index in places else ""
        note = f"  ({', '.join(step.marks)})" if step.marks else ""
        rows.append(f"Step {step.index:2d}  {step.action}  ->  {step.result}{note}{where}")
        rows.append(f"          screen: {step.screen}")
        rows.append(f"          agent:  \"{step.intent}\"")
    return "\n".join(rows) + "\n"


def first_prompt(folder: Path) -> str:
    llm = folder / "steps" / "step-01-llm.json"
    if not llm.is_file():
        return "(no LLM exchange was recorded for step 1)\n"
    data = json.loads(llm.read_text(encoding="utf-8"))
    attempt = (data.get("attempts") or [{}])[0]
    return f"{attempt.get('prompt', '')}\n\n----- THE LLM'S REPLY -----\n{attempt.get('reply', '')}\n"


def copy_pictures(run: RunView, target: Path) -> int:
    target.mkdir(parents=True, exist_ok=True)
    count = 0
    for step in run.steps:
        if annotate(step, len(run.steps), run.platform, target / f"step-{step.index:02d}.jpg"):
            count += 1
    return count


def copy_recordings(folder: Path, target: Path, stem: str) -> list[str]:
    target.mkdir(parents=True, exist_ok=True)
    names = []
    webm = sorted(folder.glob("recording*.webm"))
    mp4 = sorted(folder.glob("recording*.mp4"))
    for path in webm:
        name = f"{stem}.webm" if len(webm) == 1 else f"{stem}-{path.stem}.webm"
        shutil.copyfile(path, target / name)
        names.append(name)
    for number, path in enumerate(mp4, start=1):
        name = f"{stem}-part{number}.mp4"
        shutil.copyfile(path, target / name)
        names.append(name)
    return names


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--site", required=True)
    parser.add_argument("--journey", required=True)
    parser.add_argument("--website-run", required=True)
    parser.add_argument("--alone-run", required=True)
    parser.add_argument("--memory-run", required=True)
    parser.add_argument("--apk", required=True)
    parser.add_argument("--apk-url", default="")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    summary = build_folder(args.site, args.journey, args.website_run, args.alone_run, args.memory_run,
                           Path(args.apk), args.apk_url, Path(args.out))
    print(json.dumps({k: (v["ended"], v["steps"], v["bottleneck"]) for k, v in summary["runs"].items()}, indent=1))
    print("recordings:", summary["recordings"])
    print("screenshots:", summary["screenshots"])
    return 0


def build_folder(site: str, journey: str, website_run: str, alone_run: str, memory_run: str, apk: Path,
                 apk_url: str, out: Path, results: Path | None = None) -> dict:
    """Write the folder's generated parts (everything but README.md, bug-report.txt and journey.txt) and
    return its summary (also written as summary.json)."""
    results = results or ROOT / "results"
    args = argparse.Namespace(site=site, journey=journey, website_run=website_run, alone_run=alone_run,
                              memory_run=memory_run, apk=str(apk), apk_url=apk_url)
    out.mkdir(parents=True, exist_ok=True)
    folders = {
        "alone": evidence_folder(args.site, args.alone_run, args.journey, results),
        "website": evidence_folder(args.site, args.website_run, args.journey, results),
        "memory": evidence_folder(args.site, args.memory_run, args.journey, results),
    }
    runs = {key: load_run(folder) for key, folder in folders.items()}
    finished = runs["memory"] if runs["memory"].finished else None
    _mark(runs["alone"], finished if not runs["alone"].finished else None)
    _mark(runs["memory"], None)
    _mark(runs["website"], None)
    logs = {key: (results / args.site / "runs" / run / "log.txt").read_text(encoding="utf-8")
            for key, run in (("alone", args.alone_run), ("website", args.website_run), ("memory", args.memory_run))}

    # apk/
    apk = Path(args.apk)
    (out / "apk").mkdir(exist_ok=True)
    shutil.copyfile(apk, out / "apk" / apk.name)
    digest = hashlib.sha256(apk.read_bytes()).hexdigest()
    (out / "apk" / "apk.txt").write_bytes((
        f"File:     {apk.name}\nApp:      {runs['alone'].app} (as the tested device reported it)\n"
        f"SHA-256:  {digest}\nSize:     {apk.stat().st_size} bytes\nFrom:     {args.apk_url or '-'}\n"
        "Install:  adb install <this file>   (the tool installs it by itself when another version is on the device)\n"
    ).encode("utf-8"))

    # llm-prompt/
    prompt_dir = out / "llm-prompt"
    prompt_dir.mkdir(exist_ok=True)
    system = folders["alone"] / "llm-system-prompt.txt"
    shutil.copyfile(system, prompt_dir / "1-fixed-instructions-same-for-every-test.txt")
    (prompt_dir / "2-step-1-prompt-apk-alone.txt").write_bytes(first_prompt(folders["alone"]).encode("utf-8"))
    (prompt_dir / "3-step-1-prompt-website.txt").write_bytes(first_prompt(folders["website"]).encode("utf-8"))
    (prompt_dir / "4-step-1-prompt-apk-with-memory.txt").write_bytes(first_prompt(folders["memory"]).encode("utf-8"))

    # memory/
    memory_dir = out / "memory"
    memory_dir.mkdir(exist_ok=True)
    shutil.copyfile(folders["memory"] / "memory-given.txt", memory_dir / "what-the-apk-agent-gets.txt")
    (memory_dir / "what-the-website-did.txt").write_bytes(steps_text(runs["website"], {}).encode("utf-8"))
    # A later website run can overwrite the current guide. Prefer this run's archived copy.
    stored = folders["website"].parents[1] / "memory" / f"{args.journey}.json"
    if not stored.is_file():
        stored = results / args.site / "memory" / f"{args.journey}.json"
    if stored.is_file():
        shutil.copyfile(stored, memory_dir / "memory-file-as-saved.json")

    # logs/
    alone_log = out / "logs" / "1-apk-alone"
    both_log = out / "logs" / "2-website-memory-apk"
    alone_log.mkdir(parents=True, exist_ok=True)
    both_log.mkdir(parents=True, exist_ok=True)
    places_alone = recording_places(runs["alone"], logs["alone"])
    places_memory = recording_places(runs["memory"], logs["memory"])
    (alone_log / "run-log.txt").write_bytes(clean(logs["alone"]).encode("utf-8"))
    (alone_log / "steps.txt").write_bytes(steps_text(runs["alone"], places_alone).encode("utf-8"))
    (both_log / "1-website-run-log.txt").write_bytes(clean(logs["website"]).encode("utf-8"))
    (both_log / "1-website-steps.txt").write_bytes(steps_text(runs["website"], {}).encode("utf-8"))
    (both_log / "2-apk-with-memory-run-log.txt").write_bytes(clean(logs["memory"]).encode("utf-8"))
    (both_log / "2-apk-with-memory-steps.txt").write_bytes(steps_text(runs["memory"], places_memory).encode("utf-8"))

    # tests/
    recordings = out / "tests" / "recordings"
    names = (copy_recordings(folders["alone"], recordings, "1-apk-alone")
             + copy_recordings(folders["website"], recordings, "2-website")
             + copy_recordings(folders["memory"], recordings, "3-apk-with-memory"))
    shots = out / "tests" / "screenshots"
    counts = {"1-apk-alone": copy_pictures(runs["alone"], shots / "1-apk-alone"),
              "2-website": copy_pictures(runs["website"], shots / "2-website"),
              "3-apk-with-memory": copy_pictures(runs["memory"], shots / "3-apk-with-memory")}

    summary = {"site": args.site, "journey": args.journey, "recordings": names, "screenshots": counts, "runs": {}}
    for key, run in runs.items():
        compare = finished if key == "alone" and not run.finished else None
        headline, details = bottleneck(run, compare, len(runs["website"].steps))
        summary["runs"][key] = {
            "run": run.folder.parents[1].name, "label": run.label, "status": run.status,
            "ended": STATUS_WORDS.get(run.status, run.status), "steps": len(run.steps), "verdict": run.verdict,
            "tokens": run.tokens, "bottleneck": headline, "details": details,
            "no_effect": [s.index for s in run.steps if "no-effect" in s.marks],
            "off_path": [s.index for s in run.steps if "detour" in s.marks],
            "recording_places": places_alone if key == "alone" else places_memory if key == "memory" else {},
        }
    (out / "summary.json").write_bytes((json.dumps(summary, indent=2) + "\n").encode("utf-8"))
    return summary


if __name__ == "__main__":
    raise SystemExit(main())
