"""The loop guard (tarpit.py) on its own and inside the step loop."""

from helpers import FakeDriver, element, screen

from parity.config import Limits
from parity.loop import run_steps
from parity.models import COMPLETED, STALLED, STUCK, Action
from parity.policy import ScriptedPolicy
from parity.tarpit import QUIET_AFTER_WARNING, WINDOW, LoopGuard


class Agent:
    """Stands for the LLM: proposes the given steps in order and keeps the feedback it was given."""

    name = "llm-stand-in"

    def __init__(self, steps):
        self.steps = list(steps)
        self.feedbacks = []

    def next_action(self, ctx):
        self.feedbacks.append(ctx.feedback)
        return self.steps.pop(0) if self.steps else Action("done", "finish", reason="done")

    def usage(self):
        return {}


def run(driver, policy, max_steps=40, max_stall=8):
    lines = []
    limits = Limits(max_steps=max_steps, max_stall=max_stall, decision_retries=0)
    result = run_steps(driver=driver, policy=policy, goal="set the minutes to 30 and the title Hi", hints=[], limits=limits, log=lines.append)
    return result, lines


class MinuteField:
    """Waterfly III's time picker as it behaved before 2026-12-06: typing "30" into the minute field gave 39, 9,
    39, 9, ... (the cursor was left between the digits), so the agent kept seeing values it had seen before.
    Read as a website field here, so that only the loop guard acts: in an app run the same value is also not typed
    into the same field a third time (loop.MAX_SAME_ENTRY, test_run_memory.py)."""

    platform = "web"

    def __init__(self):
        self.value = "49"
        self.typed = 0

    def observe(self):
        return screen("time picker", element(0, "textbox", "Minute", value=self.value), element(1, "button", "OK"))

    def act(self, action, observation):
        self.typed += 1
        self.value = "39" if self.value in ("49", "9") else "9"

    def crash_report(self):
        return None


def test_a_field_that_keeps_showing_old_values_is_warned_about_then_stopped():
    driver = MinuteField()
    agent = Agent([Action("type", "set the minutes", element=0, text="30")] * 30)
    result, lines = run(driver, agent)
    # 49->39 and 39->9 are new screens; from step 3 on, every value has been seen before. The third such use warns
    # (step 5); three more after the warning stop the run (step 8).
    assert result.status == STUCK and len(result.steps) == 8 and driver.typed == 8
    assert "since step 3" in result.message and "warning at step 5" in result.message
    warning = agent.feedbacks[5]
    assert warning.startswith("The step was performed and the screen changed. LOOP WARNING:")
    assert 'textbox "minute" 3 times' in warning and 'step 3: type "30" into textbox "Minute"' in warning
    assert sum("LOOP WARNING" in f for f in agent.feedbacks) == 1  # warned once
    assert any("loop warning after step 5" in line for line in lines) and any("STOPPED" in line for line in lines)


def test_a_repeat_that_did_nothing_on_the_same_screen_is_refused_not_performed():
    driver = FakeDriver()  # "Dead" does nothing
    agent = Agent([Action("click", "try Dead", element=3), Action("click", "try Dead again", element=3),
                   Action("type", "title", element=0, text="Hi"), Action("click", "save", element=1)])
    result, lines = run(driver, agent)
    assert result.status == COMPLETED
    assert [a.type for a in driver.actions] == ["click", "type", "click"]  # the second Dead click never ran
    refused = result.steps[1]
    assert refused.error.startswith("REFUSED, not performed: step 1 did exactly this (click button \"Dead\")")
    assert refused.changed is False and agent.feedbacks[2] == refused.error
    assert any("step 2 refused" in line for line in lines)


def test_refused_steps_count_towards_the_stall_limit():
    agent = Agent([Action("click", "try Dead", element=3)] * 10)
    result, _ = run(FakeDriver(), agent, max_stall=3)
    assert result.status == STALLED and len(result.steps) == 3


class Calendar:
    """A date picker: every 'Previous month' reaches a month not seen before."""

    platform = "android"

    def __init__(self):
        self.month = 0

    def observe(self):
        return screen("date picker", element(0, "button", "Previous month"), text=f"month {self.month}")

    def act(self, action, observation):
        self.month -= 1

    def crash_report(self):
        return None


def test_the_same_button_that_reaches_new_screens_every_time_is_progress_not_a_loop():
    # Waterfly III, 2026-12-06: 35 presses of "Previous month" to get from December 2026 to January 2024.
    agent = Agent([Action("click", "back a month", element=0)] * 35)
    result, _ = run(Calendar(), agent)
    assert result.status == COMPLETED and len(result.steps) == 36
    assert not any("LOOP WARNING" in f for f in agent.feedbacks)


