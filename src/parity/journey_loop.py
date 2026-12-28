"""The v2 GUI path. Every model decision consumes budget, including a refused or malformed one."""
from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
from dataclasses import asdict, replace
from itertools import count
from pathlib import Path

from .errors import ActionError, ConfigError, EnvError, PolicyError
from .journey_controller import Controller, readback
from .journeys.ahead import Ahead, carry
from .journey_evidence import area, signals, transition
from .journey_verify import view_title, checks, settled, tokens, screen_groups
from .models import (COMPLETED, ENV_ERROR, GAVE_UP, POLICY_ERROR, STEP_LIMIT, STUCK, Action, StepRecord)
from .policy import validate_action


def append(path, row):
    with Path(path).open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def save_guidance(save, row, action, obs, previous, *, setup=False, model=True, blocked=False):
    """Journal coarse public terminal evidence; never use it to judge the action."""
    if model and not setup and not blocked and action.type == "done":
        from .memory_scope import private_screen

        if not private_screen(obs):
            reason = " ".join((action.reason or "").casefold().split())
            headings = (" ".join(h.casefold().split()) for h in obs.headings)
            positive = re.compile(r"\b(?:successfully|saved|updated|created|recorded)\b", re.I)
            negative = re.compile(r"\b(?:not|never|failed|cannot|unable|error|invalid)\b", re.I)
            receipt = any(positive.search(m) and not negative.search(m) for m in obs.messages)
            row = dict(row, terminal_public_evidence=dict(
                reason_supplied=bool(reason),
                visible_receipt=receipt,
                heading_aligned=any(len(h) > 7 and h in reason for h in headings),
                previous_action_changed=previous,
            ))
    save("guidance.jsonl", row)


def decision(policy, ctx, deadline):
    # The SDK's timeout is per read. Bound the entire operation including session checks and retries.
    client = getattr(policy, "_client", None)
    inner = getattr(client, "_inner", client)
    if inner and hasattr(inner, "deadline"):
        inner.deadline = deadline
    result = queue.Queue()

    def ask():
        try:
            result.put(policy.next_action(ctx))
        except Exception as exc:
            result.put(exc)

    threading.Thread(target=ask, daemon=True).start()
    try:
        reply = result.get(timeout=max(0, deadline - time.monotonic()))
    except queue.Empty:
        raise TimeoutError("model deadline expired") from None
    if time.monotonic() >= deadline:
        raise TimeoutError("late decision discarded")
    if isinstance(reply, Exception):
        raise reply
    return reply


SIGNIN_SETTLE_S = (1.0, 1.0, 1.5)
DONE_SETTLE_S = (.5, 1.0, 1.5, 2.0)  # after "done": the app's last write may still be syncing


def sample(watch, evaluator, groups, effect, deadline, final=False):
    reads = [watch.read_now()]
    for delay in (.35, .75):
        data = checks(evaluator.task, reads[-1], evaluator.ids)
        if data["fresh"] and settled(evaluator.task, data, groups):
            if effect != "confirmed" or data.get("product", True):
                break
        if time.monotonic() + delay >= deadline:
            break
        time.sleep(delay)
        reads.append(watch.read_now())
    if final:
        # A completion claim is judged on one read otherwise: a write that lands a moment later made a correct
        # "done" an unverified completion. Read again, bounded, until the requested state shows. Never a pass by
        # itself: every read is still checked by the same rules, and the final score waits for a settled state.
        for delay in DONE_SETTLE_S:
            data = checks(evaluator.task, reads[-1], evaluator.ids)
            if data["fresh"] and data.get("success"):
                break
            if time.monotonic() + delay >= deadline:
                break
            time.sleep(delay)
            reads.append(watch.read_now())
    return reads


