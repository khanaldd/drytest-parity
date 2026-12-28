
from dataclasses import replace

import pytest

from parity.journeys.controller import Controller
from parity.journeys.plan import compile_plan, extract, load_plan
from parity.models import Observation, UiElement


def screen(area="other", headings=(), fields=(), messages=()):
    return {
        "area": area, "headings": list(headings), "fields": [{"field": f} for f in fields],
        "messages": list(messages), "rows": [],
    }


def event(label, before, after, *, kind="click", outcome="changed", error=""):
    return {"action": {"kind": kind, "target": label}, "context": before["area"],
            "before": before, "after": after, "outcome": outcome, "error": error}


CASES = (
    ("Create folders and sort records by year.", "New folder", "Files",
     screen(headings=("Inbox - All files", "Create new folder"), fields=("Folder name",)), "folder"),
    ("Create a release with notes.", "New release", "Releases",
     screen(fields=("Tag name", "main", "Release title")), "release"),
    ("Open a pull request and add a review comment.", "New pull request", "Pull requests",
     screen(headings=("New pull request Select the branch to merge into and the branch to pull from.",)), "pull-request"),
)


def facts_for(goal, trace):
    compiled = compile_plan(None, goal, "webguide", trace, "isolated-offline-test")
    return compiled, load_plan(compiled, compiled["sha"], compiled["identity"], "webguide", goal)


def prepare(goal, facts, obs):
    controller = Controller(goal, facts)
    return controller.prepare(obs, False, "", 0, 30, 60)


@pytest.mark.parametrize("goal,label,title,opened,kind", CASES)
def test_semantic_entry_is_extracted_from_public_transition_and_bound_to_current_control(goal, label, title, opened, kind):
    source = {"W6": event(label, screen(), opened)}
    compiled, facts = facts_for(goal, source)
    assert compiled["available"]
    assert [(f["id"], f["evidence_ids"], f["remedy"]) for f in facts] == [
        (f"semantic-entry:{kind}:W6", ("W6",), label)]
    obs = Observation("android", "", "", (UiElement(19, "button", label),), title)
    ctx, audit, local = prepare(goal, facts, obs)
    assert audit["reason"] == "semantic_entry"
    assert audit["selected"] == facts[0]["id"]
    assert len(ctx.hints) == 1 and "[19]" in ctx.hints[0]
    assert local is None


@pytest.mark.parametrize("goal,label,title,opened,kind", CASES)
def test_no_semantic_fact_if_click_fails_wrong_or_same_form_or_unrelated_goal(goal, label, title, opened, kind):
    variants = (
        (goal, event(label, screen(), opened, outcome="failed")),
        (goal, event(label, screen(), screen())),
        (goal, event(label, opened, opened)),
        (goal, event(label, screen(), opened, error="not performed")),
        ("Inspect records without making changes.", event(label, screen(), opened)),
    )
    for run_goal, row in variants:
        assert not any(f.id.startswith("semantic-entry:") for f in extract({"W6": row}, run_goal))


@pytest.mark.parametrize("goal,label,title,opened,kind", CASES)
def test_semantic_entry_never_guesses_if_missing_ambiguous_wrong_surface_or_active_draft(goal, label, title, opened, kind):
    _, facts = facts_for(goal, {"W6": event(label, screen(), opened)})
    target = UiElement(19, "button", label)
    obs = Observation("android", "", "", (target,), title)
    variants = (
        replace(obs, text="Unrelated list"),
        replace(obs, elements=()),
        replace(obs, elements=(replace(target, enabled=False),)),
        replace(obs, elements=(target, replace(target, id=20))),
        replace(obs, elements=(replace(target, role="row"),)),
        replace(obs, elements=(*obs.elements, UiElement(20, "textbox", "Title", actions=("type",)))),
        replace(obs, elements=(*obs.elements, UiElement(20, "button", "Save"))),
    )
    for current in variants:
        ctx, audit, local = prepare(goal, facts, current)
        assert not ctx.hints and not audit["selected"] and local is None


