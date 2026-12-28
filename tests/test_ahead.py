"""Taps planned together with a decision (journeys/ahead.py): each is matched to the screen it meets, and the plan ends
as soon as that screen is not what the model expected."""

import json
from dataclasses import replace

import pytest

from parity.journeys.ahead import MAX_PLANNED, Ahead, carry
from parity.models import Action, Observation, UiElement
from parity.policy import planning_schema, split_plan


def screen(*names, role="button", location="app/.Main", scroll=False, messages=()):
    out = []
    for i, name in enumerate(names):
        kind, label = name if isinstance(name, tuple) else (role, name)
        out.append(UiElement(i, kind, label, actions=("click", "type") if kind == "textbox" else ("click",)))
    return Observation("android", location, "", tuple(out), "", can_scroll=scroll, messages=messages)


def item(target, action="click", **extra):
    return dict(action=action, target=target, near="", text="", submit=False) | extra


FORM = screen(("textbox", "Name"), ("textbox", "Task rate"), "Save")


def planned(obs, *items):
    ahead = Ahead()
    ahead.load(list(items), obs)
    return ahead


def test_a_form_is_filled_and_saved_in_order():
    ahead = planned(FORM, item("Name", "type", text="Website refresh"), item("[1]", "type", text="90"), item("Save"))
    made = []
    while ahead:
        action, _ = ahead.next(FORM)
        made.append((action.type, action.element, action.text))
        ahead.after(FORM, action, FORM, True)
    assert made == [("type", 0, "Website refresh"), ("type", 1, "90"), ("click", 2, None)] and ahead.made == 3


def test_the_plan_ends_when_a_control_is_missing_or_not_unique():
    ahead = planned(FORM, item("Archive list"), item("Save"))
    action, _ = ahead.next(FORM)
    assert action is None and not ahead and "not on this screen" in ahead.take_note() and not ahead.note
    ahead = planned(FORM, item("Add"))
    action, _ = ahead.next(screen("Add", "Add"))
    assert action is None and not ahead and "several" in ahead.take_note()


def test_a_late_screen_is_read_once_more():
    ahead = planned(FORM, item("Expenses"))
    action, obs = ahead.next(FORM, lambda: screen("Clients", "Expenses"))
    assert action.element == 1 and obs.element(1).name == "Expenses"


def test_near_picks_the_control_of_the_named_record():
    rows = screen("Tin Roof", "More", "Copper Wire", "More", "Old Radio", "More")
    action, _ = planned(rows, item("More", near="Copper Wire")).next(rows)
    assert action.element == 3
    named = screen("More options for Tin Roof", "More options for Copper Wire")
    action, _ = planned(named, item("More options", near="Copper Wire")).next(named)
    assert action.element == 1
    # The record is not here: no other record's button may stand in for it.
    action, _ = planned(rows, item("More", near="Long Shadow")).next(rows)
    assert action is None


@pytest.mark.parametrize("name", ["Delete", "Remove from playlist", "Discard changes", "Archive"])
def test_a_deletion_that_the_model_has_not_seen_is_never_made_ahead(name):
    ahead = planned(FORM, item(name))
    action, _ = ahead.next(screen(name))
    assert action is None and "decide it on this screen" in ahead.take_note()


@pytest.mark.parametrize("ok,after", [(False, FORM), (True, replace(FORM, messages=("The name is required",)))])
def test_a_failed_step_or_a_shown_problem_ends_the_plan(ok, after):
    ahead = planned(FORM, item("Name", "type", text="A"), item("Save"))
    action, _ = ahead.next(FORM)
    ahead.after(FORM, action, after, ok)
    assert not ahead and ahead.dropped == 1


