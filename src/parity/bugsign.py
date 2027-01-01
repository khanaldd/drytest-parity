"""The reported bug, seen in an app run's own stored data (dataset/<bug>/signature.json, key "live").

Both APK runs of a bug, the APK alone and the APK with the website's memory, are watched with the same rules and end
at the same point: the first step after which the stored data shows the reported failure. The steps, tokens and time
to that point are what the comparison measures, and steps after it (checking, saving again) no longer count.

The rules read only the run's own data and steps, never the website's: the APK alone runs before the website, so
there is nothing to compare with, and agents choose their own values in report mode (report_task.py), so a value of
the website's run could not be expected anyway.

    "live": {
      "after": [{"click": "save playlist"}, {"click": "save"}],
      "when": [{"probe": "playlists", "count": 0}],
      "note": "why these rules show the bug"
    }

after: steps the run performed, in this order (each one later than the one before); the data is read from the step
that completes the list on. Empty: from the start.
after_any: in place of `after`, a list of such lists: a report that names several ways to the bug (Pinkt #335: a bookmark
marked as read from its menu, by opening it or in its editor). The first list to be completed counts.
never: steps with which the agent makes this very data itself: once one was performed, the data proves nothing in this run
(Capy Reader #983: the button "Mark as read" makes a read article unread, 2026-12-30).
  {"click": WORDS}          a click on a control whose name contains WORDS (case and spacing aside)
  {"click_exact": NAME}     a click on a control named exactly NAME
  {"chose": WORDS}          a click on a control whose name contains WORDS, or a typed or chosen text containing them
  {"type_into": WORDS}      a text typed into a field whose name contains WORDS ("number": true: a number other than 0;
                            "text": REGEX: a text in which REGEX is found, capitals aside; "whole": true: not one that was
                            typed on behind what the field held)
when: every condition holds on the data read after the step:
  {"probe": P, "count": N}               the probe lists N entries
  {"probe": P, "count_at_least": N}
  {"probe": P, "item": [TEST, ...]}      some entry passes every test
  {"probe": P, "values": KEY, "test": TEST, "more_than_at_gate": true}
      the values of KEY over all entries (a list key such as "bills.*.comment" counts each of its values) that pass
      TEST are more than when `after` was completed (without more_than_at_gate: there is at least one)
  {"probe": P, "not_grown": true}        the probe lists no more entries than before the step that last completed `after`
hold_s: the data must go on showing the bug for this long, for a rule on something that is missing: the client may still be
sending it (Fossify #1019: an event needs about 80 s, and one run was counted 5 s after the save, 2026-12-31).
or: a list of further complete rules ({"after", "when", ...}), for a bug that the report's steps reach in another order.
TEST: {"field": KEY, "op": OP, "value": V}, OP one of == != >= > <= < empty not_empty contains not_contains matches
not_matches ("values" conditions give no "field").

A probe that could not be read makes every condition on it false: a server that did not answer is not a bug.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .dates import days_of

SETTLE_S = 3.0  # the data is read once more after this long before a run is ended at the bug

_STEP_RULES = ("click", "click_exact", "chose", "type_into")
_OPS = ("==", "!=", ">=", ">", "<=", "<", "empty", "not_empty", "contains", "not_contains", "matches", "not_matches", "in",
        "same_items", "on_day", "days_from_today")


@dataclass(frozen=True)
class LiveSignature:
    after: tuple[dict[str, Any], ...]
    when: tuple[dict[str, Any], ...]
    note: str = ""
    other_ways: tuple[tuple[dict[str, Any], ...], ...] = ()  # the further lists of `after_any`; `after` is the first
    never: tuple[dict[str, Any], ...] = ()
    hold_s: int = 0
    others: tuple["LiveSignature", ...] = ()  # the rules under "or"


_NO_VALUE = ("empty", "not_empty")  # ops that compare with nothing


def _check_test(test: Any, field_needed: bool) -> None:
    if not isinstance(test, dict) or test.get("op") not in _OPS or (field_needed and not isinstance(test.get("field"), str)):
        raise ValueError(f"a test needs an op ({', '.join(_OPS)})" + (" and a field" if field_needed else ""))
    unknown = set(test) - {"field", "op", "value", "value_of", "offset_days"}
    if unknown:
        raise ValueError(f"unknown test fields {sorted(unknown)}")
    if "offset_days" in test and (not field_needed or not isinstance(test.get("value_of"), str)
                                  or "value" in test or test["op"] != "==" or type(test["offset_days"]) is not int):
        raise ValueError("offset_days requires an integer and an item equality comparing two date fields")
    if test["op"] not in _NO_VALUE and "value" not in test and "value_of" not in test:
        raise ValueError(f"the op '{test['op']}' needs a value (or value_of)")
    if test["op"] == "in" and (not isinstance(test.get("value"), list) or not test["value"] or "value_of" in test):
        raise ValueError("the op 'in' needs a non-empty list of values")
    if test["op"] in ("matches", "not_matches"):
        try:
            re.compile(str(test.get("value", "")))
        except re.error as exc:
            raise ValueError(f"not a valid regular expression: {exc}") from exc


def validate_conditions(conds: Any, probes: set[str] | None = None) -> None:
    """ValueError when conditions are malformed: each names a known probe (when `probes` is given) and has exactly one
    kind of check, with values of the right type (2026-12-10: a count "abc" was accepted and failed only mid-run, and a
    misspelled probe made a condition that could never hold)."""
    if not isinstance(conds, list):
        raise ValueError("conditions are a list")
    for cond in conds:
        if not isinstance(cond, dict) or not isinstance(cond.get("probe"), str):
            raise ValueError("each condition names its probe")
        if probes is not None and cond["probe"] not in probes:
            raise ValueError(f"unknown probe '{cond['probe']}' (the site has: {', '.join(sorted(probes))})")
        unknown = set(cond) - {"probe", "count", "count_at_least", "item", "values", "test", "more_than_at_gate", "not_grown"}
        if unknown:
            raise ValueError(f"unknown condition fields {sorted(unknown)}")
        kinds = {"count", "count_at_least", "item", "values", "not_grown"} & set(cond)
        if len(kinds) != 1:
            raise ValueError("each condition has one of: count, count_at_least, item, values, not_grown")
        if cond.get("not_grown", True) is not True:
            raise ValueError("'not_grown' is true")
        for key in ("count", "count_at_least"):
            if key in cond and (isinstance(cond[key], bool) or not isinstance(cond[key], int) or cond[key] < 0):
                raise ValueError(f"'{key}' is a whole number of entries, not {cond[key]!r}")
        if "item" in cond:
            if not isinstance(cond["item"], list) or not cond["item"]:
                raise ValueError("'item' is a list of tests")
            for test in cond["item"]:
                _check_test(test, True)
        if "values" in cond:
            if not isinstance(cond["values"], str):
                raise ValueError("'values' names a field")
            _check_test(cond.get("test"), False)
        if "more_than_at_gate" in cond and not isinstance(cond["more_than_at_gate"], bool):
            raise ValueError("'more_than_at_gate' is true or false")


def parse_live(data: Any) -> LiveSignature:
    """The live rules of a signature file's content. ValueError when they are malformed."""
    if not isinstance(data, dict):
        raise ValueError("'live' must be an object")
    ways = data.get("after_any", [data.get("after") or []])
    when = data.get("when")
    if "after_any" in data and ("after" in data or not isinstance(ways, list) or not ways or not all(ways)):
        raise ValueError("'after_any' is a list of lists of rules, none empty, in place of 'after'")
    never = data.get("never", [])
    for after in (*ways, never):
        if not isinstance(after, list) or any(not isinstance(rule, dict) or len(set(rule) & set(_STEP_RULES)) != 1
                                              for rule in after):
            raise ValueError(f"each 'after' or 'never' rule has one of: {', '.join(_STEP_RULES)}")
        for rule in after:
            if "text" in rule and "type_into" not in rule:
                raise ValueError("'text' belongs to a 'type_into' rule")
            try:
                re.compile(rule.get("text", ""))
            except (re.error, TypeError) as exc:
                raise ValueError(f"'text' is no pattern: {exc}") from exc
    if not isinstance(when, list) or not when:
        raise ValueError("'when' must be a list with at least one condition")
    validate_conditions(when)
    first, *others = (tuple(after) for after in ways)
    hold_s = data.get("hold_s", 0)
    if isinstance(hold_s, bool) or not isinstance(hold_s, int) or not 0 <= hold_s <= 300:
        raise ValueError("'hold_s' is a number of seconds up to 300")
    further = data.get("or", [])
    if not isinstance(further, list) or any(isinstance(rule, dict) and "or" in rule for rule in further):
        raise ValueError("'or' is a list of further rules without an 'or' of their own")
    return LiveSignature(first, tuple(when), str(data.get("note", "")), tuple(others), tuple(never), hold_s,
                         tuple(parse_live(rule) for rule in further))


