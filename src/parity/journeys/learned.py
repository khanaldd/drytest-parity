"""What this run itself found out about the app, given back on later screens of the same run.

Only the memory arm uses it, together with the website memory. Nothing here comes from another run, from the
APK-alone run or from the server: every lesson is a tap this run made and the screen the app showed after it.

Three kinds of lesson:
- a control on a kind of screen opened something (a menu, a form, a page), was a dead end (the run went straight
  back without using it) or did nothing. On a later screen of the same kind it is named by its id there.
- a choice on a form cleared fields that were already filled: set it first next time.
- the path of taps and entries that finished the last record, to repeat for the next one.

The same record of taps lets the run repeat its own opening taps without asking the model (`repeat`): only a tap that
opened a menu or a chooser for the record before, from the same kind of screen. What saves is never repeated.
"""
from __future__ import annotations

import re

from .ahead import alike, plain

SAVE = re.compile(r"^(?:save|create|add|submit|confirm|done|update|apply|ok|store|record)\b", re.I)
# Actions, not settings: picking one of these from a menu starts or ends something rather than configuring the form.
ACTION = re.compile(r"^(?:save|create|add|new|submit|confirm|done|update|apply|ok|proceed|continue|next|finish|clear|"
                    r"reset|delete|remove|cancel|close|back|scan)\b", re.I)
DESTRUCTIVE = re.compile(r"\b(?:delete|remove|clear|erase|discard|reset|unshare|leave|sign out|log out)\b", re.I)
BACK = re.compile(r"^(?:back|close|cancel|discard|dismiss|navigate up|go back)\b", re.I)
MIN_SAME = 0.5  # share of named controls two screens must have in common to be the same kind of screen
MAX_LESSONS = 8
MAX_PATH = 24
MAX_SCREENS = 8  # screens of the app listed for planning
MAX_LABELS = 22  # labels listed for each
# Said outright: without it the first decision planned eleven taps with the website's names, 13.8 s for nothing (Wallabag,
# 2026-12-21).
NO_SCREENS = ("SCREENS OF THIS APP seen in this run: none yet, only CURRENT SCREEN. So then may name only its controls.")


def band(e):
    m = re.search(r"\b(top|middle|bottom|centre)\b", e.where or "")
    return m[1] if m else ""


def unlabelled(e):
    return not (e.name or e.tooltip)


def names(obs):
    return frozenset(e.name.casefold() for e in obs.elements if e.name and e.enabled)


def same_kind(a, b):
    left, right = names(a), names(b)
    if not left or not right:
        return False
    return len(left & right) / len(left | right) >= MIN_SAME


def same_form(a, b):
    """The same form, with a menu or picker drawn over one of them, or a choice that renamed some fields: most of the
    smaller screen's controls are on the other."""
    left, right = names(a), names(b)
    if not left or not right:
        return False
    return len(left & right) / min(len(left), len(right)) >= 0.6


def control_key(obs, e):
    """The same control on another screen of the same kind: its name, or for an unlabelled one its rank among the
    unlabelled controls of its role in the same band of the screen (the exact position drifts by a few percent)."""
    if not unlabelled(e):
        return (e.role, (e.name or e.tooltip).casefold())
    peers = [x for x in obs.elements if unlabelled(x) and x.role == e.role and band(x) == band(e)]
    return (e.role, "", band(e), [x.id for x in peers].index(e.id), len(peers))


def find(obs, key):
    hits = [e for e in obs.elements if e.enabled and control_key(obs, e) == key]
    return hits[0] if len(hits) == 1 else None


def label(e):
    if not unlabelled(e):
        return f'"{e.name or e.tooltip}"'
    where = (e.where or "").replace("no label; ", "")
    return f"unlabelled {e.role} ({where})" if where else f"unlabelled {e.role}"


