"""Progress told from the agent's own steps (progress.py), the shorter prompt, and the memory levels."""

from __future__ import annotations

import pytest

from helpers import element, screen
from parity.errors import ConfigError
from parity.guide import PROGRESS_SOURCES, resolve_memory_level, resolve_progress
from parity.models import Action, StepRecord
from parity.policy import DecisionContext
from parity.progress import ActionProgress, PartSpec, same_words
from parity.prompts import HISTORY_FULL, build_user_prompt, history_lines

PRODUCT = PartSpec(["Test Product", "Kilogramme"], "Save")
PURCHASE = PartSpec(["Test Product", "2"], "OK")


def page(*names: str):
    return screen("/p", *[element(i, "button", name) for i, name in enumerate(names)])


def typed(text: str, submit: bool = False) -> Action:
    return Action("type", "", element=0, text=text, submit=submit)


def tap(index: int) -> Action:
    return Action("click", "", element=index)


def test_a_part_is_done_when_its_values_were_entered_and_its_saving_control_was_used():
    progress = ActionProgress([PRODUCT, PURCHASE])
    form = page("Name", "Save", "Cancel")
    progress.after_step(typed("Test Product"), form, changed=True)
    assert progress.done == 0  # entered, not saved
    progress.after_step(tap(2), form, changed=True)  # Cancel is not the saving control
    assert progress.done == 0
    progress.after_step(tap(1), form, changed=True)  # Save
    assert progress.done == 1
    assert ActionProgress([PRODUCT]).done == 0


def test_a_save_that_changed_nothing_or_came_before_the_values_is_not_progress():
    progress = ActionProgress([PRODUCT])
    form = page("Save")
    progress.after_step(tap(0), form, changed=True)  # Save with nothing entered
    assert progress.done == 0
    progress.after_step(typed("Test Product"), form, changed=True)
    progress.after_step(tap(0), form, changed=False)  # the screen did not change: nothing happened
    assert progress.done == 0
    progress.after_step(tap(0), form, changed=True)
    assert progress.done == 1


def test_progress_never_looks_at_the_server_so_a_save_the_app_dropped_still_counts_as_done():
    progress = ActionProgress([PRODUCT, PURCHASE])
    form = page("Save")
    progress.after_step(typed("Test Product"), form, changed=True)
    progress.after_step(tap(0), form, changed=True)  # the app may store nothing: the agent is not told
    assert progress.done == 1


def test_enter_can_be_the_saving_step():
    progress = ActionProgress([PartSpec(["Hello there"], "Search", key_save=True)])
    progress.after_step(typed("Hello there", submit=True), page("Search"), changed=True)
    assert progress.done == 1
    pressed = ActionProgress([PartSpec(["Hello there"], "(a key press)", key_save=True)])
    field = page("Search")
    pressed.after_step(typed("Hello there"), field, changed=False)
    pressed.after_step(Action("press", "", text="Enter"), field, changed=True)
    assert pressed.done == 1


def test_a_part_without_values_is_done_by_its_saving_control():
    progress = ActionProgress([PartSpec([], "Mark as read")])
    progress.after_step(tap(0), page("Mark as read"), changed=True)
    assert progress.done == 1


def test_a_value_of_a_later_part_means_the_agent_skipped_ahead_but_a_shared_value_does_not():
    shared = ActionProgress([PartSpec(["Test Product", "Kilogramme"], "Save"), PartSpec(["Test Product", "2"], "OK")])
    shared.after_step(typed("Test Product"), page("Name"), changed=True)  # also a value of part 2: stays in part 1
    assert shared.done == 0
    skipped = ActionProgress([PartSpec(["Test Product"], "Save"), PartSpec(["12 kg of rice"], "OK")])
    skipped.after_step(typed("12 kg of rice"), page("Amount"), changed=True)
    assert skipped.done == 1


def test_words_match_by_subset():
    assert same_words("Save", "Save changes") and same_words("Save & return to products", "save")
    assert not same_words("Save", "Cancel") and not same_words("", "Save")


