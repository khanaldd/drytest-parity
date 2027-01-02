"""The controlled step loop.

Each step has four fixed stages, in the style of ScenGen:
  1. Observe  - the driver returns the settled screen.
  2. Decide   - the policy proposes one step; rules accept or reject it.
  3. Execute  - the driver performs it. No LLM is involved.
  4. Supervise - rules check whether the screen changed, whether the app crashed,
                 and whether the journey is stalling.
Every step is recorded.
"""

from __future__ import annotations

from collections import Counter
import dataclasses
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .config import Limits
from .drivers.android_parse import NAMELESS
from .drivers.base import Driver
from .errors import ActionError, AppCrashed, EnvError, PolicyError
from .models import (
    COMPLETED,
    CRASHED,
    GAVE_UP,
    POLICY_ERROR,
    STALLED,
    STEP_LIMIT,
    STUCK,
    Observation,
    StepRecord,
)
from .picture import taker as picture_taker
from .policy import DecisionContext, InvalidDecision, Policy, validate_action
from .models import Action
from .runmemory import RunMemory, controls_of, find_control, merge_notes, screen_key
from .secretvalues import MARKER
from .tarpit import LoopGuard, place_of, same_place
from .stopping import DataWatch, website_change
from .trail import MAX_AUTOPILOT_STREAK, Edge, TrailSession, resolve_control, resolve_text

# A value typed into the same field of the app this many times is not typed again: a saving step is done once and
# may be tried once more (Mobile-Agent-E and LLMigrate cap retries; Guardian, ISSTA 2024, found that 36% of an LLM
# agent's actions repeated earlier ones when only the prompt forbade it). On 2026-12-07 qBitController's agent typed
# the share ratio and saved it five times, because the app did not keep it (the bug).
MAX_SAME_ENTRY = 2
MAX_SAME_ENTRY_UNSAVED = 5  # while nothing has been stored since the first of them: then it is no second save

def value_given(text: str, sources: list[str]) -> bool:
    """Whether a typed text is given to the agent: empty, a hidden-value marker such as <<password>>, or written
    (as a whole or a piece, ignoring case and spacing) in the goal, the memory or the sign-in text."""
    value = " ".join(text.split()).casefold()
    if not value or MARKER.fullmatch(text.strip()):
        return True
    return any(value in " ".join(source.split()).casefold() for source in sources if source)


def value_refused(text: str) -> str:
    return (f"REFUSED, not performed: the value {json.dumps(text, ensure_ascii=False)} is not written in the GOAL, "
            "the EXACT STEPS or the SIGN-IN block. Type only values given there, exactly as written (a shorter piece "
            "of one, for example to search, is fine).")


def entry_refused(steps_before: list[int]) -> str:
    done = " and ".join(f"step {n}" for n in steps_before)
    return (f"REFUSED, not performed: {done} already typed this value into this field. A saving step is done at "
            "most twice; the test reads the server itself and compares it. Go on with the rest of the task, or "
            "answer done if nothing is left.")


MAX_DONE_REFUSALS = 2  # times the memory's unfinished parts hold back an agent that says it is done

DONE_REFUSED = ("NOT ACCEPTED yet: the website's memory lists a part of the task that your steps have not done. If you "
                "have done it in the app, say done again. ")

# Asked once in every app run of a bug report, with memory and without. Invoice Ninja's run with memory said done after
# another way to the same end than the reported one, and had not met the bug (2026-12-22).
REPORT_CHECK = ("NOT ACCEPTED yet; this is asked once in every run. Read the report again: with which action does its "
                "problem come? If you have not done that very action yet, by the control, tab, list, setting and order "
                "the report names, do it now, also if you reached the same end another way. If something you entered has not been saved or sent yet, save or send "
                "it now, as it stands: the test reads the server, not the screen. An edit is one only if a value was changed before it was saved. What the app itself changed, lost or left out after a save stays as it is: do not enter it again "
                "and do not repair it. If the reported problem has not "
                "shown although you did all this, and the application has a second way to the same function (another menu, its settings), "
                "do it that way too. If all that is so, say done again.")

# Asked once more, in both app runs of a report on stored data, when the server holds nothing new at all. With GPT-6 Luna 12 of 198
# app runs ended so: a form filled in or a file chosen, and never saved (2026-12-31).
NOTHING_STORED = ("NOT ACCEPTED yet; this is asked once. The test read the server: it holds nothing new or changed since this run began. "
                  "A result that is only seen on the screen does not count. If the report's steps create, change, save, upload or send "
                  "something, finish that now with the control that stores it. If the application is not connected to the account of the "
                  "SIGN-IN block, or what you saved is in a local calendar, list or storage of the phone, that is why: connect it, or "
                  "make the record again in the account's. If you have done all that and the application stored nothing, say done again.")

# A report names one way, one order and one kind of data; the run that ends at the first "done" has tried one reading of it. Of the
# 15 bugs the run with memory missed on 2027-01-01, eight ended so after 18 to 46 of 100 steps, most with another way open. The
# rule asks for the next attempt every time and in every app run of a report; it says nothing of what the test has seen.
MAX_ATTEMPTS = 5
ATTEMPT_STEPS = 8  # no new attempt with fewer steps left
NEXT_ATTEMPT = ("NOT ACCEPTED: every run makes up to {most} attempts at the report, each in another way; this starts attempt {n}. Earlier "
                "attempts ended with: {ended}. Do not repeat them. If the last one left something typed that is not saved or sent yet, save or "
                "send it first, as it stands: the test reads the server, not the screen. Then read the report again, word by word. First leave out what you did that the "
                "report does not have: a setting you changed on the way, or a change that in the report could not be made. An error that the "
                "report does not speak of (something missing, overlapping or not valid) is not its problem: enter what the application "
                "accepts. Then go through the reported action again from its start. What is different in this attempt is {way} "
                "Only if the application has nothing like that, change something else no earlier attempt has changed. Say in the intent "
                "what is different this time.")
# One for each further attempt, in this order. Until 2027-01-02 the agent was given the whole list to choose from and took the nearest:
# squeezer-694 made nine alarms by five "other ways" that all went in by the same menu; the settings have the function too.
ATTEMPT_WAYS = (
    "THE WAY IN: reach the same function from another place of the application (its settings, its main menu, the menu or a long press "
    "on the record, another tab), not from the one used so far, also when a note names that one.",
    "THE VALUE AND THE RECORD: the report's own value if you have not used it, else an everyday one, longer or larger, that has the "
    "same feature the report speaks of; in a new record, or in one that was there already and has more in it.",
    "THE ORDER AND THE CONTROL: the reported action before other settings are changed, save in between, leave and open again; and "
    "another control or gesture for the same entry.",
    "HOW FAR IT GOES: to its very end, and on to what a user does next.",
)

GIVE_UP_REFUSED = ("NOT ACCEPTED, the run goes on: nothing shows yet that you are stuck. Try another way to the goal: "
                   "another control, another screen, or the app's menu. If what you miss is a record (a document, an entry, a "
                   "list), it may not exist yet: make it yourself, then go on. The tool ends the run by itself when the "
                   "task's change has been stored, and also when you go round in circles.")


def _target_of(observation: Any, target: Any) -> dict[str, Any]:
    """Role, name, and the position among elements with the same role and name (as match_element counts)."""
    wanted = target.name.strip().casefold()
    same = [el for el in observation.usable if el.role == target.role and el.name.strip().casefold() == wanted]
    found = {"role": target.role, "name": target.name, "nth": next(i for i, el in enumerate(same) if el.id == target.id)}
    if target.where and target.name.strip() in ("", NAMELESS):
        found["where"] = target.where  # nothing else tells this step's control from the others without a name
    return found


def _opened(before: Observation, after: Observation) -> str:
    """What a control without a name brought up: the first names on the new screen that were not there before.

    Kitshn's meal-plan form has six selectors without a name. The steps so far listed each as 'click on ""', and one run
    opened the date nine times while looking for the meal type (2026-12-22)."""
    known = {el.name.strip().casefold() for el in before.elements}
    new = [el.name.strip()[:40] for el in after.elements if el.name.strip() and el.name.strip().casefold() not in known]
    return ", ".join(new[:4])[:120]