def describe(before, after):
    """What a tap opened, in the app's own words: the new named controls, and whether the new screen is a form."""
    old = names(before)
    fresh = [e.name for e in after.elements if e.name and e.enabled and e.name.casefold() not in old]
    added = [e for e in after.elements if e.name and e.enabled and e.name.casefold() not in old]
    fresh = list(dict.fromkeys(fresh))[:8]
    if 2 <= len(added) <= 12 and all("type" not in e.actions for e in added) and (
            len(after.elements) <= 14 or same_kind(before, after)):
        kind = "a menu"  # a short list of choices, alone or drawn over the screen it was opened from
    elif any("type" in e.actions for e in after.elements):
        kind = "a form"
    else:
        kind = "a screen"
    title = next(iter(after.headings), "")
    text = kind + (f' titled "{title}"' if title else "")
    return text + (": " + ", ".join(fresh) if fresh else "")


def fields(obs):
    """Input fields by (role, name, n): n tells apart fields that share a generic name such as "text field"."""
    seen, out = {}, {}
    for e in obs.elements:
        if e.name and ("type" in e.actions or e.role in ("select", "combobox", "textbox")):
            n = seen[(e.role, e.name)] = seen.get((e.role, e.name), -1) + 1
            out[(e.role, e.name, n)] = e.value
    return out


def values(obs):
    return {k: v for k, v in fields(obs).items() if v}


