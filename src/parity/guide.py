"""The memory an app run reads: a short guide derived from the website run.

The raw website steps are a poor guide for an Android app. They name website controls
(link "Issues 1", button "Create Issue") that the app does not have, and they include steps
that did nothing: in one real run the agent clicked the comment box three times before
typing. The guide keeps only what carries over to another client of the same service:

  result   what the server must hold at the end, read from the website run's data before
           and after (for example: issues: a new entry: number=2, title="...", state="open")
  inputs   the exact values entered, with the field each went into
  plan     the steps that moved the journey forward, as intents: what was done, not where
  avoid    steps that failed or had no effect on the website, so the app agent skips them
  raw      the website steps as recorded, with the website's control names (level "raw")
  screens  the pages the website run passed, in order: where the work happens, not which
           button was pressed (/tester/demo/issues -> /tester/demo/issues/new)
  done     how the website showed that the task was done, so the app agent knows what kind
           of sign to look for before it stops

The values are stored as templates ({title}, {run_tag}), so a guide learned with one
run's values is filled with the next run's values. Its text can be edited by hand in
the memory file; the next test run uses the edited text.

How much of the guide the agent receives is the memory level, chosen per test run, so the
levels can be compared with each other:
  none    nothing: the app agent has only the goal
  raw     the website steps as recorded
  plan    inputs and plan
  full    plan plus the avoid list (the default)
  oracle  full plus the stored result. NOT a fair setting: the result is what the comparison
          checks, so an agent that reads it can adjust an option (a default the app sets
          differently) until the data matches, which hides the very difference being looked
          for. It exists only to measure that effect.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from typing import Any

from .errors import ConfigError
from .models import Observation, RunRecord
from .state import TAG_MARK
from .stopping import change_made, stores_text

# none: nothing. local: the run's own memory only (runmemory.py). raw: the website's steps as recorded. plan: the
# website's memory only. full: the website's memory and the run's own memory. oracle: full and the stored result
# (not a fair setting; it measures what knowing the result does). Local and plan exist to show where a gain of full
# comes from (2026-12-07). trail: full, and the paths through the app that reached each part in earlier runs of the same
# app version (trail.py): shown beside the controls and, for the way to a part's form, followed by the test itself.
# drive: trail, and the test also performs the values and the saving step of a recorded way (the memory drives the app;
# the agent is asked only where there is no recorded step or one did not hold).
MEMORY_LEVELS = ("none", "local", "raw", "plan", "full", "trail", "drive", "oracle")
DEFAULT_MEMORY_LEVEL = "full"
# Levels that give the exact memory (its parts, with progress) when the website run recorded what each step stored.
EXACT_LEVELS = ("plan", "full", "trail", "drive", "oracle")
# Levels at which the test keeps the run's own memory and shows it beside the elements.
RUN_MEMORY_LEVELS = ("local", "full", "trail", "drive", "oracle")
_SKIPPED_ACTIONS = ("done", "fail", "scroll", "wait", "back")  # screen mechanics, different on every client
_LINE_LIMIT = 300
_SHORTEST_VALUE = 3  # shorter values ("1", "on") would be found inside unrelated words
_TEMPLATE_PART = re.compile(r"\{\{|\}\}|\{([A-Za-z_][A-Za-z0-9_]*)\}|[{}]")


# Where the memory's DONE/NOW marks come from. actions (the default since 2026-12-08): from the agent's own steps
# (progress.py), so the website's memory is the only knowledge the agent gets. server: from reading the server after
# each step (stopping.DataWatch), which is feedback from the oracle; kept to measure its effect.
PROGRESS_SOURCES = ("actions", "server")
DEFAULT_PROGRESS = "actions"


def resolve_progress(cli_value: str | None, env: Mapping[str, str]) -> str:
    """--progress wins over PARITY_PROGRESS in .env; the default is actions."""
    value = (cli_value or env.get("PARITY_PROGRESS", "") or DEFAULT_PROGRESS).strip().lower()
    if value not in PROGRESS_SOURCES:
        raise ConfigError(f"progress must be one of {', '.join(PROGRESS_SOURCES)}; got '{value}'")
    return value


def resolve_memory_level(cli_value: str | None, env: Mapping[str, str]) -> str:
    """--memory wins over PARITY_MEMORY in .env; the default is full."""
    value = (cli_value or env.get("PARITY_MEMORY", "") or DEFAULT_MEMORY_LEVEL).strip().lower()
    if value not in MEMORY_LEVELS:
        raise ConfigError(f"memory level must be one of {', '.join(MEMORY_LEVELS)}; got '{value}'")
    return value


# ----- templates -----


def _escape(text: str) -> str:
    return text.replace("{", "{{").replace("}", "}}")


def templatize(text: str, values: Mapping[str, str]) -> str:
    """`text` as a template: literal braces doubled, each known value replaced by its {name}.

    Longer values are replaced first, so "parity-notes-3f9a01c2" becomes {repo} rather than
    "parity-notes-{run_tag}". When two names have the same value, the first one listed wins.
    """
    names: dict[str, str] = {}
    for name, value in values.items():
        if len(value) >= _SHORTEST_VALUE and _escape(value) not in names:
            names[_escape(value)] = name
    escaped = _escape(text)
    if not names:
        return escaped
    pattern = re.compile("|".join(re.escape(value) for value in sorted(names, key=len, reverse=True)))
    return pattern.sub(lambda match: "{" + names[match.group(0)] + "}", escaped)


def fill(template: str, variables: Mapping[str, str], where: str) -> str:
    """The inverse of templatize: {name} gets its value, {{ and }} become single braces."""

    def substitute(match: re.Match[str]) -> str:
        token = match.group(0)
        if token == "{{":
            return "{"
        if token == "}}":
            return "}"
        name = match.group(1)
        if name is None:
            raise ConfigError(f"{where}: a single '{token}' in a template; write {{{{ or }}}} for a literal brace")
        if name not in variables:
            raise ConfigError(f"{where}: no value for {{{name}}}; the journey's parameters changed since it was "
                              "learned, so run learn again")
        return variables[name]

    return _TEMPLATE_PART.sub(substitute, template)


# ----- the stored result, in words -----


def _value(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _fields(item: Any) -> str:
    if isinstance(item, dict):
        return ", ".join(f"{key}={_value(value)}" for key, value in item.items())
    return _value(item)


def _identity(item: Any) -> tuple[str, Any] | None:
    """An entry is recognised by its first kept field (an issue's number, a label's name)."""
    if isinstance(item, dict) and item:
        return next(iter(item.items()))
    return None


def _list_changes(label: str, before: list[Any], after: list[Any]) -> list[str]:
    remaining = list(before)
    added: list[Any] = []
    for item in after:
        if item in remaining:
            remaining.remove(item)
        else:
            added.append(item)
    removed = remaining
    lines: list[str] = []
    for new in list(added):
        identity = _identity(new)
        old = next((item for item in removed if identity is not None and _identity(item) == identity), None)
        if old is None:
            continue
        removed.remove(old)
        added.remove(new)
        changes = [f"{key} changed from {_value(old.get(key))} to {_value(value)}"
                   for key, value in new.items() if old.get(key) != value]
        lines.append(f"{label}: the entry with {identity[0]}={_value(identity[1])}: " + "; ".join(changes))
    lines += [f"{label}: a new entry: {_fields(item)}" for item in added]
    lines += [f"{label}: an entry was removed: {_fields(item)}" for item in removed]
    return lines


def describe_changes(before: Mapping[str, Any], after: Mapping[str, Any]) -> list[str]:
    """What the journey changed in the probed data, one plain line per change."""
    lines: list[str] = []
    labels = list(after) + [label for label in before if label not in after]
    for label in labels:
        old, new = before.get(label), after.get(label)
        if not isinstance(old, dict) or not isinstance(new, dict):
            continue
        old_status, new_status = old.get("status"), new.get("status")
        old_data, new_data = old.get("data"), new.get("data")
        if old_status != new_status:
            if new_status in (200, 204) and new_data is not None:
                lines.append(f"{label}: now present: {_fields(new_data)}")
            elif new_status in (200, 204):
                lines.append(f"{label}: now present")
            elif old_status in (200, 204):
                lines.append(f"{label}: no longer present")
            else:
                lines.append(f"{label}: the server answered HTTP {old_status} before and HTTP {new_status} after")
            continue
        if old_data == new_data:
            continue
        if isinstance(old_data, list) and isinstance(new_data, list):
            lines += _list_changes(label, old_data, new_data)
        elif isinstance(old_data, dict) and isinstance(new_data, dict):
            lines += [f"{label}: {key} changed from {_value(old_data.get(key))} to {_value(value)}"
                      for key, value in new_data.items() if old_data.get(key) != value]
        else:
            lines.append(f"{label}: changed from {_value(old_data)} to {_value(new_data)}")
    return [_cut(line) for line in lines]


def _cut(text: str) -> str:
    return text if len(text) <= _LINE_LIMIT else text[: _LINE_LIMIT - 3] + "..."


# ----- the guide -----


@dataclass(frozen=True)
class GuideInput:
    field: str  # the field's label on the website, e.g. "Title" (template)
    value: str  # the exact value entered (template)
    kind: str  # "type" or "select"


@dataclass
class GuidePart:
    """One saving step of the website run and the values entered before it (exact memory).

    `stores` is what the save changed on the server (probe -> change in entries, or None for another change); the
    tool reads the server after every app step to see which parts are done."""

    stores: dict[str, int | None]
    values: list[GuideInput]
    save: str  # the saving control's name on the website, else the step's intent (template)
    # What the website did in this part, in the website agent's own words for its saving step (template), e.g.
    # "Create the v2.0 milestone with no due date". Test migration gives the target the source's intent with its
    # values, not its clicks (TransDroid, ICST 2022; LLMigrate, ISSTA 2025).
    intent: str = ""
    # The links, tabs and menu items the website clicked on its way to this part's form, since the part before
    # (templates). Without it the app agent got no hint where a form is: in GitNex both runs, with memory and
    # without, spent 20 steps looking for the milestones (2026-12-07).
    path: list[str] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)


@dataclass
class Guide:
    result: list[str] = field(default_factory=list)
    inputs: list[GuideInput] = field(default_factory=list)
    plan: list[str] = field(default_factory=list)
    avoid: list[str] = field(default_factory=list)
    raw: list[str] = field(default_factory=list)
    screens: list[str] = field(default_factory=list)
    done_sign: str = ""
    parts: list[GuidePart] = field(default_factory=list)
    follow_up: list[str] = field(default_factory=list)
    web_status: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> Guide:
        if not isinstance(data, dict):
            raise ValueError("the guide must be an object")
        unknown = set(data) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"unknown fields in the guide: {sorted(unknown)}")
        for key in ("result", "plan", "avoid", "raw", "screens", "follow_up"):
            items = data.get(key, [])
            if not isinstance(items, list) or any(not isinstance(item, str) for item in items):
                raise ValueError(f"guide '{key}' must be a list of strings")
        inputs = data.get("inputs", [])
        if not isinstance(inputs, list):
            raise ValueError("guide 'inputs' must be a list")
        parsed: list[GuideInput] = []
        for item in inputs:
            if not isinstance(item, dict) or set(item) != {"field", "value", "kind"}:
                raise ValueError("each guide input must have exactly: field, value, kind")
            if not all(isinstance(item[key], str) for key in item) or item["kind"] not in ("type", "select"):
                raise ValueError("a guide input's field and value are text, and kind is type or select")
            parsed.append(GuideInput(**item))
        done_sign = data.get("done_sign", "")
        if not isinstance(done_sign, str):
            raise ValueError("guide 'done_sign' must be text")
        parts: list[GuidePart] = []
        for item in data.get("parts", []):
            if not isinstance(item, dict) or set(item) - {"path", "intent", "actions"} != {"stores", "values", "save"}:
                raise ValueError("each guide part must have exactly: stores, values, save (and path, intent)")
            if not isinstance(item.get("intent", ""), str):
                raise ValueError("a guide part's 'intent' is text")
            path = item.get("path", [])  # parts saved before 2026-12-07 have no path
            if not isinstance(path, list) or any(not isinstance(label, str) for label in path):
                raise ValueError("a guide part's 'path' is a list of labels")
            actions = item.get("actions", [])
            if not isinstance(actions, list) or any(not isinstance(a, str) for a in actions):
                raise ValueError("guide part actions must be a list of strings")
            stores = item["stores"]
            if (not isinstance(stores, dict) or not stores
                    or any(not isinstance(v, int) and v is not None for v in stores.values())):
                raise ValueError("a guide part's 'stores' maps probes to a change in entries or null")
            if not isinstance(item["save"], str) or not isinstance(item["values"], list):
                raise ValueError("a guide part's 'save' is text and its 'values' a list")
            values = [GuideInput(**value) for value in item["values"]
                      if isinstance(value, dict) and set(value) == {"field", "value", "kind"}]
            if len(values) != len(item["values"]):
                raise ValueError("each value of a guide part must have exactly: field, value, kind")
            parts.append(GuidePart(stores=dict(stores), values=values, save=item["save"], path=list(path), actions=list(actions),
                                   intent=item.get("intent", "")))
        return cls(result=list(data.get("result", [])), inputs=parsed, plan=list(data.get("plan", [])),
                   avoid=list(data.get("avoid", [])), raw=list(data.get("raw", [])),
                   screens=list(data.get("screens", [])), done_sign=done_sign, parts=parts,
                   follow_up=list(data.get("follow_up", [])), web_status=data.get("web_status", ""))

    def parts_done(self, before: dict[str, Any], now: dict[str, Any]) -> int:
        """How many parts, from the first, the stored data already holds (the changes of the parts so far added up)."""
        wanted: dict[str, int | None] = {}
        done = 0
        for part in self.parts:
            for probe, count in part.stores.items():
                if count is None:
                    wanted.setdefault(probe, None)
                else:
                    wanted[probe] = (wanted.get(probe) or 0) + count
            if change_made(dict(wanted), before, now) is None:
                break
            done += 1
        return done

    def prompt_lines(self, level: str, variables: Mapping[str, str], done: int = 0, goal: str = "",
                     whole: bool = False) -> list[str]:
        """The REFERENCE block of the agent's prompt at this memory level, filled with this run's values.

        With parts (the website run recorded what each step stored), levels plan, full and oracle give the exact
        memory: only the website's saving steps with the values entered for each, in order, and `done` of them
        marked as already stored, and for each part the labels of the links, tabs and menu items the website went
        through to reach its form. The website's other clicks, detours, pages and avoid list are left out: they do
        not carry over to the app, and an agent that copied them wandered (Grocy #758, 2026-12-07).

        With the goal (the app run's own), what the goal already says is left out: the memory repeated every value of
        the goal and added the website's own labels (the way to the form, the saving control's name), about 500 tokens
        at every step, and the app's agent looked for controls of those names (sweep B, 2026-12-10).

        `whole` (report mode, report_task.py: the agent's task is the bug report, so the website's run is all it knows
        of how to reproduce it): every part not done is given in full, its way, values and saving control, also while
        it comes LATER, and the website agent's own words for how its run ended. The data the website stored is still
        not given: it adds only what the website did not enter (an app's default such as kitshn's servings), and an
        agent told it enters that too and hides the bug."""
        if level not in MEMORY_LEVELS:
            raise ConfigError(f"memory level must be one of {', '.join(MEMORY_LEVELS)}")
        if level in ("none", "local"):  # local: the run's own memory only, nothing from the website
            return []

        def f(template: str) -> str:
            return fill(template, variables, "memory")

        if self.parts and level in EXACT_LEVELS:
            lines = self._exact_lines(level, f, done, goal, whole)
            if whole:
                if self.follow_up:
                    lines.append("After the last save on the website:")
                    lines.extend(f"- {f(action)}" for action in self.follow_up)
                if self.avoid:
                    lines.append("Unsuccessful web actions: " + " / ".join(f(item) for item in self.avoid))
                if self.web_status and self.web_status != "completed":
                    lines.insert(0, f"Partial website exploration ({self.web_status}). Continue from the report.")
            return lines

        if level == "raw":
            if not self.raw:
                return []
            return ["REFERENCE STEPS (from the web version)",
                    *(f"{number}. {f(step)}" for number, step in enumerate(self.raw, start=1))]
        lines = ["REFERENCE FROM THE WEBSITE (the same journey, completed on the website of this service)"]
        if whole and self.web_status and self.web_status != "completed":
            lines[0] = f"Partial website exploration ({self.web_status}). Continue from the report."
        if level == "oracle" and self.result:
            lines.append("Stored result when the journey is done:")
            lines += [f"- {f(item)}" for item in self.result]
        if self.inputs:
            lines.append("Values entered (use them exactly):")
            lines += [f"- {f(item.field)}: {_value(f(item.value))}" for item in self.inputs]
        if self.plan:
            lines.append("Steps on the website (this app's screens and labels may differ; find the equivalent here):")
            lines += [f"{number}. {f(step)}" for number, step in enumerate(self.plan, start=1)]
        if len(self.screens) > 1:
            lines.append("Pages the website passed, in order (this app has its own screens; the order of places "
                         "is the hint):")
            lines.append("  " + " -> ".join(f(page) for page in self.screens))
        if self.done_sign:
            lines.append(f"How the website showed that the task was done: {f(self.done_sign)}")
        if level in ("full", "trail", "drive", "oracle") and self.avoid:
            lines.append("Avoid (these did not help on the website):")
            lines += [f"- {f(item)}" for item in self.avoid]
        return lines if len(lines) > 1 else []

    def _exact_lines(self, level: str, f: Any, done: int, goal: str = "", whole: bool = False) -> list[str]:
        """The parts as the agent reads them. What the server shows after each part is not given: it is the test's
        to check. Until 2026-12-07 it was, and when the app did not store a part (the bug) the agent worked to make
        the server show it: Komelia's agent turned to page 2 of a book the goal said to stop on page 1 of, and the
        bug was missed; qBitController's agent saved the ratio again and again until the loop guard stopped it."""
        total = len(self.parts)
        # The rules for reading the parts are in the system prompt (prompts.SYSTEM_PROMPT); this header, sent at every
        # step, only names the block (it was 560 characters, about 140 tokens per step, until 2026-12-08).
        lines = [f"EXACT STEPS FROM THE WEBSITE ({total} part{'' if total == 1 else 's'}, in order; this app's screens "
                 "and labels differ: find the matching ones; enter values exactly as written; do each part once)."]
        if level == "oracle" and self.result:
            lines.append("Stored result when the journey is done:")
            lines += [f"- {f(item)}" for item in self.result]
        for number, part in enumerate(self.parts, start=1):
            if number <= done:
                lines.append(f"Part {number} of {total}: DONE. Do not do it again.")
                continue
            state = "NOW" if number == done + 1 else "LATER"
            intent = _without_control(part.intent) if goal else part.intent
            what = f": the website did {_value(f(intent))}" if intent else ""
            lines.append(f"Part {number} of {total}: {state}{what}")
            if state == "LATER" and not whole:
                continue  # its way and values are shown when it is NOW: a later part is only named
            if goal:
                # The goal is the task in words: only what it does not say is added. The website's own names for its
                # controls (the way to the form, the saving control) are not given: they differ in the app, and the
                # elements that match them are marked on the screen (marks) where they exist.
                lines += [f"  - {f(item.field)}: {_value(f(item.value))}" for item in part.values
                          if not _in_goal(goal, f(item.value))]
                continue
            if whole and part.actions:
                lines.append("  - other actions on the way: " + " > ".join(f(action) for action in part.actions))
            if part.path:
                lines.append("  - the way to it on the website: " + " > ".join(_value(f(label)) for label in part.path)
                             + " (this app may name or place these differently)")
            lines += [f"  - {f(item.field)}: {_value(f(item.value))}" for item in part.values]
            if part.save != part.intent:  # a key press has no control of its own: its intent says it all
                lines.append(f"  - then the saving step (on the website: {_value(f(part.save))})")
        if whole and self.done_sign:
            lines.append(f"How the website's run ended, in its agent's words: {_value(f(self.done_sign))}")
        return lines

    def briefing(self, variables: Mapping[str, str], done: int = 0) -> list[str]:
        """Full web evidence for the first decision and for recovery from a blocked route."""
        lines = self.prompt_lines("full", variables, done=done, whole=True)
        if self.raw:
            lines += ["Observed web actions (use the shortest equivalent Android route):",
                      *(fill(action, variables, "memory") for action in self.raw)]
        return lines

    def current_route(self, variables: Mapping[str, str], done: int, screen: Observation | None = None,
                      stalled: bool = False) -> list[str]:
        """Keep the active checkpoint and retrieve web details that match this Android screen."""
        def f(value: str) -> str:
            return fill(value, variables, "memory")

        visible = _words(" ".join([screen.title, *(e.name for e in screen.elements)])) if screen else set()
        def relevant(items: list[str], limit: int, *, fallback: bool = False) -> list[str]:
            choices = list(dict.fromkeys(f(item) for item in items if item))
            scores = [len(_words(choice) & visible) for choice in choices]
            hits = sorted((i for i, score in enumerate(scores) if score), key=lambda i: -scores[i])
            if hits:
                return [choices[i] for i in sorted(hits[:limit])]
            return choices[:limit] if fallback else []

        lines = ["Website memory (use equivalent Android controls)."]
        if self.web_status and self.web_status != "completed":
            lines.append(f"Partial route ({self.web_status}). Continue from the issue report.")
        if self.parts and done < len(self.parts):
            part = self.parts[done]
            lines.append(f"Now ({done + 1}/{len(self.parts)}): {f(part.intent or part.save)}")
            if part.path:
                lines.append("Web path: " + " > ".join(dict.fromkeys(map(f, part.path))))
            lines.extend(relevant(part.actions, 2 if stalled else 1))
            values = part.values
            if done + 1 < len(self.parts):
                following = self.parts[done + 1]
                lines.append("Next: " + f(following.intent or following.save))
            elif self.follow_up:
                lines.extend(relevant(self.follow_up, 1, fallback=True))
        elif self.parts:
            lines.append("Website checkpoints reached. Check the reported Android outcome.")
            lines.extend(relevant(self.follow_up, 2, fallback=True))
            values = []
        else:
            lines.extend(relevant(self.plan, 2, fallback=True))
            values = self.inputs
        lines.extend(dict.fromkeys(f"{f(item.field)}: {_value(f(item.value))}" for item in values))
        if stalled:
            lines.extend("Unsuccessful on web: " + tip for tip in relevant(self.avoid, 1))
            if detail := relevant(self.raw, 1):
                lines.append("Recorded web action: " + detail[0])
        return lines

    def progress_spec(self, variables: Mapping[str, str]) -> list[Any]:
        """The parts as the action-based progress tracker reads them (progress.ActionProgress): the values entered
        and the words of the saving control, filled with this run's values."""
        from .progress import PartSpec

        return [PartSpec([fill(item.value, variables, "memory") for item in part.values],
                         fill(part.save, variables, "memory"), key_save=part.save == part.intent)
                for part in self.parts]

    def part_values(self, variables: Mapping[str, str], part: int) -> list[str]:
        """The values of one part, filled with this run's values (empty for a part number out of range)."""
        if not 0 <= part < len(self.parts):
            return []
        return [fill(item.value, variables, "memory") for item in self.parts[part].values]

    def replan_text(self, variables: Mapping[str, str], done: int) -> str:
        """What the website's memory says about the part that comes now, for an agent that is going round in
        circles: the part, the labels to look for, the values to enter. The test adds it to the loop warning, so the
        agent starts again from the memory and not from the screens it has been repeating."""
        if done >= len(self.parts):
            return ""

        def f(template: str) -> str:
            return fill(template, variables, "memory")

        part = self.parts[done]
        labels = [_value(f(label)) for label in part.path] + [_value(f(item.field)) for item in part.values
                                                               if item.field != "choose"]
        text = (f"START AGAIN FROM THE MEMORY: part {done + 1} of {len(self.parts)} comes now: the website did "
                f"{_value(f(part.intent))}." if part.intent else f"START AGAIN FROM THE MEMORY: part {done + 1} comes now.")
        if labels:
            text += " Look for these words on a screen: " + ", ".join(labels) + "."
        text += (" If this screen has none of them, leave it (the back key, the app's menu or its start screen) and "
                 "open a part of the app you have not tried; controls marked 'tried' led nowhere.")
        return text

    def marks(self, observation: Any, variables: Mapping[str, str], done: int, goal: str = "") -> dict[int, str]:
        """Element number -> the label of the NOW part that the element seems to match (a way-to-it label, a field,
        or the saving control), so the agent sees on the screen itself where the website's memory may apply, as
        AutoDroid (MobiCom 2024) writes what it remembers into the elements. A way-to-it label or the saving
        control matches by words: every word of the shorter name is in the longer one ('Milestones' and 'btn nav
        milestones'). A field matches only a box of the same name (a text box, a menu): by words, 'Password' marked
        'Show password' and 'Force plain password authentication', and 'Name' (the website's playlist name) marked the
        app's server name (sweep B, 2026-12-10). With the goal, a field whose value the goal states is not marked:
        the goal gives the value with its context, a mark would attach it to whatever box has the same label."""
        if done >= len(self.parts):
            return {}
        part = self.parts[done]

        def f(template: str) -> str:
            return fill(template, variables, "memory")

        wanted: list[tuple[str, str, bool]] = [(f(label), f'website: {_value(f(label))}', False) for label in part.path]
        fields: dict[str, list[str]] = {}
        for item in part.values:
            if item.field != "choose" and not (goal and _in_goal(goal, f(item.value))):
                fields.setdefault(f(item.field), []).append(_value(f(item.value)))
        wanted += [(label, f'website field {_value(label)}: enter ' + ", then ".join(values), True)
                   for label, values in fields.items()]  # a list field: every value, in order
        wanted += [(f(item.value), f'website chose {_value(f(item.value))}', False)
                   for item in part.values if item.field == "choose"]
        wanted.append((f(part.save), f'website saved with {_value(f(part.save))}', False))
        marks: dict[int, str] = {}
        for element in getattr(observation, "elements", ()):
            for label, note, is_field in wanted:
                if (_same_name(label, element.name) and element.role in _FIELD_ROLES) if is_field \
                        else _same_words(label, element.name):
                    marks[element.id] = note
                    break
        return marks

    def summary(self) -> str:
        return (f"{len(self.result)} result lines, {len(self.inputs)} values, {len(self.plan)} steps, "
                f"{len(self.avoid)} to avoid")


_MAX_SCREENS = 8


def _page(location: str) -> str:
    """A page address without its query and with numbers replaced: /bookmarks/12/edit?x=1 -> /bookmarks/<id>/edit."""
    path = location.split("?", 1)[0].split("#", 1)[0]
    return "/".join("<id>" if part.isdigit() else part for part in path.split("/")) or "/"


def _unmask(text: str, run_tag: str) -> str:
    """Stored data has the run's tag replaced by TAG_MARK; put the real tag back before templating."""
    return text.replace(TAG_MARK, run_tag) if run_tag else text


def derive_guide(record: RunRecord) -> Guide:
    """The guide for a completed website run. Pure: the same record always gives the same guide."""
    values = dict(record.params)
    if record.run_tag:
        values["run_tag"] = record.run_tag

    def t(text: str) -> str:
        return templatize(_unmask(text, record.run_tag), values)

    guide = Guide(result=[t(line) for line in describe_changes(record.state_before, record.state_after)])
    # Keyed by (field label, page): two forms of one journey may both have a "Title" (a milestone's and an
    # issue's), and each keeps its own value.
    inputs: dict[tuple[str, str], GuideInput] = {}
    skipped: list[str] = []
    for step in record.steps:
        kind = step.action.get("type")
        if kind in ("done", "fail"):
            continue
        if not step.error:
            guide.raw.append(t(step.describe()))
        if kind in _SKIPPED_ACTIONS:
            continue
        intent = step.intent.strip() or f"step {step.index}"
        if step.error:
            skipped.append(f"{intent} (on the website this step failed)")
            continue
        if step.changed is False:
            skipped.append(f"{intent} (on the website this step had no visible effect)")
            continue
        if kind in ("type", "select"):
            label = str((step.target or {}).get("name") or intent)
            page = t(_page(step.location)) if step.location else ""
            # The last value typed into a field is the one that was stored; the field keeps
            # the place where it was first filled in.
            inputs[(label, page)] = GuideInput(field=t(label), value=t(str(step.action.get("text", ""))), kind=kind)
        planned = t(intent)
        if not guide.plan or guide.plan[-1] != planned:
            guide.plan.append(planned)
    # A label filled in on more than one page names its page, so "Title" of the milestone form and "Title" of
    # the issue form are two lines with two values, not one line with the last value (2026-12-02: the guide of
    # milestone-issue said Description: "Second major version", the milestone's text, for the issue).
    pages_of: dict[str, int] = {}
    for label, _ in inputs:
        pages_of[label] = pages_of.get(label, 0) + 1
    guide.inputs = [
        GuideInput(field=f"{item.field} (on {page})", value=item.value, kind=item.kind)
        if pages_of[label] > 1 and page else item
        for (label, page), item in inputs.items()
    ]
    if record.platform == "web":
        for step in record.steps:
            page = t(_page(step.location)) if step.location else ""
            if page and (not guide.screens or guide.screens[-1] != page) and len(guide.screens) < _MAX_SCREENS:
                guide.screens.append(page)
        last = record.steps[-1] if record.steps else None
        # Fixed steps end with a stock sentence; only an agent's own reason says what it saw.
        if last is not None and last.action.get("type") == "done" and record.policy != "scripted":
            guide.done_sign = _cut(t(str(last.action.get("reason", "")).strip()))
    for item in skipped:
        planned_intent = t(item.rsplit(" (on the website", 1)[0])
        entry = t(item)
        # A step that failed once but then worked is part of the plan, not something to avoid.
        if planned_intent not in guide.plan and entry not in guide.avoid:
            guide.avoid.append(entry)
    guide.parts = _parts(record, t)
    guide.web_status = record.status
    if guide.parts:
        last_save = max(i for i, step in enumerate(record.steps) if step.stored)
        guide.follow_up = [t(step.describe()) for step in record.steps[last_save + 1:]
                           if not step.error and step.changed is not False
                           and step.action.get("type") not in ("wait", "fail", "done")]
    return guide


_CHOICE_ROLES = ("option", "radio", "checkbox", "switch")
_PATH_ROLES = ("link", "tab", "menuitem")


_FIELD_ROLES = ("textbox", "combobox", "select", "searchbox", "textarea", "spinbutton")


_CONTROL_CLAUSE = re.compile(r"\s+(?:by|via|using|with)\s+(?:clicking|pressing|tapping|selecting|using|the)\b.*$", re.I)


def _without_control(intent: str) -> str:
    """The website agent's description of a step without the clause that names the control it used ('Save the recipe by
    clicking the Save changes button' -> 'Save the recipe'): the app's control has another name."""
    return _CONTROL_CLAUSE.sub("", intent.strip()).rstrip(" ,;") or intent


def _plain(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def _same_name(label: str, name: str) -> bool:
    """Whether two names are the same words (case, punctuation and a trailing colon or asterisk aside)."""
    a, b = _plain(label), _plain(name)
    return bool(a) and a == b


def _in_goal(goal: str, value: str) -> bool:
    """Whether the goal states the value: its words, in order, as a run of words of the goal ('4' is not in 'd9465a93',
    'Road trip x' is in 'a playlist named 'Road trip x'')."""
    wanted = _plain(value)
    return bool(wanted) and re.search(r"(?<![^\W_])" + re.escape(wanted) + r"(?![^\W_])", _plain(goal)) is not None


def _words(text: str) -> set[str]:
    return {word for word in re.findall(r"[^\W_]+", text.casefold()) if len(word) >= 2}


def _same_words(label: str, name: str) -> bool:
    """Whether every word of the shorter of two names is in the longer one, and the shorter has a word of at least
    three letters (two-letter words such as 'OK' match too much)."""
    a, b = _words(label), _words(name)
    if not a or not b:
        return False
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    return short <= long and any(len(word) >= 3 for word in short)


def _worded(label: str) -> bool:
    """Whether a link's name is words the app may also show. A link without text is named after its address
    ('link to /book/0SF8RX7N558BX', 'link to /repo/create'): that means nothing in the app (2026-12-07)."""
    label = label.strip()
    return bool(label) and not label.startswith("link to ")


def _way(path: list[str], label: str) -> list[str]:
    """The path with one more label. A label already on it cuts the path back to there: the website went back and
    forth (A > B > A > C is A > C), and only the way that led on is kept."""
    if label in path:
        return path[: path.index(label) + 1]
    return [*path, label]


def _parts(record: RunRecord, t: Any) -> list[GuidePart]:
    '''The exact memory: each website step that stored something, with the values entered since the step before
    that stored something. Only a run whose steps recorded what they stored has parts; steps after the last save
    (checking the result) and a field's earlier values (the last one is kept) are left out, except in a list: a box
    that took a value and Enter, again and again, with values that are not refinements of each other (ingredients,
    steps, tags), keeps every value. Until 2026-12-10 only the last was kept, and the memory of a recipe with three
    ingredients and three steps said one ingredient and one step (nccookbook #118).'''
    parts: list[GuidePart] = []
    pending: dict[Any, GuideInput] = {}  # (label, n) for a field's values, a string for a choice
    submitted: set[str] = set()  # labels whose pending value was typed with Enter
    way: list[str] = []
    actions: list[str] = []
    for step in record.steps:
        kind = step.action.get("type")
        if kind in ("done", "fail") or step.error:
            continue
        target = step.target or {}
        if kind in ("type", "select") and step.changed is not False:
            label = t(str(target.get("name") or step.intent))
            value = t(str(step.action.get("text", "")))
            enter = kind == "type" and bool(step.action.get("submit"))
            mine = [key for key in pending if isinstance(key, tuple) and key[0] == label]
            if enter and label in submitted and mine and not any(_refines(value, pending[key].value) for key in mine):
                # The same box, filled and sent with Enter again with something new: a list, each value is kept.
                pending[(label, len(mine))] = GuideInput(field=label, value=value, kind=kind)
            else:
                for key in mine:
                    del pending[key]  # a field filled again moves to where it was filled last
                pending[(label, 0)] = GuideInput(field=label, value=value, kind=kind)
                submitted.discard(label)
                if enter:
                    submitted.add(label)
        elif kind == "click" and target.get("role") in _CHOICE_ROLES and step.changed is not False:
            name = t(str(target.get("name", "")))
            if name:
                pending[f"choose {name}"] = GuideInput(field="choose", value=name, kind="select")
        elif (kind == "click" and target.get("role") in _PATH_ROLES and step.changed is not False
              and not step.stored and _worded(str(target.get("name") or ""))):
            way = _way(way, t(str(target.get("name")).strip()))
        elif not step.stored and step.changed is not False and kind not in ("wait", "scroll"):
            actions.append(t(step.describe()))
        if step.stored:
            save = t(str(target.get("name") or "")) if kind == "click" else ""
            parts.append(GuidePart(stores=dict(step.stored), values=list(pending.values()),
                                   save=save or t(step.intent.strip() or f"step {step.index}"), path=way, actions=actions,
                                   intent=t(step.intent.strip())))
            pending = {}
            submitted = set()
            way = []
            actions = []
    return parts


def _refines(new: str, old: str) -> bool:
    """Whether `new` is `old` made longer, shorter or the same (a search typed again with more of the word, or a
    typo put right) and not another value for a list."""
    a, b = new.strip().lower(), old.strip().lower()
    return a == b or a.startswith(b) or b.startswith(a) or a in b or b in a
