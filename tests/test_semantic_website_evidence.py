from dataclasses import replace

from parity.journeys.evidence import transition
from parity.journeys.plan import public_events
from parity.models import Action, Observation, UiElement

GOAL = "Tag and mark Raised Beds as read."


def view(*controls, heading="Raised Beds"):
    return Observation("web", "", "", controls, "", headings=(heading,))


def event(before, after, action, outcome="changed"):
    row = transition(1, GOAL, before, action, after, outcome)
    return public_events([row])["W1"]["action"].get("semantic_change")


def test_same_record_visible_toggle_survives_sanitization_without_raw_label():
    before = view(UiElement(1, "button", "", tooltip="Mark as read"))
    after = view(UiElement(20, "button", "Mark as unread"))
    action = Action("click", "synthetic", element=1)
    assert event(before, after, action) == dict(control="mark-read", before="mark-read", after="mark-unread")
    assert event(before, before, action) is None
    assert event(before, replace(after, headings=("Some Other Record",)), action) is None
    assert event(before, after, action, "unchanged") is None
    assert event(before, view(*after.elements, UiElement(21, "button", "Mark as unread")), action) is None


def test_tag_field_and_chip_require_specific_control_and_do_not_export_values():
    field = UiElement(3, "textbox", "Tags", actions=("type",))
    after = view(replace(field, id=40, value="privateexample"))
    assert event(view(field), after, Action("type", "synthetic", element=3, text="privateexample")) == dict(
        control="tag-field", before="empty", after="populated")
    chip = UiElement(5, "button", "Remove tag privateexample")
    action = Action("click", "synthetic", element=3)
    assert event(view(UiElement(3, "button", "ADD")), view(chip), action) is None
    tagged = view(UiElement(3, "button", "Add tag"))
    assert event(tagged, view(chip), action) == dict(control="add-tag", before="chip_absent", after="chip_visible")
    assert event(tagged, tagged, action) is None
    assert event(tagged, view(chip, heading="Different Record"), action) is None



def test_destination_modal_opening_is_public_evidence_not_a_completed_operation():
    button = UiElement(1, "button", "")
    filter_box = UiElement(6, "textbox", "Filter file list", actions=("type",))
    before = view(button, heading="Synthetic inbox")
    after = replace(view(filter_box), headings=("Synthetic inbox", "Choose destination"))
    a = Action("click", "synthetic", element=1)
    row = transition(1, GOAL, before, a, after, "changed")
    assert public_events([row])["W1"]["action"]["destination_picker_opened"] is True
    assert not event(before, after, a)
    for bad in (before, replace(after, headings=("Wrong inbox", "Choose destination")),
                replace(after, elements=(filter_box, replace(filter_box, id=7))),
                replace(after, headings=("Synthetic inbox", "Choose destination", "Password"))):
        row = transition(1, GOAL, before, a, bad, "changed")
        assert row is None or "destination_picker_opened" not in row["action"]
    assert "destination_picker_opened" not in transition(1, GOAL, before, a, after, "changed", "failed")["action"]
