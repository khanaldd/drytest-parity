"""The memory as a hint sheet for the app (2026-12-22): end results and what the website run found out, instead of the
website's way step by step; and the steps of a website run that did not pass its check."""
import json

import pytest

from parity.errors import PolicyError
from parity.journeys.ahead import Ahead
from parity.journeys.controller import (HINTS_HEADER, RESULTS_HEADER, STEPS_HEADER, UNVERIFIED_HEADER, UNVERIFIED_HINTS,
                                        Controller)
from parity.journeys.plan import compile_plan, goal_extras, load_plan
from parity.models import Observation, UiElement

GOAL = "Put every song now in Quiet Hours into a new playlist 'Road Mix' and rate the shortest track on Glass Pier 4 stars."
VIEW = dict(headings=["Songs"], messages=[], facts=[], groups=[])


def event(intent, typed="", saved=False, shows=()):
    return dict(context="list", action=dict(kind="type" if typed else "click", target=""), outcome="changed", before=VIEW,
                after=dict(VIEW, facts=list(shows)), route=dict(intent=intent, typed=typed, saved=saved, milestone=""))


SOURCE = {"W1": event("Open Glass Pier album", shows=["Low Tide 3:21", "Slack Water 5:02"]),
          "W2": event("Rate Low Tide 4 stars", saved=True), "W3": event("Search for Alpha", "Alpha"),
          "W4": event("Add Alpha to Road Mix", saved=True), "W5": event("Search for Beta", "Beta"),
          "W6": event("Add Beta to Road Mix", saved=True)}
RESULTS = "Low Tide is rated 4 stars.\n- Playlist 'Road Mix' contains Alpha and Beta."
HINTS = "The shortest track on Glass Pier is Low Tide, 3:21.\nQuiet Hours holds Alpha and Beta."


class Judge:
    chat_url = "http://muse/thread/1"

    def __init__(self, **reply):
        self.reply, self.asked = dict(extras="", results=RESULTS, hints=HINTS) | reply, []

    def decide(self, system, prompt, schema):
        self.asked.append(prompt)
        return json.dumps(self.reply)

    def usage(self):
        return dict(calls=1, input_tokens=10, output_tokens=2)


def memory(judge, unverified=False):
    found = goal_extras(judge, GOAL, SOURCE, unverified)
    data = json.loads(json.dumps(compile_plan(None, GOAL, "webguide", SOURCE, "id", found["extras"], found["results"],
                                              found["hints"], unverified)))
    return found, load_plan(data, data["sha"], "id", "webguide", GOAL)


def shown(controller):
    obs = Observation("android", "app/.Main", "", (UiElement(0, "button", "Search"),), "Songs")
    ctx = controller.prepare(obs, False, "", 5, 50, 500)[0]
    return "\n".join(ctx.run_lines)


def test_the_app_gets_results_and_hints_and_the_websites_way_only_when_it_is_stuck():
    judge = Judge()
    controller = Controller(GOAL, memory(judge)[1])
    text = shown(controller)
    assert RESULTS_HEADER in text and "2. Playlist 'Road Mix' contains Alpha and Beta." in text
    assert HINTS_HEADER in text and "- The shortest track on Glass Pier is Low Tide, 3:21." in text
    assert STEPS_HEADER not in text and "Search for Alpha" not in text
    assert "showed: Low Tide 3:21" in judge.asked[0]
    controller.recovering = True
    assert STEPS_HEADER in shown(controller)


def test_a_name_or_number_from_nowhere_is_not_passed_on():
    found, facts = memory(Judge(results="Playlist 'Road Mix' contains Alpha and Gamma.", hints=HINTS + "\nLow Tide lasts 9:99."))
    assert found["results"] == "" and found["hints"] == HINTS and found["dropped"] == 1
    text = shown(Controller(GOAL, facts))
    assert "Gamma" not in text and "9:99" not in text and "Add Alpha to Road Mix" in text  # the saved changes instead


def test_without_a_judgement_the_steps_are_shown_as_before():
    text = shown(Controller(GOAL, memory(Judge(results="", hints=""))[1]))
    assert STEPS_HEADER in text and HINTS_HEADER not in text


