"""Run every long-journey bug, one after the other, and write the results.

For each bug (a folder dataset/<slug>/ with a site config/<slug>/):
  1. the server:          ./servers.sh up <slug>           (when docker/<slug>/ exists)
  2. the APK alone:       ./app.sh <slug> --baseline --apk before --memory none
  3. the website test:    ./web.sh <slug> --confirm 1
  4. the APK with website memory: ./app.sh <slug> --apk before --memory full
  5. its result folder:   scripts/make_bug_folder.py (README.md with the one table, logs, screenshots, ...)
  6. the server is stopped again (./servers.sh down <slug>; its data is kept)
The app tests use --sign-in scripted when config/<slug>/scripts.toml has fixed sign-in steps.

At the end, and after every bug: results/long-journeys/RESULTS.md (one row per bug) and results.json.

    .venv/Scripts/python.exe scripts/run_long_journeys.py                   # every bug that has a site
    .venv/Scripts/python.exe scripts/run_long_journeys.py grocy-758 x-1     # only these, in this order
    .venv/Scripts/python.exe scripts/run_long_journeys.py --skip-done       # bugs with a finished folder are kept
    .venv/Scripts/python.exe scripts/run_long_journeys.py --report-only     # no tests: RESULTS.md only
    .venv/Scripts/python.exe scripts/run_long_journeys.py --fresh           # each server reset first (clean data)

Everything the commands print goes to the output directory in long-journeys-<date-time>.log; this window shows one line per stage.
A bug whose stage fails is recorded with the reason and the batch goes on with the next bug.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import tomllib
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "dataset"
sys.path.insert(0, str(Path(__file__).resolve().parent))

_RUN_FOLDER = re.compile(r"Run folder: .*[\\/](run\d+)\s*$", re.M)
JOURNEY_RESULT = re.compile(r"\[(?:web|android)\] \S+  RESULT  (?!SETUP)\S")
# A run that ended because the model went away (its gateway stopped answering, the PC slept), whatever the agent had done.
# Neither is a hosted API that refuses for its own reasons: its rate limit, credit that is used up (402), an error of its own.
MODEL_LOST = re.compile(r"journey ended: policy_error \((?:no reply from |the '\S+' rate limit or quota was exceeded|'\S+' API error \d"
                        r"|the Claude rate limit was still exceeded|Claude API error \d|could not reach the Claude API|Claude rejected the request)|Muse report isolation failure|could not connect to http\S+; is the service")
ACCOUNT_WAIT_S = 3 * 3600  # so long a run waits for a Muse account
SILENT_PAUSE_S = 60  # before accounts that did not answer are tried again
REROUTES = 3  # so many other Muse accounts are tried for one run whose account failed
# A run that ended, also after its own second try, because the phone did not answer the tool. An app that hangs or crashes is not meant.
PHONE_LOST = re.compile(r"why: the target run failed: (?:adb (?:timed out|\S.* failed)|no Android device|could not (?:dump|read) the Android UI"
                        r"|the Android device did not finish booting)")
# The same words where the run itself says how it ended. The result of an APK-alone run has no such reason, as no website run is there
# to compare with: until 2026-12-30 only the run with memory got its second try on a clean server. And a run whose phone failed after
# it had changed the server's data (DATA_CHANGED in orchestrator.py), which cannot be tried again without a reset.
PHONE_ENDED = re.compile(r"journey ended: env_error \((?:adb (?:timed out|\S.* failed)|no Android device|could not (?:dump|read) the Android UI"
                         r"|the Android device did not finish booting|the first try had already changed the server's data)")
SERVER_ATTEMPTS = 3  # a server that did not start is started again from nothing: some fetch an add-on from the internet as they
SERVER_PAUSE_S = 90  # are set up, and GitHub was out of reach for a minute (etar-2019, 2026-12-24)
STAGE_ATTEMPTS = 2  # a stage without any result is run once more (2026-12-06: emulator hangs, adb timeouts)


def bugs(root: Path = ROOT) -> list[str]:
    """Every long-journey bug that has a site: dataset/<slug>/bug.md and config/<slug>/service.toml."""
    folder = root / "dataset"
    return sorted(path.parent.name for path in folder.glob("*/bug.md")
                  if (root / "config" / path.parent.name / "service.toml").is_file())


def run_folder(output: str) -> str | None:
    """The run folder a web.sh or app.sh command printed ('Run folder: ...\\results\\<site>\\runs\\run7')."""
    found = _RUN_FOLDER.findall(output)
    return found[-1] if found else None


def case_mode(root: Path, slug: str) -> str:
    """Only explicitly designated goal journeys can run without a bug report."""
    source = root / "dataset" / slug / "bug.md"
    if source.is_file() and re.search(r"(?im)^- Kind:\s*long journey, no bug report\b", source.read_text(encoding="utf-8")):
        return "goal"
    return "report"


def phone_lost(output: str) -> bool:
    """The run's last try ended because of the phone. An earlier try that a good one followed does not count."""
    ends = re.findall(r"journey ended: .*", output)
    return bool(PHONE_LOST.search(output) or (ends and PHONE_ENDED.match(ends[-1])))


def failed_launch(results: Path, slug: str, run: str) -> bool:
    """A recorded setup error is not an APK verdict. Never replay an attempted task."""
    if not run or not re.fullmatch(r"run\d+", run):
        return False
    records = list((results / slug / "runs" / run / "test-android").glob("*/record.json"))
    if len(records) != 1:
        return False
    try:
        data = json.loads(records[0].read_text(encoding="utf-8"))
        message = data.get("message", "")
        return bool(data.get("status") == "env_error" and data.get("steps") == []
                    and ("adb timed out" in message or "is not in front after starting" in message
                         or "could not start" in message))
    except (OSError, ValueError, AttributeError):
        return False


