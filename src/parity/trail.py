"""Trails: the way through the app that reached each part of the task in earlier runs, kept by the test.

The website's memory says WHAT to do, in the website's words; it cannot say WHERE in this app. In the long-journey
batch of 2026-12-08 the agents lost most of their steps on that: the way to the form that makes a product (Grocy #758:
29 steps in the app alone, 9 with the website's memory), a project's members (MoneyBuster), a photo's author (Piwigo).
Grocy #758's purchase form is saved only after a due date is chosen, and its save button is named "Scan": the website's
memory cannot know either, and two runs of 100 and 95 steps spent about 40 of them finding out.

A run that reached a part has found the way. This module keeps it for the next run of the same app version: every step
that worked (a tap, a typed or chosen value, a key, Back, and the step that stored the part), as the screen it was done
on and the control it used, with every loop taken out (a screen the run came back to cuts the walk back to its first
visit), so that only the way that worked is left. A value of the website's memory (the product's name) is kept as a slot
that names the value, not as text, so the next run types its own.

Two uses, both by screen and control, never by position:
- beside the controls of the screen, a note: "worked before: opened <screen>";
- the way itself: when the screen is one a trail passed and the control is on it, the test performs that step without
  asking the LLM (autopilot, no tokens), and checks that the screen it reaches is the one the trail reached. If not, that
  step of the trail is not used again in this run and the agent decides. The agent is asked only where the trail has
  no step, or where it did not hold.

Two modes. `route` (level `trail`): only the taps that open screens on the way to a part's form, up to the first value
of the part; the values and the saving step stay with the agent. `drive` (level `drive`): the whole way, values and
saving step included. The step that stores the part is performed by the test only when every step before it in the
way was performed by the test in this run, so a form is never saved half filled by the test.

This is the memory of an app, not of a website: it is learned from runs of the app, so a result with it (levels `trail`
and `drive`) must be reported apart from the website's memory alone, and with the runs that learned it named.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from .files import swap_in

FORMAT = 2
MAX_AUTOPILOT_STREAK = 60  # steps in a row the test performs itself, so a stale trail cannot run on
MODES = ("route", "drive")
KINDS = ("click", "type", "press", "back", "select", "scroll")  # what a step of a way can be
_SHORTEST_VALUE = 3  # shorter values would be found inside unrelated words


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def slot(number: int) -> str:
    """How a trail writes 'the part's value number N': a letter between brackets that no screen text contains."""
    return f"⟦{chr(97 + number)}⟧"


def _slot_number(token: str) -> int:
    return ord(token) - 97


@dataclass(frozen=True)
class Edge:
    """One step of a way. On the screen `here`, the control `control` (role, name, position among controls of that
    role and name) was used and the screen became `there` (the same screen, for a typed value). `here_desc` and
    `there_desc` are words for people and for the agent.

    `kind` is what was done; `text` the typed or chosen text, or the key; both the control's name and the text may hold
    slots (`slot(n)`) where the memory's value number n was. `after_form`: the step came after the first value of the
    part was entered, so it is not part of the way to the form. `sets`: the step entered one of the part's values (typed
    it, or chose it in a list): a loop that holds such a step is not a loop, so it is never taken out. `stores`: the
    stored data showed the part was reached at this step."""

    here: str
    control: tuple[str, str, int]
    there: str
    here_desc: str
    there_desc: str
    kind: str = "click"
    text: str = ""
    submit: bool = False
    after_form: bool = False
    stores: bool = False
    sets: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["control"] = list(self.control)
        return data

    @classmethod
    def from_dict(cls, data: Any) -> Edge:
        role, name, nth = data["control"]
        kind = str(data.get("kind", "click"))
        if kind not in KINDS:
            raise ValueError(f"unknown step kind {kind!r}")
        return cls(str(data["here"]), (str(role), str(name), int(nth)), str(data["there"]),
                   str(data.get("here_desc", "")), str(data.get("there_desc", "")), kind, str(data.get("text", "")),
                   bool(data.get("submit", False)), bool(data.get("after_form", False)), bool(data.get("stores", False)),
                   bool(data.get("sets", False)))


def _last_visit(groups: list[list[Any]], screen: str) -> int | None:
    for index in range(len(groups) - 1, -1, -1):
        if groups[index][0] == screen:
            return index
    return None


def _sets_a_value(groups: list[list[Any]], start: int, repeated: set[int]) -> bool:
    """Whether what would be cut (the step that left the screen at `start`, and every screen and step after it) holds
    a step that entered a value that is not entered again later."""
    left = [groups[start][2]] if groups[start][2] is not None else []
    later = [step for group in groups[start + 1:] for step in group[1] + ([group[2]] if group[2] is not None else [])]
    return any(step.sets and id(step) not in repeated for step in left + later)


def _repeated_values(walk: list[Edge]) -> set[int]:
    """The steps (by identity) that entered a value and are done again later in the walk (the same control, the same
    text). They no longer protect the loop they are in: the later one makes the value as it was. Without this, an agent
    that went round and entered the product's name twice would leave a way that goes round too."""
    return {id(edge) for index, edge in enumerate(walk) if edge.sets and any(
        later.sets and later.kind == edge.kind and later.control == edge.control and later.text == edge.text
        for later in walk[index + 1:])}


