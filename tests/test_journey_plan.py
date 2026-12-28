import json
import re
from types import SimpleNamespace

import pytest

from parity.journey_plan import compile_plan, load_plan, public_events, validate
from parity.journey_verify import score, tokens

from synthetic_journey import TASK, SyntheticMuse, client, demo, proposal


@pytest.fixture
def web(tmp_path):
    output = tmp_path / "synthetic-only"
    demo(output)
    return output


def test_prompt_parity_and_replay(web):
    example = json.loads((web / "synthetic-example.json").read_text(encoding="utf8"))
    prompts = {k: re.sub(r"decisions, \d+s", "decisions, Ts", v) for k, v in example["prompts"].items()}
    assert prompts["goal"] == prompts["docplan"]
    body = prompts["webguide"].split("GUIDE\n")[1].split("\n")[0]
    assert "Never overdue" in body
    # Only the advice itself, and its expiry notice, may differ between conditions.
    advice_free = prompts["webguide"].replace("GUIDE\n" + body + "\n", "")
    advice_free = advice_free.replace("Previous GUIDE expired. Use current screen evidence.\n", "")
    assert advice_free == prompts["goal"]
    assert "GUIDE\n" not in example["subsequent_prompt"] and example["suppressed"]["reason"] == "no_matching_fact"
    assert example["clean_completion"]
    folder = web / "synthetic-docplan"
    path = folder / "milestones.json"
    data = json.loads(path.read_text())
    data.update(verified=True, all_reached=True)
    path.write_text(json.dumps(data))
    assert not score(folder, TASK)["verified"]
    data["task_sha"] = "other"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        score(folder, TASK)


def test_validation(web):
    events = public_events(json.loads((web / "synthetic-example.json").read_text(encoding="utf8"))["visible"])
    for key, value in (("requires", ["purchase"]), ("evidence_ids", ["none"]),
                       ("values", {"quantity": "two"}), ("values", {"unit": "kg"}),
                       ("cue", "4 bags left"), ("cue", "no due date required"), ("cue", "click button 7")):
        raw = proposal(True)
        raw["nodes"][0][key] = value
        with pytest.raises(ValueError):
            validate(raw, TASK.goal, events)
    audit = compile_plan(client(SyntheticMuse(True)), TASK.goal, "webguide", events, "demo")
    assert audit["facts"][0]["strength"] == "explicit"
    with pytest.raises(ValueError):
        load_plan(audit, "wrong", "demo", "webguide", TASK.goal)
    events["W3"]["after"].update(messages=[], fields=[])
    assert validate(proposal(True), TASK.goal, events)[0][0]["strength"] == "demonstrated"
    events["W4"]["after"].update(fields=[])
    assert not validate(proposal(True), TASK.goal, events)[0]


def test_one_unsupported_node_does_not_discard_a_grounded_fact(web):
    # dev-05: one value the validator could not match to the goal rejected the whole plan and its date fact.
    events = public_events(json.loads((web / "synthetic-example.json").read_text(encoding="utf8"))["visible"])
    raw = proposal(True)
    extra = dict(raw["nodes"][0], id="inspect", outcome="Check the remaining Rice", constraints=[],
                 values={"answer_view": "Shelf 9"}, requires=["purchase"])
    raw["nodes"].append(extra)
    facts, omitted = validate(raw, TASK.goal, events)
    assert [f["id"] for f in facts] == ["date-choice"]
    assert any(o.startswith("node inspect:") for o in omitted)
    # A displayed option label under an unexpected key is evidence, not a changed binding. A new number is not.
    shown = proposal(True)
    shown["nodes"][0]["values"]["choice"] = "Never overdue"
    assert validate(shown, TASK.goal, events)[0][0]["remedy"] == "Never overdue"
    shown["nodes"][0]["values"]["choice"] = "Never overdue 4"
    with pytest.raises(ValueError):
        validate(shown, TASK.goal, events)
    # A dependency on a node that never existed is still invented structure.
    missing = proposal(True)
    missing["nodes"][0]["requires"] = ["create"]
    with pytest.raises(ValueError, match="dependency"):
        validate(missing, TASK.goal, events)


def event(i, context, kind, target, before, after, outcome, fields=()):
    state = lambda msgs, f=(): dict(area=context, fields=list(f), headings=[], messages=list(msgs), rows=[])
    return f"W{i}", dict(id=f"W{i}", context=context, action=dict(kind=kind, target=target), outcome=outcome,
                         error=False, before=state(before), after=state(after, fields))


