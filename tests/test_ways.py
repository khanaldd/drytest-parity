"""Known ways (ways.py): learned from a saved run with memory, performed without the model where the screen is the same."""
import dataclasses
import json

import pytest

from parity import ways
from parity.loop import Limits, run_steps
from parity.models import Action, Observation, UiElement
from parity.ways import DONE, Known, KnownWay, Way, choose, learn, screen_id, without_detours

GOAL = "BUG REPORT: the unit is lost. End the name of anything you create with the code {}."


def screen(title, *names, role="button"):
    elements = [UiElement(i, "textbox" if n.startswith("Field") else role, n,
                          actions=("type", "click") if n.startswith("Field") else ("click",)) for i, n in enumerate(names)]
    return Observation("android", "app/.Main", title, tuple(elements), "")


SCREENS = {"start": ("Get started",), "signin": ("Field user", "Field password", "Log in"), "home": ("Menu", "Settings"),
           "settings": ("Units", "Back"), "form": ("Field name", "Unit", "Save"), "units": ("Litre", "Gram"),
           "list": ("Milk {}", "Add")}
MOVES = {("start", "Get started"): "signin", ("signin", "Log in"): "home", ("home", "Settings"): "settings",
         ("settings", "Back"): "home", ("home", "Menu"): "form", ("form", "Unit"): "units", ("units", "Litre"): "form",
         ("form", "Save"): "list", ("list", "Add"): "form"}
WALK = [("click", "Get started"), ("type", "Field user", "tester"), ("type", "Field password", "<<password>>"),
        ("click", "Log in"), ("click", "Settings"), ("click", "Back"), ("click", "Menu"), ("type", "Field name", "Milk {}"),
        ("click", "Unit"), ("click", "Litre"), ("click", "Save")]


class App:
    platform = "android"
    said = ""

    def __init__(self, code, odd=None):
        self.at, self.code, self.odd, self.values, self.did = "start", code, odd or {}, {}, []

    def observe(self):
        names = [n.format(self.code) for n in SCREENS[self.at]] + self.odd.get(self.at, [])
        seen = screen(self.at, *names)
        return dataclasses.replace(seen, elements=tuple(
            dataclasses.replace(e, value=self.values.get((self.at, e.name), "")) for e in seen.elements))

    def act(self, action, observation):
        name = observation.element(action.element).name if action.element is not None else ""
        self.did.append((action.type, name, action.text))
        if action.type == "type":
            self.values[self.at, name] = action.text
        else:
            self.at = MOVES.get((self.at, name), self.at)

    def crash_report(self):
        return None


class Model:
    """The model: goes the walk's way, from the screen it is given."""
    name = "llm"
    hint = 0

    def __init__(self, code):
        self.code, self.asked, self.told = code, [], []

    def next_action(self, ctx):
        self.told.append(list(ctx.run_lines))
        here = ctx.observation.title
        self.asked.append(here)
        wanted = {"start": "Get started", "signin": "Log in", "home": "Menu", "units": "Litre", "form": "Save"}.get(here)
        if wanted is None:
            return Action("done", "finished", reason="the milk is listed")
        return Action("click", f"use {wanted}", element=next(e.id for e in ctx.observation.elements if e.name == wanted))


def saved_run(folder, code, level="full", shown="11", walk=WALK, version="app 1.0"):
    app, rows = App(code), []
    (folder / "steps").mkdir(parents=True)
    for number, (kind, name, *text) in enumerate(walk, 1):
        seen = app.observe()
        name, text = name.format(code), text[0].format(code) if text else None
        element = next(e for e in seen.elements if e.name == name)
        (folder / "steps" / f"step-{number:02d}-screen.txt").write_text(seen.render(), encoding="utf-8")
        app.act(Action(kind, "", element=element.id, text=text), seen)
        rows.append({"step": number, "intent": f"use {name}", "action": {"type": kind, "text": text}, "error": None,
                     "target": {"role": element.role, "name": name, "nth": 0}, "changed": True})
    (folder / "steps.jsonl").write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
    (folder / "memory-level.txt").write_text(level, encoding="utf-8")
    (folder / "goal.txt").write_text(GOAL.format(code), encoding="utf-8")
    (folder / "signin.txt").write_text("Sign in to http://10.0.2.2:9001 as tester", encoding="utf-8")
    (folder / "record.json").write_text(json.dumps({"versions": {"app": version, "version_code": "7", "bug_shown_at": shown}}),
                                        encoding="utf-8")
    return folder


