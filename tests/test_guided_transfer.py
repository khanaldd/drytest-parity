"""Exercise the website-to-native route on controls absent from the pilot datasets."""
import base64
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from parity.drivers.android import AndroidDriver, NOIDLE_DEX
from parity.journeys.controller import Controller
from parity.journeys.evidence import transition
from parity.journeys.plan import compile_plan, load_plan, public_events
from parity.journeys.transfer import FormProgress, NativeReturns
from parity.models import Action, Observation, UiElement
from parity.report_memory import ReportGuide

GOAL = "Set the carrier to Cedar and the minimum parcel limit to 7."
SAVE = UiElement(44, "button", "Save")
CARRIER = UiElement(1, "textbox", "Carrier", actions=("type",))
LIMIT = UiElement(2, "textbox", "Minimum parcel limit", value="0", actions=("type",))
BACK = UiElement(7, "button", "Navigate back")


def screen(title, *elements, web=False, messages=()):
    return Observation("web" if web else "android", "", "", elements, title, messages=messages)


def web_actions():
    start = screen("Shipment list", UiElement(3, "link", "Configure dispatch"), web=True)
    empty = screen("Dispatch options", CARRIER, LIMIT, SAVE, web=True)
    partial = replace(empty, elements=(replace(CARRIER, value="Cedar"), LIMIT, SAVE))
    done = replace(partial, elements=(partial.elements[0], replace(LIMIT, value="7"), SAVE))
    saved = replace(start, messages=("Saved successfully!",))
    return [(start, Action("click", "open", element=3), empty),
            (empty, Action("type", "name", element=1, text="Cedar"), partial),
            (partial, Action("type", "limit", element=2, text="7"), done),
            (done, Action("click", "finish", element=44), saved)]


def sequence(changes=None, goal=GOAL):
    rows = [transition(i, goal, *change, "changed") for i, change in enumerate(changes or web_actions(), 1) if change]
    data = compile_plan(None, goal, "webguide", public_events(rows), "test")
    loaded = load_plan(json.loads(json.dumps(data)), data["sha"], "test", "webguide", goal)
    return [f for f in loaded if f["id"].startswith("sequence:")]


def step(controller, before, after, target, value=None):
    _, audit, action = controller.prepare(before, False, "", 1, 50, 90)
    assert action and action.element == target and audit["local_available"]
    if value is not None:
        assert action.text == value and not action.submit
    controller.observe(1, before, action, after, "", False, True)
    return controller.execution.last_check


def test_proof_rebinds_live_controls_and_keeps_commit_with_policy():
    facts = sequence()
    assert len(facts) == 1 and list(facts[0]["evidence_ids"]) == ["W1", "W2", "W3", "W4"]
    assert "Cedar" not in json.dumps(facts)
    home = screen("Shipment list", UiElement(27, "button", "Configure dispatch"))
    first, second = replace(CARRIER, id=9), replace(LIMIT, id=8, name="Min. parcel limit")
    form = screen("Dispatch options", SAVE, second, first)
    filled = replace(form, elements=(replace(first, value="Cedar"), SAVE, second))
    done = replace(filled, elements=(SAVE, filled.elements[0], replace(second, value="7")))
    controller = Controller(GOAL, facts)
    assert controller.prepare(home, True, "", 1, 50, 90)[2] is None
    assert Controller(GOAL).prepare(home, False, "", 1, 50, 90)[2] is None
    assert step(controller, home, form, 27) == "matched"
    assert step(controller, form, filled, 9, "Cedar") == "matched"
    assert step(controller, filled, done, 8, "7") == "matched"
    assert controller.prepare(done, False, "", 4, 50, 90)[2] is None


def test_requires_contiguous_readback_receipt_and_goal():
    changes = web_actions()
    before, act, after = changes[-1]
    for notice in [(), ("Not saved",), ("Saved", "Error")]:
        assert not sequence(changes[:-1] + [(before, act, replace(after, messages=notice))])
    assert not sequence(changes[:2] + [None] + changes[2:])
    assert not sequence(changes[:-1] + [(changes[1][2], act, after)])
    assert not sequence(goal="Set the carrier to Cedar and minimum parcel limit to 74.")
    assert not sequence(goal="Set the carrier to Cedarwood and minimum parcel limit to 7.")


