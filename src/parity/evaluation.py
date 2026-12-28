"""The experiment table: one row per journey run, for repeated runs at several memory levels.

An LLM agent does not act the same way twice, so a single run proves little. `evaluate`
repeats the app test N times at each memory level and writes every journey run as one row
of evaluation.csv, plus a summary table (evaluation.md) with counts, never only rates:
"candidate bug in 3 of 3 runs" and "in 1 of 3 runs" are different findings.
"""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from pathlib import Path
from statistics import mean
from typing import Any

from .compare import CANDIDATE_BUGS, INCONCLUSIVE, PARITY_OK


@dataclass(frozen=True)
class Row:
    site: str
    journey: str
    memory: str
    repetition: int
    verdict: str
    reproduced: str  # yes, no, or "" when no replay was made
    target_status: str
    steps: int
    llm_calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: float  # tentative estimate (cost.py)
    seconds: float
    differences: str


def seconds_between(started_at: str, finished_at: str) -> float:
    """Run time from two timestamps as the tool writes them (2026-11-16T19:51:30Z); 0 if unreadable."""
    try:
        start = datetime.strptime(started_at, "%Y-%m-%dT%H:%M:%SZ")
        end = datetime.strptime(finished_at, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return 0.0
    return max(0.0, (end - start).total_seconds())


def row_from(site: str, memory: str, repetition: int, result: Any) -> Row:
    """`result` is an orchestrator.JourneyResult."""
    run, verdict = result.target, result.verdict
    usage = run.usage if run is not None else {}
    reproduced = "" if verdict.reproduced is None else ("yes" if verdict.reproduced else "no")
    return Row(
        site=site, journey=result.journey.id, memory=memory, repetition=repetition, verdict=verdict.kind,
        reproduced=reproduced, target_status=run.status if run is not None else "",
        steps=len(run.steps) if run is not None else 0,
        llm_calls=int(usage.get("calls", 0)), input_tokens=int(usage.get("input_tokens", 0)),
        output_tokens=int(usage.get("output_tokens", 0)),
        cost_usd=run.cost_usd if run is not None else 0.0,
        seconds=seconds_between(run.started_at, run.finished_at) if run is not None else 0.0,
        differences="; ".join(difference.describe() for difference in verdict.differences),
    )


def write_csv(path: Path, rows: list[Row]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[f.name for f in fields(Row)])
        writer.writeheader()
        for row in rows:
            writer.writerow(asdict(row))


def summarize(rows: list[Row]) -> list[str]:
    """A Markdown table: per journey and memory level, how many runs gave each kind of verdict."""
    lines = [
        "| Journey | Memory | Runs | Match | Candidate bug | Inconclusive | Mean steps | Mean LLM calls | Mean tokens in+out | Total cost USD (tentative) | Mean seconds |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    groups: dict[tuple[str, str], list[Row]] = {}
    for row in rows:
        groups.setdefault((row.journey, row.memory), []).append(row)
    for (journey, memory), group in groups.items():
        kinds = [row.verdict for row in group]
        lines.append(
            f"| {journey} | {memory} | {len(group)} | {sum(kind == PARITY_OK for kind in kinds)} | "
            f"{sum(kind in CANDIDATE_BUGS for kind in kinds)} | {sum(kind in INCONCLUSIVE for kind in kinds)} | "
            f"{mean(row.steps for row in group):.1f} | {mean(row.llm_calls for row in group):.1f} | "
            f"{mean(row.input_tokens + row.output_tokens for row in group):.0f} | "
            f"{sum(row.cost_usd for row in group):.4f} | {mean(row.seconds for row in group):.0f} |"
        )
    return lines