class RunLearning:
    def __init__(self, enabled=True, steps=""):
        self.enabled = enabled
        self.order = website_order(steps) if enabled else []
        self.trail = []  # the taps and entries of this run, as (before, control, key, kind, after, changed, backing)
        self.rounds = []  # finished records: (screen, key, record)
        self.since = 0
        self.ended = ""
        self.expected = None  # what a repeated tap must show: (names, exactly these)
        self.repeated = False  # the step before was a repeated tap
        self.repeating = True
        self.lessons = []  # [screen, key, label, text]; the latest lesson per control wins
        self.resets = []  # [form screen, choice, cleared fields]
        self.steps = 0
        self.typed_at = {}  # field name -> the step this run last typed into it
        self.pending = None  # (screen, key, label, opened screen, opened text): a tap waiting for its verdict
        self.path = []  # steps since the last saved change
        self.saved_paths = []
        self.screens = []  # [opened by, names of its controls], the latest reading of each kind of screen
        self.shown = set()  # every label this app has shown in this run

    # -- the app's own labels ---------------------------------------------------------------------------------
    def saw(self, obs, by=""):
        if not self.enabled or obs.platform != "android":
            return
        fresh = list(dict.fromkeys(e.name for e in obs.elements if e.name))
        if not fresh:
            return
        self.shown.update(plain(n) for n in fresh)
        old = next((s for s in self.screens if alike(set(s[1]), set(fresh))), None)
        if old:  # scrolled, or seen again with other content: what is on it now comes first
            self.screens.remove(old)
            fresh += [n for n in old[1] if n not in fresh]
        self.screens.append([old[0] if old and old[0] else by, fresh[:MAX_LABELS]])
        del self.screens[:-MAX_SCREENS - 1]

    def knows(self, target, goal=""):
        """Whether this app has shown such a label in this run, or the goal itself names it (a client to choose)."""
        wanted = f" {plain(target)} "
        return bool(wanted.strip()) and (any(wanted in f" {n} " for n in self.shown) or wanted in f" {plain(goal)} ")

    def app_screens(self, obs):
        now = {e.name for e in obs.elements if e.name}
        rows = [f"- {f'after {chr(34)}{by[:40]}{chr(34)}: ' if by else ''}" + ", ".join(f'"{n[:50]}"' for n in labels)
                for by, labels in self.screens if not alike(set(labels), now)]
        return "\n".join(["SCREENS OF THIS APP seen in this run (its real control names; not on screen now)",
                          *rows[-MAX_SCREENS:]]) if rows else NO_SCREENS

    # -- recording --------------------------------------------------------------------------------------------
    def lesson(self, screen, key, name, text, warning=False):
        # A named control says what it does: only an unlabelled one gets a "not this" or "did nothing" lesson, so a
        # run that backed out of Save or Merge once is never steered away from it.
        if warning and len(key) == 2:
            return
        self.lessons = [x for x in self.lessons if not (x[1] == key and same_kind(x[0], screen))]
        self.lessons.append([screen, key, name, text])
        del self.lessons[:-40]

    def observe(self, before, action, after, effect, performed, error="", refused=False):
        if not self.enabled or before.platform != "android":
            return
        if refused or error or not performed:
            self.trail, self.since = [], 0  # what follows is not the same round any more
            return
        self.steps += 1
        e = before.element(action.element)
        changed = effect not in ("unchanged", "no_effect", "failed", "refused")
        backing = action.type == "back" or (action.type == "press" and (action.text or "").casefold() in (
            "escape", "back")) or (e is not None and action.type == "click" and BACK.match(e.name or e.tooltip or ""))
        returned = False
        finished = self.follow(before, action, e, after, changed, bool(backing))
        # A choice from a menu or picker opened on a form: the form it was opened from.
        origin = (self.pending[0] if self.pending and e is not None and action.type == "click" and e.name
                  and e.name.casefold() in self.pending[3] else None)
        if self.pending and action.type in ("scroll", "wait"):
            # What scrolling brings into view belongs to what was opened.
            self.pending = (*self.pending[:3], self.pending[3] | (names(after) - names(self.pending[0])), self.pending[4])
        elif self.pending:
            screen, key, name, fresh, text = self.pending
            self.pending = None
            now = names(after)
            if backing and now & fresh:
                pass  # closed something else on it: no verdict
            elif backing and not (now & fresh):
                self.lesson(screen, key, name, f"opened {text}; it was not what this run needed (it went straight back)",
                            warning=True)
                if self.path and self.path[-1][0] == key:
                    self.path.pop()
                returned = True
            elif e is not None and action.type == "click" and e.name and e.name.casefold() not in names(screen):
                self.lesson(screen, key, name, f'opened {text}; this run then used "{e.name}"')
            elif action.type in ("type", "select") and names(before) & fresh:
                self.lesson(screen, key, name, f"opened {text}; this run filled it in")
            elif not (now & fresh) and same_kind(after, screen):
                # Gone again without being used, by any control (an unlabelled back arrow too).
                self.lesson(screen, key, name, f"opened {text}; it was not what this run needed (it went straight back)",
                            warning=True)
                if self.path and self.path[-1][0] == key:
                    self.path.pop()
                returned = True
        if e is None:
            return
        key = control_key(before, e)
        fresh = names(after) - names(before)
        if action.type == "click" and not changed:
            self.lesson(before, key, label(e), "did nothing here", warning=True)
        elif action.type == "click" and changed and not backing and (len(fresh) >= 2 or not same_kind(before, after)):
            # A new screen, or a menu or picker drawn over this one.
            self.pending = (before, key, label(e), fresh, describe(before, after))
        # A save leaves a filled form: OK in a date picker or "Add" on a list starts nothing.
        saving = (action.type == "click" and changed and bool(SAVE.match(e.name or e.tooltip or ""))
                  and bool(values(before)) and not same_kind(before, after))
        # Only a choice (from a menu opened on the form, or a select) can reset a form: a save, a search, an added
        # tag or a Clear empties fields on purpose. The same form must come back with filled fields emptied.
        base = origin if origin is not None and not ACTION.match(e.name or "") else (
            before if action.type == "select" else None)
        if base is not None and changed and not saving and values(base) and fields(after) and same_kind(base, after):
            new = values(after)
            # A field typed into just before this tap was consumed by it (a tag added, a search sent): not a reset.
            cleared = [field[1] for field in values(base) if field[:2] != (e.role, e.name) and not new.get(field)
                       and self.steps - self.typed_at.get(field[1].casefold(), -9) > 1]
            if cleared:
                gone = {c.casefold() for c in cleared}
                # A field the choice cleared is filled again after it: what went in before does not belong.
                self.path = [x for x in self.path if x[3].casefold() not in gone
                             and not (x[2] == "click" and x[4] in gone)]
                choice = json_text(action.text or "") if action.type == "select" else label(e)
                self.resets = [x for x in self.resets if not (x[1] == choice and same_form(x[0], after))]
                self.resets.append([after, choice, cleared])
                del self.resets[:-6]
        if backing or returned:
            return
        if (action.type == "click" and changed and self.path and self.path[-1][2] == "click" and self.path[-1][6]
                and names(after) == names(self.path[-1][5])):
            self.path.pop()  # it opened another screen and this tap came back to the first one: a wrong turn
            return
        step = action.type
        if action.type == "type":
            text = action.text or ""
            self.typed_at[(e.name or "").casefold()] = self.steps
            if not text.strip():
                return
            shown = "the secret" if "<<" in text else json_text(text)
            entry = f"type {shown} in {label(e)}"
            # A field typed again replaces the earlier entry: the path keeps what was finally entered.
            self.path = [p for p in self.path if not (p[0] == key and p[1].startswith("type "))]
        elif action.type == "select":
            entry = f"choose {json_text(action.text or '')} in {label(e)}"
        elif changed:
            entry = f"tap {label(e)}"
        else:
            return
        # (control, text, kind, field typed into, field the tap picked a suggestion for)
        field = (e.name or "") if action.type in ("type", "select") else ""
        picked = self.path[-1][3].casefold() if (action.type == "click" and self.path and self.path[-1][3]
                                                  and e.name and self.path[-1][2] == "type") else ""
        # Another page, not a menu or a form: it keeps some of the app's navigation, or it is no short list of choices.
        page = action.type == "click" and not same_kind(before, after) and not fields(after) and (
            bool(names(before) & names(after)) or not describe(before, after).startswith("a menu"))
        self.path.append((key, entry, step, field, picked, before, page))
        if saving or finished:
            self.ended = ("ended in the last change this app saved" if saving or SAVE.match(e.name or e.tooltip or "")
                          else "finished the last record")
            self.saved_paths.append([p[1] for p in self.path][-MAX_PATH:])
            del self.saved_paths[:-2]
            self.path = []

    def follow(self, before, action, e, after, changed, backing):
        """Keep this run's own taps, and say whether this one finished a record: it came back to the list."""
        if self.repeated and backing:
            self.repeating = False  # the model undid a repeated tap: leave the choice to it from now on
        self.repeated = False
        if self.expected is not None:
            wanted, whole = self.expected
            self.expected = None
            if not changed or not (names(after) == wanted if whole else names(after) & wanted):
                self.repeating = False
            else:
                self.repeated = True
        key = control_key(before, e) if e is not None else None
        self.trail.append((before, e, key, action.type, after, changed, backing))
        self.since += 1  # steps since the last finished record: a round never reaches back over it
        del self.trail[:-40]
        if backing or not changed or e is None or action.type != "click" or fields(after):
            return False
        for i in range(len(self.trail) - 2, max(-1, len(self.trail) - 1 - self.since), -1):
            start, opener, start_key, kind, opened, moved, back = self.trail[i]
            if back or kind not in ("click", "type", "select"):
                return False
            if kind != "click" or not moved or not same_frame(start, after, start_key):
                continue
            depth = len(self.trail) - 1 - i
            if (same_frame(start, opened, start_key) or (e.name or "").casefold() in names(start)
                    or depth < (1 if SAVE.match(e.name or e.tooltip or "") else 2)):
                return False
            self.rounds.append((start, start_key, row_of(start, opener)))
            self.since = 0
            return True
        return False

    def repeat(self, obs):
        """(control, reason) for an opening tap this run has already proved on the record before, else None."""
        if not self.enabled or not self.repeating or obs.platform != "android" or not self.trail:
            return None
        before, e, key, kind, after, changed, backing = self.trail[-1]
        if not changed or backing or kind != "click" or e is None or names(after) != names(obs):
            return None
        # The menu of another record is open, with the same choices as last time: the choice that opened the next one.
        # A record that already had its round was opened for something else: that choice is the model's.
        record = row_of(before, e)
        if any(k == key and r == record and same_frame(s, before, key) for s, k, r in self.rounds):
            return None
        for i in range(len(self.trail) - 2, -1, -1):
            start, opener, start_key, start_kind, opened, moved, back = self.trail[i]
            if start_key != key or start_kind != "click" or not moved or back:
                continue
            chosen = self.trail[i + 1]
            if (not record or not row_of(start, opener) or row_of(start, opener) == record
                    or not same_frame(start, before, key) or names(opened) != names(obs)
                    or i + 2 >= len(self.trail) or chosen[3] != "click" or not chosen[5] or chosen[6]
                    or self.trail[i + 2][6] or chosen[1] is None or not chosen[1].name
                    or DESTRUCTIVE.search(chosen[1].name) or same_frame(start, chosen[4], key)
                    or not names(chosen[4]) - names(opened)):
                break
            if not any(k == key and r == row_of(start, opener) for _, k, r in self.rounds):
                break  # that round never came to an end
            item = find(obs, chosen[2])
            if item and "click" in item.actions and "type" not in item.actions:
                self.expected = names(chosen[4]) - names(opened), False
                return item, "Repeat this run's own choice"
            break
        return self.next_record(obs)

    def next_record(self, obs):
        """The next record's row button, when the last two rounds followed the order the website worked in."""
        if len(self.rounds) < 2 or not self.order:
            return None
        (_, first_key, first), (start, key, second) = self.rounds[-2:]
        if first_key != key or not first or not second or not same_frame(start, obs, key):
            return None
        starts = lambda name, record: name.casefold() == record or name.casefold().startswith(record + " ")
        for group in self.order:
            at = [i for i, record in enumerate(group) if starts(second, record)]
            if len(at) != 1 or not 0 < at[0] < len(group) - 1 or not starts(first, group[at[0] - 1]):
                continue
            record = group[at[0] + 1]
            hits = [e for e in obs.elements if e.enabled and control_key(obs, e) == key and starts(row_of(obs, e), record)]
            done = any(k == key and starts(r, record) and same_frame(s, obs, key) for s, k, r in self.rounds)
            menu = next((t[4] for t in reversed(self.trail) if t[2] == key and t[3] == "click" and t[5]), None)
            if len(hits) == 1 and not done and menu is not None and names(menu):
                self.expected = names(menu), True
                return hits[0], "Open the next record of the website's order"
        return None

    # -- showing ----------------------------------------------------------------------------------------------
    def lines(self, obs):
        if not self.enabled or obs.platform != "android":
            return []
        out = []
        for screen, key, name, text in reversed(self.lessons):
            if not same_kind(screen, obs):
                continue
            here = find(obs, key)
            if here and not any(line.startswith(f"[{here.id}] ") for line in out):
                out.append(f"[{here.id}] {text}.")
            if len(out) >= MAX_LESSONS:
                break
        for screen, choice, cleared in reversed(self.resets):
            if same_form(screen, obs):
                out.append(f"Choosing {choice} on this form cleared {', '.join(cleared[:4])}, which had been filled: "
                           "make that choice first, then fill them.")
        if self.saved_paths:
            last = self.saved_paths[-1]
            out.append(f"Path that {self.ended} (repeat it for the next record, with that "
                       "record's own values): " + " -> ".join(last))
        if not out:
            return []
        return ["LEARNED IN THIS RUN (from this app's own screens earlier in this run; ids are for the current screen)",
                *out]


