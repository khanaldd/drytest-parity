"""check-site: prove that a site's server side works, with no LLM, browser or emulator.

For every journey of the site it runs the real [[prepare]] calls (the seed), reads every probe, runs
the [[cleanup]] calls, and reads the probes again. It prints what each probe saw, so a person can see
that the seed exists, that the probes read the fields the bug is about, and that cleanup left nothing behind.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from secrets import token_hex
from typing import Any

from .errors import EnvError
from .orchestrator import App, _capture


def _short(state: dict[str, Any]) -> list[str]:
    lines = []
    for label, entry in state.items():
        data = entry["data"]
        if isinstance(data, list):
            shown = f"{len(data)} entries" + (f", first: {json.dumps(data[0], ensure_ascii=False)[:150]}" if data else "")
        else:
            shown = json.dumps(data, ensure_ascii=False)[:170] if data is not None else "-"
        lines.append(f"    {label}: HTTP {entry['status']}, {shown}")
    return lines


def check_site(app: App, journey_ids: list[str] | None, out: Callable[[str], None]) -> int:
    """Returns the number of problems found (0 = the server side is ready)."""
    problems = 0
    app.preflight("scripted")  # a hosted site's API token must be there
    for journey in app.config.select(journey_ids):
        run_tag = token_hex(4)
        variables = app.variables(journey.params, run_tag=run_tag)
        own: set[str] = set()
        out(f"journey '{journey.id}' (run tag {run_tag})")
        try:
            at_start = _capture(app, journey, variables, run_tag)  # the server's own start data, which a reset brings back
            app.run_fixtures(journey, variables, run_tag, "prepare", "  ", own)
            before = _capture(app, journey, variables, run_tag)
            out("  after the seed:")
            for line in _short(before):
                out(line)
            time.sleep(1.0)
        except EnvError as exc:
            problems += 1
            out(f"  PROBLEM in prepare or probes: {exc}")
            before, at_start = {}, {}
        try:
            app.run_fixtures(journey, variables, run_tag, "cleanup", "  ", own)
        except EnvError as exc:
            problems += 1
            out(f"  PROBLEM in cleanup: {exc}")
        try:
            after = _capture(app, journey, variables, run_tag)
            left = [label for label, entry in after.items() if isinstance(entry["data"], list)
                    and any(item not in ((at_start.get(label) or {}).get("data") or []) for item in entry["data"])]
            out("  after the cleanup:")
            for line in _short(after):
                out(line)
            if left:
                problems += 1
                out(f"  PROBLEM: cleanup left data behind in: {', '.join(left)}")
        except EnvError as exc:
            problems += 1
            out(f"  PROBLEM reading the probes after cleanup: {exc}")
        if before and all(entry["status"] != 200 for entry in before.values()):
            problems += 1
            out("  PROBLEM: no probe answered HTTP 200 after the seed")
    out(f"check-site '{app.service.name}': " + ("the server side is ready" if problems == 0 else f"{problems} problem(s)"))
    return problems
