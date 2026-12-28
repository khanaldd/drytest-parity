"""Goal-bound form transitions. This layer does not know a service, fixture or journey name."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import re

from .form_memory import label_key, MUTATION, PRIVATE_LABEL, RECEIPT, REJECTION, NOTICE_PREFIX

# Standard abbreviations in native labels, not a list of app fields.
EXPAND = {"min": "minimum", "max": "maximum", "qty": "quantity", "amt": "amount", "num": "number"}
SENSITIVE = re.compile(r"\b(?:credentials?|e-?mail|account|card|payment|address|phone|url|search|filter|"
                       r"pass(?:word|code)|verification|key|token|secret|otp|login|auth|pin|cvv)\b", re.I)
SUBMIT = re.compile(r"^(?:save|submit|apply|update|confirm|store)(?:$|[\s&])", re.I)
ENTRY = re.compile(r"^(?:new|add|create|edit|configure|manage)(?:\s+.{1,50})?$", re.I)
RETURN = re.compile(r"^(?:navigate back|go back|back|up)$", re.I)


def one(items):
    found = list(items)
    return found[0] if len(found) == 1 else None


def terms(label):
    words = re.findall(r"[^\W\d_]+", label.casefold())
    return [label_key(EXPAND.get(w, w)) for w in words]


def key(label):
    """Opaque label with punctuation, case and common abbreviations normalized."""
    clean = " ".join(EXPAND.get(w, w) for w in re.findall(r"[^\W\d_]+", label.casefold()))
    if (not label or re.search(r"[\d/@#<>_]", label) or SENSITIVE.search(label) or MUTATION.search(label)
            or PRIVATE_LABEL.search(label)):
        return ""
    return label_key(clean)


def heading(obs):
    title = next(iter(obs.headings), "") or obs.text.split("|", 1)[0].strip() or obs.title
    return key(title)


def literal(value, goal, kind="type"):
    """Keep a reference into the goal, never a page-supplied instruction or a hidden value."""
    if not value or not re.fullmatch(r"[\w][\w .'-]{0,46}", value) or SENSITIVE.search(value):
        return None
    hits = list(re.finditer(r"(?<!\w)" + re.escape(value) + r"(?!\w)", goal))
    if not hits and kind == "select" and value.isalpha() and len(value) >= 3:
        hits = list(re.finditer(r"(?<!\w)" + re.escape(value) + r"(?=s?\b)", goal, re.I))
    if not hits:
        return None
    return [hits[0].start(), hits[0].end()]


def field_kind(e):
    if not e.enabled or e.autocomplete or not key(e.name):
        return ""
    if e.role == "textbox" and "type" in e.actions:
        return "type"
    if "select" in e.actions and e.role in ("combobox", "select"):
        return "select"
    return ""


def receipt(obs, after):
    messages = set(after.messages) - set(obs.messages)
    return bool(any(RECEIPT.fullmatch(NOTICE_PREFIX.sub("", s.strip())) for s in messages)
                and not any(REJECTION.search(s) for s in messages))


def named_edit(obs, goal):
    """Only an explicit editor with one stable, goal-named record can replace existing data."""
    title = next(iter(obs.headings), "") or obs.text.split("|", 1)[0].strip() or obs.title
    if not re.match(r"^(edit|modify|update|change)\s+\w", title, re.I):
        return
    name = one(e for e in obs.elements if field_kind(e) == "type" and (obs.platform == "web" or not e.focused) and e.value
               and re.fullmatch(r"(?:(?:record|item) )?(?:name|title)", e.name, re.I))
    if name and re.fullmatch(r"[^\W\d_][\w '-]{1,45}", name.value) and not SENSITIVE.search(name.value):
        found = re.search(r"(?<!\w)" + re.escape(name.value) + r"(?!\w)", goal, re.I)
        if found:
            return [key(name.name), *found.span()]


def previous(value):
    return sha256(value.strip().casefold().encode()).hexdigest()


def initial_matches(field, value):
    if field.get("record"):
        return previous(value) == field["prior"]
    return value == field["initial"]


def capture_draft(goal, before, action, after, effect, error):
    """Encode a possible entry, a retained edit, or a save. A single event is never enough."""
    if (before.platform != "web" or after.platform != "web" or error or action.submit
            or effect in ("failed", "refused", "unresolved", "unchanged", "no_effect", "blocked")):
        return {}
    control = before.element(action.element)
    if not control or not control.enabled:
        return {}
    for obs in (before, after):
        if any(PRIVATE_LABEL.search(e.name) and "type" in e.actions
               and not e.autocomplete for e in obs.elements):
            return {}
    form = heading(before)
    destination = heading(after)
    label = key(control.name)
    record = named_edit(before, goal)
    if action.type == "click":
        if (label and ENTRY.fullmatch(control.name) and form and destination and destination != form
                and control.role in ("link", "button") and sum(bool(field_kind(e)) for e in after.elements) >= 2):
            return {"entry": label, "source": form, "destination": destination}
        if (form and SUBMIT.match(control.name) and not MUTATION.search(control.name)
                and not any(e.invalid for e in before.elements)
                and not any(re.search(r"\b(?:not saved|failed|error|unsuccessful)\b", s, re.I) for s in after.messages)
                and (effect == "confirmed" or receipt(before, after) or
                     (record and effect == "changed" and destination and destination != form
                      and not any(field_kind(e) and e.name == "Name" for e in after.elements)))):
            stored = {}
            for e in before.elements:
                if field_kind(e) and (span := literal(e.value, goal, field_kind(e))):
                    k = key(e.name)
                    stored[k] = span if k not in stored else None
            if len(stored) >= 2 or (record and stored):
                return {"commit": form, "retained": stored, "record": record}
        return {}
    if (not form or destination != form or not label or action.type != field_kind(control)
            or control.value == action.text):
        return {}
    if record:
        # A non-empty replacement binds the old value as well as the record and field.
        if (named_edit(after, goal) != record or label == record[0] or not control.value
                or SENSITIVE.search(control.value) or MUTATION.search(control.value)
                or (action.type == "type" and not (control.value.isdecimal() and action.text.isdecimal()))
                or (action.type == "select" and not key(control.value))):
            return {}
    elif control.value not in ("", "0") or control.value == "0" and not (action.text or "").isdecimal():
        return {}
    span = literal(action.text, goal, action.type)
    if not span:
        return {}
    for screen in (before, after):
        same = one(e for e in screen.elements if key(e.name) == label and field_kind(e))
        if (not same or field_kind(same) != action.type or same.invalid
                or (screen is after and same.value != action.text)):
            return {}
    return {"edit": form, "key": label, "terms": terms(control.name), "kind": action.type,
            "span": span, "initial": "" if record else control.value, "record": record,
            "prior": previous(control.value) if record else ""}


@dataclass(frozen=True)
class Draft:
    id: str
    operation: str
    strength: str
    evidence_ids: tuple
    heading: str
    entry: str
    source: str
    fields: tuple
    remedy: str = ""
    requirement: str = ""


def drafts(events, goal):
    """Compile only uninterrupted editor episodes ending in a positive receipt with readback."""
    active, steps, entry, prior = "", {}, {}, 0
    for ref, event in events:
        n = int(ref[1:])
        action = event.get("action", {})
        data = action.get("draft_proof", {})
        if n != prior + 1:
            active, steps, entry = "", {}, {}
        prior = n
        if data.get("entry"):
            active, steps, entry = data["destination"], {}, dict(data, ref=ref)
            continue
        if data.get("edit"):
            if active != data["edit"]:
                active, steps, entry = data["edit"], {}, {}
            start, end = data["span"]
            if not 0 <= start < end <= len(goal) or literal(goal[start:end], goal, data["kind"]) != [start, end]:
                active, steps, entry = "", {}, {}
                continue
            steps[data["key"]] = dict(data, ref=ref)
            continue
        if (active and data.get("commit") == active and (1 if data.get("record") else 2) <= len(steps) <= 12
                and all(edit.get("record") == data.get("record") and data["retained"].get(k) == edit["span"]
                        for k, edit in steps.items())):
            ids = [entry["ref"]] if entry else []
            ids.extend(e["ref"] for e in steps.values())
            yield Draft("sequence:" + ref, event["context"], "demonstrated", (*ids, ref), active,
                        entry.get("entry", ""), entry.get("source", ""), tuple(steps.values()))
        if action.get("kind") not in ("wait", "scroll"):
            active, steps, entry = "", {}, {}


def target_key(e):
    return key(e.tooltip.strip() or e.name.strip())


def clickable(e):
    return (e.enabled and "click" in e.actions and "type" not in e.actions and e.checked is None
            and not MUTATION.search(e.name + " " + e.tooltip))


def matches_value(e, field, goal):
    value = goal[slice(*field["span"])]
    if key(e.name) == field["key"] and field_kind(e):
        return e.value.casefold() == value.casefold() if field["kind"] == "select" else e.value == value
    # Compound Android labels often read "Section name Chosen value".
    return bool(e.name.casefold().endswith(" " + value.casefold()) and key(e.name[:-len(value)].strip()) == field["key"])


def field_input(screen, field):
    match = one(e for e in screen.elements if key(e.name) == field["key"] and field_kind(e))
    if match and field_kind(match) == field["kind"]:
        return match


def section(obs, field):
    """Allow a native section only if it explicitly lists every discriminating field term."""
    expected = set(field["terms"])
    if len(expected) < 2 or "" in expected:
        return
    return one(e for e in obs.elements if clickable(e) and "," in e.name and not SUBMIT.match(e.name)
               and expected <= set(terms(e.name)) and not any(c.isdigit() for c in e.name))


def prior_row(obs, field):
    """Match both halves of a label-value pair. A different starting value invalidates it."""
    if not field.get("record") and (field["kind"] != "type" or field["initial"] != "0"):
        return
    pairs = [(e, e.name[j + 1:]) for e in obs.elements if clickable(e)
             for j, char in enumerate(e.name) if char == " " and key(e.name[:j]) == field["key"]]
    if len(pairs) == 1 and initial_matches(field, pairs[0][1]):
        return pairs[0][0]


def picker(obs, field, goal):
    """A choice dialog must expose both the old and requested options and no other form."""
    if field["kind"] != "select" or not field.get("record") or any("type" in e.actions for e in obs.elements):
        return
    possible = [e for e in obs.elements if clickable(e) and e.role in ("option", "clickable", "radio")
                and key(e.name) and not SUBMIT.match(e.name) and not RETURN.fullmatch(e.name)]
    old = one(e for e in possible if initial_matches(field, e.name))
    new = one(e for e in possible if e.name.casefold() == goal[slice(*field["span"])].casefold())
    if old and new and old != new:
        return new


def reception(obs):
    return any(RECEIPT.fullmatch(NOTICE_PREFIX.sub("", s.strip())) and not REJECTION.search(s)
               for s in (*obs.messages, *obs.text.split("|")))


def exposed(obs, field, goal):
    return one(e for e in obs.elements if e.enabled and matches_value(e, field, goal))


def child_input(obs, field):
    e = field_input(obs, field)
    if (e and field["kind"] == "type" and sum("type" in el.actions for el in obs.elements) == 1
            and obs.text.strip().casefold() in ("input", "enter value", "edit value")
            and one(x for x in obs.elements if clickable(x) and x.name.casefold() in ("ok", "save"))):
        return e


def safe_editor(obs):
    return (not any(PRIVATE_LABEL.search(e.name) and "type" in e.actions for e in obs.elements)
            and not any(e.invalid for e in obs.elements)
            and all(not REJECTION.search(s) for s in obs.messages))


class FormProgress:
    """A short-lived checklist bound to one demonstrated form. No goal- or site-specific rules."""

    def __init__(self, goal, facts):
        self.goal = goal
        self.forms = [f for f in facts if f["id"].startswith("sequence:")]
        self.closed = set()
        self.entered = set()
        self.leave()

    def leave(self):
        self.active = self.child = None
        self.seen = set()

    def value(self, field):
        return self.goal[slice(*field["span"])]

    def parent(self, obs, form):
        if form["heading"] != heading(obs) or not safe_editor(obs):
            return False
        record = form["fields"][0].get("record")
        if record and named_edit(obs, self.goal) != record:
            return False
        # Require a second anchor, e.g. the editable record name or a uniquely matching section.
        anchor = False
        for f in form["fields"]:
            e = field_input(obs, f)
            if not e and any(key(x.name) == f["key"] and ("type" in x.actions or "select" in x.actions)
                             for x in obs.elements):
                return False  # duplicate, disabled or incompatible field
            if e:
                if not initial_matches(f, e.value) and not matches_value(e, f, self.goal):
                    return False
                anchor = True
            if section(obs, f):
                anchor = True
        return anchor

    def bind(self, obs):
        if self.active or not self.forms:
            return
        compatible = [f for f in self.forms if f["id"] not in self.closed and self.parent(obs, f)]
        if len(compatible) == 1:
            self.active = compatible[0]
            self.entered.add(self.active["id"])

    def unfinished(self, obs):
        if not self.active:
            return []
        return [f for f in self.active["fields"] if f["key"] not in self.seen
                and not exposed(obs, f, self.goal)]

    def review(self, obs):
        """A completion cue requires every demonstrated field and one unambiguous final control."""
        from .form_memory import save_control
        form = self.active
        if (not form or self.child or not safe_editor(obs) or self.unfinished(obs)
                or not any(exposed(obs, f, self.goal) for f in form["fields"])
                or any(e.required and not e.value and field_kind(e) for e in obs.elements)):
            return
        button = save_control(obs)
        if button and clickable(button):
            return form, button

    def resolve(self, obs):
        """Propose a single step on the live screen. The global executor still validates and budgets it."""
        if not self.forms or not safe_editor(obs):
            return
        self.bind(obs)
        if not self.active:
            forms = [f for f in self.forms if f["id"] not in self.closed | self.entered
                     and f["entry"] and not f["fields"][0].get("record") and heading(obs) == f["source"]]
            form = one(forms)
            if form and not any(e.focused and "type" in e.actions for e in obs.elements):
                button = one(e for e in obs.elements if clickable(e) and target_key(e) == form["entry"]
                             and e.role in ("button", "link", "clickable"))
                if button:
                    return form, "Enter demonstrated form", button, None, ""
            return
        form = self.active
        if self.child:
            field = self.child
            if (e := child_input(obs, field)):
                if e.value == self.value(field):
                    save = one(x for x in obs.elements if clickable(x) and x.name.casefold() in ("ok", "save"))
                    return form, "Apply draft field", save, field, ""
                if initial_matches(field, e.value):
                    return form, "Enter draft field", e, field, self.value(field)
            elif choice := picker(obs, field, self.goal):
                return form, "Select draft value", choice, field, ""
            elif (row := prior_row(obs, field)):
                return form, "Open draft field", row, field, ""
            return
        pending = self.unfinished(obs)
        if not pending:
            return
        if self.parent(obs, form):
            # Prefer visible fields. Do not navigate away while one can be completed here.
            for field in pending:
                e = field_input(obs, field)
                if not e or not initial_matches(field, e.value):
                    continue
                value = self.value(field)
                if field["kind"] == "select":
                    value = one(s for s in e.options if s.casefold() == value.casefold())
                    if not value:
                        continue
                return form, "Enter draft field", e, field, value
            for field in pending:
                # Visit only a field whose exact prior value and goal replacement are known.
                if field.get("record") or field["initial"] == "0" and self.value(field).isdecimal():
                    if control := section(obs, field):
                        return form, "Open unfinished section", control, field, ""
        elif (self.seen and any(exposed(obs, f, self.goal) for f in form["fields"])
              and any(f["initial"] == "0" and self.value(f).isdecimal() for f in pending)
              and any(SUBMIT.match(e.name) for e in obs.elements)
              and not any("type" in e.actions for e in obs.elements)):
            back = one(e for e in obs.elements if clickable(e) and RETURN.fullmatch(e.name))
            if back:
                return form, "Continue unfinished form", back, None, ""

    def check(self, move, after):
        form = move.fact
        if not safe_editor(after):
            return False
        if move.reason in ("Enter demonstrated form", "Continue unfinished form"):
            return self.parent(after, form)
        field = one(f for f in form["fields"] if f["key"] == move.scope)
        if not field:
            return False
        if move.reason == "Open unfinished section":
            return bool(prior_row(after, field))
        if move.reason == "Open draft field":
            e = child_input(after, field)
            return bool(e and initial_matches(field, e.value) or picker(after, field, self.goal))
        if move.reason == "Enter draft field":
            control = child_input(after, field) if self.child else field_input(after, field)
            return bool(control and matches_value(control, field, self.goal)
                        and (self.child or self.parent(after, form)))
        if move.reason in ("Apply draft field", "Select draft value"):
            return bool(exposed(after, field, self.goal) and not child_input(after, field))
        return False

    def observe(self, move, before, after, action, verified, effect):
        if not self.forms:
            return
        if not verified:
            if self.active:
                self.closed.add(self.active["id"])
            elif move and move.fact["id"].startswith("sequence:"):
                self.closed.add(move.fact["id"])
            self.leave()
            return
        if move and move.fact["id"].startswith("sequence:"):
            self.active = move.fact
            self.entered.add(self.active["id"])
            if move.reason == "Open unfinished section":
                self.child = one(f for f in self.active["fields"] if f["key"] == move.scope)
            elif move.reason in ("Apply draft field", "Select draft value"):
                self.child = None
        if not self.active:
            self.bind(after)
        if not self.active:
            return
        control = before.element(action.element)
        if (effect in ("confirmed", "edit_submitted") or receipt(before, after)
                or (not self.child and control and SUBMIT.match(control.name)
                    and action.type == "click" and not move and heading(after) != self.active["heading"])):
            self.closed.add(self.active["id"])
            self.leave()
            return
        # Retain only verified local continuations or the very same parent editor.
        linked = move and set(move.fact["evidence_ids"]) <= set(self.active["evidence_ids"])
        if not linked and not self.parent(after, self.active):
            self.leave()
            return
        if self.child and child_input(after, self.child):
            return
        for f in self.active["fields"]:
            if exposed(after, f, self.goal):
                self.seen.add(f["key"])
            elif field_input(after, f) or prior_row(after, f):
                self.seen.discard(f["key"])


class NativeReturns:
    """Learn reversible navigation inside a repeated workflow, never a coordinate or a submit."""

    def __init__(self, goal):
        self.allowed = bool(re.search(r"\b(?:every|each|all)\b", goal, re.I)
                            and not re.search(r"\b(?:remove|delete|send|publish|pay)\b", goal, re.I))
        self.destinations = {}
        self.receipt = None
        self.record = None

    @staticmethod
    def shape(obs):
        return frozenset(key(e.name) for e in obs.elements if key(e.name) and e.enabled and "click" in e.actions)

    def observe(self, before, action, after, fact, identity, succeeded):
        previous, self.receipt = self.receipt, None
        if not self.allowed or not succeeded:
            self.record = None
            return
        if fact and identity:
            self.record = fact, identity
        if reception(after) and not reception(before) and self.record and safe_editor(after):
            self.receipt = self.record
            return
        pressed = before.element(action.element)
        if (previous and action.type == "click" and pressed and RETURN.fullmatch(pressed.name)
                and heading(after) and not reception(after)):
            signature = (previous[0]["id"], self.shape(before))
            target = heading(after)
            if signature in self.destinations and self.destinations[signature] != target:
                target = ""  # more than one observed destination is ambiguous
            self.destinations[signature] = target
        if previous:
            self.record = None

    def resolve(self, obs, advice):
        if (not self.receipt or not reception(obs) or advice.get("candidates") or advice.get("selected")
                or any("type" in e.actions or e.checked is not None for e in obs.elements)):
            return
        fact, record = self.receipt
        shape = self.shape(obs)
        target = self.destinations.get((fact["id"], shape))
        button = one(e for e in obs.elements if clickable(e) and RETURN.fullmatch(e.name))
        if button and target and len(shape) >= 3:
            return fact, button, (record, target)
