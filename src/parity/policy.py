"""Policies decide the next step. Rules decide whether that step is allowed.

Two policies share one interface:
- LLMPolicy asks an LLM and accepts only a decision that passes every rule.
- ScriptedPolicy replays a fixed list of steps. It needs no LLM, so the whole
  pipeline can be exercised without an API key, and tests are deterministic.
"""

from __future__ import annotations

from collections.abc import Callable
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from .errors import PolicyError
from .models import (
    ACTION_TYPES,
    ELEMENT_ACTION_TYPES,
    PRESS_KEYS,
    SCROLL_DIRECTIONS,
    Action,
    Observation,
    StepRecord,
    UiElement,
    slider_place,
)
from .prompts import SYSTEM_PROMPT, build_user_prompt, system_prompt
from .report_task import task_mode

# The reply format the LLM is constrained to. Every field is required, and unused
# fields carry a sentinel (-1, "", false, "none"), so the schema stays flat.
DECISION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "intent": {"type": "string"},
        "action": {"type": "string", "enum": list(ACTION_TYPES)},
        "element": {"type": "integer"},
        "text": {"type": "string"},
        "submit": {"type": "boolean"},
        "direction": {"type": "string", "enum": [*SCROLL_DIRECTIONS, "none"]},
        "reason": {"type": "string"},
    },
    "required": ["intent", "action", "element", "text", "submit", "direction", "reason"],
    "additionalProperties": False,
}
_DECISION_KEYS = set(DECISION_SCHEMA["required"])


def planning_schema() -> dict[str, Any]:
    """The decision with the actions the model already foresees after it (journeys/ahead.py)."""
    from .journeys.ahead import PLAN_ITEM

    return {**DECISION_SCHEMA,
            "properties": {**DECISION_SCHEMA["properties"], "then": {"type": "array", "items": PLAN_ITEM}},
            "required": [*DECISION_SCHEMA["required"], "then"]}


def hinted_schema() -> dict[str, Any]:
    """The decision with the number of the website hint it works on (report_hints.sheet), so that a run's record says which
    hints were used and not only that they were on the screen."""
    return {**DECISION_SCHEMA,
            "properties": {**DECISION_SCHEMA["properties"], "memory": {"type": "integer"}},
            "required": [*DECISION_SCHEMA["required"], "memory"]}


def split_hint(raw: str, lines: int) -> tuple[str, int]:
    """The decision without its hint number, and the number: 0 when it names none of the `lines`. Never a reason to refuse."""
    try:
        data = json.loads(_json_object_text(raw))
        number = data.pop("memory", 0)
    except (ValueError, AttributeError, TypeError):
        return raw, 0  # parse_decision says what is wrong with it
    return json.dumps(data), number if type(number) is int and 0 < number <= lines else 0  # noqa: E721 - bool is no number


PLAN_NOTE = (
    "\n\nThis is a turning point of the run. Before the step, write in \"plan\", in at most 120 words: the action of the report that its "
    "problem comes with, in the order and with the values it names; which of that the steps so far have done and which not; what has been "
    "tried without getting on; the ways not tried yet; the next few steps. Then choose the first of them. The plan stays in view.")
MAX_PLAN = 1200


def thinking_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """The decision with a plan written before it. GPT-6 Luna answers a step with some 120 tokens and no thought before it, also
    when it goes round in circles; asked for reasoning effort, it used no more (2027-01-01). Writing first works with any model."""
    return {**schema, "properties": {"plan": {"type": "string"}, **schema["properties"]}, "required": ["plan", *schema["required"]]}


def split_thought(raw: str) -> tuple[str, str]:
    """The decision without the plan written before it, and that plan. Never a reason to refuse."""
    try:
        data = json.loads(_json_object_text(raw))
        plan = data.pop("plan", "")
    except (ValueError, AttributeError, TypeError):
        return raw, ""
    return json.dumps(data, ensure_ascii=False), " ".join(plan.split())[:MAX_PLAN] if isinstance(plan, str) else ""


