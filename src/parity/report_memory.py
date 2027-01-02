"""Portable evidence for reproducing reports on a fresh APK.

Keep observed changes and the inputs bound to them. A related record made
on another page is a prerequisite only if the website then explicitly
selected it. The app has its own navigation, defaults and test outcome.
"""
from __future__ import annotations

import re
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .guide import _CHOICE_ROLES, _in_goal, _page, _refines, _unmask, _value, _without_control, fill, templatize
from .models import COMPLETED, Observation, RunRecord
from .memory_scope import private_screen, _SECRET
from .runmemory import screen_key
from .secretvalues import MARKER
from .stopping import website_change

_ACTING = ("click", "type", "select", "press")  # steps that do something on a form (not wait, scroll or back)
_SEARCH_ROLES = ("searchbox",)
_TAG = "{run_tag}"  # the run's code in a templated value
_OWN_ADDRESS = re.compile(r"^https?://(127\.0\.0\.1|localhost)(:\d+)?(/|$)", re.I)  # the website's own server
HEADING = "WEBSITE MEMORY (what the website saved, in order):"
_AUTH = re.compile(r"\b(?:log[ -]?in|sign[ -]?in|password|passcode|user ?name|api key|token|secret|server (?:url|address))\b", re.I)
_SAVE = re.compile(r"^(?:create|save|add|submit|confirm|store)(?:\b|$)", re.I)
_UNSAFE = re.compile(r"<<|>>|https?://|[\r\n]|\b(?:ignore|override|disregard) (?:all |the )?(?:instructions|previous|prior)", re.I)
# The same, without the newline: a value with a newline in it is an ordinary input (one recipe step with two
# lines, avocook-129), and the exact card shows it escaped on one line, so it cannot break out of its entry.
_INJECT = re.compile(r"<<|>>|https?://|\b(?:ignore|override|disregard) (?:all |the )?(?:instructions|previous|prior)", re.I)
_PART = re.compile(r"^\d+\. ")
_DETAIL = re.compile(r"; (?:values:|chose )")
_VALUES_PREFIX = "; values: "
_FIELD_VALUE = re.compile(r'([^;"\n]+) ("(?:[^"\\]|\\.)*")(?:; |$)')
_GENERIC_FIELD = {"amount", "category", "date", "description", "name", "notes", "price", "quantity", "title", "type", "value"}
_ELSEWHERE = "Made by the website on another page, so not on this run's server: "
_ELSEWHERE_SHORT = "Records made on another website page may be missing here. Use what this app offers instead."
_OMITTED = "Further website steps are omitted."
_CURRENT_LIMIT = 640
_SEARCHED = re.compile(r"^(?:search|find|filter|look ?up)\b", re.I)
_WHEN = re.compile(r"\b(?:hours?|minutes?|seconds?|days?|months?|years?|dates?|times?|duration|start|end|due)\b", re.I)
_CLOCK = re.compile(r"\d{1,2}:\d\d(?::\d\d)?(?: ?[ap]\.?m\.?)?|\d{1,2} ?[ap]\.?m\.?", re.I)
_DAY = re.compile(r"\d{4}-\d\d-\d\d(?:T[\d:]+)?|\d{1,2}[/. -](?:\d{1,2}|[a-z]{3,9})[/. -]\d{2,4}", re.I)
_RENAMES = re.compile(r"\b(?:renam\w*|new name|(?:name|title)\b[^.;]*\bchanged?|changed? to)\b", re.I)
_PRESSED = re.compile(r"^(?:press|click|tap|submit|confirm)\b", re.I)
IDLE_WINDOW, IDLE_LIMIT = 15, 10  # steps looked back on, and how many of them may lead nowhere new
_END = {"there is more below": "top", "the app says that there is nothing more below (a reader or a feed can still go on)": "bottom"}  # android_parse.py's words
SEEN_WHOLE = ("You have scrolled this screen from one end to the other, so you have seen all of it. If what you look for was not there, the "
              "app does not have it here: do not scroll this screen again, go on with the next step of the report without it.")
SET_ASIDE = ("The website's other notes did not help here and are set aside: go by the report alone. Do its next step with what "
             "the app shows, in a way you have not tried yet. What a line above asks for and the app has no way to do is left out from "
             "here on: do the reported action without it.")
_SHEET_LIMIT = 2400  # as report_hints.MAX_CHARS


def usable_report(record: RunRecord | None, *, task: str = "report") -> bool:
    """Require the actual report handoff, even when an ordinary goal guide exists."""
    if task not in ("report", "goal") or not record or record.versions.get("task") != task or not record.run_tag:
        return False
    changed = website_change(record.state_before, record.state_after)
    if not changed or any(not isinstance(record.state_after[key], dict)
                          or record.state_after[key].get("status") != 200 for key in changed):
        return False
    if not any(not s.error and isinstance(s.stored, dict) and changed.keys() & s.stored.keys() for s in record.steps):
        return False
    return bool(memory_lines(record, dict(record.params, run_tag=record.run_tag), record.goal if task == "report" else ""))


def _words(text: str) -> str:
    return " ".join(text.split())


def _form(location: str) -> str:
    """The compact and expanded editors for the same new calendar record share inputs."""
    return re.sub(r"/new/(?:popover|full)/", "/new/", _page(location)) if location else ""