def test_a_field_further_down_is_brought_into_view_on_the_same_form_only():
    top = screen(("textbox", "Name"), "Save", scroll=True)
    below = screen(("textbox", "Public notes"), "Save", scroll=True)
    swiped = []

    def swipe(obs, direction):
        swiped.append(direction)
        return {"down": below, "up": top}[direction]

    ahead = planned(top, item("Name", "type", text="A"), item("Public notes", "type", text="Router"), item("Name", "type", text="B"))
    first, _ = ahead.next(top, None, swipe)
    assert not swiped and not ahead.looked
    ahead.after(top, first, top, True)
    found, obs = ahead.next(top, None, swipe)
    assert (found.type, found.element, found.text, obs, ahead.looked) == ("type", 0, "Router", below, 1)
    ahead.after(below, found, below, True)
    back, obs = ahead.next(below, None, swipe)  # a field that came by before is looked for the other way
    assert back.text == "B" and obs is top and swiped == ["down", "up"]
    # After a tap that opened another screen nothing is searched for.
    ahead = planned(top, item("Save"), item("Paid"))
    tap, _ = ahead.next(top, None, swipe)
    other = screen("Overview", "History", location="app/.Detail", scroll=True)
    ahead.after(top, tap, other, True)
    assert ahead.next(other, None, swipe)[0] is None and len(swiped) == 2


def test_a_missing_field_is_looked_for_once_and_the_model_hears_what_came_by():
    pages = [screen(("textbox", "Name"), scroll=True), screen(("textbox", "Number"), scroll=True),
             screen(("textbox", "Public notes"), scroll=True)]
    at, swipes = [0], []

    def swipe(obs, direction):
        swipes.append(direction)
        at[0] = min(at[0] + 1, 2)
        return pages[at[0]]

    ahead = planned(pages[0], item("Description", "type", text="Router"))
    ahead.same_screen = True
    action, obs = ahead.next(pages[0], None, swipe)
    note = ahead.take_note()
    assert action is None and obs is pages[2] and len(swipes) == 3  # the third showed nothing new
    assert "Number, Public notes" in note and '"Description" is not on this form' in note
    ahead.load([item("Description", "type", text="Router")], obs)
    assert ahead.next(obs, None, swipe)[0] is None and len(swipes) == 3


TASK = screen(("textbox", "Client"), ("textbox", "Project"), ("textbox", "Description"), "Save")


def filled(obs, **values):
    return replace(obs, elements=tuple(replace(e, value=values.get(e.name, e.value)) for e in obs.elements))


def step(ahead, obs, after):
    action, _ = ahead.next(obs)
    if action:
        ahead.after(obs, action, after, True)
    return action


def test_a_form_the_model_has_not_seen_is_not_saved_by_the_plan():
    project = screen("Website refresh", "New Task", "Tasks")
    ahead = planned(project, item("New Task"), item("Description", "type", text="Homepage layout"), item("Save"))
    assert step(ahead, project, TASK) and step(ahead, TASK, filled(TASK, Description="Homepage layout"))
    assert step(ahead, filled(TASK, Description="Homepage layout"), project) is None
    assert 'Before "Save"' in ahead.take_note()


def test_the_next_form_of_the_kind_is_saved_only_with_the_same_links():
    project = screen("Website refresh", "New Task", "Tasks")
    linked = filled(TASK, Client="Harbor Dental", Project="Website refresh")
    plan = [item("New Task"), item("Description", "type", text="Contact form"), item("Save")]
    for opened, saved in ((linked, True), (TASK, False)):
        ahead = planned(filled(linked, Description="Homepage layout"))  # the model saw the first one
        ahead.after(linked, Action("click", "Save", element=3), project, True)
        ahead.load(plan, project)
        typed = filled(opened, Description="Contact form")
        assert step(ahead, project, opened) and step(ahead, opened, typed)
        assert bool(step(ahead, typed, project)) == saved


def test_back_continues_only_on_a_screen_the_model_has_seen():
    project, detail = screen("Website refresh", "New Task", "Tasks"), screen("Homepage layout", "Edit", "Start")
    for landed, goes_on in ((project, True), (screen("New Task", "Search", "All 1", "Logged 1"), False)):
        ahead = planned(project)
        ahead.load([item("", "back"), item("New Task")], detail)
        assert step(ahead, detail, landed).type == "back"
        assert bool(ahead) == goes_on and ("have not seen" in ahead.take_note()) != goes_on