# Nextcloud's app showed an empty list with its plus button switched off after the sign-in; the agent waited four times until it
# opened the same list from the menu, and there it was (nextcloud-7925, 2026-12-24).
WAITED_IN_VAIN = (" That was wait number {n} in a row without a change, so another one will hardly help. Have the application load "
                  "this screen anew: open the same place again from its menu{pull}, or go on another way.")
PULL = ", or pull its list down (scroll up)"
def _difference(before: Observation, after: Observation) -> str:
    """What is new on a screen that is still the same one, in the app's own words; '' on another screen.

    "The screen changed" was all an agent heard when Grocy answered a tap with "Recipe is not on server" at the far end of a
    long screen, and when a tap only raised the servings by one: one run tapped that plus 80 times (grocy-585, kitshn-352,
    2026-12-31)."""
    if before.location != after.location or not same_place(place_of(before), place_of(after)):
        return ""

    def words(seen: Observation) -> list[str]:
        found = [part for text in (*seen.messages, *seen.headings, seen.text) for part in text.split(" | ")]
        found += [f"{e.name}: {e.value}" if e.role == "textbox" and e.value.strip() else e.name for e in seen.elements]
        return [" ".join(part.split()) for part in found if part.strip()]

    known = {part.casefold() for part in words(before)}
    new = list(dict.fromkeys(part for part in words(after) if part.casefold() not in known))
    return "; ".join(f'"{part[:90]}"' for part in new[:4])


def _emptied(before: Observation, after: Observation) -> str:
    """The field that a tap has emptied, or ''. Paperless Mobile's X beside the server address was taken for "go on" and pressed
    five times in each run, and every time the address was typed again (paperless-mobile-303, 2027-01-01)."""
    had, has = ([e for e in seen.elements if e.role == "textbox" and not e.beyond] for seen in (before, after))
    if before.location != after.location or len(had) != len(has):
        return ""
    return next((old.name for old, new in zip(had, has, strict=True)
                 if old.value.strip() and not new.value.strip() and (new.name.startswith(old.name) or old.name.startswith(new.name))), "")


def _clearing(observation: Observation, steps: list[StepRecord]) -> dict[int, str]:
    """A remark at each control without a name that emptied a field before. Told only once, right after it, both runs typed
    the address anew and pressed the same X again (paperless-mobile-303, 2027-01-01)."""
    known = {(s.location, s.target.get("where", "")): s.cleared for s in steps if s.cleared and s.target and not s.target["name"].strip()}
    return {e.id: f'pressed before: it emptied "{known[observation.location, e.where]}"' for e in observation.elements
            if not e.name.strip() and (observation.location, e.where) in known}


_PLACE = re.compile(r"(\d+)% across, (\d+)% down")
_PROGRESS = re.compile(r"(?<![\d.,])\d{1,3} ?%|\b\d+ ?(?:/|of) ?\d+\b")


def _page_turners(observation: Observation) -> dict[int, str]:
    """Two buttons without a name at the left and the right edge of one line at the bottom: previous and next page, as in a
    wizard or a reader. In eight runs of four wger bugs the right one was on the screen, in three also named in the loop
    warning, and the page was closed each time instead (2027-01-01). Only what such a pair usually is, both app runs alike, and only
    where the screen shows how far one is: a picture editor turns the picture with such a pair."""
    left, right = {}, {}
    if not _PROGRESS.search(" | ".join([observation.text, *(e.name for e in observation.elements)])):
        return {}
    for e in observation.elements:
        spot = _PLACE.search(e.where)
        if e.role != "button" or e.name.strip() not in ("", NAMELESS) or e.beyond or spot is None or int(spot[2]) < 80:
            continue
        if int(spot[1]) <= 12 or int(spot[1]) >= 88:
            (left if int(spot[1]) <= 12 else right)[int(spot[2])] = e.id
    notes = {}
    for down, one in left.items():
        if (other := next((number for at, number in right.items() if abs(at - down) <= 1), None)) is not None:
            notes[one] = "one of a pair at both edges: usually the previous page"
            notes[other] = "one of a pair at both edges: usually the next page"
    return notes


def _unknown_icon(observation: Observation, steps: list[StepRecord]) -> bool:
    """Whether the screen has a control without a name that this run has not used: only the finer picture shows what it is. With
    the coarse one the X beside Paperless Mobile's address was still taken for "go on" (paperless-mobile-303, 2027-01-01)."""
    used = {s.target.get("where", "") for s in steps if s.target and not s.target["name"].strip()}
    return any(not e.name.strip() and not e.beyond and e.role != "textbox" and e.where not in used for e in observation.elements)


def _untried(observation: Observation, steps: list[StepRecord], most: int = 10) -> str:
    """The controls of this screen that no step has used, for the loop warning. In 11 of 13 runs that went round in circles
    the control they needed was on the screen and never pressed, mostly an icon without a name (2026-12-31)."""
    used = {(s.target["role"], s.target["name"].strip().casefold(), s.target.get("where", "")) for s in steps if s.target}
    left = [e for e in observation.elements if e.enabled and "click" in e.actions and e.role != "textbox"
            and (e.role, e.name.strip().casefold(), e.where if e.name.strip() in ("", NAMELESS) else "") not in used]
    left.sort(key=lambda e: bool(e.beyond))
    return "; ".join(e.describe()[:110] for e in left[:most])


def _untried_before(passed: list[tuple[int, Observation]], now: Observation, steps: list[StepRecord], since: int) -> str:
    """The same for the other screens the loop goes through. At the warning the agent has often just left the page with the
    control it needs: in eight runs of four wger bugs the arrow to the next page of a workout was never named, and the page was
    opened and closed again until the run was stopped (2027-01-01)."""
    texts, here = [], place_of(now)
    places: list[tuple[int, Observation, int]] = []  # last step there, the screen, how often
    for index, seen in passed:
        if index < since or same_place(place_of(seen), here):
            continue
        at = next((k for k, (_, other, _n) in enumerate(places) if same_place(place_of(other), place_of(seen))), None)
        if at is None:
            places.append((index, seen, 1))
        else:
            places[at] = (index, seen, places[at][2] + 1)
    # A screen with an unused icon without a name first: a control with a name was seen and passed over.
    for index, seen, _ in sorted(places, key=lambda p: ('""' not in _untried(p[1], steps, 6), -p[2], -p[0])):
        left = _untried(seen, steps, 6)
        if left and len(texts) < 2:
            name = " ".join(seen.text.split())[:60]
            texts.append(f"on the screen of step {index}" + (f' ("{name}")' if name else "") + f": {left}")
    return "; ".join(texts)


SWIPED_AWAY = (" Nothing of the earlier screen is left: if a form, a sheet or a photo was open, this swipe closed it, and what was not "
               "saved is gone.")
REDRAWN = "The step was performed. The control now looks different (another picture or colour); nothing else changed."


def _redrawn(driver: Any, recorder: Any, step: StepRecord, target: Any) -> bool:
    """Whether a tapped control looks different although the screen reads the same: a tick in a box that the layout does
    not list. "No visible effect" was said of two ticks that were made, and an agent that believes it may tap once more
    and take the tick away (Deck #1720, 2026-12-23)."""
    look, picture = getattr(driver, "redrawn", None), getattr(recorder, "picture", None)
    if look is None or picture is None or target is None or step.action.get("type") not in ("click", "long_press"):
        return False
    try:
        return bool(look(picture(step.index), target))
    except Exception:  # noqa: BLE001 - a picture that cannot be had must not end a run
        return False


def _marked(driver: Any, action: Any, observation: Observation) -> str:
    """The fields an app marks in red after a tap that did nothing, for every app run; '' when there are none."""
    look = getattr(driver, "red_fields", None)
    if look is None or action.type != "click":
        return ""
    try:
        return ", ".join(f'"{name}"' for name in look(observation))
    except Exception:  # noqa: BLE001 - a picture that cannot be had must not end a run
        return ""