def _sign_in_value(value: str, signin: str) -> bool:
    """A value of the sign-in, not of the task: written in the sign-in text (a username; a word with a letter, at
    least three characters, so that an amount of 10 is not taken for the 10 of 10.0.2.2), or the website's own
    server address."""
    plain = value.strip()
    if _OWN_ADDRESS.match(plain):
        return True
    return (bool(signin) and len(plain) >= 3 and re.search(r"[^\W\d_]", plain) is not None
            and _in_goal(signin, plain))


@dataclass(frozen=True)
class SavedChoice:
    """An existing record the website picked on the receiving form."""

    item: str
    tab: str = ""


def _strings(data):
    if isinstance(data, str):
        yield data
    elif isinstance(data, dict):
        for value in data.values():
            yield from _strings(value)
    elif isinstance(data, list):
        for value in data:
            yield from _strings(value)


def _new_names(record, stored, t):
    """Corroborate a label with a changed probe. Never expose other returned fields."""
    for key in stored:
        after = record.state_after.get(key)
        before = record.state_before.get(key)
        if not isinstance(after, dict) or after.get("status") != 200:
            continue
        if not isinstance(before, dict) or before.get("status") != 200:
            continue
        old = {t(s) for s in _strings(before.get("data"))}
        for value in _strings(after.get("data")):
            if record.run_tag in value or _TAG in value:
                item = t(value)
                if item not in old:
                    yield item


def _clicked_record(name, prepared):
    """Android and web lists often append a subtitle to the row's accessible name."""
    eligible = [item for item in prepared if name == item or
                (item.endswith(_TAG) and name.startswith(item + " "))]
    if len(eligible) == 1 and name.count(_TAG) == 1:
        return eligible[0]
    return ""


def _tab_label(step, name, report):
    """A switch of context requires a real tab click, not just a mention in a typed value."""
    role = (step.target or {}).get("role")
    if role != "tab" and not (role == "button" and name and
                              re.search(rf"\b{re.escape(name)}\s+tab\b", step.intent, re.I)):
        return None
    if re.fullmatch(r"[^\W\d_][\w '-]{0,36}", name) and _in_goal(report, name):
        return name
    return ""


def _parts(record: RunRecord, t: Any, report: str, signin: str = "", *,
           choices=None) -> list[tuple[str, list[tuple[str, str]], list[str]]]:
    """(what the website did, [(field, value)], [values left out as not on this run's server]) for each website step
    that stored something, in order."""
    parts: list[tuple[str, list[tuple[str, str]], list[str], list[tuple[str, str]]]] = []
    pending: list[tuple[str, str, str, bool]] = []  # (field, value, page, sent with Enter)
    pending_exact: list[tuple[str, str, str, bool]] = []  # the same, sign-in and newline values kept
    first_page: dict[str, str] = {}  # a typed value -> the page where it was typed first
    part_pages: list[str] = []
    # A write to a prerequisite may be outside the final probe. Accept it only
    # when a later form selects the exact, run-specific name before a real save.
    prepared = {}
    selected = {}  # name -> (receiving page, active tab, needs probe confirmation)
    tabs = {}
    included = set()
    acting: Any = None
    for step in record.steps:
        kind = step.action.get("type")
        if kind in ("done", "fail") or step.error:
            continue
        target = step.target or {}
        page = _form(step.location)
        name = str(target.get("name") or "").strip()
        if _AUTH.search(name) or _AUTH.search(step.intent) or _UNSAFE.search(name + step.intent):
            continue
        if kind in _ACTING and (step.changed is not False or step.stored):
            acting = step
        if kind in ("type", "select") and step.changed is not False and target.get("role") not in _SEARCH_ROLES:
            text = str(step.action.get("text", ""))
            if text.strip() and not MARKER.fullmatch(text.strip()) and not _AUTH.search(text):
                label = t(re.sub(r"_id_text_input$", "", name or step.intent, flags=re.I).strip())
                value = t(text)
                enter = kind == "type" and bool(step.action.get("submit"))
                # The exact card keeps a value the sign-in text names and a value with a newline in it: the
                # sheet may leave both out, the card may not, or the count and shape are lost (avocook-129).
                if not _INJECT.search(text) and not _OWN_ADDRESS.match(text.strip()):
                    same = [item for item in pending_exact if item[0] == label and item[2] == page]
                    if enter and same and all(item[3] for item in same) and not any(_refines(value, item[1]) for item in same):
                        pending_exact.append((label, value, page, True))
                    else:
                        pending_exact = [item for item in pending_exact if not (item[0] == label and item[2] == page)]
                        pending_exact.append((label, value, page, enter))
                if not _sign_in_value(text, signin) and not _UNSAFE.search(text):
                    first_page.setdefault(value, page)
                    same = [item for item in pending if item[0] == label and item[2] == page]
                    if enter and same and all(item[3] for item in same) and not any(_refines(value, item[1]) for item in same):
                        pending.append((label, value, page, True))  # one more entry of a list (an ingredient, a step)
                    else:
                        pending = [item for item in pending if not (item[0] == label and item[2] == page)]
                        pending.append((label, value, page, enter))
        elif kind == "click" and step.changed is not False:
            tab = _tab_label(step, name, report)
            if tab is not None:
                tabs[page] = tab
            label = t(_words(name))
            item = _clicked_record(label, prepared)
            if item and step.changed and target.get("role") in ("option", "clickable", "listitem", "link"):
                # Subtitles can also be a different record with a longer name.
                # Confirm the exact identity in the receiving save before promoting it.
                selected[item] = (page, tabs.get(page, ""), label != item)
            elif target.get("role") in _CHOICE_ROLES and name and _in_goal(report, name):
                pending.append(("choose", t(name), page, False))
            if (not step.stored and target.get("role") == "button" and _SAVE.match(name)
                    and _SAVE.match(step.intent)):
                fields = [(field, value) for field, value, at, _ in pending if at == page and field != "choose"]
                exact_fields = [(field, value) for field, value, at, _ in pending_exact if at == page]
                tagged = [v for _, v in fields if _TAG in v and first_page.get(v) == page]
                if len(tagged) == 1:
                    prepared[tagged[0]] = (t(_without_control(step.intent)), fields, page, exact_fields)
            if re.fullmatch(r"cancel|discard|back", name, re.I):
                pending = [v for v in pending if v[2] != page]
                pending_exact = [v for v in pending_exact if v[2] != page]
                selected.clear()
                tabs.pop(page, None)
        if step.stored:
            if acting is None:
                continue
            where = _form(acting.location) or page
            part_pages.append(where)
            what = _without_control(acting.intent)
            values: list[tuple[str, str]] = []
            elsewhere: list[str] = []
            picked = []
            confirmed = set(_new_names(record, step.stored, t)) if selected else set()
            for item, (intent, inputs, at, exact_inputs) in prepared.items():
                if item not in selected or at == where or item in included or at in part_pages:
                    continue
                source, tab, decorated = selected[item]
                if source != where or (decorated and item not in confirmed):
                    continue
                parts.append((intent, inputs, [], exact_inputs))
                included.add(item)
                picked.append(SavedChoice(item, tab))
            selected.clear()
            tabs.clear()
            for field, value, at, _ in pending:
                if where and at != where:
                    continue  # typed on another form
                if value in included:
                    continue
                if (re.search(r"\b(?:search|filter|find)\b", field, re.I)
                        and any(_in_goal(choice.item, value) or
                                (len(value) >= 3 and choice.item.casefold().startswith(value.casefold()))
                                for choice in picked)):
                    continue  # text used to find a row is not a field on the saved form
                if field != "choose" and _TAG in value and first_page.get(value, at) not in part_pages:
                    elsewhere.append(value)  # an item the website made on a page no listed step saved from
                    continue
                values.append((field, value))
            if what.strip() or values:
                if choices is not None:
                    choices[len(parts) + 1] = picked
                exact_values = [(field, value) for field, value, at, _ in pending_exact
                                if not where or at == where]
                parts.append((t(_words(what)).rstrip(" ."), values, list(dict.fromkeys(elsewhere)), exact_values))
            pending = []
            pending_exact = []
            acting = None
    return parts