def test_a_planned_back_is_skipped_when_the_tap_went_back_by_itself():
    # Wallabag closes an article once it is marked as read; the planned Back then left the app (2026-12-21).
    listed = screen("Search", "Archived", "Fixture A", "Fixture B")
    article = screen("Navigate up", "More options", "MARK AS READ", location="app/.Article")
    menu = screen("Navigate up", "More options", "MARK AS READ", "Share", location="app/.Article")
    left = screen("Search", "Archived", "Fixture B")
    plan = [item("MARK AS READ"), item("", "back"), item("Fixture B")]
    for landed, expected in ((left, ("click", "Fixture B")), (article, ("back", None)), (menu, ("back", None))):
        ahead = planned(listed, item("Fixture A"))
        ahead.load(plan, article)
        assert step(ahead, article, landed).type == "click"
        action, _ = ahead.next(landed)
        target = landed.element(action.element)
        assert (action.type, target and target.name) == expected


def test_a_number_means_the_control_the_model_saw():
    before = screen("Tin Roof", "Copper Wire")
    ahead = planned(before, item("[1]"))
    action, _ = ahead.next(screen("Header", "Tin Roof", "Copper Wire"))
    assert action.element == 2
    calendar = screen("14", "15", "16")
    assert planned(calendar, item("15")).next(calendar)[0].element == 1


def test_controls_without_a_label_are_told_apart_by_their_row():
    def rows(*songs):
        return screen(*[part for song in songs for part in (("checkbox", ""), song)])

    songs = rows("Copper Wire", "Tin Roof", "Dust Choir")
    ahead = planned(songs, item("[0]"), item("[4]"))
    first, _ = ahead.next(songs)
    ahead.after(songs, first, songs, True)
    second, _ = ahead.next(songs)
    assert (first.element, second.element) == (0, 4)
    # A song left the list, or the list was sorted anew: the model is asked rather than another song ticked.
    assert planned(songs, item("[2]")).next(rows("Copper Wire", "Dust Choir"))[0] is None
    assert planned(songs, item("[4]")).next(rows("Dust Choir", "Copper Wire", "Tin Roof"))[0] is None


def test_an_action_the_control_cannot_do_is_not_made():
    assert planned(FORM, item("Save", "type", text="x")).next(FORM)[0] is None


def test_what_is_not_well_formed_ends_the_list():
    ahead = planned(FORM, item("Save"), dict(action="done"), item("Save"))
    assert len(ahead.items) == 1
    assert len(planned(FORM, *[item("Save")] * 40).items) == MAX_PLANNED
    assert not planned(FORM, "Save") and not planned(FORM, item("", "press", text="NoSuchKey"))


def test_an_action_moves_with_its_control_or_is_decided_again():
    old = screen("Save", "Cancel", "Name")
    assert carry(Action("click", "x", element=0), old, screen("Loaded", "Save", "Cancel", "Name")).element == 1
    assert carry(Action("click", "x", element=0), old, screen("Cancel", "Name")) is None
    assert carry(Action("click", "x", element=0), old, screen("Save", "Save")) is None
    assert carry(Action("done", "x", reason="all there"), old, screen("Save", "Cancel", "Name", "New")) is None
    assert carry(Action("back", "x"), old, screen("Quite", "another", "screen")) is None
    assert carry(Action("scroll", "x", direction="down"), old, old) is None  # this screen does not scroll


def test_the_plan_is_split_from_the_decision():
    schema = planning_schema()
    assert schema["required"][-1] == "then"
    raw, plan = split_plan(json.dumps(dict(intent="a", action="click", then=[item("Save")])))
    assert json.loads(raw) == dict(intent="a", action="click") and plan == [item("Save")]
    assert split_plan("not json") == ("not json", [])
    assert split_plan(json.dumps(dict(action="click", then="Save")))[1] == []


