"""Data models shared by every part of the tool.

A screen is an Observation: a numbered list of UiElements plus visible text.
A decision is an Action. A finished journey on one platform is a RunRecord.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any

ACTION_TYPES = ("click", "type", "select", "press", "scroll", "long_press", "back", "wait", "done", "fail")
# Keys the agent may press (a reader turns pages with them), and Android's key codes for them.
PRESS_KEYS: dict[str, int] = {
    "Enter": 66, "Escape": 111, "Tab": 61, "Space": 62, "Backspace": 67,
    "ArrowUp": 19, "ArrowDown": 20, "ArrowLeft": 21, "ArrowRight": 22,
    "PageUp": 92, "PageDown": 93, "Home": 122, "End": 123,
}
ELEMENT_ACTION_TYPES = ("click", "type", "select", "long_press")
# left and right swipe sideways (a reader's pages, a carousel); right shows what is to the right, the next page.
SCROLL_DIRECTIONS = ("up", "down", "left", "right")

# Run statuses, set by the loop and the orchestrator.
COMPLETED = "completed"  # the policy said done (and reference expectations passed)
EXPECT_FAILED = "expect_failed"  # done was claimed but a reference expectation failed
GAVE_UP = "gave_up"  # the policy said fail
STALLED = "stalled"  # several steps in a row had no effect
STUCK = "stuck"  # went round in a loop (a tarpit) and went on after the loop warning (tarpit.py)
STEP_LIMIT = "step_limit"  # ran out of steps
POLICY_ERROR = "policy_error"  # no valid decision could be produced
CRASHED = "crashed"  # the app under test crashed
ENV_ERROR = "env_error"  # browser, device or server failure
UNSTABLE = "reference_unstable"  # repeated website runs stored different data: not usable as a reference
RUN_STATUSES = (
    COMPLETED,
    EXPECT_FAILED,
    GAVE_UP,
    STALLED,
    STUCK,
    STEP_LIMIT,
    POLICY_ERROR,
    CRASHED,
    ENV_ERROR,
    UNSTABLE,
)


def slider_place(text: str | None) -> float | None:
    """A place along a slider, 0 to 1, from "40%". A bare number is refused: on a slider from 0 to 1, "1" could be its value."""
    found = re.fullmatch(r"\s*(\d{1,3}(?:[.,]\d+)?)\s*%\s*", text or "")
    place = float(found[1].replace(",", ".")) / 100 if found else -1.0
    return place if 0 <= place <= 1 else None


@dataclass(frozen=True)
class UiElement:
    """One thing on the screen the agent can refer to by number."""

    id: int
    role: str
    name: str
    value: str = ""
    enabled: bool = True
    checked: bool | None = None
    actions: tuple[str, ...] = ("click",)
    options: tuple[str, ...] = ()
    bounds: tuple[int, int, int, int] | None = None
    # Where an element without a label sits on the screen (Android icon buttons often have no text). Shown to
    # the agent so it can tell them apart; not part of the signature, so it never changes what counts as a change.
    where: str = ""
    # The element has the input focus (Android). Not shown and not part of the signature: the driver uses it to
    # type into a focused field without tapping it first.
    focused: bool = False
    # Android native autocomplete fields show choices while the keyboard is open.
    autocomplete: bool = False
    # A field that holds a list of entries (Android's MultiAutoCompleteTextView: guests, recipients, tags).
    several: bool = False
    required: bool = False
    invalid: bool = False
    selected: bool = False
    tooltip: str = ""
    region: str = ""
    group: str = ""
    # Top and bottom of a website control on its page (an Android control has `bounds`). Not shown, not in the signature.
    band: tuple[int, int] | None = None
    # A part of a text that can be tapped on its own (android_parse.with_text_parts). Not shown, not in the signature.
    hold: bool = False  # Android says that it can be pressed and held
    in_text: bool = False
    # Part of a scrolling area of this screen, but outside what is shown of it: the way to scroll to it (down, up, right,
    # left). It has no bounds; the Android driver brings it into view before it acts on it.
    beyond: str = ""
    place: tuple[int, str] | None = None  # its line in the helper's list and its label there, for the driver only

    @property
    def lines(self) -> tuple[int, int] | None:
        """The height it takes up on the screen."""
        return (self.bounds[1], self.bounds[3]) if self.bounds else self.band

    def describe(self) -> str:
        """The single line shown to the policy for this element."""
        parts = [f"[{self.id}] {self.role} {json.dumps(self.name, ensure_ascii=False)}"]
        if self.where:
            parts.append(f"({self.where})")
        if self.value:
            parts.append(f"value={json.dumps(self.value, ensure_ascii=False)}")
        if self.checked is not None:
            parts.append("checked" if self.checked else "unchecked")
        if self.options:
            parts.append("options=" + json.dumps(list(self.options), ensure_ascii=False))
        if self.role == "slider" and "select" in self.actions:
            parts.append("(select with text = the place on it, from 0% at its start to 100% at its end)")
        if self.role == "combobox" and "type" in self.actions:  # Roundcube's recipients were clicked twelve times, never typed
            parts.append("(takes a text)")
        if not self.enabled:
            parts.append("(disabled)")
        if self.hold:
            parts.append("(can be held)")
        if self.several:
            parts.append("(takes several entries: typing adds to them, an empty text clears them)")
        return " ".join(parts)

    def signature(self) -> tuple[Any, ...]:
        """What counts as 'the same element' when comparing two screens.

        Ids and pixel bounds are left out on purpose: they change without the
        screen meaningfully changing.
        """
        return (self.role, self.name, self.value, self.enabled, self.checked) + ((self.beyond,) if self.beyond else ())


_FURTHER = {"down": "further down", "up": "further up", "right": "further right", "left": "further left"}


@dataclass(frozen=True)
class Observation:
    """One screen, as the agent sees it."""

    platform: str
    location: str
    title: str
    elements: tuple[UiElement, ...]
    text: str
    can_scroll: bool = True
    # How far the page (or its main scrolling area) is scrolled, e.g. 'page at 45%' or 'page at the end'.
    # Scrolling and paging move this without changing the elements, so it counts as a change of the screen.
    scroll: str = ""
    # A short signature of the pixels of a screen that lists no controls at all (an app that draws the screen as one
    # picture, such as Komelia's reader). Turning a page changes only the picture, so without it the step would count
    # as having no effect (2026-12-07). Empty when the screen lists controls.
    picture: str = ""
    groups: tuple[str, ...] = ()
    headings: tuple[str, ...] = ()
    messages: tuple[str, ...] = ()
    # Texts of this screen's scrolling areas that are not in view (Android).
    text_beyond: str = ""
    # Places to tap where the app lists nothing: the middle and the sides of a page drawn as one picture (Android). Kept
    # apart from the elements, so they are no controls for anything that reads the screen, and not in the fingerprint.
    spots: tuple[UiElement, ...] = ()

    @property
    def usable(self) -> tuple[UiElement, ...]:
        """All a step can act on: the listed controls and the places of the page."""
        return (*self.elements, *self.spots)

    def element(self, element_id: int | None) -> UiElement | None:
        if element_id is None:
            return None
        for el in self.usable:
            if el.id == element_id:
                return el
        return None

    def fingerprint(self) -> str:
        """A stable hash of the screen content, used to tell whether a step changed anything."""
        payload = json.dumps(
            [self.location, self.title, self.text, self.scroll, [el.signature() for el in self.elements], self.picture],
            ensure_ascii=False,
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def render(self, notes: dict[int, str] | None = None) -> str:
        """The screen description shown to the policy. `notes` (element number -> text) are the test's own notes,
        written after an element as '<- ...' (runmemory.py: what the control did earlier in this run; guide.py:
        which label of the website's memory it matches)."""
        lines = [f"location: {self.location or '(unknown)'}"]
        if self.title:
            lines.append(f"title: {self.title}")
        if self.text:
            lines.append(f"visible text: {self.text}")
        if self.scroll:
            lines.append(f"scroll position: {self.scroll}")
        lines.append("elements:")
        if self.elements:
            notes = notes or {}
            shown = [(el, el.describe() + (f"  <- {notes[el.id]}" if el.id in notes else "")) for el in self.elements]
            lines.extend(line for el, line in shown if not el.beyond)
            if out := [f"{line} ({_FURTHER[el.beyond]})" for el, line in shown if el.beyond]:
                lines.append("on this screen too, out of view (use their numbers like the others: the test scrolls to one "
                             "before it acts on it):")
                lines.extend(out)
        else:
            lines.append("(none)")
            if self.picture and not self.spots:
                lines.append("(the app draws this screen as one picture, so there is nothing to click by number: "
                             "swipe with scroll left/right/up/down, press keys, or go back; the result says whether "
                             "the picture changed)")
        if self.spots:
            lines.append("nothing is listed for the large part of this screen, the app draws this screen as one picture"
                         if not self.elements else "nothing is listed for the middle of this screen")
            lines[-1] += (". These places of it can be clicked (a tap on the middle usually shows or hides the controls of "
                          "a reader or player; swipe with scroll to move through its pages; the result says whether the "
                          "screen changed):")
            lines.extend(el.describe() for el in self.spots)
        if self.text_beyond:
            lines.append(f"text out of view: {self.text_beyond}")
        return "\n".join(lines)


@dataclass(frozen=True)
class Action:
    """One decided step."""

    type: str
    intent: str
    element: int | None = None
    text: str | None = None
    submit: bool = False
    direction: str | None = None
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"type": self.type}
        if self.element is not None:
            out["element"] = self.element
        if self.text is not None:
            out["text"] = self.text
        if self.submit:
            out["submit"] = True
        if self.direction is not None:
            out["direction"] = self.direction
        if self.reason:
            out["reason"] = self.reason
        return out

    def summary(self) -> str:
        """Short human-readable form, used in history and reports."""
        if self.type == "type":
            suffix = " + Enter" if self.submit else ""
            return f"type {json.dumps(self.text or '', ensure_ascii=False)}{suffix}"
        if self.type == "select":
            return f"select {json.dumps(self.text or '', ensure_ascii=False)}"
        if self.type == "press":
            return f"press {self.text}"
        if self.type == "scroll":
            return f"swipe {json.dumps(self.text, ensure_ascii=False)} {self.direction}" if self.text else f"scroll {self.direction}"
        return self.type