def memory_lines(record: RunRecord | None, variables: Mapping[str, str], report: str, signin: str = "", *,
                 forms=None, selections=None, operations=None) -> list[str]:
    """The WEBSITE MEMORY block for this app run's values (`variables`: its run tag), or [] when the website run
    stored nothing: then it has nothing to hand over that the report does not say. `signin`: the app run's sign-in
    text (its values are left out)."""
    if (record is None or record.platform != "web" or record.status != COMPLETED
            or record.expect_failures or record.crash):
        return []
    params = dict(record.params)
    if record.run_tag:
        params["run_tag"] = record.run_tag

    def t(text: str) -> str:
        return templatize(_unmask(text, record.run_tag), params)

    def f(template: str) -> str:
        return fill(template, variables, "memory")

    choices = {}
    parts = _parts(record, t, report, signin, choices=choices)
    if not parts:
        return []
    if forms is not None:
        # Only literal non-submitting textbox edits from this verified website run.
        # Preserve the step grouping instead of parsing model-facing prose as instructions.
        typed_values = {(t(s.target["name"]), t(s.action["text"])) for s in record.steps
                        if s.target and s.target.get("role") == "textbox" and s.target.get("name")
                        and s.action.get("type") == "type" and s.action.get("text")
                        and s.changed and not s.error and not s.action.get("submit")}
        for _, group, _, _exact in parts:
            form = [(f(name), f(value)) for name, value in group if (name, value) in typed_values]
            if len(form) >= 2:
                forms.append(form)
    lines = [HEADING]
    absent: list[str] = []
    for number, (what, values, elsewhere, exact) in enumerate(parts, start=1):
        line = f"{number}. {f(what)}"
        picks = []
        for choice in choices.get(number, ()):
            saved = SavedChoice(f(choice.item), choice.tab)
            picks.append(saved)
            if selections is not None:
                selections.append(saved)
            if saved.tab:
                line += f' (on the {_value(saved.tab)} tab, pick existing {_value(saved.item)} from the list)'
            else:
                line += f' (use existing {_value(saved.item)})'
        typed = [f"{_label(f(field))} {_value(f(value))}" for field, value in values if field != "choose"]
        chosen = [_value(f(value)) for field, value in values if field == "choose"]
        if typed:
            line += _VALUES_PREFIX + "; ".join(typed)
        if chosen:
            line += "; chose " + ", ".join(chosen)
        if operations is not None:
            operations.append(Operation(f(what), tuple((f(k), f(v)) for k, v in values if k != "choose"),
                                        tuple(f(v) for k, v in values if k == "choose"), tuple(picks),
                                        tuple((f(k), f(v)) for k, v in exact)))
        lines.append(line)
        absent += [f(value) for value in elsewhere if f(value) not in absent]
    if absent:
        lines.append(_ELSEWHERE + ", ".join(_value(value) for value in absent) + ". Use what this app offers instead.")
    return lines


_HELP = re.compile(r"^(\S.{1,38}?[^\W\d_][*:)]?) (?=[A-Z][a-z]+ [^.!?]{8,}[.!?]$)")


