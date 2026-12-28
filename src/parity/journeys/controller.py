"""Shared, visible-only working memory. No driver, evaluator, or stored changes."""
from __future__ import annotations

import json
import re
from collections import Counter, deque
from dataclasses import replace
from decimal import Decimal, InvalidOperation

from .ahead import COMMIT
from .evidence import area, blocked, signals, words
from .prompts import DECISION
from .execution import WRITE_FAILURE, WebsiteExecutor
from .guidance import FORM_AREAS, Guide, tag_input
from .edits import EditTracker
from .learned import BACK, RunLearning
from .recovery import JourneyGuard, screen_key
from ..memory_scope import private_screen
from ..models import PRESS_KEYS, Action
from ..policy import DecisionContext, validate_action


def equivalent(left, right):
    if re.match(r"^https?://", left, re.I):
        return left == right
    try:
        return Decimal(left.replace(",", ".")) == Decimal(right.replace(",", "."))
    except InvalidOperation:
        return left.strip().casefold() == right.strip().casefold()


def bookmark_url(obs):
    if area(obs) == "bookmark-edit":
        return next((e.value for e in obs.elements if "type" in e.actions
                     and re.match(r"https?://", e.value, re.I)), "")
    return ""


def obs_field_ids(obs):
    return tuple((f.id, f.role, f.name, f.group) for f in obs.elements if "type" in f.actions)


def readback(before, action, after):
    if action.type == "scroll":
        # Detect a swipe that entered text through a software keyboard. Never echo the old value.
        if obs_field_ids(before) == obs_field_ids(after) and area(before) == area(after):
            for field in before.elements:
                if field.focused and "type" in field.actions and after.element(field.id).value != field.value:
                    return "Scrolling changed the focused field. Check its value before saving."
        return ""
    if (action.type != "type" or action.submit or not action.text or "<<" in action.text
            or len(action.text) > 60 and not re.match(r"^https?://", action.text, re.I)):
        return ""
    el = before.element(action.element)
    if not el or not el.name or area(before) != area(after) or re.search("password|secret|key", el.name, re.I):
        return ""
    matches = [e for e in after.elements if e.name == el.name and e.group == el.group and "type" in e.actions]
    if len(matches) > 1 and obs_field_ids(before) == obs_field_ids(after):
        matches = [f for f in matches if f.id == el.id]
    if len(matches) == 1 and not re.search(r"[•*]", matches[0].value) and not equivalent(action.text, matches[0].value):
        return f"{el.name} did not retain the typed value. Check the field before continuing."
    return ""


BACK_NAMES = re.compile(r"^(?:back|navigate up|close|go back)$", re.I)
PICKER_EXIT = ("You left that screen by Back after changing choices on it. Back can discard them; its unlabelled "
               "button at the top right may be the one that confirms them. Check that the field shows your choice "
               "before saving.")


class PickerExit:
    """Choices changed on a screen that stays the same (a picker's rows toggled), then Back pressed while an unlabelled
    button at its top right was never tapped: the choices may be lost. Paperless Mobile's tag picker (pap-a,
    2026-12-21): four documents were saved without their tags because each picker was left by its Back arrow, and
    its top-right check, an icon without a label, confirms. Names no record or value, and applies to every arm."""

    def __init__(self):
        self.changed = None

    @staticmethod
    def layout(obs):
        return tuple((e.role, e.name) for e in obs.elements)

    def observe(self, before, action, after, performed, error):
        if not performed or error:
            return ""
        same = self.layout(before) == self.layout(after)
        target = before.element(action.element) if action.type == "click" else None
        leaving = action.type == "back" or bool(target and BACK_NAMES.match(target.name or ""))
        if leaving:
            unconfirmed = self.changed == self.layout(before) and not same and any(
                not e.name and e.role == "button" and "top right" in (e.region or e.where or "")
                for e in before.elements)
            self.changed = None
            return PICKER_EXIT if unconfirmed else ""
        if action.type == "click" and same and target is not None and target.name:
            self.changed = self.layout(before)
        elif not same:
            self.changed = None
        return ""


def form_values(obs):
    """The visible inputs of the current form. Focus, pictures and positions are excluded."""
    return area(obs), tuple((e.name, e.value, e.checked) for e in obs.elements
                            if "type" in e.actions or e.role in ("select", "combobox", "checkbox", "radio") or e.value
                            or re.search(r"due date|best before|expiry", e.name, re.I))