def split_plan(raw: str) -> tuple[str, list[Any]]:
    """The decision without its plan, and the plan. A plan that cannot be read is left out: the decision still counts."""
    try:
        data = json.loads(_json_object_text(raw))
    except (ValueError, TypeError):
        return raw, []
    if not isinstance(data, dict) or "then" not in data:
        return raw, []
    plan = data.pop("then")
    return json.dumps(data, ensure_ascii=False), plan if isinstance(plan, list) else []


class InvalidDecision(PolicyError):
    """The model answered in the right form, each time with a step this screen cannot take. The run can go on: the step
    counts as failed and the agent is told why (komelia-109 ended at step 21 of 100 on three scrolls, 2027-01-01)."""

    def __init__(self, message: str, action: Action, problem: str) -> None:
        super().__init__(message)
        self.action, self.problem = action, problem


@dataclass
class DecisionContext:
    """Everything a policy may look at when deciding one step."""

    goal: str
    platform: str
    observation: Observation
    history: list[StepRecord]
    hints: list[str]
    feedback: str
    step_index: int
    max_steps: int | None
    signin: str = ""  # how to sign in, given only so the agent can recover when an app starts signed out
    # The test's notes on elements of this screen (element number -> text; runmemory.py and guide.Guide.marks) and
    # the run memory's own lines (screens seen more than once). Empty without memory.
    notes: dict[int, str] = field(default_factory=dict)
    run_lines: list[str] = field(default_factory=list)
    budget: str = ""
    recent: str = ""
    known_only: bool = False  # website memory is shown: planned taps may only name what this app has shown
    app_screens: str = ""  # with it: the app's screens this run has seen, right before the current one
    synthetic_android_capture: Callable[[], bytes | None] | None = field(default=None, repr=False)
    android_context_sanitize: Callable[[str], str] = field(default=str, repr=False)
    picture: Callable[[], bytes | None] | None = field(default=None, repr=False)  # the screen as a small JPEG (picture.py)
    look_closely: bool = False  # the last step was of no use: the finer picture
    think: bool = False  # a turning point of the run (loop, restart, another attempt): ask the model to think longer


class Policy(Protocol):
    name: str

    def next_action(self, ctx: DecisionContext) -> Action: ...

    def usage(self) -> dict[str, int]: ...


class LLMClient(Protocol):
    name: str

    def decide(self, system: str, user: str, schema: dict[str, Any]) -> str:
        """Return the model's reply text, which must be JSON matching the schema."""
        ...

    def preflight(self) -> None:
        """Check credentials and reachability before any journey starts."""
        ...

    def usage(self) -> dict[str, int]: ...


# Fields a model may leave out, with the value that means "not used".
_OPTIONAL_DEFAULTS: dict[str, Any] = {"element": -1, "text": "", "submit": False, "direction": "none", "reason": ""}


# A reasoning block some open models (Qwen, DeepSeek R1) write before the answer.
_REASONING_BLOCK = re.compile(r"<(think|thinking|reasoning)>.*?</\1>", re.DOTALL | re.IGNORECASE)
_REASONING_END = re.compile(r"</(?:think|thinking|reasoning)>", re.IGNORECASE)


def _json_object_text(raw: str) -> str:
    """Find the JSON object in a reply.

    Models that are not schema-constrained often wrap the object in a code fence
    or add a sentence around it, and reasoning models may write their thinking
    first. Only the wrapping is forgiven: the object itself still has to pass
    every check below.
    """
    text = _REASONING_BLOCK.sub("", raw)
    # Some chat templates emit the opening tag themselves, so only the closing tag
    # reaches the reply: the answer is whatever follows the last one.
    closing = list(_REASONING_END.finditer(text))
    if closing:
        text = text[closing[-1].end() :]
    text = text.strip()
    start = text.find("{")
    if start == -1:
        return text
    # First balanced object, not first { to last }: prose after the decision with a brace in it
    # ("done {soon}") used to corrupt the object and burn every retry (transdroid-618, 2026-12-30).
    depth, in_string, escaped = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return text[start:]


def _decision_skeleton(schema: dict[str, Any]) -> str:
    """The exact decision keys as a fill in skeleton, for a retry after a non JSON reply."""
    fill: dict[str, Any] = {"intent": "...", "action": "click", "element": -1, "text": "", "submit": False,
                            "direction": "none", "reason": "", "memory": 0, "then": [], "plan": "..."}
    return json.dumps({key: fill.get(key, "") for key in schema.get("required", [])})


