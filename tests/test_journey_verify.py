"""Synthetic server fixtures. No inference from the old pilot's success flags."""
from dataclasses import replace
from pathlib import Path

import pytest

from parity.journey_verify import PROBES, load_task, replay

TASK = load_task(Path("tests/data/gui/config/pilot-grocy"), "g1-buy-and-use-stock")
IDS = dict(pantry_id="19", bag_id="7")
EMPTY = {key: dict(status=200, data=[]) for key in PROBES}


def state(amounts=(4,)):
    product = dict(id=27, name="Rice", location_id=19, qu_id_stock=7)
    log = [dict(product_id=27, transaction_type=op, amount=n, undone=0, location_id=19)
           for op, n in (("purchase", "6.0"), ("consume", -2))]
    stock = [dict(product_id=27, location_id=19, amount=n) for n in amounts]
    return {k: dict(status=200, data=v) for k, v in zip(PROBES, ([product], log, stock))}


def events(sample, groups=("Rice Stock amount: 4 Bags",), task=TASK):
    return [dict(step=i, seconds=i, tokens=i, signed_in=True, phase="setup" if i == 1 else "task",
                 task_sha=task.sha, groups=groups, state=sample, overview_entered=False) for i in (1, 2)]


@pytest.mark.parametrize("amounts,ok", [([4], True), ([3, 1], True), ([4, 1], False)])
def test_total(amounts, ok):
    s = state(amounts)
    assert replay(TASK, EMPTY, IDS, events(s), s)["verified"] is ok


@pytest.mark.parametrize("probe,key,value", [("products", "name", "Rices"), ("products", "qu_id_stock", 8),
                                             ("stock_entries", "location_id", 20), ("stock_log", "undone", 1),
                                             ("stock_log", "product_id", 12), ("stock_log", "amount", -6)])
def test_reject(probe, key, value):
    s = state()
    s[probe]["data"][0][key] = value
    assert not replay(TASK, EMPTY, IDS, events(s), s)["verified"]


def test_no_stale_or_cross_row():
    s = state()
    stream = events(s, ["Rice unavailable", "Oats 4 Bags"])
    stream.append(dict(events(None)[1], step=3, seconds=3))
    assert not replay(TASK, EMPTY, IDS, stream, s)["verified"]
    stream[-1]["state"] = s
    assert replay(TASK, EMPTY, IDS, stream, s)["verified"]
    assert not replay(TASK, EMPTY, IDS, stream, s, crash=True)["verified"]
    s["stock_log"]["data"].append(s["stock_log"]["data"][0])
    assert not replay(TASK, EMPTY, IDS, stream, s)["verified"]


def test_reopen():
    task = replace(TASK, reopen=True)
    stream = events(state(), task=task)
    assert not replay(task, EMPTY, IDS, stream, state())["verified"]
    stream.append(dict(stream[-1], step=3, overview_entered=True))
    assert replay(task, EMPTY, IDS, stream, state())["verified"]

def test_delayed_final_sample_bound_to_one_event(monkeypatch):
    from parity.journey_loop import sample
    from parity.journey_verify import JourneyWatch
    from types import SimpleNamespace
    reads = iter([None, state()])
    monkeypatch.setattr("parity.journey_loop.time.sleep", lambda _: None)
    watch = JourneyWatch(TASK, EMPTY, IDS, [])
    values = sample(SimpleNamespace(read_now=lambda: next(reads)), watch, ["Rice 4 Bags"], "confirmed", float("inf"))
    assert values[0] is None and len(values) == 2
    stream = events(values[-1])
    assert replay(TASK, EMPTY, IDS, stream, values[-1])["reached"][-1]["step"] == 2


def test_undo_and_replaced_object():
    s = state()
    s["stock_log"]["data"].append(dict(s["stock_log"]["data"][0], undone=1))
    assert replay(TASK, EMPTY, IDS, events(s), s)["verified"]
    old = state()
    old["products"]["data"][0]["id"] = 12
    stream = events(old)
    stream.append(dict(stream[-1], step=3, state=s))
    assert not replay(TASK, EMPTY, IDS, stream, s)["verified"]


