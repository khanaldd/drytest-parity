"""The journey pilot (docs/journey-pilot/PROTOCOL.md): does a short guide from a verified website run help an Android
agent finish a real, multi-step task?

Each pilot journey is an ordinary journey of a site (config/<site>/journeys.toml: its goal, starting data and probes)
plus its pilot definition in config/<site>/pilot.toml:

    [[task]]
    journey = "g1-buy-and-use-stock"
    sources = ["https://..."]                      # the documentation the plan is written from
    setup = [{ id = "signed-in", screen = "..." }]  # milestones of the setup (sign-in): not measured
    milestones = [                                  # dependent milestones, in order
      { id = "product", label = "Created Rice", when = [ <condition>, ... ] },
      { id = "inspect", label = "Viewed the stock", screen = "<regex over the screen>" },
    ]
    success = [ <condition>, ... ]                  # on the final stored data
    docplan = "..."                                 # the plan written from the documentation, 3 to 5 lines

Conditions are those of bugsign.py ({"probe": P, "count": N}, {"probe": P, "item": [tests]}, ...), read on the
service's stored data after every step. A milestone is reached at the first step after which its conditions hold and
its screen rule matches the screen the app showed, in order: milestone k only after k-1. A run is a verified
completion when every milestone was reached and the success conditions hold on the stored data after the run.

The three Android conditions get the same goal and the same system prompt; the two guided ones get one GUIDE block,
the same header, the same word cap and the same schedule (every step): "goal" (no guide), "docplan" (the task's
plan from the documentation), "webguide" (the guide made from the task's verified website run). The checker is the
harness's: the agent never sees the milestones, the conditions or the scores.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .bugsign import holds, validate_conditions
from .errors import ConfigError

CONDITIONS = ("goal", "docplan", "webguide")
WEBSITE = "website"
GUIDE_HEADER = ("GUIDE (a short plan for this task, for this service; this app's screens and labels may differ, so "
                "find this app's own way):")
MAX_GUIDE_WORDS = 100
GUIDE_LINE_RANGE = (3, 5)
# Agent decisions or minutes after the setup milestones, whichever comes first, for the website run and every Android
# condition. The protocol proposed 60 or 20; frozen at 100 or 30 after the shakedown of 2026-12-10, where all three
# Android conditions of G1 used up 60 decisions (docs/journey-pilot/SHAKEDOWN-2026-12-10.md).
BUDGET_DECISIONS = 100
BUDGET_MINUTES = 30


@dataclass(frozen=True)
class Milestone:
    id: str
    label: str = ""
    when: tuple[dict[str, Any], ...] = ()
    screen: str = ""  # a regular expression over the screen the app showed after a step (case and newlines aside)


@dataclass(frozen=True)
class PilotTask:
    journey: str
    milestones: tuple[Milestone, ...]
    success: tuple[dict[str, Any], ...] = ()
    setup: tuple[Milestone, ...] = ()
    docplan: str = ""
    sources: tuple[str, ...] = ()
    budget_decisions: int = BUDGET_DECISIONS
    budget_minutes: int = BUDGET_MINUTES
    raw: str = ""  # the task's definition as written, for its identity

    @property
    def sha(self) -> str:
        return hashlib.sha256(self.raw.encode("utf-8")).hexdigest()[:16]


def _milestone(raw: Any, where: str, probes: set[str] | None) -> Milestone:
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"].strip():
        raise ConfigError(f"{where}: a milestone needs an id")
    unknown = set(raw) - {"id", "label", "when", "screen"}
    if unknown:
        raise ConfigError(f"{where}: unknown milestone fields {sorted(unknown)}")
    when = raw.get("when", [])
    screen = raw.get("screen", "")
    if not when and not screen:
        raise ConfigError(f"{where} '{raw['id']}': a milestone needs 'when' conditions, a 'screen' rule or both")
    try:
        validate_conditions(when, probes)
    except ValueError as exc:
        raise ConfigError(f"{where} '{raw['id']}': {exc}") from exc
    if screen:
        try:
            re.compile(screen)
        except re.error as exc:
            raise ConfigError(f"{where} '{raw['id']}': screen rule is not a valid regular expression: {exc}") from exc
    return Milestone(raw["id"], str(raw.get("label", "")), tuple(when), str(screen))


def check_guide(text: str) -> list[str]:
    """What is wrong with a guide's form (protocol: three to five lines, about 100 words or fewer, no addresses, no
    credentials); [] when nothing is."""
    lines = [line for line in text.splitlines() if line.strip()]
    problems = []
    low, high = GUIDE_LINE_RANGE
    if not low <= len(lines) <= high:
        problems.append(f"{len(lines)} lines (want {low} to {high})")
    words = len(text.split())
    if words > MAX_GUIDE_WORDS:
        problems.append(f"{words} words (want at most {MAX_GUIDE_WORDS})")
    if re.search(r"https?://|www\.|\b\d{1,3}(\.\d{1,3}){3}\b", text):
        problems.append("names an address")
    if re.search(r"<<[a-z_]+>>|password|api key|token", text, re.I):
        problems.append("mentions a credential")
    return problems


def load_tasks(config_dir: Path, probes: set[str] | None = None) -> dict[str, PilotTask]:
    """The pilot tasks of a site (config/<site>/pilot.toml), by journey id; {} when the site has none."""
    path = Path(config_dir) / "pilot.toml"
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8")
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    tasks: dict[str, PilotTask] = {}
    for number, raw in enumerate(data.get("task", []), start=1):
        where = f"{path} task {number}"
        if not isinstance(raw, dict) or not isinstance(raw.get("journey"), str):
            raise ConfigError(f"{where}: a task names its journey")
        unknown = set(raw) - {"journey", "sources", "setup", "milestones", "success", "docplan", "budget"}
        if unknown:
            raise ConfigError(f"{where}: unknown fields {sorted(unknown)}")
        milestones = tuple(_milestone(m, f"{where} milestone", probes) for m in raw.get("milestones", []))
        if len(milestones) < 3:
            raise ConfigError(f"{where}: a pilot journey has at least three dependent milestones")
        setup = tuple(_milestone(m, f"{where} setup", probes) for m in raw.get("setup", []))
        success = raw.get("success", [])
        try:
            validate_conditions(success, probes)
        except ValueError as exc:
            raise ConfigError(f"{where} success: {exc}") from exc
        docplan = str(raw.get("docplan", "")).strip()
        if docplan and check_guide(docplan):
            raise ConfigError(f"{where} docplan: {', '.join(check_guide(docplan))}")
        budget = raw.get("budget", {})
        if not isinstance(budget, dict) or set(budget) - {"decisions", "minutes"}:
            raise ConfigError(f"{where}: budget has decisions and minutes")
        task = PilotTask(raw["journey"], milestones, tuple(success), setup, docplan,
                         tuple(str(s) for s in raw.get("sources", [])),
                         int(budget.get("decisions", BUDGET_DECISIONS)), int(budget.get("minutes", BUDGET_MINUTES)),
                         json.dumps(raw, sort_keys=True, ensure_ascii=False))
        if task.journey in tasks:
            raise ConfigError(f"{where}: journey '{task.journey}' has two tasks")
        tasks[task.journey] = task
    return tasks


def condition(platform: str) -> str:
    """The run's condition: 'website' for a web run, else PARITY_PILOT_CONDITION (goal, docplan or webguide)."""
    if platform != "android":
        return WEBSITE
    value = os.environ.get("PARITY_PILOT_CONDITION", "goal").strip().lower() or "goal"
    if value not in CONDITIONS:
        raise ConfigError(f"PARITY_PILOT_CONDITION must be one of {', '.join(CONDITIONS)} (it is '{value}')")
    return value