def test_deterministic_required_choice_from_visible_events():
    from parity.journey_plan import extract, facts_for
    need, other = "A due date is required", "You have to select a product"
    rows = dict([event(1, "purchase", "type", "", [], [need, other], "queried"),
                 event(2, "purchase", "click", "Rice", [need, other], [need], "selected"),  # product: in the goal
                 event(3, "purchase", "click", "Never overdue", [need], [], "selected",
                       [dict(field="Never overdue", checked=True)]),
                 event(4, "purchase", "click", "OK", [], ["Added 6 Bags of Rice to stock"], "confirmed")])
    facts = extract(rows, TASK.goal)
    assert [(f.id, f.remedy, f.requirement, f.evidence_ids) for f in facts] == [
        ("required-choice:purchase:due-date", "Never overdue", need, ("W1", "W3", "W4"))]
    # Two requirements cleared by one action are ambiguous; no confirmation means no fact.
    ambiguous = dict(rows, W3=event(3, "purchase", "click", "Never overdue", [need, other], [], "selected",
                                    [dict(field="Never overdue", checked=True)])[1])
    assert not extract(ambiguous, TASK.goal)
    assert not extract({k: v for k, v in rows.items() if k != "W4"}, TASK.goal)
    # A rejected or malformed compiler proposal never removes the deterministic fact.
    facts, _, error = facts_for([{"broken": True}], TASK.goal, rows)
    assert error and [f["id"] for f in facts] == ["required-choice:purchase:due-date"]


def test_form_fields_and_area_order_from_visible_events():
    from parity.journey_plan import extract
    msgs = ["A name is required", "A location is required", "A quantity unit is required"]
    rows = dict([event(1, "products", "click", "Add", [], msgs, "changed"),
                 event(2, "create", "type", "Name", msgs, msgs[1:], "changed"),
                 event(3, "create", "select", "Default location", msgs[1:], msgs[2:], "selected"),
                 event(4, "create", "select", "Quantity unit stock", msgs[2:], [], "selected"),
                 event(5, "create", "click", "Save", [], [], "unresolved"),
                 event(6, "products", "click", "Purchase", [], [], "changed"),
                 event(7, "purchase", "click", "OK", [], ["Added 6 Bags of Rice to stock"], "confirmed")])
    rows["W1"]["after"]["area"] = "create"
    rows["W5"]["after"]["area"] = "products"
    rows["W6"]["after"]["area"] = "purchase"
    facts = {f.id: f for f in extract(rows, TASK.goal)}
    assert facts["form-fields:create"].remedy == "Name, Default location, Quantity unit stock"
    assert [(f.operation, f.remedy) for k, f in sorted(facts.items()) if k.startswith("route:")] == [
        ("create", "Products"), ("purchase", "Purchase")]


def test_compiler_failure_keeps_deterministic_web_fact():
    rows = dict([event(1, "purchase", "type", "", [], ["A due date is required"], "queried"),
                 event(2, "purchase", "click", "Never overdue", ["A due date is required"], [], "selected",
                       [dict(field="Never overdue", checked=True)]),
                 event(3, "purchase", "click", "OK", [], [], "confirmed")])
    def fail(*args):
        raise ValueError("not json")
    fake = SimpleNamespace(decide=fail, name="synthetic", usage=lambda: dict(input_tokens=5, output_tokens=1))
    audit = compile_plan(fake, TASK.goal, "webguide", rows, "test")
    assert audit["available"] and audit["reason"] == "available" and audit["errors"]
    assert load_plan(audit, audit["sha"], "test", "webguide", TASK.goal) == audit["facts"]


def test_rejected_proposal_is_kept_for_audit(web):
    events = public_events(json.loads((web / "synthetic-example.json").read_text(encoding="utf8"))["visible"])
    bad = proposal(True)
    bad["nodes"][0]["values"]["unit"] = "kg"
    fake = SimpleNamespace(decide=lambda *a: json.dumps(dict(plan_json=json.dumps(bad))), name="synthetic",
                           usage=lambda: dict(input_tokens=10, output_tokens=5))
    audit = compile_plan(fake, TASK.goal, "webguide", events, "test")
    assert audit["proposal"] == bad and len(audit["errors"]) == 1
    # The rejected proposal adds nothing; the visible blocked-then-corrected events still teach the choice.
    assert [f["id"] for f in audit["facts"]] == ["required-choice:purchase:due-date"] and audit["available"]
    empty = {k: v for k, v in events.items() if v["outcome"] != "confirmed"}
    assert compile_plan(fake, TASK.goal, "webguide", empty, "test")["reason"] == "invalid_plan"