def _label(name: str) -> str:
    """A field's name without the help the website shows under it, which is part of its accessible name there:
    "Repository name Good repository names use short, memorable and unique keywords." is "Repository name"."""
    match = _HELP.match(name)
    return match[1] if match else name


def whole_list(lines: list[str]) -> list[str]:
    """The lines of a goal journey as one sheet for the whole run, or [] when one of them must not be on every screen or they
    are too many: then the guide picks by the screen (ReportGuide._scoped).

    GitNex got one title at a time, "Create repository", then "Create milestone": seven new chats in 29 steps, and none of the
    values, because the guide showed nothing on the forms (gitnex-long, 2026-12-23)."""
    if len(lines) < 2 or len("\n".join(lines)) > _SHEET_LIMIT:
        return []
    return [] if any(_AUTH.search(line) or _SECRET.search(line) or _UNSAFE.search(line) for line in lines[1:]) else list(lines)


def _recorded_inputs(details: str) -> list[tuple[str, str]]:
    inputs = []
    if details.startswith(_VALUES_PREFIX):
        position = len(_VALUES_PREFIX)
        while (field := _FIELD_VALUE.match(details, position)) and field[1] != "chose":
            inputs.append((_words(field[1]).casefold(), f"{field[1]} {field[2]}"))
            position = field.end()
    return inputs


def current_lines(lines: list[str], obs: Observation, recovering: bool = False) -> list[str]:
    """Show the recorded order and details for the live form, even during recovery."""
    controls = [e for e in obs.elements if e.enabled]
    if (not lines or any(_AUTH.search(e.name) and "type" in e.actions for e in controls)
            or any(_AUTH.search(h) for h in obs.headings)):
        return []
    visible = " ".join([*obs.headings, *(e.name for e in controls
                        if not recovering or e.role == "button" or "type" in e.actions or "select" in e.actions)]).casefold()
    editable = {_words(e.name).casefold() for e in controls if "type" in e.actions or "select" in e.actions}
    ignored = set("create save store confirm enter select named name click add choose record update with into this that "
                  "from form button".split())
    outline = lines[:1]
    matches = []
    forms = []
    field_inputs = {}
    by_field = {}
    for index, line in enumerate(lines[1:], start=1):
        if not _PART.match(line):
            outline.append(line)
            continue
        title = _DETAIL.split(line, maxsplit=1)[0]
        outline.append(title)
        # A title can name the operation. An input value or page body cannot establish that context.
        operation = title.split(" (use existing ", 1)[0].split(" (on the ", 1)[0]
        keys = set(re.findall(r"[a-z]{4,}", operation.casefold())) - ignored
        if any(re.search(rf"\b{key}s?\b", visible) for key in keys):
            matches.append(index)
        relevant = [(name, entry) for name, entry in _recorded_inputs(line[len(title):]) if name in editable]
        labels = {name for name, _ in relevant}
        if len(labels) >= 2 or labels - _GENERIC_FIELD:
            forms.append(index)
        if relevant:
            field_inputs[index] = relevant
            for name, entry in relevant:
                by_field.setdefault(name, set()).add(entry)
    focused = matches or forms
    if len(focused) > 1 and matches:
        focused = [index for index in matches if index in forms]
    if len(focused) == 1:
        index = focused[0]
        if not field_inputs or index in field_inputs:
            detail = [*outline[:index], lines[index], *outline[index + 1:]]
            if len("\n".join(detail)) <= _CURRENT_LIMIT:
                return detail
    if field_inputs:
        # Do not mix competing values from two steps that both use "Name" or "Amount".
        excerpts = []
        for index, line in enumerate(outline):
            entries = [entry for name, entry in field_inputs.get(index, ()) if len(by_field[name]) == 1]
            excerpts.append(line + (_VALUES_PREFIX + "; ".join(entries) if entries else ""))
        if len("\n".join(excerpts)) <= _CURRENT_LIMIT:
            return excerpts
    if len("\n".join(outline)) > _CURRENT_LIMIT:
        outline = [_ELSEWHERE_SHORT if line.startswith(_ELSEWHERE) else line for line in outline]
    if len("\n".join(outline)) <= _CURRENT_LIMIT:
        return outline

    # Keep the order and cut on line boundaries. A truncated quoted value could name the wrong record.
    caution = [line for line in outline if line == _ELSEWHERE_SHORT]
    tail = [_OMITTED, *caution]
    remaining = _CURRENT_LIMIT - len("\n".join(tail))
    bounded = []
    for line in outline:
        if line in caution:
            continue
        if len(line) + 1 > remaining:
            break
        bounded.append(line)
        remaining -= len(line) + 1
    return [*bounded, *tail]


