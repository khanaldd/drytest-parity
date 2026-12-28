"""The run's own memory (runmemory.py) and the cap on typing the same value again (loop.py), 2026-12-07."""

from unittest.mock import MagicMock

import pytest
from helpers import element, screen

from parity.config import Limits
from parity.loop import MAX_SAME_ENTRY, run_steps
from parity.models import COMPLETED, Action, Observation
from parity.prompts import build_user_prompt
from parity.runmemory import RunMemory, describe_screen, merge_notes, screen_key


class Agent:
    """Stands for the LLM: proposes the given steps and keeps every decision context it was shown."""

    name = "llm-stand-in"

    def __init__(self, steps):
        self.steps = list(steps)
        self.seen = []

    def next_action(self, ctx):
        self.seen.append(ctx)
        return self.steps.pop(0) if self.steps else Action("done", "finish", reason="done")

    def usage(self):
        return {}


def repo_screen():
    return Observation(platform="android", location="org.mian.gitnex/.RepoDetailActivity", title="org.mian.gitnex", text="",
                       elements=(element(0, "button", "btn nav issues"), element(1, "button", "btn dock menu"),
                                 element(2, "button", "btn nav releases")))


def menu_screen():
    return Observation(platform="android", location="org.mian.gitnex/.RepoDetailActivity", title="org.mian.gitnex", text="",
                       elements=(element(0, "clickable", "Create Issue"), element(1, "clickable", "Search & filter"),
                                 element(2, "clickable", "Settings"), element(3, "clickable", "touch outside")))


class GitNex:
    """GitNex's repository screen: the dock menu opens a sheet without milestones; touching outside closes it."""

    platform = "android"

    def __init__(self):
        self.menu = False

    def observe(self):
        return menu_screen() if self.menu else repo_screen()

    def act(self, action, observation):
        name = observation.element(action.element).name
        self.menu = name == "btn dock menu"

    def crash_report(self):
        return None


def test_a_screen_is_the_same_whatever_is_typed_and_whatever_long_rows_say():
    a = screen("/form", element(0, "textbox", "Title", value=""), element(1, "button", "Save"))
    b = screen("/form", element(0, "textbox", "Title", value="v2.0"), element(1, "button", "Save"))
    assert screen_key(a) == screen_key(b)
    row1 = screen("/list", element(0, "clickable", "Image 0 moments ago tester release-1 Release planning"))
    row2 = screen("/list", element(0, "clickable", "Image 5 minutes ago tester release-1 Release planning"))
    assert screen_key(row1) == screen_key(row2)
    assert screen_key(a) != screen_key(screen("/form", element(0, "button", "Save")))
    assert describe_screen(menu_screen()) == (
        'RepoDetailActivity with "Create Issue", "Search & filter", "Settings", "touch outside"')


def test_what_a_control_did_is_written_beside_it_when_its_screen_comes_back():
    memory = RunMemory()
    memory.seen(repo_screen())
    open_menu = Action("click", "open the menu", element=1)
    memory.record(5, repo_screen(), open_menu, menu_screen(), changed=True, failed=False)
    memory.record(6, menu_screen(), Action("click", "close", element=3), repo_screen(), changed=True, failed=False)
    notes = memory.notes(repo_screen())
    assert notes == {1: 'tried at step 5: opened RepoDetailActivity with "Create Issue", "Search & filter", '
                        '"Settings", "touch outside"'}
    memory.record(9, repo_screen(), open_menu, menu_screen(), changed=True, failed=False)
    assert memory.notes(repo_screen())[1].startswith("tried at step 9 (used 2 times): opened")
    memory.record(10, menu_screen(), Action("click", "search", element=1), menu_screen(), changed=False, failed=False)
    assert memory.notes(menu_screen())[1] == "tried at step 10: no change"
    assert memory.lines()[0].startswith("RUN MEMORY (kept by the test): 2 different screens seen so far")
    assert merge_notes({1: "a"}, {1: "b", 2: "c"}) == {1: "a; b", 2: "c"}


def test_the_agent_reads_the_notes_and_the_run_memory_in_its_prompt():
    agent = Agent([Action("click", "menu", element=1), Action("click", "close", element=3),
                   Action("click", "menu again", element=1)])
    limits = Limits(max_steps=4, max_stall=8, decision_retries=0)
    run_steps(driver=GitNex(), policy=agent, goal="create a milestone", hints=[], limits=limits, log=lambda line: None,
              run_memory=True)
    third = build_user_prompt(agent.seen[2])
    assert '[1] button "btn dock menu"  <- tried at step 1: opened RepoDetailActivity with "Create Issue"' in third
    assert "RUN MEMORY (kept by the test)" in third and ": 2 times" in third
    first = build_user_prompt(agent.seen[0])
    assert "<-" not in first and "RUN MEMORY" not in first  # nothing tried yet


