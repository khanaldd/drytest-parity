"""The sign-in text of a bug says how to connect, what is there already and a value that the check needs. It is no second report:
until 2027-01-02 it spelled out the reproduction of about fifteen bugs, to every arm and every tool."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
READY = [bug["bug"] for bug in json.loads((ROOT / "dataset/all-bugs.json").read_text(encoding="utf-8")) if bug.get("setup") == "ready"]
TASK = re.compile(
    r"(?:^|[.:;,]\s+|\b(?:and|then|first)\s+)(?:create|make a|edit|change|register|upload|share|fill in|save|send|add|put|start with|read it|"
    r"complete the|finish by|after that)\b", re.I)


@pytest.mark.parametrize("bug", READY)
def test_the_sign_in_text_gives_no_step_of_the_reproduction(bug):
    path = ROOT / "config" / bug / "journeys.toml"
    for journey in tomllib.loads(path.read_text(encoding="utf-8")).get("journey", []):
        for name in ("signin", "signin_app"):
            found = TASK.search(journey.get(name, ""))
            assert not found, f"{name}: {journey[name][max(0, found.start() - 40):found.end() + 60]!r}"


def test_the_rule_sees_a_step():
    assert TASK.search("It is there. Edit this link: change its name.") and TASK.search("is there, and complete the event.")
    assert not TASK.search("The calendar is there already: use it, and never make one of your own.")