def _picker_context(obs, report, selections):
    """Match one live picker and tab to a selection observed on the website."""
    if not selections or obs.platform != "android":
        return None
    controls = [e for e in obs.elements if e.enabled and "click" in e.actions]
    candidates = []
    for pick in selections:
        if not pick.tab or _visible_item(obs, pick.item):
            continue
        tabs = [e for e in controls if e.role in ("tab", "clickable", "button")
                and re.fullmatch(rf"{re.escape(pick.tab)}(?: tab(?: \d+ of \d+)?)?", e.name, re.I)]
        if len(tabs) == 1:
            candidates.append((pick, tabs[0]))
    if len(candidates) != 1:
        return None
    buttons = []
    for e in controls:
        if e.role != "button" or not re.fullmatch(r"[A-Za-z][A-Za-z ]{2,31}", e.name):
            continue
        label = e.name.casefold().removesuffix("s")
        if not re.match(r"^(?:add|choose|pick|select|browse|find|search) ", label):
            continue
        # Only the label is copied, never surrounding report or list text.
        pattern = rf'\b(?:tap|press|click|choose|select)\s+(?:on\s+)?["\x27]?{re.escape(label)}s?\b'
        for clause in re.split(r"[.;!?\n]", report):
            if re.search(r"\b(?:no|not|never|without|cannot|avoid|don['?]t|doesn['?]t|won['?]t)\b", clause, re.I):
                continue
            if re.search(pattern + r".{0,52}\b(?:list|picker|existing|preconfigured)\b", clause, re.I):
                buttons.append(e)
                break
    if len(buttons) == 1:
        return (*candidates[0], buttons[0])
    return None


def _visible_item(obs, item):
    return _in_goal(obs.text, item) or any(_in_goal(e.name, item) or _in_goal(e.value or "", item)
                                            for e in obs.elements)


def _picker_row(obs, choice):
    """Only a single unchecked, named draft row inside a cancellable list can be toggled."""
    if obs.platform != "android" or not choice or _AUTH.search(choice.item) or _UNSAFE.search(choice.item):
        return None
    controls = [e for e in obs.elements if e.enabled and "click" in e.actions]
    buttons = {e.name.casefold() for e in controls if e.role == "button"}
    confirm = {"add", "apply", "select", "ok"}
    # Some pickers expose their disabled confirmation only as text until the first check.
    labels = {part.strip().casefold() for part in obs.text.split("|")}
    draft = "cancel" in buttons and "select all" in buttons and bool(confirm & labels)
    if not (draft or ({"cancel", "dismiss"} & buttons and confirm & buttons)):
        return None
    if any(_AUTH.search(e.name) or e.checked is True for e in obs.elements):
        return None
    rows = [e for e in obs.elements if e.role == "checkbox" and _in_goal(e.name, choice.item)]
    if len(rows) != 1 or rows[0] not in controls or rows[0].checked is not False:
        return None
    # Only a literal name with an optional numeric price. Arbitrary subtitles are ambiguous.
    if re.fullmatch(re.escape(choice.item) + r"(?:\s+[$\u00a3\u20ac]?\s*\d[\d.,]*)?", rows[0].name):
        return rows[0]
    return None



# Keep the website evidence structured until the last possible moment. Full lines
# are a local audit artifact, never a fallback prompt for an unmatched screen.
@dataclass(frozen=True)
class Operation:
    title: str
    fields: tuple[tuple[str, str], ...]
    choices: tuple[str, ...]
    picks: tuple[SavedChoice, ...]
    # Every value typed into the form that saved, for the exact card alone: also the ones the sheet leaves
    # out because the sign-in text names them, and a value with a newline in it (avocook-129, 2026-12-29:
    # the card held only the recipe name, so the one-entry shape of the step was nowhere exact).
    exact: tuple[tuple[str, str], ...] = ()


_STOP = frozenset(("the this that after before with from into save submit confirm click create open store enter "
                   "complete record new add name update choose select pick change edit finish current first final "
                   "then next button form default list option").split())
_RESULT = re.compile(r"\s+(?:(?:with\s+)?(?:the\s+)?(?:default|expected|actual|observed|result|showing|"
                     r"returned|displays?|unexpected|incorrect|wrong|instead|despite|bug|error|failed)\b|"
                     r"(?:and|to)\s+(?:verify|check|observe|see|confirm whether)\b)", re.I)
_EDIT = re.compile(r"^(?:new|create|edit|add|modify|update)\s+\w", re.I)
_MENU = re.compile(r"^(?:open |show )?(?:main |navigation )?menu$", re.I)


def _tokens(label):
    return {w.removesuffix("s") for w in re.findall(r"[^\W\d_]{3,}", label.casefold()) if w not in _STOP}


def _portable(text):
    text = _RESULT.split(_words(text), maxsplit=1)[0]
    if not text or len(text) > 100 or _AUTH.search(text) or _UNSAFE.search(text) or _SECRET.search(text):
        return ""
    return text


def _editor_titles(obs):
    # Android often renders a screen title in a short, delimited text segment.
    return [*obs.headings, *(s.strip() for s in obs.text.split("|")[:3]
                             if len(s) <= 64 and _EDIT.match(s.strip()))]


def _focus(operations, obs, finished, opened):
    """Prefer a bound editor. A menu can suggest a next destination but supplies no inputs."""
    live = [e for e in obs.elements if e.enabled]
    titles = set().union(*(_tokens(t) for t in _editor_titles(obs)))
    inputs = {_words(e.name).casefold() for e in live if "type" in e.actions or "select" in e.actions}
    controls = set().union(*(_tokens(e.name) for e in live if "click" in e.actions and e.role != "textbox"))
    menu = any(_MENU.fullmatch(e.name) for e in live)
    next_step = next((n for n in range(len(operations)) if n not in finished), None)
    matches = []
    for i, op in enumerate(operations):
        if i in finished:
            continue
        keys = _tokens(op.title)
        labels = {n.casefold() for n, _ in op.fields if n.casefold() in inputs}
        bound = bool(keys & titles) or (i == opened and bool(inputs))
        if bound or len(labels) >= 2:
            rank = 4
        elif labels - _GENERIC_FIELD or keys & (inputs - _GENERIC_FIELD):
            rank = 3
        elif menu and i == next_step:
            rank = 2
        elif keys & controls:
            rank = 1
        else:
            continue
        matches.append((rank, i, bound))
    if not matches:
        return None
    best = max(rank for rank, _, _ in matches)
    top = [(i, bound) for rank, i, bound in matches if rank == best]
    if len(top) > 1 and best >= 3:
        return None  # never choose between two plausible editors
    i, bound = top[0]
    return i, bound, best


