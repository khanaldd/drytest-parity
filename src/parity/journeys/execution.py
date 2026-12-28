"""Resolve a verified website decision against one fresh Android screen.

Only navigation, selection and draft input are eligible. The model retains
submissions, destructive actions, inspections, authentication and completion.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from urllib.parse import urlsplit

from ..models import Action
from ..policy import validate_action
from .bindings import choice_control, counts_done, in_goal, next_count, unique_control, unit_key
from .edits import next_setting, settings_done, subject
from .evidence import NARRATIVE, area, blocked, named_zero, signals, WRITE_FAILURE
from .guidance import bind_semantic_record, product_menu, required_here, route_target, tag_input, words
from .dependencies import Prerequisites
from .progress import TransactionProgress
from .recovery import screen_key
from .transfer import FormProgress, NativeReturns, heading


def unique(items):
    values = list(items)
    return values[0] if len(values) == 1 else None


def exact(obs, label, kind="click"):
    item = unique(e for e in obs.elements if e.name.strip().casefold() == label.casefold())
    if item and item.enabled and kind in item.actions and (kind == "type" or "type" not in item.actions):
        return item
    return None


def route_control(obs, label):
    """An operation's name alone cannot identify navigation on an unfamiliar screen."""
    labels = {e.name.strip().casefold() for e in obs.elements if e.enabled}
    parts = (*obs.headings, obs.title, obs.text.split("|", 1)[0])
    headings = {part.strip().casefold() for part in parts}
    commit = re.compile(r"^(?:cancel|discard|confirm|save|submit|apply|checkout|place order)(?:\s|$)")
    if (any("type" in e.actions or e.checked is not None for e in obs.elements)
            or any(commit.match(name) for name in labels)
            or any(re.search(r"\b(?:review|confirm|checkout)\b", title) for title in headings)):
        return None
    target = route_target({"remedy": label}, obs)
    if not target:
        return None
    stock_actions = {"consume", "purchase", "transfer", "inventory"}
    stock_hub = len(labels & stock_actions) >= 2 and any(
        re.match(r"^stock overview(?:\s|$)", name) for name in labels)
    name = target.name.strip().casefold()
    if (name.startswith(("drawer ", "button drawer "))
            or target.role in ("link", "tab", "menuitem")
            or headings & {"menu", "navigation", "main menu", "stock overview"} or stock_hub):
        return target
    return None


def identity(row):
    """Private Android identity to avoid reopening the same row. Never exported."""
    m = re.search(r"https?://[^\s]+", row)
    if not m:
        return None
    try:
        return hash(m[0]) if urlsplit(m[0]).hostname else None
    except ValueError:
        return None


@dataclass(frozen=True)
class Move:
    fact: dict
    reason: str
    action: Action
    scope: object = None
    follow: tuple = ()

    @property
    def key(self):
        return self.fact["id"], self.reason, self.scope


def click(fact, item, reason, scope=None, follow=()):
    if item and item.enabled and "click" in item.actions and "type" not in item.actions:
        return Move(fact, reason, Action("click", reason, element=item.id), scope, follow)


def fill(fact, item, value, reason, scope=None):
    if item and item.enabled and "type" in item.actions and not item.value and value:
        return Move(fact, reason, Action("type", reason, element=item.id, text=value), scope)


def picker_option(move, obs):
    """Recognize plain options and a product-bound stock sheet with quantity suffixes."""
    title, value = move.follow
    parts = [s.strip().casefold() for s in obs.text.split("|")]
    if parts[0] == title.casefold():
        return exact(obs, value)
    if (move.reason != "Open destination" or move.fact["operation"] != "consume"
            or parts[:2] != ["locations", f"where {move.fact['record']} has stock".casefold()]):
        return None
    rows = [(e, m) for e in obs.elements if (m := re.fullmatch(
        re.escape(value) + r"(?: Default location)? (\d+(?:[.,]\d+)?) ([\w-]+)", e.name, re.I))]
    if len(rows) != 1:
        return None
    row, match = rows[0]
    if (unit_key(match[2]) != unit_key(move.fact["unit"])
            or float(match[1].replace(",", ".")) < int(move.fact["value"])):
        return None
    return row if row.enabled and "click" in row.actions and "type" not in row.actions else None