@pytest.mark.parametrize("fields", [
    (CARRIER, LIMIT, replace(CARRIER, id=8)),
    (CARRIER, replace(LIMIT, value="9")),
    (replace(CARRIER, invalid=True), LIMIT),
    (CARRIER, LIMIT, UiElement(58, "textbox", "Password", actions=("type",))),
    (replace(CARRIER, autocomplete=True), LIMIT),
    (replace(CARRIER, enabled=False), LIMIT),
])
def test_no_unverified_edit(fields):
    progress = FormProgress(GOAL, sequence())
    assert not progress.resolve(screen("Dispatch options", SAVE, *fields))


def test_failed_readback_abandons_the_whole_draft():
    c = Controller(GOAL, sequence())
    before = screen("Dispatch options", CARRIER, LIMIT, SAVE)
    wrong = screen("Dispatch options", replace(CARRIER, value="Other"), LIMIT, SAVE)
    assert not c.prepare(replace(before, text="Other options"), False, "", 1, 50, 90)[2]
    assert step(c, before, wrong, 1) == "unconfirmed"
    assert not c.execution.forms.resolve(before)


def test_numeric_subform_skips_scrolling_and_requires_modal_readback():
    c = Controller(GOAL, sequence())
    section = UiElement(8, "clickable", "Limits Min. parcel limit, Max. distance")
    outer = screen("Dispatch options", replace(CARRIER, value="Cedar"), section, SAVE)
    row = UiElement(9, "clickable", "Min. parcel limit 0")
    child = screen("Limits", BACK, row, SAVE)
    modal = screen("Input", LIMIT, SAVE)
    entered = screen("Input", replace(LIMIT, value="7"), SAVE)
    updated = screen("Limits", BACK, replace(row, name="Min. parcel limit 7"), SAVE)
    assert step(c, outer, child, 8) == "matched"
    assert step(c, child, modal, 9) == "matched"
    assert step(c, modal, entered, 2, "7") == "matched"
    assert step(c, entered, updated, 44) == "matched"
    assert not c.prepare(updated, False, "", 5, 50, 90)[2]


def test_safe_return_requires_a_new_receipt_matching_controls_and_no_pending_advice():
    returns = NativeReturns("Update each ticket")
    empty = screen("Ticket editor", SAVE)
    receipt = screen("Ticket saved successfully!", BACK, UiElement(1, "button", "Preview"),
                     UiElement(2, "button", "Export copy"))
    listing = screen("Ticket list")
    edit, back = Action("click", "", element=44), Action("click", "", element=7)
    fact = {"id": "editor"}
    returns.observe(empty, edit, receipt, fact, "one", True)
    assert not returns.resolve(receipt, {})
    returns.observe(receipt, back, listing, None, None, True)
    returns.observe(empty, edit, receipt, fact, "two", True)
    assert returns.resolve(receipt, {})[1] == BACK
    assert not returns.resolve(receipt, {"candidates": ["another step"]})
    assert not returns.resolve(replace(receipt, text="Still editing"), {})
    assert not returns.resolve(replace(receipt, elements=(*receipt.elements, CARRIER)), {})
    assert not returns.resolve(replace(receipt, elements=(*receipt.elements, UiElement(6, "button", "Cancel"))), {})
    returns.observe(receipt, back, screen("Other list"), None, None, True)
    returns.observe(empty, edit, receipt, fact, "three", True)
    assert not returns.resolve(receipt, {})


def test_long_report_guidance_stops_on_readback_failure_and_ambiguous_bindings():
    form = [("Carrier", "Cedar"), ("Minimum parcel limit", "7")]
    empty = screen("Details", CARRIER, replace(LIMIT, value=""), SAVE)
    assert not ReportGuide([], [form, form]).propose(empty)
    assert not ReportGuide([], [form]).propose(screen("Details", CARRIER, SAVE))
    assert not ReportGuide([], [form]).propose(screen("Details", CARRIER, LIMIT, SAVE))
    guide = ReportGuide([], [form])
    first = guide.propose(empty)
    assert first.element == CARRIER.id and not first.submit
    partial = replace(empty, elements=(replace(CARRIER, value="Cedar"), *empty.elements[1:]))
    assert guide.readback(empty, first, partial)
    second = guide.propose(partial)
    assert second.element == LIMIT.id and second.text == "7"
    assert not guide.readback(partial, second, partial)
    assert not guide.propose(empty)