def row_of(obs, e):
    """The record a row button belongs to: the named control listed right before it, when the screen has the button
    more than once or the record's name is there."""
    i = obs.elements.index(e)
    before = obs.elements[i - 1] if i else None
    if before is None or not before.name or not e.name or before.name.casefold() == e.name.casefold():
        return ""
    return before.name


def frame(obs, key):
    """The names on a screen without the records themselves: what stays when the list shows other records."""
    rows = {row_of(obs, e).casefold() for e in obs.elements if control_key(obs, e) == key}
    return names(obs) - rows


def same_frame(a, b, key):
    left, right = frame(a, key), frame(b, key)
    return len(left & right) >= 2 and len(left & right) / len(left | right) >= MIN_SAME


def website_order(steps):
    """Records the website handled one after another in the same way ("Select A", "Select B", "Select C")."""
    groups, verb = [], None
    for line in (steps or "").splitlines():
        line = re.split(r" \(control \"| typing \"| -> website showed: | \[| \(x\d", line.strip())[0]
        first, _, rest = line.partition(" ")
        if rest and first.casefold() == verb:
            groups[-1].append(rest.strip().casefold())
        else:
            groups.append([rest.strip().casefold()])
            verb = first.casefold()
    return [g for g in groups if len(g) >= 3 and len(set(g)) == len(g) and all(len(x) >= 3 for x in g)]


def json_text(text):
    text = " ".join(text.split())
    return '"' + (text if len(text) <= 80 else text[:77] + "...") + '"'