def run_v2(driver, policy, goal, limits, log, recorder, fill, signin, hide, watch, evaluator):
    from .loop import LoopResult, _hidden, _target_of
    from .drivers.android import AndroidDriver
    from .android_model_context import APP_CONTENT_IMAGE_TRANSPORT_READY

    if (isinstance(driver, AndroidDriver) and os.getenv("PARITY_OPENAI_IMAGE_INPUT") == "1"
            and not APP_CONTENT_IMAGE_TRANSPORT_READY):
        log("Android image input unavailable: app-only image capture is not attested; using text")

    def save(name, row):
        if recorder:
            append(recorder.folder / name, row)

    def marker(kind):
        row = dict(event=kind, step=len(steps) + 1, monotonic=time.monotonic())
        save("flight.jsonl", row)
        if os.getenv("PARITY_FLIGHT"):
            append(os.environ["PARITY_FLIGHT"], row)

    steps = []
    marker("start")
    obs = _hidden(driver.observe(), hide)
    # Never attach a plan during sign-in, even when the next phase is guided.
    controller = Controller(goal, (), evaluator.variant, limits.max_repeats)
    start = time.monotonic()
    setup = True
    boundary = 0
    deadline = start + 900
    maximum = min(limits.max_steps, 150)
    open_ended = getattr(evaluator, "budget_policy", "capped") == "open_ended"
    stop_flag = os.getenv("PARITY_TASK_STOP_FILE") if open_ended else None
    ahead = Ahead()

    def shows_signed_in(view):
        return area(view) != "login" and any(
            label.casefold() in signals(view).casefold() for label in evaluator.task.signed_in)

    def reread():
        return _hidden(driver.observe(), hide)

    def swipe(view, direction):
        try:
            driver.act(Action("scroll", "Look for a planned control", direction=direction), view)
        except ActionError:
            return None
        return reread()

    def ask(context, until, step):
        """One model decision. A call that failed is made once more: one lost reply in some 2,000 ended a run at its first
        step (kol-b, 2026-12-22)."""
        try:
            return decision(policy, context, until)
        except PolicyError as exc:
            if until is not None and time.monotonic() >= until:
                raise
            detail = (hide or str)(str(exc))[:240]
            log(f"step {step}: the model call failed ({detail}); asking once more")
            save("flight.jsonl", dict(event="asked_again", step=step, reason=detail, monotonic=time.monotonic()))
            return decision(policy, context, until)

    for index in count():
        began = time.monotonic()
        if stop_flag and Path(stop_flag).is_file():
            return LoopResult(GAVE_UP, "Stopped by operator", steps)
        if open_ended and not setup:
            remaining, seconds = None, None
        else:
            remaining = min(maximum - index, (50 - index if setup else 100 - (index - boundary)))
            if remaining <= 0 or began >= deadline:
                break
            seconds = int(deadline - began)
        # No journey deadline in open-ended task mode. Each model request remains bounded.
        request_deadline = deadline if deadline is not None else began + 240
        planned = None
        if ahead:
            try:
                # A web page lists its controls further down as well: there is nothing to look for.
                planned, obs = ahead.next(obs, reread, swipe if obs.platform == "android" else None)
            except EnvError:
                ahead.drop()  # the step below meets the same problem and reports it
        if planned is None and (note := ahead.take_note()):
            controller.last = (controller.last + " " + note).strip()
        ctx, audit, local = controller.prepare(obs, setup, signin, index, remaining, seconds, planned=planned is not None)
        if (not setup and local is None and isinstance(driver, AndroidDriver)
                and getattr(evaluator, "synthetic_android_fixture", False) is True
                and os.getenv("PARITY_ANDROID_TASK_CONTEXT") == "1"):
            ctx.synthetic_android_capture = lambda current=obs: driver.model_screenshot(current)
            ctx.android_context_sanitize = hide or str
        marker("decision")
        error, terminal, invalid = "", "", False
        try:
            if planned is not None:
                action = planned
            elif local is not None:
                action = local
            else:
                action = ask(ctx, request_deadline, index + 1)
                plan = getattr(policy, "planned", [])
                # The app may have gone on while the model was deciding (a list that arrived, a dialog that closed).
                now = driver.peek() if hasattr(driver, "peek") else None
                if now is not None:
                    now = _hidden(now, hide)
                if now is not None and now.fingerprint() != obs.fingerprint():
                    now = reread()  # judged on the settled screen, never in the middle of a change
                    same = carry(action, obs, now)
                    if same is None:
                        obs = now
                        ctx, audit, own = controller.prepare(obs, setup, signin, index, remaining, seconds)
                        controller.execution.local = controller.own = None
                        if own is not None:
                            audit.update(local=False)  # this decision is the model's
                        action = ask(ctx, request_deadline, index + 1)
                        plan = getattr(policy, "planned", [])
                        save("flight.jsonl", dict(event="decided_again", step=index + 1, monotonic=time.monotonic()))
                    else:
                        ahead.load(plan, obs, controller.app_label if ctx.known_only else None)
                        plan, action, obs = None, same, now
                if plan is not None:
                    ahead.load(plan, obs, controller.app_label if ctx.known_only else None)
            if setup and shows_signed_in(obs):
                # The account's first screen came while the model was deciding: the sign-in is over, and what it decided
                # belongs to the task. Without this the whole task ran as sign-in, without memory (inv-a trial,
                # 2026-12-21).
                action = Action("wait", "Signed in")
            validate_action(action, obs)
        except (TimeoutError, PolicyError, EnvError, ConfigError, ValueError) as exc:
            invalid = isinstance(exc, ValueError)
            terminal = "" if invalid else ENV_ERROR if isinstance(exc, (ConfigError, EnvError)) else POLICY_ERROR
            error = str(exc)[:240] if invalid else type(exc).__name__
            if isinstance(exc, ConfigError):
                error = "v2 configuration error"
                # Keep the classification string stable, but say which failure it was.
                log(f"configuration error detail: {(hide or str)(str(exc))[:240]}")
            action = Action("wait", "No valid decision")
        decided = time.monotonic()
        target = obs.element(action.element)
        step = StepRecord(index=index + 1, intent=action.intent, action=action.to_dict(),
                          target=_target_of(obs, target) if target else None, location=obs.location,
                          source="website_memory" if local is not None else "llm_ahead" if planned is not None else "llm")
        log(f"step {step.index}: {step.describe()}" + (f" (scrolled {ahead.looked}x to it)" if ahead.looked else ""))
        if recorder:
            recorder.before_action(step, obs, policy, driver)
        refused = "" if error else controller.refuse(obs, action) or ""
        late = deadline is not None and time.monotonic() >= deadline
        after = obs
        performed = False
        acted = stabilized = time.monotonic()
        if late:
            error, terminal = "Late response discarded", STEP_LIMIT
        elif refused:
            error = refused
        elif not error and action.type not in ("done", "fail") and not (setup and shows_signed_in(obs)):
            marker("action")
            try:
                actual = replace(action, text=fill(action.text)) if fill and action.type == "type" and action.text else action
                driver.act(actual, obs)
                performed = action.type != "wait"
            except ActionError as exc:
                error = (hide or str)(str(exc))[:180]
            except EnvError as exc:
                error = str(exc) if str(exc).startswith("APK isolation failed") else "Driver interrupted"
                terminal = ENV_ERROR
            stabilized = time.monotonic()
            try:
                after = _hidden(driver.observe(), hide)
                error = error or getattr(driver, "left_app", "") or readback(obs, action, after)
            except EnvError as exc:
                error = str(exc) if str(exc).startswith("APK isolation failed") else "Observation unavailable"
                terminal = ENV_ERROR
        observed = time.monotonic()
        step.changed = (obs.fingerprint() != after.fingerprint() or
                        [(e.focused, e.selected, e.invalid) for e in obs.elements] !=
                        [(e.focused, e.selected, e.invalid) for e in after.elements])
        step.error = error or None
        steps.append(step)
        look = getattr(driver, "redrawn", None) if recorder else None
        effect, warning = controller.observe(step.index, obs, action, after, error, bool(refused), performed, setup,
                                             redrawn=look and (lambda: look(recorder.picture(step.index), target)))
        step.changed = step.changed or effect == "redrawn"
        ahead.after(obs, action, after, performed and not error and not refused and not warning
                    and not controller.cleared and (
            step.changed or action.type in ("type", "press", "scroll")))
        public = None if setup or terminal == ENV_ERROR else transition(step.index, goal, obs, action, after, effect, error)
        if public:
            save("visible.jsonl", public)
            # Private local replay, separate from the bounded, transferable compiler source.
            def redacted_view(view):
                return asdict(replace(view, elements=tuple(replace(e, bounds=None) for e in view.elements),
                                      location="", picture=""))
            save("ui.jsonl", dict(step=step.index, before=redacted_view(obs), action=action.to_dict(), after=redacted_view(after),
                                   error=error, refused=bool(refused), budget=ctx.budget, warning=warning,
                                   typed_check=getattr(driver, "typed_check", "") if action.type == "type" else "",
                                   not_responding=getattr(driver, "not_responding", 0),
                                   reopened=getattr(driver, "reopened", 0),
                                   performed=performed, source=step.source, max_repeats=limits.max_repeats))
        if recorder:
            recorder.after_action(step, decided - began, observed - acted)
        previous_action = next((p for p in reversed(steps[:-1]) if
                                p.action.get("type") not in ("done", "fail", "wait")), None) if action.type == "done" else None
        prior_changed = previous_action.changed if previous_action and not previous_action.error else None
        save_guidance(save, dict(audit, step=step.index, action=action.type, effect=effect,
                                 local_check=controller.execution.last_check,
                                 operation=area(obs), target=target.name if target and not setup else "",
                                 after=area(after), warning=bool(warning)),
                      action, obs, prior_changed, setup=setup, model=local is None and planned is None, blocked=bool(error))
        signed_in = shows_signed_in(after)
        if setup and not signed_in and not terminal and area(obs) == "login" and area(after) != "login":
            # The page after the sign-in can still be loading its signed-in content: Komga's dashboard showed only its
            # menu, the agent searched away, and the whole task ran as setup with no state read (2026-12-20).
            pause = getattr(time, "sleep", None)
            for wait in SIGNIN_SETTLE_S if pause else ():
                pause(wait)
                try:
                    again = _hidden(driver.observe(), hide)
                except EnvError:
                    break
                if shows_signed_in(again):
                    after, signed_in = again, True
                    break
        captured = time.monotonic()
        groups = [] if setup else screen_groups(after)
        done = action.type == "done"
        reads = [None] if setup or terminal == ENV_ERROR else sample(
            watch, evaluator, groups, effect, deadline or captured + (6 if done else 2), done)
        end = time.monotonic()
        event = dict(step=step.index, phase="setup" if setup else "task", signed_in=signed_in,
                     seconds=round(end - start, 4), tokens=tokens(policy.usage()), task_sha=evaluator.task.sha,
                     state=reads[-1], prior_samples=reads[:-1], groups=groups,
                     package_after=after.location.partition("/")[0] if after.platform == "android" else "",
                     isolation_failed=error.startswith("APK isolation failed"),
                     view=view_title(after) if not setup else "",
                     entered_view=bool(performed and view_title(after) and view_title(after) != view_title(obs)),
                     overview_entered=view_title(after).casefold() == "stock overview"
                     and view_title(obs).casefold() != "stock overview",
                     performed=performed, hint=bool(audit["hint"]), local=local is not None, ahead=planned is not None, looked=ahead.looked,
                     memory=audit["memory"], refused=bool(refused), invalid=invalid,
                     hint_available=audit["hint_available"], local_available=audit["local_available"],
                     hint_replaced=bool(audit["hint_available"] and local is not None),
                     plan_facts=audit["plan_facts"], fact=audit["selected"] if audit["memory"] else "",
                     local_match=controller.execution.last_check == "matched",
                     action_type=action.type, action_error=bool(error),
                     hint_chars=audit["memory_chars"], repeated_hint=audit["repeated"],
                     hint_tokens_estimate=(audit["memory_chars"]+3)//4,
                     late=late or (deadline is not None and end > deadline), loop=bool(warning), blocked=effect == "blocked",
                     duplicate=bool(refused and controller.pending), false_done=False,
                     timing=dict(model=decided-began, gui=stabilized-acted, settle=observed-stabilized, probes=end-captured,
                                 evidence=acted-decided + captured-observed))
        evaluator.events.append(event)
        result = evaluator.to_dict(reads[-1])
        event["false_done"] = action.type == "done" and not result["verified"]
        save("verification.jsonl", event)
        if terminal or event["late"]:
            return LoopResult(STEP_LIMIT if event["late"] else terminal, error or "deadline", steps)
        if result["verified"]:
            return LoopResult(COMPLETED, "Verified with current screen and fresh state", steps)
        if action.type in ("done", "fail"):
            return LoopResult(GAVE_UP, "Unverified completion" if action.type == "done" else action.reason, steps)
        if warning and warning[0] == "stop":
            return LoopResult(STUCK, warning[1], steps)
        if setup and signed_in:
            if isinstance(driver, AndroidDriver):
                driver.isolate(setup=False, combined=True)
            boundary, deadline, setup = step.index, None if open_ended else end + 1800, False
            controller = Controller(goal, evaluator.plan, evaluator.variant, limits.max_repeats)
            ahead.drop()
        obs = after
    return LoopResult(STEP_LIMIT, "Setup failed" if setup else "Task budget exhausted", steps)
