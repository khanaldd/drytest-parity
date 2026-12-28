"""Leaving a loop with the memory (a re-plan, then an app restart) and the trails of earlier runs (trail.py)."""

from __future__ import annotations

import json

from helpers import element
from parity.config import Limits
from parity.loop import run_steps
from parity.models import COMPLETED, STALLED, Action, Observation
from parity.runmemory import RunMemory
from parity.trail import Edge, TrailSession, Trails, loop_erased, part_key, resolve_control, resolve_text, slot, to_template


class MiniApp:
    """A small app on the 'android' platform. Each screen lists its buttons; tapping one goes to the screen the table
    names. `Save` on the form stores the product (only if a name was typed). `restart_app` returns to the start."""

    platform = "android"

    def __init__(self, add_leads_to: str = "form", preview: bool = False) -> None:
        self.preview = preview  # the form shows a button named after what was typed (a row with the run's tag)
        self.screen_name = "home"
        self.name = ""
        self.saved = False
        self.restarts = 0
        self.table = {
            ("home", "Menu"): "menu",
            ("home", "Products"): "products",
            ("menu", "Home"): "home",
            ("menu", "Settings"): "settings",
            ("settings", "Back"): "menu",
            ("products", "Add"): add_leads_to,
            ("products", "Home"): "home",
            ("form", "Save"): "saved",
            ("elsewhere", "Home"): "home",
        }
        self.buttons = {"home": ["Menu", "Products"], "menu": ["Home", "Settings"], "settings": ["Back"],
                        "products": ["Add", "Home"], "form": ["Save"], "saved": [], "elsewhere": ["Home"]}

    def open(self) -> None:
        return None

    def observe(self) -> Observation:
        elements = [element(i, "button", name) for i, name in enumerate(self.buttons[self.screen_name])]
        if self.screen_name == "form":
            elements.append(element(len(elements), "textbox", "Name", value=self.name))
            if self.preview and self.name:
                elements.append(element(len(elements), "button", f"Preview {self.name}"))
        return Observation(platform="android", location=f"app/.{self.screen_name.title()}Activity", title="",
                           elements=tuple(elements), text="", can_scroll=False)

    def act(self, action: Action, observation: Observation) -> None:
        target = observation.element(action.element)
        if action.type == "type" and target is not None and target.name == "Name":
            self.name = action.text or ""
        elif action.type == "click" and target is not None:
            if self.screen_name == "form" and target.name == "Save" and not self.name:
                return
            nxt = self.table.get((self.screen_name, target.name))
            if nxt:
                self.screen_name = nxt
                self.saved = self.saved or nxt == "saved"

    def restart_app(self) -> None:
        self.restarts += 1
        self.screen_name = "home"

    def crash_report(self) -> str | None:
        return None

    def close(self) -> None:
        return None


class Watch:
    """Stands for stopping.DataWatch: one part, done when the product is saved; the run ends then."""

    def __init__(self, app: MiniApp) -> None:
        self.app = app
        self.done = 0

    def after_step(self):
        if self.app.saved and self.done == 0:
            self.done = 1
            return {"products": 1}, "products +1 entry"
        return {}, None


class Chooser:
    """A policy that picks each step by button name from a script; a name that is not on the screen is skipped."""

    name = "chooser"

    def __init__(self, script, after_restart=None, app: MiniApp | None = None) -> None:
        self.script = list(script)
        self.after_restart = list(after_restart or [])
        self.app = app
        self.calls = 0
        self.feedbacks: list[str] = []

    def usage(self):
        return {}

    def next_action(self, ctx) -> Action:
        self.calls += 1
        self.feedbacks.append(ctx.feedback)
        queue = self.after_restart if (self.app is not None and self.app.restarts and self.after_restart) else self.script
        while queue:
            kind, name = queue.pop(0)
            if kind == "type":
                field = next(e for e in ctx.observation.elements if e.role == "textbox")
                return Action("type", f"type {name}", element=field.id, text=name)
            found = next((e for e in ctx.observation.elements if e.name == name), None)
            if found is not None:
                return Action("click", f"tap {name}", element=found.id)
        return Action("done", "finish", reason="done")


def run(app, policy, *, max_steps=60, max_stall=3, name="Widget", **kwargs):
    lines: list[str] = []
    limits = Limits(max_steps=max_steps, max_stall=max_stall, decision_retries=0, max_repeats=3)
    stats: dict[str, int] = {}
    result = run_steps(driver=app, policy=policy, goal=f"Add the product {name}", hints=[f"Part 1: type {name}"],
                       limits=limits, log=lines.append, stats=stats, **kwargs)
    return result, lines, stats


# ----- leaving a loop ---------------------------------------------------------------------------------------------


def test_a_looping_run_restarts_the_app_and_goes_on():
    app = MiniApp()
    policy = Chooser([("click", "Menu"), ("click", "Home")] * 30,
                     after_restart=[("click", "Products"), ("click", "Add"), ("type", "Widget"), ("click", "Save")],
                     app=app)
    result, lines, stats = run(app, policy, watch=Watch(app), run_memory=True)
    assert result.status == COMPLETED and app.saved
    assert app.restarts == 1 and stats["restarts"] == 1
    assert any("RESTARTED the app" in line for line in lines)
    assert any("The app was closed and started again" in feedback for feedback in policy.feedbacks)