def test_without_run_memory_nothing_is_noted():
    agent = Agent([Action("click", "menu", element=1), Action("click", "close", element=3)])
    limits = Limits(max_steps=3, max_stall=8, decision_retries=0)
    run_steps(driver=GitNex(), policy=agent, goal="g", hints=[], limits=limits, log=lambda line: None)
    assert all(not ctx.notes and not ctx.run_lines for ctx in agent.seen)


class RatioDialog:
    """qBitController's torrent options: the ratio typed and saved with OK, and the app keeps nothing (the bug)."""

    platform = "android"

    def __init__(self):
        self.open = True
        self.typed = 0
        self.value = ""

    def observe(self):
        if self.open:
            return Observation(platform="android", location="TorrentActivity", title="Torrent Options", text="",
                               elements=(element(0, "textbox", "Ratio", value=self.value), element(1, "button", "OK")))
        return Observation(platform="android", location="TorrentActivity", title="Seed torrent", text="",
                           elements=(element(0, "button", "More options"),))

    def act(self, action, observation):
        name = observation.element(action.element).name
        if name == "Ratio":
            self.typed += 1
            self.value = action.text
        elif name == "More options":
            self.value = ""  # reopened: the app shows no ratio, as it kept none
        self.open = name in ("Ratio", "More options")

    def crash_report(self):
        return None


def test_a_value_is_typed_into_the_same_field_at_most_twice_in_an_app_run():
    save_again = [Action("type", "ratio", element=0, text="2"), Action("click", "save", element=1),
                  Action("click", "reopen", element=0)]
    agent = Agent(save_again * 3)
    dialog = RatioDialog()
    limits = Limits(max_steps=12, max_stall=8, decision_retries=0)
    result = run_steps(driver=dialog, policy=agent, goal="limit the ratio to 2", hints=[], limits=limits,
                       log=lambda line: None)
    assert dialog.typed == MAX_SAME_ENTRY == 2
    refused = result.steps[6]
    assert refused.error.startswith("REFUSED, not performed: step 1 and step 4 already typed this value")
    assert result.status == COMPLETED  # after the refusal the agent goes on and answers done


def test_hidden_values_and_website_runs_are_not_capped():
    class Login(RatioDialog):
        platform = "web"

    agent = Agent([Action("type", "ratio", element=0, text="2"), Action("click", "save", element=1),
                   Action("click", "reopen", element=0)] * 3)
    dialog = Login()
    run_steps(driver=dialog, policy=agent, goal="limit the ratio to 2", hints=[],
              limits=Limits(max_steps=12, max_stall=8, decision_retries=0), log=lambda line: None)
    assert dialog.typed == 3  # the website is the reference: it may try again
    marker = Agent([Action("type", "password", element=0, text="<<password>>"), Action("click", "save", element=1),
                    Action("click", "reopen", element=0)] * 3)
    app = RatioDialog()
    run_steps(driver=app, policy=marker, goal="sign in with <<password>>", hints=[],
              limits=Limits(max_steps=12, max_stall=8, decision_retries=0), log=lambda line: None)
    assert app.typed == 3  # signing in again is not a save


def test_the_same_value_with_enter_is_a_step_of_its_own():
    """Paperless emptied its address field twice and took the address only with Enter, which was refused (2026-12-23)."""
    save_again = [Action("type", "ratio", element=0, text="2"), Action("click", "save", element=1),
                  Action("click", "reopen", element=0)]
    agent = Agent([*save_again, *save_again, Action("type", "with Enter", element=0, text="2", submit=True)])
    dialog = RatioDialog()
    result = run_steps(driver=dialog, policy=agent, goal="limit the ratio to 2", hints=[], log=lambda line: None,
                       limits=Limits(max_steps=7, max_stall=8, decision_retries=0))
    assert dialog.typed == 3 and not result.steps[6].error


class TickedText:
    """Deck draws the boxes of a card's text itself: a tick changes the picture and nothing in the layout."""

    platform = "android"

    def __init__(self, drawn):
        self.drawn, self.asked = drawn, []

    def observe(self):
        return Observation(platform="android", location="EditActivity", title="Card", text="Buy milk",
                           elements=(element(0, "clickable", "Buy milk"),))

    def act(self, action, observation):
        pass

    def redrawn(self, before, target):
        self.asked.append((before, target.name))
        return self.drawn

    def crash_report(self):
        return None


@pytest.mark.parametrize("drawn, told", [(True, "now looks different"), (False, "had no visible effect")])
def test_a_tick_that_only_the_picture_shows_is_not_called_without_effect(drawn, told):
    recorder = MagicMock()
    recorder.picture = lambda index: f"step-{index}.png"
    agent, driver = Agent([Action("click", "tick", element=0), Action("wait", "look")]), TickedText(drawn)
    result = run_steps(driver=driver, policy=agent, goal="tick Buy milk", hints=[], log=lambda line: None, recorder=recorder,
                       limits=Limits(max_steps=2, max_stall=8, decision_retries=0))
    assert driver.asked == [("step-1.png", "Buy milk")]  # not after the wait
    assert result.steps[0].changed == drawn and told in build_user_prompt(agent.seen[1])