def _entry(observation: Observation, action: Any) -> tuple[str, str, bool] | None:
    """(field, value, with Enter) of a typed value, for the cap on typing the same value into the same field. Hidden values
    (<<password>>) are left out: signing in again is not a save. A value sent with Enter is another step than the value
    alone: after two typings that a server's form had not taken, the same address with Enter was refused, and Enter was
    what the form wanted (paperless-mobile-303, 2026-12-23)."""
    if action.type != "type" or not (action.text or "").strip() or MARKER.fullmatch(action.text.strip()):
        return None
    target = observation.element(action.element)
    if target is None:
        return None
    # Fields without a name are told apart by their place: Trackhop's four counted as one (2026-12-22).
    field = target.name if target.name.strip() not in ("", NAMELESS) else f"{target.name} {target.where}"
    return (" ".join(field.split()).casefold(), " ".join(action.text.split()).casefold(), bool(action.submit))


MAX_RESTARTS = 5  # app restarts to leave a loop, per run, before the run is ended as stuck

MAX_REOPENED = 2  # how often an app is opened again after a crash that is not the reported bug
CRASHED_ELSEWHERE = ("The app closed by itself (a crash) and was opened again. You are at the app's start screen; what was saved is still "
                     "there, an unsaved form is not. This crash is not the reported problem: go on with the report.")
RESTARTED = ("The app was closed and started again, because the run was going round in circles. You are at the app's "
             "start screen; what you stored on the server is still there, a form that was not saved is gone: do not look for what it "
             "held, make it anew. If a sign-in was refused before, check first that you are signed in. Start again with the first "
             "reported step that is not done yet, and go another way than before.")


def _ways_gone(steps: list[StepRecord], most: int = 6) -> str:
    """The controls this run has used most, for a restart: contacts-182 went between "More options" and the middle of one screen
    three times over, twice right after a restart (2027-01-01)."""
    counts = Counter((s.target["role"], s.target["name"].strip()) for s in steps
                     if s.target and s.target["name"].strip() and s.action["type"] in ("click", "long_press"))
    used = [f'{role} "{name[:50]}" {n} times' for (role, name), n in counts.most_common(most) if n >= 3]
    places = list(dict.fromkeys(s.location.rsplit(".", 1)[-1] for s in steps if s.location))
    return ((" Used most so far, without getting there: " + "; ".join(used) + "." if used else "")
            + (f" Parts of the app opened so far: {', '.join(places[-12:])}." if len(places) > 1 else "")
            + (" What you look for may be in a part you have not opened: the menu of the app's first screen, its settings, or "
               "another screen that shows the same record." if used else ""))


class _NoExchange:
    """Stands for the policy in the recorder when the test chose the step itself: there is no LLM exchange to keep."""


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def enters_value(action: Action, observation: Observation, values: list[str]) -> bool:
    """Whether a step enters one of the values of the part that comes now: it types or chooses that text, or taps a
    control with that name (a row of a list, an option). Values shorter than three characters match too much."""
    if action.type in ("type", "select"):
        text = _norm(action.text or "")
    elif action.type == "click":
        target = observation.element(action.element)
        text = _norm(target.name) if target is not None else ""
    else:
        return False
    if len(text) < 3:
        return False
    return any(len(v) >= 3 and (v in text or text in v) for v in map(_norm, values))


def trail_action(edge: Edge, observation: Observation, values: list[str], tag: str = "") -> Action | None:
    """The step of a trail as an action on this screen, or None when this screen cannot take it: the control is not
    there or disabled, a slot of the trail has no value in this run, or the action would not pass the rules."""
    phrase = {"click": f"open {edge.there_desc}", "type": "enter this run's value from the memory",
              "select": "choose this run's value from the memory", "press": f"press {edge.text}",
              "back": "go back", "scroll": f"scroll {edge.text}"}[edge.kind]
    intent = f"(from the trail of an earlier run) {phrase}"
    action: Action | None = None
    if edge.kind == "back":
        action = Action(type="back", intent=intent)
    elif edge.kind == "press":
        action = Action(type="press", intent=intent, text=edge.text or None)
    elif edge.kind == "scroll":
        action = Action(type="scroll", intent=intent, direction=edge.text or None)
    else:
        control = resolve_control(edge, values, tag)
        element = find_control(observation, control) if control is not None else None
        if element is None:
            return None
        if edge.kind == "click":
            action = Action(type="click", element=element, intent=intent)
        else:
            text = resolve_text(edge, values, tag)
            if text is None:
                return None
            action = Action(type=edge.kind, element=element, text=text, submit=edge.submit and edge.kind == "type",
                            intent=intent)
    try:
        validate_action(action, observation)
    except ValueError:
        return None
    return action


@dataclass
class LoopResult:
    status: str
    message: str
    steps: list[StepRecord]
    crash: str | None = None
    bug_step: int | None = None  # the step after which the stored data showed the reported bug (bugsign.BugWatch)


def _masked(action: Action) -> bool:
    """A typed secret (<<password>>): a password box shows the same dots before and after, so the step shows no
    visible effect although it typed (2026-12-10: every sign-in counted it as a stall, and retyping was refused)."""
    return action.type == "type" and bool(MARKER.fullmatch((action.text or "").strip()))


def _hidden(observation: Observation, hide: Callable[[str], str] | None) -> Observation:
    """The screen with secrets blanked out of every name, value and text, for the policy to read."""
    if hide is None:
        return observation
    elements = tuple(dataclasses.replace(e, name=hide(e.name), value=hide(e.value),
                                         group=hide(e.group), tooltip=hide(e.tooltip), where=hide(e.where),
                                         options=tuple(hide(o) for o in e.options))
                     for e in observation.elements)
    return dataclasses.replace(observation, elements=elements, text=hide(observation.text),
                               title=hide(observation.title), location=hide(observation.location),
                               groups=tuple(map(hide, observation.groups)), headings=tuple(map(hide, observation.headings)),
                               messages=tuple(map(hide, observation.messages)),
                               text_beyond=hide(observation.text_beyond))


def _observe_or_crash(driver: Any, steps: list[StepRecord], reopen: Callable[[str], bool] | None = None) -> Any:
    """The screen after a step. When it cannot be read because the app crashed, the app is opened again (`reopen`), or that is
    said, with the steps so far."""
    try:
        return driver.observe()
    except EnvError as exc:
        crash = driver.crash_report()
        if crash:
            if reopen is not None and reopen(crash):
                return driver.observe()
            raise AppCrashed(crash, steps) from exc
        raise


def run_steps(
    *,
    driver: Driver,
    policy: Policy,
    goal: str,
    hints: list[str],
    limits: Limits,
    log: Callable[[str], None],
    recorder: Any = None,
    fill: Callable[[str], str] | None = None,
    signin: str = "",
    hide: Callable[[str], str] | None = None,
    watch: Any = None,
    memory: Callable[[], list[str]] | None = None,
    recovery_memory: Callable[[], list[str]] | None = None,
    run_memory: bool = False,
    marks: Callable[[Observation], dict[int, str]] | None = None,
    trail: TrailSession | None = None,
    part_values: Callable[[int], list[str]] | None = None,
    replan: Callable[[], str] | None = None,
    max_restarts: int = MAX_RESTARTS,
    stats: dict[str, int] | None = None,
    agent_progress: Any = None,
    run_tag: str = "",
    free_values: bool = False,
    report_route: Callable[[Observation, bool], list[str]] | None = None,
    bug_watch: Any = None,
    milestone_watch: Any = None,
    known: Any = None,
) -> LoopResult:
    """See _run_steps. The trails the run learned are saved when it ends, however it ends."""
    try:
        return _run_steps(
            driver=driver, policy=policy, goal=goal, hints=hints, limits=limits, log=log, recorder=recorder, fill=fill,
            signin=signin, hide=hide, watch=watch, memory=memory, recovery_memory=recovery_memory, run_memory=run_memory, marks=marks, trail=trail,
            part_values=part_values, replan=replan, max_restarts=max_restarts, stats=stats if stats is not None else {},
            agent_progress=agent_progress, run_tag=run_tag, free_values=free_values, report_route=report_route,
            bug_watch=bug_watch, milestone_watch=milestone_watch, known=known)
    finally:
        if trail is not None:
            trail.save()