def test_restart_allows_refilling_a_discarded_form():
    class ResetForm(MiniApp):
        def restart_app(self):
            super().restart_app()
            self.name = ""

    app = ResetForm()
    form = [("click", "Products"), ("click", "Add")]
    policy = Chooser(form + [("type", "Widget")] * 8,
                     after_restart=form + [("type", "Widget"), ("click", "Save")], app=app)
    result, _, stats = run(app, policy, watch=Watch(app), max_restarts=1)
    assert stats["restarts"] == 1 and app.saved and result.status == COMPLETED


def test_the_run_is_ended_when_the_restarts_are_used_up():
    app = MiniApp()
    policy = Chooser([("click", "Menu"), ("click", "Home")] * 60)
    result, lines, stats = run(app, policy, max_steps=80, run_memory=True)
    assert result.status != COMPLETED
    assert app.restarts == stats["restarts"] == 2  # MAX_RESTARTS


def test_no_restart_when_the_driver_cannot():
    app = MiniApp()
    app.restart_app = None  # type: ignore[assignment]
    policy = Chooser([("click", "Menu"), ("click", "Home")] * 60)
    result, _, stats = run(app, policy, max_steps=80)
    assert result.status != COMPLETED and stats["restarts"] == 0


def test_the_loop_warning_carries_the_memory_s_replan():
    app = MiniApp()
    policy = Chooser([("click", "Menu"), ("click", "Home")] * 30)
    run(app, policy, max_steps=40, replan=lambda: "START AGAIN FROM THE MEMORY: part 1 comes now.", run_memory=True)
    assert any("LOOP WARNING" in f and "START AGAIN FROM THE MEMORY: part 1 comes now." in f for f in policy.feedbacks)


# ----- trails -----------------------------------------------------------------------------------------------------


def edge(here, name, there, kind="click", text="", role="button", **flags):
    return Edge(here, (role, name, 0), there, here, there, kind=kind, text=text, **flags)


def typed(here, name, text, **flags):
    return edge(here, name, here, kind="type", text=text, role="textbox", **flags)


def names(way):
    return [(e.kind, e.control[1]) for e in way]


def test_loop_erasure_keeps_only_the_way_that_led_somewhere():
    walk = [edge("A", "b1", "B"), edge("B", "c1", "C"), edge("C", "c2", "B"), edge("B", "d1", "D")]
    assert [(e.here, e.control[1], e.there) for e in loop_erased(walk)] == [("A", "b1", "B"), ("B", "d1", "D")]
    back_to_start = [edge("A", "x", "B"), edge("B", "y", "A"), edge("A", "x", "B"), edge("B", "z", "C")]
    assert [(e.here, e.there) for e in loop_erased(back_to_start)] == [("A", "B"), ("B", "C")]
    assert loop_erased([]) == []


def test_a_typed_value_stays_in_the_way_after_a_visit_to_another_screen_and_back():
    walk = [edge("A", "form", "F"), typed("F", "Name", "Widget"), edge("F", "Location", "G"), edge("G", "Back", "F"),
            edge("F", "Unit", "H"), edge("H", "Kilo", "H2"), edge("H2", "Back", "F2"), edge("F2", "Save", "L")]
    assert names(loop_erased(walk)) == [("click", "form"), ("type", "Name"), ("click", "Unit"), ("click", "Kilo"),
                                         ("click", "Back"), ("click", "Save")]


def test_an_in_place_switch_is_kept_with_its_screen():
    walk = [edge("S", "HTTP", "S", role="radio"), typed("S", "Url", "x"), edge("S", "Login", "T")]
    assert names(loop_erased(walk)) == [("click", "HTTP"), ("type", "Url"), ("click", "Login")]
    twice = [typed("S", "Url", "x"), typed("S", "Url", "x"), edge("S", "Login", "T")]
    assert names(loop_erased(twice)) == [("type", "Url"), ("click", "Login")]  # the same step is kept once


def test_the_step_that_stored_the_part_is_never_cut_as_a_loop():
    # the saving step leads back to the screen the way began on: that is not a loop, the data has changed
    walk = [edge("List", "Add", "Form"), typed("Form", "Name", "Widget"), edge("Form", "Save", "List", stores=True)]
    assert names(loop_erased(walk)) == [("click", "Add"), ("type", "Name"), ("click", "Save")]
    without_flag = [edge("List", "Add", "Form"), typed("Form", "Name", "Widget"), edge("Form", "Save", "List")]
    assert names(loop_erased(without_flag)) == []  # a plain step back to where it began is a loop


def test_values_are_written_as_slots_and_filled_again_with_the_next_run_s_values():
    step = to_template(typed("F", "Name", "Test Product 1a2b"), ["tester", "Test Product 1a2b"])
    assert step.text == slot(1)
    row = to_template(edge("C", "test product 1a2b", "D", role="clickable"), ["tester", "Test Product 1a2b"])
    assert row.control[1] == slot(1)
    assert resolve_text(step, ["tester", "Test Product 9z9z"]) == "Test Product 9z9z"
    assert resolve_control(row, ["tester", "Test Product 9z9z"]) == ("clickable", "test product 9z9z", 0)
    assert resolve_text(step, ["tester"]) is None  # no value for the slot: the step is not performed
    literal = to_template(typed("F", "Amount", "2"), ["2"])  # too short to be a value
    assert literal.text == "2"
    marker = to_template(typed("F", "Valid API key", "<<token>>"), ["tester"])
    assert marker.text == "<<token>>"  # a hidden value is kept as the marker, never as the secret