def stock_changed(before, after, name):
    """Require a quantity before and after. A row appearing on a list is not a receipt."""
    if not name:
        return False
    pattern = re.compile(rf"^{re.escape(name)}\s+(?:stock amount:?\s*)?(\d+(?:[.,]\d+)?)\s+([\w -]+)$", re.I)
    def rows(obs):
        return [match.groups() for line in obs.groups if (match := pattern.fullmatch(line.strip()))]
    old, new = rows(before), rows(after)
    return (len(old) == len(new) == 1 and old[0][1].casefold() == new[0][1].casefold()
            and not equivalent(old[0][0], new[0][0]))


EFFECTS = {"redrawn": "The control now looks different (another picture or colour); nothing else changed.",
           "field_set": "Field changed. Check whether the parent form still needs saving.",
           "edit_submitted": "Returned to the list after Save.",
           "no_effect": "No visible confirmation. Check the current record and any required fields before retrying."}


def screen(obs):
    lines = list(dict.fromkeys([*obs.headings, *obs.messages]))
    text = obs.text
    if obs.platform == "web":
        # Web observations repeat the same headings and alerts in three places. Keep each
        # verbatim once and remove the repeated navigation strip only if every link is listed.
        text = "\n".join(s for s in text.splitlines() if not s.startswith(("messages: ", "headings: "))
                         or any(value not in lines for value in s.split(": ", 1)[1].split(" | ")))
        for phrase in sorted(lines, key=len, reverse=True):
            if len(phrase) >= 25 and text.count(phrase) == 1:
                text = text.replace(phrase, "", 1)
        names = []
        for e in obs.elements:
            if e.role != "link" or not e.enabled:
                break
            if not e.name.startswith("link to /"):
                names.append(e.name)
        strip = " ".join(names)
        if len(names) >= 4 and text.startswith("page text: " + strip + " "):
            text = "page text: " + text[len("page text: " + strip + " "):]
    if text and text not in lines:
        lines.append(text[:950] if obs.platform == "web" else text)  # the app reader has its own limit
    # Describe the relationship between the two live controls, independently
    # of the task, website plan and condition.
    if field := tag_input(obs):
        lines.append(f"Possible tag input [{field.id}] beside Add.")
    links = False
    for e in obs.elements:
        if not e.enabled:
            continue
        attributes = [k for k in ("focused", "selected", "required", "invalid", "autocomplete") if getattr(e, k)]
        if e.group:
            attributes.append("group " + e.group)
        if e.region and e.role in ("button", "clickable", "option"):
            attributes.append(e.region)
        if e.tooltip:
            attributes.append("tooltip " + e.tooltip)
        if (obs.platform == "web" and e.role == "link" and tuple(e.actions) == ("click",)
                and not attributes and not e.where and not e.value and not e.options and e.checked is None):
            if not links:
                lines.append("Click links")
            links = True
            lines[-1] += f" [{e.id}] " + json.dumps(e.name, ensure_ascii=False)
            continue
        links = False
        label = e.describe()
        if e.role == "clickable" and e.actions == ("click",):
            label = label.replace("] clickable ", "] ", 1)
        lines.append(" ".join([label, "/".join(e.actions), *attributes]))
    if obs.can_scroll:
        lines.append("Scroll " + (obs.scroll or "if needed"))
    else:
        lines.append("No scroll")
    lines.append("Keys: " + " ".join(PRESS_KEYS))
    return "\n".join(lines)


def message(ctx):
    return re.sub(r"\n{3,}", "\n\n", DECISION.format(
        public_goal=ctx.goal, platform=ctx.platform,
        phase_and_remaining_decisions_and_time=ctx.budget, sign_in_only_if_needed="SIGN-IN\n" + ctx.signin if ctx.signin else "",
        current_visible_facts_and_pending_effects="\n".join(ctx.run_lines),
        optional_current_guide="GUIDE\n" + ctx.hints[0] if ctx.hints else "",
        recent_relevant_actions=ctx.recent,
        last_observed_effect_or_refusal=(ctx.feedback or "Start") + ("\n\n" + ctx.app_screens if ctx.app_screens else ""),
        sanitized_numbered_screen_and_supported_actions=screen(ctx.observation)))


