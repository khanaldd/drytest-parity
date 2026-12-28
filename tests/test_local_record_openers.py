"""Memory opens a record's tag editor or list chooser itself when it found the one matching control.

Live Wallabag, 2026-12-21: the hint named "Manage tags" exactly, twice, and the model still needed 5.5 s each time to
tap it. Opening an editor saves nothing. Everything that may write (archive, mark as read, Save) stays with the model."""
from dataclasses import replace

import pytest

from parity.journeys.controller import Controller
from parity.models import Action, Observation, UiElement

GOAL = "Tag Project Notes reviewed. Archive Project Notes. Leave Other Notes unchanged."
LIST_GOAL = "Create a read list 'Crossover Event' with Skyline #4 and Night Shift #2."


def fact(operation, step, remedy, record="project notes"):
    return {"id": f"semantic-record:{operation}:{step}", "operation": operation, "strength": "demonstrated",
            "evidence_ids": [f"W{step}"], "remedy": remedy, "requirement": "", "record": record, "value": ""}


TAG, ARCHIVE = fact("tag-editor", 5, "Open the tag editor"), fact("archive-record", 8, "Mark as read")
ARTICLE = Observation("android", "app/Read", "app", (UiElement(1, "button", "Mark as read"),
                      UiElement(3, "button", "More options")), "Project Notes")
MENU = replace(ARTICLE, text="", elements=(UiElement(0, "option", "Share"), UiElement(2, "option", "Manage tags"),
                                           UiElement(3, "option", "Delete")))
EDITOR = Observation("android", "app/Tags", "app", (
    UiElement(0, "textbox", "One or more (comma-separated) tags", actions=("type",)), UiElement(4, "button", "Save")),
    "Selected tags: | None | Manage tags")


def ask(c, obs):
    return c.prepare(obs, False, "", 1, 30, 60)[1:]


def do(c, before, element, after, performed=True):
    c.observe(1, before, Action("click", "", element=element), after, "", False, performed)


def at_menu(facts, goal=GOAL, article=ARTICLE, menu=MENU):
    c = Controller(goal, facts)
    ask(c, article)
    do(c, article, 3, menu)
    return c


def test_the_one_matching_control_is_opened_without_asking_the_model():
    c = at_menu([TAG, ARCHIVE])
    audit, action = ask(c, MENU)
    assert (action.type, action.element, audit["local"]) == ("click", 2, True)
    c.observe(1, MENU, action, EDITOR, "", False, True)
    assert c.execution.last_check == "matched"
    assert ask(c, EDITOR)[1] is None  # the tags and Save stay with the model
    # Opened once: coming back to the same menu is the model's decision.
    do(c, EDITOR, 4, ARTICLE)
    do(c, ARTICLE, 3, MENU)
    assert ask(c, MENU)[1] is None


def test_an_editor_the_model_opened_is_not_opened_again():
    c = at_menu([TAG, ARCHIVE])
    ask(c, MENU)
    do(c, MENU, 2, EDITOR)
    do(c, EDITOR, 4, ARTICLE)
    do(c, ARTICLE, 3, MENU)
    assert ask(c, MENU)[1] is None


def test_controls_that_may_save_at_once_stay_with_the_model():
    assert ask(Controller(GOAL, [ARCHIVE]), ARTICLE)[1] is None
    for label in ("Mark as read", "Archive", "Add to favorites", "Add to want to read", "Delete"):
        menu = replace(MENU, elements=(UiElement(0, "option", "Share"), UiElement(2, "option", label)))
        assert ask(at_menu([fact("record-function", 5, label)], menu=menu), menu)[1] is None, label


@pytest.mark.parametrize("menu", [
    replace(MENU, elements=(*MENU.elements, UiElement(7, "option", "Edit tags"))),  # two matching controls
    replace(MENU, elements=(UiElement(0, "option", "Share"), UiElement(2, "option", "Change title"))),  # none
    replace(MENU, elements=(*MENU.elements, UiElement(7, "textbox", "Title", actions=("type",)))),  # may hold a draft
])
def test_an_unclear_screen_stays_with_the_model(menu):
    assert ask(at_menu([TAG, ARCHIVE], menu=menu), menu)[1] is None


def test_another_record_another_order_or_another_edit_stays_with_the_model():
    assert ask(at_menu([TAG], article=replace(ARTICLE, text="Other Notes")), MENU)[1] is None
    # the website archived the record before it opened the tags
    assert ask(at_menu([dict(TAG, evidence_ids=["W9"]), ARCHIVE]), MENU)[1] is None
    # the goal also renames this record: the agent decides which edit comes first
    goal = "Rename Project Notes to Plan and tag it reviewed. Leave Other Notes unchanged."
    assert ask(at_menu([TAG], goal=goal), MENU)[1] is None


def test_a_tap_that_did_not_open_the_editor_is_not_confirmed_or_repeated():
    c = at_menu([TAG, ARCHIVE])
    _, action = ask(c, MENU)
    c.observe(1, MENU, action, replace(ARTICLE, text="Other Notes"), "", False, True)
    assert c.execution.last_check == "unconfirmed"
    do(c, ARTICLE, 3, MENU)
    assert ask(c, MENU)[1] is None


def test_the_read_list_chooser_opens_for_the_named_book_only():
    book = Observation("android", "app/Book", "app", (UiElement(3, "button", "More options"),), "Skyline #4")
    menu = replace(book, text="", elements=(UiElement(0, "option", "Analyze"), UiElement(2, "option", "Add to read list")))
    chooser = replace(book, text="Add to read list", elements=(UiElement(1, "textbox", "text field", actions=("type",)),))
    c = at_menu([fact("record-function", 5, "Add to read list", "skyline 4")], LIST_GOAL, book, menu)
    _, action = ask(c, menu)
    assert action and action.element == 2
    c.observe(1, menu, action, chooser, "", False, True)
    assert c.execution.last_check == "matched"