def test_compiler_failure_cost():
    def fail(*args):
        raise ValueError("wrong schema")
    fake = SimpleNamespace(decide=fail, name="synthetic", usage=lambda: dict(input_tokens=800, output_tokens=100))
    result = compile_plan(fake, TASK.goal, "docplan", {"D1": "Purchase"}, "test")
    assert result["tokens"] == 900 and not result["available"]
    assert tokens({"calls": 2, "input_tokens": 30, "output_tokens": 2, "unknown_usage": 1}) is None
    assert tokens({}) is None


def test_split_compiler_requires_distinct_checked_participants():
    goal = "Split a trip bill between Alex and Blair."
    fields = [dict(field=who, checked=True, group="Participants") for who in ("Alex", "Blair")]
    source = {
        "W1": dict(context="split", error=False, outcome="blocked", after={"messages": ["Missing participants"]}),
        "W2": dict(context="split", error=False, outcome="confirmed", before={"fields": fields}),
    }
    plan = proposal(False)
    plan["nodes"][0].update(id="share", entity="bill", outcome="Split", values={}, concepts=["participants"],
                            cue="Check split", evidence_ids=["W1", "W2"])
    assert validate(plan, goal, source)[0][0]["id"] == "split-members"
    fields[-1]["group"] = "Payer"
    assert not validate(plan, goal, source)[0]


def test_no_unrelated_or_ill_typed_claims():
    for values in ({"quantity": 6}, {"unit": "Pantry"}, {"product": "Pantry"}, {"name": ""}):
        raw = proposal(False)
        raw["nodes"][0]["values"] = values
        with pytest.raises(ValueError):
            validate(raw, TASK.goal, {"D2": "Products"})

def test_missing_input_is_not_inverted_requirement(web):
    events = public_events(json.loads((web / "synthetic-example.json").read_text(encoding="utf8"))["visible"])
    raw = proposal(True)
    rule = raw["nodes"][0]["constraints"][0]
    rule.update(when="No due date is supplied", requirement="A due date is required unless Never overdue is chosen")
    fact = validate(raw, TASK.goal, events)[0][0]
    assert fact["strength"] == "explicit" and fact["remedy"] == "Never overdue"
    for bad in ["No due date is required", "Due date is optional", "No date necessary", "Date not required"]:
        rule["requirement"] = bad
        with pytest.raises(ValueError):
            validate(raw, TASK.goal, events)


def test_success_message_counts_when_the_form_resets_at_once():
    # Website inventory: the save shows "... is now 8 ..." while the reset form shows its requirement again.
    from parity.journey_plan import extract
    need = "A due date is required"
    goal = "Create Eggs in the Fridge and record the 8 eggs I have now."
    rows = dict([event(1, "products", "click", "", [], [], "changed"),
                 event(2, "inventory", "type", "", [], [need], "queried"),
                 event(3, "inventory", "click", "Never overdue", [need], [], "selected",
                       [dict(field="Never overdue", checked=True)]),
                 event(4, "inventory", "click", "OK", [], ["Stock amount of Eggs is now 8 Eggs Undo",
                                                           "You have to select a product"], "blocked")])
    rows["W1"]["after"]["area"] = "inventory"
    facts = {f.id: f for f in extract(rows, goal)}
    assert facts["required-choice:inventory:due-date"].evidence_ids == ("W2", "W3", "W4")
    assert facts["route:1:inventory"].remedy == "Inventory"  # an unnamed control is named by the area it opened


def test_deterministic_facts_read_events_beyond_the_compiler_prompt_limit():
    # dev-09 GRO-A: the 24,000-character compiler limit cut off the later website events.
    from parity.journey_plan import MAX_SOURCE
    need = "A due date is required"
    filler = {f"W{i}": event(i, "overview", "click", "Stock overview", [], [], "changed")[1] for i in range(1, 400)}
    for e in filler.values():
        e["after"]["rows"] = ["Stock overview " * 6]
    late = dict([event(400, "purchase", "type", "", [], [need], "queried"),
                 event(401, "purchase", "click", "Never overdue", [need], [], "selected",
                       [dict(field="Never overdue", checked=True)]),
                 event(402, "purchase", "click", "OK", [], [], "confirmed")])
    rows = {**filler, **late}
    assert len(json.dumps(rows)) > MAX_SOURCE
    fake = SimpleNamespace(decide=lambda *a: json.dumps(dict(plan_json=json.dumps({"nodes": []}))), name="synthetic",
                           usage=lambda: dict(input_tokens=1, output_tokens=1))
    audit = compile_plan(fake, TASK.goal, "webguide", rows, "test")
    assert "W401" not in audit["source"] and [f["id"] for f in audit["facts"]] == ["required-choice:purchase:due-date"]
    assert load_plan(audit, audit["sha"], "test", "webguide", TASK.goal) == audit["facts"]