def names(steps):
    return [step.name for step in steps]


def test_a_way_is_the_run_before_the_bug_without_what_it_only_looked_into(tmp_path):
    way, why = learn(saved_run(tmp_path / "r", "aaaa1111"))
    assert why == "" and way.address == "10.0.2.2:9001"
    assert names(way.steps) == ["Get started", "Field user", "Field password", "Log in", "Menu", "Field name", "Unit", "Litre"]
    assert way.start == 4 and way.steps[5].text == f"Milk {ways.CODE}"  # and the step that showed the bug is not in it


@pytest.mark.parametrize("change", [{"level": "none"}, {"level": ""}, {"version": ""}, {"shown": "", "walk": WALK[:6]}])
def test_nothing_is_learned_from_the_apk_alone_or_without_proof(tmp_path, change):
    assert learn(saved_run(tmp_path / "r", "aaaa1111", **change))[0] is None


def test_a_run_that_did_not_prove_its_bug_teaches_its_sign_in_and_no_more(tmp_path):
    way, why = learn(saved_run(tmp_path / "r", "aaaa1111", shown=""))
    assert why == "" and way.start == 4 and names(way.steps) == ["Get started", "Field user", "Field password", "Log in"]
    steps, note, whole = choose([way], "app 1.0 (7)", GOAL.format("bbbb2222"), "Sign in to http://10.0.2.2:9001 as tester")
    assert len(steps) == 4 and "sign-in" in note and not whole  # not even for the same report


def test_after_a_known_sign_in_the_model_is_not_told_that_the_report_is_nearly_done(tmp_path):
    """It would have said done, or only the last step, with nothing of the report done yet."""
    way = learn(saved_run(tmp_path / "r", "aaaa1111", shown=""))[0]
    for whole, told in ((False, []), (True, 1)):
        known = KnownWay(way.steps, "bbbb2222", whole=whole)
        known.over = DONE
        assert known.lines() == told if not whole else len(known.lines()) == told


def test_a_choice_in_a_sheet_that_is_then_closed_is_no_detour():
    """Komelia: menu, "Continuous", Close. Cut out as a detour, the way lost the one step the bug needs (2026-12-22)."""
    chosen = [Known("page", "sheet", "click", name="Menu"), Known("sheet", "sheet2", "click", name="Continuous"),
              Known("sheet2", "page", "click", name="Close sheet")]
    looked = [Known("page", "sheet", "click", name="Menu"), Known("sheet", "page", "click", name="Close sheet")]
    switched = [looked[0], Known("sheet", "sheet", "click", name="Continuous"),
                Known("sheet", "menu", "click", name="Close sheet"), Known("menu", "page", "back")]
    assert without_detours(chosen, {0, 1, 2}) == chosen
    assert without_detours(switched, {0, 1, 2, 3}) == switched
    assert without_detours(looked, {0, 1}) == []
    assert without_detours(looked, {0}) == looked  # something was stored on the way


def test_a_screen_is_the_same_with_another_value_hour_or_code_and_another_with_another_control():
    one = screen("t", "Milk aaaa1111", "1:30 PM", "Save").render()
    assert screen_id(one, "aaaa1111") == screen_id(screen("t", "Milk bbbb2222", "11:05 PM", "Save").render(), "bbbb2222")
    assert screen_id(one, "aaaa1111") != screen_id(screen("t", "Milk aaaa1111", "1:30 PM", "Save", "Scan").render(), "aaaa1111")
    assert screen_id(screen("t").render()) == ""


