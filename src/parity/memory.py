"""Memory: the reference journeys learned on the web, stored as plain JSON files.

One file per journey, results/<service>/memory/<journey>.json:

  {"format": 2,
   "guide":  what the app agent is given (guide.py): result, inputs, plan, avoid, raw
   "record": the whole website run, with the server data before and after it}

The guide comes first so that a person can read it and correct it by hand; the next test
run uses the corrected text. Next to it, <journey>.txt shows the guide as the agent reads it,
and below it the stored result, which the agent is not given (it is what the comparison checks).
Files written before format 2 (a bare run record) are still read, and their guide is
derived from the record when it is needed.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .errors import ConfigError
from .files import swap_in
from .guide import DEFAULT_MEMORY_LEVEL, Guide, derive_guide, fill
from .models import RunRecord

FORMAT = 2


class MemoryStore:
    """One JSON file per journey in `directory` (results/<service>/memory)."""

    def __init__(self, directory: Path) -> None:
        self._dir = directory

    def path(self, journey_id: str) -> Path:
        return self._dir / f"{journey_id}.json"

    def save_reference(self, run: RunRecord, guide: Guide | None = None) -> Path:
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self.path(run.journey_id)
        data = {"format": FORMAT, "guide": guide.to_dict() if guide is not None else None, "record": run.to_dict()}
        temporary = path.with_suffix(".json.tmp")
        temporary.write_bytes((json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        swap_in(temporary, path)
        self._write_view(run, guide)
        return path

    def refresh_view(self, journey_id: str) -> None:
        """Rewrite <journey>.txt from the stored memory, so it shows what today's tool gives the agent."""
        record = self.load_reference(journey_id)
        if record is not None:
            self._write_view(record, self.load_guide(journey_id) if record.status == "completed" or record.versions.get("task") == "report" else None)

    def _write_view(self, run: RunRecord, guide: Guide | None) -> None:
        view = self.path(run.journey_id).with_suffix(".txt")
        if guide is not None:
            variables = dict(run.params)
            if run.run_tag:
                variables["run_tag"] = run.run_tag
            if run.versions.get("task") == "report":
                from .report_memory import memory_lines, usable_report
                lines = memory_lines(run, variables, run.goal) if usable_report(run) else []
            else:
                lines = guide.prompt_lines(DEFAULT_MEMORY_LEVEL, variables)
            lines = lines or ["(the guide is empty)"]
            stored = [f"- {fill(item, variables, 'memory')}" for item in guide.result]
            if stored:
                lines += ["", "NOT GIVEN TO THE AGENT (this is the oracle: what the server stored after the website run;",
                          "only memory level 'oracle' includes it, to measure its effect):", *stored]
            view.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
        else:
            view.unlink(missing_ok=True)

    def _read(self, journey_id: str) -> dict[str, Any] | None:
        path = self.path(journey_id)
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise ConfigError(f"reference file {path} is damaged: {exc}") from exc
        if not isinstance(data, dict):
            raise ConfigError(f"reference file {path} is damaged: not an object")
        return data

    def load_reference(self, journey_id: str) -> RunRecord | None:
        data = self._read(journey_id)
        if data is None:
            return None
        try:
            if "format" not in data:
                return RunRecord.from_dict(data)  # written before format 2
            if data.get("format") != FORMAT or set(data) != {"format", "guide", "record"}:
                raise ValueError(f"expected format {FORMAT} with the fields format, guide, record")
            return RunRecord.from_dict(data["record"])
        except (ValueError, TypeError) as exc:
            raise ConfigError(f"reference file {self.path(journey_id)} is damaged: {exc}") from exc

    def load_guide(self, journey_id: str) -> Guide | None:
        """The stored guide; for an older file, the guide derived from its record."""
        data = self._read(journey_id)
        if data is None:
            return None
        try:
            if "format" in data and data.get("guide") is not None:
                guide = Guide.from_dict(data["guide"])
                if "screens" not in data["guide"]:
                    # Stored before pages and the done sign were kept: take those two from the record.
                    record = self.load_reference(journey_id)
                    if record is not None:
                        fresh = derive_guide(record)
                        guide.screens, guide.done_sign = fresh.screens, fresh.done_sign
                return guide
        except ValueError as exc:
            raise ConfigError(f"the guide in {self.path(journey_id)} is damaged: {exc}") from exc
        record = self.load_reference(journey_id)
        return derive_guide(record) if record is not None else None


def hints_from(reference: RunRecord) -> list[str]:
    """The reference steps, in words, as recorded (the guide's "raw" level, without templates)."""
    return [step.describe() for step in reference.steps if step.action.get("type") not in ("done", "fail")
            and not step.error]
