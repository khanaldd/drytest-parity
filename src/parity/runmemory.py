"""The run's own memory (local memory): what each control did earlier in this run, kept by the test, not the LLM.

Until 2026-12-07 the agent saw only its past actions with "screen changed" or "no visible effect", not what it had
found. In GitNex both agents, with the website's memory and without, opened the same menus again and again (the
repository's menu, Search & filter, Settings) while looking for the milestones: 11 to 14 of their 45 to 49 steps
repeated an action already tried on the same screen.

Published agents keep such a memory and attach it to the elements on screen: AutoDroid (Wen et al., MobiCom 2024)
adds what an element leads to as an attribute of the element; AppAgent (Zhang et al., CHI 2025) writes a note next to
each labelled element (success 48.9% without, 73.3% with); DroidAgent (Yoon et al., ICST 2024) keeps a widget memory
and summarises it into the screen description; GPTDroid (Liu et al., ICSE 2024) keeps the pages and widgets visited
with counts (activity coverage 0.75 with, 0.34 without). Here the record is exact: the screens before and after each
step, as the driver read them. Nothing is summarised by an LLM.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass

from .models import Action, Observation
from .trail import KINDS, Edge, loop_erased, to_template

_ROW = 40  # a 'clickable' longer than this is a list row whose text changes (counts, times): not part of a screen's identity
_NAMES = 6  # controls named when a screen is described
_REVISITED = 5  # screens listed in the block of screens seen more than once


MASK = "⟦v⟧"


def masked(name: str, values: tuple[str, ...]) -> str:
    """The name with each of the run's values (the product's name, which carries the run's random tag) replaced by a
    mark, so that the same screen has the same identity in every run. Ignores case and spacing of the value."""
    for value in values:
        if value:
            name = re.sub(r"\s+".join(map(re.escape, value.split())), MASK, name, flags=re.IGNORECASE)
    return name


def screen_key(observation: Observation, mask: tuple[str, ...] = ()) -> str:
    """Which screen this is, whatever is typed into it: the place, the title and the controls on it (their roles and
    names, not their values). Long list rows are left out, as their text changes while the screen stays. `mask`: values
    of the task's memory (each at least three characters, longest first) that are written as a mark in the names:
    each run of an app has its own random tag in the names it makes, and the screens of a way learned in one run must
    be the screens of the next (2026-12-09: the product's row in the Products list)."""
    controls = sorted({(e.role, masked(" ".join(e.name.split()), mask)) for e in observation.elements
                       if not (e.role == "clickable" and len(e.name) > _ROW)})
    payload = json.dumps([observation.location, observation.title, controls], ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def describe_screen(observation: Observation) -> str:
    """'RepoDetailActivity with "btn nav issues", "btn dock menu", ...': the place and the first controls on it."""
    title = observation.title.strip()
    if not title or (" " not in title and "." in title):  # an Android title is often just the package name
        place = observation.location.rsplit("/", 1)[-1].rsplit(".", 1)[-1] or "a screen"
    else:
        place = title
    names: list[str] = []
    for element in observation.elements:
        name = " ".join(element.name.split())
        if name and name not in names:
            names.append(name if len(name) <= 30 else name[:29] + "…")
        if len(names) == _NAMES:
            break
    if not names:
        return place
    more = len({" ".join(e.name.split()) for e in observation.elements if e.name.strip()}) - len(names)
    return f"{place} with " + ", ".join(json.dumps(n, ensure_ascii=False) for n in names) + (
        f" and {more} more" if more > 0 else "")


def _control(observation: Observation, element_id: int | None) -> tuple[str, str, int] | None:
    target = observation.element(element_id)
    if target is None:
        return None
    wanted = " ".join(target.name.split()).casefold()
    same = [e for e in observation.usable if e.role == target.role and " ".join(e.name.split()).casefold() == wanted]
    return (target.role, wanted, next(i for i, e in enumerate(same) if e.id == target.id))


def _text_of(action: Action) -> str:
    """What a step carries besides its control: the typed or chosen text, the key, the direction of a scroll."""
    if action.type in ("type", "press", "select"):
        return action.text or ""
    return action.direction or "" if action.type == "scroll" else ""


def find_control(observation: Observation, control: tuple[str, str, int]) -> int | None:
    """The element number, on this screen, of a control named by role, name and position (as _control names it)."""
    for element in observation.elements:
        if _control(observation, element.id) == control:
            return element.id
    return None


def controls_of(observation: Observation) -> dict[tuple[str, str, int], int]:
    """Every control of this screen by role, name and position -> its element number."""
    found: dict[tuple[str, str, int], int] = {}
    for element in observation.elements:
        control = _control(observation, element.id)
        if control is not None:
            found.setdefault(control, element.id)
    return found


@dataclass(frozen=True)
class Tried:
    step: int
    outcome: str  # 'opened <screen>', 'changed this screen', 'no change', 'failed'


class RunMemory:
    def __init__(self, mask: tuple[str, ...] = ()) -> None:
        self._mask = mask
        self._tried: dict[tuple[str, tuple[str, str, int]], list[Tried]] = {}
        self._visits: Counter[str] = Counter()
        self._described: dict[str, str] = {}
        self._order: list[str] = []
        self._walk: list[tuple[Edge, int]] = []  # the steps that changed the screen since the last part, with the step
        self._last: tuple[Edge, int] | None = None  # the last step performed, changed the screen or not

    def seen(self, observation: Observation) -> None:
        """Count a screen the run is on (the first one, and each one a step leads to)."""
        key = screen_key(observation, self._mask)
        self._visits[key] += 1
        if key not in self._described:
            self._described[key] = describe_screen(observation)
            self._order.append(key)

    def record(self, step: int, before: Observation, action: Action, after: Observation, changed: bool,
               failed: bool, entered: bool = False) -> None:
        """What one performed (or failed) step did to the control it used."""
        control = _control(before, action.element) if action.type in ("click", "type", "select") else None
        here, there = screen_key(before, self._mask), screen_key(after, self._mask)
        walked = (not failed and action.type in KINDS
                  and (control is not None or action.type in ("press", "back", "scroll")))
        if walked:
            edge = Edge(here, control or ("", "", 0), there, describe_screen(before), describe_screen(after),
                        kind=action.type, text=_text_of(action), submit=bool(action.submit) and action.type == "type",
                        sets=bool(entered))
            self._last = (edge, step)
            if changed:
                self._walk.append((edge, step))
        if failed:
            outcome = "failed"
        elif not changed:
            outcome = "no change"
        elif there != here:
            outcome = "opened " + describe_screen(after)
        else:
            outcome = "changed this screen"
        if control is not None:
            self._tried.setdefault((here, control), []).append(Tried(step, outcome))
        if changed and not failed:
            self.seen(after)

    def checkpoint(self, step: int, values: list[str] | None = None, tag: str = "") -> list[Edge]:
        """The step `step` reached a part of the task (the stored data shows it): the way taken since the last part,
        loops taken out, ending with that step, which is marked as the one that stored the part. The part's values are
        written as slots, so the next run types its own. Starts the next part's walk."""
        walk = [edge for edge, _ in self._walk]
        if self._last is not None and self._last[1] == step:
            if self._walk and self._walk[-1][1] == step:
                walk[-1] = dataclasses.replace(walk[-1], stores=True)
            else:
                walk.append(dataclasses.replace(self._last[0], stores=True))
        way = [to_template(edge, values or [], tag) for edge in loop_erased(walk)]
        form = False  # the way to the form ends where the first value of the part is entered
        for index, edge in enumerate(way):
            form = form or edge.sets
            if form != edge.after_form:
                way[index] = dataclasses.replace(edge, after_form=form)
        self._walk, self._last = [], None
        return way

    def notes(self, observation: Observation) -> dict[int, str]:
        """Element number -> what that control did earlier in this run, for the controls of this screen that were
        used before."""
        key = screen_key(observation, self._mask)
        notes: dict[int, str] = {}
        for element in observation.elements:
            tries = self._tried.get((key, _control(observation, element.id) or ("", "", 0)))
            if not tries:
                continue
            last = tries[-1]
            again = f" (used {len(tries)} times)" if len(tries) > 1 else ""
            notes[element.id] = f"tried at step {last.step}{again}: {last.outcome}"
        return notes

    def lines(self) -> list[str]:
        """The screens this run has seen more than once, most visited first: where it keeps coming back to."""
        again = [key for key in self._order if self._visits[key] > 1]
        if not again:
            return []
        again.sort(key=lambda key: -self._visits[key])
        lines = [f"RUN MEMORY (kept by the test): {len(self._order)} different screens seen so far; seen more than once:"]
        lines += [f"- {self._described[key]}: {self._visits[key]} times" for key in again[:_REVISITED]]
        return lines


def merge_notes(*sources: dict[int, str]) -> dict[int, str]:
    """One note per element: the notes of several sources joined with '; '."""
    merged: dict[int, str] = {}
    for source in sources:
        for element, note in source.items():
            merged[element] = f"{merged[element]}; {note}" if element in merged else note
    return merged