_SAVE_WORDS = re.compile(r"\b(?:save|submit|confirm|create|store|send|complete|finish|done)\b", re.I)
_CANCEL_WORDS = re.compile(r"\b(?:cancel|discard|close without saving)\b", re.I)
_NEW_WORDS = re.compile(r"\b(?:new|add|create|plus)\b|\+", re.I)


def _unsaved_form(observation, steps) -> str:
    """Why done must wait on this screen, or ''.

    Two early-done shapes (2026-12-29): an edit form with Save and Cancel where the agent changed a choice
    and said done without Save (etar-1686, then it tapped Cancel), and a fresh form opened after a save
    where nothing was entered yet (fossify-1019: first event saved, second form opened, done). The message
    names no bug and no expected result; it only makes the agent finish or leave the form on purpose."""
    names = [str(el.name or "") for el in observation.usable if getattr(el, "enabled", True)]
    save = next((n for n in names if _SAVE_WORDS.search(n) and not _CANCEL_WORDS.search(n)), "")
    if not save:
        return ""
    cancel = any(_CANCEL_WORDS.search(n) for n in names)
    entered = opened_new = picked = False
    for step in reversed(steps):
        kind = (step.action or {}).get("type")
        if kind in ("done", "fail", "wait"):
            continue
        target = str((step.target or {}).get("name") or "")
        if kind == "click" and _SAVE_WORDS.search(target) and not _NEW_WORDS.search(target):
            break  # the last save: what came after it is what counts
        if kind in ("type", "select"):
            entered = True
        elif kind == "click" and step.changed:
            if _NEW_WORDS.search(target):
                opened_new = True
            elif cancel:
                entered = True  # a choice made inside an edit form, not yet saved
            elif not opened_new:
                picked = True  # a tap that changed the form after it was opened: an item added, a box ticked
    if entered and cancel:
        return (f"NOT ACCEPTED yet: this form is still open with \"{save}\" showing, and you changed it "
                "without saving. Tap the save control now, do not tap Cancel, then reopen the record and "
                "look at it. Then say done again.")
    if opened_new and picked and not entered:
        # Invoice Ninja's invoice held the item the report is about, added with taps alone; told that nothing was entered
        # and to leave without saving, the agent discarded it (invoiceninja-234, 2026-12-31).
        return (f"NOT ACCEPTED yet: this form is still open with \"{save}\" showing. What you added to it is not saved. If it belongs "
                "to the report's steps, fill in what the form still asks for and save it, then say done again.")
    if opened_new and not entered:
        return ("NOT ACCEPTED yet: you opened a new form after your last save and entered nothing in it. "
                "Check the count in your task: if another record or item is still to make, fill this form "
                "with the exact values and save it. If the report is about what such a new form has chosen or filled in by itself, "
                "leave that as it is, enter only what the form cannot do without, and save it: what the form shows counts only once it is stored. If none is left, leave this form without saving, check "
                "the list, and only then say done again.")
    return ""


