"""Reproduce the cross-app escape, lost modal and draft/receipt differences without a device."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from parity.drivers.android import AndroidDriver
from parity.errors import EnvError
from parity.journey_verify import apk_isolated
from parity.journeys.bindings import submissions
from parity.journeys.controller import Controller, screen
from parity.journeys.evidence import public_value, transition
from parity.journeys.execution import site_tag
from parity.models import Action, UiElement, Observation


APP = "org.example.app"
WHERE = APP + "/.Main"
HOME = Observation("android", WHERE, APP, (UiElement(0, "button", "Open", bounds=(1, 2, 30, 40)),), "Home")


@pytest.mark.parametrize("external", ["", "org.example.app.fake/.Main", "com.android.chrome/.Main",
                                      "com.google.android.permissioncontroller/.Grant"])
def test_isolated_driver_blocks_changed_package_without_sending_input(external):
    sent = []
    driver = AndroidDriver(SimpleNamespace(shell=sent.append), APP)
    driver.isolate(setup=False)
    driver._location = lambda: external
    with pytest.raises(EnvError, match="isolation"):
        driver.act(Action("click", "Open", element=0), HOME)
    driver._location = lambda: WHERE
    with pytest.raises(EnvError, match="isolation"):
        driver.act(Action("click", "Open", element=0), HOME)
    assert not sent


def test_permission_exception_only_for_setup_and_no_transfer_after_focus():
    sent = []
    driver = AndroidDriver(SimpleNamespace(shell=sent.append), APP, sleep=lambda _: None)
    permission = "com.android.permissioncontroller/.Grant"
    driver.isolate(setup=True)
    driver._location = lambda: permission
    driver.act(Action("click", "Grant", element=0), replace(HOME, location=permission))
    # A wait or a Back there is no escape either: a wait ended a run after 22 good steps (trackhop-96, 2026-12-23).
    driver.act(Action("wait", "Wait"), replace(HOME, location=permission))
    driver.act(Action("back", "Close the question"), replace(HOME, location=permission))
    with pytest.raises(EnvError, match="isolation"):
        driver.act(Action("type", "Fill", element=0, text="value"), replace(HOME, location=permission))
    sent[:] = [s for s in sent if s.startswith("input tap ")]
    driver = AndroidDriver(SimpleNamespace(shell=sent.append), APP, sleep=lambda _: None)
    driver.isolate(setup=False)
    owners = iter([WHERE, "com.android.chrome/.Main"])
    driver._location = lambda: next(owners)
    with pytest.raises(EnvError, match="isolation"):
        driver.act(Action("type", "Fill", element=0, text="value"), HOME)
    assert len(sent) == 2 and all(s.startswith("input tap ") for s in sent)


@pytest.mark.parametrize("loading,expected", [(False, 1), (True, 2)])
def test_fast_path_only_for_idle_app_screen(monkeypatch, loading, expected):
    driver = AndroidDriver(None, APP, sleep=lambda _: None)
    driver.isolate(setup=False)
    driver._location = lambda: WHERE
    dumps = []
    driver._dump = lambda: dumps.append(1) or "<hierarchy/>"
    monkeypatch.setattr("parity.drivers.android.parse_hierarchy",
                        lambda *_: replace(HOME, text="Loading" if loading else "Ready"))
    driver.observe()
    assert len(dumps) == expected


def test_recheck_legacy_steps_and_require_post_action_evidence_for_new_runs():
    versions = dict(app=APP + " 1.2", pilot_condition="goal")
    record = dict(versions=versions, steps=[dict(location=WHERE)])
    event = dict(phase="task")
    assert apk_isolated(record, [event])
    record["steps"][0]["location"] = "com.android.chrome/.Main"
    assert not apk_isolated(record, [event])
    record["steps"][0]["location"] = WHERE
    versions["apk_isolation"] = "1"
    assert not apk_isolated(record, [event])
    assert not apk_isolated(record, [dict(event, package_after="com.android.chrome")])
    assert apk_isolated(record, [dict(event, package_after=APP)])


def draft():
    product = UiElement(1, "textbox", "Product", actions=("type",), value="Rice")
    amount = replace(product, id=2, name="Amount in Bags", value="6")
    field = UiElement(3, "button", "Due date None selected")
    return replace(HOME, text="Purchase", elements=(product, amount, field))


def modal(checked=False):
    return replace(HOME, text="Due date", elements=(UiElement(0, "clickable", "Never overdue"),
                   UiElement(1, "checkbox", "checkbox never expires", checked=checked),
                   UiElement(2, "button", "Save")))


DATE = dict(id="required-choice:purchase:due-date", operation="purchase", remedy="Never overdue",
            requirement="A due date is required", strength="explicit", evidence_ids=["W1", "W2", "W3"])


def local(c, obs):
    return c.prepare(obs, False, "", 0, 100, 1800)[2]


def move(c, before, after, element):
    a = local(c, before)
    assert a and a.element == element
    c.observe(1, before, a, after, "", False, True)


@pytest.mark.parametrize("correct", [True, False])
def test_expiry_is_a_scoped_draft_choice_with_readback(correct):
    c = Controller("Purchase six bags of Rice.", [DATE])
    assert not local(c, modal())
    move(c, draft(), modal(), 3)
    move(c, modal(), modal(True), 1)
    field = replace(draft().elements[-1], name="Due date Never overdue" if correct else "Due date Today")
    after = replace(draft(), elements=(*draft().elements[:-1], field))
    move(c, modal(True), after, 2)
    assert c.execution.last_check == ("matched" if correct else "unconfirmed")
    assert not local(c, after)


def test_expiry_abstains_on_ambiguous_or_changed_picker_and_conflicting_goal():
    for goal in ("Purchase six bags of Rice.", "Purchase six bags of Rice with a due date tomorrow."):
        c = Controller(goal, [DATE])
        move(c, draft(), modal(), 3)
        assert not local(c, replace(modal(), text="Other record"))
        assert not local(c, replace(modal(), elements=(*modal().elements, UiElement(7, "button", "Save"))))
        if "tomorrow" in goal:
            assert not local(c, modal())


def test_site_rules_are_explicit_and_use_only_the_hostname():
    goal = ("Tag every untagged bookmark by site: 'code' for github.com links, 'video' for youtube.com links, "
            "'misc' for all others. Mark the video ones for later.")
    assert site_tag(goal, "https://github.com/test") == "code"
    assert site_tag(goal, "https://example.org/github.com") == "misc"
    assert not site_tag(goal, "https://sub.github.com/")
    assert not site_tag(goal, "https://github.com@example.org/")
    assert not site_tag(goal.replace("youtube", "github"), "https://github.com/")
    assert not site_tag("Tag all items", "https://example.org/")


def test_units_can_use_the_goal_plural_without_accepting_other_private_values():
    assert public_value("Quantity unit stock", "Egg", "Count eight Eggs") == "Egg"
    assert not public_value("Name", "Egg", "Count eight Eggs")
    assert not public_value("Quantity unit", "Sack", "Count eight Eggs")


def test_converted_receipt_needs_exact_visible_equivalence_and_uses_original_draft():
    goal = "Buy one crate of Milk containing six cartons."
    ob = Observation("web", "", "Purchase", (UiElement(1, "button", "OK"),),
                     "Purchase | This equals 6 Cartons", headings=("Purchase",))
    a = transition(1, goal, ob, Action("click", "", element=1), ob, "changed")["action"]
    assert a["equivalent"] == "6 Cartons"
    form = dict(area="purchase", fields=[dict(field="Amount", value="1"), dict(field="Quantity unit", value="Crate")])
    rows = [("W1", dict(context="purchase", action=dict(kind="click", target="Milk"), outcome="selected", after=form)),
            ("W2", dict(context="purchase", action=dict(kind="type", target="Amount", input="1"), after=form)),
            ("W3", dict(context="purchase", action=a, before=form, after=dict(messages=["Added 6 Cartons of Milk to stock"])))]
    fact, = submissions(rows, goal)
    assert (fact["value"], fact["unit"]) == ("1", "Crate")
    for eq in ("", "5 Cartons", "6 Bags"):
        a["equivalent"] = eq
        assert not list(submissions(rows, goal))


def test_web_prompt_keeps_actions_and_alert_without_echoing_banner():
    alert = "Please select a product before continuing."
    links = tuple(UiElement(i, "link", word) for i, word in enumerate(("Home", "Edit", "Stock", "Usage")))
    ob = Observation("web", "", "", links, f"messages: {alert}\npage text: Home Edit Stock Usage {alert} Balance",
                     messages=(alert,))
    text = screen(ob)
    assert text.count(alert) == 1 and "Balance" in text
    assert "Click links" in text and all(f"[{e.id}]" in text and e.name in text for e in links)


@pytest.mark.parametrize("current,allowed", [("6", True), ("5", False)])
def test_count_only_replaces_an_unedited_value_proven_on_the_last_list(current, allowed):
    fact = dict(id="submission:W7", operation="inventory", strength="demonstrated",
                evidence_ids=["W4", "W6", "W7"], record="Rice", remedy="New stock amount",
                unit="Bag", value="4", location="")
    many = dict(id="multiple-records", operation="inventory", strength="demonstrated",
                evidence_ids=["W7", "W12"])
    c = Controller("Count 4 Rice bags.", [fact, many])
    listing = replace(HOME, text="Stock overview", elements=(UiElement(1, "clickable", "Rice 6 Bags"),))
    detail = replace(HOME, text="Rice | Product overview", elements=(UiElement(2, "button", "Inventory"),))
    form = replace(draft(), text="Inventory",
                   elements=(draft().elements[0], replace(draft().elements[1], value=current)))
    assert local(c, form) is None
    move(c, listing, detail, 1)
    move(c, detail, form, 2)
    entered = local(c, form)
    assert bool(entered) == allowed
    if entered:
        assert entered.type == "type" and entered.text == "4" and not entered.submit


def test_picker_must_match_the_same_web_submission():
    record = dict(id="submission:W8", operation="purchase", strength="demonstrated",
                  evidence_ids=["W6", "W7", "W8"], record="Rice", remedy="Amount",
                  unit="Bag", value="6", location="")
    c = Controller("Buy six bags of Rice.", [DATE, record])
    move(c, draft(), modal(), 3)
    assert not local(c, modal())


def test_a_screen_that_changed_by_itself_is_looked_at_again_and_does_not_end_the_run():
    """MoneyBuster's login page closed while the model was deciding: both tries of the run ended there (2026-12-22)."""
    from parity.errors import ActionError

    sent = []
    driver = AndroidDriver(SimpleNamespace(shell=sent.append), APP, sleep=lambda _: None)
    driver.isolate(setup=False)
    driver._location = lambda: APP + "/.Next"
    with pytest.raises(ActionError, match="another screen by itself"):
        driver.act(Action("click", "Open", element=0), HOME)
    driver.act(Action("wait", "Wait"), HOME)  # waiting sends nothing to the screen
    assert not sent
    driver._location = lambda: "com.android.chrome/.Main"
    with pytest.raises(EnvError, match="isolation"):
        driver.act(Action("wait", "Wait"), HOME)
