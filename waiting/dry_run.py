"""The uncounted dry run of the bugs that wait (README.md): one try by the agent with the APK alone, on an empty server.

    dry_run.py --check       loads every bug of queue.txt as the tool does; starts nothing
    dry_run.py               tries the bugs of queue.txt from top to bottom and takes each out when it was tried
    dry_run.py SLUG ...      tries only these
Runs and logs: .parity/dry-runs/. A file STOP in this folder ends it after the current bug.
"""
from __future__ import annotations

import ast
import json
import re
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results" / "bugs_20261223"
OUT = ROOT / ".parity" / "dry-runs"
QUEUE = HERE / "queue.txt"
sys.path[:0] = [str(ROOT / "src"), str(RESULTS)]


def queued() -> list[str]:
    return QUEUE.read_text(encoding="utf-8").split()


def check(slugs: list[str]) -> int:
    from parity.bugsign import parse_live
    from parity.config import load_config
    faults = 0
    for slug in slugs:
        try:
            load_config(HERE / slug / "config")
            for path in (HERE / slug / "docker").glob("*.py"):
                ast.parse(path.read_text(encoding="utf-8"))
            compose = (HERE / slug / "docker" / "compose.yml").read_text(encoding="utf-8")
            if "@DIGEST" in compose:
                raise ValueError("an image without its digest")
            rule = HERE / slug / "dataset" / "signature.json"
            if rule.is_file():
                parse_live(json.loads(rule.read_text(encoding="utf-8"))["live"])
            print(f"{slug}: ready{'' if rule.is_file() else ' (no rule yet)'}")
        except Exception as exc:  # noqa: BLE001 - every bug is looked at
            faults += 1
            print(f"{slug}: NOT READY: {type(exc).__name__}: {str(exc)[-250:]}")
    print(f"{len(slugs) - faults} of {len(slugs)} ready")
    return 1 if faults else 0


def dry_run(runner, slug: str) -> bool:
    for kind in ("config", "docker", "dataset"):
        shutil.copytree(HERE / slug / kind, ROOT / kind / slug, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    log = OUT / f"{slug}-{time.strftime('%Y%m%d-%H%M%S')}.log"
    batch = runner.batch = runner.Batch(ROOT, log, blank=True, output_dir=OUT / "results")
    runner.pick_gateway()
    if problem := batch.server(slug, reset=True):
        print(f"{slug}: its server did not start: {problem}; {log}", flush=True)
        return False
    lib = runner.L
    mode = lib.case_mode(ROOT, slug)
    batch.env.update(PARITY_TASK=mode, PARITY_LONG_GOAL="1" if mode == "goal" else "0", PARITY_SHARE_PATHS="off", PARITY_PROGRESS="actions",
                     PARITY_REPORT_MUSE_SESSIONS=str(log.with_suffix(".muse.txt")), PARITY_RESULTS=str(OUT / "results"))
    extra = ["--sign-in", "scripted"] if lib.scripted_sign_in(ROOT, slug) else []
    try:
        _, out = batch.command(["./app.sh", slug, "--apk", "before", "--no-replay", *extra, "--memory", "none", "--baseline"], 1500)
    finally:
        batch.command(["./servers.sh", "down", slug], 600)
    for line in out.splitlines():
        if re.search(r" step \d+: |journey ended|ENDED BY|stored data", line) and "LLM" not in line:
            print(line[:230], flush=True)
    ended = re.findall(r"journey ended: (\w+)", out)
    return bool(ended) and ended[-1] not in ("env_error", "policy_error")  # the phone, the server or the model failed: it stays in the queue


def main() -> int:
    asked = [a for a in sys.argv[1:] if not a.startswith("--")]
    slugs = asked or queued()
    if unknown := [s for s in slugs if not (HERE / s / "config").is_dir()]:
        print(f"not in this folder: {', '.join(unknown)}")
        return 2
    if "--check" in sys.argv:
        return check(slugs)
    from importlib import import_module
    if import_module("continue").running():  # the results' own script; its name is a Python keyword
        print("a real run is going; there is one phone, so the dry runs wait until it has ended")
        return 1
    import run_all as runner
    (OUT / "results").mkdir(parents=True, exist_ok=True)
    for slug in slugs:
        if (HERE / "STOP").exists():
            print("stopped by the file STOP")
            break
        print(f"## {slug} {time.strftime('%H:%M:%S')}", flush=True)
        tried = dry_run(runner, slug)
        print(f"== {slug}: {'tried' if tried else 'NOT tried, it stays in the queue'}", flush=True)
        if tried:
            QUEUE.write_text("".join(s + "\n" for s in queued() if s != slug), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