@dataclass
class StepRecord:
    """What happened at one step of a journey."""

    index: int
    intent: str
    action: dict[str, Any]
    target: dict[str, Any] | None
    location: str
    changed: bool | None = None
    error: str | None = None
    # What this step changed in the stored data, read from the server right after it: probe -> the change in its
    # number of entries, or None when it changed otherwise ({} = nothing; None = not read). The website run's
    # saving steps become the parts of the exact memory (guide.py).
    stored: dict[str, int | None] | None = None
    said: str = ""  # what the application itself answered (a message shown for a moment, a new line on the same screen)
    cleared: str = ""  # the field that this tap emptied
    # Who chose the step: "llm", or "memory" when the test performed it from a trail of an earlier run (trail.py),
    # without asking the LLM.
    source: str = "llm"
    # The number of the website hint this step works on, as the agent named it (report_hints.sheet); 0 for none.
    hint: int = 0

    def describe(self) -> str:
        what = self.action.get("type", "?")
        if what == "type":
            what = f"type {json.dumps(self.action.get('text', ''), ensure_ascii=False)}"
            if self.action.get("submit"):
                what += " + Enter"
        elif what == "select":
            what = f"select {json.dumps(self.action.get('text', ''), ensure_ascii=False)}"
        elif what == "press":
            what = f"press {self.action.get('text')}"
        elif what == "scroll":
            what = f"scroll {self.action.get('direction')}"
        if self.target:
            what += f" on {self.target['role']} {json.dumps(self.target['name'], ensure_ascii=False)}"
            if self.target.get("where"):
                what += f" ({self.target['where']})"
            if self.target.get("opened"):
                what += f", which opened: {self.target['opened']}"
        return f"{self.intent} [{what}]" + (f" (memory line {self.hint})" if self.hint else "")


