"""Progress through the website's memory, told from the agent's own steps, not from the server.

The exact memory lists the website's parts and marks which is DONE and which comes NOW. Until 2026-12-08 the marks
came from reading the server after every step (stopping.DataWatch). That is feedback from the oracle, not knowledge
from the website: when the app's bug keeps a part from being stored, the part stayed NOW after the agent had saved
it, so a memory agent learned from the marks that the save had failed, and an agent without memory got no such
signal (qBitController: the memory run reopened the dialog and retried until the loop guard stopped it; Komelia: the
memory run turned to page 2 to make the server show the progress, which hid the bug; paper-assessment report,
2026-12-07, confound 2). The server is still read to end a run and to keep the first stored result, the same for
every memory level; it just no longer decides what the agent is told.

Here a part is DONE when the agent has done what the website did for it: entered its values and then used a control
that carries the website's saving control's words (or pressed Enter in a field). A part whose values the agent
enters is also reached when the agent skipped ahead: entering a value of a later part makes that part the one that
comes now. The test never looks at what the app stored.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .models import Action, Observation


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _words(text: str) -> set[str]:
    return {word for word in re.findall(r"[^\W_]+", text.casefold()) if len(word) >= 2}


def same_words(label: str, name: str) -> bool:
    """Every word of the shorter of the two is in the longer one ('Save' and 'Save changes')."""
    a, b = _words(label), _words(name)
    if not a or not b:
        return False
    small, large = (a, b) if len(a) <= len(b) else (b, a)
    return small <= large


@dataclass
class PartSpec:
    """What the agent has to do for one part: its values and the words of its saving control."""

    values: list[str] = field(default_factory=list)
    save: str = ""
    # The website saved this part with a key press (Enter), not with a control. Only then does Enter in a field count
    # as the saving step: Enter in a search box is not (2026-12-08: the agent typed the product's name into the Products
    # search and pressed Enter, the part was marked DONE, and the product was never made).
    key_save: bool = False


def _entered_text(action: Action, observation: Observation) -> str:
    """The text a step enters: what it types or chooses, or the name of the control it taps (an option, a list row)."""
    if action.type in ("type", "select"):
        return _norm(action.text or "")
    if action.type == "click":
        target = observation.element(action.element)
        return _norm(target.name) if target is not None else ""
    return ""


def _matches(text: str, value: str) -> bool:
    value = _norm(value)
    return len(text) >= 3 and len(value) >= 3 and (value in text or text in value)


class ActionProgress:
    def __init__(self, parts: list[PartSpec]) -> None:
        self.parts = parts
        self.done = 0  # parts the agent has done, from the first
        self._entered: set[int] = set()  # indexes of the values of the part that comes now that were entered

    def mark_done(self, part: int) -> None:
        """The test itself performed the step that stores part `part` (a recorded way): the part is done, whatever
        words its saving control has in this app."""
        if self.done <= part < len(self.parts):
            self.done = part + 1
            self._entered = set()

    def after_step(self, action: Action, before: Observation, changed: bool) -> None:
        """Note one performed step. A step that failed or did nothing on the screen is not progress."""
        if self.done >= len(self.parts):
            return
        text = _entered_text(action, before)
        if text:
            now = self.parts[self.done]
            if not any(_matches(text, value) for value in now.values):
                # Not a value of the part that comes now, but of a later one: the agent skipped ahead. (A value that
                # both have, such as a product's name used again when buying it, belongs to the part that comes now.)
                for index in range(self.done + 1, len(self.parts)):
                    if any(_matches(text, value) for value in self.parts[index].values):
                        self.done, self._entered = index, set()
                        break
            part = self.parts[self.done]
            for number, value in enumerate(part.values):
                if _matches(text, value):
                    self._entered.add(number)
        if not changed:
            return
        part = self.parts[self.done]
        saved_by_enter = part.key_save and (
            (action.type == "type" and action.submit) or (action.type == "press" and action.text == "Enter"))
        target = before.element(action.element) if action.type == "click" else None
        saved_by_control = target is not None and bool(part.save) and same_words(part.save, target.name)
        # Values shorter than three characters cannot be recognised in what the agent enters: a part that has only
        # such values is done by its saving step alone.
        recognisable = [value for value in part.values if len(_norm(value)) >= 3]
        entered = bool(self._entered) or not recognisable
        if entered and (saved_by_control or saved_by_enter):
            self.done += 1
            self._entered = set()