def parse_decision(raw: str) -> Action:
    """Turn the model's JSON reply into an Action. Raises ValueError on any deviation."""
    if not isinstance(raw, str):
        raise ValueError("the reply is not text")
    try:
        data = json.loads(_json_object_text(raw))
    except ValueError as exc:
        raise ValueError(f"the reply is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("the reply must be a JSON object")
    extra = set(data) - _DECISION_KEYS
    missing = _DECISION_KEYS - set(data) - set(_OPTIONAL_DEFAULTS)
    if missing or extra:
        raise ValueError(f"the reply has wrong fields; missing {sorted(missing)}, unexpected {sorted(extra)}")
    data = {**_OPTIONAL_DEFAULTS, **data}

    for key in ("intent", "action", "text", "direction", "reason"):
        if not isinstance(data[key], str):
            raise ValueError(f"'{key}' must be a string")
    if type(data["element"]) is not int:  # noqa: E721 - bool must not pass as int
        raise ValueError("'element' must be an integer")
    if not isinstance(data["submit"], bool):
        raise ValueError("'submit' must be true or false")

    kind = data["action"]
    if kind not in ACTION_TYPES:
        raise ValueError(f"'action' must be one of {', '.join(ACTION_TYPES)}")

    # Fields that do not apply to this action are dropped, not trusted.
    uses_element = kind in ELEMENT_ACTION_TYPES
    element = data["element"] if uses_element and data["element"] >= 0 else None
    text = data["text"] if kind in ("type", "select", "press") else None
    if kind == "scroll" and data["direction"] in ("left", "right") and data["text"].strip():
        text = data["text"].strip()  # the row to swipe
    submit = data["submit"] if kind == "type" else False
    direction = data["direction"] if kind == "scroll" else None
    return Action(
        type=kind,
        intent=data["intent"].strip(),
        element=element,
        text=text,
        submit=submit,
        direction=direction,
        reason=data["reason"].strip(),
    )


def validate_action(action: Action, observation: Observation) -> None:
    """The rules every decision must pass before it is executed. Raises ValueError."""
    if action.type not in ACTION_TYPES:
        raise ValueError(f"unknown action '{action.type}'")
    if not action.intent:
        raise ValueError("'intent' must not be empty")

    if action.type in ELEMENT_ACTION_TYPES:
        if action.element is None:
            raise ValueError(f"'{action.type}' needs an element number from the current screen")
        element = observation.element(action.element)
        if element is None:
            raise ValueError(f"element {action.element} is not on the current screen")
        if not element.enabled:
            raise ValueError(f"element {action.element} is disabled")
        if (action.type if action.type != "long_press" else "click") not in element.actions:
            allowed = ", ".join(element.actions) or "nothing"
            raise ValueError(
                f"element {action.element} ({element.role}) does not support '{action.type}'; it supports: {allowed}"
            )
        if action.type == "type" and action.text is None:
            raise ValueError("'type' needs text")
        if action.type == "select":
            if not action.text:
                raise ValueError("'select' needs the option text")
            if element.role == "slider" and slider_place(action.text) is None:
                raise ValueError(f"element {action.element} is a slider: 'select' needs a place on it in percent, from "
                                 f"\"0%\" at its start to \"100%\" at its end, not '{action.text}'")
            if element.options and action.text not in element.options:
                raise ValueError(f"'{action.text}' is not one of the options of element {action.element}")
    elif action.element is not None:
        raise ValueError(f"'{action.type}' does not take an element")

    if action.type == "press" and action.text not in PRESS_KEYS:
        raise ValueError(f"'press' needs a key name in text, one of: {', '.join(PRESS_KEYS)}")
    if action.type == "scroll":
        if action.direction not in SCROLL_DIRECTIONS:
            raise ValueError("'scroll' needs direction up or down")
        if action.text:
            wanted = " ".join(action.text.split()).casefold()
            if not any(wanted in " ".join(shown.split()).casefold()
                       for shown in (observation.text, *observation.headings, *(e.name for e in observation.elements))):
                raise ValueError(f"no row on this screen shows '{action.text}'")
        elif not observation.can_scroll and action.direction == "down":
            # Only down: a page that Android does not call scrollable can still be turned sideways or pulled down to refresh.
            # Refusing the swipe a report asks for, three times, ended a run at its eighth step (capy-983, 2026-12-30).
            raise ValueError("this screen cannot be scrolled")
    if action.type == "fail" and not action.reason:
        raise ValueError("'fail' needs a reason")


def thinking_effort() -> str:
    """How long the model is asked to think at a turning point of a run (PARITY_THINK: low, medium, high or none)."""
    wanted = os.environ.get("PARITY_THINK", "").strip().lower() or "medium"
    return wanted if wanted in ("low", "medium", "high") else ""


def effort_for(client: Any, wanted: bool = True) -> dict[str, str]:
    """The extra argument for a call that should think longer, or nothing for a client that cannot."""
    effort = thinking_effort() if wanted and getattr(client, "supports_effort", False) is True else ""
    return {"effort": effort} if effort else {}


PICTURE_NOTE = (
    "\n\nThe attached picture is this same screen. Act by the numbers of the list; take from the picture what the list cannot "
    "say: what an icon without a name shows, which control is greyed out, what is marked red or as required, what is selected, "
    "what a drawn area such as a calendar or a chart holds. Where a control's name and its icon disagree, believe the icon. "
    "When the picture shows something that is not in the list, scroll, search or open another view to reach it.")


def bank_text() -> str:
    """ReasoningBank's memory items in place of our website memory (PARITY_BANK_FILE, docs/other-tools.md), at the end of the
    system message and with its own words, as its code does it. '' in every other run."""
    name = os.environ.get("PARITY_BANK_FILE", "").strip()
    return "\n\n" + Path(name).read_text(encoding="utf-8").strip() if name else ""


class LLMPolicy:
    """Asks an LLM for each step and accepts only decisions that pass the rules."""

    def __init__(self, client: LLMClient, decision_retries: int = 2) -> None:
        if decision_retries < 0:
            raise ValueError("decision_retries must not be negative")
        self._client = client
        self._retries = decision_retries
        self.name = client.name
        self.client = client  # the orchestrator reads the Muse side chat's address from it
        self.rejected: list[str] = []  # every rejected reply, kept for the audit trail
        self.system_prompt = system_prompt(task_mode()) + bank_text()  # the report mode's prompt when PARITY_TASK=report
        self.planned: list[Any] = []  # what the latest decision wants done after it (v2)
        self.hint = 0  # the website hint the latest decision works on (report_hints.sheet), 0 for none
        self.thought = ""  # the plan written with the latest decision, at a turning point of the run
        self.last_exchange: list[dict[str, Any]] = []  # the latest step's prompts and replies, for evidence

    def next_action(self, ctx: DecisionContext) -> Action:
        inner = getattr(self._client, "_inner", self._client)
        if scope := getattr(inner, "scope_decision", None):
            scope(ctx)
        if ctx.budget:
            from .journey_prompts import GUI, GUI_WITH_MEMORY
            from .journey_controller import message
            self.system_prompt = GUI_WITH_MEMORY if ctx.known_only else GUI
            base_prompt = message(ctx)
        else:
            base_prompt = build_user_prompt(ctx)
        from .android_model_context import APP_CONTENT_IMAGE_TRANSPORT_READY, MAX_IMAGE_BYTES, describe_controls, sensitive

        png = None
        context_bytes = 0
        if (ctx.platform in ("apk", "android") and ctx.synthetic_android_capture is not None
                and not ctx.signin and not sensitive(ctx.observation, ctx.android_context_sanitize)):
            extra = describe_controls(ctx.observation, ctx.android_context_sanitize)
            context_bytes = len(extra.encode("utf-8"))
            if extra:
                base_prompt += ("\n\nCurrent actionable Android controls (use only existing numbered actions; "
                                "pixel bounds are context, never tap coordinates):\n" + extra)
            if APP_CONTENT_IMAGE_TRANSPORT_READY and getattr(self._client, "supports_image_input", False):
                candidate = ctx.synthetic_android_capture()
                if (candidate and candidate.startswith(b"\x89PNG\r\n\x1a\n")
                        and len(candidate) <= MAX_IMAGE_BYTES):
                    png = candidate
        picture = None
        if png is None and ctx.picture is not None and getattr(self._client, "supports_picture", False):
            picture = ctx.picture()
            if picture:
                base_prompt += PICTURE_NOTE
        detail = "high" if ctx.look_closely else "low"
        effort = effort_for(self._client, ctx.think and not ctx.budget)
        last: Action | None = None  # the latest decision that could be read, though not performed
        problem: str | None = None
        reply_head = ""
        self.last_exchange = []
        self.planned = []
        self.hint = 0
        from .report_hints import line_count
        hint_lines = 0 if ctx.budget else line_count(ctx.hints)
        schema = planning_schema() if ctx.budget else hinted_schema() if hint_lines else DECISION_SCHEMA
        thinks = ctx.think and not ctx.budget
        if thinks:
            schema = thinking_schema(schema)
            base_prompt += PLAN_NOTE
        self.thought = ""
        attempts = self._retries + 1
        attempt_no = 0
        while attempt_no < attempts:
            attempt_no += 1
            prompt = base_prompt
            if problem is not None:
                prompt += (
                    f"\n\nYour previous reply was rejected: {problem}\n"
                    "Reply again with one valid decision for the current screen."
                )
                if "not valid JSON" in problem:
                    # Resending the same prompt gave the same empty or prose reply six times
                    # (transdroid-618, 2026-12-30). Name the exact shape instead. Same for every arm.
                    prompt += (
                        "\nReply with exactly this shape, filling in your decision: "
                        f"{_decision_skeleton(schema)}\n"
                        "The first character of your reply must be the opening brace {. "
                        "Write nothing before or after the JSON object."
                    )
            if png is not None:
                raw = self._client.decide(self.system_prompt, prompt, schema, image=png, **effort)
            elif picture:
                raw = self._client.decide(self.system_prompt, prompt, schema, image=picture, detail=detail, **effort)
            else:
                raw = self._client.decide(self.system_prompt, prompt, schema, **effort)
            attempt: dict[str, Any] = {"prompt": prompt, "reply": raw, **effort}
            if picture:
                attempt["picture"] = f"{detail}, {len(picture)} bytes"
            if png is not None or context_bytes:
                attempt.update(xml_context_bytes=context_bytes, screenshot_bytes=len(png or b""))
            self.last_exchange.append(attempt)
            try:
                plan: list[Any] = []
                if ctx.budget:
                    raw, plan = split_plan(raw)
                hint, thought = 0, ""
                if thinks:
                    raw, thought = split_thought(raw)
                if hint_lines:
                    raw, hint = split_hint(raw, hint_lines)
                action = last = parse_decision(raw)
                validate_action(action, ctx.observation)
                self.planned, self.hint, self.thought = plan, hint, thought
            except ValueError as exc:
                reply_head = raw[:200] if isinstance(raw, str) else repr(raw)[:200]
                if ctx.budget:
                    attempt["rejected"] = str(exc)
                    self.rejected.append(f"step {ctx.step_index + 1}: {exc} | reply head: {reply_head!r}")
                    raise
                problem = str(exc)
                if "not valid JSON" in problem and attempts < self._retries + 4:
                    # An empty or prose reply is a model hiccup, not a wrong step: transdroid-618 lost all
                    # three arms at step 1 to three non-JSON replies (2026-12-30). Give it more tries.
                    attempts += 1
                attempt["rejected"] = problem
                self.rejected.append(f"step {ctx.step_index + 1}: {problem} | reply: {raw!r}")
                continue
            return action
        # The reply head rides in the error text, so it reaches the run message and the summary
        # bottleneck (journey_report.bottleneck). Without it nobody can tell an empty reply from a
        # prose refusal from gateway error text (transdroid-618, 2026-12-30).
        text = (f"no valid decision after {attempts} attempts at step {ctx.step_index + 1}: {problem}"
                + (f"; reply head: {reply_head!r}" if reply_head else ""))
        if last is not None and last.type in ACTION_TYPES and last.intent:
            raise InvalidDecision(text, last, problem or "")
        raise PolicyError(text)

    def usage(self) -> dict[str, int]:
        return self._client.usage()


SCRIPT_MAX_WAITS = 5  # per scripted step; about 15-25 s on an emulator, 5-10 s in a browser


class ElementNotFound(PolicyError):
    """No element on the screen has the name a scripted step asks for."""


def match_element(
    observation: Observation, target: str, role: str | None = None, nth: int | None = None
) -> UiElement:
    """Find the element a scripted step names. Ambiguity is an error, never a guess."""
    wanted = target.strip().casefold()
    pool = [el for el in observation.elements if role is None or el.role == role]
    exact = [el for el in pool if el.name.strip().casefold() == wanted]
    candidates = exact or [el for el in pool if wanted in el.name.casefold()]
    role_note = f" with role '{role}'" if role else ""
    if not candidates:
        raise ElementNotFound(f"no element named '{target}'{role_note} on screen {observation.location!r}")
    if nth is not None:
        if not 0 <= nth < len(candidates):
            raise PolicyError(f"'{target}'{role_note}: nth={nth} but only {len(candidates)} match")
        return candidates[nth]
    if len(candidates) > 1:
        listing = "; ".join(el.describe() for el in candidates)
        raise PolicyError(f"'{target}'{role_note} is ambiguous on {observation.location!r}: {listing}")
    return candidates[0]


class ScriptedPolicy:
    """Replays fixed steps. Elements are found by name on the live screen, not by position.

    A screen that is still loading (a sign-in in progress, a list fetched from the
    server) may not show a step's element yet. Then the policy waits and looks again,
    at most `max_waits` times per step. A name that matches several elements, or a
    step that cannot be performed, still stops the run at once. Each wait is one step
    of the journey's step limit, so the allowance is kept well below that limit.
    """

    name = "scripted"

    def __init__(self, steps: list[dict[str, Any]], max_waits: int = SCRIPT_MAX_WAITS) -> None:
        self._steps = steps
        self._next = 0
        self._max_waits = max_waits
        self._waits = 0

    def next_action(self, ctx: DecisionContext) -> Action:
        if ctx.feedback.startswith("ERROR"):
            raise PolicyError(f"scripted step {self._next} failed: {ctx.feedback}")
        if self._next >= len(self._steps):
            return Action(type="done", intent="Finish the journey", reason="all scripted steps were carried out")
        step = self._steps[self._next]
        self._next += 1
        number = self._next
        kind = step["action"]
        intent = step.get("intent") or f"Scripted step {number}"
        element_id: int | None = None
        if kind in ELEMENT_ACTION_TYPES:
            target = step.get("target")
            # An element without a name (an icon button) is found by its role and position.
            if not isinstance(target, str) or (not target and step.get("nth") is None):
                raise PolicyError(f"scripted step {number}: '{kind}' needs a 'target'")
            try:
                element = match_element(ctx.observation, target, step.get("role"), step.get("nth"))
                # A control that is shown but still disabled (MoneyBuster's CONNECT stays off until the app has
                # checked the server address in the background) is waited for like one that is not shown yet.
                if not element.enabled:
                    raise ElementNotFound(f"'{target}' is shown but disabled")
                element_id = element.id
            except ElementNotFound as exc:
                if self._waits >= self._max_waits:
                    raise PolicyError(f"scripted step {number}: {exc} (waited {self._waits} times)") from exc
                self._waits += 1
                self._next -= 1  # the same step again after the wait
                return Action(type="wait", intent=f"Wait for '{target}' to appear (step {number})")
            self._waits = 0
        action = Action(
            type=kind,
            intent=intent,
            element=element_id,
            text=step.get("text") if kind in ("type", "select", "press", "scroll") else None,
            submit=bool(step.get("submit", False)) if kind == "type" else False,
            direction=step.get("direction") if kind == "scroll" else None,
            reason=step.get("reason", "scripted") if kind in ("done", "fail") else "",
        )
        try:
            validate_action(action, ctx.observation)
        except ValueError as exc:
            raise PolicyError(f"scripted step {number} is not allowed on this screen: {exc}") from exc
        return action

    def usage(self) -> dict[str, int]:
        return {}