def test_invoice_lookup_retains_area_and_empty_field_protections():
    # Reproduces the archived W31→W33 shape without any customer or invoice data.
    goal = "Convert the quote to an invoice, then record half of the remaining balance."
    before = screen("products", ("Edit Invoice",), ("Quantity",))
    after = screen("products", ("Edit Invoice",), ("Quantity",), ("Successfully updated invoice",))
    source = {
        "W31": event("Quantity", before, before, kind="type"),
        "W32": event("Notes", before, before, kind="focus"),
        "W33": event("Save", before, after),
    }
    source["W31"]["action"]["unlisted_amount"] = True
    _, facts = facts_for(goal, source)
    assert [f["id"] for f in facts] == ["lookup:W31"]
    field = UiElement(17, "textbox", "Quantity", actions=("type",))
    products = Observation("android", "", "", (field,), "Products")
    unscoped = replace(products, text="Line Item")
    for obs in (unscoped, replace(products, elements=(replace(field, value="1"),)),
                replace(products, elements=(field, replace(field, id=18)))):
        ctx, audit, local = prepare(goal, facts, obs)
        assert not ctx.hints and not audit["selected"] and local is None
    _, unavailable, _ = prepare(goal, facts, replace(unscoped, elements=(replace(field, value="1"),)))
    assert unavailable["lookup_bindings"]["lookup:W31"] == dict(
        scope_matches=False, empty_fields=0, populated_fields=1, already_exposed=False)
    ctx, audit, local = prepare(goal, facts, products)
    assert len(ctx.hints) == 1 and audit["selected"] == "lookup:W31"
    assert "calculate it here" in ctx.hints[0] and local is None




@pytest.mark.parametrize("case,alias,alias_scope", (
    (CASES[0], "Create folder", "Browse files"),
    (CASES[1], "Add release", "Release list"),
    (CASES[2], "Open a pull request", "Pull request list"),
))
def test_alias_binding_does_not_require_same_label_layout_or_order(case, alias, alias_scope):
    goal, label, _, opened, kind = case
    _, facts = facts_for(goal, {"W6": event(label, screen(), opened)})
    fid = facts[0]["id"]
    target = UiElement(71, "menuitem", alias, bounds=(0, 20, 200, 55))
    known = UiElement(3, "button", "Search")
    for obs in (
        Observation("android", "native-root", "", (known, target), alias_scope),
        Observation("android", "different-renderer", "", (replace(target, id=4, bounds=(123, 900, 400, 955)), known), alias_scope),
    ):
        ctx, audit, local = prepare(goal, facts, obs)
        number = next(e.id for e in obs.elements if e.name == alias)
        assert audit["semantic_bindings"][fid] == "semantic_alias"
        assert audit["reason"] == "semantic_entry"
        assert len(ctx.hints) == 1 and f"[{number}]" in ctx.hints[0]
        assert "Check it before making changes." in ctx.hints[0]
        assert local is None


@pytest.mark.parametrize("case,alias,unrelated", (
    (CASES[0], "Create folder", "Rename folder"),
    (CASES[1], "Add release", "Publish release"),
    (CASES[2], "Open a pull request", "Create pull request"),
))
def test_abstain_when_alias_context_action_or_uniqueness_is_wrong(case, alias, unrelated):
    goal, label, title, opened, kind = case
    _, facts = facts_for(goal, {"W6": event(label, screen(), opened)})
    fid = facts[0]["id"]
    target = UiElement(71, "menuitem", alias)
    obs = Observation("android", "", "", (target,), title)
    for other, reason in (
        (replace(obs, text="Unrelated list"), "surface_mismatch"),
        (replace(obs, text=f"Edit item | {title}", headings=(title,)), "active_draft"),
        (replace(obs, elements=(target, UiElement(72, "button", label))), "ambiguous_control"),
        (replace(obs, elements=(replace(target, enabled=False),)), "unavailable_control"),
        (replace(obs, elements=(replace(target, name=unrelated),)), "unmatched_control"),
        (replace(obs, elements=(replace(target, name=alias + " settings"),)), "unmatched_control"),
        (replace(obs, elements=(replace(target, name=unrelated, tooltip=alias),)), "unmatched_control"),
        (replace(obs, elements=(target, UiElement(72, "textbox", "Editor", actions=("type",)))), "active_draft"),
        (replace(obs, elements=(replace(target, tooltip="Delete record"),)), "unavailable_control"),
    ):
        ctx, audit, local = prepare(goal, facts, other)
        assert audit["semantic_bindings"][fid] == reason
        assert not ctx.hints and not audit["selected"] and local is None