def test_combined_reader_rejects_foreign_incomplete_and_unsettled_frames():
    def encode(value):
        return base64.b64encode(value.encode()).decode()

    xml = '<hierarchy><node package="org.demo" /></hierarchy>'
    tooltip = encode("[0,1][25,39]\tChoose option")
    frame = f"PARITY_XML {encode(xml)}\nPARITY_TIPS {tooltip}\nPARITY_DONE\n"
    assert b"--snapshot" in NOIDLE_DEX.read_bytes()
    adb = SimpleNamespace(shell=lambda *a, **kw: frame)
    driver = AndroidDriver(adb, "org.demo")
    driver._push_noidle = lambda: None
    driver.isolate(setup=False, combined=True)
    assert driver._snapshot() == (xml, {(0, 1, 25, 39): "Choose option"})
    frame = frame.replace(encode(xml), encode(xml.replace("org.demo", "other")))
    assert driver._snapshot() is None and driver._combined
    frame = "PARITY_RECHECK\n"
    assert driver._snapshot() is None and driver._combined
    frame = "PARITY_XML YQ==\n"
    assert driver._snapshot() is None and not driver._combined
    assert driver.combined_reads == 1 and driver.snapshot_fallbacks == 3


def revision():
    goal = "Change Alpine dispatch service level to Priority."
    name = UiElement(11, "textbox", "Name", "Alpine", actions=("type",))
    level = UiElement(12, "select", "Service level", "Economy", actions=("select",),
                      options=("Economy", "Priority"))
    before = screen("Edit dispatch", name, level, SAVE, web=True)
    after = replace(before, elements=(name, replace(level, value="Priority"), SAVE))
    result = screen("Dispatch list", web=True, messages=("Saved",))
    changes = [(before, Action("select", "", element=12, text="Priority"), after),
               (after, Action("click", "", element=44), result)]
    return goal, name, changes


def test_one_existing_field_requires_readback_bound_to_the_same_named_record():
    goal, name, changes = revision()
    plan = sequence(changes, goal)
    assert len(plan) == 1 and "Economy" not in json.dumps(plan)
    section = UiElement(23, "clickable", "Service level, Carrier")
    start = screen("Edit dispatch", name, section, SAVE)
    wrong = screen("Edit dispatch", replace(name, value="Aspen"), section, SAVE)
    assert not FormProgress(goal, plan).resolve(wrong)
    level = UiElement(33, "clickable", "Service level Economy")
    intermediate = screen("Service options", level, BACK, SAVE)
    options = screen("Options", UiElement(21, "clickable", "Economy"), UiElement(22, "clickable", "Priority"))
    result = screen("Service options", replace(level, name="Service level Priority"), BACK, SAVE)
    c = Controller(goal, plan)
    assert step(c, start, intermediate, 23) == "matched"
    assert step(c, intermediate, options, 33) == "matched"
    assert step(c, options, result, 22) == "matched"
    _, audit, action = c.prepare(result, False, "", 4, 50, 90)
    assert audit["reason"] == "review_draft" and audit["hint_available"] and action is None
    stale = screen("Service options", replace(level, name="Service level Standard"), BACK, SAVE)
    c = Controller(goal, plan)
    assert step(c, start, stale, 23) == "unconfirmed"
    assert not c.prepare(stale, False, "", 2, 50, 90)[2]


def test_change_cannot_cross_records_or_treat_an_unsaved_navigation_as_proof():
    goal, name, changes = revision()
    before, edit, after = changes[0]
    other = replace(after, elements=(replace(name, value="Aspen"), *after.elements[1:]))
    assert not sequence([(before, edit, other), changes[1]], goal + " Also check Aspen.")
    assert not sequence([changes[0], (after, Action("click", "", element=44),
                                     replace(after, messages=("Save failed",)))], goal)
    assert not sequence(changes, "Change a dispatch service level to Priority.")