def test_trails_are_saved_read_back_and_a_damaged_file_is_ignored(tmp_path):
    path = tmp_path / "trails" / "drive-before.json"
    trails = Trails(path)
    way = [edge("A", "go", "B"), typed("B", "Name", slot(0)), edge("B", "Save", "C", stores=True, after_form=True)]
    assert trails.learn("0:abcd1234", way) is True
    assert trails.learn("0:abcd1234", way) is False  # nothing new
    assert trails.learn("1:ffff0000", []) is False  # an empty way is no way
    trails.save()
    assert Trails(path).get("0:abcd1234") == way
    path.write_text("{not json", encoding="utf-8")
    damaged = Trails(path)
    assert damaged.get("0:abcd1234") == [] and "was not read" in damaged.problem
    path.write_text(json.dumps({"format": 99, "parts": {}}), encoding="utf-8")
    assert "format 99" in Trails(path).problem
    path.write_text(json.dumps({"format": 1, "parts": {}}), encoding="utf-8")
    assert "format 1" in Trails(path).problem  # the files of the first version are not read


def test_part_keys_follow_the_part_and_what_the_website_did():
    assert part_key(0, "Create  the product") == part_key(0, "create the product")
    assert part_key(0, "Create the product") != part_key(1, "Create the product")
    assert part_key(0, "Create the product") != part_key(0, "Buy the product")


def test_the_next_step_is_the_first_that_was_not_performed_and_did_not_fail():
    session = TrailSession(Trails(), ["0:k"])
    session.trails.parts["0:k"] = [typed("S", "Name", "x"), edge("S", "Next", "T"), edge("T", "Go", "U")]
    assert session.next_edge(0, "S")[0] == 0
    session.mark_performed(0, 0)
    assert session.next_edge(0, "S")[0] == 1
    session.mark_failed(0, 1)
    assert session.next_edge(0, "S") is None  # it did not hold in this run
    assert session.next_edge(0, "T")[0] == 2
    assert session.next_edge(0, "nowhere") is None


def test_the_saving_step_waits_until_every_step_before_it_was_performed_by_the_test():
    session = TrailSession(Trails(), ["0:k"])
    session.trails.parts["0:k"] = [typed("F", "Name", "x"), edge("F", "Save", "L", stores=True)]
    assert session.next_edge(0, "F")[0] == 0
    session.mark_failed(0, 0)  # the typing did not hold: the form would be saved half filled
    assert session.next_edge(0, "F") is None
    other = TrailSession(Trails(), ["0:k"])
    other.trails.parts["0:k"] = [typed("F", "Name", "x"), edge("F", "Save", "L", stores=True)]
    other.mark_performed(0, 0)
    assert other.next_edge(0, "F")[0] == 1


def test_route_mode_performs_only_the_taps_on_the_way_to_the_form():
    session = TrailSession(Trails(), ["0:k"], mode="route")
    session.trails.parts["0:k"] = [edge("A", "Menu", "B"), typed("B", "Name", "x", after_form=True),
                                   edge("B", "Back", "A2", after_form=True), edge("A2", "Save", "L", stores=True,
                                                                                 after_form=True)]
    assert session.next_edge(0, "A")[0] == 0
    assert session.next_edge(0, "B") is None  # the value is the agent's in this mode
    assert session.next_edge(0, "A2") is None  # and so is the saving step
    drive = TrailSession(session.trails, ["0:k"], mode="drive")
    assert drive.next_edge(0, "B")[0] == 1
    try:
        TrailSession(Trails(), ["0:k"], mode="walk")
    except ValueError:
        pass
    else:
        raise AssertionError("an unknown mode must be refused")


def test_a_longer_way_does_not_replace_a_shorter_one_that_still_held():
    session = TrailSession(Trails(), ["0:k"])
    short = [edge("A", "go", "B")]
    long = [edge("A", "x", "C"), edge("C", "y", "B"), edge("B", "go", "D")]
    session.learn(0, short)
    session.learn(0, long)
    assert session.trails.get("0:k") == short
    session.mark_failed(0, 0)  # the short one failed in this run
    session.learn(0, long)
    assert session.trails.get("0:k") == long


def test_checkpoint_gives_the_whole_way_with_slots_and_marks_the_step_that_stored_the_part():
    app = MiniApp()
    memory = RunMemory()
    steps = [Action("click", "", element=1), Action("click", "", element=0)]  # Products, Add
    for number, action in enumerate(steps, start=1):
        before = app.observe()
        app.act(action, before)
        memory.record(number, before, action, app.observe(), changed=True, failed=False)
    before = app.observe()  # the form: the agent types the part's value
    memory.record(3, before, Action("type", "", element=1, text="Widget"), before, changed=True, failed=False,
                  entered=True)
    app.name = "Widget"
    save = Action("click", "", element=0)
    memory.record(4, before, save, Observation(platform="android", location="app/.SavedActivity", title="",
                                               elements=(), text="", can_scroll=False), changed=True, failed=False)
    way = memory.checkpoint(4, ["Widget"])
    assert names(way) == [("click", "products"), ("click", "add"), ("type", "name"), ("click", "save")]
    assert [e.after_form for e in way] == [False, False, True, True]
    assert [e.stores for e in way] == [False, False, False, True]
    assert way[2].text == slot(0)  # the value is a slot, not the text
    assert memory.checkpoint(5) == []  # the next part starts a new walk


def test_the_step_that_stored_the_part_is_kept_even_when_the_screen_did_not_change():
    app = MiniApp()
    memory = RunMemory()
    before = app.observe()
    memory.record(1, before, Action("click", "", element=0), before, changed=False, failed=False)  # no visible effect
    way = memory.checkpoint(1)
    assert [(e.kind, e.stores) for e in way] == [("click", True)]


