"""Regression tests using synthetic versions of observed website and Android screens."""
from dataclasses import replace
from pathlib import Path

from parity.journey_controller import Controller, message
from parity.journey_plan import extract
from parity.journey_verify import inspection, load_task, spec_visible, visible
from parity.models import Action, Observation, UiElement

GROCY = Path("tests/data/gui/config/pilot-grocy")


def test_overview_counts_remain_row_bound_with_group_numbers_and_dates():
    eggs = load_task(GROCY, "user-egg-count")
    assert spec_visible(eggs, ["1 All 1 Eggs 8 Eggs Never"])
    assert not spec_visible(eggs, ["1 All 1 Eggs 18 Eggs Never", "Eggs 1 Piece Rice 8 Eggs", "Old Eggs 8 Eggs"])
    rice = load_task(GROCY, "g1-buy-and-use-stock")
    assert visible(rice, ["Rice 4 Bags Today"])
    assert not visible(rice, ["Rice 14 Bags Today", "Rice 4 Bags missing", "Rice", "4 Bags Today"])


def test_location_sheet_needs_one_exact_product_heading_and_independent_rows():
    task = load_task(GROCY, "g2-yogurt-transfer")
    rows = ["Locations Where Yogurt has stock", "Fridge 1 Cup", "Pantry Default location 5 Cups", "touch outside"]
    assert inspection(task, dict(view="", groups=rows), 1, 2)
    for wrong in (rows[:-1], rows[1:], ["Locations Where Rice has stock", *rows[1:]],
                  [*rows, "Locations Where Rice has stock"], [rows[0], "Fridge 5 Cups", "Pantry 1 Cup", rows[-1]],
                  [rows[0], "Fridge 1 Cup Pantry 5 Cups", rows[-1]]):
        assert not inspection(task, dict(view="", groups=wrong), 1, 2)


def test_short_date_must_match_opened_entry_and_not_purchase_date():
    task = load_task(GROCY, "user-milk-crate")
    state = {"stock_entries": {"data": [dict(open=1, best_before_date="2026-12-25", amount=1)]}}
    row = "Shelf-stable milk Amount: 1 Carton (opened) Due date: {} Location: Fridge Purchased date: 12/25/26"

    def matches(date):
        event = dict(view="Stock entries", state=state, groups=[
            row.format(date), "Shelf-stable milk Amount: 5 Cartons Location: Pantry"])
        return inspection(task, event, 1, 2)

    assert matches("12/25/26") and matches("2026-12-25")
    assert not matches("12/26/26") and not matches("12/25/260") and not matches("112/25/26")


def test_bookmark_scope_limits_and_anonymous_form():
    fact = dict(id="shared-fields:mark as unread-tags", operation="bookmark-edit", strength="demonstrated",
                remedy="mark as unread, tags")
    c = Controller("Tag each unread bookmark", [fact])
    reader = Observation("android", "", "", (UiElement(0, "button", "Mark as read"),
                                              UiElement(1, "button", "Sign in")), "Article")

    def editor(i):
        return Observation("android", "", "", (
            UiElement(0, "textbox", "text field", value=f"https://example.test/{i}", actions=("type",)),
            UiElement(1, "checkbox", "", checked=True),
            UiElement(2, "textbox", "text field", actions=("type",)),
            UiElement(3, "button", "Add"), UiElement(4, "button", "Save")), "Save bookmark | Private | Read later")

    type_tag = Action("type", "Tag", element=2, text="reviewed")
    for i in range(5):
        form = editor(i)
        assert c.update(reader, Action("click", "Edit", element=0), form) != "setup"
        ctx, advice = c.context(form, False, "", 5, 90, 1800)
        assert "tag input [2]" in message(ctx)
        assert bool(advice["hint"]) == (i == 0)
        assert not c.refuse(form, type_tag)
        c.update(form, type_tag, form)
        assert c.update(form, Action("back", "Close"), reader) != "setup"
    c.update(reader, Action("click", "Edit", element=0), editor(5))
    assert c.refuse(editor(5), replace(type_tag, element=0))
    assert c.refuse(editor("5to"), Action("click", "Save", element=4))
    assert not c.refuse(editor("5to"), replace(type_tag, element=0, text="https://example.test/5"))
    assert not Controller("Tag items", [fact]).hint(replace(form, text="Other form"))["hint"]