def transaction_case():
    goal = "Consume 2 Cups of Peas from Pantry, then check what remains."
    fact = dict(id="submission:W9", operation="consume", evidence_ids=["W7", "W8", "W9"], strength="demonstrated",
                record="Peas", remedy="Amount", value="2", unit="Cup", location="Pantry", requirement="")
    product = UiElement(4, "textbox", "Product", "Peas", actions=("type",))
    amount = UiElement(5, "textbox", "Amount in Cups", "1", actions=("type",))
    current = UiElement(6, "clickable", "Location Basement")
    return Controller(goal, [fact]), product, amount, current


def test_fresh_defaults_survive_only_a_verified_picker_for_the_same_item_and_unit():
    c, product, amount, location = transaction_case()
    query = screen("Consume", replace(product, focused=True), replace(amount, value=""),
                   UiElement(11, "option", "Peas"))
    selected = screen("Consume", product, amount, location)
    c.query = "Peas"
    assert step(c, query, selected, 11) == "matched"
    options = screen("Locations | Where Peas has stock", UiElement(11, "clickable", "Pantry 5 Cups"))
    corrected = screen("Consume", product, amount, replace(location, name="Location Pantry"))
    assert step(c, selected, options, 6) == "matched"
    assert step(c, options, corrected, 11) == "matched"
    assert not c.execution.propose(c, screen("Consume", product, replace(amount, value="3"),
                                            corrected.elements[-1]), {})
    assert step(c, corrected, replace(corrected, elements=(product, replace(amount, value="2"),
                                                           corrected.elements[-1])), 5, "2") == "matched"
    fresh, *_ = transaction_case()
    assert fresh.prepare(selected, False, "", 1, 50, 90)[2] is None
    assert fresh.prepare(corrected, False, "", 1, 50, 90)[2] is None


def test_return_from_reset_form_needs_confirmed_success_and_observed_source_menu():
    c, product, amount, location = transaction_case()
    home = screen("Home", UiElement(16, "button", "Stock overview"), UiElement(17, "button", "Consume"),
                  UiElement(18, "button", "Transfer"))
    back = UiElement(2, "button", "Back")
    fresh = screen("Consume", back, replace(product, value=""), replace(amount, value=""))
    filled = screen("Consume", back, product, replace(amount, value="2"), location, SAVE)
    save = Action("click", "", element=44)
    c.done.add("consume")
    c.execution.observe(home, Action("click", "", element=17), fresh, "changed", True, "")
    c.execution.observe(filled, save, fresh, "changed", True, "")
    assert not c.prepare(fresh, False, "", 1, 50, 90)[2]
    c.execution.observe(filled, save, fresh, "confirmed", True, "")
    assert not c.prepare(filled, False, "", 1, 50, 90)[2]
    assert step(c, fresh, home, 2) == "matched"


def test_long_journey_local_decisions_and_report_totals(monkeypatch):
    from pathlib import Path

    from helpers import FakeDriver
    from parity.config import Limits
    from parity.loop import run_steps
    from parity.models import COMPLETED
    from parity.report_memory import HEADING
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from run_long_journeys import results_md, row_of

    class Phone(FakeDriver):
        platform = "android"
        fields = (CARRIER, replace(LIMIT, value=""), SAVE)

        def observe(self):
            return replace(screen("Details", *self.fields), location="test.app/Main")

        def act(self, action, obs):
            assert action.type == "type"
            self.fields = tuple(replace(e, value=action.text) if e.id == action.element else e for e in self.fields)

    class Policy:
        name = "llm"

        def next_action(self, ctx):
            assert ctx.step_index == 2
            return Action("done", "finished", reason="checked")

    stats = {}
    guide = ReportGuide([HEADING, "1. Set options"], [[("Carrier", "Cedar"), ("Minimum parcel limit", "7")]])
    result = run_steps(driver=Phone(), policy=Policy(), goal="bug report", hints=guide.lines,
                       report_route=guide, limits=Limits(max_steps=3, max_stall=2, decision_retries=0),
                       log=lambda _: None, free_values=True, stats=stats)
    assert result.status == COMPLETED
    assert [s.source for s in result.steps] == ["website_memory", "website_memory", "llm"]
    assert stats["local_used"] == stats["local_matched"] == stats["local_available"] == 2
    assert stats["guided"] == 1 and stats["hints_available"] == 3
    row = row_of("sample", {"protocol": "report", "guide_delivery": dict(stats, steps=3, model_decisions=1)})
    assert "| Total |  | 2 / 6 | 4 / 4 | 4 | 2 | 6 |" in results_md([row, row], "test")