def drive_session(path, key, mode="drive"):
    return TrailSession(Trails(path), [key], mode=mode)


def learn_in_first_run(path, key, name="Widget", preview=False):
    first = MiniApp(preview=preview)
    policy = Chooser([("click", "Products"), ("click", "Add"), ("type", name), ("click", "Save")])
    result, _, stats = run(first, policy, watch=Watch(first), run_memory=True, trail=drive_session(path, key),
                           part_values=lambda part: [name], name=name)
    assert result.status == COMPLETED and policy.calls == 4 and stats["memory_steps"] == 0
    return Trails(path).get(key)


def test_a_way_learned_in_one_run_is_driven_by_the_test_in_the_next_without_the_llm(tmp_path):
    path = tmp_path / "drive-before.json"
    key = part_key(0, "Create the product")
    learned = learn_in_first_run(path, key)
    assert names(learned) == [("click", "products"), ("click", "add"), ("type", "name"), ("click", "save")]

    second = MiniApp()
    policy = Chooser([])  # the agent would finish at once if it were asked
    result, lines, stats = run(second, policy, watch=Watch(second), run_memory=True,
                               trail=drive_session(path, key), part_values=lambda part: ["Widget"])
    assert result.status == COMPLETED and second.saved and second.name == "Widget"
    assert [s.source for s in result.steps] == ["memory"] * 4
    assert policy.calls == 0 and stats["memory_steps"] == 4  # not one question to the LLM
    assert result.steps[2].action["type"] == "type" and result.steps[2].action["text"] == "Widget"


def test_the_next_run_types_its_own_value_not_the_one_the_way_was_learned_with(tmp_path):
    path = tmp_path / "drive-before.json"
    key = part_key(0, "Create the product")
    learn_in_first_run(path, key, name="Widget")

    second = MiniApp()
    policy = Chooser([])
    result, _, _ = run(second, policy, watch=Watch(second), run_memory=True, trail=drive_session(path, key),
                       part_values=lambda part: ["Gadget"], name="Gadget")
    assert second.name == "Gadget" and second.saved and policy.calls == 0


def test_route_mode_leaves_the_values_and_the_saving_step_to_the_agent(tmp_path):
    path = tmp_path / "trail-before.json"
    key = part_key(0, "Create the product")
    first = MiniApp()
    policy = Chooser([("click", "Products"), ("click", "Add"), ("type", "Widget"), ("click", "Save")])
    run(first, policy, watch=Watch(first), run_memory=True, trail=drive_session(path, key, "route"),
        part_values=lambda part: ["Widget"])
    assert len(Trails(path).get(key)) == 4  # the way is kept whole

    second = MiniApp()
    policy = Chooser([("type", "Widget"), ("click", "Save")])
    result, _, stats = run(second, policy, watch=Watch(second), run_memory=True,
                           trail=drive_session(path, key, "route"), part_values=lambda part: ["Widget"])
    assert result.status == COMPLETED and second.saved
    assert [s.source for s in result.steps] == ["memory", "memory", "llm", "llm"]
    assert policy.calls == 2 and stats["memory_steps"] == 2
    assert result.steps[0].intent.startswith("(from the trail of an earlier run)")


def test_a_step_with_no_value_in_this_run_is_left_to_the_agent_and_the_form_is_not_saved_by_the_test(tmp_path):
    path = tmp_path / "drive-before.json"
    key = part_key(0, "Create the product")
    learn_in_first_run(path, key)

    second = MiniApp()
    policy = Chooser([("type", "Widget"), ("click", "Save")])
    result, _, stats = run(second, policy, watch=Watch(second), run_memory=True, trail=drive_session(path, key),
                           part_values=lambda part: [])  # the memory has no value for the slot now
    assert result.status == COMPLETED and second.saved
    sources = [s.source for s in result.steps]
    assert sources == ["memory", "memory", "llm", "llm"]  # the typing and the saving were the agent's
    assert policy.calls == 2


def test_a_step_of_the_way_that_the_rules_refuse_is_given_up_and_the_agent_decides(tmp_path):
    path = tmp_path / "drive-before.json"
    key = part_key(0, "Create the product")
    # a way that types a text the goal and the memory do not give (the screen keys are computed, so it is made from
    # a real run and then changed)
    first = MiniApp()
    run(first, Chooser([("click", "Products"), ("click", "Add"), ("type", "Widget"), ("click", "Save")]),
        watch=Watch(first), run_memory=True, trail=drive_session(path, key), part_values=lambda part: ["Widget"])
    learned = Trails(path).get(key)
    tampered = [Edge(e.here, e.control, e.there, e.here_desc, e.there_desc, e.kind,
                     "Intruder" if e.kind == "type" else e.text, e.submit, e.after_form, e.stores) for e in learned]
    path.unlink()
    stale = Trails(path)
    stale.learn(key, tampered)
    stale.save()

    second = MiniApp()
    policy = Chooser([("type", "Widget"), ("click", "Save")])
    result, _, stats = run(second, policy, watch=Watch(second), run_memory=True, trail=drive_session(path, key),
                           part_values=lambda part: ["Widget"])
    assert second.name == "Widget" and second.saved and result.status == COMPLETED
    assert stats["trail_failed"] >= 1
    assert any(s.error and s.error.startswith("REFUSED") for s in result.steps)  # refused, not typed
    assert [s.source for s in result.steps][-2:] == ["llm", "llm"]