def site_tag(goal, url):
    """Resolve an explicit, complete domain-to-tag rule. No substring or path matching."""
    directive = re.search(r"\b(?:every|all|each) untagged bookmarks? by site:\s*(.+?)(?:\.\s|[.]\Z|\Z)",
                          goal, re.I)
    if not directive or not re.fullmatch(r"https?://[^\s]+", url):
        return
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
    except ValueError:
        return
    if not host or parsed.username or not re.fullmatch(r"[\w.-]+", host):
        return
    rules = {}
    for clause in directive[1].split(","):
        match = re.fullmatch(r"""(?:and\s+)?['"]([\w-]+)['"] for (?:([\w.-]+\.[a-z]+) links|all others)""",
                             clause.strip(), re.I)
        if not match:
            return
        key = (match[2] or "").casefold()
        if key in rules:
            return
        rules[key] = match[1]
    if len(rules) < 2 or "" not in rules:
        return
    if host in rules:
        return rules[host]
    if not any(host.endswith("." + domain) for domain in rules if domain):
        return rules[""]


def date_controls(obs):
    """A draft picker has its own checkbox and acceptance button, distinct from posting stock."""
    if obs.text.strip().casefold() != "due date" or blocked(obs):
        return
    label = exact(obs, "Never overdue")
    toggle = unique(e for e in obs.elements if e.role == "checkbox")
    accept = unique(e for e in obs.elements if e.name.casefold() in ("save", "ok"))
    if (label and toggle and toggle.enabled and "click" in toggle.actions
            and toggle.name.casefold() == "checkbox never expires" and toggle.checked is not None
            and accept and accept.role == "button" and exact(obs, accept.name)):
        return toggle, accept


def date_scope(obs):
    product = exact(obs, "Product", "type")
    amount = unique(e for e in obs.elements if "type" in e.actions and e.name.casefold().startswith("amount in "))
    if product and product.value and amount and amount.value:
        return product.value.casefold(), amount.name.casefold(), amount.value


OPENERS = ("Open record tag editor", "Open record list chooser")


def opener(fact, goal):
    """The reason to use when a website function only opens an editor or a chooser for the goal's record, else None.

    Archive, mark as read, favourite and other commands may write at once: they stay with the model. So does a record
    whose goal sentence also asks for another edit, because the agent must decide which edit comes first."""
    if not fact["id"].startswith("semantic-record:"):
        return None
    if fact["operation"] == "tag-editor":
        reason = OPENERS[0]
    elif fact["operation"] == "record-function" and re.fullmatch(
            r"add to (?:read list|collection|playlist)", " ".join(words(fact["remedy"]))):
        reason = OPENERS[1]
    else:
        return None
    record = f" {fact['record']} "
    named = [s for s in re.split(r"(?<=[.;!?])\s+", goal) if record in f" {' '.join(words(s))} "]
    if not named or any(re.search(r"\b(?:rename|change|edit|replace|update|delete|remove|clear|move|untag)\b", s, re.I)
                        for s in named):
        return None
    return reason