def _run_steps(
    *,
    driver: Driver,
    policy: Policy,
    goal: str,
    hints: list[str],
    limits: Limits,
    log: Callable[[str], None],
    recorder: Any,
    fill: Callable[[str], str] | None,
    signin: str,
    hide: Callable[[str], str] | None,
    watch: Any,
    memory: Callable[[], list[str]] | None,
    recovery_memory: Callable[[], list[str]] | None,
    run_memory: bool,
    marks: Callable[[Observation], dict[int, str]] | None,
    trail: TrailSession | None,
    part_values: Callable[[int], list[str]] | None,
    replan: Callable[[], str] | None,
    max_restarts: int,
    stats: dict[str, int],
    agent_progress: Any,
    run_tag: str,
    free_values: bool,
    report_route: Callable[[Observation, bool], list[str]] | None,
    bug_watch: Any = None,
    milestone_watch: Any = None,
    known: Any = None,
) -> LoopResult:
    """Drive one journey to an end state. EnvError from the driver is not caught here.

    `milestone_watch` (pilot.MilestoneWatch, every condition of the journey pilot and its website run alike) checks the
    task's milestones after every step, on the stored data and the screen the step led to: the run ends as completed
    when every milestone is reached and the success check holds, and as STEP_LIMIT when the budget after the setup is
    used up. The agent is told neither.

    `bug_watch` (bugsign.BugWatch, both APK runs of report mode alike) reads the stored data after every step that
    read it: when the data shows the reported bug, and still shows it a moment later, the run ends there as completed
    (LoopResult.bug_step), so that steps after the bug (checking, saving again) are not counted.

    `known` (ways.KnownWay) is what an earlier run with memory did in this app: a step of it is performed without asking
    the LLM (`source` "known_way") where the screen is exactly the one it was done on; the LLM decides everywhere else.

    `fill` (secretvalues.SecretValues.fill) replaces markers such as <<password>> in typed text
    just before the step is performed. The step record keeps the marker, so the real value
    reaches neither the LLM's history nor the logs.

    `hide` (App.redact) blanks secrets out of the screen before the policy reads it: a token typed into a
    field that is not a password field is otherwise shown on the next screen.

    `recorder` (an evidence.Evidence) receives every step: the screen, the LLM exchange,
    a screenshot and the timings. The driver's optional `highlight` outlines the chosen
    element before the step is performed, so a person watching sees what is about to happen.

    `watch` (a stopping.DataWatch) reads the stored data after every performed step: each step records what it
    stored, and when the watch says the task's change has been made, the run ends there as completed. The tool, not
    the LLM, decides that. `memory` gives the memory lines anew before each step (the exact memory shows which part
    is done and which comes now); without it, `hints` are given as they are.

    `run_memory` keeps the run's own memory (runmemory.RunMemory) and shows it: what each control did earlier in
    the run, beside that control, and the screens seen more than once. `marks` gives the website memory's notes
    for the elements of a screen (guide.Guide.marks). In an app run driven by the LLM, a value is typed into the
    same field at most MAX_SAME_ENTRY times.

    `trail` (trail.TrailSession) holds the ways to the parts of the task that earlier runs of this app took: they are
    shown beside the controls, and a step of the way that is safe to repeat is performed by the test itself, without
    asking the LLM (`source` "memory" in the step record). A way is learned when the stored data shows that a part
    was reached. `part_values` gives the values of a part (to tell where its form begins). `replan` gives the memory's
    words for the part that comes now: they are added to the loop warning. Before a run is ended as stuck or stalled,
    the app is restarted up to `max_restarts` times (the Android driver's `restart_app`) and the agent starts again
    from the memory. `stats` receives the counts: restarts, memory_steps, llm_steps, trail_failed.
    """
    if getattr(milestone_watch, "protocol", None) == "v2":
        from .journey_loop import run_v2
        return run_v2(driver, policy, goal, limits, log, recorder, fill, signin, hide, watch, milestone_watch)
    steps: list[StepRecord] = []
    passed: list[tuple[int, Observation]] = []  # every screen the agent decided on, with its step
    restarts = 0
    autopilot_streak = 0
    boundary = max(agent_progress.done if agent_progress is not None else 0, watch.done if watch is not None else 0)
    # Ways to parts the agent's own steps reached but the stored data does not show (a bug that stores nothing): kept
    # only if the run ends with every part done by the agent's steps, or when the server confirms the part later.
    pending: dict[int, list[Any]] = {}
    stats.update(restarts=0, memory_steps=0, trail_failed=0)
    observation = driver.observe()
    target_package = (observation.location.partition("/")[0] if free_values and driver.platform == "android"
                      and "/" in observation.location else "")
    visited_packages = {target_package}
    feedback = "The journey has just started."
    stall = 0
    waits = 0  # in a row, without any change
    # Fixed steps (a script, a replay) are carried out as written; only an LLM's choices are watched for loops.
    guard = LoopGuard(limits.max_repeats) if getattr(policy, "name", "") != "scripted" else None
    # The values of the memory (the product's name with this run's random tag): written as a mark in the names of the
    # screens, so that a way learned in one run is found again in the next.
    mask = tuple(sorted({" ".join(v.split()) for part in range(len(trail.keys) if trail is not None else 0)
                         for v in (part_values(part) if part_values is not None else []) if len(" ".join(v.split())) >= 3},
                        key=len, reverse=True))
    if len(run_tag.strip()) >= 3:
        mask = (*mask, run_tag.strip())  # the tag alone, after the values that hold it
    # Kept when it is shown (run_memory) and also when a trail records the way (record_only trails: a run that is not
    # given the run memory still teaches the next ones); shown only with run_memory.
    runmem = RunMemory(mask) if (run_memory or trail is not None) else None
    done_refusals = 0
    report_checked = stored_checked = False
    attempts: list[str] = []  # what the agent said at the end of each attempt at the report
    # The model is asked to write a plan before its step: at the start of a report's run, after a loop, a restart or a refused
    # done, and when a second step in a row did nothing. The latest plan stays in view.
    think_until = 0 if guard is not None and free_values and milestone_watch is None and driver.platform == "android" else -1
    plan_now, planned_at = "", 0
    form_refusals = 0  # times done is held back on an unsaved or untouched new form
    if runmem is not None:
        runmem.seen(observation)
    typed: dict[tuple[str, str, bool], list[int]] = {}  # (field, value, with Enter) -> the steps that typed it (app runs)

    picture = picture_taker(driver)
    crashes, crash_note = 0, ""

    def reopen(crash: str) -> bool:
        """The app closed with a crash that is not the reported bug: open it again, as its user would. False: end the run.

        Only for a report about stored data. Read You 0.12 crashes on some of the ways out of a new account, which its report
        is not about, and three of four app runs ended there after 10 to 20 steps (readyou-398, 2026-12-31)."""
        nonlocal crashes, crash_note
        again = getattr(driver, "reopen_after_crash", None)
        if bug_watch is None or again is None or crashes >= MAX_REOPENED:
            return False
        again()
        crashes += 1
        stats["other_crashes"] = crashes
        typed.clear()  # an unsaved form is gone
        if guard is not None:
            guard.after_restart(len(steps))
        crash_note = CRASHED_ELSEWHERE
        what = next((line.strip() for line in crash.splitlines() if "Exception" in line or "Error" in line and "FATAL" not in line), "")
        log(f"  the app crashed, not the reported bug: opened again ({crashes} of at most {MAX_REOPENED}). {what[:200]}")
        return True

    def recover(reason: str) -> bool:
        """Start the app again instead of ending the run, up to max_restarts times. False: end the run."""
        nonlocal restarts, observation, stall, feedback, think_until
        restart = getattr(driver, "restart_app", None)
        if guard is None or restart is None or restarts >= max_restarts:
            return False
        try:
            restart()
            observation = driver.observe()
        except Exception as exc:  # noqa: BLE001 - a failed restart ends the run as it would have ended
            log(f"  restart to leave the loop failed: {exc}")
            return False
        restarts += 1
        stats["restarts"] = restarts
        guard.after_restart(len(steps))
        typed.clear()  # the restarted app can have discarded the entire unsaved form
        stall = 0
        feedback = RESTARTED + _ways_gone(steps)
        think_until = len(steps)
        if known is not None:
            known.restarted()
        if runmem is not None:
            runmem.seen(observation)
        log(f"  RESTARTED the app ({restarts} of at most {max_restarts}) to leave the loop: {reason}")
        return True

    for index in range(limits.max_steps):
        # The pilot's budget counts every decision after the setup, refused ones too, so it is checked before each one.
        if milestone_watch is not None and (spent := milestone_watch.over_budget(index)):
            log(f"  STOPPED after step {index}: {spent}")
            return LoopResult(STEP_LIMIT, f"not finished: {spent}", steps)
        # The report guide is selected from the current screen, including the very first decision.
        if report_route is not None:
            current_hints = report_route(observation, stall == 1 or feedback.startswith(RESTARTED))
        elif recovery_memory is not None and (stall == 1 or feedback.startswith(RESTARTED)):
            current_hints = recovery_memory()
        elif memory is not None and not (free_values and index == 0):
            current_hints = memory()
        else:
            current_hints = hints
        # The part that comes now, for the trail: the further of the agent's own steps (progress.py: it misses a part
        # whose saving control has other words in the app than on the website) and the stored data. It only selects
        # which learned way applies; the agent is not told what the server stored.
        part_now = max(agent_progress.done if agent_progress is not None else 0,
                       watch.done if watch is not None else 0)
        part_vals = part_values(part_now) if part_values is not None else []
        trail_notes = (trail.notes(part_now, screen_key(observation, mask), controls_of(observation), part_vals,
                                    run_tag)
                       if trail is not None and watch is not None else {})
        notes = merge_notes(runmem.notes(observation) if runmem is not None and run_memory else {},
                            marks(observation) if marks is not None else {}, trail_notes, _clearing(observation, steps), _page_turners(observation))
        if hide is not None:
            notes = {element: hide(note) for element, note in notes.items()}
        shown = _hidden(observation, hide)
        passed.append((index, shown))
        ctx = DecisionContext(
            goal=goal,
            platform=driver.platform,
            observation=shown,
            history=steps,
            hints=current_hints,
            feedback=feedback,
            step_index=index,
            max_steps=limits.max_steps,
            signin=signin,
            notes=notes,
            run_lines=[hide(line) if hide is not None else line
                       for line in [*(runmem.lines() if runmem is not None and run_memory else []),
                                    *(known.lines() if known is not None else []),
                                    *([f"YOUR PLAN (written at step {planned_at}; follow it or change it when the screens tell you more): {plan_now}"]
                                      if plan_now else [])]],
            picture=picture if shown == observation else None,  # never a picture of a screen with a secret on it
            look_closely=(stall > 0 or _unknown_icon(observation, steps)
                          or (guard is not None and guard.warned_at is not None and index - guard.warned_at <= 5)),
            think=guard is not None and (stall == 2 or index == think_until),
        )
        started = time.monotonic()
        piloted: tuple[int, int, Any] | None = None  # (part, step of its trail, the trail's step) when the test chose
        if (trail is not None and trail.autopilot and watch is not None and guard is not None
                and autopilot_streak < MAX_AUTOPILOT_STREAK):
            try:
                found = trail.next_edge(part_now, screen_key(observation, mask))
                if found is not None:
                    piloted_action = trail_action(found[1], observation, part_vals, run_tag)
                    if piloted_action is not None:  # else this screen cannot take it (yet): the agent decides now
                        piloted = (part_now, found[0], found[1])
            except Exception as exc:  # noqa: BLE001 - a fault in a trail must never end a run: the agent goes on alone
                trail.autopilot = False
                piloted = None
                log(f"  the trail of earlier runs is not used any more in this run: {type(exc).__name__}: {exc}")
        known_action = known.next_action(observation) if known is not None and piloted is None else None
        local_report = None
        if report_route is not None and current_hints and known_action is None:
            stats["hints_available"] = stats.get("hints_available", 0) + 1
            if not stall and not feedback.startswith(RESTARTED) and piloted is None and hasattr(report_route, "propose"):
                local_report = report_route.propose(ctx.observation)
                if local_report:
                    stats["local_available"] = stats.get("local_available", 0) + 1
        try:
            if piloted is not None:
                action = piloted_action
            elif known_action is not None:
                action = known_action
            elif local_report:
                action = local_report
            else:
                action = policy.next_action(ctx)
                if report_route is not None and current_hints:
                    stats["guided"] = stats.get("guided", 0) + 1
                    stats["guide_chars"] = stats.get("guide_chars", 0) + len("\n".join(current_hints))
            # Policies validate their own decisions; this second check is the gate
            # that nothing unvalidated can pass.
            validate_action(action, observation)
        except InvalidDecision as exc:
            if guard is None:
                if recorder is not None:
                    recorder.decision_failed(index + 1, policy, str(exc))
                return LoopResult(POLICY_ERROR, str(exc), steps)
            aimed = observation.element(exc.action.element)
            step = StepRecord(index=index + 1, intent=exc.action.intent, action=exc.action.to_dict(),
                              target=_target_of(observation, aimed) if aimed else None, location=observation.location,
                              source="llm", hint=0, error=f"REFUSED, not performed: {exc.problem}", changed=False)
            if recorder is not None:
                recorder.before_action(step, observation, policy, driver)
                recorder.after_action(step, time.monotonic() - started, 0.0)
            steps.append(step)
            feedback = f"{step.error}. Choose another kind of step for this screen."
            stall += 1
            stats["invalid_decisions"] = stats.get("invalid_decisions", 0) + 1
            log(f"  step {step.index} refused: {exc.problem}")
            if stall >= limits.max_stall:
                reason = f"{stall} steps in a row had no effect"
                if not recover(reason):
                    return LoopResult(STALLED, reason, steps)
            continue
        except PolicyError as exc:
            if recorder is not None:
                recorder.decision_failed(index + 1, policy, str(exc))
            return LoopResult(POLICY_ERROR, str(exc), steps)
        except ValueError as exc:
            if recorder is not None:
                recorder.decision_failed(index + 1, policy, str(exc))
            return LoopResult(POLICY_ERROR, f"the policy returned an invalid decision: {exc}", steps)
        decide_s = time.monotonic() - started
        by_test = piloted is not None or known_action is not None
        if not by_test and not local_report and isinstance(thought := getattr(policy, "thought", ""), str) and thought:
            plan_now, planned_at = thought, index + 1
            stats["plans"] = stats.get("plans", 0) + 1
            log(f"  plan: {thought[:400]}")
        hint = getattr(policy, "hint", 0) if not by_test and not local_report else 0
        if hint:
            stats["hinted"] = stats.get("hinted", 0) + 1

        target = observation.element(action.element)
        step = StepRecord(
            index=index + 1,
            intent=action.intent,
            action=action.to_dict(),
            target=_target_of(observation, target) if target else None,
            location=observation.location,
            source=("website_memory" if local_report else "memory" if piloted is not None
                    else "known_way" if known_action is not None else "llm"),
            hint=hint if type(hint) is int else 0,  # noqa: E721
        )
        log(f"step {step.index}: {step.describe()}")
        highlight = getattr(driver, "highlight", None)
        if highlight is not None:
            try:
                highlight(action, observation)
            except Exception:  # noqa: BLE001 - an outline is only for people watching
                pass
        if recorder is not None:
            recorder.before_action(step, observation, _NoExchange() if by_test or local_report else policy, driver)

        # free_values (report mode, report_task.py): the task is a bug report with no values, so the agent chooses its own
        # where the report and the memory give none; only a made-up secret is a problem, and secrets are markers.
        if (action.type == "type" and guard is not None and not free_values
                and not value_given(action.text or "", [goal, signin, *current_hints])):
            # The LLM may only type what the test gave it: an invented value would be stored and compared as if the
            # task had asked for it.
            step.error = value_refused(action.text or "")
            step.changed = False
            steps.append(step)
            feedback = step.error
            stall += 1
            log(f"  step {step.index} refused: the value typed is not given in the goal, the memory or the sign-in")
            if piloted is not None:  # a step of the trail the rules refuse is not tried again in this run
                trail.mark_failed(piloted[0], piloted[1])
                stats["trail_failed"] = stats.get("trail_failed", 0) + 1
            if recorder is not None:
                recorder.after_action(step, decide_s, 0.0)
            if stall >= limits.max_stall:
                reason = f"{stall} steps in a row had no effect"
                if not recover(reason):
                    return LoopResult(STALLED, reason, steps)
            continue

        entry = _entry(observation, action) if guard is not None and driver.platform == "android" else None
        # The cap is against saving the same thing again. A sign-in form that emptied itself, or a search made again after the
        # record was made, is no such thing (kitchenowl-759, grocy-758, paperless-mobile-303, 2026-12-31).
        cap = (MAX_SAME_ENTRY if watch is None or entry is None or entry not in typed
               or any(s.stored for s in steps[typed[entry][0] - 1:]) else MAX_SAME_ENTRY_UNSAVED)
        if entry is not None and len(typed.get(entry, [])) >= cap:
            step.error = entry_refused(typed[entry])
            step.changed = False
            steps.append(step)
            feedback = step.error
            stall += 1
            log(f"  step {step.index} refused: this value was typed into this field {len(typed[entry])} times already")
            if known_action is not None:
                known.drove(None)
            if piloted is not None:  # a step of the trail the rules refuse is not tried again in this run
                trail.mark_failed(piloted[0], piloted[1])
                stats["trail_failed"] = stats.get("trail_failed", 0) + 1
            if recorder is not None:
                recorder.after_action(step, decide_s, 0.0)
            if stall >= limits.max_stall:
                reason = f"{stall} steps in a row had no effect"
                if not recover(reason):
                    return LoopResult(STALLED, reason, steps)
            continue

        # A warning long ago was about another place: one about the sign-in form let a run give up 14 steps later, at the first
        # empty list (paperless-mobile-303, 2027-01-01). After one refusal such a run may end.
        stuck = guard is not None and guard.warned_at is not None and (
            len(steps) + 1 - guard.warned_at <= 8 or any(s.error == GIVE_UP_REFUSED for s in steps))
        if action.type == "fail" and guard is not None and not stuck:
            # Giving up is the LLM's guess until the loop guard has seen it go round in circles. Accepted only
            # then (VLAA-GUI: "repetition alone does not establish task infeasibility"; here, without even
            # repetition, nothing does). It costs a step, so the step and stall limits still end such a run.
            step.error = GIVE_UP_REFUSED
            step.changed = False
            steps.append(step)
            feedback = GIVE_UP_REFUSED
            stall += 1
            log(f"  step {step.index}: giving up is not accepted yet (no sign of being stuck)")
            if recorder is not None:
                recorder.after_action(step, decide_s, 0.0)
            if stall >= limits.max_stall:
                reason = f"{stall} steps in a row had no effect"
                if not recover(reason):
                    return LoopResult(STALLED, reason, steps)
            continue

        if (action.type == "done" and not report_checked and guard is not None and free_values
                and milestone_watch is None and driver.platform == "android" and len(steps) + 1 < limits.max_steps):
            # Not on the last step: the run would then end as out of steps instead of done.
            report_checked = True
            step.error = REPORT_CHECK
            step.changed = False
            steps.append(step)
            feedback = REPORT_CHECK
            think_until = len(steps)
            log(f"  step {step.index}: done is not accepted yet: the agent is asked once whether it did the reported action")
            if recorder is not None:
                recorder.after_action(step, decide_s, 0.0)
            continue

        if (action.type == "done" and not stored_checked and bug_watch is not None and isinstance(watch, DataWatch)
                and driver.platform == "android" and len(steps) + 1 < limits.max_steps):
            now = watch.read_now()
            # An app that syncs in the background has not sent it yet: fossify-1019's first event took 80 s, was called "nothing
            # stored" after 20, and the agent then made the next one by hand in the right calendar (2026-12-31). Once it took more than 90 s (2027-01-02).
            patience = time.monotonic() + (180 if limits.bug_wait_s >= 90 else limits.bug_wait_s)
            while now is not None and not website_change(watch.before, now) and time.monotonic() < patience:
                time.sleep(5)
                now = watch.read_now()
            if now is not None and not website_change(watch.before, now):
                stored_checked = True
                step.error = feedback = NOTHING_STORED
                step.changed = False
                steps.append(step)
                log(f"  step {step.index}: done is not accepted yet: nothing is stored on the server, the agent is told so once")
                if recorder is not None:
                    recorder.after_action(step, decide_s, 0.0)
                continue

        if (action.type == "done" and guard is not None and agent_progress is not None and replan is not None
                and done_refusals < MAX_DONE_REFUSALS
                and agent_progress.done < len(getattr(agent_progress, "parts", ()))):
            # Said done while the website's memory still lists a part the agent's own steps have not done (the memory,
            # not the server, says so). The agent may say it again: the progress marks can lag behind (a saving control
            # with other words in the app).
            done_refusals += 1
            step.error = DONE_REFUSED + replan()
            step.changed = False
            steps.append(step)
            feedback = step.error
            log(f"  step {step.index}: done is not accepted yet ({done_refusals} of at most {MAX_DONE_REFUSALS}): "
                "the memory lists a part not done")
            if recorder is not None:
                recorder.after_action(step, decide_s, 0.0)
            continue

        if (action.type == "done" and guard is not None and driver.platform == "android"
                and form_refusals < 2 and len(steps) + 3 < limits.max_steps):
            form_check = _unsaved_form(observation, steps)
            if form_check:
                form_refusals += 1
                stats["form_refusals"] = form_refusals
                step.error = form_check
                step.changed = False
                steps.append(step)
                feedback = step.error
                log(f"  step {step.index}: done is not accepted yet ({form_refusals} of at most 2): "
                    "an unsaved form is still open")
                if recorder is not None:
                    recorder.after_action(step, decide_s, 0.0)
                continue

        if (action.type in ("done", "fail") and guard is not None and free_values and milestone_watch is None
                and driver.platform == "android" and len(attempts) + 1 < MAX_ATTEMPTS
                and len(steps) + 1 + ATTEMPT_STEPS <= limits.max_steps):
            attempts.append(" ".join((action.reason or action.intent).split())[:220])
            stats["attempts"] = len(attempts) + 1
            step.error = feedback = NEXT_ATTEMPT.format(
                most=MAX_ATTEMPTS, n=len(attempts) + 1, way=ATTEMPT_WAYS[len(attempts) - 1], ended=" / ".join(f"({n}) {said}" for n, said in enumerate(attempts, 1)))
            step.changed = False
            steps.append(step)
            # The same screens and values come again, now on purpose: no circle and no second save.
            guard.after_restart(len(steps))
            typed.clear()
            stall, form_refusals, think_until = 0, 0, len(steps)
            if report_route is not None and hasattr(report_route, "next_attempt"):
                report_route.next_attempt()
            log(f"  step {step.index}: {action.type} is not accepted yet: attempt {len(attempts) + 1} of at most {MAX_ATTEMPTS} starts")
            if recorder is not None:
                recorder.after_action(step, decide_s, 0.0)
            continue

        if action.type in ("done", "fail"):
            steps.append(step)
            if recorder is not None:
                recorder.after_action(step, decide_s, 0.0)
            if action.type == "done":
                if trail is not None and agent_progress is not None and pending and (
                        agent_progress.done >= len(getattr(agent_progress, "parts", ())) > 0):
                    # The agent finished and its own steps did every part of the memory, but the server shows nothing
                    # stored (the bug can be that nothing is stored): the way it took is the test of this app version.
                    for part, way in pending.items():
                        trail.learn(part, way)
                    pending.clear()
                return LoopResult(COMPLETED, action.reason, steps)
            return LoopResult(GAVE_UP, action.reason, steps)

        # The steps the test takes from a trail are not the agent's to be refused or counted as going round: the trail
        # checks each one itself (the screen it reaches), and a way goes back to screens it has seen (Back to a form).
        refusal = guard.refuse(observation, action) if guard is not None and not by_test else None
        if refusal is not None:
            # Not performed: it did nothing on this very screen before. It still costs a step.
            step.error = refusal
            step.changed = False
            steps.append(step)
            feedback = refusal
            stall += 1
            log(f"  step {step.index} refused: it had no effect on this same screen before")
            if piloted is not None:  # a step of the trail the rules refuse is not tried again in this run
                trail.mark_failed(piloted[0], piloted[1])
                stats["trail_failed"] = stats.get("trail_failed", 0) + 1
            if recorder is not None:
                recorder.after_action(step, decide_s, 0.0)
            if stall >= limits.max_stall:
                reason = f"{stall} steps in a row had no effect"
                if not recover(reason):
                    return LoopResult(STALLED, reason, steps)
            continue

        acted = time.monotonic()
        before = observation
        try:
            performed = action
            if fill is not None and action.type == "type" and action.text:
                performed = dataclasses.replace(action, text=fill(action.text))
            driver.act(performed, observation)
            if action.type == "type" and getattr(driver, "added", False) is True:
                step.action["added"] = True  # typed on behind what the field held (bugsign: "whole")
        except ActionError as exc:
            step.error = str(exc)
            step.changed = False
            steps.append(step)
            feedback = f"ERROR: the step could not be performed: {exc}"
            stall += 1
            if piloted is not None:
                trail.mark_failed(piloted[0], piloted[1])
                stats["trail_failed"] = stats.get("trail_failed", 0) + 1
                autopilot_streak = 0
            log(f"  step {step.index} failed: {exc}")
            if known_action is not None:
                known.drove(None)
            observation = _observe_or_crash(driver, steps, reopen)
            if guard is not None and not by_test:
                guard.record(step.index, before, action, observation, False)
            elif guard is not None:
                guard.record_dead(step.index, before, action, False)
            if runmem is not None:
                runmem.record(step.index, before, action, observation, False, failed=True)
        else:
            new_observation = _observe_or_crash(driver, [*steps, step], reopen)
            if known_action is not None:
                new_observation = known.settle(driver.observe, new_observation)
            step.changed = new_observation.fingerprint() != observation.fingerprint()
            redrawn = not step.changed and _redrawn(driver, recorder, step, observation.element(action.element))
            step.changed = step.changed or redrawn
            steps.append(step)
            waits = waits if action.type == "wait" else 0
            if step.changed and action.type == "click" and step.target and not step.target["name"].strip():
                shown = _opened(observation, new_observation)
                if shown:
                    step.target["opened"] = shown
            if action.type == "wait":
                feedback = "Waited. " + ("The screen changed." if step.changed else "The screen is unchanged.")
                waits = 0 if step.changed else waits + 1
                if waits > 1:
                    feedback += WAITED_IN_VAIN.format(n=waits, pull=PULL if driver.platform == "android" else "")
            elif step.changed:
                stall = 0
                feedback = REDRAWN if redrawn else "The step was performed and the screen changed."
                if action.type == "scroll":
                    left_names = {e.name for e in before.elements if e.name}
                    if (action.direction in ("up", "down") and left_names and new_observation.elements
                            and not left_names & {e.name for e in new_observation.elements}):
                        feedback += SWIPED_AWAY
                    elif guard is not None and guard.has_seen(new_observation):
                        feedback += (f" It shows what was seen before this step already. Moving {action.direction} goes on that way; to look "
                                     "over a page, keep to one direction to its end.")
                elif action.type == "click" and (gone := _emptied(before, new_observation)):
                    step.said = f'the field "{gone}" is empty now'
                    step.cleared = gone
                    feedback += f' This emptied the field "{gone}": that control clears it, it does not go on.'
                elif not redrawn and (new := _difference(before, new_observation)):
                    step.said = hide(new) if hide is not None else new
                    feedback += f" It is still the same screen; new on it: {step.said}."
            elif _masked(action):
                feedback = ("The hidden value was typed. A password box shows the same dots before and after, so the "
                            "screen looks unchanged; do not type it again, go on.")
            else:
                stall += 1
                feedback = "The step was performed but had no visible effect on the screen."
                log(f"  step {step.index} had no visible effect")
                if marked := _marked(driver, action, new_observation):
                    feedback += (f" On the screen the application marks in red, which the text here does not show: {marked}. "
                                 "It may refuse the step until that is filled in or changed.")
                    log(f"    marked in red on the screen: {marked}")
            said = getattr(driver, "said", "")
            if isinstance(said, str) and said:
                # A toast is in no window's text and gone in two seconds: the agent never knew of it. It stays in the list of
                # steps: one step later MoneyBuster's "at least one activated member is required" was forgotten (2026-12-31).
                step.said = f'"{hide(said) if hide is not None else said}"'
                feedback += f' The application showed this message for a moment: "{hide(said) if hide is not None else said}"'
                log(f"    the application showed for a moment: {hide(said) if hide is not None else said}")
            left = getattr(driver, "left_app", "")
            if isinstance(left, str) and left:  # Back, a web page or another app: the driver went back to the app
                left = hide(left) if hide is not None else left
                feedback += f" {left}."
                log(f"    the agent is told: {left}")
            if known_action is not None:
                stats["known_steps"] = stats.get("known_steps", 0) + 1
                if not known.drove(new_observation):
                    stats["known_surprises"] = known.surprises
                    feedback += (" The test did this step as an earlier run did, but the screen is not the one it led to "
                                 "then. Look at it and go on yourself.")
                    log(f"  step {step.index}: the screen is not the one this step led to before; the agent goes on")
                if known.over:
                    log(f"  the known way ends here: {known.over}")
            if local_report:
                stats["local_used"] = stats.get("local_used", 0) + 1
                if report_route.readback(before, action, new_observation):
                    stats["local_matched"] = stats.get("local_matched", 0) + 1
                else:
                    feedback = "The website draft value was not confirmed. Check the live form."
            elif report_route is not None and hasattr(report_route, "observed"):
                report_route.observed(before, action, new_observation)
            observation = new_observation
            if guard is not None and not by_test:
                guard.record(step.index, before, action, new_observation, step.changed or _masked(action))
                feedback += guard.often(step.index)
            elif guard is not None:
                guard.record_dead(step.index, before, action, step.changed or _masked(action))
            if runmem is not None:
                entered = (part_values is not None and watch is not None
                           and enters_value(action, before, part_values(part_now)))
                runmem.record(step.index, before, action, new_observation, step.changed, failed=False,
                              entered=entered)
            if agent_progress is not None:
                agent_progress.after_step(action, before, step.changed)
            if piloted is not None:
                autopilot_streak += 1
                stats["memory_steps"] = stats.get("memory_steps", 0) + 1
                if screen_key(new_observation, mask) != piloted[2].there:
                    trail.mark_failed(piloted[0], piloted[1])  # the way did not hold here: the agent decides next
                    stats["trail_failed"] = stats.get("trail_failed", 0) + 1
                    autopilot_streak = 0
                else:
                    trail.mark_performed(piloted[0], piloted[1])
                    if piloted[2].stores and agent_progress is not None:
                        agent_progress.mark_done(piloted[0])  # the test itself did the saving step of that part
            else:
                autopilot_streak = 0
            if entry is not None and step.changed:
                # Only a value that went in counts: a typing the field did not take (no visible effect) is no save,
                # and retyping it is needed (2026-12-10: Grocy's amount box, Element's username box).
                typed.setdefault(entry, []).append(step.index)
        end = None
        bug_end = None
        if watch is not None and step.error is None:
            step.stored, end = watch.after_step()
            if (((free_values and driver.platform == "android") or milestone_watch is not None)
                    and recorder is not None and step.stored is not None and isinstance(watch, DataWatch)):
                recorder.write_json(f"steps/step-{step.index:02d}-state.json", watch.last)
            if step.stored and guard is not None:
                guard.state_changed()  # what did nothing before the server changed can work now
            if bug_watch is not None and step.stored is not None and isinstance(watch, DataWatch):
                shown = bug_watch.after_step(steps, watch.last)
                if shown is not None and bug_watch.confirm(watch.read_now, steps):
                    bug_end = shown
            if trail is not None and runmem is not None:
                reached = max(agent_progress.done if agent_progress is not None else 0, watch.done)
                for part in range(boundary, reached):
                    # A part was reached, by the stored data or by the agent's own steps: the way this run took to it.
                    way = runmem.checkpoint(step.index, part_values(part) if part_values is not None else [], run_tag)
                    if watch.done > part:
                        trail.learn(part, way)  # the stored data shows it
                    elif way:
                        pending[part] = way  # not confirmed yet
                boundary = max(boundary, reached)
                for part in [p for p in pending if watch.done > p]:
                    trail.learn(part, pending.pop(part))  # the server confirmed it later
        if known is not None and known_action is None and step.error is None and not known.over:
            known.model_did(before, action, step.target, observation, bool(step.changed), bool(step.stored))
            if known.over:
                log(f"  the known way ends here: {known.over}")
        if recorder is not None:
            recorder.after_action(step, decide_s, time.monotonic() - acted)

        verified = False
        if milestone_watch is not None:
            state_now = watch.last if (watch is not None and step.stored is not None
                                       and isinstance(watch, DataWatch)) else None
            for reached in milestone_watch.after_step(step.index, state_now, observation.render()):
                log(f"  milestone reached after step {step.index}: {reached}")
            verified = milestone_watch.complete(state_now)
        crash = driver.crash_report()
        if crash and (bug_end is not None or not reopen(crash)):
            return LoopResult(CRASHED, "the app under test crashed", steps, crash,
                              bug_step=step.index if bug_end is not None else None)
        if crash:
            observation = _observe_or_crash(driver, steps, reopen)
        if crash_note:
            feedback, crash_note, stall = crash_note, "", 0
        if verified:
            log(f"  ENDED BY THE TOOL after step {step.index}: every milestone is reached and the success check holds")
            return LoopResult(COMPLETED, f"ended by the tool after step {step.index}: every milestone of the task is "
                                         "reached and the success check holds", steps)
        if bug_end is not None:
            log(f"  ENDED BY THE TOOL after step {step.index}: the stored data shows the reported bug ({bug_end})")
            return LoopResult(COMPLETED, f"ended by the tool after step {step.index}: the stored data shows the "
                                         f"reported bug ({bug_end})", steps, bug_step=step.index)
        if end is not None:
            log(f"  ENDED BY THE TOOL after step {step.index}: the stored data now shows the change the website "
                f"made ({end})")
            return LoopResult(COMPLETED, f"ended by the tool after step {step.index}: the app made the change the "
                                         f"website made ({end})", steps)
        if guard is not None and target_package and "/" in observation.location:
            package = observation.location.partition("/")[0]
            went_back = action.type == "back" or (action.type == "press" and action.text == "Escape")
            if (went_back and before.location.startswith(target_package + "/")
                    and package not in visited_packages):
                reason = f"Back exited {target_package} into a previously unopened app ({package})"
                if recover(reason):
                    feedback = RESTARTED + " Back exited the test app. Use its in-app navigation."
                    continue
                return LoopResult(STUCK, reason, steps)
            visited_packages.add(package)
        if stall >= limits.max_stall:
            reason = f"{stall} steps in a row had no effect"
            if recover(reason):
                continue
            return LoopResult(STALLED, reason, steps)
        signal = guard.check(step.index) if guard is not None and not by_test else None
        if signal is not None:
            kind, text = signal
            if kind == "stop":
                if recover(text):
                    continue
                log(f"  STOPPED: {text}")
                return LoopResult(STUCK, text, steps)
            think_until = len(steps)
            replanned = replan() if replan is not None else ""
            untried = _untried(observation, steps)
            feedback = f"{feedback} {text}" + (f" On this screen you have not used yet: {untried}." if untried else "") + (
                f" {replanned}" if replanned else "")
            if earlier := _untried_before(passed, observation, steps, guard.loop_began):
                feedback += f" Screens you went through and controls there that you have not used yet (numbers as they were then): {earlier}."
            log(f"  loop warning after step {step.index}: the agent is told what it has tried since step "
                f"{guard.loop_began} and to change its approach" + (", and what the memory says is next"
                                                                      if replanned else ""))

    return LoopResult(STEP_LIMIT, f"not finished after {limits.max_steps} steps", steps)
