"""Replaying a run's own steps without the LLM.

When the app run stored different data than the website, the cause can be the app, or the
LLM agent (which may act differently on every run). Replaying the app run's recorded steps
as fixed steps removes the LLM: if the same differing data is stored again, the difference
is reproducible from those steps alone. Whether the steps themselves are what a user would
do is still for a person to judge; the steps are short and listed in the report.

Each recorded step names its element by role, name and position among elements with the
same role and name (`nth`), so two unnamed text fields are told apart. Values are stored as
templates and filled with the new run's values, because every run has its own random tag.
"""

from __future__ import annotations

from typing import Any

from .guide import fill, templatize
from .models import RunRecord

_NOT_REPLAYED = ("done", "fail")


def replay_script(record: RunRecord) -> list[dict[str, Any]]:
    """The run's performed steps as fixed steps, with the run's own values as {placeholders}."""
    values = dict(record.params)
    if record.run_tag:
        values["run_tag"] = record.run_tag
    steps: list[dict[str, Any]] = []
    for step in record.steps:
        kind = step.action.get("type")
        if kind in _NOT_REPLAYED or step.error:
            continue  # a step that could not be performed changed nothing
        entry: dict[str, Any] = {"action": kind, "intent": templatize(step.intent or f"step {step.index}", values)}
        if step.target:
            entry["target"] = templatize(str(step.target.get("name", "")), values)
            entry["role"] = step.target.get("role")
            if step.target.get("nth") is not None:
                entry["nth"] = step.target["nth"]
        if kind in ("type", "select", "press"):
            entry["text"] = templatize(str(step.action.get("text", "")), values)
            if step.action.get("submit"):
                entry["submit"] = True
        if kind == "scroll":
            entry["direction"] = step.action.get("direction")
        steps.append(entry)
    return steps


def fill_script(steps: list[dict[str, Any]], variables: dict[str, str]) -> list[dict[str, Any]]:
    """The fixed steps with this run's values filled in."""
    filled: list[dict[str, Any]] = []
    for step in steps:
        entry = dict(step)
        for key in ("intent", "target", "text"):
            if isinstance(entry.get(key), str):
                entry[key] = fill(entry[key], variables, "replay")
        filled.append(entry)
    return filled