def matches_effect(move, before, after):
    """Require an observable result specific to the proposed change, never just a new screen hash."""
    item = before.element(move.action.element)
    if not item or area(after) == "login" or any(WRITE_FAILURE.search(m) for m in after.messages):
        return False
    title = after.text.split("|", 1)[0].strip().casefold()
    new = area(after)
    if move.action.type in ("type", "select"):
        # Control numbers can change while typing. Match the field by label
        # and group, or the specific input adjacent to Add in a tag editor.
        if move.reason == "Enter shared tag":
            add = exact(after, "Add")
            position = after.elements.index(add) if add else 0
            urls = [identity(e.value) for e in after.elements if "type" in e.actions and identity(e.value)]
            return (new == "bookmark-edit" and urls == [move.scope] and position > 0
                    and "type" in after.elements[position-1].actions
                    and after.elements[position-1].value == move.action.text)
        field = unique(e for e in after.elements if e.name == item.name and e.group == item.group
                       and move.action.type in e.actions)
        return bool(new == area(before) and field and field.value == move.action.text)
    if move.follow:
        return picker_option(move, after) is not None
    if move.reason == "Return to verified list":
        return heading(after) == move.scope[1] and not blocked(after)
    if move.reason == "Open website area":
        expected = move.fact["operation"]
        return new == expected or (expected == "create" and new == "products")
    if move.reason == "Open product list":
        return new == "products"
    if move.reason == "Return to product draft":
        name = exact(after, "Name", "type")
        return bool(new == "create" and name and name.value == move.fact["record"])
    if move.reason == "Open draft section":
        return new == "create" and title == move.fact["remedy"].removesuffix(" stock").casefold()
    if move.reason == "Choose verified option":
        field = move.fact["remedy"]
        value = move.fact["value"]
        if move.fact["id"].startswith("submission:"):
            field = "To location" if move.fact["operation"] == "transfer" else "Location"
            value = move.fact["location"]
        return new == move.fact["operation"] and any(
            e.name.casefold() == f"{field} {value}".casefold()
            or e.name == field and e.value == value for e in after.elements)
    if move.reason == "Select exact search result":
        product = exact(after, "Product", "type")
        return bool(new == move.fact["operation"] and product and not product.focused
                    and product.value.casefold() == item.name.casefold()
                    and not any(e.role == "option" for e in after.elements))
    if move.reason == "Choose demonstrated expiry":
        controls = date_controls(after)
        return bool(controls and controls[0].checked is True)
    if move.reason == "Apply expiry to draft":
        return (new == move.fact["operation"] and date_scope(after) == move.scope
                and bool(exact(after, "Due date Never overdue")))
    if move.reason == "Open required date choice":
        return title == "due date" and bool(exact(after, "Save") or exact(after, "OK"))
    if move.reason == "Find matching filter":
        return bool(exact(after, "All") and exact(after, "Read Later") and exact(after, "Untagged"))
    if move.reason == "Filter eligible bookmarks":
        return new == "bookmarks" and title == item.name.casefold() + " bookmarks"
    if move.reason == "Open next eligible row":
        return new == "bookmark-detail" and bool(exact(after, "Edit bookmark"))
    if move.reason == OPENERS[0]:
        fields = [e for e in after.elements if e.enabled and "type" in e.actions]
        return bool(not blocked(after) and fields and re.search(
            r"\btags?\b", " ".join([after.text, *after.headings, *(e.name for e in fields)]), re.I))
    if move.reason == OPENERS[1]:
        label = " ".join(words(move.fact["remedy"]))
        return not blocked(after) and label in {" ".join(words(s)) for s in (*after.headings, *after.text.split("|"))}
    if move.reason == "Open tag editor":
        return new == "bookmark-edit" and [identity(e.value) for e in after.elements
                    if "type" in e.actions and identity(e.value)] == [move.scope]
    if move.reason == "Add tag to draft":
        field = before.elements[before.elements.index(item) - 1]
        return (new == "bookmark-edit" and bool(tag_input(after)) and bool(field.value)
                and any(e.name == field.value for e in after.elements))
    if move.reason in ("Open differing record", "Open next settings record"):
        return new == "product-detail" and subject(after).casefold() == move.fact["record"].casefold()
    if move.reason == "Open count form":
        return new == "inventory"
    if move.reason == "Return to shopping navigation":
        return new == "overview" and any(e.name.startswith("Shopping list") for e in after.elements)
    if move.reason == "Open shopping list":
        return new == "shopping"
    if move.reason in ("Find list purchase options", "Find demonstrated bulk command"):
        target = "Purchase all items" if move.reason == "Find list purchase options" else "Add missing products"
        return bool(exact(after, target))
    if move.reason == "Return from completed form":
        return new == "overview" and len(move.scope & {e.name for e in after.elements if e.enabled}) >= 3
    if move.reason == "Open verified inspection":
        return new == "entries" or title == item.name.casefold()
    return False


