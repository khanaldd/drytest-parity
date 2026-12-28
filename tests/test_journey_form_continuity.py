import pytest

from parity.journeys.plan import extract


def observation(area, messages=(), fields=()):
    return dict(area=area, messages=list(messages), fields=list(fields))


def event(context, kind, target, before=None, after=None, outcome="changed", error=False):
    return dict(context=context, action=dict(kind=kind, target=target),
                before=before or observation(context), after=after or observation(context),
                outcome=outcome, error=error)


NEED = "A due date is required"
REQUIRED = observation("purchase", (NEED,))


def chosen():
    return event("purchase", "click", "Never overdue", before=REQUIRED,
                 after=observation("purchase", fields=(dict(field="Never overdue", checked=True),)))


@pytest.mark.parametrize("bridge", [
    None,  # Could be a refused action or a recording gap.
    event("purchase", "click", "Cancel", error=True),
    event("purchase", "click", "Discard changes"),
    event("purchase", "back", ""),
    event("purchase", "click", "New product", after=observation("create")),
])
def test_requirement_cannot_join_a_later_form_save(bridge):
    source = {
        "W1": event("purchase", "click", "OK", after=REQUIRED, outcome="blocked"),
        "W2": chosen(),
        "W4": event("purchase", "click", "OK", outcome="confirmed"),
    }
    if bridge is not None:
        source["W3"] = bridge
    assert not [f for f in extract(source, "Purchase two apples.") if f.id.startswith("required-choice:")]


def test_requirement_cites_the_current_episode():
    notice = event("purchase", "click", "OK", after=REQUIRED, outcome="blocked")
    source = {
        "W1": notice,
        "W2": event("purchase", "click", "Cancel", before=REQUIRED),
        "W3": notice,
        "W4": chosen(),
        "W5": event("purchase", "click", "OK", outcome="confirmed"),
    }
    facts = extract(source, "Purchase two apples.")
    assert [(f.remedy, f.evidence_ids) for f in facts] == [("Never overdue", ("W3", "W4", "W5"))]


@pytest.mark.parametrize("bridge", [
    None,
    event("create", "click", "Cancel", error=True),
    event("create", "click", "Discard changes"),
    event("create", "click", "Other view", after=observation("overview")),
])
def test_route_and_form_fields_require_an_uninterrupted_submission(bridge):
    source = {
        "W1": event("products", "click", "Add", after=observation("create")),
        "W2": event("create", "type", "Name"),
        "W3": event("create", "select", "Quantity unit"),
        "W5": event("create", "click", "Save", after=observation("products"), outcome="confirmed"),
    }
    if bridge is None:
        source["W4"] = source.pop("W5")
        facts = extract(source, "Set up flour.")
        assert {f.id for f in facts} == {"route:1:create", "form-fields:create"}
        source["W5"] = source.pop("W4")
    else:
        source["W4"] = bridge
    assert not extract(source, "Set up flour.")