@pytest.mark.parametrize("one, other", [
    (["Tue, Dec 22, 2026", "11:30 PM"], ["Wed, Dec 23, 2026", "1:30 AM"]),
    (["TODAY, TUESDAY December 22", "Lunch December 22 at 11:30 PM – December 23 at 12:30 AM", "TOMORROW, WEDNESDAY December 23",
      "Lunch December 22 at 11:30 PM – December 23 at 12:30 AM"], ["TODAY, WEDNESDAY December 23", "Lunch 12:30 – 1:30 AM"]),
    (["Edited 3 minutes ago"], ["Edited just now"])])
def test_the_same_screen_on_another_day_is_the_same(one, other):
    """The memory lost its place three times in one run because the day had changed (etar-2197, 2026-12-23)."""
    assert screen_id(screen("t", "Save", *one).render()) == screen_id(screen("t", "Save", *other).render())


@pytest.mark.parametrize("one, other", [(["Milk", "Milk"], ["Milk"]), (["Sun"], ["Sat"]), (["May"], ["Mon"]),
                                        (["Lunch 1:30 PM"], ["Dinner 1:30 PM"]), (["5 items"], ["6 items"]),
                                        (["Milk 2.50"], ["Milk 3.75"]), (["Version 1.23.6"], ["Version 1.24.6"])])
def test_a_screen_that_differs_by_more_than_the_day_is_another(one, other):
    assert screen_id(screen("t", "Save", *one).render()) != screen_id(screen("t", "Save", *other).render())


def test_a_step_on_the_runs_own_record_is_done_whatever_the_hour_but_on_no_other_day():
    def step(name):
        return KnownWay([Known(here, "z", "click", "button", name)], "bbbb2222")

    seen = screen("list", "Lunch bbbb2222 12:30 – 1:30 AM", "Lunch 12:30 – 1:30 AM", "Add")
    here = screen_id(seen.render(), "bbbb2222")
    assert step(f"Lunch {ways.CODE} December 22 at 11:30 PM – December 23 at 12:30 AM").next_action(seen).element == 0
    assert step("Lunch December 22 at 11:30 PM – December 23 at 12:30 AM").next_action(seen) is None
    twice = screen("list", "Lunch bbbb2222 12:30 – 1:30 AM", "Lunch bbbb2222 2:30 – 3:30 AM", "Add")
    here = screen_id(twice.render(), "bbbb2222")
    assert step(f"Lunch {ways.CODE} December 22 at 11:30 PM").next_action(twice) is None  # which one, only the model can tell


def run(tmp_path, app, goal_code="bbbb2222", steps=None):
    if steps is None:
        steps = choose([learn(saved_run(tmp_path / "r", "aaaa1111"))[0]], "app 1.0 (7)", GOAL.format(goal_code), "")[0]
    known, model, stats = KnownWay(steps, goal_code), Model(goal_code), {}
    result = run_steps(driver=app, policy=model, goal="g", hints=[], limits=Limits(20, 6, 0), log=lambda _: None,
                       free_values=True, known=known, stats=stats)
    return result, known, model, stats


def test_the_memory_does_the_known_steps_and_the_model_the_reported_one(tmp_path):
    app = App("bbbb2222")
    result, known, model, stats = run(tmp_path, app)
    assert result.status == "completed" and known.over == DONE and stats["known_steps"] == 8
    assert model.asked[0] == "form" and [s.source for s in result.steps][:9] == ["known_way"] * 8 + ["llm"]
    assert ("type", "Field name", "Milk bbbb2222") in app.did and app.did[-1][1] == "Save"
    assert "What is left is yours" in model.told[0][0]


def test_a_screen_that_differs_goes_to_the_model_and_the_memory_goes_on_after_it(tmp_path, monkeypatch):
    monkeypatch.setattr(ways, "SETTLE_S", 0.0)
    result, known, model, stats = run(tmp_path, App("bbbb2222", odd={"home": ["News"]}))
    assert model.asked[:2] == ["home", "form"] and stats["known_surprises"] == 1 and known.over == DONE
    assert "did these steps next" in model.told[0][0] and "Menu" in model.told[0][1]
    assert result.status == "completed" and stats["known_steps"] == 7