class WebsiteExecutor:
    def __init__(self, goal, plan, variant):
        self.goal = goal
        self.plan = [f for f in plan if variant == "adaptive" and f.get("evidence_ids") and f["id"] not in NARRATIVE
                     and all(re.fullmatch(r"W[1-9]\d*", ref) for ref in f["evidence_ids"])]
        self.forms = FormProgress(goal, self.plan)
        self.returns = NativeReturns(goal)
        self.prefill = self.return_from = self.confirmed_blank = None
        self.used = set()
        self.failed = set()
        self.failures = Counter()
        self.local = self.pick = None
        self.paused = False
        self.last_check = ""
        self.open_rows = set()
        self.active_row = None
        self.archive_tag = next((f["remedy"] for f in self.plan if f["id"] == "archive-tag"), "")
        self.archive_row = self.review_after_edit = None
        self.transactions = TransactionProgress(self.plan)
        self.prerequisites = Prerequisites(self.plan)
        self.opened_stock = self.entry_added = False
        self.count_sheet = self.count_origin = None
        self.last_tag = None
        self.openers = {}  # this screen's record editors and choosers: control id -> the move's key

    def propose(self, state, obs, advice, setup=False):
        self.local = None
        self.openers = {}
        if not setup and obs.platform == "android" and not blocked(obs):
            for fact in self.plan:
                if reason := opener(fact, self.goal):
                    item, _ = bind_semantic_record(fact, obs, state.guide.record_menu, self.goal)
                    if item:
                        self.openers[item.id] = fact["id"], reason, None
        if (not self.plan or setup or obs.platform != "android" or self.paused or state.recovering
                or state.pending_on(obs) or state.suspended or state.url_changed or area(obs) == "login"
                or any(e.invalid for e in obs.elements)
                or any(WRITE_FAILURE.search(m) for m in obs.messages)):
            return None
        # A product search in an explicitly active instant-write mode is not a draft.
        if re.search(r"\bquick mode (?:is )?(?:active|on|enabled)\b", signals(obs), re.I):
            return None
        back = self.returns.resolve(obs, advice)
        if back and not blocked(obs):
            fact, item, scope = back
            move = click(fact, item, "Return to verified list", scope)
        else:
            move = self._resolve(state, obs, advice)
        # A reusable, goal-bound form can fill the gap between individual domain facts.
        if not move and not blocked(obs) and not self.pick:
            if proposed := self.forms.resolve(obs):
                fact, reason, control, field, value = proposed
                scope = field["key"] if field else None
                if value:
                    move = Move(fact, reason, Action(field["kind"], reason, element=control.id, text=value), scope)
                else:
                    move = click(fact, control, reason, scope)
        if (not move or self.prerequisites.blocks(state, obs, move.fact)
                or move.key in self.used or self.failures[move.key] >= 2
                or (move.key, screen_key(obs)) in self.failed):
            return None
        try:
            validate_action(move.action, obs)
        except ValueError:
            return None
        self.local = move
        return move

    def observe(self, before, action, after, effect, performed, error):
        self.last_check = ""
        if not self.plan:
            return
        old, new = area(before), area(after)
        item = before.element(action.element)
        if action.type == "click" and performed and not error and action.element in self.openers:
            self.used.add(self.openers[action.element])  # opened once, by whoever: a later visit is the model's decision
        self.transactions.observe(before, action, after, error, performed)
        self.review_after_edit = None
        move, self.local = self.local, None
        origin, self.count_origin = self.count_origin, None
        self.prefill = self.confirmed_blank = None
        if (performed and not error and old != new and item and action.type == "click"
                and old == "overview" and new and item.name.casefold() == new
                and not any("type" in e.actions for e in before.elements)):
            self.return_from = new, frozenset(e.name for e in before.elements if e.enabled and e.name)
        elif new == "overview":
            self.return_from = None
        if (effect == "confirmed" and performed and not error and not blocked(after)
                and any("type" in e.actions for e in after.elements)
                and all(not e.value for e in after.elements if "type" in e.actions)):
            self.confirmed_blank = screen_key(after)
        self.pick = self.count_sheet = self.last_tag = None
        self.paused = (bool(error) or not performed or effect in
                       ("blocked", "failed", "refused", "unresolved", "unchanged", "no_effect"))
        if move:
            if move.action.type == "wait" and action.type == "wait" and not error:
                # A loading wait still counts. Resume navigation only if the list actually arrived.
                self.used.add(move.key)
                self.paused = not (new == "bookmarks" and any(identity(e.name) for e in after.elements))
                self.last_check = "unconfirmed" if self.paused else "matched"
                return
            before_key, after_key = screen_key(before), screen_key(after)
            matched = (self.forms.check(move, after) if move.fact["id"].startswith("sequence:")
                       else matches_effect(move, before, after))
            if self.paused or move.action.to_dict() != action.to_dict() or before_key == after_key or not matched:
                # One failed control must not disable the same fact for other records or controls.
                self.failed.add((move.key, before_key))
                self.failures[move.key] += 1
                self.paused = True
                self.last_check = "unconfirmed"
            else:
                self.last_check = "matched"
                self.used.add(move.key)
                if move.reason == "Select exact search result":
                    # The app, not a prior user edit, just supplied a numeric default.
                    # Its lifetime ends at the next decision or any screen change.
                    prev = [e for e in before.elements if "type" in e.actions and e.name.lower().startswith("amount")]
                    current = unique(e for e in after.elements if "type" in e.actions and e.name.lower().startswith("amount in "))
                    if (len(prev) == 1 and not prev[0].value and current and not current.focused
                            and current.value in ("0", "1") and not blocked(after)):
                        self.prefill = move.fact["id"], current.value, after_key
                elif (move.reason == "Choose verified option" and move.fact["operation"] == "consume"
                      and move.scope in ("0", "1") and not blocked(after)):
                    # Carry the proof only through this exact picker, with the same amount, unit and record.
                    product = exact(after, "Product", "type")
                    current = unique(e for e in after.elements if "type" in e.actions and e.name.lower().startswith("amount in "))
                    if (product and product.value.casefold() == move.fact["record"].casefold()
                            and current and not current.focused and current.value == move.scope
                            and unit_key(current.name[10:]) == unit_key(move.fact["unit"])):
                        self.prefill = move.fact["id"], current.value, after_key
                if move.reason == "Open differing record":
                    self.count_origin = move.fact["id"], item.name.split()[-2], after_key
                elif (move.reason == "Open count form" and origin
                      and origin[0] == move.fact["id"] and origin[2] == before_key):
                    self.count_origin = origin[0], origin[1], after_key
                if move.follow or move.reason in ("Open required date choice", "Choose demonstrated expiry"):
                    self.pick = (move, after_key)
        self.forms.observe(move, before, after, action, not self.paused, effect)
        self.returns.observe(before, action, after, move.fact if move else None,
                             self.active_row or subject(before), not self.paused)
        if self.paused or not item:
            return
        if action.type == "click":
            if (old == new == "shopping" and "save" in (item.name.casefold(), item.tooltip.casefold())
                    and any("type" in e.actions for e in before.elements)
                    and not any("type" in e.actions for e in after.elements) and not blocked(after)):
                self.entry_added = True
            if item.name.casefold().startswith("stock overview ") and new == "overview":
                self.opened_stock = True
            if new == "product-detail" and old == "overview":
                self.count_sheet = subject(after)
            if old == "bookmarks" and new == "bookmark-detail":
                expected = "untagged bookmarks" if any(f["id"] == "empty-tags" for f in self.plan) else "read later bookmarks"
                matches = before.text.split("|")[0].strip().casefold() == expected
                self.active_row = identity(item.name) if matches else None
                self.archive_row = None
                if self.active_row:
                    self.open_rows.add(self.active_row)
                    # Only adjacent chips on the tapped list row count. The editor also shows
                    # suggestions for unrelated tags, and details can contain external page text.
                    if self.archive_tag:
                        for chip in before.elements[before.elements.index(item) + 1:]:
                            if (not chip.name or identity(chip.name) or chip.role != "clickable"
                                    or chip.group != item.group or not chip.enabled):
                                break
                            if chip.name.casefold() == self.archive_tag.casefold():
                                self.archive_row = self.active_row
                                break
            elif (new == "bookmark-detail" and old == "bookmark-edit" and self.active_row
                  and self.archive_row == self.active_row and item.name.strip().casefold() in ("", "save")):
                urls = [identity(e.value) for e in before.elements if "type" in e.actions and identity(e.value)]
                if urls == [self.active_row]:
                    self.review_after_edit = self.active_row
            elif new not in ("bookmark-detail", "bookmark-edit"):
                self.active_row = self.archive_row = None
        if old == new == "bookmark-edit" and action.type == "type" and self.active_row:
            field = tag_input(before)
            if field and field.id == action.element and in_goal(action.text, self.goal):
                self.last_tag = action.text

    def next_hint(self, state, obs):
        """Use readback to avoid reopening an editor or inspecting an empty selection."""
        if not self.plan or self.paused or state.recovering or obs.platform != "android" or blocked(obs):
            return
        if review := self.forms.review(obs):
            fact, control = review
            return fact, "review_draft", (f"Recorded fields matched. Check any other required edits, then use "
                                          f"[{control.id}] to save if ready.")
        op = area(obs)
        if (not self.confirmed_blank or self.confirmed_blank != screen_key(obs) or op not in state.done
                or state.query or state.selected or not exact(obs, "Back")
                or not re.search(r"\b(check|verify|confirm|review|inspect|show|view)\b", self.goal, re.I)):
            return
        fact = unique(f for f in self.plan if f["id"].startswith("submission:") and f["operation"] == op)
        if fact and fact.get("record"):
            return fact, "empty_after_save", ("Save confirmed. The form reset and no record is selected. "
                                              "Use navigation for the remaining work or checks.")

    def _resolve(self, state, obs, advice):
        op = area(obs)
        if self.pick:
            move, signature = self.pick
            if screen_key(obs) != signature:
                return
            if move.reason in ("Open required date choice", "Choose demonstrated expiry"):
                # Carry only the immediately preceding, verified parent binding through the modal.
                # The final form's submission stays with the model.
                controls = date_controls(obs)
                proofs = [f for f in self.plan if f["id"].startswith("submission:")
                          and f["operation"] == move.fact["operation"]]
                if (not controls or not move.scope or move.fact.get("remedy") != "Never overdue"
                        or (proofs and not any(f["record"].casefold() == move.scope[0]
                                               and f["value"] == move.scope[2]
                                               and unit_key(f["unit"]) == unit_key(move.scope[1][10:])
                                               and f["evidence_ids"][-1] in move.fact["evidence_ids"]
                                               for f in proofs))
                        or re.search(r"\b(?:expir\w*|best before|due date|use by|shelf life)\b", self.goal, re.I)):
                    return
                toggle, accept = controls
                if toggle.checked is False and move.reason == "Open required date choice":
                    return click(move.fact, toggle, "Choose demonstrated expiry", move.scope)
                if toggle.checked is True:
                    return click(move.fact, accept, "Apply expiry to draft", move.scope)
                return
            option = picker_option(move, obs)
            if option and option.role not in ("checkbox", "switch") and not option.selected:
                return click(move.fact, option, "Choose verified option", move.scope)
            return
        selected = next((f for f in self.plan if f["id"] == advice.get("selected")), None)
        if (selected and advice.get("reason") == "empty_after_save" and self.return_from
                and self.return_from[0] == op and len(self.return_from[1]) >= 3
                and self.confirmed_blank == screen_key(obs) and op in state.done):
            return click(selected, exact(obs, "Back"), "Return from completed form", self.return_from[1])
        if selected and selected["id"] == "product-choices" and product_menu(obs) and not blocked(obs):
            products = unique(e for e in obs.elements if re.fullmatch(r"Products(?:\s+\d+)?", e.name, re.I))
            return click(selected, products, "Open product list")
        if selected and selected["id"].startswith("record-choice:"):
            control = choice_control(selected, obs)
            if control and control.options and "select" in control.actions and selected["value"] in control.options:
                return Move(selected, "Select draft option",
                            Action("select", "Select draft option", element=control.id, text=selected["value"]))
            # An unfamiliar toggle might write immediately. Keep it with the model.
            return
        if (op == "create" and not state.edits.active and "create" not in state.done
                and "create" not in state.completed_areas):
            return self._draft(obs)
        if op in ("purchase", "inventory", "transfer", "consume") and op not in state.done:
            if (op == "consume" and "transfer" not in state.completed_areas
                    and any(f["id"] == "use-destination" for f in self.plan)):
                return
            product = exact(obs, "Product", "type")
            if (product and selected and selected["id"].endswith(":due-date") and not blocked(obs)
                    and selected["operation"] == op and state.bound(obs, [product]) and not state.query
                    and in_goal(product.value, self.goal) and required_here(selected, obs, signals(obs).casefold())):
                return click(selected, exact(obs, "Due date None selected"), "Open required date choice",
                             date_scope(obs))
            # While searching, some clients mark the typed name invalid until the exact suggestion is tapped.
            # The only other repair allowed here is filling an empty required field.
            move = self._transaction(obs, op, state)
            if move and blocked(obs):
                if move.reason == "Select exact search result" and "invalid product" in obs.text.casefold():
                    return move
                if move.reason == "Fill verified quantity" and "required" in obs.text.casefold():
                    return move
                return
            return move
        if blocked(obs):
            return
        tags = next((f for f in self.plan if f["id"] == "empty-tags"), None)
        if tags is None:
            tags = next((f for f in self.plan if f["id"] in ("tag-before-read", "separate-edits")), None)
        if tags:
            return self._bookmarks(tags, obs, op)
        if selected and selected["id"].startswith("route:") and op in ("overview", "products", "other"):
            label = selected["remedy"].casefold()
            if label in ("purchase", "consume", "transfer", "inventory", "products"):
                return click(selected, route_control(obs, label), "Open website area")
        if op == "overview":
            count, index = next_count(self.plan, obs)
            if count:
                return click(count, obs.element(index), "Open differing record")
            edit, index = next_setting(self.plan, state.edits, obs)
            if edit and counts_done(self.plan, obs):
                return click(edit, obs.element(index), "Open next settings record")
        if op == "product-detail" and self.count_sheet and self.count_sheet == subject(obs):
            fact = unique(f for f in self.plan if f["id"].startswith("submission:") and f["operation"] == "inventory"
                          and f["record"].casefold() == self.count_sheet.casefold()
                          and (f["id"], "Open differing record", None) in self.used)
            if fact:
                return click(fact, exact(obs, "Inventory"), "Open count form")
        if (selected and selected["id"] in ("list:purchase", "list:entries") and self.entry_added
                and op == "shopping" and not unique_control(obs, "Purchase all items")):
            return click(selected, exact(obs, "More options"), "Find list purchase options")
        shopping = next((f for f in self.plan if f["id"] == "list-shortcut"), None)
        if shopping and "shopping" not in state.completed_areas and settings_done(self.plan, state.edits):
            if (op == "overview" and self.opened_stock and counts_done(self.plan, obs)
                    and selected == shopping and any(f["id"].startswith("submission:") for f in self.plan)):
                return click(shopping, exact(obs, "Back"), "Return to shopping navigation")
            if (op == "overview" and (shopping["id"], "Return to shopping navigation", None) in self.used):
                item = unique(e for e in obs.elements if re.match(r"^Shopping list(?: \d+ items?\b|$)", e.name, re.I))
                return click(shopping, item, "Open shopping list")
            if op == "shopping" and not any("type" in e.actions for e in obs.elements):
                return click(shopping, exact(obs, "More options"), "Find demonstrated bulk command")
        if selected and selected["id"] == "inspect-entries" and op in ("overview", "product-detail"):
            return click(selected, exact(obs, "Stock entries"), "Open verified inspection")
        if selected and selected["id"] == "inspect:opened":
            return click(selected, exact(obs, selected["remedy"]), "Open verified inspection")
        if selected and advice.get("reason") == "semantic_record" and (reason := opener(selected, self.goal)):
            # The hint already names one matching control on this record. Open it only as the website's first function
            # on the record, and never over a form that may hold a draft.
            order = state.guide.same_record_functions(selected)
            item, _ = bind_semantic_record(selected, obs, state.guide.record_menu, self.goal)
            if order and order[0]["id"] == selected["id"] and not any("type" in e.actions for e in obs.elements):
                return click(selected, item, reason)

    def _draft(self, obs):
        facts = [f for f in self.plan if f["id"].startswith("draft:")]
        name = unique(f for f in facts if f["remedy"] == "Name")
        if not name or any(f["record"] != name["record"] for f in facts):
            return
        current = exact(obs, "Name", "type")
        if current:
            if not current.value:
                return fill(name, current, name["record"], "Enter verified name")
            if current.value != name["record"]:
                return
            for f in facts:
                if f["remedy"] not in ("Default location", "Quantity unit stock"):
                    continue
                label = f["remedy"].removesuffix(" stock")
                group = unique(e for e in obs.elements if e.name.startswith(label + " ") and "," in e.name)
                if (f["id"], "Open draft section", None) not in self.used:
                    return click(f, group, "Open draft section")
        elif self.pick is None:
            for f in facts:
                if (f["id"], "Open draft section", None) not in self.used:
                    continue
                field = f["remedy"]
                if field not in ("Default location", "Quantity unit stock"):
                    continue
                if obs.text.split("|")[0].strip().casefold() != field.removesuffix(" stock").casefold():
                    continue
                # Return only after our own selection was read back and a second demonstrated
                # section remains. Back in the main form would discard the product.
                if ((f["id"], "Choose verified option", None) in self.used
                        and exact(obs, field + " " + f["value"])
                        and any(other["remedy"] in ("Default location", "Quantity unit stock")
                                and (other["id"], "Open draft section", None) not in self.used for other in facts)):
                    return click(f, exact(obs, "Back"), "Return to product draft")
                target = exact(obs, field + " None selected")
                if target:
                    title = "Locations" if field == "Default location" else "Quantity units"
                    return click(f, target, "Open draft choice", follow=(title, f["value"]))

    def _transaction(self, obs, op, state):
        facts = [f for f in self.plan if f["operation"] == op and f["id"].startswith("submission:")]
        product = exact(obs, "Product", "type")
        if not product or not facts:
            return
        if not product.value:
            fact = unique(facts)
            if (fact and not state.query and op not in state.completed_areas
                    and (op != "inventory" or "create" in state.completed_areas
                         and any(f["id"].startswith("draft:") and f["remedy"] == "Name"
                                 and f["record"] == fact["record"] for f in self.plan))):
                return fill(fact, product, fact["record"], "Search verified record")
            return
        fact = unique(f for f in facts if f["record"].casefold() == product.value.casefold())
        if not fact:
            return
        options = [e for e in obs.elements if e.role == "option"]
        if options:
            if state.query and product.value.casefold() == state.query.casefold():
                return click(fact, unique(e for e in options if e.name.casefold() == product.value.casefold()),
                             "Select exact search result")
            return
        if product.focused or state.query:
            return
        amount = unique(e for e in obs.elements if "type" in e.actions and e.name.lower().startswith("amount in "))
        if not amount or not amount.enabled or unit_key(amount.name[10:]) != unit_key(fact["unit"]):
            return
        if op == "consume" and fact["location"]:
            # The picker establishes which stock and amount are actually available.
            # Do not type a quantity against another location, even for a fresh default.
            source = unique(e for e in obs.elements if e.name.casefold().startswith("location "))
            if not source:
                return
            if source.name.casefold() != "location " + fact["location"].casefold():
                fresh = self.prefill == (fact["id"], amount.value, screen_key(obs))
                if amount.focused or amount.value not in ("", fact["value"]) and not fresh:
                    return
                return click(fact, source, "Open destination", scope=amount.value if fresh else None,
                             follow=("Location", fact["location"]))
        if not amount.value:
            return fill(fact, amount, fact["value"], "Fill verified quantity")
        if amount.value != fact["value"]:
            if (not amount.focused and self.prefill == (fact["id"], amount.value, screen_key(obs))
                    and fact["value"].isdecimal() and not blocked(obs)):
                reason = "Replace fresh default from selection"
                return Move(fact, reason, Action("type", reason, element=amount.id, text=fact["value"]))
            if (op == "inventory" and self.count_origin == (fact["id"], amount.value, screen_key(obs))
                    and amount.value.isdecimal() and not amount.focused and not blocked(obs)
                    and (in_goal(fact["value"], self.goal) or fact["value"] == "0" and named_zero(fact["record"], self.goal))):
                reason = "Set confirmed inventory count"
                return Move(fact, reason, Action("type", reason, element=amount.id, text=fact["value"]))
            return  # Unproven defaults or edited drafts always stay with the model.
        if fact["location"]:
            label = "To location" if op == "transfer" else "Location"
            field = unique(e for e in obs.elements if e.name.casefold().startswith(label.casefold() + " "))
            if field and field.name.casefold() != (label + " " + fact["location"]).casefold():
                return click(fact, field, "Open destination", follow=(label, fact["location"]))

    def _bookmarks(self, fact, obs, op):
        untagged = fact["id"] == "empty-tags"
        if not untagged and not re.search(r"\b(?:every|all|each)\s+unread\s+bookmarks?\b", self.goal, re.I):
            return
        label = "Untagged" if untagged else "Read Later"
        title = obs.text.split("|", 1)[0].strip().casefold()
        if op == "bookmarks" and title == "all bookmarks":
            if any(identity(e.name) for e in obs.elements):
                return click(fact, exact(obs, "Menu"), "Find matching filter")
            if ("0+ items" in obs.text.casefold() and exact(obs, "Sync bookmarks")
                    and exact(obs, "Menu") and not any("type" in e.actions for e in obs.elements)):
                return Move(fact, "Wait for bookmark rows", Action("wait", "Wait for bookmark rows"))
        if (op in ("other", "bookmarks") and not title.endswith("bookmarks")
                and exact(obs, "All") and exact(obs, "Untagged") and exact(obs, "Read Later")):
            return click(fact, exact(obs, label), "Filter eligible bookmarks")
        if op == "bookmarks" and title == label.casefold() + " bookmarks" and self.open_rows:
            # Reuse a row pattern only after the APK proved it opens a detail, not an external page.
            for item in obs.elements:
                key = identity(item.name)
                if key and key not in self.open_rows and item.role == "clickable":
                    return click(fact, item, "Open next eligible row", key)
        if op == "bookmark-detail" and self.active_row:
            return click(fact, exact(obs, "Edit bookmark"), "Open tag editor", self.active_row)
        if op != "bookmark-edit" or not self.active_row:
            return
        urls = [e.value for e in obs.elements if "type" in e.actions and identity(e.value)]
        if len(urls) != 1 or identity(urls[0]) != self.active_row:
            return
        add = unique_control(obs, "Add")
        if not add:
            return
        index = obs.elements.index(add)
        if not index:
            return
        editor = obs.elements[index - 1]
        if self.last_tag and editor.focused and editor.value == self.last_tag and "type" in editor.actions:
            return click(fact, add, "Add tag to draft", self.active_row)
        if untagged and tag_input(obs) and (fact["id"], "Add tag to draft", self.active_row) not in self.used:
            tag = site_tag(self.goal, urls[0])
            proof = unique(f for f in self.plan if f["id"].startswith("tag-value:") and f.get("value") == tag)
            if proof and tag and not any(e.name.casefold() == tag.casefold() for e in obs.elements):
                return fill(proof, tag_input(obs), tag, "Enter shared tag", self.active_row)
        if not untagged and tag_input(obs) and any(e.role == "checkbox" and e.checked for e in obs.elements):
            tag = fact.get("value")
            if not tag:
                return
            quoted = r"""['"]""" + re.escape(tag) + r"""['"]"""
            scope = (r"\badd (?:the )?tag " + quoted + r" to (?:each|all)\b"
                     + r"|\btag (?:each|every|all) unread bookmarks? with " + quoted)
            if re.search(scope, self.goal, re.I) and not re.search(rf"\b{re.escape(tag)}\b", obs.text, re.I):
                return fill(fact, tag_input(obs), tag, "Enter shared tag", self.active_row)