def verified_handoff(results: Path, slug: str, run: str, output: str, partial: bool = False,
                     nothing: bool = False) -> bool:
    """Inspect the numbered website run before resetting the server for the APK. `partial`: the hints of a run that got
    stuck will do. `nothing`: also a run that left only the note that there is nothing."""
    from parity.errors import ConfigError
    from parity.memory import MemoryStore
    from parity.report_hints import has_sheet, website_memory
    from parity.report_memory import usable_report

    task = case_mode(ROOT, slug)
    ids = re.findall(r"\[web\] ([\w.-]+)  RESULT  (?:REFERENCE LEARNED|PARTIAL GUIDE)\b", output)
    if not ids or not re.fullmatch(r"run\d+", run):
        return False
    store = MemoryStore(results / slug / "runs" / run / "memory")
    try:
        for journey in ids:
            record = store.load_reference(journey)
            if not record or record.journey_id != journey or not (
                    usable_report(record, task=task)
                    or task == "report" and has_sheet(record) and (nothing or website_memory(record) != "none")
                    and (partial or nothing or record.status == "completed")):
                return False
    except (OSError, ConfigError, ValueError, KeyError, TypeError):
        return False
    return True


def scripted_sign_in(root: Path, slug: str) -> bool:
    """Whether the app's separate sign-in uses fixed steps. A site whose journeys are all blank has no separate
    sign-in (the agent signs in as part of the task), so its fixed sign-in steps are not used (2026-12-07)."""
    scripts = root / "config" / slug / "scripts.toml"
    if not (scripts.is_file() and "[android-login.android]" in scripts.read_text(encoding="utf-8")):
        return False
    journeys_file = root / "config" / slug / "journeys.toml"
    if journeys_file.is_file():
        journeys = tomllib.loads(journeys_file.read_text(encoding="utf-8")).get("journey", [])
        if journeys and all(journey.get("blank") is True for journey in journeys):
            return False
    return True