def test_long_journey_pending_proposal_or_changed_sibling_stops_the_chain():
    guide = ReportGuide([], [[("Carrier", "Cedar"), ("Minimum parcel limit", "7")]])
    empty = screen("Details", CARRIER, replace(LIMIT, value=""), SAVE)
    first = guide.propose(empty)
    assert first and not guide.propose(empty)
    different = screen("Details", replace(CARRIER, value="Cedar"), replace(LIMIT, value="1"), SAVE)
    assert not guide.readback(empty, first, different)
    assert not guide.propose(empty)


def count_trace(goal, product="Chalk"):
    unit = UiElement(3, "select", "Quantity unit", "Box", actions=("select",))
    amount = UiElement(4, "textbox", "New stock amount", "5", actions=("type",))
    item = UiElement(6, "option", product)
    choose = replace(screen("Inventory", item, web=True), headings=("Inventory",))
    form = replace(screen("Inventory", amount, unit, SAVE, web=True), headings=("Inventory", product))
    entered = replace(form, elements=(replace(amount, value="0"), unit, SAVE))
    receipt = replace(form, messages=(f"Stock amount of {product} is now 0 Box Undo",))
    rows = [transition(1, goal, choose, Action("click", "", element=6), form, "selected"),
            transition(2, goal, form, Action("type", "", element=4, text="0"), entered, "changed"),
            transition(3, goal, entered, Action("click", "", element=44), receipt, "blocked")]
    return public_events(rows)


def test_absence_as_zero_needs_website_entry_same_record_receipt_and_explicit_goal():
    from parity.journeys.bindings import submissions
    goal = "There is no Chalk left. Check the box count."
    proof = count_trace(goal)
    typed = list(submissions(list(proof.items()), goal))
    assert len(typed) == 1 and typed[0]["value"] == "0" and typed[0]["record"] == "Chalk"
    other = "Count each box of Chalk. There is no Paper left."
    assert not list(submissions(list(proof.items()), other))
    assert not count_trace(other)["W2"]["action"]["input"]
    assert not list(submissions([("W1", proof["W1"]), ("W3", proof["W3"])], goal))
    proof["W3"]["after"]["messages"] = []
    assert not list(submissions(list(proof.items()), goal))


def test_unmatched_receipt_prevents_advancing_to_the_bulk_operation():
    from parity.journeys.bindings import counts_done, submissions
    goal = "There is no Chalk left. Check the box count."
    plan = list(submissions(list(count_trace(goal).items()), goal))
    stock = screen("Stock overview", UiElement(5, "clickable", "Chalk 0 Boxes"))
    assert counts_done(plan, stock)
    plan.append(dict(id="multiple-records", operation="inventory", evidence_ids=["W3", "W8"]))
    assert not counts_done(plan, stock)
    assert not counts_done(plan, replace(stock, elements=(*stock.elements, UiElement(6, "clickable", "Paper 1 Box"))))


def test_demonstrated_bulk_navigation_needs_all_prior_count_receipts_bound():
    from parity.journeys.plan import extract

    goal = "There is no Chalk left. Check the box count and add missing products."
    proof = count_trace(goal)
    proof["W4"] = dict(context="shopping", action=dict(kind="click", target="Add missing products"),
                       outcome="changed", before=dict(area="shopping", rows=[]),
                       after=dict(area="shopping", rows=["Chalk"]))
    assert any(f.id == "list-shortcut" for f in extract(proof, goal))
    del proof["W2"]
    assert not any(f.id == "list-shortcut" for f in extract(proof, goal))