def guide_text(task: PilotTask, which: str) -> tuple[str, str]:
    """(the guide given in this condition, where it came from). The website guide is read from PARITY_PILOT_GUIDE (the
    runner's frozen file); when the task has no verified website guide, the runner leaves it empty and the condition
    runs on the goal alone (the protocol's fallback, recorded as such)."""
    if which == "docplan":
        return task.docplan, "pilot.toml docplan"
    if which == "webguide":
        path = os.environ.get("PARITY_PILOT_GUIDE", "").strip()
        if not path:
            return "", "no verified website guide (fallback: the goal alone)"
        text = Path(path).read_text(encoding="utf-8").strip()
        problems = check_guide(text)
        if problems:
            raise ConfigError(f"the website guide {path} is not a valid guide: {', '.join(problems)}")
        return text, path
    return "", ""


def guide_lines(text: str) -> list[str]:
    """The GUIDE block of the prompt: the same header for both kinds of guide, then its lines."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return [GUIDE_HEADER, *lines] if lines else []


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16] if text else ""


_PLACEHOLDER = re.compile(r"\{([a-z_][a-z0-9_]*)\}")


def render_conditions(conds: tuple[dict[str, Any], ...] | list[dict[str, Any]],
                      variables: dict[str, str] | None) -> list[dict[str, Any]]:
    """Conditions with {name} in their string values filled from the run's variables (an id the [[prepare]] calls
    looked up, such as the seeded unit 'Bag'); a name the run does not have is left as it is."""
    def fill(value: Any) -> Any:
        if isinstance(value, str) and variables:
            return _PLACEHOLDER.sub(lambda m: str(variables.get(m.group(1), m.group(0))), value)
        if isinstance(value, list):
            return [fill(item) for item in value]
        if isinstance(value, dict):
            return {key: fill(item) for key, item in value.items()}
        return value
    return [fill(cond) for cond in conds]


class MilestoneWatch:
    """Follows one run: which milestones it reached, at which step, how long after the start and with how many tokens.
    Setup milestones (a sign-in) come first and are not measured: the budget and the measures start after them."""

    def __init__(self, task: PilotTask, before: dict[str, Any], usage: Callable[[], dict[str, int]] | None = None,
                 clock: Callable[[], float] = time.monotonic, variables: dict[str, str] | None = None) -> None:
        self.task = task
        self.before = before
        self._usage = usage
        self._clock = clock
        self.started = clock()
        self.variables = dict(variables or {})

        def rendered(milestone: Milestone) -> Milestone:
            return Milestone(milestone.id, milestone.label, tuple(render_conditions(milestone.when, self.variables)),
                             milestone.screen)
        self.success = render_conditions(task.success, self.variables)
        self._order = ([(rendered(m), True) for m in task.setup]
                       + [(rendered(m), False) for m in task.milestones])
        self._next = 0
        self.reached: list[dict[str, Any]] = []
        self.setup_step = 0  # the step after which the setup was done (0: no setup milestones, or the start)
        self.setup_seconds = 0.0
        self.setup_tokens = 0

    def _tokens(self) -> int:
        if self._usage is None:
            return 0
        try:
            used = self._usage()
        except Exception:  # noqa: BLE001 - a count must never stop a run
            return 0
        return int(used.get("input_tokens", 0)) + int(used.get("output_tokens", 0))

    @property
    def setup_done(self) -> bool:
        return self._next >= len(self.task.setup)

    def after_step(self, index: int, state: dict[str, Any] | None, screen: str) -> list[str]:
        """Note what the step reached; the ids of the milestones reached at it."""
        new: list[str] = []
        while self._next < len(self._order):
            milestone, is_setup = self._order[self._next]
            if milestone.when and (state is None or not all(holds(c, state, self.before) for c in milestone.when)):
                break
            if milestone.screen and not re.search(milestone.screen, screen or "", re.I | re.S):
                break
            now = self._clock()
            tokens = self._tokens()
            entry = {"id": milestone.id, "label": milestone.label, "setup": is_setup, "step": index,
                     "seconds": round(now - self.started, 2), "tokens": tokens}
            if milestone.screen:
                match = re.search(milestone.screen, screen or "", re.I | re.S)
                entry["screen_evidence"] = (screen or "")[max(0, match.start() - 120): match.end() + 120][:600]
            self.reached.append(entry)
            new.append(milestone.id)
            self._next += 1
            if is_setup and self.setup_done:
                self.setup_step, self.setup_seconds, self.setup_tokens = index, now - self.started, tokens
        return new

    @property
    def all_reached(self) -> bool:
        return self._next >= len(self._order)

    def complete(self, state: dict[str, Any] | None) -> bool:
        """Every milestone reached, and the success conditions hold on `state` (the stored data now)."""
        return (self.all_reached and state is not None
                and all(holds(c, state, self.before) for c in self.success))

    def over_budget(self, index: int) -> str | None:
        """Why the run is over its budget (decisions or minutes after the setup), or None."""
        if not self.setup_done:
            return None
        decisions = index - self.setup_step
        minutes = (self._clock() - self.started - self.setup_seconds) / 60
        if decisions >= self.task.budget_decisions:
            return f"the budget of {self.task.budget_decisions} decisions after the setup is used up"
        if minutes >= self.task.budget_minutes:
            return f"the budget of {self.task.budget_minutes} minutes after the setup is used up"
        return None

    def to_dict(self, final_state: dict[str, Any] | None = None) -> dict[str, Any]:
        measured = [m for m in self.task.milestones]
        reached_ids = [entry["id"] for entry in self.reached if not entry["setup"]]
        success = (final_state is not None and all(holds(c, final_state, self.before) for c in self.success))
        return {
            "journey": self.task.journey,
            "task_sha": self.task.sha,
            "success_conditions": self.success,
            "milestone_conditions": {m.id: list(m.when) for m, _ in self._order},
            "milestones": [m.id for m in measured],
            "reached": self.reached,
            "last_reached": reached_ids[-1] if reached_ids else None,
            "setup_done": self.setup_done,
            "setup": {"step": self.setup_step, "seconds": round(self.setup_seconds, 2), "tokens": self.setup_tokens},
            "all_reached": self.all_reached,
            "success_on_final_state": success,
            "verified": self.all_reached and success,
        }


def score(folder: Path, task: PilotTask) -> dict[str, Any]:
    """An attempt's result from its evidence folder (record.json and milestones.json), as the report counts it."""
    if getattr(task, "protocol", None) == "v2":
        from .journey_verify import score as replay_score
        return replay_score(folder, task)
    record = json.loads((folder / "record.json").read_text(encoding="utf-8"))
    marks_file = folder / "milestones.json"
    marks = json.loads(marks_file.read_text(encoding="utf-8")) if marks_file.is_file() else None
    steps = record.get("steps", [])
    final = record.get("state_after")
    before = record.get("state_before") or {}
    # The conditions as the run's own watch filled them (its looked-up ids); a run without them: the task's as written.
    conditions = (marks or {}).get("success_conditions", list(task.success))
    success = final is not None and all(holds(c, final, before) for c in conditions)
    reached = [m for m in (marks or {}).get("reached", []) if not m.get("setup")]
    setup = (marks or {}).get("setup", {"step": 0, "seconds": 0, "tokens": 0})
    usage = record.get("usage", {})
    tokens = int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0))
    def count_actions(chosen: list) -> int:
        return sum(1 for s in chosen if not s.get("error") and (s.get("action") or {}).get("type") not in
                   ("done", "fail", "wait"))

    # GUI actions after the setup, like the decisions, tokens and seconds; the whole run's count is kept apart.
    actions = count_actions(steps[int(setup.get("step", 0)):])
    return {
        "status": record.get("status"),
        "message": record.get("message", ""),
        "evidence": str(folder),
        "has_milestones": marks is not None,
        "verified": bool(marks and marks.get("all_reached") and success),
        "success_on_final_state": success,
        "milestones_reached": [m["id"] for m in reached],
        "last_milestone": reached[-1]["id"] if reached else None,
        "milestone_steps": {m["id"]: m["step"] - setup.get("step", 0) for m in reached},
        "milestone_seconds": {m["id"]: round(m["seconds"] - setup.get("seconds", 0), 2) for m in reached},
        "decisions": len(steps) - setup.get("step", 0),
        "decisions_total": len(steps),
        "actions": actions,
        "actions_total": count_actions(steps),
        "tokens": tokens - int(setup.get("tokens", 0)),
        "tokens_total": tokens,
        "setup": setup,
        "condition": (record.get("versions") or {}).get("pilot_condition", ""),
        "guide_sha": (record.get("versions") or {}).get("pilot_guide_sha", ""),
        "chat_sha": (record.get("versions") or {}).get("pilot_chat_sha", ""),
        "code": (record.get("versions") or {}).get("code", ""),
        "app": (record.get("versions") or {}).get("app", ""),
        "server": (record.get("versions") or {}).get("server", ""),
        "run_tag": record.get("run_tag", ""),
        "started_at": record.get("started_at"),
        "finished_at": record.get("finished_at"),
    }


