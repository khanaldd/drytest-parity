"""Taps the model planned together with its decision, made one by one without asking it again.

Until 2026-12-21 every tap cost a full model call, also "type the name, type the rate, Save". Now a decision may carry
the actions the model already foresees. Each is matched to the screen it meets, passes the same rules as any decision,
and is recorded and checked as a step of its own. The plan ends, and the model decides again on the new screen, as soon
as a control is not found or not unique, a step fails or changes nothing, or the screen shows a problem.

All arms work this way. Nothing here knows the task, the website or an earlier run.
"""
from __future__ import annotations

import re
from dataclasses import replace

from .evidence import WRITE_FAILURE, blocked
from ..models import PRESS_KEYS, Action
from ..policy import validate_action

MAX_PLANNED = 20
MAX_TOLD = 24  # actions named in the report of what was done
MAX_LOOKS = 5  # swipes to bring a planned control into view
KINDS = ("click", "type", "select", "press", "scroll", "back")
COMMIT = re.compile(r"^(?:save|create|submit|confirm|done|ok|store|post|publish|send|pay|record|add|apply|update)\b", re.I)
BACK = re.compile(r"^(?:back|close|cancel|discard|dismiss|navigate up|go back)\b", re.I)
DESTRUCTIVE = re.compile(r"\b(?:delete|remove|clear all|erase|discard|reset|archive|merge|sign out|log out)\b", re.I)
PLAN_ITEM = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": list(KINDS)},
        "target": {"type": "string"},
        "near": {"type": "string"},
        "text": {"type": "string"},
        "submit": {"type": "boolean"},
    },
    "required": ["action", "target", "near", "text", "submit"],
    "additionalProperties": False,
}


def plain(text):
    return " ".join(re.findall(r"\w+", (text or "").casefold()))


def beside(obs, e):
    """The names around a control without one (a checkbox in a list row): they say which row it belongs to."""
    at = next(i for i, x in enumerate(obs.elements) if x.id == e.id)
    before = [x.name for x in obs.elements[:at] if x.name][-1:]
    return e.group, *before, *[x.name for x in obs.elements[at + 1:] if x.name][:2]


def level(a, b):
    """Two controls on one line of the screen: they share at least half of the lower one's height."""
    if not a.lines or not b.lines:
        return False
    shared = min(a.lines[1], b.lines[1]) - max(a.lines[0], b.lines[0])
    return shared * 2 >= max(1, min(a.lines[1] - a.lines[0], b.lines[1] - b.lines[0]))


def key(obs, e):
    """The same control on a later reading: its role and name, which of several alike it is, and its row."""
    same = [x.id for x in obs.elements if (x.role, x.name) == (e.role, e.name)]
    return e.role, e.name, same.index(e.id), len(same), "" if e.name else beside(obs, e)


def find_key(obs, wanted):
    role, name, nth, count, row = wanted
    same = [e for e in obs.elements if (e.role, e.name) == (role, name)]
    found = same[nth] if len(same) == count else None
    # Without a name both its place and its neighbours have to be unchanged: after a row has gone, the neighbours alone
    # do not say whose control it is.
    return found if found is None or name or beside(obs, found) == row else None


def names(obs):
    return {e.name for e in obs.elements if e.name}


def alike(a, b):
    """Two readings of the same screen or form, whatever its fields hold."""
    return bool(a and b) and len(a & b) * 2 >= max(len(a), len(b))


def fields(obs):
    """What a form holds: the value or state of each named field."""
    return {e.name: e.value if e.checked is None else e.checked for e in obs.elements
            if e.name and ("type" in e.actions or "select" in e.actions or e.checked is not None)}


def carry(action, old, new):
    """The action for a screen that changed while the model was deciding, or None when it must decide again."""
    if action.element is not None:
        e = old.element(action.element)
        same = find_key(new, key(old, e)) if e else None
        if same is None or same.value != e.value or same.checked != e.checked or same.enabled != e.enabled:
            return None
        return replace(action, element=same.id)
    if action.type in ("done", "fail") or action.type == "scroll" and not new.can_scroll:
        return None
    left, right = names(old), names(new)
    return action if left and right and len(left & right) / len(left | right) >= 0.7 else None


def read_plan(items):
    """The usable part of a planned list: it ends at the first entry that is not well formed."""
    out = []
    for item in items if isinstance(items, list) else ():
        if not isinstance(item, dict) or item.get("action") not in KINDS:
            break
        entry = {k: item.get(k, "") for k in ("action", "target", "near", "text")}
        if not all(isinstance(v, str) for v in entry.values()):
            break
        entry["submit"] = item.get("submit") is True
        if entry["action"] in ("click", "type", "select") and not entry["target"].strip():
            break
        if entry["action"] == "press" and entry["text"] not in PRESS_KEYS:
            break
        out.append(entry)
        if len(out) == MAX_PLANNED:
            break
    return out