def loop_erased(walk: list[Edge]) -> list[Edge]:
    """The walk without its loops, so that only the way that led somewhere is left.

    The way is a row of screens, each with the steps done on it (a typed value, a switch: they leave the screen as it
    is) and the step that left it. A step that starts on a screen the way already stood on, or that reaches one, cuts
    the way back to the latest visit of that screen: the steps of the loop are dropped, but what was done on that screen
    stays (a typed value is still typed after a visit to another screen and back). A loop that holds a step that
    entered a value is not cut: the screen looks the same after choosing a location in a list and coming back, but the
    location is chosen (Grocy #758: the product's location and unit are chosen on screens the form comes back from). A
    step that stored the part is never cut either: the same screen after it is not the same state."""
    repeated = _repeated_values(walk)
    groups: list[list[Any]] = []  # [screen, steps done on it, the step that left it or None]
    for edge in walk:
        if not groups or groups[-1][0] != edge.here:
            known = _last_visit(groups, edge.here)
            if known is None or _sets_a_value(groups, known, repeated):
                groups.append([edge.here, [], None])
            else:
                del groups[known + 1:]
                groups[known][2] = None
        current = groups[-1]
        if edge.here == edge.there:
            if edge not in current[1]:
                current[1].append(edge)
        elif edge.stores:
            current[2] = edge
            groups.append([edge.there + "*", [], None])
        else:
            back = _last_visit(groups, edge.there)
            if back is None or _sets_a_value(groups, back, repeated):
                current[2] = edge
                groups.append([edge.there, [], None])
            else:
                del groups[back + 1:]
                groups[back][2] = None
    way: list[Edge] = []
    for _, done_here, left_by in groups:
        way += done_here
        if left_by is not None:
            way.append(left_by)
    return way


TAG = "⟦#⟧"  # where the run's random tag was: every run of an app has its own, in the names it makes


def to_template(edge: Edge, values: list[str], tag: str = "") -> Edge:
    """The step with the memory's values written as slots: a control whose name holds a value (a list row, an option),
    a typed text that is a value. What is left of the run's random `tag` (the product's name has it; the memory of a
    later part may hold only a word of the name, such as the search word) is written as TAG."""
    usable = sorted(((n, _norm(v)) for n, v in enumerate(values) if n < 26 and len(_norm(v)) >= _SHORTEST_VALUE),
                    key=lambda item: -len(item[1]))
    role, name, nth = edge.control
    for number, value in usable:
        name = name.replace(value, slot(number))
    text = edge.text
    if edge.kind in ("type", "select"):
        for number, value in usable:
            if _norm(text) == value:
                text = slot(number)
                break
    if len(tag.strip()) >= _SHORTEST_VALUE:
        pattern = re.compile(re.escape(tag.strip()), re.IGNORECASE)
        name = pattern.sub(TAG, name)
        if edge.kind in ("type", "select"):
            text = pattern.sub(TAG, text)
    return replace(edge, control=(role, name, nth), text=text)


def _fill(text: str, values: list[str], fold: bool, tag: str = "") -> str | None:
    """The text with each slot replaced by this run's value, and TAG by this run's tag; None if a slot has no value (or
    TAG is met and the run has no tag)."""
    out: list[str] = []
    position = 0
    while position < len(text):
        char = text[position]
        if char == "⟦":
            end = text.find("⟧", position)
            if end != position + 2:
                return None
            if text[position + 1] == "#":
                if not tag.strip():
                    return None
                out.append(_norm(tag) if fold else tag.strip())
                position = end + 1
                continue
            number = _slot_number(text[position + 1])
            if not 0 <= number < len(values):
                return None
            out.append(_norm(values[number]) if fold else values[number])
            position = end + 1
        else:
            out.append(char)
            position += 1
    return "".join(out)


def resolve_control(edge: Edge, values: list[str], tag: str = "") -> tuple[str, str, int] | None:
    role, name, nth = edge.control
    filled = _fill(name, values, fold=True, tag=tag)
    return None if filled is None else (role, filled, nth)


def resolve_text(edge: Edge, values: list[str], tag: str = "") -> str | None:
    return _fill(edge.text, values, fold=False, tag=tag)


def part_key(index: int, intent: str) -> str:
    """The name of a part in the trail file: its place and a short fingerprint of what the website did, so a changed
    task does not use the trail of another."""
    return f"{index}:{hashlib.sha256(' '.join(intent.split()).casefold().encode('utf-8')).hexdigest()[:8]}"


def _changes_state(edge: Edge) -> bool:
    """A step that leaves something on the screen as the way needs it: a value, a choice, a switch."""
    return edge.kind in ("type", "select") or edge.sets or edge.here == edge.there