ROUTE_HEADER = ("WEBSITE RESULTS TO REACH (verified on the website of this same server, starting from the same data; each line "
                "is one change the server saved, in this order, with its records and values. Reach the same results in this "
                "app by its own shortest way; \\n in a value is a line break. Skip lines this app already shows as done; "
                "make each change once.)")


RESULTS_HEADER = ("WHAT MUST BE TRUE IN THE END (from the goal and a website run on this same server and data that passed its "
                  "check: the right records and values). Reach it by this app's own shortest way, in any order that works. "
                  "When one screen here shows several of these records, handle them all from it. Skip what this app already "
                  "shows as done; make each change once.")


def route_block(plan):
    fact = next((f for f in plan if f["id"] == "website-route"), {})
    lines = [line for line in fact.get("remedy", "").splitlines() if line.strip()]
    return "\n".join([RESULTS_HEADER if fact.get("operation") == "results" else ROUTE_HEADER, *(f"{n}. {line}" for n, line in enumerate(lines, 1))]) if lines else ""


STEPS_HEADER = ("HOW THE WEBSITE DID IT, STEP BY STEP (the verified run behind these results, on the website's own screens. "
                "Use it to find the matching function here. When this app has a more direct way to a result, take that "
                "way instead of copying these steps. Where a line says the website went back or that no "
                "change was seen, the website may have gone around: look for the direct way in this app first. "
                "The control names in these lines are the website's. This app has its own: never use a website name as target "
                "unless this app shows it.)")


UNVERIFIED_HEADER = ("WHAT A WEBSITE RUN DID, STEP BY STEP (the same goal, server and starting data, but that run did NOT pass its "
                     "check: something in it is wrong or missing. Use it to find the records, their values and the matching "
                     "function here. GOAL decides what is right: check each record on this app's own screens, and do not "
                     "copy a step that GOAL does not ask for. The control names in these lines are the website's. This app "
                     "has its own: never use a website name as target unless this app shows it.)")


def steps_block(plan):
    fact = next((f for f in plan if f["id"] == "website-steps"), {})
    lines = [line for line in fact.get("remedy", "").splitlines() if line.strip()]
    return "\n".join([UNVERIFIED_HEADER if fact.get("operation") == "unverified-steps" else STEPS_HEADER, *(f"W{n}. {line}" for n, line in enumerate(lines, 1))]) if lines else ""


HINTS_HEADER = ("HINTS FROM THE WEBSITE (what a website run on this same server and data found out; the website looks different "
                "from this app. They save you searching: decide on CURRENT SCREEN how this app gets there fastest.)")
UNVERIFIED_HINTS = ("HINTS FROM A WEBSITE RUN THAT DID NOT PASS ITS CHECK (same goal, server and starting data; something in that "
                    "run is wrong or missing, so they tell how the service works, not which records are right. Find the "
                    "records GOAL means on this app's own screens.)")


def hints_block(plan):
    fact = next((f for f in plan if f["id"] == "website-hints"), {})
    lines = [line for line in fact.get("remedy", "").splitlines() if line.strip()]
    header = UNVERIFIED_HINTS if fact.get("operation") == "unverified-hints" else HINTS_HEADER
    return "\n".join([header, *(f"- {line}" for line in lines)]) if lines else ""