def done(root: Path, slug: str, reports: Path | None = None) -> bool:
    try:
        summary = json.loads(((reports or root / "dataset") / slug / "summary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return (isinstance(summary, dict) and summary.get("protocol") == "report"
            and all(key in (summary.get("journey_cost") or {}) for key in ("alone", "website", "memory")))


def repeat_folder(reports: Path, slug: str, repeat: int, repeats: int) -> Path:
    """Where one repeat's folder goes: <reports>/<slug> for a single repeat, <reports>/<slug>/repeat-<n> otherwise."""
    return reports / slug if repeats == 1 else reports / slug / f"repeat-{repeat}"


def repeat_done(folder: Path) -> bool:
    try:
        summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return (isinstance(summary, dict) and summary.get("protocol") == "report"
            and all(key in (summary.get("journey_cost") or {}) for key in ("alone", "website", "memory")))


def row_of(slug: str, summary: dict | None, problem: str = "", repeat: int = 1) -> dict:
    """One bug's line of RESULTS.md, from its folder's summary.json (or the problem that stopped it)."""
    row = {"slug": slug, "problem": problem, "repeat": repeat}
    if summary:
        row["protocol"] = summary.get("protocol", "legacy")
        row["journey_cost"] = summary.get("journey_cost", {})
        row["first_signature"] = summary.get("first_signature", {})
        if summary.get("website_memory", "full") != "full":
            row["website_memory"] = summary["website_memory"]
        if "guide_delivery" in summary:
            row["guide_delivery"] = summary["guide_delivery"]
        runs = summary.get("runs", {})
        use = summary.get("llm_use", {})
        for key in ("website", "alone", "memory"):
            if summary.get("memory_only") and key == "alone":
                continue
            run = runs.get(key, {})
            row[key] = {"ended": run.get("ended", "-"), "steps": run.get("steps", "-"),
                        "verdict": run.get("verdict", "-"), "run": run.get("run", "-"),
                        "tokens_in": (use.get(key) or [None, None, None])[1]}
            if key != "website":
                row[key]["data"] = (summary.get("data") or {}).get(key, "-")
                row[key]["found"] = (summary.get("target_found") or {}).get(key, "unconfirmed")
    return row


def run_costs(row: dict, results: Path) -> dict:
    """Keep separately logged setup decisions and full elapsed time distinct from journey cost."""
    costs = {}
    for arm, task in row.get("journey_cost", {}).items():
        run = row.get(arm, {}).get("run", "")
        if not re.fullmatch(r"run\d+", run or ""):
            continue
        folder = results / row["slug"] / "runs" / run
        try:
            meta = json.loads((folder / "run.json").read_text(encoding="utf-8"))
            duration = (datetime.fromisoformat(meta["finished"]) - datetime.fromisoformat(meta["started"])).total_seconds()
            if meta["run"] != run or duration < 0:
                continue
            paths = list(folder.glob("setup-*/*/steps.jsonl"))
            if not paths and any(k.startswith("setup-") for k in meta["phases"]):
                continue
            decisions, tokens = 0, task["tokens"]
            for path in paths:
                steps = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
                decisions += len(steps)
                if steps and tokens is not None:
                    usage = steps[-1].get("llm_so_far") or {}
                    if usage.get("input_tokens") is not None and usage.get("output_tokens") is not None:
                        tokens += usage["input_tokens"] + usage["output_tokens"]
                    elif any(step.get("source") == "llm" for step in steps):
                        tokens = None
            costs[arm] = dict(setup_steps=decisions, steps=decisions + task["steps"], tokens=tokens, seconds=duration)
        except (OSError, ValueError, KeyError, TypeError):
            continue  # Older results may lack the original setup logs or timestamp pair.
    return costs


def results_md(rows: list[dict], started: str) -> str:
    tested = [row for row in rows if not row["problem"] and "memory" in row and "alone" in row]
    scored = [row for row in tested if row["protocol"] == "report"
              and all(row[key]["found"] in ("yes", "no") for key in ("alone", "memory"))]
    alone_found = sum(row["alone"]["found"] == "yes" for row in scored)
    memory_found = sum(row["memory"]["found"] == "yes" for row in scored)
    alone_wrong = sum(row["alone"].get("data") == "wrong value" for row in tested)
    memory_wrong = sum(row["memory"].get("data") == "wrong value" for row in tested)
    lines = [
        "# Long-journey bugs: results of the batch",
        "",
        f"Batch started {started}; this file is rewritten after every bug (scripts/run_long_journeys.py).",
        "",
        f"- Bugs in the batch: {len(rows)}; tested to the end: {len(tested)}; stopped by a problem: "
        f"{len(rows) - len(tested)}",
        f"- Bug found by the APK alone: {alone_found} of {len(scored)} scored pairs",
        f"- Bug found by the APK with the website's memory: {memory_found} of {len(scored)} scored pairs",
        f"- Completed comparisons outside the scored pairs: {len(tested) - len(scored)}",
        f"- A wrong value stored, whether or not the run finished: APK alone {alone_wrong}, APK with website memory "
        f"{memory_wrong} of {len(tested)}",
        "",
        "Bug found = the run matched the known bug signature. Older unscored runs are unconfirmed. Each cell:",
        "how the test ended, its steps, and its verdict. Every bug's folder has the full table (checkpoints, tokens,",
        "saved data) in its README.md.",
        "",
        "| # | Bug | Website | APK alone | APK with website memory | Bug found: alone / with memory | Folder |",
        "|---|---|---|---|---|---|---|",
    ]
    repeated = any(row.get("repeat", 1) > 1 for row in rows)
    for number, row in enumerate(rows, start=1):
        where = f"{row['slug']}/repeat-{row.get('repeat', 1)}" if repeated else row["slug"]
        link = f"[{where}/]({where}/README.md)"
        name = f"{row['slug']} (repeat {row.get('repeat', 1)})" if repeated else row["slug"]
        if row["problem"] or "memory" not in row:
            lines.append(f"| {number} | {name} | {row['problem'] or 'not tested'} | | | | {link} |")
            continue

        def cell(key: str) -> str:
            run = row[key]
            data = f", stored: {run['data']}" if run.get("data") not in (None, "-") else ""
            return f"{run['ended']}, {run['steps']} steps, {run['verdict']}{data}"

        lines.append(f"| {number} | {name} | {cell('website')} | {cell('alone')} | {cell('memory')} | "
                     f"{row['alone']['found']} / {row['memory']['found']} | {link} |")
    costs = [row for row in tested if row["protocol"] == "report" and row["journey_cost"]]
    if costs:
        lines += aggregate(costs)
        lines += ["", "## Paired report runs", "",
                  "| Bug | Repeat | Run | Steps | Input + output tokens | Seconds | Bug shown at (step / seconds / tokens) |",
                  "|---|---:|---|---:|---:|---:|---|"]
        for row in costs:
            for key, label in (("alone", "APK alone"), ("website", "Website"), ("memory", "APK with website memory")):
                cost = row["journey_cost"][key]
                first = row["first_signature"].get(key)
                when = (f"{first['step']} / {first.get('seconds', '-')} / {first.get('tokens') or '-'}"
                        if first else "-")
                tokens = cost["tokens"] if cost["tokens"] is not None else "unavailable"
                lines.append(f"| {row['slug']} | {row.get('repeat', 1)} | {label} | {cost['steps']} | {tokens} | "
                             f"{cost['seconds']} | {when} |")
    measured = [r for r in tested if "hints_available" in r.get("guide_delivery", {})]
    if measured:
        lines += ["", "## Guided Android memory use", "",
                  "An available hint is a nonempty website guide eligible on that decision. Local actions take priority. "
                  "Journey steps and tokens exclude separately recorded setup. The journey timer can include a second sign-in.",
                  "", "| Bug | Repeat | Hints sent / available | Local actions used / available | Local matches | "
                  "Model decisions | Steps |", "|---|---:|---:|---:|---:|---:|---:|"]
        def usage(name, repeat, counts):
            lines.append(f"| {name} | {repeat} | {counts['guided']} / {counts['hints_available']} | "
                         f"{counts['local_used']} / {counts['local_available']} | {counts['local_matched']} | "
                         f"{counts['model_decisions']} | {counts['steps']} |")
        for r in measured:
            usage(r["slug"], r.get("repeat", 1), r["guide_delivery"])
        usage("Total", "", {k: sum(r["guide_delivery"][k] for r in measured) for k in
                            ("guided", "hints_available", "local_used", "local_available", "local_matched",
                             "model_decisions", "steps")})
    timed = [r for r in tested if r.get("full_run_cost")]
    if timed:
        lines += ["", "## Costs including setup", "",
                  "Each row covers the run from start to finish, including separately recorded sign-ins. "
                  "Server resets between runs are excluded. The combined row adds the website and guided APK.",
                  "", "| Bug | Repeat | Run | Setup decisions | Total decisions | Estimated tokens | Wall seconds |",
                  "|---|---:|---|---:|---:|---:|---:|"]
        for row in timed:
            costs = dict(row["full_run_cost"])
            if "website" in costs and "memory" in costs:
                costs["combined"] = {}
                for key, web in costs["website"].items():
                    apk = costs["memory"][key]
                    costs["combined"][key] = web + apk if web is not None and apk is not None else None
            for key, c in costs.items():
                values = " | ".join(_shown(c[k]) for k in ("setup_steps", "steps", "tokens", "seconds"))
                lines.append(f"| {row['slug']} | {row.get('repeat', 1)} | {key} | {values} |")
    return "\n".join(lines) + "\n"


def _median(values: list) -> float | None:
    values = sorted(value for value in values if value is not None)
    if not values:
        return None
    middle = len(values) // 2
    return values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) / 2


def _shown(value: float | None) -> str:
    if value is None:
        return "-"
    return str(int(value)) if float(value).is_integer() else f"{value:.1f}"