class Ahead:
    def __init__(self):
        self.items = []
        self.known = set()  # labels the model has seen: only these may be a deletion
        self.note = ""
        self.did = []  # what was carried out since the model last decided
        self.same_screen = False
        self.seen = []  # the screens the model decided on
        self.shown = False  # the model has seen the form that is open now
        self.filled = set()  # the fields of this form that the plan has set
        self.forms = []  # (names, values) of the forms the model has seen or let pass
        self.passed = []  # the controls of this form seen so far, in the order they came by
        self.absent = {}  # label -> the form's controls among which it was not found
        self.looked = 0  # swipes made for the step at hand
        self.made = self.dropped = 0

    def __bool__(self):
        return bool(self.items)

    def load(self, items, obs, knows=None):
        """Keep the planned actions; a number names a control of the screen the model is looking at.
        `knows(label)`: whether this app has shown it. With website memory the plan ends at the first label it has not:
        the agent planned taps on the website's "Add a tag", which this app calls "Manage tags" (2026-12-21)."""
        self.items, self.note, self.shown = [], "", True
        self.see(obs)
        self.seen.append(names(obs))
        self.remember(obs)
        self.known = {plain(e.name) for e in obs.elements}
        for item in read_plan(items):
            number = re.fullmatch(r"\s*\[?(\d+)\]?\s*", item["target"])
            if number and item["action"] in ("click", "type", "select"):
                e = obs.element(int(number[1]))
                # A label can be a bare number as well (a day in a calendar).
                if "[" in item["target"] or not any(plain(x.name) == number[1] for x in obs.elements):
                    if e is None:
                        break
                    item["key"] = key(obs, e)
            if knows and "key" not in item and item["action"] in ("click", "type", "select") and not knows(item["target"]):
                break
            self.items.append(item)

    def drop(self, why=""):
        if self.items:
            self.dropped += len(self.items)
            if why:
                self.note = why
        self.items = []

    def remember(self, obs):
        if held := fields(obs):
            self.forms = [f for f in self.forms if not alike(set(f), set(held))] + [held]

    def unread(self, obs):
        """Whether a form is about to be saved that the model has not looked at: neither this one nor the one before
        of its kind with the same content. A plan opened the task form from the general list instead of the project,
        and the task was saved without its client (inv-a, 2026-12-21)."""
        held = fields(obs)
        if self.shown or not held:
            return False
        for before in reversed(self.forms):
            if alike(set(before), set(held)):
                return any(before[k] != v for k, v in held.items() if k in before and k not in self.filled)
        return True

    def see(self, obs):
        self.passed += [e.name for e in obs.elements if e.name and e.name not in self.passed]

    def take_note(self):
        """For the next decision: what was done since the last one, and why the plan ended early.

        The screen alone does not show it. After fifteen planned taps an agent was told only "changed", took the last song
        for missing and added it twice (sub-a, 2026-12-21)."""
        did, note = self.did, self.note
        self.did, self.note = [], ""
        if len(did) > 1:
            left = len(did) - MAX_TOLD
            told = "; ".join(did[-MAX_TOLD:])
            note = (f"Done since your last decision, in this order{f' (after {left} more)' if left > 0 else ''}: {told}. "
                    "What worked needs no repeating. " + note).strip()
        return note

    def after(self, before, action, after, ok):
        """Whether the plan may go on after a step."""
        # Filling a form in: the next field may only be further down on the same screen.
        self.same_screen = action.type in ("type", "select", "scroll") or before.location == after.location and len(
            {e.name for e in before.elements} & {e.name for e in after.elements}) * 2 >= len(before.elements)
        target = before.element(action.element)
        if action.type not in ("wait", "done", "fail"):
            self.did.append(action.intent[:110] + ("" if ok else " (not confirmed)"))
        went_back = action.type == "back" or bool(action.type == "click" and target and BACK.match(target.name or ""))
        if self.same_screen and target is not None and action.type in ("type", "select", "click"):
            self.filled.add(target.name)
        if self.shown and self.same_screen:
            self.remember(after)
        if not self.same_screen:
            self.passed, self.filled, self.shown = [], set(), False
        self.see(after)
        if not self.items:
            return
        if not ok:
            self.drop()
        elif blocked(after) or any(WRITE_FAILURE.search(m) for m in after.messages):
            self.drop("The screen shows a problem, so the rest of your plan was not carried out.")
        elif went_back and not alike(names(before), names(after)) and not any(alike(s, names(after)) for s in self.seen):
            self.drop("Back led to a screen you have not seen, so the rest of your plan was not carried out.")
        elif (not went_back and (self.items[0]["action"] == "back" or BACK.match(self.items[0]["target"].strip()))
              and action.type == "click" and not self.same_screen
              and not alike(names(before), names(after)) and any(alike(s, names(after)) for s in self.seen)):
            # The tap went back by itself: Wallabag closes an article that is marked as read, and one more Back left
            # the app (2026-12-21). The rest of the plan is still matched to the screen it meets.
            self.items.pop(0)

    def match(self, item, obs):
        """The one control the entry means, None when there is none, False when several could be meant."""
        kind = item["action"]
        if "key" in item:
            return find_key(obs, item["key"])
        pool = [e for e in obs.elements if e.enabled and kind in e.actions and e.name]
        wanted = plain(item["target"])
        if not wanted:
            return None
        hits = [e for e in pool if plain(e.name) == wanted]
        if not hits:
            hits = [e for e in pool if plain(e.name).startswith(wanted + " ")]
        if not hits and len(wanted) >= 4:
            hits = [e for e in pool if f" {wanted} " in f" {plain(e.name)} "]
        near = plain(item["near"])
        if near and near != wanted and hits:
            hits = self.beside(near, hits, obs)
        if len(hits) > 1:
            return False
        return hits[0] if hits else None

    @staticmethod
    def beside(near, hits, obs):
        """Of several alike, the one that belongs to the named record: in its own name, else the first one listed after
        the record and before the next record's.

        A list with its checkbox in front of the name has that one in the next row: Linkding's bulk edit ticked the
        bookmark below each named one (lnk-a, 2026-12-22). When the one listed after is not on the record's line and
        another one is, that one is meant."""
        own = [e for e in hits if f" {near} " in f" {plain(e.name)} "]
        if own:
            return own
        order = [e.id for e in obs.elements]
        anchors = [e for e in obs.elements if f" {near} " in f" {plain(e.name)} {plain(e.value)} "]
        if not anchors:
            return []
        if len(hits) == 1 and not order.index(anchors[0].id) < order.index(hits[0].id):
            return hits
        found = set()
        for a in anchors:
            after = next((h for h in hits if order.index(h.id) > order.index(a.id)), None)
            if after is None or not level(a, after):
                line = [h for h in hits if h.id != a.id and level(a, h)]
                after = min(line, key=lambda h: abs(order.index(h.id) - order.index(a.id))) if line else after
            if after is not None:
                found.add(after.id)
        return [h for h in hits if h.id in found]

    def look(self, item, obs, swipe):
        """Bring a planned control of the form being filled in into view, as a browser does by itself before it types
        into a field further down. (control or None, screen)"""
        wanted, before = plain(item["target"]), list(self.passed)
        missing = self.absent.get(wanted)
        if missing and len(missing & {e.name for e in obs.elements}) * 2 >= len(obs.elements):
            return None, obs  # looked for on this form before
        directions = ["up"] if any(plain(n).startswith(wanted) for n in before) else ["down"]
        for direction in directions:
            for _ in range(MAX_LOOKS):
                moved = swipe(obs, direction)
                if moved is None:
                    break
                self.looked += 1
                same = moved.fingerprint() == obs.fingerprint()
                obs = moved
                found = self.match(item, obs)
                self.see(obs)
                if found is not None or same:
                    if found is not None:
                        return found, obs
                    break
        self.absent[wanted] = set(self.passed)
        others = [n[:40] for n in self.passed if n not in before][:14]
        self.drop(f'Your planned "{item["target"]}" is not on this form, which was scrolled {directions[0]} to look for it'
                  + (". It passed: " + ", ".join(others) if others else "") + ". You decide again here.")
        return None, obs

    def next(self, obs, reread=None, swipe=None):
        """(action or None, screen): the next planned action for this screen. Without one the plan is over.
        `reread` gives the settled screen, `swipe(screen, direction)` the one after a swipe (None: not possible)."""
        self.looked = 0
        if not self.items:
            return None, obs
        item = self.items[0]
        kind = item["action"]
        label = item["target"] or item["text"] or kind
        if "key" in item and not item["key"][1]:
            label = f"the {item['key'][0]} at " + next((n for n in item["key"][4][::-1] if n), label)[:40]
        elif "key" in item:
            label = item["key"][1][:60]  # "Type [50]" told neither this run nor the memory which field it was
        intent = f"{kind.capitalize()} {label}" + (f" ({item['near']})" if item["near"] else "")
        if kind in ("press", "scroll", "back"):
            action = Action(kind, intent, text=item["text"] if kind == "press" else None,
                            direction=(item["text"] or item["target"]).strip().lower() or "down" if kind == "scroll" else None)
        else:
            found = self.match(item, obs)
            if found is None and reread is not None:
                obs = reread()  # the screen may still be on its way
                found = self.match(item, obs)
            if found is None and self.same_screen and obs.can_scroll and swipe is not None:
                found, obs = self.look(item, obs, swipe)
            if not found:
                self.drop(f'Your planned "{label}" ' + ("matches several controls" if found is False else "is not on this "
                          "screen") + ", so you decide again here.")
                return None, obs
            if DESTRUCTIVE.search(found.name) and plain(found.name) not in self.known:
                self.drop(f'"{found.name}" was not carried out ahead: decide it on this screen.')
                return None, obs
            if (kind == "click" and COMMIT.search(found.name) or item["submit"]) and self.unread(obs):
                self.drop(f'Before "{found.name}": you have not seen this form yet. Check that its fields and its client, '
                          "project or other links are right, then go on.")
                return None, obs
            action = Action(kind, intent, element=found.id, text=item["text"] if kind != "click" else None,
                            submit=item["submit"] if kind == "type" else False)
        try:
            validate_action(action, obs)
        except ValueError:
            self.drop(f'Your planned "{label}" is not possible on this screen, so you decide again here.')
            return None, obs
        self.items.pop(0)
        self.made += 1
        return action, obs
