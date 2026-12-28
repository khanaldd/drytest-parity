"""Leaving a picker by Back after changing its choices (Paperless Mobile's tag picker, pap-a, 2026-12-21)."""

from parity.journeys.controller import PICKER_EXIT, Controller, PickerExit
from parity.models import Action, Observation, UiElement


def screen(*elements):
    return Observation(platform="android", location="app/.Main", title="app", text="", elements=tuple(
        UiElement(id=i, **e) for i, e in enumerate(elements)))


PICKER = screen(dict(role="button", name="Back"), dict(role="textbox", name="Start typing...", actions=("type", "click")),
                dict(role="button", name="", where="no label; top right, 95% across, 6% down, 10% of the screen wide"),
                dict(role="button", name="inbox 4 documents"), dict(role="button", name="todo No documents"))
PICKER_WITHOUT_CONFIRM = screen(dict(role="button", name="Back"), dict(role="button", name="inbox 4 documents"),
                                dict(role="button", name="todo No documents"))
EDITOR = screen(dict(role="button", name="Back"), dict(role="textbox", name="Title", value="Harbor Mutual",
                                                      actions=("type", "click")),
                dict(role="clickable", name="Tags inbox Delete"), dict(role="button", name="Save changes"))


def run(steps):
    exit_, notes = PickerExit(), []
    for before, action, after in steps:
        notes.append(exit_.observe(before, action, after, True, ""))
    return notes


def test_back_after_toggling_choices_warns_that_they_may_be_lost():
    notes = run([(PICKER, Action("click", "Add todo tag", element=4), PICKER),
                 (PICKER, Action("click", "Remove inbox tag", element=3), PICKER),
                 (PICKER, Action("click", "Return to document edit", element=0), EDITOR)])
    assert notes == ["", "", PICKER_EXIT]


def test_the_back_key_counts_as_leaving_too():
    notes = run([(PICKER, Action("click", "Add todo tag", element=4), PICKER),
                 (PICKER, Action("back", "leave"), EDITOR)])
    assert notes[-1] == PICKER_EXIT


def test_confirming_with_the_top_right_button_says_nothing():
    notes = run([(PICKER, Action("click", "Add todo tag", element=4), PICKER),
                 (PICKER, Action("click", "Confirm", element=2), EDITOR)])
    assert notes == ["", ""]


def test_back_without_a_change_says_nothing():
    assert run([(PICKER, Action("click", "Return", element=0), EDITOR)]) == [""]


def test_a_picker_without_a_confirm_button_says_nothing():
    # Where Back is the only way out (no unlabelled top-right button), the choices are taken as they are.
    notes = run([(PICKER_WITHOUT_CONFIRM, Action("click", "Add todo tag", element=2), PICKER_WITHOUT_CONFIRM),
                 (PICKER_WITHOUT_CONFIRM, Action("click", "Return", element=0), EDITOR)])
    assert notes == ["", ""]


def test_a_change_on_another_screen_in_between_resets_it():
    notes = run([(PICKER, Action("click", "Add todo tag", element=4), PICKER),
                 (PICKER, Action("click", "Confirm", element=2), EDITOR),
                 (EDITOR, Action("click", "Back", element=0), PICKER)])
    assert notes == ["", "", ""]


def test_the_controller_puts_the_warning_in_the_last_result_for_every_arm():
    controller = Controller("Process my inbox")  # no website plan: the APK-alone arm gets the same check
    controller.observe(1, PICKER, Action("click", "Add todo tag", element=4), PICKER, "", False, True)
    controller.observe(2, PICKER, Action("click", "Return", element=0), EDITOR, "", False, True)
    assert PICKER_EXIT in controller.last
