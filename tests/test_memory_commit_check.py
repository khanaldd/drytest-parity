"""What a guided run gets of the website's exact values, and when an app run's done is held back (2026-12-29).

Memory runs stored another title or time than the website entered (vicu-98, fossify-1019, avocook-129): the exact values
card is the fix. Until 2026-12-30 only the guided run was also made to reopen its record and mend it before done stood;
that cost only that arm steps and could repair the reported bug, so now both arms get the same one question.
"""
from helpers import FakeDriver, element, screen

from parity.config import Limits
from parity.loop import run_steps
from parity.models import COMPLETED, Action
from parity.report_memory import Operation, ReportGuide, SavedChoice
from parity.tarpit import LoopGuard

OPERATIONS = [Operation("Create the event", (("Title", "Test date ab12"), ("Due time", "18:05")),
                        ("Weekly",), (SavedChoice("Offline ab12", "Calendars"),))]


def guide():
    return ReportGuide([], [], report="the report", operations=OPERATIONS, sheet=["WEBSITE MEMORY", "1. a line"])


def test_exact_card_names_the_values_count_and_container():
    card = guide().exact_card()
    text = "\n".join(card)
    assert "EXACT VALUES THE WEBSITE ENTERED" in text
    assert 'Title "Test date ab12"' in text and 'Due time "18:05"' in text
    assert 'chose "Weekly"' in text and 'existing record "Offline ab12" on the "Calendars" tab' in text
    assert "do not make a second copy" in text


def test_sheet_and_card_are_the_same_on_every_screen():
    g = guide()
    obs = screen("/form", element(0, "button", "Save"))
    assert g(obs, False) == g(obs, True)
    assert g(obs, False)[0] == "WEBSITE MEMORY"
    assert any("EXACT VALUES" in line for line in g(obs, False))


def test_no_operations_no_card():
    g = ReportGuide([], [], report="the report", operations=[], sheet=["WEBSITE MEMORY"])
    assert g.exact_card() == []


class Agent:
    name = "llm"

    def __init__(self, kinds):
        self.kinds = kinds
        self.feedbacks = []

    def next_action(self, ctx):
        self.feedbacks.append(ctx.feedback)
        kind = self.kinds[min(len(self.feedbacks) - 1, len(self.kinds) - 1)]
        if kind == "click":
            save = next(e.id for e in ctx.observation.elements if e.name == "Save")
            return Action("click", "look at the list", element=save)
        return Action(kind, kind, reason="done" if kind == "done" else "")

    def usage(self):
        return {}


def app_run(kinds, route):
    driver = FakeDriver()
    driver.platform = "android"
    policy = Agent(kinds)
    stats = {}
    result = run_steps(driver=driver, policy=policy, goal="the report", hints=[], limits=Limits(
        max_steps=12, max_stall=5, decision_retries=0), log=lambda line: None,
        report_route=route, free_values=True, stats=stats)
    return result, policy, stats


def test_done_is_held_back_once_and_alike_in_both_arms():
    said = []
    for route in (None, guide()):
        result, policy, _ = app_run(["done", "done"], route)
        assert result.status == COMPLETED and len(result.steps) == 2
        said.append(policy.feedbacks[-1])
    assert said[0] == said[1] and "save it now" in said[0] and "do not repair it" in said[0]


def test_nothing_tells_the_guided_run_to_mend_or_reopen():
    from parity.report_hints import REPORTED
    text = " ".join([REPORTED, *guide().exact_card()])
    assert "reopen" not in text and "fix" not in text and "say done at once" in text


def test_dead_scrolls_are_refused_with_a_different_way_on():
    guard = LoopGuard(3)
    obs = screen("/list", element(0, "button", "Row"))
    scroll = Action("scroll", "scroll down", direction="down")
    for step in (1, 2):  # dead on two different screens: the same-screen repeat is refused already
        here = screen(f"/list-{step}", element(0, "button", "Row"))
        assert guard.refuse(here, scroll) is None
        guard.record(step, here, scroll, here, False)
    refused = guard.refuse(obs, scroll)
    assert refused and "twice changed nothing" in refused and "different kind of step" in refused
    # Another direction, and progress, clear the way again.
    assert guard.refuse(obs, Action("scroll", "scroll up", direction="up")) is None
    guard.record(3, obs, Action("click", "open", element=0), screen("/other", element(0, "button", "Row")), True)
    assert guard.refuse(obs, scroll) is None


