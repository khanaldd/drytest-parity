"""Where results go: one folder per app, one numbered folder per run.

    results/<service>/
      memory/<journey>.json      the current references; `test` compares against these
      runs/run1/, run2/, ...     one folder per command that runs journeys (setup, learn, test, demo)
      runs.md                    one line per run: when, what, with which model, and the outcome
      device/emulator.log        the emulator's own output, when the tool started it

    results/<service>/runs/runN/
      run.json                   what ran: command, host, model, phases, outcome
      log.txt                    the live log of the whole run, web and app, timestamped
      server.log                 the test server's own log during this run
      <phase>/                   setup-web, setup-android, learn, test-android, test-web, ...
        report.md, report.json   test phases: verdicts, reasons and differences
        <journey>/               everything about one journey on one platform (see evidence.py)

A run folder holds everything needed to understand the run later, including a
copy of the memory a test compared against.
"""

from __future__ import annotations

import json
import os
import platform
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .cost import add_usage
from .files import swap_in

_RUN_NAME = re.compile(r"^run(\d+)$")
_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def host_name() -> str:
    """windows, wsl, linux or macos."""
    system = platform.system()
    if system == "Windows":
        return "windows"
    if system == "Darwin":
        return "macos"
    try:
        if "microsoft" in Path("/proc/version").read_text(encoding="utf-8", errors="replace").lower():
            return "wsl"
    except OSError:
        pass
    return "linux"


def safe_name(text: str) -> str:
    """A folder name made from free text."""
    return _SAFE.sub("-", text).strip("-") or "item"


class Results:
    """The results folder of one app (service)."""

    def __init__(self, root: Path, service: str) -> None:
        self.root = root / safe_name(service)
        self.memory_dir = self.root / "memory"
        self.runs_dir = self.root / "runs"
        self.index_file = self.root / "runs.md"
        self.device_dir = self.root / "device"

    def run_numbers(self) -> list[int]:
        if not self.runs_dir.is_dir():
            return []
        numbers = []
        for child in self.runs_dir.iterdir():
            match = _RUN_NAME.match(child.name)
            if match and child.is_dir():
                numbers.append(int(match.group(1)))
        return sorted(numbers)

    def latest_run(self) -> Path | None:
        numbers = self.run_numbers()
        return self.runs_dir / f"run{numbers[-1]}" if numbers else None

    def new_run(self, command: list[str], details: dict[str, Any]) -> Run:
        """Create the next free runN folder. Safe if two invocations start at once."""
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        number = (self.run_numbers() or [0])[-1] + 1
        while True:
            path = self.runs_dir / f"run{number}"
            try:
                path.mkdir()
                break
            except FileExistsError:
                number += 1
        return Run(self, number, path, command, details)

    def rebuild_index(self) -> None:
        """runs.md: one row per run, newest first, built from every run.json."""
        rows = []
        for number in reversed(self.run_numbers()):
            info_file = self.runs_dir / f"run{number}" / "run.json"
            try:
                info = json.loads(info_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                info = {}
            totals = info.get("llm_totals") or {}
            used = (f"{int(totals.get('input_tokens', 0)):,} in / {int(totals.get('output_tokens', 0)):,} out"
                    + (f", ~${totals['cost_usd']:.2f}" if totals.get("cost_usd") else "")) if totals.get("calls") else "-"
            rows.append(
                f"| run{number} | {info.get('started', '?')} | {' '.join(info.get('command', [])) or '?'} "
                f"| {info.get('host', '?')} | {_cell(info.get('llm') or '-')} | {used} "
                f"| {_cell(info.get('outcome', 'running'))} |"
            )
        text = "\n".join([
            f"# Runs of {self.root.name}",
            "",
            "Newest first. Each run's folder holds its live log (`log.txt`), reports and evidence.",
            "",
            "| Run | Started | Command | Host | LLM | Tokens (cost is tentative) | Outcome |",
            "|---|---|---|---|---|---|---|",
            *rows,
        ]) + "\n"
        _write_atomic(self.index_file, text)


class Run:
    """One numbered run folder, with its live log."""

    def __init__(self, results: Results, number: int, path: Path, command: list[str], details: dict[str, Any]) -> None:
        self.results = results
        self.number = number
        self.path = path
        self.name = f"run{number}"
        self.log_file = path / "log.txt"
        self._info: dict[str, Any] = {
            "run": self.name,
            "command": command,
            "started": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "host": host_name(),
            "pid": os.getpid(),
            **details,
            "phases": {},
            "llm_totals": {"calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0},
            "outcome": "running",
        }
        self._write_info()
        results.rebuild_index()

    # ----- the live log -----

    def write_log(self, line: str) -> None:
        with self.log_file.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    # ----- folders -----

    def phase_dir(self, phase: str) -> Path:
        path = self.path / safe_name(phase)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def journey_dir(self, phase: str, journey_id: str) -> Path:
        """A new folder for one journey; a second attempt gets `-attempt2`, and so on."""
        base = self.phase_dir(phase) / safe_name(journey_id)
        path, attempt = base, 1
        while path.exists():
            attempt += 1
            path = base.with_name(f"{base.name}-attempt{attempt}")
        path.mkdir(parents=True)
        return path

    # ----- what the run did -----

    def add_llm_usage(self, usage: dict[str, Any], cost: float) -> None:
        """Add one journey run's LLM calls, tokens and tentative cost to the run's totals (run.json)."""
        add_usage(self._info["llm_totals"], usage, cost)
        self._write_info()

    @property
    def llm_totals(self) -> dict[str, Any]:
        return dict(self._info["llm_totals"])

    def record_phase(self, phase: str, summary: dict[str, Any]) -> None:
        self._info["phases"][phase] = summary
        self._write_info()

    def finish(self, outcome: str) -> None:
        self._info["outcome"] = outcome
        self._info["finished"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self._write_info()
        self.results.rebuild_index()

    def _write_info(self) -> None:
        _write_atomic(self.path / "run.json", json.dumps(self._info, indent=2, ensure_ascii=False) + "\n")


def follow(results: Results, run: str | None, out: Any, poll_s: float = 0.5, stop: Any = None) -> None:
    """Print a run's log as it grows. Without `run`, follow the newest run and move on to newer ones."""
    current: Path | None = None
    position = 0
    while stop is None or not stop():
        target = results.runs_dir / run if run else results.latest_run()
        if target is not None and target != current:
            current, position = target, 0
            out.write(f"===== {results.root.name} / {current.name} =====\n")
            out.flush()
        if current is not None:
            log_file = current / "log.txt"
            if log_file.is_file():
                with log_file.open("r", encoding="utf-8", errors="replace") as handle:
                    handle.seek(position)
                    chunk = handle.read()
                    position = handle.tell()
                if chunk:
                    out.write(chunk)
                    out.flush()
        time.sleep(poll_s)


def _cell(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(text.encode("utf-8"))
    swap_in(temporary, path)
