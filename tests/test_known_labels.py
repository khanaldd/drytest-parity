"""With website memory a planned tap may only name what this app has shown in this run, or what the goal names."""

from parity.journey_prompts import GUI, GUI_WITH_MEMORY
from parity.journeys.ahead import Ahead
from parity.journeys.controller import Controller, message
from parity.models import Action
from test_ahead import item, screen

GOAL = "Tag Fixture A greenhouse and archive it."
PLAN = [{"id": "website-steps", "remedy": "Open Fixture A\nClick label_outline Add a tag\nClick done Mark as read"}]
LIST = screen("Search", "Fixture A", "Fixture B")
ARTICLE = screen("Navigate up", "More options", "MARK AS READ", location="app/.Article")
MENU = screen("Share", "Manage tags", "Delete", location="app/.Article")


def memory_arm():
    c = Controller(GOAL)
    c.steps = "HOW THE WEBSITE DID IT"
    c.learning.enabled = True
    return c


def walk(c, *path):
    """Show each screen to the controller, with the tap that led on."""
    ctx = None
    for i, (obs, tap) in enumerate(path):
        ctx, _ = c.context(obs, False, "", i, None, None)
        if tap:
            e = next(e for e in obs.elements if e.name == tap)
            c.observe(i + 1, obs, Action("click", tap, element=e.id), path[i + 1][0], "", False, True)
    return ctx


def test_a_website_label_ends_the_plan_and_a_label_of_the_app_does_not():
    c = memory_arm()
    walk(c, (LIST, "Fixture A"), (ARTICLE, "More options"), (MENU, "Share"), (ARTICLE, None))
    ahead = Ahead()
    ahead.load([item("More options"), item("Manage tags"), item("Add a tag"), item("MARK AS READ")], ARTICLE, c.app_label)
    assert [i["target"] for i in ahead.items] == ["More options", "Manage tags"]
    # A value the goal gives may be chosen on a screen that was not seen yet; a number and a key need no label.
    ahead.load([item("[1]"), item("", "back"), item("greenhouse")], ARTICLE, c.app_label)
    assert len(ahead.items) == 3
    ahead.load([item("Add a tag")], ARTICLE)  # the other arms have no website labels to mix up
    assert len(ahead.items) == 1


def test_the_memory_agent_is_told_the_apps_own_screens_and_the_rule():
    c = memory_arm()
    ctx = walk(c, (LIST, "Fixture A"), (ARTICLE, "More options"), (MENU, "Share"), (ARTICLE, None))
    text = message(ctx)
    assert ctx.known_only and '- after "More options": "Share", "Manage tags", "Delete"' in text
    assert "MARK AS READ" not in text.split("SCREENS OF THIS APP")[1].split("CURRENT SCREEN")[0]
    assert "Never guess" in GUI_WITH_MEMORY and "expected label" not in GUI_WITH_MEMORY


def test_the_first_decision_is_told_that_no_other_screen_is_known():
    text = message(walk(memory_arm(), (LIST, None)))
    assert "none yet, only CURRENT SCREEN" in text and text.index("none yet") < text.index("CURRENT SCREEN\n")


def test_the_apk_alone_gets_neither():
    c = Controller(GOAL)
    ctx = walk(c, (LIST, "Fixture A"), (ARTICLE, "More options"), (MENU, None))
    assert not ctx.known_only and "SCREENS OF THIS APP" not in message(ctx) and "Never guess" not in GUI


def test_a_scrolled_screen_keeps_its_earlier_labels():
    c = memory_arm()
    top, below = screen("Name", "Client", "Rate", "Notes"), screen("Client", "Rate", "Notes", "Add time")
    walk(c, (top, None), (below, None), (LIST, None))
    assert len(c.learning.screens) == 2 and c.learning.screens[0][1] == ["Client", "Rate", "Notes", "Add time", "Name"]
    assert c.learning.knows("Name") and not c.learning.knows("Tasks")
