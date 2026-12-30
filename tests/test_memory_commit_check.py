"""The guided run proves its save in the app before done stands (2026-12-29).

Memory runs ended as finished with nothing saved, an empty field, or the record in the wrong container
(davx5-3159, immich-4691, invoiceninja-234, etar-1686, grocy-778), and stored another title or time than
the website entered (vicu-98, fossify-1019, avocook-129). The exact values card and the done gate are
the fix; a dead scroll is refused so a guided run cannot scroll its steps away (wger-1149).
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


def test_commit_check_names_unfinished_parts_and_exact_values():
    text = guide().commit_check()
    assert "prove the save in the app itself" in text
    assert "Create the event" in text and 'Title "Test date ab12"' in text
    assert "say done again" in text


def test_no_operations_no_card_no_check():
    g = ReportGuide([], [], report="the report", operations=[], sheet=["WEBSITE MEMORY"])
    assert g.exact_card() == [] and g.commit_check() == ""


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


def guided_run(kinds):
    driver = FakeDriver()
    driver.platform = "android"
    policy = Agent(kinds)
    stats = {}
    result = run_steps(driver=driver, policy=policy, goal="the report", hints=[], limits=Limits(
        max_steps=12, max_stall=5, decision_retries=0), log=lambda line: None,
        report_route=guide(), free_values=True, stats=stats)
    return result, policy, stats


def test_done_is_held_back_until_the_agent_goes_to_look():
    # done (report check), done (commit check), done again at once (held back), look, look, done stands.
    result, policy, stats = guided_run(["done", "done", "done", "click", "click", "done"])
    assert result.status == COMPLETED
    assert stats["commit_refusals"] == 2
    assert any("prove the save in the app itself" in (text or "") for text in policy.feedbacks)
    assert any("without going to look" in (text or "") for text in policy.feedbacks)


def test_done_stands_after_looking_once():
    result, policy, stats = guided_run(["done", "done", "click", "click", "click", "done"])
    assert result.status == COMPLETED
    assert stats["commit_refusals"] == 1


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


def test_looked_after_save_recognises_the_reopening():
    from parity.loop import _looked_after_save
    from parity.models import StepRecord

    def step(i, kind, name=""):
        return StepRecord(index=i, intent="", action={"type": kind},
                          target={"role": "button", "name": name}, location="", changed=True)

    # Save, back, reopen, scroll to look: the check has been done by the agent itself.
    assert _looked_after_save([step(1, "type"), step(2, "click", "Save"), step(3, "click", "Back"),
                               step(4, "click", "Onion soup"), step(5, "scroll")])
    # Done straight from the form: no look yet.
    assert not _looked_after_save([step(1, "type"), step(2, "click", "Save")])
    assert not _looked_after_save([step(1, "click", "Save"), step(2, "click", "Back")])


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


def test_dead_play_taps_are_refused_with_a_different_way_on():
    # findroid-406 shape: Play tapped, screen never changed, tapped again later.
    guard = LoopGuard(3)
    play = Action("click", "play", element=0)
    for step in (1, 2):
        here = screen(f"/item-{step}", element(0, "button", "Play"))
        assert guard.refuse(here, play) is None
        guard.record(step, here, play, here, False)
    refused = guard.refuse(screen("/item-3", element(0, "button", "Play")), play)
    assert refused and "Play has twice changed nothing" in refused and "Download" in refused
    guard.state_changed()
    assert guard.refuse(screen("/item-3", element(0, "button", "Play")), play) is None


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


def test_commit_check_names_tick_upload_and_count():
    text = guide().commit_check()
    assert "ticked box must show ticked" in text and "uploaded file must show in the list" in text


def test_exact_card_and_commit_check_say_the_goal_value_wins():
    # wger-1084: the website entered values that differ from the journey goal, and the card pushed the
    # app run towards the website values.
    card = "\n".join(guide().exact_card())
    assert "values the website entered" in card and "goal value wins" in card
    assert "goal value wins" in guide().commit_check()


class _ToggleDriver:
    """Save and Nav always change the screen, so clicking around after a save looks like looking."""

    platform = "android"

    def __init__(self):
        self.page = 0
        self.title = ""

    def observe(self):
        return screen(f"/page-{self.page}", element(0, "textbox", "Title", value=self.title),
                      element(1, "button", "Save"), element(2, "button", "Nav"),
                      text=f"page {self.page}")

    def act(self, action, observation):
        if action.type == "type":
            self.title = action.text or ""
        self.page += 1

    def crash_report(self):
        return None


class _ScriptAgent:
    name = "llm"

    def __init__(self, actions):
        self.actions = list(actions)
        self.feedbacks = []

    def next_action(self, ctx):
        self.feedbacks.append(ctx.feedback)
        return self.actions.pop(0)

    def usage(self):
        return {}


def _guided_toggle_run(operations):
    actions = [Action("type", "title", element=0, text="Hi"), Action("click", "save", element=1),
               Action("click", "look", element=2), Action("click", "look again", element=2),
               Action("done", "done", reason="done"), Action("done", "done", reason="done"),
               Action("done", "done", reason="done"), Action("done", "done", reason="done")]
    policy = _ScriptAgent(actions)
    stats = {}
    route = ReportGuide([], [], report="the report", operations=operations,
                        sheet=["WEBSITE MEMORY", "1. a line"])
    result = run_steps(driver=_ToggleDriver(), policy=policy, goal="the report", hints=[],
                       limits=Limits(max_steps=12, max_stall=5, decision_retries=0),
                       log=lambda line: None, report_route=route, free_values=True, stats=stats)
    return result, policy, stats


def test_done_after_clicking_around_is_held_back_when_the_card_names_a_tick():
    # nextcloud-deck-1720 and paperless-mobile-120: two changed clicks after the save let done pass
    # without reopening the record to see the tick or the file.
    operations = [Operation("Tick the card", (("Tick", "done"),), (), ())]
    result, policy, stats = _guided_toggle_run(operations)
    assert result.status == COMPLETED
    assert stats["commit_refusals"] == 2
    assert any("prove the save in the app itself" in (text or "") for text in policy.feedbacks)


def test_done_after_looking_passes_for_a_plain_value_form():
    operations = [Operation("Create the event", (("Title", "Hi"),), (), ())]
    result, _policy, stats = _guided_toggle_run(operations)
    assert result.status == COMPLETED
    assert stats.get("commit_refusals", 0) == 0