def test_a_way_that_leads_somewhere_else_is_given_up_and_the_agent_decides(tmp_path):
    path = tmp_path / "trail-before.json"
    key = part_key(0, "Create the product")
    learned = MiniApp()
    run(learned, Chooser([("click", "Products"), ("click", "Add"), ("type", "Widget"), ("click", "Save")]),
        watch=Watch(learned), run_memory=True, trail=drive_session(path, key, "route"),
        part_values=lambda part: ["Widget"])

    changed = MiniApp(add_leads_to="elsewhere")  # the app changed: Add no longer opens the form
    script = [("click", "Home"), ("click", "Products"), ("click", "Home")]
    result, lines, stats = run(changed, Chooser(script), watch=Watch(changed), run_memory=True,
                               trail=drive_session(path, key, "route"), part_values=lambda part: ["Widget"],
                               max_steps=12)
    assert stats["trail_failed"] >= 1  # the step that did not reach the learned screen was marked as not holding
    assert result.steps[0].source == "memory"


def test_a_stale_way_cannot_run_on_forever(tmp_path):
    from parity.trail import MAX_AUTOPILOT_STREAK

    assert MAX_AUTOPILOT_STREAK >= 20  # long enough for a whole journey of a long way, but bounded
    path = tmp_path / "drive-before.json"
    key = part_key(0, "Create the product")
    learn_in_first_run(path, key)
    second = MiniApp()
    result, _, stats = run(second, Chooser([]), watch=Watch(second), run_memory=True,
                           trail=drive_session(path, key), part_values=lambda part: ["Widget"], max_steps=3)
    assert len(result.steps) <= 3


def test_without_a_trail_session_nothing_is_performed_by_the_test():
    app = MiniApp()
    policy = Chooser([("click", "Products"), ("click", "Add"), ("type", "Widget"), ("click", "Save")])
    result, _, stats = run(app, policy, watch=Watch(app), run_memory=True)
    assert all(step.source == "llm" for step in result.steps) and stats["memory_steps"] == 0
    assert result.status != STALLED


def test_the_part_is_marked_done_for_the_agent_when_the_test_performs_its_saving_step(tmp_path):
    class Progress:
        done = 0

        def __init__(self):
            self.marked = []
            self.steps = 0

        def after_step(self, action, before, changed):
            self.steps += 1

        def mark_done(self, part):
            self.marked.append(part)

    path = tmp_path / "drive-before.json"
    key = part_key(0, "Create the product")
    learn_in_first_run(path, key)
    second = MiniApp()
    progress = Progress()
    result, _, _ = run(second, Chooser([]), watch=Watch(second), run_memory=True, trail=drive_session(path, key),
                       part_values=lambda part: ["Widget"], agent_progress=progress)
    assert result.status == COMPLETED and progress.marked == [0] and progress.steps == 4


def test_the_version_with_the_fix_starts_from_the_trails_of_the_version_before(tmp_path):
    from parity.trail import open_trails

    before, after = tmp_path / "drive-before.json", tmp_path / "drive-after.json"
    way = [edge("A", "go", "B")]
    seed = Trails(before)
    seed.learn("0:k", way)
    seed.save()
    trails, note = open_trails(after, seed=before)
    assert trails.get("0:k") == way and "version before" in note
    assert not after.exists()  # reading the seed writes nothing
    own = Trails(after)
    own.learn("0:k", [edge("A", "other", "B")])
    own.save()
    trails, note = open_trails(after, seed=before)
    assert trails.get("0:k") == [edge("A", "other", "B")] and note == ""  # its own trails come first
    none, note = open_trails(tmp_path / "x.json", seed=tmp_path / "missing.json")
    assert none.parts == {} and note == ""
    after.write_text("{bad", encoding="utf-8")
    assert "was not read" in open_trails(after, seed=before)[1]


def test_a_fault_in_the_trail_does_not_end_the_run(tmp_path):
    class Broken(TrailSession):
        def next_edge(self, part, screen):
            raise RuntimeError("boom")

    app = MiniApp()
    policy = Chooser([("click", "Products"), ("click", "Add"), ("type", "Widget"), ("click", "Save")])
    session = Broken(Trails(tmp_path / "t.json"), [part_key(0, "x")])
    result, lines, _ = run(app, policy, watch=Watch(app), run_memory=True, trail=session,
                           part_values=lambda part: ["Widget"])
    assert result.status == COMPLETED and app.saved
    assert any("not used any more" in line for line in lines)


def test_a_loop_that_chose_a_value_is_not_cut_but_a_detour_is():
    # Grocy #758: the form comes back to the same screen after a location was chosen in a list
    walk = [edge("A", "form", "F"), typed("F", "Name", "x", sets=True),
            edge("F", "Location", "G"), edge("G", "Fridge", "H", sets=True), edge("H", "Back", "F"),
            edge("F", "Due date", "D"), edge("D", "Back", "F"),  # a detour that chose nothing
            edge("F", "Save", "L", stores=True)]
    assert names(loop_erased(walk)) == [("click", "form"), ("type", "Name"), ("click", "Location"), ("click", "Fridge"),
                                         ("click", "Back"), ("click", "Save")]


