"""The verified website route: what a website run saved, in order, transferred to the app run as memory."""
import json

from parity.journeys.controller import ROUTE_HEADER, Controller
from parity.journeys.execution import WebsiteExecutor
from parity.journeys.guidance import Guide
from parity.journeys.plan import VERSION, compile_plan, digest, extract, load_plan, website_route, website_source
from parity.models import Observation, UiElement

GOAL = "Create a read list 'Crossover Event' with the unread ones among Skyline #3 and Night Shift #2."


def view(area="other"):
    return {"area": area, "fields": [], "headings": [], "messages": [], "rows": []}


def write_run(folder, steps, saved=(), reached=(), setup=0):
    """A website run folder: steps are (intent, kind, typed, outcome); saved are step numbers after which the
    server's data changed; reached are (step, milestone) pairs."""
    visible, recorded, checks = [], [], []
    state = {"lists": {"status": 200, "data": []}}
    for n in range(1, setup + 1):
        recorded.append(dict(step=n, intent="Sign in", action={"type": "type", "text": "<<password>>"}))
        checks.append(dict(step=n, phase="setup", state=None))
    for offset, (intent, kind, typed, outcome) in enumerate(steps, 1):
        n = setup + offset
        visible.append(dict(id=f"W{n}", phase="task", context="other", action={"kind": kind, "target": ""},
                            outcome=outcome, error=False, before=view(), after=view()))
        action = {"type": kind}
        if typed is not None:
            action["text"] = typed
        recorded.append(dict(step=n, intent=intent, action=action))
        if n in saved:
            state = {"lists": {"status": 200, "data": state["lists"]["data"] + [n]}}
        checks.append(dict(step=n, phase="task", state=state))
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in (("visible.jsonl", visible), ("steps.jsonl", recorded), ("verification.jsonl", checks)):
        (folder / name).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (folder / "milestones.json").write_text(json.dumps(
        {"verified": True, "reached": [dict(step=s, id=m, setup=False) for s, m in reached]}), encoding="utf-8")
    return folder


KOMGA = [
    ("Open Libraries", "click", None, "changed"),                      # 1
    ("Cancel add library dialog", "click", None, "changed"),           # 2 detour
    ("Open book overflow menu", "click", None, "changed"),             # 3
    ("Add Skyline #3 to read list", "click", None, "changed"),         # 4
    ("Type new read list name", "type", "Crossover Event", "changed"), # 5
    ("Create Crossover Event read list", "click", None, "changed"),    # 6 saved
    ("Wait for search suggestions", "wait", None, "changed"),          # 7
    ("Open Night Shift #2 actions", "click", None, "changed"),         # 8
    ("Add Night Shift #2 to read list", "click", None, "changed"),     # 9
    ("Wait for the list to update", "wait", None, "changed"),          # 10 saved late
    ("Turn to next page", "press", None, "unchanged"),                 # 11 saved: same screen, server changed
    ("Turn to next page", "press", None, "unchanged"),                 # 12 saved
]


def test_source_marks_saved_steps_typed_values_and_milestones(tmp_path):
    folder = write_run(tmp_path / "web", KOMGA, saved={9, 13, 14, 15}, reached=[(9, "list-created")], setup=3)
    source = website_source(folder)
    assert sorted(source, key=lambda k: int(k[1:]))[0] == "W4"  # setup steps never enter the source
    assert source["W9"]["route"] == dict(intent="Create Crossover Event read list", typed="", saved=True,
                                         milestone="list-created")
    assert source["W8"]["route"]["typed"] == "Crossover Event"
    assert not source["W4"]["route"]["saved"]  # the first read is the baseline, never a change


def test_typed_secrets_addresses_and_tokens_are_not_transferred(tmp_path):
    steps = [("Enter token", "type", "abcdefghijklmnopqrstuvwxyz0123", "changed"),
             ("Enter address", "type", "http://10.0.2.2:8080", "changed"),
             ("Enter password", "type", "<<password>>", "changed"),
             ("Enter amount", "type", "90", "changed")]
    source = website_source(write_run(tmp_path / "web", steps, saved={4}))
    assert [source[f"W{n}"]["route"]["typed"] for n in range(1, 5)] == ["", "", "", "90"]


def test_route_keeps_functions_records_values_and_order_but_not_detours(tmp_path):
    source = website_source(write_run(tmp_path / "web", KOMGA, saved={6, 10, 11, 12}))
    route = website_route(sorted(source.items(), key=lambda p: int(p[0][1:])), GOAL)
    lines = route.remedy.splitlines()
    # Results, not the way there: moving around the website stays in the steps.
    assert lines[0] == ('Add Skyline #3 to read list -> Type new read list name "Crossover Event" -> '
                        'Create Crossover Event read list')
    # The change shown only after a wait belongs to the function steps before it.
    assert lines[1] == "Open Night Shift #2 actions -> Add Night Shift #2 to read list"
    assert lines[2] == "Turn to next page (x2)"
    assert "Cancel" not in route.remedy and "Wait" not in route.remedy
    assert route.id == "website-route" and set(route.evidence_ids) <= set(source)


def test_a_saving_close_is_a_function_but_a_dismissing_close_is_a_detour(tmp_path):
    steps = [("Close menu", "click", None, "changed"), ("Open milestones", "click", None, "changed"),
             ("Close v0.3 milestone", "click", None, "changed")]
    source = website_source(write_run(tmp_path / "web", steps, saved={3}))
    route = website_route(sorted(source.items(), key=lambda p: int(p[0][1:])))
    assert route.remedy == "Open milestones -> Close v0.3 milestone"


