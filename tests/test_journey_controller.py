from dataclasses import replace

import pytest

from parity.drivers.android import with_tooltips
from parity.journey_controller import Controller, message, readback
from parity.journey_evidence import transition
from parity.journey_loop import decision
from parity.models import Action, Observation, UiElement
from parity.tarpit import LoopGuard

GOAL = "Create Beans in Pantry and track it in bags. Record a purchase of three bags, use one bag."
DATE = dict(id="date-choice", operation="purchase", strength="explicit", remedy="Never overdue")
FIELD = UiElement(1, "textbox", "Product", value="Beans", actions=("type", "click"), autocomplete=True)
SAVE = UiElement(2, "button", "Save")
FORM = Observation("android", "", "", (FIELD, SAVE, UiElement(3, "button", "Due date None selected")),
                   "", headings=("Purchase",))
CLICK = Action("click", "Save", element=2)


def test_scope_and_lifetime():
    c = Controller(GOAL, [DATE])
    assert not c.hint(FORM, True)["hint"]
    assert "Never overdue" in c.hint(FORM)["hint"]
    for obs in (replace(FORM, headings=("Consume",)), replace(FORM, headings=("Login",)),
                replace(FORM, text="Date optional"), replace(FORM, elements=(replace(FIELD, value="Rice"), *FORM.elements[1:]))):
        assert not c.hint(obs)["hint"]
    assert c.update(FORM, CLICK, replace(FORM, text="A due date is required")) == "blocked"
    assert c.hint(FORM)["hint"]
    # The same form with the same inputs after a save: the app did not accept it. Nothing is pending or refused.
    assert c.update(FORM, CLICK, FORM) == "no_effect"
    assert not c.pending and not c.refuse(FORM, CLICK)
    assert "No visible confirmation" in c.last
    # Leaving the form without a confirmation is an uncertain write. One blind repeat is refused, not more.
    overview = replace(FORM, headings=("Stock overview",), elements=())
    assert c.update(FORM, CLICK, overview) == "unresolved"
    assert c.refuse(FORM, CLICK)
    assert not c.refuse(FORM, CLICK)
    assert not c.hint(FORM)["hint"]
    assert c.update(FORM, Action("wait", "Inspect"), replace(FORM, text="Beans purchased")) == "confirmed"
    assert not c.hint(FORM)["hint"]
    undo = replace(FORM, elements=(replace(SAVE, name="Undo"),))
    assert c.update(undo, CLICK, FORM) == "reconcile"
    assert not c.hint(FORM)["hint"]


def test_query_selection_nested_and_focus():
    c = Controller(GOAL)
    query = Action("type", "Search", element=1, text="Beans")
    options = replace(FORM, elements=(replace(FIELD, focused=True), UiElement(4, "option", "Beans")))
    assert c.update(FORM, query, options) == "queried"
    assert not c.selected
    assert c.update(options, Action("click", "Choose", element=4), FORM) == "selected"
    assert c.selected == "Beans"
    child = replace(FORM, headings=("Create product",))
    assert c.update(FORM, Action("click", "Add", element=3), child) == "nested"
    assert c.parent == "purchase"
    assert c.entry_key(FORM, query) != c.entry_key(child, query)
    assert c.update(child, Action("back", "Back"), FORM) == "returned"
    assert c.update(FORM, Action("click", "Focus", element=1), options) == "changed"


def test_recorded_g1_failure_prefix_selection_then_preventive_hint():
    # Synthetic screens shaped like dev-04 t003/t004: "Ri" typed, row "Rice" tapped, save labelled Scan.
    goal = "Create Rice in Pantry and track it in bags. Record a purchase of six bags, use two bags."
    product = UiElement(1, "textbox", "Product", actions=("type", "click"), autocomplete=True)
    amount = UiElement(5, "textbox", "Amount in Bags", actions=("type", "click"))
    date = UiElement(9, "button", "Due date None selected")
    scan = UiElement(18, "button", "Scan", tooltip="Purchase")
    def form(value="", typed="", focus=False, options=()):
        return Observation("android", "", "", (replace(product, value=value, focused=focus), *options,
                                                replace(amount, value=typed), date, scan), "", headings=("Purchase",))
    c = Controller(goal, [DATE])
    searching = form("Ri", focus=True, options=(UiElement(4, "option", "Rice"),))
    assert c.update(form(), Action("type", "Search", element=1, text="Ri"), searching) == "queried"
    advice = c.hint(searching)
    assert not advice["hint"] and advice["reason"] == "record_not_bound"  # a search, not a different record
    assert c.update(searching, Action("click", "Choose", element=4), form("Rice")) == "selected"
    assert c.selected == "Rice" and not c.query
    ctx, advice = c.context(form("Rice"), False, "", 25, 80, 1600)
    assert advice["selected"] == "date-choice"  # before the first save, while the date is still empty
    assert "Selected record: Rice" in message(ctx) and "Search only" not in message(ctx)
    filled = form("Rice", "6")
    save = Action("click", "Save", element=18)
    assert c.update(filled, save, filled) == "no_effect"
    assert not c.refuse(filled, save) and c.hint(filled)["hint"]
    chosen = Observation("android", "", "", (replace(product, value="Rice"), replace(amount, value="6"),
                                             replace(date, name="Due date Never overdue"), scan), "",
                         headings=("Purchase",))
    assert not c.hint(chosen)["hint"]  # the field is no longer empty
    done = replace(form(), messages=("Added 6 Bags of Rice to stock",))
    assert c.update(chosen, save, done) == "confirmed"
    assert not c.hint(form())["hint"]  # an empty purchase form after confirmation does not revive the cue