def test_transfer_destination_requires_two_completed_writes_and_the_same_location():
    def event(context, target, to=None, option="", receipt=""):
        action = dict(kind="select" if option else "click", target=target, option=option)
        return dict(context=context, action=action, outcome="changed", before=dict(area=context),
                    after=dict(area=to or context, messages=[receipt] if receipt else []))

    rows = dict(W1=event("overview", "Transfer", "transfer"),
                W2=event("transfer", "To location", option="Fridge"),
                W3=event("transfer", "OK", receipt="Transfered 3 Cups of Yogurt from Pantry to Fridge Undo"),
                W4=event("transfer", "Consume", "consume"),
                W5=event("consume", "Location", option="Fridge"),
                W6=event("consume", "OK", receipt="Removed 2 Cups of Yogurt from stock Undo"),
                W7=event("consume", "Stock entries"))
    rows["W7"]["after"]["headings"] = ["Stock entries"]
    goal = "Move Yogurt from Pantry to Fridge. Use two cups from Fridge and check both."
    facts = {f.id: f for f in extract(rows, goal)}
    assert {"route:1:transfer", "route:2:consume", "use-destination", "inspect-entries"} <= set(facts)
    assert facts["use-destination"].evidence_ids == ("W2", "W3", "W5", "W6")
    assert "use-destination" not in {f.id for f in extract(dict(list(rows.items())[:5]), goal)}
    rows["W5"]["action"]["option"] = "Pantry"
    assert "use-destination" not in {f.id for f in extract(rows, goal)}


def test_consume_route_waits_for_transfer_and_location_is_checked_on_bound_form():
    goal = "Move three cups of Yogurt to Fridge. Use two cups from Fridge."
    plan = [dict(id="route:1:transfer", operation="transfer", strength="demonstrated", remedy="Transfer"),
            dict(id="route:2:consume", operation="consume", strength="demonstrated", remedy="Consume"),
            dict(id="use-destination", operation="consume", strength="demonstrated")]
    overview = Observation("android", "", "", (UiElement(1, "button", "Stock overview"),), "")
    overview = replace(overview, elements=(UiElement(1, 'button', 'Transfer'),
                                            UiElement(2, 'button', 'Consume'), *overview.elements))
    assert not Controller(goal, plan[1:]).hint(overview)["hint"]
    c = Controller(goal, plan)
    assert c.hint(overview)["selected"] == "route:1:transfer"
    transfer = replace(overview, elements=(UiElement(1, "button", "Save"),), headings=("Transfer",))
    c.update(overview, Action("click", "Transfer", element=1), transfer)
    assert not c.hint(overview)["hint"]
    c.update(transfer, Action("click", "Save", element=1), replace(transfer, text="Transferred 3 Cups of Yogurt"))
    assert c.hint(overview)["selected"] == "route:2:consume"
    consume = replace(transfer, headings=("Consume",), elements=(
        UiElement(1, "textbox", "Product", value="Yogurt"), UiElement(2, "button", "Location Pantry")))
    assert c.hint(consume)["selected"] == "use-destination"
    assert not c.hint(replace(consume, elements=(replace(consume.elements[0], value=""), consume.elements[1])))["hint"]
    assert not c.hint(replace(consume, elements=(replace(consume.elements[0], value="Milk"), consume.elements[1])))["hint"]


def test_only_visibly_confirmed_counts_survive_later_actions_until_undo():
    c = Controller("Count 4 chickpea tins and 2 pasta packs.")
    form = Observation("android", "", "", (UiElement(1, "button", "Save"),), "", headings=("Inventory",))
    after = replace(form, text="Stock amount of Chickpeas is now 4 Tins (-2)")
    c.update(form, Action("click", "Save", element=1), after)
    for _ in range(6):
        c.update(form, Action("wait", "Check"), form)
    assert "Chickpeas 4" in message(c.context(form, False, "", 8, 92, 1800)[0])
    undo = replace(form, elements=(UiElement(1, "button", "Undo"),))
    c.update(undo, Action("click", "Undo", element=1), form)
    assert "Chickpeas 4" not in message(c.context(form, False, "", 9, 91, 1800)[0])


def test_one_row_listing_both_locations_cannot_pair_amounts_even_when_reversed():
    task = load_task(GROCY, "g2-yogurt-transfer")
    assert inspection(task, dict(view="", groups=["Yogurt 1 Cup Fridge", "Yogurt 5 Cups Pantry"]), 1, 2)
    for combined in ("Yogurt Fridge 5 Cups Pantry 1 Cup", "Yogurt 5 Cups Fridge 1 Cup Pantry",
                     "Yogurt Fridge 1 Cup Pantry 5 Cups"):
        # Even the true order is ambiguous inside one combined row; it never verifies by itself.
        assert not inspection(task, dict(view="", groups=[combined]), 1, 2)
