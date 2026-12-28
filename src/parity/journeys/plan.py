"""One isolated extraction per allowed source. Only grounded, typed facts can reach the renderer."""
from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass, replace
from decimal import Decimal

from . import prompts
from ..errors import ConfigError, PolicyError
from .evidence import WORDS, WRITE_FAILURE, menu_function, words
from .form_memory import completed_editors
from .semantic_entries import discover_entries
from .transfer import drafts
from .verify import digest, tokens
from .bindings import field_value, in_goal, receipt, submissions

SCHEMA = {"type": "object", "properties": {"plan_json": {"type": "string"}},
          "required": ["plan_json"], "additionalProperties": False}
MAX_SOURCE = 24000
VERSION = "extract-11.0"
# Some Grocy builds display the transfer receipt with a single r in "Transfered".
DONE = re.compile(r"\b(?:is now|added|removed|transferred|saved|recorded|created|updated|transfered)\b", re.I)
NEEDS = re.compile(r"\brequired\b|must (?:select|choose|enter)|cannot be (?:blank|empty)|please select|have to select", re.I)
NODE = {"id", "outcome", "requires", "entity", "values", "concepts", "cue", "constraints", "evidence_ids"}
RULE = {"when", "requirement", "remedy", "strength", "evidence_ids"}
NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve".split()


@dataclass(frozen=True)
class Fact:
    id: str
    operation: str
    strength: str
    evidence_ids: tuple[str, ...]
    remedy: str = ""
    requirement: str = ""


@dataclass(frozen=True)
class RecordFact(Fact):
    record: str = ""
    value: str = ""


@dataclass(frozen=True)
class Submission(RecordFact):
    unit: str = ""
    location: str = ""


@dataclass(frozen=True)
class EditorFact(Fact):
    controls: tuple[str, ...] = ()


def public_docs(text):
    return {f"D{i}": line[2:] for i, line in enumerate(
        (line for line in text.splitlines() if line.startswith("- ") and "API" not in line), 1)}


def public_events(events):
    """Preserve action, blocked/corrected field changes and confirmation without repeating whole forms."""
    source = {}
    for e in events:
        if e.get("phase") != "task" or e.get("context") == "login":
            continue
        view = {k: e[k] for k in ("id", "context", "action", "outcome", "error")}
        for side in ("before", "after"):
            state = e[side]
            view[side] = {k: state[k] for k in ("area", "fields", "headings", "messages")}
            # This is an inspection. Never put the inspected stock answer into the plan.
            view[side]["rows"] = [s for s in state["rows"] if not re.search(
                r"stock amount|in stock|remaining|balance", s, re.I)][:3]
        source[e["id"]] = view
    return source


ROUTE_SKIP = re.compile(r"^(?:close|cancel|dismiss|wait|scroll|retry|reopen|clear|focus|exit|leave|return|go back|"
                        r"go home|navigate back|back|check|verify|inspect|look|refresh|reload|"
                        r"confirm (?:the )?(?:status|state))\b|\bto (?:verify|check|confirm|inspect|see)\b", re.I)
ROUTE_KINDS = ("click", "type", "select", "press", "long_press")
# A step after which the server showed a change is a real function even when it is named "Close" or "Clear" (closing
# a milestone, clearing completed items); only a wait, reload or check there is the delayed effect of the step before.
ROUTE_LATE = re.compile(r"^(?:wait|refresh|reload|go home|check|verify|inspect)\b|\bto (?:verify|check|confirm|inspect|see)\b",
                        re.I)
ROUTE_LINES = 40
ROUTE_ENTRIES = 24
STEP_LINES = 150


