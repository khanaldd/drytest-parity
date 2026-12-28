import json
from dataclasses import replace

from parity.journeys.evidence import area, transition
from parity.journeys.plan import VERSION, compile_plan, extract, public_events
from parity.models import Action, Observation, UiElement


def event(context, kind, target, *, outcome="changed", next_area=None, option="", messages=(), headings=()):
    return dict(context=context, action=dict(kind=kind, target=target, option=option), outcome=outcome,
                before=dict(area=context),
                after=dict(area=next_area or context, messages=list(messages), headings=list(headings)))


def facts(rows, goal):
    return {fact.id: fact for fact in extract({f"W{i}": row for i, row in rows.items()}, goal)}


def test_typed_required_date_uses_the_contiguous_save_and_never_copies_the_value():
    goal = "Record a purchase of two bags of Rice."
    field = UiElement(1, "textbox", "Due date", required=True, actions=("type",))
    save = UiElement(2, "button", "Save", actions=("click",))
    clean = Observation("web", "", "Purchase", (field, save), "")
    blocked = replace(clean, messages=("A due date is required",))
    entered = replace(clean, elements=(replace(field, value="2028-07-19"), save))
    receipt = replace(clean, messages=("Added 2 Bags of Rice to stock",))
    save_action = Action("click", "Record purchase", element=2)
    correction = Action("type", "Enter date", element=1, text="2028-07-19")
    rows = [transition(1, goal, clean, save_action, blocked, "blocked"),
            transition(2, goal, blocked, correction, entered, "changed"),
            transition(3, goal, entered, save_action, receipt, "confirmed")]
    plan = compile_plan(None, goal, "webguide", public_events(rows), "tester")
    claim = next(f for f in plan["facts"] if f["id"] == "required-choice:purchase:due-date")
    assert claim["evidence_ids"] == ("W1", "W2", "W3")
    assert claim["remedy"] == "" and claim["strength"] == "explicit"
    assert "2028-07-19" not in json.dumps(plan)
    assert plan["version"] == VERSION
    assert not extract(public_events([*rows[:2], dict(rows[2], id="W4")]), goal)
    assert not extract(public_events([*rows[:2], dict(rows[2], error=True)]), goal)
    left = transition(3, goal, entered, Action("back", "Leave form"), clean, "changed")
    assert not extract(public_events([*rows[:2], left, dict(rows[2], id="W4")]), goal)


def test_optional_date_and_unrelated_typed_field_cannot_prove_a_requirement():
    goal = "Buy Rice."
    typed = event("purchase", "type", "Due date")
    typed["before"] = dict(area="purchase", messages=["A due date is not required"],
                           fields=[dict(field="Due date", required=True, value="")])
    save = event("purchase", "click", "Save", outcome="confirmed")
    assert not facts({1: typed, 2: save}, goal)
    typed["before"]["messages"] = ["A location is required"]
    assert not facts({1: typed, 2: save}, goal)


def test_product_choices_require_both_fields_in_one_saved_form():
    goal = "Create Rice in Pantry, tracked in bags."
    location = event("create", "select", "Default location", option="Pantry", outcome="selected")
    unit = event("create", "select", "Quantity unit stock", option="Bag", outcome="selected")
    save = event("create", "click", "Save", next_area="products")
    claim = facts({1: location, 2: unit, 3: save}, goal)["product-choices"]
    assert claim.evidence_ids == ("W1", "W2", "W3") and not claim.remedy
    assert "product-choices" not in facts({1: location, 3: unit, 4: save}, goal)
    leave = event("create", "back", "", next_area="products")
    assert "product-choices" not in facts({1: location, 2: leave, 3: unit, 4: save}, goal)


def test_transfer_destination_and_inspection_require_completed_stock_changes():
    goal = "Move three cups of Yogurt from Pantry to Fridge. Use two from Fridge and check both locations."
    rows = {
        1: event("overview", "click", "Transfer", next_area="transfer"),
        2: event("transfer", "select", "To location", option="Fridge"),
        3: event("transfer", "click", "OK", messages=("Transfered 3 Cups of Yogurt from Pantry to Fridge Undo",)),
        4: event("transfer", "click", "Consume", next_area="consume"),
        5: event("consume", "select", "Location", option="Fridge"),
        6: event("consume", "click", "OK", messages=("Removed 2 Cups of Yogurt from stock Undo",)),
        7: event("consume", "click", "Stock entries", next_area="entries", headings=("Stock entries",)),
    }
    claims = facts(rows, goal)
    assert {"route:1:transfer", "route:2:consume", "use-destination", "inspect-entries"} <= set(claims)
    assert claims["use-destination"].evidence_ids == ("W2", "W3", "W5", "W6")
    assert not claims["use-destination"].remedy
    without_save = dict(rows)
    del without_save[3]
    assert "use-destination" not in facts(without_save, goal)
    wrong_item = dict(rows)
    wrong_item[6] = event("consume", "click", "OK", messages=("Removed 2 Cups of Milk from stock Undo",))
    assert "use-destination" not in facts(wrong_item, goal)


def test_opened_product_receipt_supports_inspection_without_sharing_the_answer():
    goal = "Open one carton of Milk and inspect stock entries."
    rows = {
        1: event("consume", "click", "Mark as opened", messages=("Marked Milk as opened",)),
        2: event("consume", "click", "Stock entries", next_area="entries", headings=("Stock entries",)),
    }
    claims = facts(rows, goal)
    assert claims["mark-open"].evidence_ids == ("W1",)
    assert claims["inspect-entries"].evidence_ids == ("W1", "W2")
    rows[1] = event("consume", "click", "Mark as opened", messages=("Choose a carton",))
    assert not facts(rows, goal)


def test_bookmark_master_selection_preserves_the_tag_before_read_order():
    goal = "Mark each unread bookmark as read and add the tag 'reviewed'."
    boxes = (UiElement(0, "checkbox", "", checked=False),
             UiElement(1, "checkbox", "row_id", checked=False),
             UiElement(2, "checkbox", "row_id", checked=False))
    initial = Observation("web", "", "Bookmarks", boxes, "")
    selected = replace(initial, elements=tuple(replace(box, checked=True) for box in boxes))
    master = transition(2, goal, initial, Action("click", "Select all", element=0), selected, "selected")
    assert master["action"]["selected_group"] is True
    assert "row_id" not in json.dumps(master)
    rows = {1: event("bookmarks", "click", "Bulk edit"), 2: master,
            3: event("bookmarks", "select", "", option="Add tags"),
            4: event("bookmarks", "click", "Confirm"), 5: master,
            6: event("bookmarks", "select", "", option="Mark as read"),
            7: event("bookmarks", "click", "Confirm")}
    assert "tag-before-read" in facts(rows, goal)
    assert "tag-before-read" not in facts({i: row for i, row in rows.items() if i != 5}, goal)
    assert area(Observation("android", "", "", (), "Unread Bookmarks | Menu")) == "bookmarks"