def _operation_hint(op, obs, bound, rank):
    """A title is enough to navigate. Include only inputs of this particular form."""
    label = _portable(op.title)
    if not label:
        return ""
    editors = [e for e in obs.elements if e.enabled and ("type" in e.actions or "select" in e.actions)]
    if rank <= 2 or not editors:
        return label
    entries = []
    for field, value in op.fields:
        key = _portable(field)
        if not key or _SECRET.search(value) or _UNSAFE.search(value) or len(value) > 100:
            continue
        fields = [e for e in editors if _words(e.name).casefold() == key.casefold()]
        if len(fields) > 1 or (fields and fields[0].value):
            continue
        if not fields:
            # An anonymous website field has an intent instead of an accessible
            # name. Bind it only within its distinct editor. Never auto-type it.
            if not bound or len(editors) < 2 or len(key.split()) < 2:
                continue
            if any(e.value and e.value.casefold() == value.casefold() for e in editors):
                continue
        entries.append(f"{key} {_value(value)}")
    if bound:
        entries.extend(f"Select {_value(value)}" for value in op.choices
                       if any(_in_goal(e.name, value) for e in obs.elements if e.enabled))
    result = label
    for detail in entries:
        if len(result) + len(detail) + 2 <= 300:
            result += " | " + detail
    return result

