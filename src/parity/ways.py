"""Known ways: what the memory arm's own earlier runs did in this app, so that known steps need no decision.

The website's memory says what to do. It cannot say where in this app, so the model works that out at every step, also at
a step an earlier run with memory has already found. In 19 such runs up to 75 % of the steps had been done before, and the
model's time on them was 40 % of the run time.

A way is learned from the saved evidence of a run with memory that proved its bug by the stored data, and never from a
run of the APK alone. It holds the steps before the one that showed the bug: that one stays the model's. A run without
that proof teaches its sign-in only, which it proved itself by going on after it.

The memory performs a step of a way only when all of this holds, and else the model decides:
- the screen is exactly the one the step was done on: place, title and every listed control, by role and name. A screen
  that lists no control says nothing about where one is, so the model decides there;
- the control is there and takes the action;
- every step before it has been done in this run; only a scroll and a tap that sent something away (a dialog's Dismiss)
  may be missing;
- the step names no day or time, which would be another one today, unless its control is a record this run made itself (it
  carries the run's code) and only one control has that name.
After it, the screen must become the one it became before. If it does not, the model goes on at once. The memory may
continue later, from a screen it knows, but not after the model did something that matters and is not in the way, and not
after MAX_SURPRISES such screens in a row: from then on the run is not the one the memory knows.

Two uses: the same report again takes the whole way; another report on the same app takes only its start, up to
the end of the sign-in, with this run's own address. A result with known ways is a run WITH EXPERIENCE. It must be
reported apart from the first run with the website's memory, with the runs it learned from.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from .models import Action, Observation
from .policy import validate_action

FORMAT = 1
SETTLE_S = 2.5  # how long the screen a known step leads to may take: the model's thinking time used to cover that
MIN_AFTER = 3  # steps a run must have done after its sign-in to show that the sign-in worked
LINES = 4  # steps of the way told to the model when it decides
KNOWN = "(known) "
DONE = "its way is done"
MAX_SURPRISES = 2  # screens in a row that came out other than before, with no step of the way in between
KINDS = ("click", "long_press", "type", "select", "press", "back", "scroll")
SECRET = re.compile(r"<<\w+>>")
_ADDRESS = re.compile(r"(?:https?://)?\d{1,3}(?:\.\d{1,3}){3}:\d+")
_LEAVING = re.compile(r"^(?:back|close|cancel|dismiss|navigate up|go back|collapse)\b", re.I)
_SENT_AWAY = re.compile(r"^(?:dismiss|cancel|not now|later|skip|no,? thanks|don.t allow|deny)\b", re.I)
_CODE = re.compile(r"\bwith the code (\w{6,})")  # the report's test notes: every run ends its names with its own code
CODE = "⟦code⟧"
TIME = "⟦time⟧"  # a calendar's rows say another hour at every run
_LONG = r"(?:january|february|march|april|june|july|august|september|october|november|december)"
_SHORT = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)"
_DATED = re.compile(
    r"\b(?:today|tomorrow|yesterday|(?:mon|tues|wednes|thurs|fri|satur|sun)day"
    rf"|(?:mon|tues?|wed|thu(?:rs?)?|fri|sat|sun)\b\.?(?=,? (?:\d|{_SHORT}))"  # "Sun" alone is no day
    rf"|\d{{1,2}}(?:st|nd|rd|th|\.)? (?:{_LONG}|{_SHORT}\b\.?)(?:,? \d{{4}})?"
    rf"|(?:{_LONG}(?: \d{{1,2}}\b)?|{_SHORT}\.? \d{{1,2}}\b)(?:,? \d{{4}})?"
    r"|(?:\d+|an?) ?(?:s|secs?|seconds?|m|mins?|minutes?|h|hrs?|hours?|d|days?|weeks?|months?|years?) ago|just now"
    r"|\d{1,2}[/.]\d{1,2}[/.]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}:\d{2}(?::\d{2})?(?: ?[ap]m)?)(?!\w)", re.I)
_SPAN = re.compile(rf"{TIME}(?:[\s,–—|·-]*(?:(?:at|to|until)\s+)?{TIME})+")  # "Dec 22 at 11:30 PM – Dec 23 at 12:30 AM"
_CONTROL = re.compile(r'^\[\d+\] (\S+) "((?:[^"\\]|\\.)*)"(.*)$')
_PLACE = re.compile(r"\(no label; ([^)]*)\)")


def code_of(goal: str) -> str:
    found = _CODE.search(goal)
    return found[1] if found else ""


def coded(text: str, code: str) -> str:
    """The text with the run's own code as a mark, so that the names one run made are found again in another."""
    return re.sub(re.escape(code), CODE, text, flags=re.IGNORECASE) if code else text