def test_generic_required_choice_matches_the_same_field_and_retires():
    fact = dict(id="required-choice:purchase:due-date", operation="purchase", strength="explicit",
                evidence_ids=["W1", "W3", "W4"], remedy="Never overdue", requirement="A due date is required")
    c = Controller(GOAL, [fact])
    advice = c.hint(FORM)
    assert advice["selected"] == fact["id"] and "Never overdue worked there" in advice["hint"]
    assert len(advice["hint"].split()) <= 45
    chosen = replace(FORM, elements=(FIELD, SAVE, UiElement(3, "button", "Due date Never overdue")))
    assert not c.hint(chosen)["hint"]
    assert not c.hint(replace(FORM, headings=("Consume",)))["hint"]
    unrelated = replace(FORM, elements=(FIELD, SAVE, UiElement(3, "button", "Best before None selected")))
    assert not c.hint(unrelated)["hint"]  # a different field is not the required one


def test_form_fields_and_route_hints_follow_the_screen():
    fields = dict(id="form-fields:create", operation="create", strength="demonstrated", evidence_ids=["W2"],
                  remedy="Name, Default location, Quantity unit stock", requirement="")
    routes = [dict(id=f"route:{i}:{op}", operation=op, strength="demonstrated", evidence_ids=[f"W{i}"],
                   remedy=label, requirement="") for i, (op, label) in enumerate(
                       (("create", "Products"), ("purchase", "Purchase")), 1)]
    c = Controller(GOAL, [fields, *routes])
    overview = Observation("android", "", "", (UiElement(1, "button", "Stock overview"),), "")
    assert not c.hint(overview)['hint']  # do not expose an unbound route
    overview = replace(overview, elements=(*overview.elements, UiElement(3, 'button', 'Menu')))
    assert c.hint(overview)["selected"] == "route:1:create"
    create = Observation("android", "", "", (UiElement(1, "textbox", "Name", actions=("type",)),
                                              UiElement(2, "button", "Default location None selected")), "",
                         headings=("Create product",))
    assert c.hint(create)["selected"] == "form-fields:create"
    filled = replace(create, elements=(UiElement(1, "textbox", "Name", value="Beans", actions=("type",)),
                                       UiElement(2, "button", "Default location Pantry")))
    assert not c.hint(filled)["hint"]
    picker = Observation("android", "", "", (UiElement(1, "button", "Pantry"),), "")
    assert not c.hint(picker)["hint"]  # never on a picker inside a form flow
    c.done.add("create")
    assert c.hint(overview)["selected"] == "route:2:purchase"
    c.done.add("purchase")
    assert not c.hint(overview)["hint"]


def test_guard_empty_and_expiry():
    c = Controller(GOAL, [DATE])
    for _ in range(2):
        assert c.hint(FORM)["hint"]
        c.update(FORM, Action("wait", "Wait"), FORM)
    assert c.hint(FORM)["reason"] == "quarantined"
    ctx, _ = Controller(GOAL).context(FORM, False, "sensitive", 2, 98, 1700)
    empty, _ = Controller(GOAL, [DATE], "empty").context(FORM, False, "", 2, 98, 1700)
    assert message(ctx) == message(empty)
    assert "GUIDE" not in message(ctx) and "sensitive" not in message(ctx)
    guard = LoopGuard(3)
    a = Action("type", "Set", element=1, text="Product")
    guard.record(1, FORM, a, FORM, False)
    assert not guard.refuse(FORM, a)
    assert guard._key(FORM, a) != guard._key(FORM, replace(a, submit=True))