def test_fixed_steps_are_never_refused_or_stopped():
    driver = FakeDriver()
    result, _ = run(driver, ScriptedPolicy([{"action": "click", "target": "Dead"}] * 2), max_stall=5)
    assert result.status == COMPLETED and len(driver.actions) == 2


def test_few_new_screens_in_a_window_warn_and_then_stop():
    a = screen("list", element(0, "button", "Open"), text="a")
    b = screen("list", element(0, "button", "Open"), text="b")
    press = Action("press", "scroll the list", text="ArrowDown")
    guard = LoopGuard()
    step = 0
    for step in range(1, WINDOW + 1):  # flips between two screens with keys, which are not counted per control
        guard.record(step, a if step % 2 else b, press, b if step % 2 else a, True)
        signal = guard.check(step)
        if step < WINDOW:
            assert signal is None
    assert signal[0] == "warn" and f"the last {WINDOW} steps reached only 1 screen you had not seen" in signal[1]
    for step in range(WINDOW + 1, WINDOW + QUIET_AFTER_WARNING + 1):
        guard.record(step, a if step % 2 else b, press, b if step % 2 else a, True)
        signal = guard.check(step)
    assert signal[0] == "stop" and f"no new screen in the {QUIET_AFTER_WARNING} steps" in signal[1]


def test_a_new_screen_after_the_warning_keeps_the_run_going():
    guard = LoopGuard(max_repeats=3)
    form = screen("form", element(0, "textbox", "Minute", value="39"))
    typing = Action("type", "minutes", element=0, text="30")
    for step in range(1, 4):
        guard.record(step, form, typing, form, True)  # the same screen again: futile
    assert guard.check(3)[0] == "warn"
    for step in range(4, 12):
        new = screen("form", element(0, "button", "Next"), text=f"page {step}")
        guard.record(step, form, Action("click", "next", element=0), new, True)
        assert guard.check(step) is None


def test_a_hub_control_used_while_other_steps_reach_new_screens_is_exploring_not_a_loop():
    # GitNex, memory run of 2026-12-07: after the warning the agent went back to the issues tab again and again, but
    # in between opened screens it had not seen. That is exploring; only the quiet rule may stop it.
    guard = LoopGuard(max_repeats=3)
    hub = screen("issues", element(0, "button", "btn nav issues"), element(1, "button", "btn dock menu"))
    away = screen("details", element(0, "button", "btn nav issues"))
    tab = Action("click", "issues tab", element=0)
    step = 0
    for step in range(1, 5):  # the hub is new once, then reached 3 times more: a warning
        guard.record(step, away, tab, hub, True)
    assert guard.check(step)[0] == "warn"
    for round_ in range(4):  # after the warning: a new screen, then the tab again (back to the hub)
        step += 1
        guard.record(step, hub, Action("click", "menu", element=1),
                     screen("form", element(0, "button", "btn nav issues"), text=f"new {round_}"), True)
        assert guard.check(step) is None
        step += 1
        guard.record(step, away, tab, hub, True)
        assert guard.check(step) is None  # 4 more uses of the tab, but 4 new screens: no stop
    for _ in range(QUIET_AFTER_WARNING):  # then nothing new at all: the quiet rule stops it
        step += 1
        guard.record(step, away, tab, hub, True)
    assert guard.check(step)[0] == "stop"


def test_dead_empty_taps_are_refused_when_the_unnamed_index_shifts():
    # wger-1149: empty name taps at steps 52, 53, 54 all did nothing and none was refused. The unnamed
    # index shifted as the screen list changed, and a new screen cleared the count.
    guard = LoopGuard()
    first = screen("/workout", element(0, "button", "", where="top bar"),
                   element(1, "button", "", where="row"), element(2, "button", "", where="top bar"))
    tap_last = Action("click", "tap the icon", element=2)
    assert guard.refuse(first, tap_last) is None
    guard.record(52, first, tap_last, first, False)
    second = screen("/workout", element(0, "button", "", where="top bar"),
                    element(1, "button", "Save"), text="scrolled")
    tap_first = Action("click", "tap the icon again", element=0)
    assert guard.refuse(second, tap_first) is None
    guard.record(53, second, tap_first, second, False)
    # A new screen in between does not clear the count.
    guard.record(54, second, Action("click", "save", element=1),
                 screen("/other", element(0, "button", "Save")), True)
    refused = guard.refuse(second, tap_first)
    assert refused and "twice changed nothing" in refused