def undated(name: str) -> str:
    """The name with every day, hour and span of them as one mark."""
    return _SPAN.sub(TIME, _DATED.sub(TIME, name))


def screen_id(text: str, code: str = "") -> str:
    """Which screen a written screen is (Observation.render, as the evidence keeps it): its place, its title and every
    listed control by role and name, one without a name by where it is. Values, days, hours and other text do not count, nor
    how many rows differ only by them: an event that goes past midnight is listed on two days (etar-2197, 2026-12-23). ''
    for a screen that lists no control."""
    text = coded(text, code)
    head = {key: value for key, _, value in (line.partition(": ") for line in text.split("\nelements:")[0].split("\n"))}
    controls = []
    for line in text.split("\n"):
        if (match := _CONTROL.match(line)) and match[1] != "place":
            role, name, rest = match.groups()
            place = _PLACE.search(rest)
            control = [role, undated(name) or (f"@{place[1]}" if place else "")]
            if TIME not in control[1] or control not in controls:
                controls.append(control)
    if not controls:
        return ""
    payload = json.dumps([head.get("location", ""), head.get("title", ""), sorted(controls)], ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class Known:
    """One step of a way: what was done on which screen, and the screen it led to."""

    screen: str
    there: str
    kind: str
    role: str = ""
    name: str = ""
    nth: int = 0
    text: str | None = None
    submit: bool = False
    direction: str | None = None
    intent: str = ""
    matters: bool = True  # nothing after it may be done without it

    @property
    def dated(self) -> bool:
        return bool(_DATED.search(f"{self.name} {self.text or ''}"))

    def same_control(self, kind: str, target: dict[str, Any] | None) -> bool:
        target = target or {}
        return kind == self.kind and (self.role, self.name, self.nth) == (
            target.get("role") or "", target.get("name") or "", target.get("nth") or 0)


@dataclass(frozen=True)
class Way:
    app: str  # package and version, as the run recorded them
    report: str  # which report it proved
    steps: tuple[Known, ...]
    start: int  # how many of the steps end with the sign-in, 0 when no secret was typed
    address: str  # the server's address in that run
    source: str  # the run it came from

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Way:
        return cls(**{**data, "steps": tuple(Known(**step) for step in data["steps"])})


def report_id(goal: str) -> str:
    return hashlib.sha256(" ".join(coded(goal, code_of(goal)).split()).encode("utf-8")).hexdigest()[:16]


def app_id(versions: dict[str, Any]) -> str:
    app, code = str(versions.get("app") or ""), str(versions.get("version_code") or "")
    return f"{app} ({code})" if app and code else ""


def _address(text: str) -> str:
    found = _ADDRESS.search(text)
    return found[0].rpartition("/")[2] if found else ""


def without_detours(steps: list[Known], free: set[int]) -> list[Known]:
    """The way without the places the run only looked into: it went in screen by screen and came out by the same screens
    in reverse, with Back or Close, and nothing was entered or stored. A choice in a sheet that is then closed is no
    detour: the way out is not the way in (Komelia: menu, "Continuous", Close). `free`: the numbers of the steps that
    entered and stored nothing."""
    way = list(enumerate(steps))
    found = True
    while found:
        found = False
        for size in range(2, len(way) + 1, 2):
            for first in range(len(way) - size + 1):
                stretch = [step for _, step in way[first:first + size]]
                screens = [step.screen for step in stretch] + [stretch[-1].there]
                if ("" not in screens and screens == screens[::-1] and len(set(screens)) == size // 2 + 1
                        and all(number in free for number, _ in way[first:first + size])
                        and all(step.kind == "back" or _LEAVING.match(step.name) for step in stretch[size // 2:])):
                    del way[first:first + size]
                    found = True
                    break
            if found:
                break
    return [step for _, step in way]


def learn(folder: Path) -> tuple[Way | None, str]:
    """The way of one saved run (a journey's evidence folder), or None and why there is none."""
    def read(name: str) -> str:
        path = folder / name
        return path.read_text(encoding="utf-8") if path.is_file() else ""

    if read("memory-level.txt").strip() in ("", "none"):
        return None, "not a run with memory"
    record = json.loads(read("record.json") or "{}")
    versions = record.get("versions") or {}
    shown, app = str(versions.get("bug_shown_at") or ""), app_id(versions)
    if not app:
        return None, "it does not say which version of the app it used"
    proven = shown.isdigit()
    code = code_of(read("goal.txt"))
    rows = [json.loads(line) for line in read("steps.jsonl").splitlines() if line.strip()]
    rows = [row for row in rows if not proven or row["step"] <= int(shown)]
    if not rows:
        return None, "it has no steps"
    screens = {row["step"]: screen_id(read(f"steps/step-{row['step']:02d}-screen.txt"), code) for row in rows}
    states = {row["step"]: read(f"steps/step-{row['step']:02d}-state.json") for row in rows}
    kept = [row for row in rows[:-1] if row["action"]["type"] in KINDS and not row["error"]
            and (row["changed"] or row["action"]["type"] == "type")]
    steps: list[Known] = []
    free: set[int] = set()
    before = ""
    for number, row in enumerate(kept):
        after = kept[number + 1]["step"] if number + 1 < len(kept) else rows[-1]["step"]
        action, target = row["action"], row["target"] or {}
        name = target.get("name") or ""
        state = next((states[n] for n in range(after - 1, row["step"] - 1, -1) if states.get(n)), before)
        if action["type"] in ("click", "back", "scroll") and state == before:
            free.add(number)
        before = state
        text = action.get("text")
        steps.append(Known(screens[row["step"]], screens[after], action["type"], target.get("role") or "", coded(name, code),
                           target.get("nth") or 0, coded(text, code) if text else text, bool(action.get("submit")),
                           action.get("direction"), coded(row["intent"].removeprefix(KNOWN), code),
                           action["type"] != "scroll" and not (action["type"] == "click" and bool(_SENT_AWAY.match(name)))))
    steps = without_detours(steps, free)
    secret = max((n for n, step in enumerate(steps) if SECRET.search(step.text or "")), default=None)
    start = 0
    if secret is not None:
        start = next((n + 1 for n in range(secret, len(steps)) if steps[n].there != steps[secret].screen), 0)
    if not proven:
        # Whether it reached the bug is not known, but its sign-in worked: it went on in the app after it. Bugs that only a
        # person can judge taught nothing until 2026-12-23.
        if not start or len(steps) < start + MIN_AFTER:
            return None, "the stored data did not show the bug in it, and no sign-in with steps after it"
        return Way(app, "", tuple(steps[:start]), start, _address(read("signin.txt")), folder.as_posix()), ""
    return Way(app, report_id(read("goal.txt")), tuple(steps), start, _address(read("signin.txt")),
               folder.as_posix()), ""


def load(path: Path) -> list[Way]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("format") != FORMAT:
        raise ValueError(f"{path}: format {data.get('format')!r}, expected {FORMAT}")
    return [Way.from_dict(way) for way in data["ways"]]


def save(path: Path, ways: list[Way]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"format": FORMAT, "ways": [way.to_dict() for way in ways]}, indent=1, ensure_ascii=False)
    path.write_bytes((text + "\n").encode("utf-8"))


def choose(ways: list[Way], app: str, goal: str, signin: str) -> tuple[list[Known], str, bool]:
    """The steps the memory may drive in this run, a line for the log, and whether they are the whole way of this report. The shortest way of the same report on the same
    version of the app; else the shortest sign-in of the app, in any version: every step is checked on its screen anyway."""
    mine = [way for way in ways if app and way.app.split()[0] == app.split()[0]]
    same = sorted((way for way in mine if way.app == app and way.report == report_id(goal)), key=lambda way: len(way.steps))
    if same:
        return list(same[0].steps), f"the way of this report, {len(same[0].steps)} steps, from {same[0].source}", True
    address = _address(signin)
    for way in sorted((way for way in mine if way.start), key=lambda way: way.start):
        steps = []
        for step in way.steps[:way.start]:
            text = step.text
            if text and way.address and address:
                text = text.replace(way.address, address)
            if text and not SECRET.search(text) and text.casefold() not in signin.casefold():
                break  # a value of the other report: its sign-in came in the middle of its task (Trackhop's second service)
            steps.append(replace(step, text=text))
        else:
            return steps, f"the sign-in of another report on this app, {len(steps)} steps, from {way.source}", False
    return [], "no earlier run with memory knows a way in this app", False


class KnownWay:
    """One run's use of a way. The loop asks `next_action` before the model, and tells it about every step done."""

    def __init__(self, steps: list[Known], code: str = "", hide: Callable[[str], str] | None = None,
                 whole: bool = True) -> None:
        self.whole = whole  # the way of this report, not only a sign-in
        self.steps = [replace(step, name=step.name.replace(CODE, code), text=step.text and step.text.replace(CODE, code),
                              intent=step.intent.replace(CODE, code)) for step in steps]
        self._made = {number for number, step in enumerate(steps) if CODE in step.name}  # controls that are the run's own
        self.done: set[int] = set()
        self._code = code
        self.surprises = 0
        self.over = "" if steps else "nothing is known"  # why the memory drives no more
        self._hide = hide or (lambda text: text)
        self._doing: int | None = None

    def screen(self, observation: Observation) -> str:
        return screen_id(self._hide(observation.render()), self._code)

    def _open(self, screen: str) -> list[int]:
        """The steps that may be done now on this screen: the next one of the way, and those after it on this same
        screen, for a model that fills a form in another order."""
        found: list[int] = []
        for number in range(max(self.done, default=-1) + 1 if self._in_order else 0, len(self.steps)):
            if number in self.done:
                continue
            if screen and self.steps[number].screen == screen:
                found.append(number)
            elif found or self.steps[number].matters:
                break
        return found

    @property
    def _in_order(self) -> bool:
        return all(number in self.done or not self.steps[number].matters for number in range(max(self.done, default=0)))

    def _finish(self, number: int) -> None:
        self.done.add(number)
        if all(n in self.done or not step.matters for n, step in enumerate(self.steps)):
            self.over = DONE

    def next_action(self, observation: Observation) -> Action | None:
        self._doing = None
        if self.over or not (steps := self._open(self.screen(observation))):
            return None
        due = steps[0]
        step = self.steps[due]
        element = None
        if step.dated:
            alike = [e.id for e in observation.usable if e.role == step.role and undated(e.name.strip()) == undated(step.name.strip())]
            if due not in self._made or _DATED.search(step.text or "") or len(alike) != 1:
                return None
            element = alike[0]
        elif step.role:
            wanted = step.name.strip().casefold()  # counted as loop._target_of does
            same = [e.id for e in observation.usable if e.role == step.role and e.name.strip().casefold() == wanted]
            if step.nth >= len(same):
                return None
            element = same[step.nth]
        action = Action(type=step.kind, intent=KNOWN + step.intent, element=element, text=step.text,
                        submit=step.submit, direction=step.direction)
        try:
            validate_action(action, observation)
        except ValueError:
            return None
        self._doing = due
        return action

    @property
    def expected(self) -> str:
        """The screen the memory's own step must lead to."""
        return self.steps[self._doing].there if self._doing is not None else ""

    def settle(self, observe: Callable[[], Observation], first: Observation,
               sleep: Callable[[float], None] = time.sleep) -> Observation:
        """The screen after the memory's step, waited for until it is the one the step led to before."""
        now, end = first, time.monotonic() + SETTLE_S
        while self.screen(now) != self.expected and time.monotonic() < end:
            sleep(0.3)
            now = observe()
        return now

    def lines(self) -> list[str]:
        """What the model is told when it decides: the steps of the way that come next, or that only the end is left."""
        if not self.steps or self.over and self.over != DONE:
            return []
        if self.over and not self.whole:
            return []  # only the sign-in was known, and the screen shows that it is done
        if self.over:
            return ["EARLIER RUN (kept by the test): the steps so far repeated an earlier run of this report in this app, up "
                    "to right before the step after which the bug showed. What is left is yours: do the reported action."]
        left = [step for number, step in enumerate(self.steps) if number > max(self.done, default=-1)][:LINES]
        return ["EARLIER RUN (kept by the test): an earlier run in this app did these steps next. This screen is not quite the "
                "one it saw, so decide yourself:",
                *(f"- {step.kind} {step.name!r}" + (f" with {step.text!r}" if step.text else "") for step in left)]

    def drove(self, after: Observation | None) -> bool:
        """The memory's step was done (None: it could not be). Whether the screen is the one it led to before."""
        held = after is not None and self._doing is not None and self.screen(after) == self.expected
        if self._doing is not None and after is not None:
            self._finish(self._doing)
        if not held:
            self.surprises += 1
            if self.surprises >= MAX_SURPRISES:
                self.over = f"{self.surprises} screens came out other than before"
        self._doing = None
        return held

    def model_did(self, before: Observation, action: Action, target: dict[str, Any] | None, after: Observation,
                  changed: bool, stored: bool) -> None:
        """A step the model chose. One that is in the way counts as done; another that leaves something behind ends the
        memory's part, because the run is no longer the one it knows."""
        if self.over or action.type not in KINDS:
            return
        # On another screen than the way's, only the step that comes next counts.
        following = [number for number in range(max(self.done, default=-1) + 1, len(self.steps))][:1]
        for number in self._open(self.screen(before)) or following:
            step = self.steps[number]
            if (step.same_control(action.type, target) and (action.type not in ("type", "select") or action.text == step.text)
                    or step.dated and action.type == step.kind):
                self._finish(number)
                self.surprises = 0
                return
        same_screen = self.screen(before) == self.screen(after)
        if stored or action.type in ("type", "select", "long_press") or (changed and same_screen and action.type != "scroll"):
            self.over = "the model did something that is not in the way"

    def restarted(self) -> None:
        self.over = self.over or "the app was started again"
