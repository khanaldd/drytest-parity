"""The differential oracle: the web run is the reference, the target run is judged against it.

The primary signal is the server's stored data after each run, not what either
agent claims. A difference is a candidate bug, not a proven one.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .models import COMPLETED, CRASHED, ENV_ERROR, RunRecord
from .state import Difference, diff_states

PARITY_OK = "PARITY_OK"  # same stored data as the reference
STATE_MISMATCH = "STATE_MISMATCH"  # the target finished but stored different data
TARGET_INCOMPLETE = "TARGET_INCOMPLETE"  # the journey could not be finished on the target
TARGET_CRASHED = "TARGET_CRASHED"  # the app under test crashed
REFERENCE_INVALID = "REFERENCE_INVALID"  # no trustworthy reference; nothing can be concluded
ENV_MISMATCH = "ENV_MISMATCH"  # the two runs did not start from the same server state
TARGET_ERROR = "TARGET_ERROR"  # the target run failed for environment reasons

CANDIDATE_BUGS = (STATE_MISMATCH, TARGET_INCOMPLETE, TARGET_CRASHED)
INCONCLUSIVE = (REFERENCE_INVALID, ENV_MISMATCH, TARGET_ERROR)


@dataclass
class Verdict:
    journey_id: str
    kind: str
    summary: str
    differences: list[Difference] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    reproduced: bool | None = None  # a replay without the LLM stored the same differences (None: no replay)

    def to_dict(self) -> dict[str, Any]:
        return {
            "journey_id": self.journey_id,
            "kind": self.kind,
            "summary": self.summary,
            "differences": [
                {"label": d.label, "path": d.path, "reference": d.reference, "target": d.target}
                for d in self.differences
            ],
            "notes": self.notes,
            "reproduced": self.reproduced,
        }


def compare(journey_id: str, reference: RunRecord | None, target: RunRecord | None) -> Verdict:
    if reference is None:
        return Verdict(journey_id, REFERENCE_INVALID, "no reference run is stored; run `learn` first")
    if reference.status != COMPLETED:
        return Verdict(
            journey_id, REFERENCE_INVALID,
            f"the reference run on the web ended as '{reference.status}': {reference.message}",
        )
    if reference.versions.get("task") == "report" and reference.expect_failures:
        return Verdict(journey_id, REFERENCE_INVALID, "Website guide only: " + "; ".join(reference.expect_failures))
    if target is None:
        return Verdict(journey_id, TARGET_ERROR, "the target run did not take place")
    if target.status == ENV_ERROR:
        return Verdict(journey_id, TARGET_ERROR, f"the target run failed: {target.message}")
    if target.status == CRASHED:
        return Verdict(journey_id, TARGET_CRASHED, "the app under test crashed during the journey",
                       notes=[target.crash or ""])

    start_differences = diff_states(reference.state_before, target.state_before)
    if start_differences:
        return Verdict(
            journey_id, ENV_MISMATCH,
            "the two runs did not start from the same server state, so they cannot be compared",
            differences=start_differences,
        )

    notes: list[str] = []
    reference_had_effect = bool(diff_states(reference.state_before, reference.state_after))
    if not reference_had_effect:
        notes.append("the reference journey did not change the probed data, so only completion could be compared")
    differences = diff_states(reference.state_after, target.state_after)

    if not differences:
        if target.status == COMPLETED:
            return Verdict(journey_id, PARITY_OK, "the target stored the same data as the reference", notes=notes)
        if reference_had_effect:
            notes.append(
                f"the target agent ended as '{target.status}' ({target.message}), "
                "but the server holds the same data as after the reference run"
            )
            return Verdict(journey_id, PARITY_OK, "the target stored the same data as the reference", notes=notes)
        return Verdict(
            journey_id, TARGET_INCOMPLETE,
            f"the journey was not finished on the target ('{target.status}': {target.message})", notes=notes,
        )

    if target.status == COMPLETED:
        return Verdict(
            journey_id, STATE_MISMATCH,
            "the target reported the journey as done but stored different data",
            differences=differences, notes=notes,
        )
    return Verdict(
        journey_id, TARGET_INCOMPLETE,
        f"the journey was not finished on the target ('{target.status}': {target.message})",
        differences=differences, notes=notes,
    )
