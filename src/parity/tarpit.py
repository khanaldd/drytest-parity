"""Finding and leaving tarpits: an agent going round in a small part of the app without getting anywhere.

The name is from Vet (Wang, Yang, Xu, Xie, ESEC/FSE 2021), where a testing tool "gets stuck with a small fraction of
app functionalities for an extensive amount of time"; Vet finds such regions in recorded traces afterwards. Here the
agent follows one task, so the guard watches the run as it happens and acts in three steps, as the Loop Breaker of
VLAA-GUI does (Han et al., arXiv 2604.21375: repetition without change, then screens that recur, with stronger
measures as the evidence grows):

1. Refuse: the same action on the same screen, where it had no visible effect before, is not performed again. It
   would do nothing again. The agent is told so and picks another step (the refused step still counts as a step).
2. Warn, once: the agent has acted on one control `max_repeats` times without reaching a screen it had not seen,
   or the last WINDOW steps reached at most WINDOW_NEW new screens. The agent gets the attempts made since the loop
   began, as HybridMonkey gives its LLM only the attempts inside the current tarpit (Xu et al., arXiv 2604.06763),
   and is asked for a clearly different way or `fail`.
3. Stop: after the warning, the same control has been used `max_repeats` times more without a new screen while the
   steps since the warning reached new screens no more often than the warning allows (WINDOW_NEW in WINDOW), or no
   new screen has appeared for QUIET_AFTER_WARNING steps. The run ends as STUCK and the report names where the loop
   began. A control used again and again to get back to a hub (a tab bar, a menu button) while other steps reach
   new screens is exploring, not looping: until 2026-12-07 it stopped GitNex's memory run at step 38 while the agent was still
   opening screens it had not seen (the issue form, its milestone picker, More Information, My Issues).

A screen is the one the agent reads, values included, compared by Observation.fingerprint(). "Previous month" pressed
35 times reaches a new month every time, so it is progress, not a loop; a field typed into again and again that keeps
showing values seen before is a loop. The thresholds were checked against the 70 recorded app runs of 2026-11 and
2026-12 (scratchpad simulation): in runs that finished, the refusal fired only on repeats that had done nothing, and
the stop fired only in waterfly-246 run8, whose loop on the time picker's minute field (50 steps) came from a driver
fault fixed on 2026-12-06. Scripted and replayed steps are never checked: they are fixed on purpose.
"""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass
from typing import Any

from .models import Action, Observation

WINDOW = 10  # steps looked back on for new screens
WINDOW_NEW = 3  # at most this many new screens in WINDOW steps is a loop
QUIET_AFTER_WARNING = 8  # steps without a new screen after the warning before the run is stopped
NAVIGATION = ("type", "click", "select")  # actions on a control; press, scroll and back act on the screen
DEAD_LIMIT = 2  # dead taps on one control of one form or dialog before the next tap on it is refused
SAME_PLACE = 0.5  # this share of the named controls in common makes two screens the same place
DEAD_DECAY_STEPS = 15  # a single dead tap is forgotten after this many steps; two dead taps stay capped


@dataclass(frozen=True)
class Attempt:
    step: int
    action: str
    led_to_new_screen: bool


def describe(action: Action, target: Any) -> str:
    """'type "30" into textbox "Minute"', as the agent's own step would read."""
    if target is not None:
        place = f'{target.role} "{target.name}"' if target.name else f"{target.role} [{target.id}]"
        if action.type == "type":
            return f'type "{action.text or ""}" into {place}'
        if action.type == "select":
            return f'choose "{action.text or ""}" in {place}'
        return f"{action.type} {place}"
    if action.type == "press":
        return f'press {action.text or ""}'
    if action.type == "scroll":
        return f"scroll {action.direction or ''}".strip()
    return action.type


def control_of(observation: Observation, action: Action) -> tuple[str, str, int | str] | None:
    """The control a step acts on: role, normalised name, and a stable third part.

    Element numbers change from screen to screen, this does not. The name is stripped and casefolded, so
    "Play" and "play " are one control. A named control keeps its position among controls of that role and
    name (as the replay names it). An unnamed control is keyed by where it sits (where, else region, else
    group), never by its position among unnamed controls: that position shifts whenever the screen list
    changes, so dead empty taps landed on a new key each time and never reached the cap (wger-1149,
    2026-12-30). With no place named either, all unnamed controls of that role are one bucket."""
    target = observation.element(action.element)
    if target is None:
        return None
    wanted = target.name.strip().casefold()
    if not wanted:
        place = (target.where or target.region or target.group or "").strip().casefold()
        return (target.role, "", place)
    same = [e for e in observation.usable if e.role == target.role and e.name.strip().casefold() == wanted]
    return (target.role, wanted, next(i for i, e in enumerate(same) if e.id == target.id))