def test_a_value_entered_twice_does_not_keep_the_wandering_between_the_two():
    walk = [edge("L", "Purchase", "P"), typed("P", "Product", "x", sets=True), edge("P", "Menu", "M"),
            edge("M", "Products", "Q"), edge("Q", "Back", "P"),  # went off and came back to the empty form
            typed("P", "Product", "x", sets=True), edge("P", "Save", "L2", stores=True)]
    assert names(loop_erased(walk)) == [("click", "Purchase"), ("type", "Product"), ("click", "Save")]


def test_a_scroll_is_a_step_of_the_way():
    walk = [edge("A", "x", "B"), Edge("B", ("", "", 0), "B2", "B", "B2", kind="scroll", text="down"),
            edge("B2", "Ignore", "C")]
    assert [(e.kind, e.text) for e in loop_erased(walk)] == [("click", ""), ("scroll", "down"), ("click", "")]


def test_the_way_to_the_form_ends_at_the_first_value_whatever_the_run_did_before_it():
    walk = [edge("A", "x", "B"), typed("B", "Name", "x", sets=True), edge("B", "Save", "C", stores=True)]
    memory = RunMemory()
    app = MiniApp()
    # the same through RunMemory: a first attempt that entered a value, then a second that went the short way
    obs = app.observe()
    for number, step in enumerate(walk, start=1):
        memory._walk.append((step, number))
    memory._last = (walk[-1], 3)
    way = memory.checkpoint(3, ["x"])
    assert [(e.kind, e.after_form) for e in way] == [("click", False), ("type", True), ("click", True)]
    assert obs is not None


def test_a_tap_that_only_opens_a_screen_does_not_block_the_saving_step_but_a_value_does():
    session = TrailSession(Trails(), ["0:k"])
    session.trails.parts["0:k"] = [edge("P", "Allow", "A"), typed("F", "Name", "x"), edge("F", "Save", "L", stores=True)]
    # the permission dialog did not come this time (the first step was never performed), the name was typed
    session.mark_performed(0, 1)
    assert session.next_edge(0, "F")[0] == 2
    blocked = TrailSession(Trails(), ["0:k"])
    blocked.trails.parts["0:k"] = session.trails.parts["0:k"]
    assert blocked.next_edge(0, "F")[0] == 1  # the typing comes first, and the saving step not before it


def test_steps_the_test_takes_from_a_way_are_not_counted_by_the_loop_guard(tmp_path):
    """A way goes back to screens it has seen (Back to a form) again and again: that is not the agent going round."""
    from parity.runmemory import screen_key

    app = MiniApp()
    keys = {}
    for name, moves in (("home", None), ("products", "Products")):
        if moves:
            app.screen_name = "products"
        keys[name] = screen_key(app.observe())
    app.screen_name = "form"
    keys["form"] = screen_key(app.observe())
    app.screen_name = "saved"
    keys["saved"] = screen_key(app.observe())

    def go(here, name, there, **flags):
        return Edge(keys[here], ("button", name, 0), keys[there], here, there, **flags)

    way = [go("home", "products", "products"), go("products", "home", "home")] * 3 + [
        go("home", "products", "products"), go("products", "add", "form"),
        Edge(keys["form"], ("textbox", "name", 0), keys["form"], "form", "form", kind="type", text=slot(0), sets=True),
        go("form", "save", "saved", stores=True)]
    key = part_key(0, "Create the product")
    trails = Trails(tmp_path / "drive-before.json")
    trails.learn(key, way)
    session = TrailSession(trails, [key])
    second = MiniApp()
    limits = Limits(max_steps=30, max_stall=3, decision_retries=0, max_repeats=2)
    lines: list[str] = []
    result = run_steps(driver=second, policy=Chooser([]), goal="Add the product Widget", hints=["Part 1: type Widget"],
                       limits=limits, log=lines.append, watch=Watch(second), run_memory=True, trail=session,
                       part_values=lambda part: ["Widget"])
    assert result.status == COMPLETED and second.saved
    assert [s.source for s in result.steps] == ["memory"] * len(way)
    assert not any("loop warning" in line.lower() or "refused" in line for line in lines)


def test_screens_have_the_same_identity_in_every_run_whatever_the_run_s_tag_in_a_name():
    from parity.runmemory import screen_key

    def screen(tag):
        return Observation(platform="android", location="app/.List", title="", text="", can_scroll=False,
                           elements=(element(0, "button", "Back"), element(1, "clickable", f"Test Product {tag}")))

    assert screen_key(screen("a35f4190")) != screen_key(screen("a2e71388"))  # without the mask they differ
    mask = ("Test Product a35f4190",)
    assert screen_key(screen("a35f4190"), mask) == screen_key(screen("a35f4190"), mask)
    mask_next = ("Test Product a2e71388",)
    assert screen_key(screen("a35f4190"), mask) == screen_key(screen("a2e71388"), mask_next)
    assert screen_key(screen("a35f4190"), ("test  product A35F4190",)) == screen_key(screen("a35f4190"), mask)  # case, spacing


def test_a_way_learned_with_one_run_s_value_is_found_again_with_the_next_run_s(tmp_path):
    path = tmp_path / "drive-before.json"
    key = part_key(0, "Create the product")
    learn_in_first_run(path, key, name="Widget a35f4190", preview=True)
    second = MiniApp(preview=True)
    policy = Chooser([])
    result, _, stats = run(second, policy, watch=Watch(second), run_memory=True, trail=drive_session(path, key),
                           part_values=lambda part: ["Widget b72c1d09"], name="Widget b72c1d09")
    assert second.name == "Widget b72c1d09" and second.saved and policy.calls == 0
    assert stats["trail_failed"] == 0