class Trails:
    """The trails of one app version, in one JSON file."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self.parts: dict[str, list[Edge]] = {}
        self.problem = ""
        if path is not None and path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if data.get("format") != FORMAT:
                    raise ValueError(f"format {data.get('format')!r}, expected {FORMAT}")
                self.parts = {key: [Edge.from_dict(edge) for edge in edges] for key, edges in data["parts"].items()}
            except (OSError, ValueError, KeyError, TypeError) as exc:
                self.parts = {}
                self.problem = f"{path} was not read ({exc}); the run starts without trails"

    def get(self, key: str) -> list[Edge]:
        return self.parts.get(key, [])

    def learn(self, key: str, way: list[Edge]) -> bool:
        """Keep the way a run took to a part, if it is a way (not empty) and not the one already kept."""
        if not way or self.parts.get(key) == way:
            return False
        self.parts[key] = way
        return True

    def save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"format": FORMAT, "parts": {key: [edge.to_dict() for edge in edges] for key, edges in self.parts.items()}}
        temporary = self.path.with_suffix(".json.tmp")
        temporary.write_bytes((json.dumps(data, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))
        swap_in(temporary, self.path)


def open_trails(path: Path, seed: Path | None = None) -> tuple[Trails, str]:
    """The trails of one app version, and a line for the log. A version that has none yet starts from those of the
    version before it, when `seed` names a file that has some: the way through the app that worked on the version with
    the bug is tried first on the version with the fix (a step that does not hold there is given up, as always). The seed
    is only read; what a run learns goes to `path`."""
    trails = Trails(path)
    if trails.problem:
        return trails, trails.problem
    if not trails.parts and seed is not None:
        older = Trails(seed)
        if older.parts and not older.problem:
            trails.parts = dict(older.parts)
            return trails, f"started from the trails of the version before ({seed.name}), none of its own yet"
    return trails, ""


class TrailSession:
    """The trails as one run uses and extends them."""

    def __init__(self, trails: Trails, keys: list[str], autopilot: bool = True, mode: str = "drive",
                 record_only: bool = False) -> None:
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}, not {mode!r}")
        # record_only: the run teaches the next ones and is itself not changed: nothing is shown or performed from the
        # trails (an app run without memory, or with the website's memory alone, records what worked)
        self.record_only = record_only
        if record_only:
            autopilot = False
        self.trails = trails
        self.keys = keys  # the key of each part of the website's memory, in order
        self.autopilot = autopilot
        self.mode = mode
        self.failed: set[tuple[int, int]] = set()  # (part, step of its trail) that did not hold in this run
        self.performed: set[tuple[int, int]] = set()  # (part, step of its trail) the test performed in this run
        self.learned = 0
        self.dirty = False

    def way(self, part: int) -> list[Edge]:
        return self.trails.get(self.keys[part]) if 0 <= part < len(self.keys) else []

    def _allowed(self, edge: Edge) -> bool:
        """Whether the mode lets the test perform this step: `route` only the taps that open screens on the way to the
        form; `drive` every step."""
        if self.mode == "drive":
            return True
        return edge.kind == "click" and edge.here != edge.there and not edge.after_form and not edge.stores

    def next_edge(self, part: int, screen: str) -> tuple[int, Edge] | None:
        """The step of the part's way that the test may perform itself on this screen: the first not yet performed, not
        one that failed earlier in this run. The step that stores the part only after every step before it that sets
        something (a typed or chosen value, a switch) was performed by the test in this run: a tap that only opens a
        screen may be skipped (a permission dialog that does not come this time), a value never."""
        if self.record_only:
            return None
        way = self.way(part)
        for index, edge in enumerate(way):
            key = (part, index)
            if edge.here != screen or key in self.failed or key in self.performed or not self._allowed(edge):
                continue
            if edge.stores and not all((part, earlier) in self.performed
                                       for earlier, step in enumerate(way[:index]) if _changes_state(step)):
                continue
            return index, edge
        return None

    def mark_performed(self, part: int, index: int) -> None:
        self.performed.add((part, index))

    def mark_failed(self, part: int, index: int) -> None:
        self.failed.add((part, index))

    def notes(self, part: int, screen: str, controls: dict[tuple[str, str, int], int],
              values: list[str] | None = None, tag: str = "") -> dict[int, str]:
        """Element number -> 'worked before: opened <screen>' for the controls of this screen that a way to the part
        used to open another screen. `controls` maps a control (role, name, position) to its element number."""
        notes: dict[int, str] = {}
        if self.record_only:
            return notes
        for edge in self.way(part):
            if edge.here != screen or edge.kind != "click" or edge.here == edge.there or not self._allowed(edge):
                continue
            control = resolve_control(edge, values or [], tag)
            if control in controls:
                notes[controls[control]] = f"worked before, toward part {part + 1}: opened {edge.there_desc}"
        return notes

    def learn(self, part: int, way: list[Edge]) -> None:
        """A part was reached: keep the way this run took (loops taken out). A longer way does not replace a shorter
        one that still held in this run (a run that wandered must not spoil a good trail)."""
        if not 0 <= part < len(self.keys):
            return
        kept = self.trails.get(self.keys[part])
        if kept and len(way) > len(kept) and not any((part, index) in self.failed for index in range(len(kept))):
            return
        if self.trails.learn(self.keys[part], way):
            self.learned += 1
            self.dirty = True

    def save(self) -> None:
        if self.dirty:
            self.trails.save()
            self.dirty = False