def place_of(observation: Observation) -> tuple[frozenset, frozenset]:
    """What tells one form or dialog from another: the names of its fields, and of all its controls."""
    named = [(e.role, e.name.strip().casefold()) for e in observation.usable if e.name.strip()]
    return frozenset(name for role, name in named if role == "textbox"), frozenset(named)


def same_place(one: tuple[frozenset, frozenset], other: tuple[frozenset, frozenset]) -> bool:
    """Whether two screens are the same form, dialog or page, also after it was left, scrolled or filled in."""
    if one[0] != other[0]:
        return False
    if not one[1] or not other[1]:
        return True  # a screen without names cannot be told from another
    return len(one[1] & other[1]) >= SAME_PLACE * len(one[1] | other[1])


SAME_TAPS = 8  # so many uses of one control in 16 steps, and the agent is told


class LoopGuard:
    def __init__(self, max_repeats: int = 3) -> None:
        if max_repeats < 2:
            raise ValueError("max_repeats must be at least 2")
        self.max_repeats = max_repeats
        self._seen: set[str] = set()
        self._recent_new: deque[bool] = deque(maxlen=WINDOW)
        self._no_effect: dict[tuple[Any, ...], int] = {}  # (screen, action) -> the step where it did nothing
        self._futile: Counter[tuple[str, str, int | str]] = Counter()  # control -> uses that reached no new screen
        self._futile_at_warning: Counter[tuple[str, str, int | str]] = Counter()
        self._first_futile: dict[tuple[str, str, int | str], int] = {}
        self._attempts: list[Attempt] = []
        self._recent_taps: deque[Any] = deque(maxlen=16)
        self._told_often = -SAME_TAPS
        self._last_new = 0
        self._new_since_warning = 0
        self.loop_began: int | None = None  # the first step of the loop, once it is warned about
        self.warned_at: int | None = None
        self.refusals = 0
        self.restarts = 0
        self._dead_scrolls: Counter[str] = Counter()  # scrolls in one direction that changed nothing, since progress
        # Taps that changed nothing: (control, number of its form or dialog) -> how many, and the step of the last one
        self._dead_clicks: Counter[tuple[Any, ...]] = Counter()
        self._dead_click_at: dict[tuple[Any, ...], int] = {}
        self._places: list[tuple[frozenset, frozenset]] = []

    def _dead_key(self, observation: Observation, action: Action) -> tuple[Any, ...] | None:
        """The tapped control in its form or dialog. "Save" of one form says nothing about "Save" of another."""
        control = control_of(observation, action)
        if control is None:
            return None
        here = place_of(observation)
        number = next((i for i, place in enumerate(self._places) if same_place(place, here)), None)
        if number is None:
            number = len(self._places)
            self._places.append(here)
        return (control, number)

    @staticmethod
    def _key(observation: Observation, action: Action) -> tuple[Any, ...]:
        return (observation.fingerprint(), action.type, control_of(observation, action), action.text, action.direction, action.submit)

    def refuse(self, observation: Observation, action: Action) -> str | None:
        """Why this step is not performed, or None. Only a repeat of a step that did nothing on this same screen.

        Typing is refused only when the field already shows the text: a field that did not take it (no focus yet,
        a slow keyboard) is typed into again (2026-12-10: Element's username box refused its needed retype)."""
        if action.type in ("wait", "done", "fail"):
            return None
        if action.type == "scroll" and self._dead_scrolls[action.direction or ""] >= 2:
            # Scrolling this way has twice changed nothing since the last new screen. A third one is not a way
            # on: wger-1149's memory run scrolled down dead four times and ran out of steps (2026-12-29).
            self.refusals += 1
            return (f"REFUSED, not performed: scroll {action.direction or ''} has twice changed nothing since "
                    "the last new screen. Choose a different kind of step: tap the row or control itself, use "
                    "search or a filter, open the app's menu, or go back and come in another way.")
        if action.type == "click":
            key = self._dead_key(observation, action)
            if key is not None and self._dead_clicks[key] >= DEAD_LIMIT:
                # Tapped twice in this form or dialog with no change: a third tap is a loop, not progress, also when
                # the run went elsewhere in between, which the same-screen rule below does not see (2026-12-30). In
                # another form the control of the same name is a different one and is not refused.
                self.refusals += 1
                name = key[0][1] or "unnamed"
                return (f'REFUSED, not performed: tapping {key[0][0]} "{name}" has twice changed nothing here. '
                        "Do not tap it again yet. Choose a different step: wait once for "
                        "loading, use another control or menu, type the value instead of tapping, or go back "
                        "and come in another way. Tap it again only after the screen or stored state changes.")
        earlier = self._no_effect.get(self._key(observation, action))
        if earlier is None:
            return None
        if action.type == "type":
            target = observation.element(action.element)
            wanted = " ".join((action.text or "").split()).casefold()
            shown = " ".join(target.value.split()).casefold() if target is not None else ""
            if not wanted or wanted != shown:
                return None
        self.refusals += 1
        return (f"REFUSED, not performed: step {earlier} did exactly this ({describe(action, observation.element(action.element))}) "
                "on this same screen and nothing changed, so it would do nothing again. Choose a different step: "
                "another control, another way to the goal, or fail if the task cannot be done in this app.")

    def often(self, step: int) -> str:
        """A word on a control that is pressed again and again, or ''.

        A plus or a switch makes a "new" screen with every tap: kitshn-352 raised the servings 80 times without one warning
        (2026-12-31). It is only told, not stopped: Waterfly's "Previous month" was rightly pressed 35 times."""
        tapped = self._recent_taps[-1] if self._recent_taps else None
        if tapped is None or self._recent_taps.count(tapped) < SAME_TAPS or step - self._told_often < SAME_TAPS:
            return ""
        self._told_often = step
        return (f" You have used this control {self._recent_taps.count(tapped)} times in the last {len(self._recent_taps)} steps. If the value "
                "is where the task needs it, leave it and go on; if it is far away, look for a field that takes it typed; if it only "
                "goes back and forth, this is not the way.")

    def has_seen(self, observation: Observation) -> bool:
        return observation.fingerprint() in self._seen

    def record(self, step: int, before: Observation, action: Action, after: Observation, changed: bool) -> None:
        """Note what one performed (or failed) step did."""
        self._seen.add(before.fingerprint())
        reached = after.fingerprint()
        new = reached not in self._seen
        self._recent_taps.append(control_of(before, action) if action.type == "click" else None)
        self._seen.add(reached)
        if self._last_new == 0:
            self._last_new = step  # the start counts as progress
        if new:
            self._last_new = step
            if self.warned_at is not None:
                self._new_since_warning += 1
            # Something new happened: a step that did nothing before can work now. Until 2026-12-10 MoneyBuster's
            # "add bill" button, tapped before any member existed, stayed refused after the members were added
            # (the bills screen looked the same), and the run gave up.
            self._no_effect.clear()
            self._dead_scrolls.clear()
            # Dead taps are NOT cleared by a new screen. Spaced dead taps with exploring in between never
            # reached the cap when they were (findroid-406 Play at steps 17, 29, 56; invninja-719 Enter
            # Date at 43, 44, 62; 2026-12-30). A dead count clears when that control later changes the
            # screen, when stored state changes, or, for a single dead tap, after DEAD_DECAY_STEPS.
        self._note_dead(step, before, action, changed)
        if changed and action.type in ("type", "select"):
            # A form that now holds something else can answer a button that did nothing before: Send was refused six times after
            # the missing recipient and subject had been filled in (thunderbird-11348, 2026-12-31).
            self._dead_clicks.clear()
            self._dead_click_at.clear()
            self._no_effect.clear()
        if action.type == "scroll" and not changed:
            self._dead_scrolls[action.direction or ""] += 1
        self._recent_new.append(new)
        if not changed and action.type not in ("wait", "done", "fail"):
            self._no_effect.setdefault(self._key(before, action), step)
        control = control_of(before, action)
        if action.type in NAVIGATION and control is not None and not new:
            self._futile[control] += 1
            self._first_futile.setdefault(control, step)
        self._attempts.append(Attempt(step, describe(action, before.element(action.element)), new))

    def _note_dead(self, step: int, before: Observation, action: Action, changed: bool) -> None:
        """Count one performed click towards the dead tap cap, or clear it when the control worked.

        A single dead tap older than DEAD_DECAY_STEPS is forgotten before the next dead tap is counted, so
        a slow load gets a fresh try. Two dead taps stay capped until the control changes the screen or
        stored state changes: the spaced taps in findroid-406 and invninja-719 were more than 15 steps
        apart at the third tap and still had to be refused."""
        if action.type != "click":
            return
        key = self._dead_key(before, action)
        if key is None:
            return
        if changed:
            self._dead_clicks.pop(key, None)
            self._dead_click_at.pop(key, None)
            return
        last = self._dead_click_at.get(key)
        if self._dead_clicks[key] < DEAD_LIMIT and last is not None and step - last > DEAD_DECAY_STEPS:
            self._dead_clicks[key] = 0
        self._dead_clicks[key] += 1
        self._dead_click_at[key] = step

    def record_dead(self, step: int, before: Observation, action: Action, changed: bool) -> None:
        """Note a step the test itself drove (a trail or known way step, loop.py by_test).

        Such steps are never refused and never count as going round, but a trail step that keeps tapping
        a dead control still counts towards the cap once the agent decides again."""
        self._note_dead(step, before, action, changed)

    def state_changed(self) -> None:
        """The server's data changed (the step stored something): steps that did nothing may work now."""
        self._no_effect.clear()
        self._dead_scrolls.clear()
        self._dead_clicks.clear()
        self._dead_click_at.clear()

    def after_restart(self, step: int) -> None:
        """The app was restarted to leave a loop: start counting again. The screens already seen and the steps that
        did nothing on a screen stay known (the same screen is still the same screen), but the repeats counted so
        far, the warning and the window of recent steps are cleared, so that the way out gets its own chance."""
        self._recent_new.clear()
        self._recent_taps.clear()
        self._dead_scrolls.clear()
        self._dead_clicks.clear()
        self._dead_click_at.clear()
        self._futile.clear()
        self._futile_at_warning.clear()
        self._first_futile.clear()
        self._new_since_warning = 0
        self._last_new = step
        self.loop_began = None
        self.warned_at = None
        self.restarts += 1

    def check(self, step: int) -> tuple[str, str] | None:
        """('warn', text) once, ('stop', reason) when the loop goes on after the warning, else None."""
        worst_control, worst = max(self._futile.items(), key=lambda item: item[1], default=(None, 0))
        if self.warned_at is None:
            few_new = len(self._recent_new) == WINDOW and sum(self._recent_new) <= WINDOW_NEW
            if worst < self.max_repeats and not few_new:
                return None
            self.warned_at = step
            self._futile_at_warning = Counter(self._futile)
            if worst >= self.max_repeats and worst_control is not None:
                self.loop_began = self._first_futile[worst_control]
            else:
                self.loop_began = max(1, step - WINDOW + 1)
            tried = [a for a in self._attempts if a.step >= self.loop_began]
            lines = "; ".join(f"step {a.step}: {a.action}" + ("" if a.led_to_new_screen else " (back to a screen seen before)")
                              for a in tried[-12:])
            if worst >= self.max_repeats and worst_control is not None:
                what = f'you have used {worst_control[0]} "{worst_control[1]}" {worst} times without getting anywhere new'
            else:
                new = sum(self._recent_new)
                what = f"the last {WINDOW} steps reached only {new} screen{'' if new == 1 else 's'} you had not seen"
            return ("warn", f"LOOP WARNING: {what}. Since step {self.loop_began} you tried: {lines}. Doing these "
                            "again will not help. Use a clearly different way: another control, another screen, or "
                            "the app's menu; if the task cannot be done in this app, answer fail with the reason. "
                            "If the loop goes on, the run is stopped.")
        repeated = max((count - self._futile_at_warning[control] for control, count in self._futile.items()), default=0)
        # As few new screens since the warning as the warning's own rule allows (WINDOW_NEW in WINDOW steps).
        few_new_since = self._new_since_warning * WINDOW <= (step - self.warned_at) * WINDOW_NEW
        if repeated >= self.max_repeats and few_new_since:
            return ("stop", f"stuck in a loop since step {self.loop_began}: after the loop warning at step "
                            f"{self.warned_at}, one control was used {repeated} more times without reaching a new screen")
        if step - max(self._last_new, self.warned_at) >= QUIET_AFTER_WARNING:
            return ("stop", f"stuck in a loop since step {self.loop_began}: no new screen in the "
                            f"{step - max(self._last_new, self.warned_at)} steps after the loop warning at step "
                            f"{self.warned_at}")
        return None