class Controller:
    def __init__(self, goal, plan=(), variant="adaptive", max_repeats=3):
        self.guard = JourneyGuard(max_repeats)
        self.goal = goal
        self.guide = Guide(goal, plan, variant)
        self.route = route_block(self.guide.plan)
        self.steps = steps_block(self.guide.plan)
        self.hints = hints_block(self.guide.plan)
        # The memory is for this app, not a website run to repeat: its way step by step is shown only when there is
        # nothing shorter to say, or while this run is not getting on.
        self.compact = bool(self.hints) or any(f["id"] == "website-route" and f.get("operation") == "results"
                                               for f in self.guide.plan)
        # The memory arm also learns from this run's own screens. The APK-alone arm has no website plan.
        self.learning = RunLearning(enabled=bool(self.route or self.steps), steps=next(
            (f.get("remedy", "") for f in self.guide.plan if f["id"] == "website-steps"), ""))
        self.own = None  # the tap this run repeats by itself on the current screen
        self.tapped = ""  # the control used last: what opened the screen that is shown now
        self.restart()
        self.suspended = False

    def restart(self):
        self.guide.interrupt()
        self.execution = WebsiteExecutor(self.goal, self.guide.plan, self.guide.variant)
        self.clear_pending()
        self.edits = EditTracker(self.goal)
        self.recovering = False
        m = re.search(r"\bcreate (.+?) in ", self.goal, re.I)
        self.object = m.group(1) if m else ""
        self.done = set()
        self.memory_created = set()
        self.opened = False
        self.visited = set()  # entered areas, separate from confirmed saves
        self.query = self.selected = self.parent = self.last = ""
        self.refused_once = False
        self.entered = {}  # field -> the text this run put into it on the form that is open
        self.emptied = {}  # those the app has emptied since
        self.away = 0  # screens in a row without any of them
        self.cleared = False  # the last step emptied one
        self.history = deque(maxlen=12)
        self.picker = PickerExit()
        self.completed_areas = set()
        self.entries = Counter()
        self.edit_url = ""
        self.url_changed = False
        self.counts = {}
        self.suspended = True

    def hint(self, obs, setup=False):
        return self.guide.select(self, obs, setup or private_screen(obs))

    def context(self, obs, setup, signin, index, remaining, seconds):
        advice = self.hint(obs, setup)
        lines = []
        website_lines = []  # run lines that come from the website plan: memory, though not a hint
        if not setup and area(obs) != "login" and not private_screen(obs):
            if self.route:
                website_lines.append(self.route)
            if self.hints:
                website_lines.append(self.hints)
            if self.steps and (not self.compact or self.recovering):
                website_lines.append(self.steps)
            missing = self.guide.prerequisites.missing(self, obs, area(obs))
            if missing:
                website_lines.append("Website guidance is waiting for visible confirmation that the named record "
                                     "exists. If this screen cannot create it, return to native navigation for the "
                                     "creation step.")
            lines.extend(website_lines)
            self.learning.saw(obs, self.tapped)
            learned = self.learning.lines(obs)
            if learned:
                lines.append("\n".join(learned))
            if self.url_changed:
                lines.append("URL changed during editing. Restore the original exactly before saving: " + self.edit_url)
            if self.counts and area(obs) in ("overview", "inventory", "product-detail", "shopping"):
                lines.append("Last confirmed counts: " + ", ".join(f"{k} {v}" for k, v in self.counts.items()))
            if self.done:
                lines.append("Visibly confirmed: " + ", ".join(sorted(self.done)))
            if self.selected:
                lines.append("Selected record: " + self.selected)
            elif self.query:
                lines.append("Search only: " + self.query)
            if self.parent:
                lines.append("Return to " + self.parent + " after this form.")
            if self.pending_on(obs):
                lines.append(f"Unconfirmed {self.pending}. Inspect its effect before another write.")
            for name, text in self.emptied.items():
                if any(e.name == name and "type" in e.actions and not e.value for e in obs.elements):
                    lines.append(f'"{name}" is empty now, and you had filled it with "{text[:80]}". If this is still the '
                                 "same record, fill it in again before saving.")
            edits = self.edits.note()
            if edits:
                lines.append(edits)
        known_only = bool(website_lines) and obs.platform == "android"
        history = "" if setup or private_screen(obs) or not self.history else "RECENT\n" + "\n".join(self.history)
        ctx = DecisionContext(self.goal, obs.platform, obs, [], [advice["hint"]] if advice["hint"] else [],
                              self.last, index, None if remaining is None else index + remaining, signin=signin if setup else "",
                              run_lines=lines, budget=("task, no fixed decision or time cap" if remaining is None else
                                                      f"{'setup' if setup else 'task'}, {remaining} decisions, {seconds}s"),
                              recent=history, known_only=known_only,
                              app_screens=self.learning.app_screens(obs) if known_only else "")
        extra = 0
        if advice["hint"] or website_lines:
            plain = replace(ctx, hints=[], app_screens="", run_lines=[line for line in lines if line not in website_lines])
            extra = len(message(ctx)) - len(message(plain))
        words = (advice["words"] + 1 if advice["hint"] else 0) + sum(len(line.split()) for line in website_lines)
        advice.update(memory=bool(extra), memory_chars=extra, memory_words=words if extra else 0,
                      memory_lines=len(website_lines))
        return ctx, advice

    def prepare(self, obs, setup, signin, index, remaining, seconds, planned=False):
        """Select one action or one model request. Never count an unsubmitted prompt as delivered.
        `planned`: the action was decided with an earlier one (ahead.py), so no request is made here."""
        ctx, audit = self.context(obs, setup, signin, index, remaining, seconds)
        if planned:
            self.guide.interrupt()
            self.execution.local = self.own = None
            audit.update(local=False, hint_available=bool(audit["hint"]), hint_candidate=audit["selected"],
                         local_available=False, plan_facts=0 if setup else len(self.guide.plan), hint="",
                         repeated=False, memory=False, chars=0, words=0, memory_words=0, memory_chars=0)
            return ctx, audit, None
        move = self.execution.propose(self, obs, audit, setup or private_screen(obs))
        own = None if move else self.own_tap(obs, setup)
        # Measure eligibility after screen/guard filtering but before local execution
        # supersedes the model request. A single fact may apply on many screens.
        audit.update(hint_available=bool(audit["hint"]), hint_candidate=audit["selected"],
                     local_available=bool(move and move.action.type != "wait"),
                     plan_facts=0 if setup else len(self.guide.plan))
        if move:
            self.guide.interrupt()
            audit.update(local=True, selected=move.fact["id"], evidence_ids=list(move.fact["evidence_ids"]),
                         reason=move.reason, hint="", repeated=False, memory=True,
                         chars=0, words=0, memory_words=0, memory_chars=0)
            return ctx, audit, move.action
        if own:
            # Not website memory: the tap was proved by this run itself.
            self.guide.interrupt()
            audit.update(local=True, local_available=True, selected="own-run", evidence_ids=[], reason=own.intent, hint="",
                         repeated=False, memory=False, chars=0, words=0, memory_words=0, memory_chars=0)
            return ctx, audit, own
        audit["local"] = False
        return ctx, audit, None

    def app_label(self, target):
        return self.learning.knows(target, self.goal)

    def own_tap(self, obs, setup):
        """An opening tap this run already proved on the record before (see learned.py), under the same guards as the
        website's local moves."""
        self.own = None
        if (setup or self.guide.variant != "adaptive" or self.execution.paused or self.recovering or self.suspended
                or self.url_changed or self.pending_on(obs) or area(obs) == "login" or private_screen(obs) or blocked(obs)
                or any(WRITE_FAILURE.search(m) for m in obs.messages)):
            return None
        found = self.learning.repeat(obs)
        if not found:
            return None
        item, reason = found
        action = Action("click", reason, element=item.id)
        try:
            validate_action(action, obs)
        except ValueError:
            self.learning.expected = None
            return None
        self.own = action
        return action

    def clear_pending(self):
        self.pending, self.pending_form, self.pending_result = "", None, None

    def pending_on(self, obs):
        """Protect an uncertain write where its draft still applies."""
        return bool(self.pending and (self.pending_form is None or self.pending_form == form_values(obs)
                                      or (area(obs) == self.pending and self.pending_result == screen_key(obs))))

    def write(self, obs, action):
        e = obs.element(action.element)
        current = area(obs)
        if not e or action.type != "click" or current not in FORM_AREAS:
            return False
        # A tooltip is independent visible evidence. An icon's literal label is never a fixed command.
        return any(re.fullmatch(r"(?:save|confirm|submit|record|update|save .+|update .+|add bill|" + current + ")", label, re.I)
                   for label in (e.name, e.tooltip))

    def bound(self, obs, labels):
        """The goal's record is visibly in the field: not focused for typing and no suggestion list open."""
        name = self.object.casefold()
        return (not any(e.role == "option" for e in obs.elements)
                and any(e.value and not e.focused and (e.value.casefold() == name if name else True) for e in labels))

    def refuse(self, obs, action):
        if self.edit_url and area(obs) == "bookmark-edit":
            current = bookmark_url(obs)
            target = obs.element(action.element)
            if current and target and action.type == "type" and target.value == current:
                if action.text != self.edit_url or current == self.edit_url:
                    return "Preserve the existing URL. Use the field beside Add for tags."
            if (self.url_changed or current and current != self.edit_url) and (
                    action.submit or action.type == "click" and target
                    and target.name.casefold() in ("save", "update", "confirm")):
                return "The URL changed. Restore it exactly or discard this edit before saving."
        # Block only one blind repeat of the same unconfirmed submission. A changed form or a second try proceeds.
        if (self.pending and not self.refused_once and self.write(obs, action)
                and form_values(obs) == self.pending_form):
            self.refused_once = True
            return "Inspect the previous write before submitting again."
        if action.type == "type" and self.entry_key(obs, action) and self.entries[self.entry_key(obs, action)] >= 3:
            return "Repeated entry in this field. Check the selected record and current form."
        return self.guard.refuse(obs, action)

    def observe(self, step, before, action, after, error, refused, performed, setup=False, redrawn=None):
        """Run the same feedback path for live decisions and fixed-screen diagnostics."""
        creation = area(before) == "create" or self.pending == "create"
        effect = self.update(before, action, after, error, refused, setup)
        if effect == "unchanged" and performed and action.type in ("click", "long_press") and redrawn and redrawn():
            effect, self.last = "redrawn", EFFECTS["redrawn"]
            self.history[-1] = self.history[-1].rpartition(" → ")[0] + " → redrawn"
        used = before.element(action.element)
        cleared = not setup and performed and not error and self.track_entries(before, action, after, used)
        self.tapped = used.name if used and action.type == "click" else ""
        self.guide.observe_record_menu(before, action, after, effect,
                                       performed and not error and not refused, setup)
        if not setup and creation and effect == "confirmed" and "create" in self.done:
            self.guide.prerequisites.record_creation(self, before)
        if not setup:
            own, self.own = self.own, None
            if own != action:
                own = self.learning.expected = None  # the tap was not made: there is nothing to check
            self.learning.observe(before, action, after, effect, performed, error, refused)
            self.execution.observe(before, action, after, effect, performed, error)
            if own:
                self.execution.last_check = "matched" if self.learning.repeated else "unconfirmed"
            if self.execution.last_check == "unconfirmed":
                self.last = "Expected change unconfirmed. Recheck the current record and screen before continuing."
        if not setup and (note := self.picker.observe(before, action, after, performed, error or refused)):
            self.last = (self.last + " " + note).strip()
        warning = self.guard.observe(step, before, action, after, effect, performed, self.pending_on(after))
        self.recovering = bool(warning)
        if warning:
            self.last = (self.last + " " + warning[1]).strip()
        if cleared:
            self.last = (self.last + f' The app has emptied "{cleared}".').strip()
        self.cleared = bool(cleared)
        return effect, warning

    def track_entries(self, before, action, after, used):
        """The name of a field this run had filled and the app has now emptied, or "".

        Choosing "Advanced" in wger's plan form emptied the plan's name; the agent saved without it and reported it as
        set (wgr-a, 2026-12-21). A button that takes the text over, such as Add or Save, is meant to empty its field."""
        if private_screen(before) or private_screen(after):
            return ""
        now = {e.name: e.value for e in after.elements if e.name and "type" in e.actions}
        name = used.name if used else ""
        if action.submit or action.type == "click" and COMMIT.match(name):
            self.entries.clear()  # what was typed belongs to the record just saved: the next one may need the same
            return self.forget_entries()
        if action.type == "back" or action.type == "click" and BACK.match(name):
            if action.type == "click":
                self.entries.clear()  # a form that was closed: its texts are typed again in the next one
            return self.forget_entries()
        if action.type == "type" and name and action.text and "<<" not in action.text and now.get(name):
            self.entered[name] = action.text
        for n in [n for n in self.emptied if now.get(n)]:
            del self.emptied[n]
        here = [n for n in self.entered if n in now]
        if here or action.type in ("scroll", "type", "select"):
            self.away = 0
        else:
            self.away += 1  # a menu or a chooser over the form; after three screens it is another form
            if self.away >= 3:
                self.forget_entries()
        lost = [n for n in here if not now[n]]
        if len(lost) == len(here) > 1:
            return self.forget_entries()  # all of them at once: a new, empty form
        for n in lost:
            self.emptied[n] = self.entered.pop(n)
        return ", ".join(lost)

    def forget_entries(self):
        self.entered, self.emptied, self.away = {}, {}, 0
        return ""

    def entry_key(self, obs, action):
        e = obs.element(action.element)
        if e and action.type == "type" and action.text and "<<" not in action.text:
            # A tag may legitimately be entered on many records. Use only other visible, non-secret
            # identity fields in this form. Do not serialize their values in the guide or audit.
            identity = tuple(hash(f.value) for f in obs.elements
                             if f.id != e.id and "type" in f.actions and f.value
                             and (f.name.casefold() in ("name", "title", "product", "url")
                                  or re.match(r"^https?://", f.value, re.I))
                             and not re.search(r"password|secret|token|key", f.name, re.I))
            return (area(obs), tuple(obs.headings), e.group, e.name, identity, self.selected, action.text, action.submit)

    def update(self, before, action, after, error="", refused=False, setup=False):
        old, new = area(before), area(after)
        e = before.element(action.element)
        live = signals(after)
        target = e.name if e else ""
        if setup or new == "login":
            self.guide.feedback("setup")
            self.history.clear()
            self.last = ""
            if new == "login":
                self.restart()
            return "setup"
        self.suspended = False
        if new == "bookmark-edit" and not self.edit_url and not re.search(
                r"\b(?:change|edit|replace|update)\b[^.]{0,50}\b(?:urls?|links?)\b", self.goal, re.I):
            self.edit_url = bookmark_url(after)
        elif new != "bookmark-edit":
            self.edit_url = ""
        if not self.edit_url or bookmark_url(after):
            self.url_changed = bool(self.edit_url and bookmark_url(after) != self.edit_url)
        if new in FORM_AREAS or new == "entries":
            self.visited.add(new)
        key = self.entry_key(before, action)
        if key and not refused and not error:
            self.entries[key] += 1
        writing = self.write(before, action)
        same_draft = self.pending_on(before)
        at_result = not writing and self.pending_result == screen_key(before)
        pending = self.pending if same_draft or at_result else ""
        prior_operation = pending or old
        effect = "changed" if screen_key(before) != screen_key(after) else "unchanged"
        if refused:
            effect = "refused"
        elif error:
            effect = "failed"
        elif re.fullmatch("undo|restart", target, re.I):
            self.restart()
            effect = "reconcile"
        elif (edit_effect := self.edits.observe(before, action, after)):
            effect = edit_effect
        elif (old in ("product-detail", "consume") and action.type == "click"
              and target.casefold() in ("mark as opened", "button open")
              and any(re.fullmatch(r"Mark(?:ed)? .+ as opened(?: Undo)?", s.strip(), re.I)
                      and s.strip() not in signals(before) for s in live.split("|"))):
            self.completed_areas.add("open")
            effect = "opened"
        elif old == "inventory" and any(
                (match := re.fullmatch(r"Stock amount of (.+?) is now (\d+(?:[.,]\d+)?) [\w -]+(?:\s*\([+-]?\d+\))?",
                                       line.strip(), re.I))
                and line.strip() not in signals(before)
                and (match[1].casefold() == self.object.casefold() if self.object else
                     all(w.removesuffix("s") in {g.removesuffix("s") for g in words(self.goal)} for w in words(match[1])))
                for line in live.split("|")):
            # A confirmed count applies to this product only. Other rows may still need work.
            if self.object:
                self.done.add(old)
            else:
                self.counts[match[1]] = match[2]
            self.clear_pending()
            self.parent = self.query = self.selected = ""
            effect = "confirmed"
        elif (old in ("purchase", "consume", "inventory", "create") and self.object and any(
                old in ("purchase", "consume") and re.search(rf"\b{'Added' if old == 'purchase' else 'Removed'} \d+(?:[.,]0+)? \w+ of "
                          rf"{re.escape(self.object)} (?:to|from) stock\b", msg, re.I)
                # A new success message naming the record, as an inventory count shows it ("... of Eggs is now 8").
                or old in ("inventory", "create") and re.search(
                    rf"\b{re.escape(self.object)}\b.*\b(?:is now|was (?:added|saved|updated))\b", msg, re.I)
                for msg in after.messages if msg not in before.messages)):
            self.done.add(old)
            self.clear_pending()
            self.parent = self.query = self.selected = ""
            effect = "confirmed"
        elif blocked(after) and (writing or (action.type == "click" and target.lower() == "ok")):
            if pending:
                self.clear_pending()
            effect = "blocked"
        elif action.type == "type" and e and (e.autocomplete or "product" in target.lower()):
            self.query, self.selected = action.text, ""
            effect = "queried"
        elif (action.type == "click" and target and e.role in ("option", "listitem", "clickable", "button", "link")
              and target.casefold().startswith((self.query or self.object).casefold())
              and any(f.value.casefold() == target.casefold() and "product" in f.name.lower() for f in after.elements)):
            # A typed prefix plus a tapped row that now fills the field is a selection.
            self.selected, self.query = target, ""
            effect = "selected"
        elif new == "create" and old in ("purchase", "consume"):
            self.parent = old
            effect = "nested"
        elif action.type == "select" and any(f.value == action.text for f in after.elements):
            effect = "selected"
        elif action.type == "click" and any(f.name == target and f.checked for f in after.elements):
            effect = "selected"
        else:
            operation = prior_operation
            bound = not self.object or bool(re.search(rf"\b{re.escape(self.object)}\b", live, re.I))
            notice = {"purchase": r"purchased|purchase (?:recorded|saved)|added to stock",
                      "consume": r"consumed|consumption (?:recorded|saved)|removed from stock",
                      "transfer": r"transfer{1,2}ed|transfer (?:recorded|saved)",
                      "create": r"product (?:created|saved)", "inventory": r"inventory (?:saved|recorded)|stock (?:corrected|updated)", "split": r"(?:bill|expense) (?:saved|created)"}
            change = stock_changed(before, after, self.object)
            # Historical fields ("Last purchased: Never") and search results aren't receipts.
            # Ignore page-wide descriptions. Require a submitted operation and a new status line.
            new_lines = [s.strip() for s in (*after.messages, *re.split(r"[|\n]", after.text))
                         if s.strip() and len(s.strip()) <= 160 and s.strip() not in signals(before)
                         and not re.search(r"\b(?:last|never|not|failed|previously)\b", s, re.I)]
            confirmed = (operation in notice and bound and (pending or writing) and (
                any(re.search(notice[operation], line, re.I) and (not self.object or
                    re.search(rf"\b{re.escape(self.object)}\b", line, re.I)) for line in new_lines) or change))
            if (operation == "create" and new == "products" and self.object and (pending or writing)
                    and any(re.match(rf"{re.escape(self.object)}\b", row, re.I) for row in after.groups)):
                confirmed = True
            if confirmed:
                self.done.add(operation)
                self.clear_pending()
                self.parent = self.query = self.selected = ""
                effect = "confirmed"
            elif (action.type == "click" and target.casefold() in ("cancel", "discard", "discard changes")
                  and same_draft and effect == "changed"):
                self.clear_pending()
                effect = "cancelled"
            elif writing and form_values(before) == form_values(after):
                # Still on the same form with the same inputs: the app did not accept the submission.
                effect = "no_effect"
            elif writing:
                self.pending, self.pending_form = old, form_values(before)
                self.pending_result, self.refused_once = screen_key(after), False
                effect = "unresolved"
            elif old == "create" and new == self.parent:
                self.parent = ""
                effect = "returned"
        if effect == "confirmed":
            if prior_operation in ("consume", "purchase", "transfer"):
                self.counts.clear()
            self.completed_areas.add(prior_operation)
            self.entries.clear()
        if (not error and not refused and action.type == "click"
                and re.fullmatch(r"(?:button )?open|mark as opened", target, re.I)):
            # An Open button alone could be navigation. Require a changed row for a named item.
            old_rows = set(before.groups) | {item.name for item in before.elements}
            rows = set(after.groups) | {item.name for item in after.elements}
            self.opened = any(re.search(r"\b[1-9]\d* opened\b", row, re.I)
                              and (name := re.split(r"\s+\d", row, 1)[0].strip())
                              and name.casefold() in self.goal.casefold() for row in rows - old_rows)
        if (not error and not refused and "add missing products" in target.casefold()
                and new == "shopping" and after.groups != before.groups):
            self.completed_areas.add("shopping")
        self.guide.feedback(effect)
        self.last = error or EFFECTS.get(effect, effect)
        self.history.append(f"{action.summary()[:66]} {target[:48]} → {effect}")
        return effect