def test_dead_unnamed_taps_without_a_place_are_one_bucket():
    guard = LoopGuard()
    for step, element_id in ((1, 0), (2, 1)):
        here = screen(f"/list-{step}", element(0, "button", ""), element(1, "button", ""),
                      element(2, "button", "Save"))
        tap = Action("click", "tap an icon", element=element_id)
        assert guard.refuse(here, tap) is None
        guard.record(step, here, tap, here, False)
    here = screen("/list-3", element(0, "button", ""), element(1, "button", ""), element(2, "button", "Save"))
    assert guard.refuse(here, Action("click", "tap an icon", element=0)) is not None
    assert guard.refuse(here, Action("click", "save", element=2)) is None


def test_a_single_dead_tap_is_forgotten_after_fifteen_steps():
    guard = LoopGuard()
    here = screen("/form", element(0, "button", "Enter Date"), element(1, "button", "Other"))
    tap = Action("click", "enter date", element=0)
    guard.record(1, here, tap, here, False)
    for step in range(2, 18):  # 16 steps of other work, each reaching a new screen
        guard.record(step, here, Action("click", "other", element=1),
                     screen(f"/page-{step}", element(0, "button", "Enter Date")), True)
    assert guard.refuse(here, tap) is None
    later = screen("/form-again", element(0, "button", "Enter Date"), element(1, "button", "Other"))
    guard.record(18, later, tap, later, False)  # dead again, but the first dead tap has decayed
    assert guard.refuse(screen("/form-third", element(0, "button", "Enter Date")), tap) is None
    guard.record(19, later, tap, later, False)
    assert guard.refuse(screen("/form-fourth", element(0, "button", "Enter Date")), tap) is not None


def test_spaced_dead_play_taps_are_refused_across_new_screens():
    # findroid-406: Play did nothing at steps 17 and 29, with new screens in between, and was tapped
    # again at 56 and 65. The count must survive the exploring.
    guard = LoopGuard()
    play = Action("click", "play", element=0)
    item = screen("/item", element(0, "button", "Play"), element(1, "button", "Download"))
    guard.record(17, item, play, item, False)
    guard.record(20, item, Action("click", "download", element=1),
                 screen("/downloads", element(0, "button", "Play")), True)
    assert guard.refuse(item, play) is None
    guard.record(29, item, play, item, False)
    guard.record(40, item, Action("click", "download", element=1),
                 screen("/menu", element(0, "button", "Play")), True)
    refused = guard.refuse(item, play)
    assert refused and "has twice changed nothing" in refused
    guard.state_changed()
    assert guard.refuse(item, play) is None


def test_dead_enter_date_taps_are_refused_after_a_new_screen():
    # invninja-719: Enter Date did nothing at steps 43 and 44, a new screen cleared the count, and the
    # third dead tap at step 62 was performed.
    guard = LoopGuard()
    form = screen("/task", element(0, "button", "Enter Date"), element(1, "button", "Save"))
    tap = Action("click", "enter date", element=0)
    guard.record(43, form, tap, form, False)
    guard.record(44, form, tap, form, False)
    guard.record(50, form, Action("click", "save", element=1),
                 screen("/tasks", element(0, "button", "Enter Date")), True)
    refused = guard.refuse(form, tap)
    assert refused and "type the value instead of tapping" in refused


def test_dead_tap_names_are_normalised():
    guard = LoopGuard()
    tap = Action("click", "tap it", element=0)
    for step, name in ((1, "Play "), (2, "play")):
        here = screen(f"/item-{step}", element(0, "button", name))
        guard.record(step, here, tap, here, False)
    assert guard.refuse(screen("/item-3", element(0, "button", "PLAY")), tap) is not None


def test_a_dead_save_does_not_block_the_save_of_another_form_or_dialog():
    guard = LoopGuard()
    tap = Action("click", "save", element=0)
    form = screen("/app", element(0, "button", "Save"), element(1, "textbox", "Name"), element(2, "button", "Cancel"))
    guard.record(1, form, tap, form, False)
    guard.record(2, form, tap, form, False)
    other = screen("/app", element(0, "button", "Save"), element(1, "textbox", "Price"), element(2, "button", "Cancel"))
    dialog = screen("/app", element(0, "button", "Save"), element(1, "button", "Red"), element(2, "button", "Blue"))
    assert guard.refuse(other, tap) is None and guard.refuse(dialog, tap) is None
    # The same form is still known when it is filled in, or came back after another screen.
    filled = screen("/app", element(0, "button", "Save"), element(1, "textbox", "Name", value="Milk"), element(2, "button", "Cancel"))
    guard.record(3, other, Action("click", "cancel", element=2), filled, True)
    assert guard.refuse(filled, tap) is not None