def test_secondary_tooltip_and_short_readback():
    button = UiElement(3, "button", "Scan", bounds=(1, 2, 3, 4), region="bottom right")
    obs = replace(FORM, elements=(button,))
    updated = with_tooltips(obs, {button.bounds: "Choose"})
    assert updated.elements[0].name == "Scan" and updated.elements[0].tooltip == "Choose"
    assert obs.fingerprint() == updated.fingerprint()
    amount = replace(FIELD, name="Amount in Bags", value="")
    before = replace(FORM, elements=(amount,))
    act = Action("type", "Amount", element=1, text="6")
    assert readback(before, act, before)
    assert not readback(before, act, replace(before, elements=(replace(amount, value="6,00"),)))
    assert not readback(before, replace(act, text="<<password>>"), before)


def test_key_is_not_a_business_value_and_login_excluded():
    key = Action("press", "Choose", text="ArrowDown")
    e = transition(1, GOAL, FORM, key, FORM, "unchanged")
    assert e["action"]["key"] == "ArrowDown" and "input" not in e["action"]
    assert not transition(2, GOAL, replace(FORM, headings=("Login",)), key, FORM, "changed")
    blocked = replace(FORM, messages=("A due date is required", "tester sent http://secret/ <<token>>"))
    e = transition(3, GOAL, blocked, CLICK, blocked, "blocked")
    assert "secret" not in str(e) and "A due date is required" in str(e)
    cancel = replace(blocked, elements=(replace(SAVE, name="Cancel"),))
    assert transition(3, GOAL, cancel, CLICK, blocked, "changed")["action"] != e["action"]


def test_late_call_never_delivered(monkeypatch):
    class Policy:
        def next_action(self, ctx):
            return CLICK
    clock = iter((99.0, 101.0))
    monkeypatch.setattr("parity.journey_loop.time.monotonic", lambda: next(clock))
    with pytest.raises(TimeoutError):
        decision(Policy(), None, 100)


def test_split_is_not_payer():
    c = Controller("Split Trip between Alex and Blair", [dict(id="split-members", operation="split")])
    people = tuple(UiElement(i, "checkbox", name, checked=i == 0, group="Participants")
                   for i, name in enumerate(("Alex", "Blair")))
    bill = replace(FORM, headings=("Bill",), elements=people)
    assert c.hint(bill)["hint"]
    assert not c.hint(replace(bill, elements=tuple(replace(e, checked=True) for e in people)))["hint"]
    assert not c.hint(replace(bill, elements=tuple(replace(e, group="Payer") for e in people)))["hint"]

def test_quantity_unit_settings_are_not_consumption():
    from parity.journey_evidence import area
    form = replace(FORM, headings=(), text="Quantity unit | Default when consuming",
                   elements=(UiElement(0, "button", "Default quantity unit consume Bag"),
                             UiElement(1, "button", "Save and close")))
    assert area(form) == "create"
    c = Controller(GOAL)
    effect = c.update(form, Action("click", "Save", element=1),
                      replace(FORM, headings=("Products",), groups=("Beans",)))
    assert effect == "confirmed" and "create" in c.done and "consume" not in c.done


def test_no_guide_difference_from_private_state():
    # The whole visible context is a pure function of the observed history, goal and budget.
    from parity.journey_verify import JourneyWatch, load_task, PROBES
    from pathlib import Path
    task = load_task(Path("tests/data/gui/config/pilot-grocy"), "g1-buy-and-use-stock")
    empty = {k: {"status": 200, "data": []} for k in PROBES}
    results = []
    for amount in (1, 6):
        watch = JourneyWatch(task, empty, dict(pantry_id=1, bag_id=3), [DATE])
        watch.events.append({"state": {"amount": amount}})
        c = Controller(GOAL, watch.plan)
        ctx, advice = c.context(FORM, False, "", 3, 97, 1550)
        results.append((message(ctx), advice, c.refuse(FORM, CLICK)))
    assert results[0] == results[1]


def test_inventory_count_is_confirmed_by_its_message():
    c = Controller("Create Eggs in the Fridge and record the 8 eggs I have now.")
    form = Observation("android", "", "", (UiElement(1, "button", "Back Inventory"), UiElement(2, "button", "OK")), "")
    done = replace(form, messages=("Stock amount of Eggs is now 8 Eggs",))
    assert c.update(form, Action("click", "Save", element=2), done) == "confirmed" and "inventory" in c.done


