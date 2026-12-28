"""The task as the plain bug report (PARITY_TASK=report).

By default an agent is given the journey's goal: text written for the dataset from the bug report, with every value and
step spelled out. That text is the answer to the task, so the website's memory had nothing to add to it (nccookbook-118,
ultrasonic-528: the memory repeated the goal and cost about 500 tokens at every step).

In report mode no goal is given. Both the website's agent and the app's agent get the report as the reporter wrote it (its
title and its text; not the link, the fix, the other comments), and the values and the steps exist only as what the website
run did: the memory, which only the app run at a memory level gets. What the sign-in needs comes from the config, as before.

Two lines of the test's own are added, because without them the stored data cannot be found and compared: where the
report gives no value the agent uses an ordinary one of its own, and whatever it creates with a name ends with the run's
code (the probes of a journey look for the code in the names; its comparison masks it). Neither line is an answer.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from .errors import ConfigError

TASK_MODES = ("goal", "report", "pilot")  # pilot: the journey pilot's short goals (pilot.py)


def task_mode() -> str:
    """'goal' (the default) or 'report', from PARITY_TASK."""
    mode = os.environ.get("PARITY_TASK", "").strip().lower() or "goal"
    if mode not in TASK_MODES:
        raise ConfigError(f"PARITY_TASK must be one of {', '.join(TASK_MODES)} (it is '{mode}')")
    return mode


def report_file(root: Path, slug: str) -> Path:
    return root / "dataset" / slug / "bug-report.txt"


_RULE = re.compile(r"^-{40,}$")
# Where the reporter's text ends in the 'Body (word for word):' layouts: the '---' around it, the comments heading, the
# first comment (invoiceninja-234 has 'Comment by <name> on <date>:' and no heading) or the fix's own lines.
_BODY_END = re.compile(r"^(?:---\s*$|Comments \(word for word|Comment by \S+ on |Fix:|Fixed by:|Fixed in release:)")


def _title(lines: list[str]) -> str:
    for line in lines:
        found = re.match(r"^Title:\s*(.+)$", line)
        if found:
            return found.group(1).strip()
    rules = 0
    for line in lines:
        if re.match(r"^={20,}$", line):
            rules += 1
            continue
        if rules and line.strip():  # the first line after the rule: 'Project #N: "Title"' or '"Title"'
            quoted = re.search(r'"(.+)"\s*$', line.strip())
            return (quoted.group(1) if quoted else line.strip()).strip()
    return ""


def _body(lines: list[str]) -> list[str]:
    """The reporter's text: from 'THE REPORT (...)' or 'Body (word for word):' or '... (issue body):' to the rule or the
    '---' that ends it."""
    for index, line in enumerate(lines):
        if re.match(r"^THE REPORT \(", line):
            start = index + 1
            if start < len(lines) and _RULE.match(lines[start]):
                start += 1
            end = next((i for i in range(start, len(lines)) if _RULE.match(lines[i])), len(lines))
            return lines[start:end]
        if line.strip().startswith("Body (word for word):") or line.rstrip().endswith("(issue body):"):
            start = index + 1
            if start < len(lines) and lines[start].strip() == "---":
                start += 1
            end = next((i for i in range(start, len(lines)) if _BODY_END.match(lines[i])), len(lines))
            return lines[start:end]
    return []


def plain_report(text: str) -> str:
    """The title and the text of the report, without the header (link, state, the fix), the comments. Attachment references in the body are preserved. '' when the file has neither layout."""
    lines = text.splitlines()
    cleaned = "\n".join(_body(lines)).strip("\n")
    if not cleaned:
        return ""
    title = _title(lines)
    return f"{title}\n\n{cleaned}" if title else cleaned


def load_report(root: Path, slug: str) -> str:
    path = report_file(root, slug)
    if not path.is_file():
        raise ConfigError(f"PARITY_TASK=report: there is no bug report for '{slug}' ({path})")
    report = plain_report(path.read_text(encoding="utf-8"))
    if not report:
        raise ConfigError(f"PARITY_TASK=report: the report in {path} has a layout the tool cannot read")
    return report


_THEN = re.compile(r"(?<=[.!?])\s+(?=Then\b)")


def signin_part(goal: str) -> str:
    """How to sign in, from the goal of a blank journey (the app and the website start signed out, so the goal begins
    with it): the sentences before the first one that begins with 'Then'. That part is config (the server, the account,
    the password marker), known before any test; what comes after it is the task, which report mode does not give.
    '' when there is no 'Then ...' sentence or the part before it holds no credential marker (<<password>>)."""
    text = " ".join(goal.split())
    pieces = _THEN.split(text, maxsplit=1)
    if len(pieces) != 2 or "<<" not in pieces[0]:
        return ""
    return pieces[0].strip()


def report_goal(report: str, run_tag: str) -> str:
    """The text the agent gets in place of the goal."""
    return (f"BUG REPORT (from a user of this application, as the user wrote it)\n\n{report}\n\n"
            "TEST NOTES: reproduce what the report describes. Where it gives no value, use a short ordinary one of your "
            f"own. End the name of anything you create with the code {run_tag}.")