def _route_value(action):
    """A value the website typed, when it is safe to repeat: no secret placeholder, address or token."""
    text = action.get("text") if action.get("type") == "type" else None
    if not isinstance(text, str):
        return ""
    # Keep line breaks (Markdown notes need them), shown as \n so each route line stays one line.
    lines = [" ".join(line.split()) for line in text.replace("\r\n", "\n").split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    text = "\\n".join(lines)
    if (not text or len(text) > 400 or "<<" in text or "://" in text
            or re.search(r"[A-Za-z0-9_\-]{24,}", text)):
        return ""
    return text


def website_source(folder):
    """The public website events, each with what the verified website run itself recorded about that step: the
    website agent's own description, the value it typed, whether the server's saved data changed after the step
    and which milestone the step reached. Both clients use the same server reset to the same data, so a confirmed
    change, the record it named and the value it entered transfer to the app; the screens and controls do not."""
    from pathlib import Path
    folder = Path(folder)

    def read(name):
        path = folder / name
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    source = public_events(read("visible.jsonl"))
    steps = {s["step"]: s for s in read("steps.jsonl") if isinstance(s.get("step"), int)}
    saved, previous = set(), None
    for check in read("verification.jsonl"):
        state = check.get("state")
        if check.get("phase") != "task" or state is None:
            continue
        # The first read is the baseline: a change is a later read that differs from the one before it.
        if previous is not None and digest(state) != digest(previous):
            saved.add(check["step"])
        previous = state
    reached = {}
    milestones = folder / "milestones.json"
    if milestones.exists():
        for item in json.loads(milestones.read_text(encoding="utf-8")).get("reached", []):
            if isinstance(item, dict) and isinstance(item.get("step"), int) and not item.get("setup"):
                reached.setdefault(item["step"], str(item.get("id", "")))
    keys = sorted((int(k[1:]), k) for k in source)

    def owner(step):
        # A change or milestone observed after a step without a public event belongs to the nearest earlier event.
        earlier = [k for n, k in keys if n <= step]
        return earlier[-1] if earlier else None

    marks = {}
    for step in saved:
        if (key := owner(step)):
            marks.setdefault(key, {})["saved"] = True
    for step, mid in reached.items():
        if (key := owner(step)):
            marks.setdefault(key, {})["milestone"] = mid
    for number, key in keys:
        step = steps.get(number, {})
        intent = " ".join(str(step.get("intent") or "").split())[:120]
        source[key]["route"] = dict(intent=intent, typed=_route_value(step.get("action") or {}),
                                    saved=bool(marks.get(key, {}).get("saved")),
                                    milestone=marks.get(key, {}).get("milestone", ""))
    return source


# The website's own mechanics: which keys drive its lists, and how a run leaves a dialog or page it did not use.
MECHANIC_KEYS = {"ArrowDown", "ArrowUp", "Tab", "Backspace", "Delete", "Home", "End"}
FOCUS = re.compile(r"^(?:click|focus|tap|activate)\b(?: (?:on|into|in|the))*\s*", re.I)
CONTROL = re.compile(r"\b(?:button|icon|menu|link|tab|create|add|new|open|picker|list)\b", re.I)
LEAVE = re.compile(r"^(?:close|cancel|dismiss|discard|return|go back|leave|exit|back)\b", re.I)
DISMISS = re.compile(r"^(?:close|cancel|dismiss|discard)\b", re.I)
SETTING = re.compile(r"^(?:select|tick|untick|check|uncheck|choose|pick|set|enable|disable|exclude|include|mark|turn|"
                     r"add|remove|assign|apply|enter|type|rate|star|move|change|correct|re-?enter)\b", re.I)
# Words that say how a control was used, not which record or function it was.
GESTURE = frozenset("a an the to of for in on as at and it its this again try retry reenter re open click tap press tick mark "
                    "check select toggle enter type off done bought item".split())
SAVED_BY = re.compile(r"^(?:save|create|submit|confirm|ok|store|post|publish|delete|archive)\b", re.I)
WENT_BACK = " [the website went back here, nothing saved]"
NO_CHANGE = " [no change to this task's data seen]"
EXTRA = " [extra: the goal does not ask for this, skip it unless this app insists on it]"
EXTRAS_SCHEMA = {"type": "object", "properties": {"extras": {"type": "string"}, "results": {"type": "string"},
                                                       "hints": {"type": "string"}},
                 "required": ["extras", "results", "hints"], "additionalProperties": False}


def _subject(text):
    return frozenset(re.findall(r"[^\W_]+", text.casefold())) - GESTURE


def _place(view):
    """Which screen a view is, by its headings and field names. None when it shows neither."""
    names = tuple(str(f.get("field", "")) for f in view.get("fields", []))
    headings = tuple(view.get("headings", []))
    return (view.get("area"), headings, names) if headings or any(names) else None


def website_rows(events):
    """The steps of the verified website run that say what was done, one row each, for both memory blocks.

    Left out: failed and refused steps, waiting, scrolling and list keys (the website's own mechanics), an entry or a
    tap that the next step did over, and the tap that only put the cursor in a field that is then typed into. A row
    never disappears with a change the server saved or a milestone: a wait hands these to the step it waited for.
    Screens the website left again without saving anything are kept and marked."""
    rows = []
    for key, e in events:
        r = e.get("route")
        if not isinstance(r, dict) or e.get("error") or e.get("outcome") in ("failed", "refused"):
            continue
        action = e.get("action") or {}
        row = dict(key=key, event=e, context=e.get("context"), kind=action.get("kind"), field="", note="",
                   target=str(action.get("target") or "").strip(), intent=r.get("intent") or "",
                   typed=r.get("typed") or "", saved=bool(r.get("saved")), milestone=r.get("milestone") or "",
                   leaving=False)
        row["value"] = bool(row["typed"] or row["kind"] in ("type", "select") or "checked_now" in action)
        if row["kind"] == "wait" and rows and (row["saved"] or row["milestone"]):
            if not (rows[-1]["milestone"] and row["milestone"]):
                rows[-1]["saved"] |= row["saved"]
                rows[-1]["milestone"] = rows[-1]["milestone"] or row["milestone"]
                continue
        elif not (row["saved"] or row["milestone"]) and (
                row["kind"] in ("wait", "scroll") or row["kind"] == "press" and action.get("key") in MECHANIC_KEYS):
            continue
        rows.append(row)

    def free(row):
        return not (row["saved"] or row["milestone"])

    def redone(a, b):
        """`b` did over what `a` had tried, and `a` left nothing behind."""
        if not free(a) or a["context"] != b["context"] or a["kind"] != b["kind"] or a["target"] != b["target"]:
            return False
        first, second = _subject(a["intent"]), _subject(b["intent"])
        if a["kind"] == "type":
            # The same value in the same field. "Set Mia's share 2" and "Set Tom's share 2" are two entries.
            rest = second - _subject(a["typed"])
            return bool(a["typed"] and a["typed"] == b["typed"] and rest and (second <= first or first <= second))
        # The same words twice are a real repeat (two months ahead), shown with a count.
        return (a["kind"] == "click" and not a["value"] and not b["value"] and bool(first) and first == second
                and a["intent"].casefold() != b["intent"].casefold())

    def focuses(a, b):
        """`a` only put the cursor in the field that `b` types into: not a button, and not a choice made there."""
        if a["kind"] != "click" or b["kind"] != "type" or not free(a) or a["value"] or a["context"] != b["context"]:
            return False
        if FOCUS.match(a["intent"]):
            return not CONTROL.search(a["intent"])
        return bool(a["target"] and a["target"] == b["target"] and not SETTING.match(a["intent"]))

    kept = []
    for row in rows:
        while kept and redone(kept[-1], row):
            kept.pop()
            row["intent"] = re.sub(r"^re-?enter\b", "Enter", row["intent"], flags=re.I)
        previous = kept[-1] if kept else None
        if previous and focuses(previous, row):
            name = previous["target"] or re.sub(r"\s+(?:field|input|box)?(?:\s+to\b.*)?$", "",
                                                FOCUS.sub("", previous["intent"]))
            if name and not row["target"] and not _subject(name) <= _subject(row["intent"]):
                row["field"] = name[:60]
            kept.pop()
        kept.append(row)

    for i, row in enumerate(kept):
        if not free(row):
            continue
        following = kept[i + 1] if i + 1 < len(kept) else None
        said = set((row["event"].get("after") or {}).get("messages", [])) - set(
            (row["event"].get("before") or {}).get("messages", []))
        if (re.match(r"save\b", row["intent"], re.I) and row["kind"] == "click" and not said
                and (following is None or free(following))):
            # Only when the website confirmed nothing either: the server checks do not read every record.
            row["note"] = NO_CHANGE
        elif not row["value"] and (LEAVE.match(row["intent"]) or row["kind"] == "back"
              or (row["event"].get("action") or {}).get("key") == "Escape"):
            row["leaving"] = True
            here, start = _place(row["event"].get("after") or {}), None
            for j in range(i - 1, -1, -1):
                if not free(kept[j]) or kept[j]["value"] or SETTING.match(kept[j]["intent"]) or SAVED_BY.match(
                        kept[j]["intent"]):
                    break
                if here and _place(kept[j]["event"].get("before") or {}) == here:
                    start = j
                    break
            opened = i - 1
            while opened >= 0 and kept[opened]["leaving"]:
                opened -= 1
            if start is not None:
                for passed in kept[start:i + 1]:
                    passed["note"] = WENT_BACK
            elif DISMISS.match(row["intent"]) and opened >= 0 and free(kept[opened]) and not SAVED_BY.match(
                    kept[opened]["intent"]):
                # Closing what a save left open is not going back.
                row["note"] = WENT_BACK
    return kept


def ordered_events(source):
    """The website events that can teach something, in the order they happened."""
    return sorted(((k, e) for k, e in source.items() if isinstance(e, dict) and re.fullmatch(r"W\d+", k)
                   and not e.get("error") and e.get("outcome") not in ("refused", "failed") and not write_failed(e)),
                  key=lambda pair: int(pair[0][1:]))


HINT_LINES = 12


def shown_after(e):
    """What the website showed after a step and not before it."""
    before, after = e.get("before") or {}, e.get("after") or {}
    return [str(m) for kind in ("messages", "headings", "facts") for m in after.get(kind, [])
            if m and m not in before.get(kind, []) and len(str(m)) <= 100][:4]


def grounded(text, goal, rows):
    """(the lines whose names and numbers all stand in the goal or in the website run, how many others there were)."""
    lines = [re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", line.strip()) for line in str(text or "").splitlines() if line.strip()]
    known = {w.casefold() for w in re.findall(r"[^\W_]+", " ".join([goal, *(
        " ".join([r["intent"], r["typed"], r["target"], *shown_after(r["event"])]) for r in rows)]))}
    kept = []
    for line in lines:
        found = list(re.finditer(r"[^\W_]+", line))
        if not any(w.group().casefold() not in known for n, w in enumerate(found)
                   if any(c.isdigit() for c in w.group()) or n and w.group()[0].isupper()):
            kept.append(line[:300])
    return kept, len(lines) - len(kept)


def without_records(lines, goal, rows):
    """The lines that name no record the goal does not name itself. A website run that failed its check may have failed on
    just that: asked for hints, three of three replies called Linkding's "Bridge notes" already read, which was the very
    mistake of the run (lnk-a, 2026-12-22). How the service works can still be told."""
    text = [t for r in rows for t in (r["intent"], r["typed"], r["target"], *shown_after(r["event"])) if t]
    named = {w for t in text for w in re.findall(r"(?<=[^\W_][ '\"#(])[A-Z][^\W_]*|\b\d[\w.,/]*\b", t)}
    named |= {w for r in rows for w in re.findall(r"[^\W_]+", r["typed"]) if w[0].isupper()}
    named -= set(re.findall(r"[^\W_]+", goal))
    return [line for line in lines if not named & set(re.findall(r"[^\W_]+", line))]


def goal_extras(client, goal, source, unverified=False):
    """Which steps of the website run the goal neither asks for nor needs, and what must be true in the end, by the
    model's judgement, with the hints for the app: one call while the memory is prepared, on the goal and the website run. The website agent also filled in what was on its way
    ("Mark expense paid", an estimated duration), and as "results to reach" these cost the app 17 steps in inv-a
    (2026-12-21). Any failure leaves the memory as it is."""
    rows = [r for r in website_rows(ordered_events(source)) if r["intent"]]
    audit = dict(extras=[], results="", hints="", dropped=0, reason="nothing_to_judge", tokens=0, seconds=0, session=None)
    if not rows:
        return audit
    start = time.monotonic()
    try:
        prompt = f"GOAL\n{goal}\n\nWEBSITE STEPS\n" + "\n".join(
            f'{r["key"]} {r["intent"]}' + (f' (typed "{r["typed"]}")' if r["typed"] else "")
            + (" -> showed: " + " | ".join(shown) if (shown := shown_after(r["event"])) else "") for r in rows)
        if unverified:
            prompt += ("\n\nThis run did NOT pass its check: something in it is wrong or missing, perhaps which records it "
                       "took. In hints say only how the service works for this task: which functions there are, what must be "
                       "chosen or confirmed, what order is needed. Name no record, value or count there.")
        try:
            reply = json.loads(client.decide(prompts.EXTRAS, prompt, EXTRAS_SCHEMA))
        except PolicyError:  # one lost reply: asked once more, like a decision of a run
            audit["asked"] = 2
            reply = json.loads(client.decide(prompts.EXTRAS, prompt, EXTRAS_SCHEMA))
        named = set(re.findall(r"W\d+", str(reply["extras"])))
        # A step that reached a checked part of the task is never an extra, nor the only one that carries a goal value.
        named = {r["key"] for r in rows if r["key"] in named and not r["milestone"]}
        kept = {w for r in rows if r["key"] not in named for w in normal(r["intent"] + " " + r["typed"])}
        needed = set(normal(goal)) - kept
        audit["extras"] = sorted((r["key"] for r in rows if r["key"] in named
                                  and not needed & set(normal(r["typed"]))), key=lambda k: int(k[1:]))
        audit["reason"] = "judged"
        if len(audit["extras"]) * 2 > len(rows):
            audit.update(extras=[], reason="too_many")  # not a judgement to trust
        else:
            # One name from nowhere, and none of the results is trusted: the saved changes are listed instead.
            lines, wrong = grounded(reply.get("results"), goal, rows)
            audit["results"] = "" if wrong or unverified or len(lines) > ROUTE_LINES else "\n".join(lines)
        hints, audit["dropped"] = grounded(reply.get("hints"), goal, rows)
        if unverified:
            told = without_records(hints, goal, rows)
            audit["dropped"], hints = audit["dropped"] + len(hints) - len(told), told
        audit["hints"] = "\n".join(hints[:HINT_LINES])
    except Exception as exc:  # noqa: BLE001 - the memory works without it
        audit["reason"] = type(exc).__name__
    session = getattr(client, "chat_url", None) or getattr(getattr(client, "_inner", client), "stateless_session", None)
    audit.update(seconds=round(time.monotonic() - start, 3), tokens=tokens(client.usage()),
                 session=digest(session) if session else None)
    return audit


def website_route(events, goal="", extras=frozenset()):
    """What the website run reached: each change the server saved (or milestone), in order, with every record it
    named and every value it entered or chose for it. How the website got there is in the steps, not here."""
    items = website_rows(events)
    anchors = [i for i, r in enumerate(items) if r["saved"] or r["milestone"]]
    if not anchors:
        return None
    records = {w for w in re.findall(r"[^\W_]+", goal) if w[0].isupper() or w[0].isdigit()}

    def useful(r, saving=False):
        # A saving step counts even when its screen looked unchanged (a reader's page turn): the server changed.
        return (r["kind"] in ROUTE_KINDS and r["intent"] and (saving or r["event"].get("outcome") != "unchanged")
                and not (ROUTE_LATE if saving else ROUTE_SKIP).search(r["intent"]))

    def bearing(r):
        """It enters or chooses something, or names a record of the goal; moving around the website does neither."""
        named = set(re.findall(r"[^\W_]+", r["intent"])[1:]) & records
        return r["value"] or bool(SETTING.match(r["intent"])) or bool(named)

    def phrase(r):
        text = r["intent"]
        if r["field"]:
            text += f' in "{r["field"]}"'
        if r["typed"] and r["typed"].casefold() not in text.casefold():
            text += f' "{r["typed"]}"'
        return text

    lines, refs, start = [], [], 0
    for anchor in anchors:
        steps = []
        for r in items[start:anchor]:
            if r["key"] in extras:
                continue
            if r["note"] == NO_CHANGE:
                # What was only switched for a save that changed nothing here is not a result. Typed values stay.
                while steps and not steps[-1]["typed"] and SETTING.match(steps[-1]["intent"]):
                    steps.pop()
            elif useful(r) and not r["note"]:
                steps.append(r)
        # A bulk action or a long form keeps every record and value; without any, the last steps say what it was.
        lead = [r for r in steps if bearing(r)][-ROUTE_ENTRIES:] or steps[-4:]
        if items[anchor]["key"] in extras:
            # A change the goal does not ask for. What was entered before it still belongs to the task.
            shown = [r for r in lead if r["typed"]]
        else:
            # A save the server showed only after a check belongs to the function steps before it.
            shown = [*lead, items[anchor]] if useful(items[anchor], saving=True) else lead
        start = anchor + 1
        if not shown:
            continue
        chain = []
        for text in map(phrase, shown):
            if not chain or chain[-1] != text:
                chain.append(text)
        line = " -> ".join(chain)
        # Repeated identical changes (turning pages, the same toggle) are one line with a count.
        if lines and lines[-1][0] == line:
            lines[-1][1] += 1
        else:
            lines.append([line, 1])
        refs += [r["key"] for r in shown]
    if not lines:
        return None
    text = [line + (f" (x{count})" if count > 1 else "") for line, count in lines]
    if len(text) > ROUTE_LINES:
        text = text[:ROUTE_LINES] + [f"... and {len(text) - ROUTE_LINES} more confirmed changes"]
    return Fact("website-route", "route", "demonstrated", tuple(dict.fromkeys(refs)), "\n".join(text))


def website_steps(events, extras=frozenset()):
    """How the verified website run did it, step by step (see website_rows): what it meant to do, the control it used,
    the value it typed, what the website then showed and whether the server saved a change.
    It describes the website's screens: the app's differ, so it tells what to do, not where to tap."""
    lines, refs = [], []
    for r in website_rows(events):
        e = r["event"]
        text = r["intent"] or f'{r["kind"] or ""} {r["target"]}'.strip()
        target = r["target"] or r["field"]
        if target and target.casefold() not in text.casefold():
            text += f' (control "{target[:60]}")'
        if r["typed"] and r["typed"].casefold() not in text.casefold():
            text += f' typing "{r["typed"]}"'
        before, after = e.get("before") or {}, e.get("after") or {}
        shown = [m for m in (*after.get("messages", []), *after.get("headings", []))
                 if m and m not in (*before.get("messages", []), *before.get("headings", [])) and len(m) <= 100][:2]
        if shown:
            text += " -> website showed: " + " | ".join(shown)
        if r["saved"]:
            text += " [server saved a change]"
        if r["milestone"]:
            text += f' [reached: {r["milestone"]}]'
        text += r["note"] + (EXTRA if r["key"] in extras else "")
        if lines and lines[-1][0] == text:
            lines[-1][1] += 1
        else:
            lines.append([text, 1])
        refs.append(r["key"])
    if not lines:
        return None
    text = [line + (f" (x{count})" if count > 1 else "") for line, count in lines]
    if len(text) > STEP_LINES:
        text = text[:STEP_LINES] + [f"... and {len(text) - STEP_LINES} more steps"]
    return Fact("website-steps", "steps", "demonstrated", tuple(refs), "\n".join(text))


def source_for(goal, kind, source):
    numbered = []
    selected = {}
    for key, item in source.items():
        if not re.fullmatch(("D" if kind == "docplan" else "W") + r"[1-9]\d*", key):
            raise ValueError("source mix")
        text = item if isinstance(item, str) else json.dumps(item, ensure_ascii=False, separators=(",", ":"))
        line = f"{key} {text}"
        if len("\n".join([*numbered, line])) <= MAX_SOURCE:
            numbered.append(line)
            selected[key] = item
    return selected, prompts.SOURCE.format(numbered_goal="G1 " + goal, source_kind=kind,
                                                    numbered_sanitized_source="\n".join(numbered))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def strings(values):
    return isinstance(values, list) and all(isinstance(x, str) and 0 < len(x) <= 100 for x in values)


def normal(s):
    return [str(NUMBERS.index(w)) if w in NUMBERS else str(int(Decimal(w.replace(",", "."))))
            if re.fullmatch(r"\d+(?:[.,]0+)?", w) else w for w in words(s)]


def phrases(source, refs):
    """Visible wording of the cited evidence: field labels and values, messages, headings, rows and document lines."""
    found = []
    for key in refs:
        item = source.get(key)
        if isinstance(item, str):
            found.append(item.casefold())
            continue
        for side in ("before", "after") if isinstance(item, dict) else ():
            state = item.get(side, {})
            for f in state.get("fields", []):
                found += [str(f.get(k, "")).casefold() for k in ("field", "value", "query") if f.get(k)]
            found += [str(s).casefold() for k in ("messages", "headings", "rows") for s in state.get(k, [])]
    return found


def shown(value, wording):
    """A value is supported when the cited evidence displays it. Numbers must still come from the goal."""
    v = " ".join(value.casefold().split())
    return bool(v) and not re.search(r"\d", v) and any(v == p or (len(v) >= 4 and v in p) for p in wording)


def validate_claims(node, goal, wording=()):
    fields = [node[k] for k in ("outcome", "entity", "cue")] + node["concepts"]
    for rule in node["constraints"]:
        fields += [rule[k] for k in ("when", "requirement", "remedy")]
    text = " ".join(fields + list(node["values"].values())).lower()
    require(not re.search(r"https?:|[/\\<>]|#\d|click|widget|selector|button \d|tap |menu|password|api key|"
                          r"optional|not (?:needed|required)|"
                          # "No due date is supplied" describes a missing input. Only a claim that no date is needed inverts the rule.
                          r"no (?:due )?date (?:is |was |will be )?(?:required|needed|necessary|mandatory|expected)|"
                          r"leave .{0,20}blank|skip .{0,10}date|"
                          r"without (?:a )?(?:due )?date", text), "unsafe instruction or unsupported polarity")
    goal_words = set(normal(goal))
    for word in normal(text):
        if re.match(r"\d", word) or word in ("transfer", "delete", "sell", "fridge", "litres", "cups", "kg"):
            require(word in goal_words, "invented operation, value or inspection answer")
    for key, value in node["values"].items():
        require(value.strip() and not re.search("remain|answer|balance|final", key, re.I), "empty value or answer")
        # The demonstrated setting is validated separately against selected visible evidence.
        if re.search("date|expiry|overdue", key.lower()) and value.lower() == "never overdue":
            continue
        # A label the cited evidence displays (an option, field or screen name) is not a changed goal binding.
        require(shown(value, wording) or all(w in goal_words or w + "s" in goal_words for w in normal(value)),
                "changed goal binding")
        if re.fullmatch("unit|stock_unit|quantity_unit|purchase_unit|consume_unit", key, re.I):
            unit = re.search(r"track it in (\w+)", goal, re.I)
            if unit:
                require(value.lower().rstrip("s") == unit.group(1).lower().rstrip("s"), "wrong unit")
        if re.fullmatch("name|product|product_name", key, re.I):
            name = re.search(r"create (.+?) in ", goal, re.I)
            if name:
                require(value.casefold() == name.group(1).casefold(), "wrong product")
        if re.fullmatch("location|default_location", key, re.I):
            location = re.search(r"create .+? in (\w+)", goal, re.I)
            if location:
                require(value.casefold() == location.group(1).casefold(), "wrong location")
        if re.search(r"quantity|amount", key, re.I) and not re.search(r"unit|name", key, re.I):
            nums = re.findall(r"\d+", " ".join(normal(goal)))
            op = (key + " " + node["outcome"]).lower()
            if len(nums) == 2 and (("purchase" in op) != ("consume" in op)):
                expected = nums[0 if "purchase" in op else 1]
                require(expected in normal(value), "quantity belongs to a different operation")


def validate(raw, goal, source):
    require(isinstance(raw, dict) and set(raw) == {"nodes"} and isinstance(raw["nodes"], list)
            and len(raw["nodes"]) <= 24, "invalid plan")
    nodes, seen, omitted, first = {}, set(), [], ""
    for n in raw["nodes"]:
        # A malformed structure rejects the whole plan.
        require(isinstance(n, dict) and set(n) == NODE and isinstance(n["constraints"], list), "node shape")
        require(all(isinstance(n[k], str) and len(n[k]) <= 300 for k in ("id", "entity", "outcome", "cue"))
                and n["id"] and n["outcome"] and n["id"] not in seen, "node ID or outcome")
        require(strings(n["concepts"]) and strings(n["requires"]) and isinstance(n["values"], dict)
                and all(isinstance(v, str) for v in n["values"].values()), "invalid node values")
        for r in n["constraints"]:
            require(isinstance(r, dict) and set(r) == RULE and r["strength"] in ("explicit", "demonstrated", "uncertain")
                    and all(isinstance(r[k], str) for k in ("when", "requirement", "remedy")), "constraint shape")
        seen.add(n["id"])
        # An unsupported claim removes only its own node, with a recorded reason.
        try:
            cited = []
            for claim in [n, *n["constraints"]]:
                refs = claim["evidence_ids"]
                require(strings(refs) and refs and set(refs) <= {"G1", *source}, "missing or fabricated citation")
                cited += refs
            validate_claims(n, goal, phrases(source, cited))
        except ValueError as exc:
            omitted.append(f"node {n['id']}: {exc}")
            first = first or str(exc)
            continue
        nodes[n["id"]] = n
    if not nodes and omitted:
        raise ValueError(first)
    # A dependency on a removed node is dropped. A dependency on a node that never existed is invented structure.
    require(all(set(n["requires"]) <= seen for n in nodes.values()), "missing or cyclic dependency")
    needs = {k: set(n["requires"]) & set(nodes) for k, n in nodes.items()}
    resolved = set()
    while len(resolved) < len(nodes):
        ready = {key for key, need in needs.items() if need <= resolved}
        require(ready - resolved, "missing or cyclic dependency")
        resolved.update(ready)
    facts = []
    for node in nodes.values():
        for claim in [node, *node["constraints"]]:
            if claim.get("strength") == "uncertain":
                omitted.append("uncertain")
                continue
            refs = {k: source[k] for k in claim["evidence_ids"] if k in source}
            label = json.dumps({k: v for k, v in claim.items() if k not in ("constraints", "evidence_ids")}).lower()
            found = list(ground(refs, label, goal))
            if not found:
                omitted.append("goal_only_or_unsupported")
            facts.extend(found)
    unique = {}
    for f in facts:
        if f.id not in unique or f.strength == "explicit" and len(f.evidence_ids) >= len(unique[f.id].evidence_ids):
            unique[f.id] = f
    for node in nodes.values():
        if any(v.lower() == "never overdue" for v in node["values"].values()):
            require("date-choice" in unique and unique["date-choice"].remedy, "undemonstrated value")
    return [asdict(f) for f in unique.values()], omitted


def ground(refs, label, goal):
    """Discard free-form paraphrases. A citation is a proposal to check, never proof."""
    for k, item in refs.items():
        if isinstance(item, str) and "product" in label and "purchase" in goal.lower() and re.search(
                r"add new products on the fly while recording a purchase", item, re.I):
            yield Fact("inline-product", "purchase", "demonstrated", (k,))
    events = sorted(((k, e) for k, e in refs.items() if isinstance(e, dict) and not e["error"]),
                    key=lambda pair: int(pair[0][1:]))
    if "purchase" in goal.lower() and re.search(r"date|overdue|expir", label):
        required, chosen, confirmed = "", "", ""
        for k, e in events:
            if e["context"] != "purchase" or e["outcome"] in ("refused", "failed"):
                continue
            after = e["after"]
            if not required and (any(re.fullmatch(r"(?:a )?due date is required[.!]?|please select a due date[.!]?", m, re.I)
                    for m in after["messages"]) or any(f.get("required") and "due date" in f["field"].lower()
                                                        for f in after["fields"])):
                required = k
            if e["outcome"] in ("selected", "confirmed", "changed") and (
                any("date" in f["field"].lower() and f.get("value", "").casefold() == "never overdue"
                    for f in after["fields"]) or
                any(f["field"].lower() == "never overdue" and (f.get("checked") or f.get("selected"))
                    for f in after["fields"])):
                chosen = k
            if chosen and e["outcome"] == "confirmed":
                confirmed = k
        if required or chosen:
            yield Fact("date-choice", "purchase", "explicit" if required else "demonstrated",
                       tuple(dict.fromkeys(filter(None, (required, chosen, confirmed)))), "Never overdue" if chosen else "")
    if re.search("participant|split", label) and "split" in goal.lower():
        errors = [k for k, e in events if e["context"] == "split" and e["outcome"] == "blocked"
                  and any("participant" in m.lower() for m in e["after"]["messages"])]
        confirmed = [k for k, e in events if e["context"] == "split" and e["outcome"] == "confirmed"
                     and sum(f.get("checked") is True and f.get("group", "").lower() in ("split", "participants")
                             for f in e["before"]["fields"]) >= 2]
        if errors and confirmed and int(errors[0][1:]) < int(confirmed[-1][1:]):
            yield Fact("split-members", "split", "demonstrated", (errors[0], confirmed[-1]))


def write_failed(event):
    """An explicit refusal overrides navigation and positive keywords in the same notice."""
    return any(WRITE_FAILURE.search(msg) for msg in event["after"].get("messages", ()))


def succeeded(e):
    """A confirmed save, or a new success message that is not a requirement (the form may reset at once)."""
    action = e.get("action", {})
    if (write_failed(e) or action.get("kind") == "press" and action.get("key") != "Enter"
            or action.get("kind") == "type" and not action.get("submit")):
        return False
    if e.get("outcome") == "confirmed":
        return True
    new = set(e["after"].get("messages", [])) - set(e["before"].get("messages", []))
    return any(DONE.search(m) and not NEEDS.search(m) for m in new)


def abandons_form(event):
    action = event.get("action", {})
    return action.get("kind") == "back" or bool(
        re.match(r"^\s*(?:cancel|discard|back|close)\b", action.get("target", ""), re.I)
    )


def form_events(events, index, context, first_step):
    """Follow a form until a missing observation, an exit, or an explicit abandonment."""
    for step, (key, event) in enumerate(events[index:], first_step):
        if int(key[1:]) != step or event["context"] != context or abandons_form(event):
            break
        yield key, event
        if event["after"].get("area") != context:
            break


def latest_requirement_episode(events, index, context, message):
    """Trace the visible requirement back within its current uninterrupted form."""
    chosen = events[index][0]
    shown_at = chosen
    for step, (key, event) in enumerate(reversed(events[:index]), 1):
        if (int(key[1:]) != int(chosen[1:]) - step or event["context"] != context
                or event["after"].get("area") != context or abandons_form(event)
                or saved(event)
                or message not in event["after"].get("messages", ())):
            break
        shown_at = key
        if message not in event["before"].get("messages", ()):
            break
    return shown_at


def resolved_requirement(event, goal_words):
    """Keep a requirement that the action visibly resolved, with a remedy only for a named choice."""
    before, after = event["before"], event["after"]
    cleared = {m for m in before.get("messages", ()) if NEEDS.search(m)} - set(after.get("messages", ()))
    action = event.get("action", {})
    target, kind = action.get("target", ""), action.get("kind")
    if len(cleared) != 1 or not target or after.get("area") != event["context"]:
        return None
    message = next(iter(cleared))
    if re.search(r"\b(?:optional|not (?:necessarily )?required|no .+ required)\b", message, re.I):
        return None
    if kind == "type":
        # A typed value can be private or incidental. Cite the field and the cleared warning only.
        fields = [f for f in before.get("fields", ()) if f.get("field") == target]
        needed = set(words(message)) - STOP
        known_input = action.get("input", "")
        if (not needed or not needed <= set(words(target)) or len(fields) != 1
                or not fields[0].get("required") or fields[0].get("value") != "" or action.get("submit")
                or event["outcome"] != "changed" or known_input and set(normal(known_input)) <= goal_words):
            return None
        return message, ""
    if kind == "click" and not any(f.get("field") == target and (f.get("checked") is True or f.get("selected"))
                                   for f in after.get("fields", ())):
        return None
    if kind not in ("click", "select"):
        return None
    remedy = action.get("option") or target
    if all(w in goal_words or w + "s" in goal_words for w in normal(remedy)):
        return None
    return message, remedy


def extract(source, goal, extras=(), results="", hints="", unverified=False):
    """Deterministic facts from a verified website run, independent of the compiler's wording.

    `results`: the end results (goal_extras) in place of the list of saved changes. `hints`: what the website run found
    out, for the app. `unverified`: the website run did not
    pass its check, so nothing it did is a result or a hint; only what it found out and its steps are kept, and marked so.

    A requirement message that one explicit choice cleared, followed by a confirmed save in the same form, is a
    required choice. Two messages cleared by one action are ambiguous. A remedy the goal already states is dropped."""
    events = ordered_events(source)
    if unverified:
        steps = website_steps(events)
        if not steps:
            return []
        told = [Fact("website-hints", "unverified-hints", "demonstrated", steps.evidence_ids, hints)] if hints else []
        return [*told, replace(steps, operation="unverified-steps")]
    # Failed actions left the screen as it was: their absence is not a gap in what the website did.
    failed = frozenset(int(k[1:]) for k, e in source.items() if isinstance(e, dict) and re.fullmatch(r"W\d+", k)
                       and k not in dict(events))
    goal_words = set(normal(goal))
    found = {}
    for index, (key, e) in enumerate(events):
        resolved = resolved_requirement(e, goal_words)
        if not resolved:
            continue
        message, remedy = resolved
        context = e["context"]
        confirm = ""
        for k, later in form_events(events, index + 1, context, int(key[1:]) + 1):
            if message in later["before"].get("messages", ()):
                break
            if succeeded(later):
                confirm = k
                break
            if message in later["after"].get("messages", ()):
                break
        if not confirm:
            continue
        shown_at = latest_requirement_episode(events, index, context, message)
        slug = "-".join(w for w in words(message) if w not in STOP)[:40]
        fid = f"required-choice:{context}:{slug}"
        found.setdefault(fid, Fact(fid, context, "explicit", tuple(dict.fromkeys((shown_at, key, confirm))),
                                   remedy, message))
    for kind, ref, label in discover_entries(events, goal):
        fid = f"semantic-entry:{kind}:{ref}"
        found[fid] = Fact(fid, f"entry-{kind}", "demonstrated", (ref,), label)
    for ref, event in events:
        action = event.get("action") or {}
        record, change = action.get("semantic_record"), action.get("semantic_change")
        if not isinstance(record, str) or not isinstance(change, dict) or action.get("kind") != "click":
            continue
        if record != " ".join(words(record)) or not 4 <= len(record) <= 96 or len(record.split()) < 2:
            continue
        if f" {record} " not in f" {' '.join(words(goal))} ":
            continue
        key = tuple(str(change.get(k, "")) for k in ("control", "before", "after"))
        candidates = {
            ("recipe-row", "filled", "new_blank"): ("recipe-row", "Add another ingredient row", r"\b(?:ingredients?|create|edit|update)\b"),
            ("tag-editor", "closed", "open"): ("tag-editor", "Open the tag editor", r"\btags?\b"),
            ("mark-read", "mark-read", "mark-unread"): ("archive-record", "Mark as read", r"\b(?:archive|as read)\b"),
            ("archive", "archive", "unarchive"): ("archive-record", "Archive", r"\barchive\b"),
        }
        if key == ("menu-function", "menu", "invoked"):
            # The verified label is the function; it is kept only when it is a safe, goal-related function phrase.
            label = action.get("target", "")
            if label and menu_function(label, goal) == " ".join(words(label)):
                fid = f"semantic-record:record-function:{digest([record, label.casefold()])[:12]}"
                found.setdefault(fid, RecordFact(fid, "record-function", "demonstrated", (ref,), label, record=record))
            continue
        if key in candidates:
            operation, label, scope = candidates[key]
            if re.search(scope, goal, re.I):
                fid = f"semantic-record:{operation}:{digest(record)[:12]}"
                found.setdefault(fid, RecordFact(fid, operation, "demonstrated", (ref,), label, record=record))
    found.update({f.id: f for f in form_fields(events, goal_words)})
    found.update({f.id: f for f in drafts(events, goal)})
    found.update({f.id: f for f in routes(events)})
    found.update({data["id"]: Submission(**data) for data in submissions(events, goal)})
    found.update({f.id: f for f in workflow_facts(events, goal)})
    # Never turn a partial set of confirmed records into permission to advance a batch.
    # This also covers a single missing prerequisite and repeated writes filtered as ambiguous.
    if bulk := found.get("list-shortcut"):
        before = int(bulk.evidence_ids[0][1:])
        if any(e.get("action", {}).get("count_receipt") and int(k[1:]) < before and "submission:" + k not in found
               for k, e in events):
            del found["list-shortcut"]
    found.update({f.id: f for f in stock_workflow_facts(events, goal)})
    found.update({f.id: f for f in record_choices(events, goal)})
    found.update({f.id: f for f in draft_fields(events, goal)})
    found.update({f.id: f for f in list_work(events, goal)})
    itinerary = transaction_order(events)
    if itinerary:
        found[itinerary.id] = itinerary
    found.update({f.id: f for f in shared_fields(events)})
    found.update({f.id: f for f in batch_steps(events, goal, failed)})
    found.update({f.id: f for f in repeated_tag_edits(events, goal)})
    for controls, refs, entry in completed_editors(events):
        key = "editor-form:" + digest(sorted(controls))[:16]
        found.setdefault(key, EditorFact(key, "editor", "demonstrated", refs, controls=controls))
        if entry:
            control, step = entry
            key = "editor-entry:" + control[:16]
            found.setdefault(key, EditorFact(key, "editor", "demonstrated", (step, *refs), controls=(control,)))
    extras = frozenset(extras)
    # A fact that rests on such a step alone would carry the extra out by itself.
    found = {k: f for k, f in found.items() if not (extras and set(f.evidence_ids) <= extras)}
    if route := website_route(events, goal, extras):
        # One line per saved change made the app agent repeat the website's way, song by song (sub-b, 2026-12-22).
        found[route.id] = replace(route, operation="results", remedy=results) if results else route
    if steps := website_steps(events, extras):
        found[steps.id] = steps
        if hints:
            found["website-hints"] = Fact("website-hints", "hints", "demonstrated", steps.evidence_ids, hints)
    return list(found.values())


FORMS = ("create", "purchase", "consume", "inventory", "transfer", "split")


def batch_steps(events, goal, failed=frozenset()):
    """A bulk dialog may open empty. Observe row selection, a named operation and a later confirmation.
    An unseen step ends the dialog's evidence; a failed one (`failed`: removed, it changed nothing) does not."""
    start, context, selections, chosen = "", "", [], None
    operations = []
    group_selected, previous = False, None
    for key, event in events:
        if previous is not None and not set(range(previous + 1, int(key[1:]))) <= failed:
            start = ""
        previous = int(key[1:])
        action = event.get("action", {})
        kind = action.get("kind")
        label = action.get("target", "").strip().casefold()
        if label == "bulk edit" and kind == "click" and event.get("outcome") == "changed":
            start, context, selections, chosen = key, event["context"], [], None
            group_selected = False
            continue
        if not start or context != event["context"] or kind == "back" or label in ("cancel", "discard", "close"):
            start = ""
            continue
        if kind == "click" and "checked_now" in action:
            group_selected = bool(action["checked_now"] and action.get("selected_group"))
            if not action["checked_now"] or not action.get("multi_checked"):
                selections.clear()
            if action["checked_now"]:
                selections.append(key)
        if kind == "select":
            option = action.get("option", "").strip().casefold()
            chosen = (key, option) if option in ("add tags", "mark as read", "mark as unread", "archive", "delete") else None
        if kind == "click" and label == "confirm":
            if chosen and (group_selected or len(selections) >= 2) and event.get("outcome") == "changed":
                operations.append((context, chosen[1], (start, *selections, chosen[0], key)))
            selections, chosen, group_selected = [], None, False
    if not operations or not re.search(r"\b(?:each|every|all)\b", goal, re.I):
        return
    for context, option, ids in operations:
        if context != "other":
            yield Fact("batch:bulk edit", context, "demonstrated", ids, "Bulk edit")
            break
    # The same intent can be demonstrated by an individual edit or by a filtered batch.
    if (re.search(r"\b(?:every|all|each)\s+untagged\s+bookmarks?\b", goal, re.I)
            and re.search(r"\btag\b", goal, re.I)):
        by_key = dict(events)
        for ctx, op, ids in operations:
            key = "W" + str(int(ids[0][1:]) - 1)
            prior = by_key.get(key, {})
            if (ctx == "bookmarks" and op == "add tags" and prior.get("context") == "bookmarks"
                    and prior.get("outcome") == "changed" and prior["action"].get("kind") == "click"
                    and prior["action"].get("target", "").casefold() == "untagged"):
                yield Fact("empty-tags", "bookmarks", "demonstrated", (key, *ids), "Untagged")
                return
    if not re.search(r"\b(?:unread|read[- ]later)\b", goal, re.I) or not re.search(r"\btags?\b", goal, re.I):
        return
    tagged = next((ids for ctx, op, ids in operations if ctx == "bookmarks" and op == "add tags"), None)
    read = next((ids for ctx, op, ids in operations if ctx == "bookmarks" and op == "mark as read"), None)
    status = read or next((ids for ctx, op, ids in operations
                           if ctx == "bookmarks" and op == "mark as unread"), None)
    if not tagged or not status:
        return
    tag_first = bool(read and int(tagged[-1][1:]) < int(read[1][1:]))
    kind = "tag-before-read" if tag_first else "separate-edits"
    ids = tuple(dict.fromkeys((*tagged, *status)))
    inputs = [(k, e["action"].get("input", "")) for k, e in events
              if int(tagged[-2][1:]) < int(k[1:]) < int(tagged[-1][1:])
              and e["action"].get("kind") == "type"
              and re.fullmatch(r"tags?(?: names?)?[. …]*", e["action"].get("target", ""), re.I)]
    # Keep the same shared tag evidence whether the website edited tags first or last.
    if (read and len(inputs) == 1 and re.fullmatch(r"[\w-]+", inputs[0][1])
            and sum(op == "add tags" for _, op, _ in operations) == 1
            and re.search(r"""['"]""" + re.escape(inputs[0][1]) + r"""['"]""", goal)):
        yield RecordFact(kind, "bookmarks", "demonstrated", (*ids, inputs[0][0]), value=inputs[0][1])
    else:
        yield Fact(kind, "bookmarks", "demonstrated", ids)

    # The criterion must be explicit in the public goal. No website row or tag list transfers.
    archive = next((refs for ctx, op, refs in operations if ctx == "bookmarks" and op == "archive"), None)
    criterion = re.search(
        r"""\barchive (?:the )?(?:ones|bookmarks?) (?:that (?:also )?(?:carry|have)|with) """
        r"""(?:the )?tag ['"]([\w-]+)['"]\s*[.!]?\s*$""", goal, re.I)
    if (archive and criterion and read and len(re.findall(r"\barchive\b", goal, re.I)) == 1
            and not re.search(r"\b(?:never|except|don't|not)\b", goal, re.I)):
        yield Fact("archive-tag", "bookmark-detail", "demonstrated", archive, criterion[1])


def repeated_tag_edits(events, goal):
    """Learn a list prerequisite from repeated blank-to-filled edits, never an unseen filter."""
    if not re.search(r"\b(?:every|all|each)\s+untagged\s+bookmarks?\b", goal, re.I):
        return

    def tags(view):
        fields = [f for f in view.get("fields", ()) if f.get("field", "").casefold() == "tags"]
        return fields[0].get("value") if len(fields) == 1 else None

    evidence = []
    for i, (start, opened) in enumerate(events):
        if (opened["context"] != "bookmarks" or opened["after"].get("area") != "bookmark-edit"
                or opened.get("action", {}).get("kind") != "click" or tags(opened["after"]) != ""):
            continue
        edit = ""
        for offset, (key, event) in enumerate(events[i + 1:], 1):
            if int(key[1:]) != int(start[1:]) + offset:
                break  # Excluded failures and login interruptions break the evidence chain.
            action = event.get("action", {})
            if event["context"] != "bookmark-edit" or event.get("outcome") not in ("changed", "selected", "confirmed"):
                break
            if action.get("kind") == "type" and action.get("target", "").casefold() == "tags":
                if tags(event["before"]) != "" or not tags(event["after"]):
                    break
                edit = key
            if event["after"].get("area") != "bookmark-edit":
                if (edit and event["after"].get("area") == "bookmarks" and tags(event["before"])
                        and action.get("kind") == "click" and action.get("target", "").casefold() == "save"):
                    evidence.extend((start, edit, key))
                break
        if len(evidence) >= 6:
            yield Fact("empty-tags", "bookmarks", "demonstrated", tuple(evidence))
            break
    else:
        return

    # A tag value can be reused only if the website entered that goal value and
    # saved the same draft. Site membership is checked locally against the live URL.
    seen = set()
    for i, (key, event) in enumerate(events):
        action = event.get("action", {})
        tag = action.get("input", "")
        if (event["context"] != "bookmark-edit" or action.get("kind") != "type"
                or action.get("target", "").casefold() != "tags" or action.get("submit")
                or tags(event["before"]) != "" or tags(event["after"]) != tag
                or not in_goal(tag, goal) or not re.fullmatch(r"[\w-]+", tag)
                or tag in seen or event.get("outcome") != "changed"):
            continue
        for offset, (end, follow) in enumerate(events[i+1:], 1):
            click = follow.get("action", {})
            if (int(end[1:]) != int(key[1:]) + offset or follow["context"] != "bookmark-edit"
                    or tags(follow["before"]) != tag or click.get("kind") != "click"
                    or follow.get("outcome") not in ("changed", "selected", "confirmed")):
                break
            if follow["after"].get("area") == "bookmarks" and click.get("target", "").casefold() == "save":
                yield RecordFact("tag-value:" + key, "bookmark-edit", "demonstrated", (key, end),
                                 "Tags", value=tag)
                seen.add(tag)
                break
            if tags(follow["after"]) != tag:
                break


def shared_fields(events):
    """For unfamiliar clients transfer only co-edited field labels, never their values or a page instruction."""
    context, fields, previous = "", {}, 0
    for key, event in events:
        action = event.get("action", {})
        label = action.get("target", "").strip()
        area = event["context"]
        step = int(key[1:])
        if area != context or area in FORMS or area in ("edit", "shopping") or step != previous + 1:
            fields = {}
        context, previous = area, step
        if area in FORMS or area in ("edit", "shopping"):
            continue
        if action.get("kind") == "click" and re.fullmatch(r"save(?: and close)?|update|confirm", label, re.I):
            if len(fields) >= 2 and saved(event):
                names = sorted(fields)[:4]
                yield Fact("shared-fields:" + "-".join(names), area, "demonstrated",
                           tuple(fields[n] for n in names) + (key,), ", ".join(names))
            fields = {}
            continue
        if (event["after"].get("area", area) != area or action.get("kind") in ("back", "wait")
                or re.fullmatch(r"cancel|discard|back|close", label, re.I)):
            fields = {}
            continue
        if not re.fullmatch(r"[a-zA-Z]+(?: [a-zA-Z]+){0,2}", label) or not set(words(label)) <= WORDS:
            continue
        # A selected record, link, page title or modal text cannot qualify as an editable field.
        old = [f for f in event["before"].get("fields", []) if f.get("field") == label]
        new = [f for f in event["after"].get("fields", []) if f.get("field") == label]
        if len(old) != 1 or len(new) != 1:
            continue
        attr = "checked" if action.get("kind") == "click" else "value"
        if action.get("kind") in ("select", "type", "click") and attr in old[0] and attr in new[0] and old[0][attr] != new[0][attr]:
            fields[label.lower()] = key


def linked_edit(goal, key, event, end, saved_event):
    """Bind the public field to a public record only when it survives up to submission."""
    action = event["action"]
    field = action["target"]
    value = action.get("input") or action.get("option") or ""

    name = field_value(event["before"], "Name")
    if not all(in_goal(text, goal) for text in (name, value)):
        return None
    if (sum(f.get("field") == field for f in event["before"].get("fields", ())) != 1
            or field_value(event["before"], field) == value
            or any(field_value(view, "Name") != name or field_value(view, field) != value
                   for view in (event["after"], saved_event["before"]))):
        return None
    return RecordFact(f"record-edit:{key}", "edit", "demonstrated", (key, end), field, record=name, value=value)


def draft_fields(events, goal):
    """Bind named draft fields across a contiguous, successful form. Never retain an inferred amount."""
    edits = {}
    for i, (start, event) in enumerate(events):
        action, op = event.get("action", {}), event["context"]
        field = action.get("target", "")
        supplied = action.get("option") or action.get("input")
        private = action.get("unlisted_amount") and field.casefold() in ("amount", "price", "payment", "total", "quantity")
        if not private and not (op == "create" and field in ("Name", "Default location", "Quantity unit stock")
                and action.get("kind") in ("type", "select") and supplied
                and (in_goal(supplied, goal) or in_goal(supplied + "s", goal))):
            continue
        record = field_value(event["after"], "Name")
        if not private and (not in_goal(record, goal) or field_value(event["after"], field) != supplied):
            continue
        for offset, (end, later) in enumerate(events[i+1:], 1):
            act = later.get("action", {})
            if (later["context"] != op or int(end[1:]) != int(start[1:]) + offset
                    or act.get("kind") == "back" or act.get("target", "").casefold() in ("back", "cancel", "discard")
                    or act.get("target") == field and act.get("kind") in ("type", "select")):
                break
            if not private and (field_value(later["before"], "Name") != record or
                                field_value(later["before"], field) != supplied):
                break
            if act.get("kind") != "click" or not re.match(r"^(?:save|confirm|update|ok|submit)\b",
                                                          act.get("target", ""), re.I):
                continue
            if succeeded(later):
                if private:
                    yield Fact(f"lookup:{start}", op, "demonstrated", (start, end), field)
                else:
                    key = (record.casefold(), field)
                    edits[key] = None if key in edits else RecordFact(
                        f"draft:{start}", op, "demonstrated", (start, end), field, record=record, value=supplied)
            break
    yield from (fact for fact in edits.values() if fact)


def record_choices(events, goal):
    """Learn a named setting on unfamiliar forms without adding an application vocabulary."""
    choices = {}
    for i, (key, event) in enumerate(events):
        action = event.get("action", {})
        target = action.get("target", "")
        if (action.get("kind") != "select" or event["context"] != "other"
                or not re.fullmatch(r"[\w -]{1,36}", target) or not in_goal(target, goal)
                or target.casefold() in ("name", "title") or not action.get("option")):
            continue
        # Preserve the exact form, name and value through Save, including intermediate events.
        name = field_value(event["before"], "Name")
        if not in_goal(name, goal) or field_value(event["before"], target) != "":
            continue
        for offset, (end, later) in enumerate(events[i+1:], 1):
            act = later.get("action", {})
            if (int(end[1:]) != int(key[1:]) + offset or later["context"] != event["context"]
                    or act.get("kind") == "back" or act.get("target", "").casefold() in ("cancel", "back", "discard")
                    or field_value(later["before"], "Name") != name
                    or field_value(later["before"], target) != action["option"]):
                break
            if act.get("kind") == "click" and re.fullmatch(r"save|confirm|update", act.get("target", ""), re.I):
                if saved(later) and linked_edit(goal, key, event, end, later):
                    identity = (name.casefold(), target.casefold())
                    choices[identity] = (None if identity in choices else RecordFact(
                        f"record-choice:{key}", "other", "demonstrated", (key, end), target,
                        record=name, value=action["option"]))
                break
    yield from (fact for fact in choices.values() if fact)


def transaction_order(events):
    """Show the order of verified form types once, without authorizing financial actions."""
    forms, refs, splits = [], [], []
    previous = None
    for index, (key, event) in enumerate(events):
        if previous is not None and int(key[1:]) != previous + 1:
            return None
        previous = int(key[1:])
        if event["context"] != "transaction":
            splits.clear()
            continue
        action = event["action"]
        if action.get("kind") == "back" or action.get("target", "").casefold() in ("cancel", "discard"):
            return None
        if action.get("kind") != "click":
            continue
        if action.get("added_split"):
            splits.append(key)
        if action.get("target") != "Submit":
            continue
        form = action.get("saved_form")
        evidence = [*splits, key]
        if not form and action.get("pending_form") and index + 1 < len(events):
            end, later = events[index + 1]
            following = later["action"]
            if (int(end[1:]) == previous + 1 and later["context"] == "transaction"
                    and following.get("kind") == "wait"
                    and following.get("delayed_receipt") == action["pending_form"]):
                form = action["pending_form"]
                evidence.append(end)
        if form not in ("withdrawal", "deposit", "transfer"):
            return None
        forms.append(("split " if splits else "") + form)
        refs.extend(evidence)
        splits.clear()
    if 2 <= len(forms) <= 8 and not splits:
        return Fact("transaction-order", "transaction", "demonstrated", tuple(refs), " then ".join(forms))
    return None


def individual_purchases(events, entry):
    """Two consecutive list-to-form-to-list cycles can justify checking for a native list shortcut."""
    ids = []
    opened = ""
    previous = int(entry[1:])
    for key, event in events:
        step = int(key[1:])
        if step != previous + 1:
            break
        previous = step
        act = event["action"]
        target = act.get("target", "").casefold()
        if act["kind"] == "back" or target in ("cancel", "discard", "back", "close"):
            break
        area = event["context"]
        after = event["after"].get("area")
        if not opened:
            if area != "shopping":
                break
            if (act["kind"] == "click" and target == "add this item to stock" and after == "purchase"
                    and event["outcome"] == "changed"):
                opened = key
            elif ids or after != "shopping":
                break
        elif area != "purchase":
            break
        elif after != "purchase":
            if (after != "shopping" or act["kind"] != "click" or target not in ("ok", "save", "purchase")
                    or event["outcome"] not in ("changed", "confirmed")):
                break
            ids.extend((opened, key))
            if len(ids) == 4:
                return Fact("list:entries", "shopping", "demonstrated", (entry, *ids), "Add this item to stock")
            opened = ""


def list_work(events, goal):
    """Transfer a verified list workflow, including an extra manual entry following automatic population."""
    if not re.search(r"\bshopping list\b", goal, re.I) or not re.search(r"\b(?:buy|purchase)\b", goal, re.I):
        return
    populate = extra = entry = ""
    for index, (key, event) in enumerate(events):
        action = event.get("action", {})
        label = action.get("target", "").casefold()
        if action.get("kind") == "click" and event.get("outcome") == "changed":
            if label == "put missing products on shopping list":
                populate, extra, entry = key, "", ""
            if label == "shopping list" and event["after"].get("area") == "shopping":
                entry = key
                repeated = individual_purchases(events[index+1:], entry)
                if repeated:
                    yield repeated
        if event["context"] != "shopping" or not entry:
            continue
        if populate and label == "amount" and action.get("unlisted_amount") and index+1 < len(events):
            end, submit = events[index+1]
            if (int(end[1:]) == int(key[1:])+1 and submit["context"] == "shopping"
                    and submit["action"].get("kind") == "click" and submit["action"].get("target", "").casefold() == "save"
                    and submit.get("outcome") in ("changed", "confirmed")
                    and any(f.get("field") == "Amount" for f in submit["before"].get("fields", ()))
                    and not any(f.get("field") == "Amount" for f in submit["after"].get("fields", ()))):
                extra = end
                yield Fact("list:check", "shopping", "demonstrated", (populate, entry, key, end), "Check omissions")
        if (label == "add all list items to stock" and action.get("kind") == "click"
                and event["after"].get("area") == "purchase" and event.get("outcome") == "changed"):
            # Use the bulk route only if at least two submissions were visible in this one batch.
            submitted = []
            for offset, (end, later) in enumerate(events[index+1:], 1):
                if int(end[1:]) != int(key[1:])+offset or later["context"] != "purchase":
                    break
                act = later.get("action", {})
                if act.get("kind") == "back" or act.get("target", "").casefold() in ("cancel", "back", "discard"):
                    break
                if (act.get("kind") == "click" and act.get("target", "").casefold() in ("ok", "save", "purchase")
                        and later.get("outcome") in ("changed", "confirmed")):
                    submitted.append(end)
                    if later["after"].get("area") == "shopping" and len(submitted) >= 2:
                        yield Fact("list:purchase", "shopping", "demonstrated",
                                   tuple(x for x in (entry, extra, key, *submitted) if x), "Purchase all items")
                        return


def workflow_facts(events, goal):
    """Require a visible change after each demonstrated operation. Keep field names, never inspected totals."""
    changes, stock_counts = [], []
    for i, (key, e) in enumerate(events):
        action = e.get("action", {})
        label = action.get("target", "")
        # A visible, goal-relevant list filter or bulk action with an observed change.
        if action.get("kind") == "click" and e.get("outcome") == "changed" and e["context"] in ("bookmarks", "products"):
            label = label.strip()
            if re.fullmatch(r"(?:unread(?: bookmarks)?|untagged|read later|missing products)", label, re.I) and normal(label)[0] in normal(goal):
                yield Fact("filter:" + label.lower(), e["context"], "demonstrated", (key,), label)
            if (re.fullmatch(r"(?:bulk edit|edit selected|select all)", label, re.I)
                    and re.search(r"\b(?:each|every|all)\b", goal, re.I)
                    and any(f.get("checked") or f.get("selected") for f in e["after"].get("fields", []))):
                yield Fact("batch:" + label.lower(), e["context"], "demonstrated", (key,), label)
        if e["context"] == "inventory" and (succeeded(e) or action.get("count_receipt")):
            stock_counts.append(key)
        if e["context"] == "edit" and action.get("kind") in ("select", "type") and label:
            if not re.fullmatch(r"(?:default location|minimum stock amount)", label, re.I):
                continue
            for offset, (end, later) in enumerate(events[i+1:], 1):
                if (later["context"] != "edit" or int(end[1:]) != int(key[1:]) + offset
                        or later.get("action", {}).get("target", "").casefold() in ("cancel", "back", "discard")):
                    break
                if saved(later) and later["after"].get("area") in ("products", "inventory", "overview"):
                    bound = linked_edit(goal, key, e, end, later)
                    if bound:
                        yield bound
                    else:
                        changes.append((label, key, end))
                    break
        if e["context"] != "shopping" or action.get("kind") != "click":
            continue
        if not re.search(r"add .*below .*min|add missing products", label, re.I):
            continue
        if not re.search(r"below .*min|missing products", goal, re.I):
            continue
        if e["after"].get("rows") != e["before"].get("rows") or succeeded(e):
            yield Fact("list-shortcut", "shopping", "demonstrated", (key,), label)
    # Only retain a destination opened at the end of a verified check. Identical
    # link text elsewhere in a menu or an unchanged click is not evidence.
    if len(events) >= 2 and re.search(r"\b(?:check|inspect|verify|review)\b", goal, re.I):
        (prior, previous), (key, last) = events[-2:]
        destination = last.get("action", {}).get("target", "")
        arrived = set(last["after"].get("headings", [])) - set(last["before"].get("headings", []))
        if (destination in arrived and destination.casefold() in ("stock entries", "stock overview")
                and last.get("action", {}).get("kind") == "click" and last.get("outcome") == "changed"
                and previous.get("outcome") in ("confirmed", "changed")
                and previous.get("action", {}).get("kind") == "click"
                and previous["action"].get("target", "").casefold() == "mark as opened"
                and re.search(r"\bopened\b", goal, re.I)):
            yield Fact("inspect:opened", "overview", "demonstrated", (prior, key), destination)
        if (destination in arrived and destination.casefold() in ("stock entries", "stock overview")
                and last.get("action", {}).get("kind") == "click" and last.get("outcome") == "changed"
                and int(key[1:]) == int(prior[1:]) + 1 and previous["context"] in ("consume", "purchase", "transfer")
                and previous.get("action", {}).get("kind") == "click" and succeeded(previous)):
            proof = receipt(previous, previous["context"])
            if proof and in_goal(proof[0], goal):
                yield RecordFact("inspect:after-save", previous["context"], "demonstrated", (prior, key),
                                 destination, record=proof[0])
    if len(stock_counts) > 1:
        yield Fact("multiple-records", "inventory", "demonstrated", tuple(stock_counts))
    if changes:
        fields = list(dict.fromkeys(change[0] for change in changes))
        yield Fact("edit-fields", "edit", "demonstrated",
                   tuple(dict.fromkeys(k for _, start, end in changes for k in (start, end))), ", ".join(fields))


def stock_workflow_facts(events, goal):
    """Learn confirmed form dependencies without transferring any selected field values."""
    choices = {}
    previous_step, previous_area = 0, ""
    moved = None
    last_write = ""
    for key, event in events:
        step, context = int(key[1:]), event["context"]
        action, after = event.get("action", {}), event["after"]
        kind, label = action.get("kind"), action.get("target", "").casefold()
        if step != previous_step + 1:
            choices.clear()
            moved, last_write = None, ""
        if context != previous_area or abandons_form(event):
            choices.clear()
        previous_step, previous_area = step, after.get("area", "")
        if label == "undo" and kind == "click":
            moved, last_write = None, ""
        field = {"transfer": "to location", "consume": "location"}.get(context)
        allowed = ("default location", "quantity unit stock") if context == "create" else (field,)
        if kind in ("type", "select") and label in allowed:
            choices.pop(label, None)
            if kind == "select" and (event["outcome"] == "selected" or field and event["outcome"] == "changed"):
                choices[label] = key, action.get("option", "")
        if context == "create" and saved(event) and after.get("area") == "products" and len(choices) == 2:
            yield Fact("product-choices", "create", "demonstrated", (*(ref for ref, _ in choices.values()), key))
        if context in ("transfer", "consume", "purchase") and succeeded(event):
            last_write = key
            if context == "transfer":
                selected = choices.get(field)
                moved = (*selected, key, receipt(event, "transfer")) if selected and in_goal(selected[1], goal) else None
            if context == "consume" and moved and field in choices:
                ref, location = choices[field]
                move_ref, destination, move_save, transfer = moved
                if location.casefold() == destination.casefold():
                    consumed = receipt(event, "consume")
                    if not transfer or not consumed or transfer[0].casefold() == consumed[0].casefold():
                        yield Fact("use-destination", "consume", "demonstrated", (move_ref, move_save, ref, key))
                moved = None
        if kind == "click" and label == "mark as opened" and re.search(r"\bopen(?:ed)?\b", goal, re.I):
            notices = set(after.get("messages", ())) - set(event["before"].get("messages", ()))
            if any(re.match(r"Marked .+ as opened\b", notice, re.I) for notice in notices):
                last_write = key
                yield Fact("mark-open", "open", "demonstrated", (key,))
        if (last_write and last_write != key and kind == "click" and label == "stock entries"
                and re.search(r"\b(?:check|verify|inspect)\b", goal, re.I)
                and "Stock entries" in after.get("headings", ())
                and "Stock entries" not in event["before"].get("headings", ())):
            yield Fact("inspect-entries", "entries", "demonstrated", (last_write, key))
        if previous_area != context or saved(event):
            choices.clear()


def saved(event):
    """Leaving via Back or Cancel is not evidence a form was saved."""
    action = event.get("action", {})
    target = action.get("target", "")
    if write_failed(event) or re.match(r"cancel|discard|back\b", target, re.I):
        return False
    return succeeded(event) or (action.get("kind") == "click" and re.match(r"^(save|update|confirm)\b", target, re.I)
                                and event["after"].get("area") != event["context"])


def form_fields(events, goal_words=frozenset()):
    """The fields a website form needed: each cleared a requirement message, then the save left the form clean."""
    facts = []
    for index, (key, e) in enumerate(events):
        if e["context"] not in FORMS:
            continue
        context = e["context"]
        step = int(key[1:])
        if index:
            prior_key, prior = events[index - 1]
            if (int(prior_key[1:]) == step - 1 and prior["context"] == context
                    and prior["after"].get("area") == context and not abandons_form(prior)):
                continue
        needs = {message for view in ("before", "after") for message in e[view].get("messages", ())
                 if NEEDS.search(message)}
        fields, ids = [], [key]
        for later_key, later in form_events(events, index, context, step):
            gone = ({m for m in later["before"].get("messages", []) if NEEDS.search(m)}
                    - {m for m in later["after"].get("messages", []) if NEEDS.search(m)})
            target = later.get("action", {}).get("target", "")
            kind = later.get("action", {}).get("kind")
            # A field the website filled or chose on this form, or one whose entry cleared a requirement message.
            chosen = kind in ("type", "select") or kind == "click" and any(
                f.get("field") == target and (f.get("checked") is True or f.get("selected"))
                for f in later["after"].get("fields", []))
            # A record or value the goal names (a product, a location) is a choice, not a field of the form.
            named = all(w in goal_words or w + "s" in goal_words for w in normal(target))
            if (target and not named and later["after"].get("area") == context
                    and (chosen or gone & needs and kind == "click")):
                fields.append(target)
                ids.append(later_key)
            if (saved(later) and later["after"].get("area") != context
                    and not needs & set(later["after"].get("messages", []))):
                if len(dict.fromkeys(fields)) >= 2:
                    ids.append(later_key)
                    facts.append(Fact(f"form-fields:{context}", context, "demonstrated", tuple(dict.fromkeys(ids)),
                                      ", ".join(list(dict.fromkeys(fields))[:6])))
                break
    return facts


def routes(events):
    """Business areas in the order the website completed them, named by the visible control that opened each."""
    order, seen = [], set()
    for index, (key, e) in enumerate(events):
        context, target = e["after"].get("area", ""), e.get("action", {}).get("target", "")
        if context in FORMS and e["context"] != context and context not in seen and not abandons_form(e):
            completed = ""
            for end, later in form_events(events, index + 1, context, int(key[1:]) + 1):
                if saved(later):
                    completed = end
                    break
            if not completed:
                continue
            concept = (target if target and not re.fullmatch(r"add|ok|save.*|new|create|\+", target, re.I) else e["context"] if context == "create" else context)
            seen.add(context)
            order.append(Fact(f"route:{len(order) + 1}:{context}", context, "demonstrated", (key, completed), concept.capitalize()))
    return order


STOP = set("a an the is are be must required require requires please select choose enter you have to field this value "
           "valid missing cannot blank empty set of".split())


def facts_for(nodes, goal, source, events=None, extras=(), results="", hints="", unverified=False):
    """Validated compiler facts plus deterministic facts. A rejected proposal never removes a deterministic fact."""
    error, llm, omitted = "", [], []
    try:
        llm, omitted = validate({"nodes": nodes}, goal, source)
    except ValueError as exc:
        error = str(exc)
    merged = {f["id"]: f for f in llm}
    # The deterministic extractor reads every visible event; only the compiler prompt has a size limit.
    for fact in map(asdict, extract(source if events is None else events, goal, extras, results, hints, unverified)):
        same = any(f["operation"] == fact["operation"] and f.get("remedy") == fact["remedy"]
                   for f in merged.values() if f["id"] == "date-choice")
        if not same:
            merged.setdefault(fact["id"], fact)
    return list(merged.values()), omitted, error


def compile_plan(client, goal, kind, source, identity, extras=(), results="", hints="", unverified=False):
    """`extras`, `results` and `hints` (goal_extras) and `unverified` (see extract): only for the local extraction."""
    if client is None:
        start = time.monotonic()
        require(kind == "webguide" and all(re.fullmatch(r"W[1-9]\d*", k) and isinstance(e, dict)
                                            for k, e in source.items()), "local extraction requires visible website events")
        facts = [asdict(f) for f in extract(source, goal, extras, results, hints, unverified)]
        data = dict(version=VERSION, identity=identity, kind=kind, goal_sha=digest(goal), source=source, source_sha=digest(source),
                    model="local", nodes=[], omitted_ids=[], errors=[], extras=list(extras), results=results, hints=hints, unverified=unverified, facts=facts, available=bool(facts),
                    reason="available" if facts else "no_extra_fact", session=None,
                    usage=dict(calls=0, input_tokens=0, output_tokens=0), tokens=0,
                    seconds=round(time.monotonic() - start, 4))
        data["sha"] = digest(data)
        return data
    selected, prompt = source_for(goal, kind, source)
    audit = dict(version=VERSION, identity=identity, goal_sha=digest(goal), source=selected, source_sha=digest(selected),
                 prompt_sha=digest([prompts.COMPILER, prompt]), model=client.name, kind=kind,
                 omitted_ids=sorted(set(source) - set(selected)), facts=[], errors=[], available=False, nodes=[],
                 events={k: v for k, v in source.items() if isinstance(v, dict)})
    start = time.monotonic()
    failure = ""
    try:
        if selected:
            reply = json.loads(client.decide(prompts.COMPILER, prompt, SCHEMA))
            require(isinstance(reply, dict) and set(reply) == {"plan_json"} and isinstance(reply["plan_json"], str),
                    "invalid plan envelope")
            plan = json.loads(reply["plan_json"])
            # Keep the proposal even when validation rejects it, so a rejection can be audited and replayed.
            audit["proposal"] = plan
            audit["proposal_sha"] = digest(plan)
            require(isinstance(plan, dict) and set(plan) == {"nodes"} and isinstance(plan["nodes"], list), "invalid plan")
            audit["nodes"] = plan["nodes"]
    except ConfigError:
        audit["reason"] = "configuration_error"
        audit["errors"].append("compiler configuration or endpoint failure")
    except Exception as exc:
        failure = "invalid_plan" if isinstance(exc, (ValueError, TypeError, KeyError)) else "compiler_error"
        audit["errors"].append(str(exc)[:120] if type(exc) is ValueError else type(exc).__name__)
    if audit.get("reason") != "configuration_error":
        # Deterministic facts from the visible events survive a failed or rejected compiler proposal.
        facts, omissions, error = facts_for(audit["nodes"], goal, selected, audit["events"])
        if error:
            audit["errors"].append(error[:120])
            failure = failure or "invalid_plan"
        audit.update(facts=facts, omissions=omissions, available=bool(facts))
        audit["reason"] = "available" if facts else failure or "no_extra_fact"
    stateless = getattr(getattr(client, "_inner", client), "stateless_session", None)
    session = getattr(client, "chat_url", None) or stateless
    audit.update(seconds=round(time.monotonic() - start, 3), usage=client.usage(),
                 tokens=tokens(client.usage()), session=digest(session) if session else None)
    audit["sha"] = digest(audit)
    return audit


def load_plan(data, expected, identity, kind, goal):
    raw = dict(data)
    require(raw.pop("sha") == expected == digest(raw) and raw["identity"] == identity and raw["kind"] == kind
            and raw["version"] == VERSION and raw.get("goal_sha") == digest(goal)
            and raw["source_sha"] == digest(raw["source"]), "plan digest mismatch")
    facts, _, _ = facts_for(raw.get("nodes", []), goal, raw["source"], raw.get("events"), raw.get("extras", ()),
                            raw.get("results", ""), raw.get("hints", ""), raw.get("unverified", False))
    require(digest(facts) == digest(raw["facts"]), "invalid fact selection")
    return facts
