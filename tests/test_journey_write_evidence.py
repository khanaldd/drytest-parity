"""Failure text must never become a positive memory just because it mentions saving."""
from dataclasses import replace

import pytest

from parity.journeys.evidence import snapshot
from parity.journeys.plan import extract, saved, succeeded
from parity.models import Observation


def submission(notice, outcome="changed"):
    return dict(action={"kind": "click", "target": "Save"}, context="purchase", outcome=outcome,
                before={"area": "purchase", "messages": []}, after={"area": "overview", "messages": [notice]})


@pytest.mark.parametrize("notice", [
    "Not saved", "Changes were not saved.", "It couldn’t be saved", "Update failed", "Record was never added",
    "Failed to save", "Cannot update the item", "The new record was not created", "Amount not transferred"])
def test_failed_save_cannot_enable_a_route(notice):
    bad = submission(notice, "confirmed")
    assert not succeeded(bad)
    assert not saved(bad)
    opened = dict(context="overview", action={"kind": "click", "target": "Purchase"},
                  before={"area": "overview"}, after={"area": "purchase"})
    assert not extract({"W1": opened, "W2": bad}, "Buy rice")
    assert [f.id for f in extract({"W1": opened, "W2": submission("Saved")}, "Buy rice")] == ["route:1:purchase"]


def test_keep_polarity_without_storing_private_notification():
    form = Observation("web", "", "", (), "", messages=("Account private@example.org was not saved",))
    assert snapshot(form, "Add a new product")["messages"] == ["Not saved"]
    assert snapshot(replace(form, messages=("Product added",)), "Add a new product")["messages"] == ["Product added"]
    receipt = submission("Stock amount of Flour is now 2 Bags Undo")
    receipt["after"]["messages"].append("A due date is required")
    assert saved(receipt) and succeeded(receipt)