GUIDE_PROMPT = """\
You write a short guide for a person who will do a task in a different client of the same service. \
You are given the task and {source_kind}. Write three to five short lines, at most 100 words in all, that give: \
the order of the work, the values the task needs, and the prerequisites that must exist before a later step. \
Do not name buttons, links, menus, page addresses or screens of the source: the other client has its own. \
Do not mention passwords, keys or sign-in. Write only the guide, one instruction per line.

TASK
{goal}

{source_label}
{source}
"""

GUIDE_SOURCES = {
    "docplan": ("excerpts of the service's official documentation", "DOCUMENTATION"),
    "webguide": ("the steps of a verified run of the same task on the service's website", "VERIFIED WEBSITE RUN"),
}


def guide_prompt(kind: str, goal: str, source: str) -> str:
    """The fixed template both guides are written from (the same model, the same words, another source)."""
    source_kind, source_label = GUIDE_SOURCES[kind]
    return GUIDE_PROMPT.format(source_kind=source_kind, goal=goal.strip(), source_label=source_label,
                               source=source.strip())


def web_trace(record: dict[str, Any], setup_step: int = 0) -> str:
    """Summarize the part of the verified website run after setup for the guide writer."""
    lines = []
    for index, step in enumerate(record.get("steps", []), 1):
        action = step.get("action") or {}
        kind = action.get("type")
        if step.get("index", index) <= setup_step or step.get("error") or kind in ("done", "fail", "wait", "scroll"):
            continue
        target = step.get("target") or {}
        role = target.get("role", "")
        label = " ".join(str(target.get("name", "")).split())
        if kind == "click" and role == "textbox" and re.search(r"\bis required\b", label, re.I):
            intent = f"The form indicated: {label}."
        elif step.get("changed") is False:
            continue
        elif kind == "click" and role in ("checkbox", "radio") and label:
            intent = f'Set the "{label}" option.'
        else:
            intent = " ".join(str(step.get("intent", "")).split())
        text = str(action.get("text") or "")
        if kind in ("type", "select") and text and not re.fullmatch(r"<<[a-z_]+>>", text.strip()):
            intent += f' (entered "{text}")'
        if intent:
            lines.append(f"{len(lines) + 1}. {intent}")
    return "\n".join(lines)