def test_done_is_held_back_twice_while_the_memory_lists_a_part_not_done_and_then_accepted():
    class Progress:
        done = 0
        parts = [object(), object()]

        def after_step(self, action, before, changed):
            pass

        def mark_done(self, part):
            pass

    class Sayer(Chooser):
        def next_action(self, ctx):
            self.calls += 1
            self.feedbacks.append(ctx.feedback)
            return Action("done", "finish", reason="done")

    app = MiniApp()
    policy = Sayer([])
    result, lines, _ = run(app, policy, watch=None, run_memory=True, agent_progress=Progress(),
                           replan=lambda: "START AGAIN FROM THE MEMORY: part 1 comes now.", max_steps=10)
    assert result.status == COMPLETED and policy.calls == 3  # held back twice, accepted the third time
    assert [bool(s.error) for s in result.steps] == [True, True, False]
    assert "NOT ACCEPTED yet" in policy.feedbacks[1] and "START AGAIN FROM THE MEMORY" in policy.feedbacks[1]
    done_ok = MiniApp()
    finished = Progress()
    finished.done = 2  # every part done by the agent's own steps: nothing to hold back
    result, _, _ = run(done_ok, Sayer([]), watch=None, run_memory=True, agent_progress=finished,
                       replan=lambda: "x", max_steps=10)
    assert result.status == COMPLETED and len(result.steps) == 1


def test_the_run_s_random_tag_is_a_slot_of_its_own():
    from parity.trail import TAG

    # Grocy #758, the purchase part: the memory holds only the search word "Test", the product's row and the typed
    # full name carry the run's tag
    values = ["Test", "2", "Never overdue"]
    row = to_template(edge("C", "test product 345d66e3", "D", role="clickable"), values, tag="345d66e3")
    assert row.control[1] == f"{slot(0)} product {TAG}"
    full = to_template(typed("F", "Product", "Test Product 345D66E3"), values, tag="345d66e3")
    assert full.text == f"Test Product {TAG}"  # case of the rest is kept, the tag is a slot whatever its case
    assert resolve_control(row, values, "d680aa0c") == ("clickable", "test product d680aa0c", 0)
    assert resolve_text(full, values, "d680aa0c") == "Test Product d680aa0c"
    assert resolve_control(row, values) is None and resolve_text(full, values) is None  # no tag: not performed
    short = to_template(typed("F", "Product", "ab"), values, tag="ab")  # a tag shorter than three characters
    assert short.text == "ab"


def test_a_way_whose_names_carry_the_run_s_tag_but_not_the_memory_s_values_is_found_again(tmp_path):
    class TagApp(MiniApp):
        """The form shows a button named after the typed word and the run's tag (as the product's row does)."""

        def __init__(self, tag):
            super().__init__()
            self.tag = tag

        def observe(self):
            observation = super().observe()
            if self.screen_name == "form" and self.name:
                extra = element(len(observation.elements), "button", f"{self.name} item {self.tag}")
                return Observation(platform="android", location=observation.location, title="",
                                   elements=(*observation.elements, extra), text="", can_scroll=False)
            return observation

    path = tmp_path / "drive-before.json"
    key = part_key(0, "Create the product")
    first = TagApp("345d66e3")
    run(first, Chooser([("click", "Products"), ("click", "Add"), ("type", "Widget"), ("click", "Save")]),
        watch=Watch(first), run_memory=True, trail=drive_session(path, key), part_values=lambda part: ["Widget"],
        run_tag="345d66e3")
    second = TagApp("d680aa0c")
    policy = Chooser([])
    result, _, stats = run(second, policy, watch=Watch(second), run_memory=True, trail=drive_session(path, key),
                           part_values=lambda part: ["Widget"], run_tag="d680aa0c")
    assert second.saved and policy.calls == 0 and stats["trail_failed"] == 0
    assert [s.source for s in result.steps] == ["memory"] * 4


class SilentWatch:
    """A server that never shows the change (the bug stores nothing): the run is ended by the agent, not by the tool."""

    done = 0

    def after_step(self):
        return {}, None


def _progress():
    from parity.progress import ActionProgress, PartSpec

    return ActionProgress([PartSpec(["Widget"], "Save")])


def test_a_way_is_learned_from_the_agent_s_own_steps_when_the_server_shows_nothing_stored(tmp_path):
    path = tmp_path / "drive-before.json"
    key = part_key(0, "Create the product")
    app = MiniApp()
    app.saved = False
    # the app's Save does nothing the server can see: the watch never reports the part done
    policy = Chooser([("click", "Products"), ("click", "Add"), ("type", "Widget"), ("click", "Save")])
    result, _, _ = run(app, policy, watch=SilentWatch(), run_memory=True, trail=drive_session(path, key),
                       part_values=lambda part: ["Widget"], agent_progress=_progress(),
                       replan=lambda: "x")
    assert result.status == COMPLETED  # the agent said done after its steps did every part
    learned = Trails(path).get(key)
    assert names(learned) == [("click", "products"), ("click", "add"), ("type", "name"), ("click", "save")]
    assert learned[-1].stores and learned[2].text == slot(0)

    second = MiniApp()
    policy = Chooser([])  # says done as soon as it is asked
    result, _, stats = run(second, policy, watch=SilentWatch(), run_memory=True, trail=drive_session(path, key),
                           part_values=lambda part: ["Widget"], agent_progress=_progress(), replan=lambda: "x")
    assert [s.source for s in result.steps] == ["memory"] * 4 + ["llm"]  # four steps by the test, the done by the agent
    assert second.name == "Widget" and policy.calls == 1