def test_area_hint_retires_after_a_save_or_a_later_area():
    # dev-09 egg count: the "create" area hint stayed after the product was saved from a settings sub-screen.
    routes = [dict(id=f"route:{i}:{op}", operation=op, strength="demonstrated", evidence_ids=[f"W{i}"], remedy=label,
                   requirement="") for i, (op, label) in enumerate((("create", "Products"), ("inventory", "Inventory")), 1)]
    c = Controller("Create Eggs in the Fridge and record the 8 eggs I have now.", routes)
    overview = Observation("android", "", "", (UiElement(1, "button", "Stock overview"),), "")
    assert not c.hint(overview)['hint']  # do not expose an unbound route
    overview = replace(overview, elements=(*overview.elements, UiElement(3, 'button', 'Menu')))
    assert c.hint(overview)["selected"] == "route:1:create"
    settings = Observation("android", "", "", (UiElement(1, "textbox", "Min. stock amount 6", actions=("type",)),
                                                UiElement(2, "button", "Save and close")), "")
    products = Observation("android", "", "", (UiElement(1, "clickable", "Eggs"),), "", headings=("Products",),
                           groups=("Eggs",))
    assert c.update(settings, Action("click", "Save", element=2), products) == "confirmed"
    assert c.hint(overview)["selected"] == "route:2:inventory"
    inventory = Observation("android", "", "", (UiElement(1, "button", "Back Inventory"),
                                                 UiElement(2, "button", "Scan", tooltip="Update amount")), "")
    c.update(inventory, Action("click", "Save", element=2), inventory)
    assert not c.hint(overview)["hint"]  # no stale area hint at the end of the run

def test_last_purchased_is_history_not_a_receipt():
    c = Controller(GOAL, [DATE])
    last = replace(FORM, text="Beans Last purchased: Never")
    assert c.update(FORM, Action("press", "search", text="ArrowDown"), last) != "confirmed"
    assert c.update(FORM, CLICK, last) != "confirmed"
    assert "purchase" not in c.done and c.hint(last)["hint"]
    after = replace(last, messages=("Added 3 Bags of Beans to stock",))
    assert c.update(last, CLICK, after) == "confirmed"


def test_website_prerequisite_line_is_counted_as_delivered_memory_not_as_a_hint():
    # The prerequisite line comes from the website plan and reaches the model: it was missing from the memory metrics.
    from parity.journeys.controller import Controller, message
    from parity.models import Observation, UiElement
    create = dict(id="draft:W1", operation="create", record="Quartz", value="Quartz", remedy="Name",
                  evidence_ids=["W1", "W2"], strength="demonstrated")
    use = dict(id="submission:W5", operation="purchase", record="Quartz", remedy="Amount",
               evidence_ids=["W3", "W5"], value="2", unit="Bag")
    goal = "Create Quartz in Grocy and purchase two bags."
    obs = Observation("android", "", "", (UiElement(3, "textbox", "Product", "", actions=("type",)),
                                          UiElement(4, "textbox", "Amount", "", actions=("type",))), "Purchase")
    ctx0, plain, _ = Controller(goal, []).prepare(obs, False, "", 0, 60, 100)
    ctx1, guided, _ = Controller(goal, [create, use]).prepare(obs, False, "", 0, 60, 100)
    assert ctx1.run_lines and not ctx0.run_lines and not guided["hint"]
    assert guided["memory"] and guided["memory_lines"] == 1
    assert guided["memory_chars"] == len(message(ctx1)) - len(message(ctx0)) > 0
    assert not plain["memory"] and plain["memory_chars"] == 0 and plain["memory_lines"] == 0


def test_a_complete_name_that_starts_the_goal_record_is_another_record_not_a_search():
    goal = "Create Quartz Premium in Pantry and track it in bags. Record a purchase of three bags."
    c = Controller(goal, [DATE])
    product = UiElement(1, "textbox", "Product", actions=("type", "click"), autocomplete=True)
    def form(value, focus=False, options=()):
        return Observation("android", "", "", (replace(product, value=value, focused=focus), *options,
                                                UiElement(9, "button", "Due date None selected")), "",
                           headings=("Purchase",))
    assert c.hint(form("Quartz"))["reason"] == "different_record"  # the record Quartz is chosen, not Quartz Premium
    assert c.hint(form("Quartz", focus=True))["reason"] != "different_record"  # still typing
    assert c.hint(form("Quartz", options=(UiElement(4, "option", "Quartz Premium"),)))["reason"] != "different_record"
    assert c.hint(form("Rice"))["reason"] == "different_record"
    assert c.hint(form("Quartz Premium"))["reason"] != "different_record"