def load_live(root: Path, bug: str) -> LiveSignature | None:
    """The live rules of a bug, or None when its signature file has none (or none that can be read)."""
    path = root / "dataset" / bug / "signature.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or "live" not in data:
        return None
    try:
        return parse_live(data["live"])
    except ValueError:
        return None


def load_crash(root: Path, bug: str) -> tuple[str, ...]:
    """What the crash report of a crash bug holds ("crash" in its signature file); () for the bugs that store wrong data.
    An app that closes for another reason has not shown the reported bug."""
    try:
        data = json.loads((root / "dataset" / bug / "signature.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    words = data.get("crash") if isinstance(data, dict) else None
    return tuple(words) if isinstance(words, list) and all(isinstance(word, str) and word for word in words) else ()


def _norm(text: Any) -> str:
    return " ".join(str(text or "").split()).casefold()


def _view(step: Any) -> dict[str, Any]:
    """A step as the record's dict (StepRecord objects and record.json entries alike)."""
    if isinstance(step, dict):
        return step
    return {"index": step.index, "action": step.action, "target": step.target, "error": step.error}


def _step_matches(rule: dict[str, Any], step: dict[str, Any]) -> bool:
    if step.get("error"):
        return False
    action = step.get("action") or {}
    kind = action.get("type")
    name = _norm((step.get("target") or {}).get("name", ""))
    text = str(action.get("text") or "").strip()
    if "click" in rule:
        return kind == "click" and _norm(rule["click"]) in name
    if "click_exact" in rule:
        return kind == "click" and name == _norm(rule["click_exact"])
    if "chose" in rule:
        words = _norm(rule["chose"])
        return (kind == "click" and words in name) or (kind in ("type", "select") and words in _norm(text))
    if kind != "type" or not text or _norm(rule["type_into"]) not in name:
        return False
    if rule.get("whole") and action.get("added"):
        return False
    if rule.get("text") and not re.search(rule["text"], text, re.IGNORECASE):
        return False
    if rule.get("number"):
        try:
            return float(text.replace(",", ".")) != 0
        except ValueError:
            return False
    return True


def gate_step(signature: LiveSignature, steps: list[Any]) -> int | None:
    """The number of the step that completed `after` or, of several ways (`after_any`), the first one to be complete;
    None while none is."""
    done = [step for step in (_way_done(way, steps) for way in (signature.after, *signature.other_ways)) if step is not None]
    done += [step for step in (gate_step(rule, steps) for rule in signature.others) if step is not None]
    return min(done, default=None)


def _way_done(after: tuple[dict[str, Any], ...], steps: list[Any]) -> int | None:
    """The number of the step that completed `after` (0 when it is empty), or None while it is not complete.

    A rule with "not_since": WORDS (or a list of such) matches only if no performed click on a control named with WORDS came after the
    step that matched the rule before it (Invoice Ninja: the product is picked while the Tasks tab is still open)."""
    if not after:
        return 0
    reached = [False] * len(after)  # a step completed the list up to this rule
    blocked = [False] * len(after)  # a "not_since" click came after the step that completed the rule before
    for step in map(_view, steps):
        for at, rule in enumerate(after):
            since = rule.get("not_since") or []
            if any(_step_matches({"click": words}, step) for words in ([since] if isinstance(since, str) else since)):
                blocked[at] = True
        for at in reversed(range(len(after))):  # from the last rule on: one step completes one rule only
            if (at == 0 or reached[at - 1]) and not blocked[at] and _step_matches(after[at], step):
                if at + 1 == len(after):
                    return int(step["index"])
                reached[at] = True
                blocked[at + 1] = False  # counted from here
    return None


def _entries(state: dict[str, Any], probe: str) -> list[Any] | None:
    entry = state.get(probe) if isinstance(state, dict) else None
    if not isinstance(entry, dict) or "data" not in entry or entry.get("status", 200) != 200:
        return None
    data = entry["data"]
    if isinstance(data, list):
        return data
    return [data] if isinstance(data, dict) else None


def _empty(value: Any) -> bool:
    if isinstance(value, list):
        return all(_empty(item) for item in value)
    return value is None or (isinstance(value, str) and not value.strip())


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def passes(value: Any, op: str, wanted: Any = None) -> bool:
    if op == "in":
        return any(passes(value, "==", candidate) for candidate in wanted)
    if op == "empty":
        return _empty(value)
    if op == "not_empty":
        return not _empty(value)
    if op in ("contains", "not_contains"):
        text = json.dumps(value, ensure_ascii=False) if isinstance(value, (list, dict)) else str(value or "")
        found = _norm(wanted) in _norm(text)
        return found if op == "contains" else not found
    if op in ("matches", "not_matches"):
        if not isinstance(value, str):
            return False
        found = re.search(str(wanted), value) is not None
        return found if op == "matches" else not found
    if op == "same_items":  # a list with exactly these entries, in any order
        return (isinstance(value, list) and isinstance(wanted, list)
                and sorted(map(str, value)) == sorted(map(str, wanted)))
    if op == "days_from_today":  # a stored date or moment so many days after today (before it: a negative number)
        return (date.today() + timedelta(days=int(wanted))).isoformat() in days_of(value)
    if op == "on_day":  # a stored date or moment that falls on this day
        return str(wanted) in days_of(value)
    a, b = _number(value), _number(wanted)
    if op in ("==", "!="):
        same = a == b if a is not None and b is not None else str(value) == str(wanted)
        return same if op == "==" else not same
    if a is None or b is None:
        return False
    return {">=": a >= b, ">": a > b, "<=": a <= b, "<": a < b}[op]


def _item_passes(entry: dict[str, Any], test: dict[str, Any]) -> bool:
    """One test on one entry. "value_of": KEY compares with another field of the same entry (kitshn: the plan's
    servings with its recipe's); an entry without that field fails the test."""
    if "value_of" in test:
        other = entry.get(test["value_of"])
        if other is None:
            return False
        value = entry.get(test["field"])
        if "offset_days" in test:
            try:
                expected = date.fromisoformat(str(other).split(" ", 1)[0]) + timedelta(days=test["offset_days"])
                return date.fromisoformat(str(value)) == expected
            except (ValueError, OverflowError):
                return False
        return passes(value, test["op"], other)
    return passes(entry.get(test["field"]), test["op"], test.get("value"))


def _count_values(state: dict[str, Any], cond: dict[str, Any]) -> int | None:
    entries = _entries(state, cond["probe"])
    if entries is None:
        return None
    test = cond["test"]
    total = 0
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        value = entry.get(cond["values"])
        for item in value if isinstance(value, list) else [value]:
            total += passes(item, test["op"], test.get("value"))
    return total


def holds(cond: dict[str, Any], state: dict[str, Any], gate_state: dict[str, Any], earlier: dict[str, Any] | None = None) -> bool:
    entries = _entries(state, cond["probe"])
    if entries is None:
        return False
    if cond.get("not_grown"):
        had = _entries(earlier or {}, cond["probe"])
        return had is not None and len(entries) <= len(had)
    if "count" in cond:
        return len(entries) == int(cond["count"])
    if "count_at_least" in cond:
        return len(entries) >= int(cond["count_at_least"])
    if "item" in cond:
        return any(isinstance(entry, dict) and all(_item_passes(entry, test) for test in cond["item"])
                   for entry in entries)
    now = _count_values(state, cond)
    if not cond.get("more_than_at_gate"):
        return bool(now)
    before = _count_values(gate_state, cond)
    return now is not None and now > (before or 0)


def describe(signature: LiveSignature) -> str:
    return signature.note or "the stored data shows the reported bug"


class BugWatch:
    """Follows one app run: `after_step` after every step whose data was read; the text when the bug shows."""

    def __init__(self, signature: LiveSignature, before: dict[str, Any], settle_s: float = SETTLE_S,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.signature = signature
        self._states: dict[int, dict[str, Any]] = {0: before}
        self.settle_s = settle_s
        self._sleep = sleep
        self.held_s = 0.0  # spent on hold_s: the tool's time, not the agent's

    def _gate_state(self, gate: int) -> dict[str, Any]:
        known = [index for index in self._states if index <= gate]
        return self._states[max(known)] if known else {}

    def shows(self, steps: list[Any], state: dict[str, Any]) -> bool:
        return any(self._shows(rule, steps, state) for rule in (self.signature, *self.signature.others))

    def _shows(self, signature: LiveSignature, steps: list[Any], state: dict[str, Any]) -> bool:
        alone = replace(signature, others=())
        gate = gate_step(alone, steps)
        if gate and any(cond.get("not_grown") for cond in signature.when):
            # The step that failed may be a later one: ownCloud's first "Keep both" was for another file and worked, the second
            # was the reported one (owncloud-4222, 2027-01-01).
            while (later := gate_step(alone, [s for s in steps if _view(s)["index"] > gate])):
                gate = later
        if gate is None or any(_step_matches(rule, step) for rule in signature.never for step in map(_view, steps)):
            return False
        gate_state = self._gate_state(gate)
        earlier = self._gate_state(gate - 1) if gate > 0 else gate_state
        return all(holds(cond, state, gate_state, earlier) for cond in signature.when)

    def after_step(self, steps: list[Any], state: dict[str, Any]) -> str | None:
        index = int(_view(steps[-1])["index"]) if steps else 0
        self._states[index] = state
        return describe(self.signature) if self.shows(steps, state) else None

    def confirm(self, read: Callable[[], dict[str, Any] | None], steps: list[Any]) -> bool:
        """Whether the data still shows the bug a moment later (a client may store after its screen settled)."""
        if self.settle_s > 0:
            self._sleep(self.settle_s)
        again = read()
        if again is None or not self.shows(steps, again):
            return False
        start = time.monotonic()
        try:
            while self.settle_s > 0 and time.monotonic() - start < self.signature.hold_s:
                self._sleep(5.0)
                again = read()
                if again is not None and not self.shows(steps, again):
                    return False
            return True
        finally:
            self.held_s += time.monotonic() - start


def first_match(signature: LiveSignature, steps: list[dict[str, Any]], states: dict[int, dict[str, Any]],
                before: dict[str, Any]) -> int | None:
    """After the run: the first step whose stored data (steps/step-NN-state.json) shows the bug, as the live watch
    would have seen it. Steps without a reading are not looked at, as in the run."""
    watch = BugWatch(signature, before, settle_s=0)
    if signature.hold_s:  # a rule on something missing: what came in late takes it back
        last = [n for n, step in enumerate(steps) if states.get(int(step["index"])) is not None]
        for n in last:
            watch.after_step(steps[: n + 1], states[int(steps[n]["index"])])
        if not last or not watch.shows(steps, states[int(steps[last[-1]]["index"])]):
            return None
        watch = BugWatch(signature, before, settle_s=0)
    for number, step in enumerate(steps):
        state = states.get(int(step["index"]))
        if state is None:
            continue
        if watch.after_step(steps[: number + 1], state) is not None:
            return int(step["index"])
    return None
