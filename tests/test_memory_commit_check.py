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
