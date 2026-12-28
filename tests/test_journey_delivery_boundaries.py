"""Synthetic observations exercising scoped guidance on unfamiliar screens."""
from dataclasses import replace

from parity.journeys.controller import Controller, message
from parity.models import Action, Observation, UiElement


def view(text, *items):
    return Observation("android", "", "", items, text)


def button(index, title, role="button"):
    return UiElement(index, role, title)


def textbox(index, name, value):
    return UiElement(index, "textbox", name, value=value, actions=("type",))


def route(operation):
    return dict(id=f"route:1:{operation}", operation=operation,
                evidence_ids=["W1", "W4"], remedy=operation.capitalize())


def decision(controller, observation):
    return controller.prepare(observation, False, "", 0, 50, 900)


def observe(controller, step, before, after, action):
    return controller.observe(step, before, action, after, "", False, True)[0]


def test_uncertain_save_blocks_the_same_draft_but_does_not_disable_unrelated_guidance():
    controller = Controller("Use two cups of Beans and purchase rice.", [route("purchase")])
    form = view("Consume", textbox(0, "Product", "Beans"), textbox(1, "Amount", "2"),
                button(2, "Save"))
    save = Action("click", "Save", 2)
    result = view("Check activity")
    hub = view("Stock overview", button(4, "Purchase"))
    other = replace(form, elements=(textbox(0, "Product", "Lentils"), *form.elements[1:]))

    assert observe(controller, 1, form, result, save) == "unresolved"
    assert not controller.done
    assert controller.pending_on(form)
    assert not controller.pending_on(other)
    assert not controller.refuse(other, save)
    observe(controller, 2, result, hub, Action("back", "Back to stock"))
    ctx, audit, local = decision(controller, hub)
    assert audit["local"] and local.element == 4
    assert "Unconfirmed consume" not in message(ctx)
    assert controller.refuse(form, save)
    assert not controller.refuse(form, save)


def test_uncertain_save_can_still_observe_a_delayed_receipt_before_moving_on():
    controller = Controller("Use two cups of Beans.")
    form = view("Consume", textbox(0, "Product", "Beans"), button(2, "Save"))
    result = view("Check activity")
    receipt = replace(result, messages=("Consumed Beans",))
    assert observe(controller, 1, form, result, Action("click", "Save", 2)) == "unresolved"
    assert observe(controller, 2, result, receipt, Action("wait", "Wait for the receipt")) == "confirmed"
    assert not controller.pending and controller.done == {"consume"}


def test_open_route_requires_navigation_evidence_beyond_the_operation_word():
    controller = Controller("Use two cups of Beans.", [route("consume")])
    target = button(7, "Consume")
    review = view("Review stock change", button(0, "Cancel"), button(1, "Changes"),
                  button(2, "Details"), target)
    unlabelled = view("Current order", button(0, "Status"), button(1, "Total"),
                     button(2, "Details"), target)
    for ambiguous in (review, unlabelled):
        assert decision(controller, ambiguous)[2] is None
    hub = view("Stock overview", target)
    assert decision(controller, hub)[2].element == 7
    drawer = view("Main menu", button(11, "button drawer consume"))
    assert decision(controller, drawer)[2].element == 11


def test_one_failed_row_edit_does_not_disable_memory_for_the_next_bookmark():
    fact = dict(id="empty-tags", operation="bookmarks", evidence_ids=["W1", "W4"])
    controller = Controller("Tag all untagged bookmarks.", [fact])
    first = button(2, "One https://example.test/one", "clickable")
    second = button(4, "Two https://example.test/two", "clickable")
    listing = view("Untagged bookmarks | 2 items", first, second)
    editor = view("Bookmark detail", button(5, "Edit bookmark"), button(6, "Remove bookmark"))
    observe(controller, 1, listing, editor, Action("click", "Open first row", first.id))
    failed = decision(controller, editor)[2]
    assert failed.element == 5
    assert observe(controller, 2, editor, editor, failed) == "unchanged"
    assert not decision(controller, editor)[2]

    observe(controller, 3, editor, listing, Action("back", "Return to bookmarks"))
    row = decision(controller, listing)[2]
    assert row.element == second.id
    observe(controller, 4, listing, editor, row)
    retry = decision(controller, editor)[2]
    assert retry.element == 5


def test_route_failure_allows_a_different_navigation_surface_with_a_retry_cap():
    controller = Controller("Use two cups of Beans.", [route("consume")])
    first = view("Stock overview", button(7, "Consume"))
    second = view("Menu", button(4, "button drawer consume"))
    third = view("Menu | replenished", button(5, "button drawer consume"))
    intermediary = view("Home")
    first_attempt = decision(controller, first)[2]
    observe(controller, 1, first, first, first_attempt)
    assert not decision(controller, first)[2]

    observe(controller, 2, first, intermediary, Action("back", "Leave hub"))
    observe(controller, 3, intermediary, second, Action("back", "Return to menu"))
    second_attempt = decision(controller, second)[2]
    assert second_attempt.element == 4
    observe(controller, 4, second, second, second_attempt)
    observe(controller, 5, second, intermediary, Action("back", "Leave menu"))
    observe(controller, 6, intermediary, third, Action("back", "Return to menu"))
    assert not decision(controller, third)[2]


def test_a_stock_row_appearing_after_save_is_not_proof_its_quantity_changed():
    form = view("Consume", textbox(0, "Product", "Beans"), textbox(1, "Amount", "2"),
                button(2, "Save"))
    result = replace(view("Stock overview | Beans"), groups=("Beans 2 Cups",))
    save = Action("click", "Save", 2)
    for old_groups in ((), ("Beans 2.00 Cups",), ("Beans 4 Bags",),
                       ("Beans 4 Cups", "Beans 7 Cups")):
        controller = Controller("Create Beans in Pantry and use some.")
        assert observe(controller, 1, replace(form, groups=old_groups), result, save) == "unresolved"
        assert not controller.done
    controller = Controller("Create Beans in Pantry and use some.")
    assert observe(controller, 1, replace(form, groups=("Beans 4 Cups",)), result, save) == "confirmed"