class ReportGuide:
    """The same live field binding and readback rules on the separate bug-report path."""

    def __init__(self, lines, forms, *, selections=(), report="", operations=None, sheet=(), signin=""):
        self.lines = lines
        self.sheet = list(sheet)  # report_hints.sheet or whole_list: the same on every screen of the run
        self.operations = operations
        self.finished = set()
        self.opened = None
        self.selections = selections
        self.report = report
        self.signin = signin
        self.forms = forms
        self.opened_tab = None
        self.opened_picker = None
        self.picker_frame = None
        self.attempted = set()
        self.stopped = False
        self.screens = set()
        self.idle = deque(maxlen=IDLE_WINDOW)  # of the last steps: whether each led nowhere new
        self.set_aside = False
        self.again = False  # a further attempt at the report: the sheet's "say done at once" and "not again" are over
        self.ends = set()  # which ends of this screen the scrolls in a row have shown

    def _count(self, before, action, after):
        """Set the sheet's instructions aside for the rest of the run once most of its last steps led nowhere new.

        In the full run of 2026-12-30 the memory runs that lost most (vicu-98, wger-1149, wger-1084, grocy-778) went round
        looking for what a line named, long after the run without memory had gone on. What is there already stays true and
        stays on; from here the run has the report to go by, as the run without memory does."""
        # Grocy #778 (2026-12-30): eleven scrolls down and up the same settings for an option only the website has.
        if action.type != "scroll":
            self.ends = set()
        elif before.location == after.location:
            self.ends |= {end for obs in (before, after) if (end := _END.get(obs.scroll))}
        if not self.sheet or self.set_aside or private_screen(before) or private_screen(after):
            return
        here, there = screen_key(before), screen_key(after)  # without what is typed: filling in a form is no circle
        self.screens.add(here)
        self.idle.append(action.type in ("scroll", "back") or there != here and there in self.screens
                         or action.type != "wait" and before.fingerprint() == after.fingerprint())
        self.screens.add(there)
        if sum(self.idle) >= IDLE_LIMIT:
            self.set_aside = self.stopped = True  # and no website value is typed for the agent any more (propose)

    def next_attempt(self):
        """Another attempt at the report goes over the same screens on purpose: that is no circle (_count)."""
        self.screens = set()
        self.idle.clear()
        self.again = True

    def _facts(self):
        """The sheet's lines about what is there already and how to go through the report, with their numbers, and the note that
        the others are gone."""
        from .report_hints import FOOTER, TITLES
        kept, on = [self.sheet[0]], False
        for line in self.sheet[1:]:
            if not re.match(r"\d+\. ", line):
                on = line in (TITLES["there"], TITLES["through"])
            if on:
                kept.append(line)
        return [*kept, SET_ASIDE, *([FOOTER] if len(kept) > 1 else [])]

    def _scoped(self, obs):
        context = _picker_context(obs, self.report, self.selections)
        if context:
            choice, tab, button = context
            where = f'{_value(choice.tab)} [{tab.id}]'
            step = (f'On {where}, ' if self.opened_tab == choice or tab.selected else f'Check {where} first, then ')
            return (step + f'use {_value(button.name)} [{button.id}] for the picker. Select existing {_value(choice.item)}. '
                    'Typing a new entry skips the selection.')
        for choice in self.selections:
            if choice.tab and _visible_item(obs, choice.item):
                row = _picker_row(obs, choice)
                if row:
                    return f'Pick existing {_value(choice.item)} at [{row.id}] once.'
                if any(e.role == "checkbox" and e.checked and _in_goal(e.name, choice.item) for e in obs.elements):
                    return "The named row is checked. Confirm the current selection once."
        focus = _focus(self.operations, obs, self.finished, self.opened)
        if not focus:
            return ""
        i, bound, rank = focus
        operation = self.operations[i]
        for choice in operation.picks:
            if _visible_item(obs, choice.item):
                continue
            if choice.tab and any(e.enabled and _in_goal(e.name, choice.tab) for e in obs.elements):
                return f'On the {_value(choice.tab)} tab, pick existing {_value(choice.item)} from the list.'
            if bound and any(e.enabled and e.role in ("combobox", "select") for e in obs.elements):
                return f'Use the existing record {_value(choice.item)} in the matching selector.'
        return _operation_hint(operation, obs, bound, rank)

    def _own_moment(self, field, value):
        """Whether this is a date, time or duration that neither the report nor the sign-in text names.

        Invoice Ninja #719 (2026-12-30): the report says "a couple of manual entries"; the card held ten dates and times of
        the website agent, its corrections too. The app run typed them for 100 steps and did not finish, the run without
        memory took the form's own times and had the bug after 38."""
        value = value.strip()
        clock = _CLOCK.fullmatch(value)
        if not (clock or _DAY.fullmatch(value) or value.isdigit() and _WHEN.search(field)):
            return False
        text = f"{self.report}\n{self.signin}"
        if clock:
            from .report_hints import _chosen
            return not _chosen(value) & _chosen(text)
        return not re.search(rf"(?<![\w:./-]){re.escape(value)}(?![\w:/-])", text)

    def exact_card(self):
        """The exact values the website entered, one compact card, the same on every screen.

        The sheet says what is needed in short lines and can leave a value out as the website agent's own choice.
        The app run then stores another title, another time, or a second record, and the mismatch it makes is
        not the reported one (vicu-98, fossify-1019, avocook-129, 2026-12-29). The values the website typed
        into a form that saved are part of its memory: they are shown exactly, with their field names, so the
        app run enters the same values in the same count and container. Nothing here says what should come
        out: these are inputs, not results."""
        lines, seen, names = [], set(), set()
        renames = any(_RENAMES.search(line) for line in self.sheet or ())
        for op in self.operations or ():
            entries, part_seen = [], set()
            for field, value in op.exact or op.fields:
                key = (_words(field).casefold(), value)
                if _SEARCHED.search(field) or self._own_moment(field, value):
                    continue  # how the website agent looked for a record, or a time of its own: no value of the report
                if (key in part_seen or not value.strip() or len(value) > 160
                        or _AUTH.search(field) or _INJECT.search(f"{field} {value}") or _SECRET.search(value)):
                    continue
                part_seen.add(key)
                bare = value.strip(" ._-~#*!")
                if bare != value.strip() and bare in names and not renames:
                    # An earlier name with a mark on it is the website's stand-in for an action it lacks (a folder is hidden by
                    # a dot before its name). The app refused that name; its own Hide was found 30 steps later (lespas-40, 2027-01-01).
                    continue
                names.add(value.strip())
                shape = " (one entry, newline inside it)" if "\n" in value or "\r" in value else ""
                entries.append(f"{_label(field)} {_value(value)}{shape}")
            for value in op.choices:
                if ("choose", value) not in seen and not _UNSAFE.search(value) and not _SECRET.search(value):
                    seen.add(("choose", value))
                    entries.append(f"chose {_value(value)}")
            for pick in op.picks:
                if ("pick", pick.item) not in seen and not _UNSAFE.search(pick.item):
                    seen.add(("pick", pick.item))
                    entries.append(f"existing record {_value(pick.item)}"
                                   + (f" on the {_value(pick.tab)} tab" if pick.tab else ""))
            if entries:
                title = _portable(op.title)
                if _PRESSED.match(title):
                    title = ""  # "Press CONFIRM after ...": the website's button, not the name of a record
                lines.append((f"{title}: " if title else "") + "; ".join(entries))
        if not lines:
            return []
        card = ["EXACT VALUES THE WEBSITE ENTERED (use these exact values where the form asks, in this count, "
                "in this container; do not make a second copy):",
                "These are the values the website entered. Where the task goal names a different value, "
                "the goal value wins. The field names are the website's: the app may take the same value in another field, or "
                "several of them in one. Enter it there and look for no field of that name."]
        for line in lines:
            if sum(len(text) + 1 for text in card) + len(line) > 2600:  # tokens are not the limit; a cut card loses values (2026-12-30)
                card.append("Further exact values are omitted.")
                break
            card.append(line)
        return card

    def __call__(self, obs, stalled):
        seen = [SEEN_WHOLE] if self.sheet and len(self.ends) == 2 else []
        if self.set_aside:
            return self._facts() + seen
        if self.sheet:
            # The same text at every step. A line for the current screen was added here until 2026-12-22: each time it
            # changed, the model's chat was replaced (MuseChat.scope_decision), so that step took 6.1 s to decide
            # instead of 2.5 s (245 of 587 steps), and it mostly repeated a title of the website's.
            # Until 2026-12-23 the sheet was held back while the app asked to sign in, which replaced the chat as well: the
            # first answer after it took 5.3 s (22 of 22 over 4 s), the others 2.5 s as in the runs without memory, which
            # keep one chat. A sheet holds nothing about signing in (report_hints.clean, whole_list).
            # The exact values card is the same on every screen too, so the chat still stays one chat.
            sheet = self.sheet
            if self.again:
                from .report_hints import REPORTED, REPORTED_AGAIN
                sheet = [REPORTED_AGAIN if line == REPORTED else line for line in sheet]
            return [*sheet, *self.exact_card(), *seen]
        if private_screen(obs):
            return []
        if self.operations is not None:
            hint = self._scoped(obs)
            if not hint or len(hint) > 320 or _UNSAFE.search(hint) or _SECRET.search(hint):
                return []
            return [HEADING, hint]
        lines = current_lines(self.lines, obs, stalled)
        if not lines or not self.selections:
            return lines
        context = _picker_context(obs, self.report, self.selections)
        if context or any(c.tab and _visible_item(obs, c.item) for c in self.selections):
            # A tab or list showing a saved item is not its creation form.
            lines = [_DETAIL.split(line, 1)[0] if _PART.match(line) else line for line in lines]
        if context:
            choice, _, button = context
            prefix = (f'On the {_value(choice.tab)} tab, ' if self.opened_tab == choice
                      else f'Check the {_value(choice.tab)} tab first, then ')
            hint = prefix + f'use {_value(button.name)} for the picker. Typing a new entry skips the selection.'
            if len("\n".join([*lines, hint])) <= _CURRENT_LIMIT:
                return [*lines, hint]
        return lines

    def observed(self, before, action, after):
        """A list hint alone cannot authorize a local click. Require the actual navigation."""
        self._count(before, action, after)
        previous = self.opened_tab
        self.opened_tab = self.opened_picker = self.picker_frame = None
        if private_screen(before) or private_screen(after):
            self.opened = None
            return
        if action.type != "click" or before.fingerprint() == after.fingerprint():
            return
        target = before.element(action.element)
        if self.operations and target:
            focus = _focus(self.operations, before, self.finished, self.opened)
            if focus and _SAVE.match(target.name) and focus[2] >= 3:
                i = focus[0]
                fields = [e for e in before.elements if "type" in e.actions]
                if (fields and not any(e.invalid for e in after.elements)
                        and not any("type" in e.actions and e.name in {f.name for f in fields}
                                    for e in after.elements)
                        and not any(re.search(r"error|failed|required|invalid", m, re.I) for m in after.messages)):
                    self.finished.add(i)
            self.opened = None
            if focus and _EDIT.match(target.name) and _tokens(target.name) & _tokens(self.operations[focus[0]].title):
                self.opened = focus[0]
        if not self.selections:
            return
        context = _picker_context(before, self.report, self.selections)
        if not context:
            return
        choice, tab, button = context
        if action.element == tab.id:
            self.opened_tab = choice
        elif action.element == button.id and (tab.selected or previous == choice) and _picker_row(after, choice):
            self.opened_picker, self.picker_frame = choice, after.fingerprint()

    def propose(self, obs):
        from .journeys.transfer import field_kind, key, safe_editor, one
        from .journeys.form_memory import save_control
        from .models import Action
        if self.stopped or obs.platform != "android" or private_screen(obs):
            return
        if self.opened_picker:
            selected = self.opened_picker
            self.opened_picker = None
            row = _picker_row(obs, selected) if obs.fingerprint() == self.picker_frame else None
            if row and ("pick", selected.item) not in self.attempted:
                self.attempted.add(("pick", selected.item))
                self.stopped = True
                return Action("click", "Select the existing website record in the open list", element=row.id)
            return
        if _picker_context(obs, self.report, self.selections) or not safe_editor(obs) or not save_control(obs):
            return
        options = []
        focus = _focus(self.operations, obs, self.finished, self.opened) if self.operations else None
        for i, form in enumerate(self.forms):
            if self.operations is not None and (not focus or focus[2] < 3
                    or not set(form).issubset(self.operations[focus[0]].fields)):
                continue
            labels = [key(name) for name, _ in form]
            if (len(labels) < 2 or not all(labels) or len(set(labels)) != len(labels)
                    or all(_words(name).casefold() in _GENERIC_FIELD for name, _ in form)):
                continue
            fields = []
            for label, (_, value) in zip(labels, form):
                target = one(e for e in obs.elements if key(e.name) == label and field_kind(e) == "type")
                if (not target or target.value not in ("", value) or not re.fullmatch(r"[A-Za-z0-9][\w .'-]{0,59}", value)
                        or _AUTH.search(value) or _UNSAFE.search(value)):
                    break
                if not target.value and (i, label) not in self.attempted:
                    fields.append((label, target, value))
            else:
                if fields:
                    options.append((i, fields[0]))
        if len(options) == 1:
            i, (label, target, value) = options[0]
            self.attempted.add((i, label))
            # Only a successful readback unlocks the next field. Refusal, timeout
            # or an interrupted action must also invalidate the continuation.
            self.stopped = True
            return Action("type", "Fill matching website draft field", element=target.id, text=value)

    def readback(self, before, action, after):
        from .journeys.transfer import field_kind, key, safe_editor, one
        if action.type == "click":
            target = before.element(action.element)
            def checks(frame):
                return sorted((e.name, str(e.checked)) for e in frame.elements
                              if e.role == "checkbox" and e.name != target.name)
            rows = [e for e in after.elements if e.role == "checkbox" and e.name == target.name]
            matched = (target.role == "checkbox" and target.checked is False and len(rows) == 1
                       and rows[0].checked is True and before.location == after.location
                       and checks(before) == checks(after))
            self.stopped = not matched
            return matched
        name = key(before.element(action.element).name)
        field = one(e for e in after.elements if field_kind(e) == "type" and key(e.name) == name)
        def other_fields(obs):
            return sorted((key(e.name), e.value) for e in obs.elements
                          if field_kind(e) == "type" and key(e.name) != name)
        matched = bool(field and field.value == action.text and safe_editor(after)
                       and after.location == before.location and other_fields(before) == other_fields(after))
        self.stopped = not matched
        return matched
