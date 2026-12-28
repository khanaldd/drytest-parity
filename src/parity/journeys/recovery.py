"""Short-lived loop detection for GUI journeys. Only visible effects may break a loop."""
from __future__ import annotations

from collections import deque
from hashlib import sha256

from ..models import Action, Observation
from ..secretvalues import MARKER
from .evidence import blocked


def screen_key(obs: Observation) -> bytes:
    """Ignore renumbering, bounds and background image jitter. Respect picture-only readers."""
    fields = tuple((e.signature(), e.actions, e.options, e.group, e.selected, e.focused, e.invalid,
                    e.required, e.tooltip) for e in obs.elements)
    visible = (obs.title, obs.text, obs.scroll, obs.can_scroll, obs.groups, obs.messages,
               obs.headings, fields, obs.picture if not fields and not obs.text else "")
    return sha256(repr(visible).encode()).digest()


def _attempt(obs, action):
    element = obs.element(action.element)
    # Distinguish otherwise identical controls in different rows. Keep no typed text in feedback.
    index = obs.elements.index(element) if element else -1
    return screen_key(obs), index, action.type, action.direction, action.submit, hash(action.text)


def _place(obs, action):
    element = obs.element(action.element)
    return element.bounds if element else None


class JourneyGuard:
    """One warning before stopping a persistent stall, with a fresh chance after progress."""

    def __init__(self, max_repeats: int):
        self.limit = max(2, max_repeats)
        self.reset()

    def reset(self):
        self._path = deque(maxlen=12)
        self._edges = deque(maxlen=32)
        self._seen = set()
        self._idle = 0
        self._warned = None
        self._novel_steps = 0
        self._undone = 0  # steps in a row that were never carried out: these alone do not end a run
        self._failed = {}  # attempt -> where the control was

    def refuse(self, obs: Observation, action: Action) -> str:
        if action.type in ("wait", "done", "fail") or _attempt(obs, action) not in self._failed:
            return ""
        if action.type == "type":
            field = obs.element(action.element)
            if not field or field.value != action.text:
                return ""
        # Only one refusal for each performed attempt. Allow a deliberate retry after inspection.
        if self._failed.pop(_attempt(obs, action)) != _place(obs, action):
            return ""  # the control has moved since: the first tap missed it (fin-c, 2026-12-21)
        return "That action had no visible effect here. Check the field or choose a different control."

    def observe(self, step, before, action, after, effect, performed, pending=False):
        old, new = screen_key(before), screen_key(after)
        if effect == "confirmed":
            self.reset()
            self._seen.add(new)
            return None
        self._seen.add(old)
        novel = new not in self._seen
        self._seen.add(new)
        masked = action.type == "type" and MARKER.fullmatch((action.text or "").strip())
        if new != old:
            self._failed.clear()
        elif performed and not masked and effect not in ("failed", "refused", "blocked", "redrawn"):
            self._failed[_attempt(before, action)] = _place(before, action)
        # A refusal or a malformed decision consumes budget but never proves a control failed.
        self._idle = self._idle + 1 if new == old and effect != "redrawn" else 0
        self._path.append(new)
        path = list(self._path)
        cycle = next((k for k in range(2, 5) if len(path) >= 2*k and len(set(path[-k:])) > 1
                      and path[-2*k:-k] == path[-k:]), 0)
        # Two full passes through a longer path must repeat the actions as well as
        # the screens. Repeated list editors can look identical for different rows.
        if masked or effect in ("setup", "edit_submitted"):
            self._edges.clear()
        else:
            self._edges.append((_attempt(before, action), new, effect))
        edges = list(self._edges)
        if not cycle:
            cycle = next((k for k in range(5, len(edges) // 2 + 1)
                          if edges[-2*k:-k] == edges[-k:] and len({x[1] for x in edges[-k:]}) >= 5), 0)
        stalled = (self._idle >= self.limit or cycle or
                   len(path) == self._path.maxlen and len(set(path)) <= 4)
        # One diagnostic detour can return to the same cycle. Give a new warning
        # only after sustained exploration, a different stall, or a confirmed effect.
        self._novel_steps = self._novel_steps + 1 if novel else 0
        if novel:
            if self._novel_steps >= 2:
                self._warned = None
            return None
        if not stalled:
            return None
        signature = (frozenset(edges[-cycle:]) if cycle >= 5 else
                     frozenset(path[-cycle:]) if cycle else frozenset([new]))
        if self._warned is not None and self._warned[1] == signature:
            self._undone = 0 if performed else self._undone + 1
            if step - self._warned[0] >= max(self.limit, cycle) and (performed or self._undone >= self.limit):
                return "stop", "The same screens or ineffective actions continued after a recovery warning."
            return None
        self._warned = step, signature
        cause = f"Repeated a {cycle}-step screen cycle." if cycle else "No progress on these screens."
        if pending:
            remedy = "Inspect the affected record before another save."
        elif blocked(after):
            remedy = "Resolve the visible field error before submitting again."
        else:
            remedy = "Try a different visible control or return to an unfinished task. Avoid repeating this path."
        return "warn", f"{cause} {remedy}"