def test_spec_journey_uses_preregistered_rules_and_row_scoped_inspection():
    # user-egg-count is checked by its pilot.toml rules on fresh samples plus one row naming product and amount.
    from parity.journey_verify import SpecTask, load_task, replay
    task = load_task(Path("tests/data/gui/config/pilot-grocy"), "user-egg-count")
    assert isinstance(task, SpecTask) and task.milestone_ids == ("configured", "counted", "inspected")
    ok = lambda rows: {"status": 200, "data": rows}
    empty = dict(products=ok([]), stock_entries=ok([]), stock_log=ok([]))
    ids = dict(fridge_id="2", pantry_id="1", egg_id="7", piece_id="3")
    product = dict(id=1, name="Eggs", location_id=2, qu_id_stock=7, min_stock_amount=6)
    configured = dict(empty, products=ok([product]))
    counted = dict(configured, stock_entries=ok([dict(id=1, product_id=1, amount=8, location_id=2)]),
                   stock_log=ok([dict(id=1, product_id=1, transaction_type="inventory-correction", amount=8, undone=0)]))
    def event(step, state, groups=(), signed=True, phase="task"):
        return dict(step=step, seconds=step, tokens=0, task_sha=task.sha, phase=phase, signed_in=signed,
                    state=state, groups=list(groups), view="Stock overview" if groups else "Inventory",
                    entered_view=bool(groups))
    events = [event(1, empty, phase="setup"), event(2, configured), event(3, None), event(4, counted),
              event(5, counted, ["Eggs 8 Pieces"])]
    result = replay(task, empty, ids, events, counted)
    assert result["verified"] and [m["id"] for m in result["reached"]] == ["configured", "counted", "inspected"]
    assert [m["step"] for m in result["reached"]] == [2, 4, 5]  # the failed read at step 3 advances nothing
    # A detail card or navigation item on Inventory once triggered a false success here.
    for wrong in (dict(events[-1], view="Inventory"), dict(events[-1], entered_view=False)):
        assert not replay(task, empty, ids, events[:4] + [wrong], counted)["verified"]
    scrolled = events[:4] + [dict(events[-1], groups=[]), dict(events[-1], step=6, entered_view=False)]
    assert replay(task, empty, ids, scrolled, counted)["verified"]
    mismatched = dict(counted, stock_entries=ok([dict(counted["stock_entries"]["data"][0], product_id=2)]))
    assert not replay(task, empty, ids, events, mismatched)["verified"]
    # A different product's row, or the amount on its own, is not the inspection.
    assert not replay(task, empty, ids, events[:4] + [event(5, counted, ["Rice 8 Bags"])], counted)["verified"]
    purchase = dict(counted, stock_log=ok([dict(id=1, product_id=1, transaction_type="purchase", amount=8, undone=0)]))
    assert not replay(task, empty, ids, events[:4] + [event(5, purchase, ["Eggs 8 Pieces"])], purchase)["verified"]


def test_inline_spec_sums_split_stock_and_rejects_the_list_filled_too_early():
    from parity.journey_verify import SpecTask, load_task, spec_checks
    task = load_task(Path("tests/data/gui/config/pilot-grocy"), "gro-a-inventory-review")
    assert isinstance(task, SpecTask) and task.milestone_ids == ("counted", "configured", "listed")
    ids = dict(pantry_id="3", fridge_id="2", chickpeas_id="1", pasta_id="2", rice_id="3", tahini_id="4", oil_id="5")
    ok = lambda rows: {"status": 200, "data": rows}
    products = [dict(id=i, name=n, location_id=3, min_stock_amount=m) for i, n, m in
                ((1, "Chickpeas", 4), (2, "Pasta", 3), (3, "Rice", 3), (4, "Tahini", 1), (5, "Olive oil", 1))]
    stock = [dict(product_id=1, amount=3, location_id=3), dict(product_id=1, amount=1, location_id=3),  # split rows
             dict(product_id=3, amount=2, location_id=3), dict(product_id=4, amount=1, location_id=3)]
    shopping = [dict(product_id=2, amount=3, done=0), dict(product_id=3, amount=1, done=0), dict(product_id=5, amount=1, done=0)]
    state = dict(products=ok(products), stock_entries=ok(stock), shopping_list=ok(shopping))
    assert spec_checks(task, state, ids)["success"]
    early = dict(state, shopping_list=ok([dict(r, amount=1) for r in shopping]))
    assert not spec_checks(task, early, ids)["success"]
    fridge = dict(state, stock_entries=ok(stock[:3] + [dict(product_id=4, amount=1, location_id=2)]))
    assert not spec_checks(task, fridge, ids)["counted"]  # the tahini counted in the pantry, not the fridge


def test_spec_fixture_identity_ignores_client_specific_variables():
    # dev-08: the website and the emulator see different server addresses; the fixture identity must not differ.
    from parity.journey_verify import load_task, spec_fixture
    task = load_task(Path("tests/data/gui/config/pilot-grocy"), "user-egg-count")
    empty = {k: {"status": 200, "data": []} for k in task.probes}
    base = dict(fridge_id=2, egg_id=7, piece_id=3, pantry_id=1)
    web = spec_fixture(task, empty, dict(base, server="http://127.0.0.1:9310"))
    app = spec_fixture(task, empty, dict(base, server="http://10.0.2.2:9310"))
    assert web == app and "server" not in web
    with pytest.raises(Exception):
        spec_fixture(task, empty, dict(server="x"))