def aggregate(rows: list[dict]) -> list[str]:
    """Per bug, over its repeats: how often each APK run found the bug, the medians of the steps, tokens and seconds
    to the step where it showed (found runs only) and of the whole runs, and which run reached the bug first in each
    repeat (fewer steps; a run that found it beats one that did not)."""
    by_bug: dict[str, list[dict]] = {}
    for row in rows:
        by_bug.setdefault(row["slug"], []).append(row)
    lines = ["", "## Per bug, over its repeats", "",
             "Medians; \"to bug\" counts only the runs that found the bug. First to the bug: per repeat, the APK run that "
             "reached the bug in fewer steps (a run that found it beats one that did not).", "",
             "| Bug | Repeats | Found: alone / memory | Steps to bug: alone / memory | Tokens to bug: alone / memory | "
             "Seconds to bug: alone / memory | Journey steps, alone / memory | Journey tokens, alone / memory | "
             "First to the bug: memory / alone / tie / neither |",
             "|---|---:|---|---|---|---|---|---|---|"]
    totals = {"memory": 0, "alone": 0, "tie": 0, "neither": 0}
    for slug, items in by_bug.items():
        found = {key: [row for row in items if row[key].get("found") == "yes"] for key in ("alone", "memory")}

        def to_bug(key: str, field: str) -> str:
            return _shown(_median([(row["first_signature"].get(key) or {}).get(field) for row in found[key]]))

        def whole(key: str, field: str) -> str:
            return _shown(_median([(row["journey_cost"].get(key) or {}).get(field) for row in items]))

        wins = {"memory": 0, "alone": 0, "tie": 0, "neither": 0}
        for row in items:
            first = {key: (row["first_signature"].get(key) or {}).get("step") if row[key].get("found") == "yes" else None
                     for key in ("alone", "memory")}
            if first["alone"] is None and first["memory"] is None:
                wins["neither"] += 1
            elif first["alone"] is None or (first["memory"] is not None and first["memory"] < first["alone"]):
                wins["memory"] += 1
            elif first["memory"] is None or first["alone"] < first["memory"]:
                wins["alone"] += 1
            else:
                wins["tie"] += 1
        for key, count in wins.items():
            totals[key] += count
        lines.append(f"| {slug} | {len(items)} | {len(found['alone'])} / {len(found['memory'])} | "
                     f"{to_bug('alone', 'step')} / {to_bug('memory', 'step')} | "
                     f"{to_bug('alone', 'tokens')} / {to_bug('memory', 'tokens')} | "
                     f"{to_bug('alone', 'seconds')} / {to_bug('memory', 'seconds')} | "
                     f"{whole('alone', 'steps')} / {whole('memory', 'steps')} | "
                     f"{whole('alone', 'tokens')} / {whole('memory', 'tokens')} | "
                     f"{wins['memory']} / {wins['alone']} / {wins['tie']} / {wins['neither']} |")
    lines.append(f"| all | {sum(len(items) for items in by_bug.values())} | "
                 f"{sum(row['alone'].get('found') == 'yes' for items in by_bug.values() for row in items)} / "
                 f"{sum(row['memory'].get('found') == 'yes' for items in by_bug.values() for row in items)} "
                 f"| | | | | | {totals['memory']} / {totals['alone']} / {totals['tie']} / {totals['neither']} |")
    return lines


def free_account(gateways: list[str], used: list[tuple[str, str]], order: str, looks: int = 8, pause_s: float = 1.0) -> tuple[str, str]:
    """(gateway, account) for a bug's next run: a Muse account this bug has not used, with no request in progress. One
    gateway may have one account or many.

    Another one for each of the three runs, because Muse can now and then look into an account's other chats (2026-12-28:
    a word said in one new chat was known in the next, 1 of 15 tries). A free one, because an account answers one request
    at a time and waiting for another bug's test would count as this run's time. `order` varies which of the free ones is
    taken, so no account always gets the same kind of run. A gateway that does not answer is left out."""
    busy: dict[tuple[str, str], int] = {}
    for look in range(looks):
        for gateway in gateways:
            try:
                with urllib.request.urlopen(gateway.removesuffix("/v1") + "/health", timeout=20) as reply:  # noqa: S310
                    accounts = json.load(reply)["accounts"]
            except (OSError, ValueError, KeyError):
                gateways = [other for other in gateways if other != gateway]
                continue
            for account in accounts:
                if account["ready"] and not account["duplicate"]:
                    key = (gateway, str(account["port"]))
                    busy[key] = busy.get(key, 0) + account["busy"]
        if look + 1 < looks:
            time.sleep(pause_s)
    able = [key for key in busy if key[0] in gateways and key not in used]
    if not able:
        raise RuntimeError(f"no Muse account is left for the next run: {len(busy)} ready, {len(used)} used by this bug")
    return min(able, key=lambda key: (busy[key], hashlib.sha256(f"{order} {key}".encode()).digest()))


