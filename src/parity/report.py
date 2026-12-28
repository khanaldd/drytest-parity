"""Writing the result of a test phase as Markdown (for people) and JSON (for scripts)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from .compare import CANDIDATE_BUGS, INCONCLUSIVE, PARITY_OK
from .models import RunRecord

if TYPE_CHECKING:
    from .orchestrator import JourneyResult


def counts(results: list[JourneyResult]) -> dict[str, int]:
    kinds = [result.verdict.kind for result in results]
    return {
        "journeys": len(kinds),
        "parity_ok": sum(kind == PARITY_OK for kind in kinds),
        "candidate_bugs": sum(kind in CANDIDATE_BUGS for kind in kinds),
        "inconclusive": sum(kind in INCONCLUSIVE for kind in kinds),
    }


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _steps(run: RunRecord | None) -> list[str]:
    if run is None or not run.steps:
        return ["(no steps)"]
    lines = []
    for step in run.steps:
        if step.error:
            outcome = f" (failed: {step.error})"
        elif step.changed is False:
            outcome = " (no visible effect)"
        else:
            outcome = ""
        lines.append(f"{step.index}. {step.describe()}{outcome}")
    return lines


def _versions(run: RunRecord | None) -> str:
    if run is None or not run.versions:
        return "unknown"
    return ", ".join(f"{key} {value}" for key, value in sorted(run.versions.items()))


def render_markdown(service: str, target: str, results: list[JourneyResult]) -> str:
    total = counts(results)
    lines = [
        f"# Parity report: {service}, web (reference) vs {target}",
        "",
        f"Generated {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}.",
        "",
        f"**{total['journeys']} journeys: {total['parity_ok']} match, "
        f"{total['candidate_bugs']} candidate bugs, {total['inconclusive']} inconclusive.**",
        "",
        "A candidate bug is a difference from the web reference. It still needs a human to decide whether "
        "the target is wrong, the web is wrong, or the difference is intended.",
        "",
        "| Journey | Verdict | Reference steps | Target steps | Summary |",
        "|---|---|---|---|---|",
    ]
    for result in results:
        ref_steps = len(result.reference.steps) if result.reference else 0
        tgt_steps = len(result.target.steps) if result.target else 0
        lines.append(
            f"| {result.journey.id} | {result.verdict.kind} | {ref_steps} | {tgt_steps} | "
            f"{_cell(result.verdict.summary)} |"
        )
    for result in results:
        verdict = result.verdict
        goal = (result.target or result.reference).goal if (result.target or result.reference) else result.journey.goal
        lines += ["", f"## {result.journey.id}: {verdict.kind}", "", f"Goal: {goal}", "", verdict.summary]
        if verdict.differences:
            lines += ["", "Differences in the server's stored data:", ""]
            lines += [f"- {difference.describe()}" for difference in verdict.differences]
        if verdict.notes:
            lines += ["", "Notes:", ""]
            lines += [f"- {note}" for note in verdict.notes if note and "\n" not in note]
        if result.target is not None and result.target.crash:
            lines += ["", "Crash log:", "", "```", result.target.crash, "```"]
        lines += ["", f"Reference (web; {_versions(result.reference)}):", ""]
        lines += _steps(result.reference)
        lines += ["", f"Target ({target}; {_versions(result.target)}):", ""]
        lines += _steps(result.target)
        for label, run in (("reference", result.reference), ("target", result.target)):
            if run is not None and run.usage.get("calls"):
                lines += ["", f"LLM use for the {label} run: {run.usage['calls']} calls, "
                          f"{run.usage.get('input_tokens', 0)} input tokens, "
                          f"{run.usage.get('output_tokens', 0)} output tokens."
                          + (f" {run.usage['stale_replies']} stale replies were asked for again."
                             if run.usage.get("stale_replies") else "")]
    return "\n".join(lines) + "\n"


def write_report(folder: Path, service: str, target: str, results: list[JourneyResult]) -> Path:
    """Write report.md and report.json into `folder` (a run's phase folder) and return it."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.md").write_text(render_markdown(service, target, results), encoding="utf-8")
    payload = {
        "service": service,
        "target": target,
        "counts": counts(results),
        "journeys": [
            {
                "verdict": result.verdict.to_dict(),
                "reference": result.reference.to_dict() if result.reference else None,
                "target": result.target.to_dict() if result.target else None,
            }
            for result in results
        ],
    }
    (folder / "report.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return folder
