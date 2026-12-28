"""Visible edits to existing records. A picker, a submitted edit and a later read are distinct."""
from __future__ import annotations

import re

from .bindings import in_goal
from .evidence import area

LOCATION = "Default location"
MINIMUM = "Minimum stock amount"


def subject(obs):
    """Read one displayed record identity. A list, typed query or button label is insufficient."""
    parts = [s.strip() for s in obs.text.split("|", 2)]
    if len(parts) >= 2 and parts[1].casefold() == "product overview":
        return parts[0]
    if area(obs) == "edit":
        names = [e.value.strip() for e in obs.elements if e.name.casefold() in ("name", "product")
                 and e.value and not e.focused and "type" in e.actions]
        if len(names) == 1:
            return names[0]
    return ""


def displayed(obs):
    values = {}
    for e in obs.elements:
        if "type" in e.actions:
            continue
        for label, pattern in ((LOCATION, r"Default location\s+([^,|]+)"),
                               (MINIMUM, r"Min(?:imum|\.) stock amount\s+(\d+(?:[.,]\d+)?)")):
            m = re.fullmatch(pattern, e.name, re.I)
            if m:
                values[label] = m[1].strip()
    if subject(obs):
        match = re.search(r"(?:^|\|)\s*Default location(?:\s*:\s*|\s*\|\s*)([^|]+)", obs.text, re.I)
        if match:
            values[LOCATION] = match[1].strip()
    return values


def next_setting(plan, tracker, obs):
    """After a matching submission, find the next website edit on a unique live stock row."""
    if area(obs) != "overview" or tracker.active or tracker.draft:
        return None, None
    if not re.match(r"^Stock overview(?:\s*\||$)", obs.text, re.I):
        return None, None
    edits = [f for f in plan if f["id"].startswith("record-edit:")]
    edits.sort(key=lambda f: int(f["evidence_ids"][0][1:]))
    prior = None
    for fact in edits:
        name = fact["record"]
        key = (name.casefold(), fact["remedy"])
        value = tracker.submitted.get(key) or tracker.seen.get(key)
        if value:
            if value.casefold() != fact["value"].casefold():
                return None, None
            prior = fact
            continue
        if not prior or prior["record"].casefold() == name.casefold():
            return None, None
        rows = [e for e in obs.elements if e.enabled and "click" in e.actions and "type" not in e.actions
                and re.fullmatch(rf"{re.escape(name)}\s+\d+(?:[.,]\d+)?\s+[\w-]+", e.name, re.I)]
        if len(rows) == 1:
            linked = dict(fact, evidence_ids=(*prior["evidence_ids"], *fact["evidence_ids"]))
            return linked, rows[0].id
        return None, None
    return None, None


def settings_done(plan, tracker):
    """Every website edit to an existing record was saved here, or read back, with the website's value."""
    if tracker.active or tracker.draft:
        return False
    for fact in plan:
        if fact["id"].startswith("record-edit:"):
            key = (fact["record"].casefold(), fact["remedy"])
            value = tracker.submitted.get(key) or tracker.seen.get(key)
            if not value or value.casefold() != fact["value"].casefold():
                return False
    return True


class EditTracker:
    """Keep evidence only within this task. Both APK conditions use the same tracker."""

    def __init__(self, goal):
        self.goal = goal
        self.active = ""
        self.draft = {}
        self.submitted = {}
        self.seen = {}

    def _public(self, text):
        return in_goal(text, self.goal)

    def observe(self, before, action, after):
        old, new = area(before), area(after)
        name = subject(before) if old == "edit" else ""
        if name and name != self.active:
            self.active, self.draft = (name if self._public(name) else ""), {}
        target = before.element(action.element)
        clicked = target.name if target and action.type == "click" else ""
        save = bool(action.type == "click" and target and any(re.fullmatch("save(?: and close)?", v, re.I)
                                    for v in (clicked, target.tooltip)))
        result = ""
        if new == "create" and (self.active or save):
            # Android reuses the new-record settings panels on the edit form.
            settings = displayed(after)
            if self.active and clicked and settings.get(LOCATION) == clicked and self._public(clicked):
                self.draft[LOCATION] = clicked
                result = "field_set"
            if save and MINIMUM in settings:
                amount = settings[MINIMUM]
                if any(re.fullmatch(r"Min(?:imum|\.) stock amount", e.name, re.I)
                       and e.value == amount and "type" in e.actions for e in before.elements):
                    if self.active and self._public(amount):
                        self.draft[MINIMUM] = amount
                    result = "field_set"
        if new == "edit" and subject(after) and subject(after) != self.active:
            self.active, self.draft = "", {}
        if new not in ("edit", "create", "other") or clicked.casefold() in ("cancel", "discard"):
            if save and self.active and self.draft and new in ("products", "overview"):
                for field, value in self.draft.items():
                    key = (self.active.casefold(), field)
                    self.submitted[key] = value
                    self.seen.pop(key, None)
                result = "edit_submitted"
            self.active, self.draft = "", {}
        # Only a later display for the same record can verify or contradict a submission.
        current = self.active if new == "create" else subject(after)
        if current and not self.draft and (self.submitted or self.seen):
            for field, value in displayed(after).items():
                key = (current.casefold(), field)
                expected = self.submitted.get(key) or self.seen.get(key)
                if not expected:
                    continue
                self.submitted.pop(key, None)
                if value.casefold() == expected.casefold():
                    self.seen[key] = expected
                else:
                    self.seen.pop(key, None)
        return result

    def note(self):
        if not self.submitted:
            return ""
        entries = [f"{name} {field.lower()} {value}" for (name, field), value in self.submitted.items()]
        return "Submitted " + ", ".join(entries[-3:]) + ". Check before repeating."
