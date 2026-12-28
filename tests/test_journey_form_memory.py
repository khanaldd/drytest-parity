from dataclasses import replace

import pytest

from parity.journeys.controller import Controller
from parity.journeys.evidence import blocked, transition
from parity.journeys.plan import compile_plan, load_plan, public_events
from parity.models import Action, Observation, UiElement


GOAL = "Update the digest configuration to match the policy."
ENTRY = UiElement(0, "link", "Configure digest")
FIRST = UiElement(1, "textbox", "Forwarding alias", actions=("type",))
SECOND = UiElement(2, "select", "Retention policy", actions=("select",))
SAVE = UiElement(3, "button", "Save")
HOME = Observation("web", "", "", (ENTRY,), "")
FORM = replace(HOME, elements=(FIRST, SECOND, SAVE))
FILLED = replace(FORM, elements=(replace(FIRST, value="private-recipient@example.test"), SECOND, SAVE))
READY = replace(FILLED, elements=(FILLED.elements[0], replace(SECOND, value="Personal Policy"), SAVE))
RECEIPT = replace(HOME, messages=("× Close Digest configuration was updated.",))


def events():
    path = [(HOME, Action("click", "Open editor", 0), FORM),
            (FORM, Action("type", "Enter alias", 1, FIRST.name), FILLED),
            (FILLED, Action("select", "Choose retention", 2, "Personal Policy"), READY),
            (READY, Action("click", "Submit", 3), RECEIPT)]
    return [transition(step, GOAL, before, action, after, "changed")
            for step, (before, action, after) in enumerate(path, 1)]


def build(rows):
    plan = compile_plan(None, GOAL, "webguide", public_events(rows), "id")
    return plan, load_plan(plan, plan["sha"], "id", "webguide", GOAL)


def guide(facts, obs, setup=False):
    _, audit, local = Controller(GOAL, facts).prepare(obs, setup, "", 1, 96, 600)
    assert not local and audit["memory_words"] <= 45
    return audit


def test_unfamiliar_form_transfers_only_workflow_and_current_control_numbers():
    plan, facts = build(events())
    assert {fact["id"].split(":")[0] for fact in facts} == {"editor-entry", "editor-form"}
    for private in ("Forwarding alias", "Retention policy", "private-recipient", "Personal Policy", "Configure digest"):
        assert private not in str(plan)
    home = replace(HOME, platform="android", elements=(replace(ENTRY, id=70, role="clickable"),))
    audit = guide(facts, home)
    assert audit["memory"] and "[70]" in audit["hint"]
    android = replace(FORM, platform="android", elements=(
        replace(SAVE, id=8), replace(SECOND, id=21, name=" RETENTION POLICY: "),
        replace(FIRST, id=42, value="local-only")))
    audit = guide(facts, android)
    assert audit["evidence_ids"] == [f"W{i}" for i in (2, 3, 4)]
    assert "[42], [21]" in audit["hint"] and "[8]" not in audit["hint"]
    assert not guide([], android)["memory"]
    assert not guide(facts, FORM)["memory"]
    assert not guide(facts, android, setup=True)["memory"]
    assert not guide(facts, replace(android, elements=android.elements[:2]))["memory"]
    assert not guide(facts, replace(android, elements=(*android.elements, replace(FIRST, id=11))))["memory"]
    assert not guide(facts, replace(home, elements=(*home.elements, replace(ENTRY, id=11))))["memory"]


@pytest.mark.parametrize("notice", [(), ("Digest configuration was not updated.",),
                                    ("Saved.", "The request failed.")])
def test_unchanged_missing_or_negative_receipt_cannot_teach_an_editor(notice):
    rows = events()
    rows[3] = transition(4, GOAL, READY, Action("click", "Submit", 3), replace(RECEIPT, messages=notice), "changed")
    _, facts = build(rows)
    assert not any(fact["id"].startswith("editor-") for fact in facts)


def test_no_learning_across_gaps_or_for_ambiguous_inputs():
    rows = events()
    _, facts = build([rows[0], rows[1], rows[3]])
    assert not facts
    wrong = replace(READY, elements=(*READY.elements, replace(FIRST, id=10)))
    rows[3] = transition(4, GOAL, wrong, Action("click", "Submit", 3), RECEIPT, "changed")
    _, facts = build(rows)
    assert not facts


def test_optional_wording_does_not_block_other_controls():
    screen = replace(FORM, text="End date is not required | No due date required")
    assert not blocked(screen)
    assert blocked(replace(screen, messages=("Shipping address is required.",)))
    assert blocked(replace(screen, elements=(replace(FIRST, invalid=True), SAVE)))