def test_nothing_is_learned_from_the_agent_s_own_steps_when_it_stops_before_every_part_is_done(tmp_path):
    path = tmp_path / "drive-before.json"
    key = part_key(0, "Create the product")
    app = MiniApp()
    policy = Chooser([("click", "Products"), ("click", "Add"), ("type", "Widget")])  # never saves
    run(app, policy, watch=SilentWatch(), run_memory=True, trail=drive_session(path, key),
        part_values=lambda part: ["Widget"], agent_progress=_progress(), replan=lambda: "x")
    assert Trails(path).get(key) == []


class Watcher(Chooser):
    """A chooser that also keeps what the loop showed it: the notes and the run memory lines."""

    def __init__(self, script):
        super().__init__(script)
        self.shown = []

    def next_action(self, ctx):
        self.shown.append((dict(ctx.notes), list(ctx.run_lines)))
        return super().next_action(ctx)


def test_a_run_without_memory_records_its_way_for_later_runs_and_is_shown_nothing(tmp_path):
    path = tmp_path / "paths-before.json"
    key = part_key(0, "Create the product")
    app = MiniApp()
    policy = Watcher([("click", "Products"), ("click", "Add"), ("type", "Widget"), ("click", "Save")])
    session = TrailSession(Trails(path), [key], mode="drive", record_only=True)
    result, _, stats = run(app, policy, watch=Watch(app), run_memory=False, trail=session,
                           part_values=lambda part: ["Widget"])
    assert result.status == COMPLETED and app.saved
    assert all(notes == {} and lines == [] for notes, lines in policy.shown)  # nothing from the trail or the run memory
    assert stats["memory_steps"] == 0 and all(s.source == "llm" for s in result.steps)
    assert names(Trails(path).get(key)) == [("click", "products"), ("click", "add"), ("type", "name"), ("click", "save")]

    # a later run at level drive replays what the run without memory found
    second = MiniApp()
    later = Chooser([])
    result, _, stats = run(second, later, watch=Watch(second), run_memory=True,
                           trail=TrailSession(Trails(path), [key], mode="drive"), part_values=lambda part: ["Widget"])
    assert second.saved and later.calls == 0 and stats["memory_steps"] == 4


def test_a_recording_session_never_performs_or_shows_anything():
    session = TrailSession(Trails(), ["0:k"], mode="drive", record_only=True)
    session.trails.parts["0:k"] = [edge("S", "Go", "T")]
    assert session.autopilot is False
    assert session.next_edge(0, "S") is None
    assert session.notes(0, "S", {("button", "go", 0): 3}) == {}


def test_a_save_of_a_sub_screen_does_not_finish_the_part_whatever_its_words():
    """2026-12-09, batch 2: a rule that took any control of the kind that saves (Save, OK, Create ...) as the part's
    saving control marked grocy's product DONE at "Save and close" of the default-location screen, which only returns to the
    product form. The agent trusted the DONE marks and finished with nothing stored. A mark that lags (the website's
    "Save & return to products" is not the app's "Save and close") is the lesser fault: the agent goes on."""
    from parity.progress import ActionProgress, PartSpec

    screen = Observation(platform="android", location="app/.Form", title="", text="", can_scroll=False,
                         elements=(element(0, "button", "Save and close"), element(1, "textbox", "Name")))
    form = Observation(platform="android", location="app/.Form", title="", text="", can_scroll=False,
                       elements=(element(0, "button", "Save"), element(1, "textbox", "Name")))
    progress = ActionProgress([PartSpec(["Widget"], "Save & return to products")])
    progress.after_step(Action("type", "", element=1, text="Widget"), screen, True)
    progress.after_step(Action("click", "", element=0), screen, True)  # "Save and close": other words than the website's
    assert progress.done == 0  # not marked: the agent decides when it is done
    same = ActionProgress([PartSpec(["Widget"], "Save")])
    same.after_step(Action("type", "", element=1, text="Widget"), form, True)
    same.after_step(Action("click", "", element=0), form, True)
    assert same.done == 1  # the website's own words: marked


def test_each_memory_level_has_its_own_use_of_the_paths(tmp_path):
    from parity.orchestrator import paths_plan

    folder = tmp_path / "trails"
    drive = paths_plan("drive", False, True, True, folder)
    assert (drive.file.name, drive.mode, drive.record_only) == ("paths-before.json", "drive", False)
    assert drive.seed.name == "paths-after.json"  # the version with the bug starts from the one that works
    fixed = paths_plan("drive", True, True, True, folder)
    assert (fixed.file.name, fixed.seed.name) == ("paths-after.json", "paths-before.json")  # and the fix from the bug's
    trail = paths_plan("trail", False, True, True, folder)
    assert (trail.file.name, trail.mode, trail.record_only) == ("trail-before.json", "route", False)  # its own file
    for level in ("none", "local", "raw", "plan", "full", "oracle"):
        plan = paths_plan(level, False, True, level in ("plan", "full", "oracle"), folder)
        assert (plan.file.name, plan.mode, plan.record_only) == ("paths-before.json", "drive", True)  # records only
        assert plan.seed is None
    assert paths_plan("none", False, False, False, folder) is None  # sharing switched off
    assert paths_plan("drive", False, False, False, folder) is None  # no memory given: nothing to replay
    assert paths_plan("drive", False, False, True, folder).record_only is False  # replaying does not need sharing on