def test_open_ended_verifier_still_requires_valid_state_and_respects_setup_cap():
    good = state()
    setup, last = events(good)
    stream = [setup] + [dict(last, step=i, seconds=20*i, state=None) for i in range(2, 155)]
    stream.append(dict(last, step=155, seconds=3100))
    assert replay(TASK, EMPTY, IDS, stream, good)["over_budget"]
    assert replay(TASK, EMPTY, IDS, stream, good, budget_policy="open_ended")["verified"]
    assert not replay(TASK, EMPTY, IDS, stream, good, budget_policy="open_ended", crash=True)["verified"]
    assert not replay(TASK, EMPTY, IDS, stream, state((3,)), budget_policy="open_ended")["verified"]
    too_slow = [dict(e, seconds=e["seconds"] + 901) for e in stream]
    assert not replay(TASK, EMPTY, IDS, too_slow, good, budget_policy="open_ended")["verified"]


def test_cookbook_reopen_from_dinner_needs_the_list_then_the_record_view_after_saving():
    # "Reopen it from Dinner" was never checked: the run stopped verified at the save (archived r1 website run).
    from parity.journey_verify import load_task, replay
    task = load_task(Path("tests/data/gui/config/pilot-cookbook"), "r1-lemon-rice")
    assert task.milestone_ids == ("in-dinner", "reopened", "complete")
    ok = lambda rows: {"status": 200, "data": rows}
    pasta = dict(name="Tomato Pasta", recipeCategory="Dinner", recipeYield=4, keywords="",
                 recipeIngredient=["400 g pasta", "1 can tomatoes"],
                 recipeInstructions=["Boil the pasta.", "Add the tomatoes."])
    rice = dict(name="Lemon Rice", recipeCategory="Dinner", recipeYield=2, keywords="",
                recipeIngredient=["1 cup rice", "1 lemon"], recipeInstructions=["Cook the rice and stir in the lemon."])
    def kept(recipe):  # as the probe stores it: list entries also under their own dotted names
        return dict(recipe, **{f"{k}.{i}": v for k in ("recipeIngredient", "recipeInstructions")
                               for i, v in enumerate(recipe[k])})
    pasta, rice = kept(pasta), kept(rice)
    before, done = dict(recipes=ok([pasta])), dict(recipes=ok([pasta, rice]))

    def event(step, state, view, entered=True, phase="task"):
        return dict(step=step, seconds=step, tokens=0, task_sha=task.sha, phase=phase, signed_in=True,
                    state=state, groups=[], view=view, entered_view=entered)

    setup = event(1, before, "", entered=False, phase="setup")
    saved = event(2, done, "Lemon Rice")  # the editor closes on the saved recipe: not a reopen
    assert not replay(task, before, {}, [setup, saved], done)["verified"]
    reopened = [setup, saved, event(3, done, "Dinner"), event(4, done, "Lemon Rice")]
    result = replay(task, before, {}, reopened, done)
    assert result["verified"] and [m["step"] for m in result["reached"]] == [2, 4, 4]
    # The record view without the Dinner list, or re-read without being entered again, is not a reopen.
    assert not replay(task, before, {}, [setup, saved, event(3, done, "All recipes"), event(4, done, "Lemon Rice")],
                      done)["verified"]
    assert not replay(task, before, {}, [setup, saved, event(3, done, "Dinner"),
                                         event(4, done, "Lemon Rice", entered=False)], done)["verified"]
    # The list shown before the recipe was saved in Dinner does not count.
    draft = dict(recipes=ok([pasta]))
    early = [setup, event(2, draft, "Dinner"), event(3, done, "Lemon Rice")]
    assert not replay(task, before, {}, early, done)["verified"]
    # A list whose title only contains another word ("Dinnerware") is not Dinner.
    assert not replay(task, before, {}, [setup, saved, event(3, done, "Dinnerware"), event(4, done, "Lemon Rice")],
                      done)["verified"]


def test_reopen_milestone_requires_state_checks_and_both_titles(tmp_path):
    from parity.errors import ConfigError
    from parity.journey_verify import load_task
    (tmp_path / "journeys.toml").write_text('[[journey]]\nid = "j"\nblank = true\ngoal = "g"\n', encoding="utf-8")
    for milestone in ('{ id = "r", reopen = { record = "A", via = "B" } }',
                      '{ id = "r", reopen = { record = "A" }, when = [{ probe = "p", count = 1 }] }',
                      '{ id = "r", reopen = { record = "", via = "B" }, when = [{ probe = "p", count = 1 }] }'):
        (tmp_path / "pilot-v2.toml").write_text(
            f'[j]\nchecker = "spec"\nmilestones = [{milestone}, {{ id = "f", final = true }}]\n'
            'success = [{ probe = "p", count = 1 }]\n', encoding="utf-8")
        with pytest.raises(ConfigError):
            load_task(tmp_path, "j")
