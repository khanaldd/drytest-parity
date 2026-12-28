from dataclasses import replace

from parity.journeys.controller import Controller
from parity.journeys.guidance import route_target
from parity.models import Observation, UiElement


CREATE = dict(id="draft:W1", operation="create", record="Quartz", value="Quartz", remedy="Name",
              evidence_ids=["W1", "W2"], strength="demonstrated")
USE = dict(id="submission:W5", operation="purchase", record="Quartz", remedy="Amount",
           evidence_ids=["W3", "W5"], value="2", unit="Bag")
ROUTE = dict(id="route:2:purchase", operation="purchase", remedy="Purchase", evidence_ids=["W3", "W5"])
PRODUCTS = Observation("android", "", "", (UiElement(4, "button", "Back"),
                                            UiElement(8, "clickable", "Quartz")), "Products")
PARENT = replace(PRODUCTS, text="Master data")
HOME = Observation("android", "", "", (UiElement(11, "button", "Purchase"),), "Stock overview")


def next_decision(controller, obs):
    return controller.prepare(obs, False, "", 0, 60, 100)[1:]


def make_controller(confirmed=True, plan=None):
    c = Controller("Create Quartz and purchase two bags.", [CREATE, USE, ROUTE] if plan is None else plan)
    if confirmed:
        c.memory_created.add("quartz")
        c.done.add("create")
    return c


def test_confirmed_creation_can_ground_two_distinct_escapes_then_click_destination():
    c = make_controller()
    for obs in PRODUCTS, PARENT:
        audit, action = next_decision(c, obs)
        assert action is None
        assert audit["reason"] == "route_navigation"
        assert "[4]" in audit["hint"] and "do not open a record" in audit["hint"]
        c.guide.feedback("changed")
        assert not next_decision(c, obs)[0]["hint"]
    audit, action = next_decision(c, HOME)
    assert action.element == 11 and audit["local"]


def test_drafts_missing_prerequisites_and_baseline_cannot_use_back_guidance():
    dirty = replace(PRODUCTS, elements=(*PRODUCTS.elements, UiElement(9, "button", "Save and close")))
    invalid = replace(PRODUCTS, elements=(*PRODUCTS.elements,
                                        UiElement(9, "textbox", "Name", actions=("type",))))
    double_back = replace(PRODUCTS, elements=(*PRODUCTS.elements, UiElement(9, "button", "Back")))
    for obs in dirty, invalid, double_back:
        audit, action = next_decision(make_controller(), obs)
        assert not audit["hint"] and not action
    for c in make_controller(confirmed=False), make_controller(plan=[]):
        audit, action = next_decision(c, PRODUCTS)
        assert not audit["hint"] and not action


def test_route_target_prefers_one_enabled_label_and_never_guesses_between_matches():
    duplicate = replace(HOME, elements=(*HOME.elements, UiElement(1, "button", "Purchase")))
    assert route_target(ROUTE, duplicate) is None
    assert next_decision(make_controller(), duplicate)[1] is None
    alternate = replace(duplicate, elements=(duplicate.elements[0], replace(duplicate.elements[1], enabled=False)))
    assert route_target(ROUTE, alternate).id == 11


def test_control_ids_are_taken_from_current_screen_not_recorded_coordinates():
    c = make_controller()
    screen = replace(PRODUCTS, elements=(UiElement(55, "button", "Open navigation menu"), PRODUCTS.elements[1]))
    audit, action = next_decision(c, screen)
    assert "[55]" in audit["hint"] and action is None


def test_premature_visit_does_not_retire_route_after_named_creation():
    c = make_controller(confirmed=False)
    audit, action = next_decision(c, HOME)
    assert audit["reason"] == "defer_until_created"
    assert "[11]" in audit["hint"] and action is None
    c.visited.update(("purchase", "consume"))
    assert not next_decision(c, PRODUCTS)[0]["hint"]
    c.memory_created.add("quartz")
    c.done.add("create")
    audit, action = next_decision(c, PRODUCTS)
    assert audit["reason"] == "route_navigation" and action is None
    c.guide.feedback("changed")
    audit, action = next_decision(c, HOME)
    assert action and action.element == 11
    c.done.add("purchase")
    audit, action = next_decision(c, HOME)
    assert not audit["hint"] and action is None