@dataclass
class RunRecord:
    """One journey carried out on one platform, with the server state around it."""

    journey_id: str
    platform: str
    goal: str
    params: dict[str, str]
    policy: str
    status: str = ENV_ERROR
    message: str = ""
    steps: list[StepRecord] = field(default_factory=list)
    state_before: dict[str, Any] = field(default_factory=dict)
    state_after: dict[str, Any] = field(default_factory=dict)
    expect_failures: list[str] = field(default_factory=list)
    crash: str | None = None
    versions: dict[str, str] = field(default_factory=dict)
    usage: dict[str, int] = field(default_factory=dict)
    started_at: str = ""
    finished_at: str = ""
    run_tag: str = ""  # this run's random tag; in the stored state it is replaced by "{run_tag}"
    warnings: list[str] = field(default_factory=list)  # problems that do not change the result, e.g. a failed cleanup
    confirmed_runs: int = 1  # reference runs: how many website runs stored the same data
    cost_usd: float = 0.0  # tentative estimate of this run's LLM cost (cost.py); 0 when no price is known
    cost_basis: str = ""  # where the price came from, or why there is none

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RunRecord:
        known = {f for f in cls.__dataclass_fields__}  # noqa: C416
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"unknown fields in run record: {sorted(unknown)}")
        payload = dict(data)
        payload["steps"] = [StepRecord(**step) for step in data.get("steps", [])]
        return cls(**payload)