def test_every_selected_record_of_a_bulk_action_is_kept(tmp_path):
    names = ["Bridge notes", "Workshop", "Sample list", "Riverside", "Design sketch", "Review checklist"]
    steps = [(f"Select {n}", "click", None, "changed") for n in names]
    steps += [("Choose Archive bulk action", "click", None, "changed"), ("Execute archive", "click", None, "changed")]
    source = website_source(write_run(tmp_path / "web", steps, saved={8}))
    route = website_route(sorted(source.items(), key=lambda p: int(p[0][1:]))).remedy
    assert all(f"Select {n}" in route for n in names)


def test_no_saved_change_and_no_milestone_gives_no_route(tmp_path):
    source = website_source(write_run(tmp_path / "web", KOMGA[:3]))
    assert website_route(sorted(source.items(), key=lambda p: int(p[0][1:]))) is None


def test_a_milestone_without_a_data_change_anchors_the_route(tmp_path):
    steps = [("Open Lemon Rice", "click", None, "changed"), ("Open Dinner category", "click", None, "changed")]
    source = website_source(write_run(tmp_path / "web", steps, reached=[(2, "reopened")]))
    assert website_route(sorted(source.items(), key=lambda p: int(p[0][1:]))).remedy == (
        "Open Lemon Rice -> Open Dinner category")


def test_route_makes_memory_available_and_survives_the_plan_round_trip(tmp_path):
    source = website_source(write_run(tmp_path / "web", KOMGA, saved={6, 10}))
    assert any(f.id == "website-route" for f in extract(source, GOAL))
    data = compile_plan(None, GOAL, "webguide", source, "id")
    assert data["available"] and data["reason"] == "available" and data["version"] == VERSION
    facts = load_plan(data, data["sha"], "id", "webguide", GOAL)
    assert digest(facts) == digest(data["facts"])
    assert any(f["id"] == "website-route" for f in facts)


def plan_with_route(tmp_path):
    source = website_source(write_run(tmp_path / "web", KOMGA, saved={6, 10}))
    return [f for f in compile_plan(None, GOAL, "webguide", source, "id")["facts"]]


def screen(name="Libraries"):
    return Observation("android", "com.example/.Main", "", (UiElement(1, "button", name),), "")


def test_controller_shows_the_route_as_memory_on_task_screens(tmp_path):
    controller = Controller(GOAL, plan_with_route(tmp_path))
    controller.suspended = False
    ctx, advice = controller.context(screen(), False, "", 1, 10, 100)
    block = next(line for line in ctx.run_lines if line.startswith(ROUTE_HEADER))
    assert '1. Add Skyline #3 to read list -> Type new read list name "Crossover Event"' in block
    assert ctx.run_lines.index(block) == 0  # what to reach comes before how the website did it
    assert "2. Open Night Shift #2 actions -> Add Night Shift #2 to read list" in block
    assert advice["memory"] and advice["memory_chars"] > len(block) - 10 and advice["memory_lines"] >= 1


def test_controller_withholds_the_route_during_setup(tmp_path):
    controller = Controller(GOAL, plan_with_route(tmp_path))
    ctx, advice = controller.context(screen(), True, "sign in", 1, 10, 100)
    assert not any(line.startswith(ROUTE_HEADER) for line in ctx.run_lines)
    assert not advice["memory_lines"]


def test_route_is_never_a_hint_or_a_local_action(tmp_path):
    plan = plan_with_route(tmp_path)
    route = [f for f in plan if f["id"] == "website-route"]
    assert route
    assert not WebsiteExecutor(GOAL, route, "adaptive").plan
    for variant in ("adaptive", "static"):
        controller = Controller(GOAL, route, variant)
        controller.suspended = False
        assert Guide(GOAL, route, variant).select(controller, screen())["hint"] == ""


def test_apk_alone_has_no_route():
    controller = Controller(GOAL, [])
    controller.suspended = False
    ctx, advice = controller.context(screen(), False, "", 1, 10, 100)
    assert controller.route == "" and not any(line.startswith(ROUTE_HEADER) for line in ctx.run_lines)
    assert not advice["memory"]


def test_line_breaks_in_typed_values_survive_as_marked_breaks(tmp_path):
    notes = "\n## Features\n- #3  Maps\r\n\n## Bug fixes in\n"
    source = website_source(write_run(tmp_path / "web", [("Enter release notes", "type", notes, "changed"),
                                                         ("Publish release", "click", None, "changed")], saved={2}))
    assert source["W1"]["route"]["typed"] == "## Features\\n- #3 Maps\\n\\n## Bug fixes in"
    route = website_route(sorted(source.items(), key=lambda p: int(p[0][1:]))).remedy
    assert route.count("\n") == 0 and "## Bug fixes in" in route


def test_a_failed_step_inside_a_bulk_action_does_not_lose_its_condition():
    # Linkding website (2026-12-20): W22 was a blocked external link inside the bulk edit; dropping it broke the batch.
    from parity.journeys.plan import batch_steps

    def event(key, kind, target="", outcome="changed", **action):
        return key, {"context": "bookmarks", "action": dict(kind=kind, target=target, **action), "outcome": outcome,
                     "before": view("bookmarks"), "after": view("bookmarks")}
    goal = "Mark every unread bookmark as read and add the tag 'reviewed', and archive the ones that also carry the tag 'reference'."
    events = [event("W20", "click", "bulk edit"),
              event("W21", "click", "", checked_now=True, multi_checked=True),
              event("W23", "click", "", checked_now=True, multi_checked=True),
              event("W24", "select", option="archive"),
              event("W25", "click", "confirm")]
    assert not list(batch_steps(events, goal))
    ops = list(batch_steps(events, goal, frozenset({22})))
    assert any(f.id == "batch:bulk edit" for f in ops)