# ----- the shorter prompt -----------------------------------------------------------------------------------------


def step(index: int, changed: bool, error: str | None = None) -> StepRecord:
    return StepRecord(index=index, intent=f"intent {index} " + "x" * 120,
                      action={"type": "click"}, target={"role": "button", "name": f"B{index}", "nth": 0},
                      location="app/.A", changed=changed, error=error)


def test_the_latest_steps_are_listed_in_full_and_older_ones_in_short_without_the_useless_ones():
    history = [step(i, changed=(i % 3 != 0)) for i in range(1, 41)]
    lines = history_lines(history)
    latest = [line for line in lines if line.split(".")[0].isdigit() and int(line.split(".")[0]) > 40 - HISTORY_FULL]
    assert len(latest) == HISTORY_FULL and all("->" in line for line in latest)
    older = [line for line in lines if line.split(".")[0].isdigit() and int(line.split(".")[0]) <= 40 - HISTORY_FULL]
    assert older and all(len(line) <= 90 and "->" not in line for line in older)
    skipped = sum(1 for s in history[:-HISTORY_FULL] if not s.changed)
    assert f"({skipped} earlier steps that failed or had no effect are not listed)" in lines
    assert not any(line.startswith("3. ") for line in lines)  # step 3 had no effect


def test_a_short_history_is_unchanged():
    history = [step(1, True), step(2, False), step(3, True, error="covered")]
    assert history_lines(history) == [
        f"1. {history[0].describe()} -> screen changed",
        f"2. {history[1].describe()} -> no visible effect",
        f"3. {history[2].describe()} -> failed: covered",
    ]


def test_a_long_run_costs_far_fewer_prompt_characters_than_the_full_history():
    history = [step(i, changed=(i % 2 == 0)) for i in range(1, 51)]
    full = "\n".join(f"{s.index}. {s.describe()} -> {'screen changed' if s.changed else 'no visible effect'}"
                     for s in history)
    short = "\n".join(history_lines(history))
    assert len(short) < 0.6 * len(full)
    ctx = DecisionContext(goal="g", platform="android", observation=page("A"), history=history, hints=[],
                          feedback="x", step_index=50, max_steps=100)
    assert short in build_user_prompt(ctx)


# ----- the levels -------------------------------------------------------------------------------------------------


def test_progress_defaults_to_the_agent_s_own_steps_and_the_trail_level_exists():
    assert resolve_progress(None, {}) == "actions" and resolve_progress("server", {}) == "server"
    assert resolve_progress(None, {"PARITY_PROGRESS": "server"}) == "server"
    assert PROGRESS_SOURCES == ("actions", "server")
    with pytest.raises(ConfigError):
        resolve_progress("oracle", {})
    assert resolve_memory_level("trail", {}) == "trail"


def test_a_part_whose_values_are_all_too_short_to_recognise_is_done_by_its_saving_step_alone():
    progress = ActionProgress([PartSpec(["2"], "OK")])
    progress.after_step(tap(0), page("OK"), changed=True)
    assert progress.done == 1


def test_enter_in_a_search_box_does_not_save_a_part_whose_website_step_was_a_button():
    # Grocy #758, 2026-12-08: the product's name typed into the Products search + Enter marked part 1 DONE.
    progress = ActionProgress([PRODUCT, PURCHASE])  # the website saved with a "Save" control
    progress.after_step(typed("Test Product", submit=True), page("search"), changed=True)
    progress.after_step(Action("press", "", text="Enter"), page("search"), changed=True)
    assert progress.done == 0


def test_a_part_the_test_saved_itself_is_done_whatever_its_saving_control_is_called():
    from parity.progress import ActionProgress, PartSpec

    progress = ActionProgress([PartSpec(["Widget"], "Save & return to products"), PartSpec(["2 kg"], "Submit")])
    progress.mark_done(0)
    assert progress.done == 1
    progress.mark_done(0)  # again: nothing changes
    assert progress.done == 1
    progress.mark_done(5)  # a part that does not exist
    assert progress.done == 1
    progress.mark_done(1)
    assert progress.done == 2