def test_exact_card_keeps_signin_and_newline_values_with_their_shape():
    # avocook-129, 2026-12-29: the card held only the recipe name. The ingredient and the one step with a
    # newline inside it were dropped, one as a sign-in value, one for the newline itself.
    from parity.models import RunRecord, StepRecord
    from parity.report_memory import memory_lines

    run = RunRecord(journey_id="edit-a-recipe", platform="web", goal="the report", params={},
                    policy="llm", status=COMPLETED, started_at="", run_tag="web43210")

    def act(i, role, name, intent, text=None, *, stored=None):
        action = {"type": "click"} if text is None else {"type": "type", "text": text}
        return StepRecord(index=i, intent=intent, action=action,
                          target={"role": role, "name": name, "nth": 0},
                          location="/apps/cookbook/", changed=True, stored=stored or {})

    run.steps = [
        act(1, "textbox", "Name", "Enter recipe name", "Onion soup web43210"),
        act(2, "textbox", "Ingredients", "Enter ingredient", "2 onions"),
        act(3, "textbox", "Instructions", "Enter instruction step", "Cut the onions"),
        act(4, "button", "Save", "Save the new recipe", stored={"recipes": 1}),
        act(5, "textbox", "Ingredients", "Enter second ingredient", "3 carrots"),
        act(6, "textbox", "Instructions", "Insert newline into step", "Cut the onions\nCook for ten minutes"),
        act(7, "button", "Save", "Save the edited recipe", stored={"recipes": None}),
    ]
    operations = []
    signin = "use a recipe with the ingredient '2 onions' and the step 'Cut the onions'; " \
             "the second ingredient is '3 carrots', and the text after the new line is 'Cook for ten minutes'"
    memory_lines(run, {"run_tag": "apk87654"}, "the report", signin, operations=operations)
    card = "\n".join(ReportGuide([], [], operations=operations).exact_card())
    assert 'Name "Onion soup apk87654"' in card
    assert 'Ingredients "2 onions"' in card and 'Ingredients "3 carrots"' in card
    assert 'Instructions "Cut the onions\\nCook for ten minutes" (one entry, newline inside it)' in card


def test_unsaved_edit_form_holds_done_back():
    # etar-1686 shape: choice changed in an edit form, Save and Cancel showing, done without Save.
    from parity.loop import _unsaved_form
    from parity.models import StepRecord
    obs = screen("/edit", element(0, "button", "Save"), element(1, "button", "Cancel"))
    steps = [StepRecord(intent="", location="", index=1, action={"type": "click"}, target={"name": "Change all events"}, changed=True)]
    text = _unsaved_form(obs, steps)
    assert "without saving" in text and "do not tap Cancel" in text
    saved = steps + [StepRecord(intent="", location="", index=2, action={"type": "click"}, target={"name": "Save"}, changed=True)]
    assert _unsaved_form(obs, saved) == ""


def test_untouched_new_form_holds_done_back():
    # fossify-1019 shape: first record saved, second form opened, nothing entered, done.
    from parity.loop import _unsaved_form
    from parity.models import StepRecord
    obs = screen("/new", element(0, "button", "Save"), element(1, "textbox", "Title"))
    steps = [StepRecord(intent="", location="", index=1, action={"type": "click"}, target={"name": "Save"}, changed=True),
             StepRecord(intent="", location="", index=2, action={"type": "click"}, target={"name": "New event"}, changed=True),
             StepRecord(intent="", location="", index=3, action={"type": "scroll"}, target={}, changed=True)]
    text = _unsaved_form(obs, steps)
    assert "opened a new form" in text and "Check the count" in text
    entered = steps + [StepRecord(intent="", location="", index=4, action={"type": "type"}, target={"name": "Title"}, changed=True)]
    assert _unsaved_form(screen("/new", element(0, "button", "Save")), entered) == ""


def test_dead_clicks_on_one_control_are_refused_across_screens():
    # vicu-98, wger-1149, findroid-406, 2026-12-30: the run moved between screens and kept tapping a
    # control that changed nothing, so the same-screen repeat never fired.
    guard = LoopGuard(3)
    tap = Action("click", "tap it", element=0)
    for step in (1, 2):
        here = screen(f"/picker-{step}", element(0, "button", ""))
        assert guard.refuse(here, tap) is None
        guard.record(step, here, tap, here, False)
    refused = guard.refuse(screen("/picker-3", element(0, "button", "")), tap)
    assert refused and "twice changed nothing" in refused and "different step" in refused
    # A different control, and progress, clear the way again.
    assert guard.refuse(screen("/picker-3", element(0, "button", "Save")), tap) is None
    guard.record(3, screen("/a", element(0, "button", "")), tap, screen("/b", element(0, "button", "")), True)
    assert guard.refuse(screen("/picker-3", element(0, "button", "")), tap) is None


def test_exact_card_says_the_goal_value_wins():
    # wger-1084: the website entered values that differ from the journey goal, and the card pushed the
    # app run towards the website values.
    card = "\n".join(guide().exact_card())
    assert "values the website entered" in card and "goal value wins" in card