def test_the_memory_stops_when_the_model_did_something_else_that_matters():
    steps = [Known("x", "y", "click", "button", "Save")]
    known, seen = KnownWay(steps), screen("form", "Field name", "Save")
    known.model_did(seen, Action("type", "", element=0, text="other"), {"role": "textbox", "name": "Field name", "nth": 0},
                    seen, True, False)
    assert known.over and known.next_action(seen) is None


def test_no_step_is_done_before_one_that_is_missing_nor_one_that_names_a_day():
    form = screen("form", "Field name", "Save", "December 24, 2026")
    here = screen_id(form.render())
    late = [Known("other", here, "click", "button", "Open"), Known(here, "z", "click", "button", "Save")]
    assert KnownWay(late).next_action(form) is None
    sent_away = [Known("other", here, "click", "button", "Dismiss", matters=False), late[1]]
    assert KnownWay(sent_away).next_action(form).element == 1
    assert KnownWay([Known(here, "z", "click", "button", "December 24, 2026")]).next_action(form) is None


def test_another_report_on_the_same_app_takes_only_the_sign_in_with_its_own_address():
    steps = (Known("a", "b", "type", "textbox", "Server", text="http://10.0.2.2:9001"),
             Known("b", "c", "type", "textbox", "Key", text="<<token>>"), Known("c", "d", "click", "button", "Save"))
    way = Way("app 1.0 (7)", "one report", steps, 2, "10.0.2.2:9001", "run3")
    got, note, whole = choose([way], "app 1.0 (7)", "another report", "Sign in to http://10.0.2.2:9002")
    assert [s.text for s in got] == ["http://10.0.2.2:9002", "<<token>>"] and "sign-in" in note and not whole
    assert len(choose([way], "app 1.1 (8)", "another report", "Sign in to http://10.0.2.2:9002")[0]) == 2
    assert choose([way], "other 1.0 (7)", "another report", "Sign in to http://10.0.2.2:9002")[0] == []
    assert choose([way], "", "another report", "Sign in to http://10.0.2.2:9002")[0] == []
    same = dataclasses.replace(way, report=ways.report_id("one report"))
    steps, _, whole = choose([same], "app 1.0 (7)", "one report", "")
    assert len(steps) == 3 and whole  # the whole way, only on the same version
    assert len(choose([same], "app 1.1 (8)", "one report", "Sign in to http://10.0.2.2:9002")[0]) == 2


def test_a_sign_in_in_the_middle_of_another_reports_task_is_not_taken_over():
    """Trackhop: the file list came first, then the second service's password. Its first steps are that report's task."""
    task = (Known("a", "b", "click", "button", "New sync"), Known("b", "c", "type", "textbox", "Name", text="Road trip"),
            Known("c", "d", "type", "textbox", "Password", text="<<password>>"), Known("d", "e", "click", "button", "Save"))
    opened = (Known("a", "b", "click", "button", "Accounts"), Known("b", "c", "type", "textbox", "Password", text="<<password>>"),
              Known("c", "d", "click", "button", "Go"), Known("d", "e", "click", "button", "More"))
    other = Way("app 1.0 (7)", "", task, 3, "", "run3")
    assert choose([other], "app 1.0 (7)", "another report", "Sign in as tester")[0] == []
    better = Way("app 1.0 (7)", "", opened + opened, 4, "", "run4")
    assert names(choose([other, better], "app 1.0 (7)", "another report", "Sign in as tester")[0]) == names(opened)


def test_ways_are_kept_and_read_back(tmp_path):
    way = learn(saved_run(tmp_path / "r", "aaaa1111"))[0]
    ways.save(tmp_path / "w.json", [way])
    assert ways.load(tmp_path / "w.json") == [way]
