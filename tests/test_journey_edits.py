"""Only the visible record and its own submitted fields may drive follow-up guidance."""
from dataclasses import replace

from parity.journeys.controller import Controller, message
from parity.journeys.plan import compile_plan, load_plan
from parity.journeys.prompts import GUI
from parity.llm_guard import with_request_id
from parity.llm_openai import reply_format_instructions
from parity.models import Action, Observation, UiElement
from parity.policy import planning_schema

GOAL = "Count the jars. Move Jam's default location to Pantry and set Pasta's minimum to 3."


def website(name="Jam", value="Pantry", saved_name="Jam", save="Save"):
    def record(person, location):
        return dict(area="edit", fields=[dict(field="Name", value=person),
                                        dict(field="Default location", value=location)])
    return dict(
        W15=dict(context="edit", action=dict(kind="select", target="Default location", option=value),
                 before=record(name, "Shelf"), after=record(name, value), outcome="selected"),
        W16=dict(context="edit", action=dict(kind="click", target=save), before=record(saved_name, value),
                 after=dict(area="products"), outcome="changed"))


def plan(events):
    data = compile_plan(None, GOAL, "webguide", events, "test")
    return load_plan(data, data["sha"], "test", "webguide", GOAL)


def detail(product, location):
    return Observation("android", "", "", (UiElement(1, "button", "More options"),),
                       f"{product} | Product overview | Default location: {location} | Amount")


def test_record_links_require_goal_values_and_surviving_edits():
    facts = plan(website())
    assert len(facts) == 1 and facts[0]["record"] == "Jam" and facts[0]["value"] == "Pantry"
    assert tuple(facts[0]["evidence_ids"]) == ("W15", "W16")
    for events in (website(name="Jammy"), website(value="Cellar"), website(saved_name="Pasta"),
                   website(save="Cancel")):
        assert not any("record" in f for f in plan(events))
    evidence = website()
    evidence["W15"]["after"]["fields"][1]["value"] = "Other"
    assert not any("record" in f for f in plan(evidence))


def test_product_sheet_does_not_enter_the_first_transaction_in_its_menu():
    from parity.journeys.evidence import area
    from parity.journeys.controller import screen
    sheet = replace(detail("Jam", "Shelf"), can_scroll=False, elements=(UiElement(1, "button", "Purchase"),
                                                      UiElement(2, "button", "Consume")))
    assert area(sheet) == "product-detail"
    assert "No scroll" in screen(sheet)
    c = Controller(GOAL)
    c.update(sheet, Action("wait", "read"), sheet)
    assert not c.visited and not c.pending


def test_one_reminder_on_a_matching_record_only():
    c = Controller(GOAL, plan(website()))
    assert not c.hint(detail("Pasta", "Shelf"))["hint"]
    assert not c.hint(detail("Jam", "Pantry"))["hint"]
    old = detail("Jam", "Shelf")
    advice = c.hint(old)
    assert "Jam" in advice["hint"] and "Pantry" in advice["hint"] and advice["words"] <= 45
    c.update(old, Action("wait", "wait"), old)
    assert not c.hint(old)["hint"]


def test_edit_subpanel_is_never_a_new_product_or_a_confirmed_write():
    c = Controller(GOAL)
    edit = Observation("android", "", "", (UiElement(1, "button", "Default location"),
                                             UiElement(2, "textbox", "Name", value="Jam", actions=("type",))),
                       "Edit product")
    save = UiElement(2, "button", "Scan", tooltip="Save")
    child = replace(edit, text="Default location", elements=(UiElement(1, "button", "Default location Shelf"), save))
    picker = replace(edit, text="Locations", elements=(UiElement(1, "button", "Pantry"),))
    chosen = replace(child, elements=(UiElement(1, "button", "Default location Pantry"), save))
    home = replace(edit, text="Stock overview", elements=(UiElement(1, "button", "Stock overview"),))
    tap = Action("click", "choose", element=1)
    c.update(edit, tap, child)
    c.update(child, tap, picker)
    assert c.update(picker, tap, chosen) == "field_set"
    assert c.update(chosen, replace(tap, element=2), home) == "edit_submitted"
    assert not c.pending and not c.done and not c.completed_areas
    assert "Submitted jam default location Pantry" in message(c.context(home, False, "", 15, 85, 900)[0])
    c.update(home, tap, detail("Pasta", "Pantry"))
    assert c.edits.submitted and not c.edits.seen
    c.update(home, tap, detail("Jam", "Pantry"))
    assert c.edits.seen and not c.edits.submitted
    c.update(home, tap, detail("Jam", "Shelf"))
    assert not c.edits.seen


def test_after_save_offer_one_unique_next_row_with_both_website_citations():
    first = plan(website())[0]
    second = dict(first, id="record-edit:W20", record="Pasta", value="3", remedy="Minimum stock amount",
                  evidence_ids=["W20", "W21"])
    c = Controller(GOAL, [second, first])
    pasta = UiElement(0, "clickable", "Pasta 0 Packs")
    listing = Observation("android", "", "", (pasta, UiElement(2, "clickable", "Jam 1 Jar")), "Stock overview")
    assert not c.hint(listing)["hint"]
    c.edits.submitted[("jam", "Default location")] = "Shelf"
    assert not c.hint(listing)["hint"]
    c.edits.submitted[("jam", "Default location")] = "Pantry"
    for screen in (replace(listing, elements=(replace(pasta, enabled=False),)),
                   replace(listing, elements=(pasta, replace(pasta, id=6))),
                   replace(listing, elements=(replace(pasta, name="Pasta sauce 0 Packs"),)),
                   replace(listing, messages=["A product is required"])):
        assert not c.hint(screen)["hint"]
    reminder = c.hint(listing)
    assert reminder["evidence_ids"] == ["W15", "W16", "W20", "W21"]
    assert reminder["selected"] == second["id"] and "Pasta" in reminder["hint"] and "[0]" in reminder["hint"]
    c.update(listing, Action("wait", "wait"), listing)
    assert not c.hint(listing)["hint"]
    assert not c.edits.seen and not c.done and not c.completed_areas


def test_saving_a_nested_amount_on_a_new_product_never_submits_the_parent_form():
    dialog = Observation("android", "", "", (
        UiElement(1, "textbox", "Min. stock amount", actions=("type",), value="6"),
        UiElement(2, "button", "Save")), "Amount")
    panel = replace(dialog, elements=(UiElement(1, "button", "Min. stock amount 6"),
                                      UiElement(2, "button", "Save and close")))
    c = Controller("Create Jam with a minimum of 6.")
    assert c.update(dialog, Action("click", "set minimum", element=2), panel) == "field_set"
    assert not c.pending and not c.edits.submitted and not c.done
    c.pending = "create"
    c.restart()
    assert not c.pending and not c.edits.draft


def test_short_system_still_specifies_every_field_enum_and_request_identity():
    schema = with_request_id(planning_schema())
    text = GUI + reply_format_instructions(schema)
    for name, spec in schema["properties"].items():
        assert name in text
        assert all(value in text for value in spec.get("enum", ()))
    # 2000 until 2026-12-21. The plan of further actions needs its own words; fewer steps count more than tokens.
    assert len(text) < 3000