def test_a_website_run_that_did_not_pass_gives_hints_but_no_results():
    # Which records it took may be what was wrong: a hint that names one the goal does not name is not passed on.
    judge = Judge(hints=HINTS + "\nRating and adding to a playlist are saved one song at a time.\nLow Tide is not on it.")
    found, facts = memory(judge, unverified=True)
    assert found["hints"] == "Rating and adding to a playlist are saved one song at a time." and found["dropped"] == 3
    assert "did NOT pass its check" in judge.asked[0] and {f["id"] for f in facts} == {"website-hints", "website-steps"}
    controller = Controller(GOAL, facts)
    text = shown(controller)
    assert UNVERIFIED_HINTS in text and RESULTS_HEADER not in text and "server saved" not in text
    text = shown(Controller(GOAL, memory(Judge(hints=""), unverified=True)[1]))
    assert UNVERIFIED_HEADER in text and STEPS_HEADER not in text and "Add Alpha to Road Mix" in text


def rows(*lines):
    """One screen: (role, name, top, bottom) per control."""
    return Observation("web", "/list", "", tuple(UiElement(i, r, n, band=(a, b)) for i, (r, n, a, b) in enumerate(lines)), "")


def picked(obs, target, near):
    ahead = Ahead()
    ahead.load([dict(action="click", target=target, near=near, text="", submit=False)], obs)
    action, _ = ahead.next(obs)
    return action and action.element


def test_a_lost_reply_is_asked_for_once_more():
    class Lost(Judge):
        def decide(self, *args):
            if not self.asked:
                self.asked.append("")
                raise PolicyError("no reply")
            return super().decide(*args)

    found = goal_extras(Lost(), GOAL, SOURCE)
    assert found["reason"] == "judged" and found["hints"] == HINTS and found["asked"] == 2


def test_near_takes_the_control_on_the_records_own_line():
    # Linkding's bulk edit: the box stands in front of the title, and the box listed after it is the next bookmark's.
    boxes = rows(("checkbox", "id", 100, 116), ("link", "Workshop", 98, 118), ("button", "Archive", 122, 136),
                 ("checkbox", "id", 150, 166), ("link", "Bridge notes", 148, 168), ("button", "Archive", 172, 186))
    assert picked(boxes, "id", "Workshop") == 0 and picked(boxes, "id", "Bridge notes") == 3
    # Below its record's name and on no other line: still the one listed after it.
    assert picked(boxes, "Archive", "Workshop") == 2 and picked(boxes, "Archive", "Bridge notes") == 5
    # Behind the name, on its line.
    songs = rows(("link", "Alpha", 0, 40), ("button", "More", 10, 30), ("link", "Beta", 40, 80), ("button", "More", 50, 70))
    assert picked(songs, "More", "Alpha") == 1 and picked(songs, "More", "Beta") == 3


def test_a_planned_control_is_called_by_its_name():
    obs = rows(("textbox", "Amount", 0, 20))
    ahead = Ahead()
    obs = Observation("web", "/new", "", (UiElement(0, "textbox", "Amount", actions=("type", "click")),), "")
    ahead.load([dict(action="type", target="[0]", near="", text="30", submit=False)], obs)
    assert ahead.next(obs)[0].intent == "Type Amount"


def test_the_website_tells_where_each_control_is():
    playwright = pytest.importorskip("playwright.sync_api")
    from parity.drivers.web import _COLLECT_JS
    with playwright.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except playwright.Error as exc:
            pytest.skip(str(exc))
        page = browser.new_page()
        page.set_content("".join(f'<div style="height:60px"><input type="checkbox" name="id"> <a href="#">{n}</a><br>'
                                 '<button>Archive</button></div>' for n in ("Workshop", "Bridge notes")))
        found = page.evaluate(_COLLECT_JS, ["data-parity", 250, []])["elements"]
        browser.close()
    obs = rows(*((e["role"], e["name"], *e["band"]) for e in found))
    assert [e.name for e in obs.elements] == ["id", "Workshop", "Archive", "id", "Bridge notes", "Archive"]
    assert [picked(obs, t, n) for t in ("id", "Archive") for n in ("Workshop", "Bridge notes")] == [0, 3, 2, 5]