def test_the_loop_makes_planned_steps_without_asking_and_records_each(monkeypatch):
    from types import SimpleNamespace

    from parity import journey_loop as loop
    from parity.models import COMPLETED

    monkeypatch.delenv("PARITY_FLIGHT", raising=False)
    monkeypatch.setattr(loop, "sample", lambda *args: [None])
    first, home = screen("Sign in"), screen("Stock overview", "Products")
    opened, form = screen("Stock overview", "New product"), screen(("textbox", "Name"), "Stock overview", "Save")
    shown = [first]
    after = {"Sign in": home, "Products": opened, "New product": form, "Save": home}
    made, asked = [], []

    def act(action, obs):
        name = obs.element(action.element).name
        made.append((name, action.text))
        if name == "Name":
            field = replace(form.elements[0], value=action.text)
            shown.append(replace(form, elements=(field, *form.elements[1:])))
        else:
            shown.append(after[name])

    def decide(ctx):
        asked.append(ctx.observation)
        policy.planned = [] if len(asked) == 1 else [item("New product"), item("Name", "type", text="Jam"), item("Save")]
        name = "Sign in" if len(asked) == 1 else "Products"
        return Action("click", name, next(e.id for e in ctx.observation.elements if e.name == name))

    policy = SimpleNamespace(next_action=decide, planned=[], usage=lambda: dict(input_tokens=len(asked), output_tokens=0))
    driver = SimpleNamespace(observe=lambda: shown[-1], act=act)
    ev = SimpleNamespace(task=SimpleNamespace(signed_in=["Stock overview"], sha="t"), events=[], plan=[], variant="adaptive",
                         to_dict=lambda _: dict(verified=("Save", None) in made))
    result = loop.run_v2(driver, policy, "Create Jam.", SimpleNamespace(max_repeats=3, max_steps=9), lambda _: None, None,
                         None, "", None, None, ev)
    assert result.status == COMPLETED and len(asked) == 2
    assert made == [("Sign in", None), ("Products", None), ("New product", None), ("Name", "Jam"), ("Save", None)]
    assert [s.source for s in result.steps] == ["llm", "llm", "llm_ahead", "llm_ahead", "llm_ahead"]
    assert [bool(e["ahead"]) for e in ev.events] == [False, False, True, True, True] and len(ev.events) == 5


def test_the_sign_in_ends_when_the_account_appears_while_the_model_decides(monkeypatch):
    from types import SimpleNamespace

    from parity import journey_loop as loop

    monkeypatch.delenv("PARITY_FLIGHT", raising=False)
    monkeypatch.setattr(loop, "sample", lambda *args: [None])
    busy, home, saved = screen("Loading"), screen("Stock overview", "Products"), screen("Products", "Jam")
    now, made, phases = [busy], [], []

    def decide(ctx):
        phases.append(bool(ctx.signin))
        if len(phases) == 1:
            now[0] = home  # the dashboard arrives while the model looks at the loading screen
        name = "Loading" if len(phases) == 1 else "Products"
        return Action("click", name, next(e.id for e in ctx.observation.elements if e.name == name))

    def act(action, obs):
        made.append(obs.element(action.element).name)
        now[0] = saved

    policy = SimpleNamespace(next_action=decide, planned=[item("Products")], usage=lambda: {})
    driver = SimpleNamespace(observe=lambda: now[0], peek=lambda: now[0], act=act)
    ev = SimpleNamespace(task=SimpleNamespace(signed_in=["Stock overview"], sha="t"), events=[], plan=[], variant="adaptive",
                         to_dict=lambda _: dict(verified=bool(made)))
    loop.run_v2(driver, policy, "Open the products.", SimpleNamespace(max_repeats=3, max_steps=9), lambda _: None, None,
                None, "Sign in as tester.", None, None, ev)
    assert made == ["Products"] and [e["phase"] for e in ev.events] == ["setup", "task"]