def gateway_call(gateway: str, route: str, body: dict, headers: dict | None = None, timeout: float = 20) -> tuple[int, dict]:
    request = urllib.request.Request(gateway.removesuffix("/v1") + route, data=json.dumps(body).encode(), method="POST", headers={  # noqa: S310
        "content-type": "application/json", "authorization": f"Bearer {os.environ.get('PARITY_LLM_API_KEY', '')}", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:  # noqa: S310
            return reply.status, json.load(reply)
    except urllib.error.HTTPError as exc:
        return exc.code, {}
    except (OSError, ValueError):
        return 0, {}


def accounts_left(gateways: list[str], used: list[tuple[str, str]]) -> bool:
    """Whether there is a ready account this bug has not used, busy or not. A gateway that does not answer now may have one.

    An account that is not signed in is no reason to wait: on 2026-12-29 only 3 of 10 accounts were ready, and a bug that
    had used those three would wait the full three hours for the other seven, which need a person to sign them in."""
    for gateway in gateways:
        try:
            with urllib.request.urlopen(gateway.removesuffix("/v1") + "/health", timeout=20) as reply:  # noqa: S310
                accounts = json.load(reply)["accounts"]
                if not accounts or any((gateway, str(a["port"])) not in used
                                       for a in accounts if a["ready"] and not a["duplicate"]):
                    return True  # none listed: its browser is still starting
        except (OSError, ValueError, KeyError):
            return True
    return False


def held_account(gateways: list[str], used: list[tuple[str, str]], name: str, wait_s: float = ACCOUNT_WAIT_S, pause_s: float = 10.0
                 ) -> tuple[str, str] | None:
    """(gateway, account) reserved under `name` for a bug's next run: one this bug has not used and no other test holds. The
    accounts this bug held before are given back first; then it waits until another test has ended, which is no run's time.
    So does it when no gateway can be reached: the PC they run on slept or restarted (2026-12-28: all ten gone in one second).
    None when a gateway cannot reserve (an older Muse harness): then free_account chooses."""
    for gateway in gateways:
        gateway_call(gateway, "/release", {"name": name})
    end = time.monotonic() + wait_s
    while True:
        said = []
        for gateway in gateways:
            status, reply = gateway_call(gateway, "/hold", {"name": name, "not": [account for at, account in used if at == gateway]})
            if status == 200 and reply.get("account"):
                return gateway, str(reply["account"])
            said.append(status)
        if any(status in (404, 405) for status in said):
            return None
        if not accounts_left(gateways, used):
            raise RuntimeError(f"no Muse account is left: this bug has tried or used {len(used)}")
        if time.monotonic() > end:
            raise RuntimeError(f"no Muse account became free in {wait_s / 60:.0f} min")
        time.sleep(pause_s)


def account_answers(gateway: str, account: str, name: str) -> bool:
    """Whether the account answers a question now: a signed-in account can still be blocked (a pop-up over its chat box)."""
    for _ in range(2):
        status, reply = gateway_call(gateway, "/v1/chat/completions", {
            "model": os.environ.get("PARITY_LLM_MODEL", ""), "messages": [{"role": "user", "content": "Reply with only the word READY."}]},
            {"x-muse-thread": "new", "x-muse-account": account, "x-muse-hold": name}, timeout=90)
        if status == 200 and "READY" in str(reply).upper():
            return True
    return False


class Batch:
    def __init__(self, root: Path, log_path: Path, fresh: bool = False, blank: bool = False,
                 output_dir: Path | None = None, memory_only: bool = False) -> None:
        self.root = root
        self.output_dir = output_dir
        self.log_path = log_path
        self.env: dict[str, str] = {}
        self.fresh = fresh  # reset each bug's server first: a fresh database and account for every bug
        self.blank = blank  # reset it before every run: the website run and both app runs each start from nothing
        self.memory_only = memory_only  # website reference plus APK with memory; no alone arm (a rerun of misses)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def model_lost(self) -> None:
        """Called before a run that lost its model is repeated. A caller with a second gateway picks one that answers."""

    def say(self, text: str) -> None:
        line = f"{datetime.now():%H:%M:%S}  {text}"
        print(line, flush=True)
        with self.log_path.open("a", encoding="utf-8") as log:
            log.write(line + "\n")

    def command(self, args: list[str], timeout_s: int | None) -> tuple[int, str]:
        """Run a command through bash from the project folder; its output goes to the batch log."""
        if os.environ.get("PARITY_MUSE_READY_STATUS") and (
                args[0] in ("./web.sh", "./app.sh") or args[:2] == ["./servers.sh", "reset"]):
            from muse_ready import wait_for_muse
            wait_for_muse(self.root, self.say)
        with self.log_path.open("a", encoding="utf-8") as log:
            log.write(f"\n######## {' '.join(args)}  ({datetime.now():%H:%M:%S})\n")
        try:
            bash = shutil.which("bash") or "bash"
            if os.name == "nt" and "windowsapps" in bash.lower():
                git_bash = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe"
                if git_bash.is_file():
                    bash = str(git_bash)
            result = subprocess.run([bash, *args], cwd=self.root, env={**os.environ, **self.env}, capture_output=True, text=True,
                                    encoding="utf-8", errors="replace", timeout=timeout_s)
            output, code = (result.stdout or "") + (result.stderr or ""), result.returncode
        except subprocess.TimeoutExpired as exc:
            output = ((exc.stdout or b"").decode("utf-8", "replace") if isinstance(exc.stdout, bytes)
                      else (exc.stdout or "")) + f"\nTIMEOUT after {timeout_s} s\n"
            code = 124
        with self.log_path.open("a", encoding="utf-8") as log:
            log.write(output + f"\n######## exit {code}\n")
        return code, output

    def stage(self, label: str, args: list[str], timeout_s: int, gave_result, attempts: int = STAGE_ATTEMPTS
              ) -> tuple[int, str]:
        """Run one stage; a stage that ends without a result (an adb timeout, a crash of the tool, a sign-in that
        stalled) is run again, up to `attempts` times in all. A run that ends with a verdict, whatever it is, is
        kept: retrying it until it suits would bias the results."""
        for attempt in range(1, attempts + 1):
            self.say(label + (f" (attempt {attempt} of {attempts}, the last one gave no result)" if attempt > 1 else ""))
            code, output = self.command(args, timeout_s)
            if gave_result(output):
                break
        return code, output

    def server(self, slug: str, reset: bool) -> str:
        """Start the bug's Docker server, reset first when asked. The problem, or '' when it is up. No agent has begun yet, so
        another try takes nothing from a run and gives it nothing."""
        if not (self.root / "docker" / slug / "compose.yml").is_file():
            return ""
        for attempt in range(1, SERVER_ATTEMPTS + 1):
            problem = self._server(slug, reset)
            if not problem or attempt == SERVER_ATTEMPTS or not reset:  # without a reset the data of a half-made start would stay
                return problem
            self.say(f"{slug}: {problem[:300]}; once more in {SERVER_PAUSE_S} s (attempt {attempt + 1} of {SERVER_ATTEMPTS})")
            time.sleep(SERVER_PAUSE_S)
        return problem

    def _server(self, slug: str, reset: bool) -> str:
        if reset:
            # Data left by an earlier run (2026-12-07: Firefly accounts made by a prepare call whose run was stopped
            # before its cleanup) would make the next run start from something other than a blank server.
            self.say(f"{slug}: resetting its server")
            self.quiet_phone()
            code, output = self.command(["./servers.sh", "reset", slug], 900)
            if code != 0:
                return f"server could not be reset (exit {code}): {output.strip().splitlines()[-1:]}"
        self.say(f"{slug}: starting its server")
        code, output = self.command(["./servers.sh", "up", slug], 1800)
        if code != 0:
            return f"server did not start (exit {code}): {output.strip().splitlines()[-1:]}"
        return ""

    def quiet_phone(self) -> None:
        """Stop the apps of the run before. One that is still signed in goes on asking with its old account, and a new
        Nextcloud that gets many wrong sign-ins refuses everyone, its own set-up too (nextcloud-talk-5420, 2026-12-29)."""
        if not os.environ.get("PARITY_AVD"):
            return
        from parity.drivers.android_speed import stop_apps

        try:
            stop_apps()
        except Exception as exc:  # noqa: BLE001 - the phone is looked at before its next run
            self.say(f"the phone's apps could not be stopped: {exc}")

    def one(self, slug: str, repeat: int = 1, repeats: int = 1, skip_done: bool = False) -> dict:
        """One repeat of one bug: the APK alone, the website, the APK with that website run's memory, each on a reset
        server with --blank. The batch runs every bug's first repeat before any second one (main), so that a long
        batch shows every bug early."""
        folder = repeat_folder(self.output_dir or DATASET, slug, repeat, repeats)
        if skip_done and repeat_done(folder):
            return row_of(slug, json.loads((folder / "summary.json").read_text(encoding="utf-8")), repeat=repeat)
        if self.look_at_phone() is False:
            return row_of(slug, None, "phone did not answer after restart", repeat)
        problem = self.server(slug, reset=self.fresh or self.blank)
        if problem:
            return row_of(slug, None, problem, repeat)
        mode = case_mode(self.root, slug)
        self.env.update(PARITY_TASK=mode, PARITY_LONG_GOAL="1" if mode == "goal" else "0",
                        PARITY_SHARE_PATHS="off", PARITY_PROGRESS="actions",
                        PARITY_REPORT_MUSE_SESSIONS=str(self.log_path.with_suffix(".muse-sessions.txt").resolve()),
                        PARITY_RESULTS=str(self.output_dir or self.root / "results"))
        try:
            return self.repeat(slug, repeat, repeats, folder)
        finally:
            for gateway in os.environ.get("PARITY_MUSE_GATEWAYS", "").split():
                gateway_call(gateway, "/release", {"name": f"{slug}.{repeat}.{os.environ.get('GITHUB_RUN_ID', os.getpid())}"})
            if (self.root / "docker" / slug / "compose.yml").is_file():
                self.command(["./servers.sh", "down", slug], 600)

    def look_at_phone(self) -> bool:
        """An emulator that became slow or hangs is started anew: before each app run, so that both runs of a pair have a quick one."""
        from parity.drivers.android_speed import keep_fast

        return not os.environ.get("PARITY_AVD") or keep_fast(self.say, self.log_path.with_suffix(".emulator.txt")) is not None

    def take_account(self, gateways: list[str], used: list[tuple[str, str]], slug: str, repeat: int, label: str) -> None:
        """Another Muse account for the bug's next run, one that answers. Those that do not are tried again when none is left."""
        name = f"{slug}.{repeat}.{os.environ.get('GITHUB_RUN_ID', os.getpid())}"
        silent: list[tuple[str, str]] = []
        end = time.monotonic() + ACCOUNT_WAIT_S
        while True:
            try:
                held = held_account(gateways, used + silent, name)
            except RuntimeError:
                if not silent or time.monotonic() > end:
                    raise
                silent.clear()
                time.sleep(SILENT_PAUSE_S)
                continue
            account = held or free_account(gateways, used + silent, f"{slug} {repeat} {label}")
            if account_answers(*account, name):
                used.append(account)
                break
            silent.append(account)
            self.say(f"{label}: Muse account {account[1]} does not answer; another one")
        kept = [part for part in os.environ.get("PARITY_LLM_HEADERS", "").split(";") if part.strip()]
        self.env["PARITY_LLM_BASE_URL"] = used[-1][0]
        self.env["PARITY_LLM_HEADERS"] = ";".join([*kept, f"x-muse-account={used[-1][1]}", *([f"x-muse-hold={name}"] if held else [])])
        self.say(f"{label}: Muse account {used[-1][1]}" + ("" if held else ", not reserved: another test may use it too"))

    def repeat(self, slug: str, repeat: int, repeats: int, folder: Path) -> dict:
        from make_bug_folder import make, make_memory_only
        from parity.llm_openai import REPORT_MUSE_ISOLATION_FAILED

        label = f"{slug}" if repeats == 1 else f"{slug} r{repeat}/{repeats}"
        extra = ["--sign-in", "scripted"] if scripted_sign_in(self.root, slug) else []
        apk = ["./app.sh", slug, "--apk", "before", "--no-replay", *extra]
        stages = [("alone", [*apk, "--memory", "none", "--baseline"]),
                  ("website", ["./web.sh", slug, "--confirm", "1", "--headless"]),
                  ("memory", [*apk, "--memory", "full"])]
        if self.memory_only:
            stages = [stage for stage in stages if stage[0] != "alone"]
        runs = {}
        try:
            gateways, used = os.environ.get("PARITY_MUSE_GATEWAYS", "").split(), []
            for key, command in stages:
                if gateways:
                    self.take_account(gateways, used, slug, repeat, f"{label}: {key}")
                if key == "memory":
                    if self.look_at_phone() is False:  # before "alone" one() has just looked
                        return row_of(slug, None, "phone did not answer after restart", repeat)
                if self.blank and key != "alone":
                    problem = self.server(slug, reset=True)
                    if problem:
                        return row_of(slug, None, problem, repeat)
                if key == "memory":
                    command = [*command, "--reference-run", runs["website"]]
                code, output = self.stage(f"{label}: {key}", command, 3600 if key == "website" else 5400,
                                          lambda out: REPORT_MUSE_ISOLATION_FAILED in out
                                          or (run_folder(out) and JOURNEY_RESULT.search(out)))
                for _ in range(REROUTES if gateways else 1):
                    if not MODEL_LOST.search(output):
                        break
                    # Not a result of the arm: the same rule for all three, once, and the lost run is kept (2026-12-22:
                    # a gateway that stopped answering and a flat battery each cost a bug its memory run).
                    self.say(f"{label}: {key}: the model went away in {run_folder(output) or 'this run'}, which says "
                             "nothing about the arm. Once more on a clean server")
                    self.model_lost()
                    if gateways:  # with another account than the one that failed
                        self.take_account(gateways, used, slug, repeat, f"{label}: {key}")
                    if self.blank and (problem := self.server(slug, reset=True)):
                        return row_of(slug, None, problem, repeat)
                    code, output = self.stage(f"{label}: {key} again", command, 3600 if key == "website" else 5400,
                                              lambda _: True, attempts=1)
                if MODEL_LOST.search(output) and REPORT_MUSE_ISOLATION_FAILED not in output:
                    # Never the arm's result: 28 of 95 bugs got a run of 0 to 23 steps this way (2026-12-29).
                    return row_of(slug, None, f"{key}: the model went away in every try", repeat)
                if key != "website" and phone_lost(output):
                    # The same rule for both app runs, once, whatever the agent had done; the lost run is kept (2026-12-23:
                    # the emulator hung in the middle of kashcal-363's memory run).
                    self.say(f"{label}: {key}: the phone stopped answering in {run_folder(output) or 'this run'}, which says "
                             "nothing about the arm. Once more on a clean server")
                    if self.look_at_phone() is False:
                        return row_of(slug, None, "phone did not answer after restart", repeat)
                    if self.blank and (problem := self.server(slug, reset=True)):
                        return row_of(slug, None, problem, repeat)
                    code, output = self.stage(f"{label}: {key} again", command, 5400, lambda _: True, attempts=1)
                    if phone_lost(output):
                        return row_of(slug, None, f"{key}: the phone stopped answering twice", repeat)
                if REPORT_MUSE_ISOLATION_FAILED in output:
                    return row_of(slug, None, f"{key}: {REPORT_MUSE_ISOLATION_FAILED}", repeat)
                run = run_folder(output)
                if not run or not JOURNEY_RESULT.search(output):
                    return row_of(slug, None, f"{key} produced no journey record (exit {code})", repeat)
                results = self.output_dir or self.root / "results"
                if key == "website" and (code != 0 or not verified_handoff(results, slug, run, output)):
                    # Its saved record decides, not the exit code: an error after the record was saved costs nothing.
                    usable, first_said = verified_handoff(results, slug, run, output, partial=True), output
                    # The website run only prepares the memory: a second try costs a minute or two, a bug without its
                    # memory run is lost for the comparison (three of the first eleven, 2026-12-22). What a stuck run
                    # found out is used only if the second one leaves nothing.
                    self.say(f"{label}: the website run did not finish the report ({run}). Once more on a clean server")
                    if self.blank and (problem := self.server(slug, reset=True)):
                        return row_of(slug, None, problem, repeat)
                    code, output = self.stage(f"{label}: website again", command, 3600, lambda _: True, attempts=1)
                    if REPORT_MUSE_ISOLATION_FAILED in output:
                        return row_of(slug, None, f"{key}: {REPORT_MUSE_ISOLATION_FAILED}", repeat)
                    second, said = run_folder(output), {run: first_said, run_folder(output): output}
                    if code == 0 and second and verified_handoff(results, slug, second, output, partial=True):
                        run = second
                    elif not usable:
                        # The app run is never left out for this: it gets the note that the website left nothing.
                        left = [one for one in (second, run) if one and verified_handoff(results, slug, one, said[one], nothing=True)]
                        if not left:
                            return row_of(slug, None, f"no website run was recorded ({run}, {second or 'no run folder'})", repeat)
                        run = left[0]
                        self.say(f"{label}: neither website run left anything for the app; it runs without")
                    self.say(f"{label}: the memory comes from website {run}")
                if key != "website" and failed_launch(results, slug, run):
                    self.say(f"{label}: {key} Android launch failed before the task. Retrying once on a clean server")
                    if self.blank and (problem := self.server(slug, reset=True)):
                        return row_of(slug, None, problem, repeat)
                    code, output = self.stage(f"{label}: {key} launch retry", command, 5400, lambda _: True, attempts=1)
                    run = run_folder(output)
                    if REPORT_MUSE_ISOLATION_FAILED in output:
                        return row_of(slug, None, f"{key} {REPORT_MUSE_ISOLATION_FAILED}", repeat)
                    if not run or not JOURNEY_RESULT.search(output) or failed_launch(results, slug, run):
                        return row_of(slug, None, f"{key} could not launch Android for a task decision", repeat)
                runs[key] = run
            self.say(f"{label}: writing its folder")
            summary = (make_memory_only(slug, runs["website"], runs["memory"], output_dir=self.output_dir,
                                        folder=folder) if self.memory_only else
                       make(slug, runs["website"], runs["alone"], runs["memory"], output_dir=self.output_dir,
                            folder=folder))
        except (Exception, SystemExit) as exc:  # noqa: BLE001 - one bug's folder must not stop the batch
            # SystemExit too: make_motivation_folder.evidence_folder raises it for a missing run (2026-12-06 this
            # stopped a whole batch after komelia-109's app crashed on launch).
            return row_of(slug, None, f"folder not written: {exc}", repeat)
        row = row_of(slug, summary, repeat=repeat)
        first = row.get("first_signature") or {}
        if self.memory_only:
            self.say(f"{label}: memory only, with memory {row['memory']['verdict']} "
                     f"({row['memory']['steps']} steps, bug {(first.get('memory') or {}).get('step', '-')}, "
                     f"found {row['memory'].get('found', '-')})"
                     + {"partial": "; the website run did not finish, the app had what it left",
                        "none": "; the website run left nothing, the app had no memory"}.get(row.get("website_memory"), ""))
            return row
        self.say(f"{label}: alone {row['alone']['verdict']} ({row['alone']['steps']} steps, bug "
                 f"{(first.get('alone') or {}).get('step', '-')}), with memory {row['memory']['verdict']} "
                 f"({row['memory']['steps']} steps, bug {(first.get('memory') or {}).get('step', '-')})"
                 + {"partial": "; the website run did not finish, the app had what it left",
                    "none": "; the website run left nothing, the app had no memory"}.get(row.get("website_memory"), ""))
        return row


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("slugs", nargs="*", help="bugs to run, in this order (default: every bug with a site)")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "results" / "long-journeys",
                        help="keep runs, reports and logs here (default results/long-journeys)")
    parser.add_argument("--skip-done", action="store_true", help="keep bugs whose folder already has summary.json")
    parser.add_argument("--check", action="store_true", help="check report/config availability and signature coverage offline")
    parser.add_argument("--report-only", action="store_true", help="run nothing; rewrite RESULTS.md")
    parser.add_argument("--fresh", action="store_true",
                        help="reset each bug's server before its tests (servers.sh reset): no data from earlier runs")
    parser.add_argument("--blank", action="store_true",
                        help="reset the server before every run (website, APK alone, APK with website memory): each starts "
                             "from nothing")
    parser.add_argument("--memory-only", action="store_true",
                        help="website reference plus APK with memory only, no alone arm (rerun memory misses)")
    parser.add_argument("--repeats", type=int, default=1,
                        help="run each bug's three runs this many times (each APK-with-memory run uses the website run "
                             "of its own repeat); folders <slug>/repeat-<n>")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")

    all_bugs = bugs()
    chosen = args.slugs or [slug for slug in all_bugs if (DATASET / slug / "bug-report.txt").is_file()
                            or case_mode(ROOT, slug) == "goal"]
    unknown = [slug for slug in chosen if slug not in all_bugs]
    if unknown:
        print(f"unknown or incomplete bugs (need dataset/<slug>/bug.md and config/<slug>/): {unknown}")
        return 2
    if args.check or not args.report_only:
        sys.path.insert(0, str(ROOT / "src"))
        from parity.config import load_config
        from parity.errors import ConfigError
        from parity.bugsign import load_live
        from parity.report_task import load_report
        scored = []
        manual = []
        try:
            for slug in chosen:
                if case_mode(ROOT, slug) == "report":
                    load_report(ROOT, slug)
                load_config(ROOT / "config" / slug)
                if load_live(ROOT, slug) is None:
                    manual.append(slug)
                else:
                    scored.append(slug)
        except ConfigError as exc:
            parser.error(str(exc))
        print(f"{len(chosen)} configured journeys. Live bug signatures ({len(scored)}): {', '.join(scored) or '-'}.")
        if manual:
            print("Manual evidence review needed: " + ", ".join(manual))
        if args.check:
            return 0
    started = f"{datetime.now():%Y-%m-%d %H:%M}"
    reports = args.output_dir.resolve()
    reports.mkdir(parents=True, exist_ok=True)
    batch = Batch(ROOT, reports / f"long-journeys-{datetime.now():%Y%m%d-%H%M%S}.log",
                  fresh=args.fresh, blank=args.blank, output_dir=reports, memory_only=args.memory_only)
    rows: list[dict] = []
    # Every bug's first repeat, then every bug's second, ...: a long batch shows every bug after its first pass.
    for repeat, slug in [(repeat, slug) for repeat in range(1, args.repeats + 1) for slug in chosen]:
        label = slug if args.repeats == 1 else f"{slug} r{repeat}/{args.repeats}"
        if args.report_only:
            summary_file = repeat_folder(reports, slug, repeat, args.repeats) / "summary.json"
            summary = json.loads(summary_file.read_text(encoding="utf-8")) if summary_file.is_file() else None
            rows.append(row_of(slug, summary, "" if summary else "not tested yet", repeat))
        else:
            begin = time.monotonic()
            rows.append(batch.one(slug, repeat, args.repeats, skip_done=args.skip_done))
            batch.say(f"{label}: done in {int(time.monotonic() - begin) // 60} min"
                      + (f"; PROBLEM: {rows[-1]['problem']}" if rows[-1]["problem"] else ""))
        # RESULTS.md lists every bug that has a folder result, not only this batch's: earlier batches stay in it.
        listed = {row["slug"] for row in rows}
        earlier = [row_of(other, json.loads((reports / other / "summary.json").read_text(encoding="utf-8")))
                   for other in all_bugs if other not in listed and args.repeats == 1 and done(ROOT, other, reports)]
        everything = rows + earlier
        for row in everything:
            if expanded := run_costs(row, reports):
                row["full_run_cost"] = expanded
        (reports / "RESULTS.md").write_bytes(results_md(everything, started).encode("utf-8"))
        (reports / "results.json").write_bytes((json.dumps(everything, indent=2) + "\n").encode("utf-8"))
    batch.say(f"batch finished: {reports / 'RESULTS.md'}")
    return int(any(row["problem"] for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
