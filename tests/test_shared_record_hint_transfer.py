
from dataclasses import replace

from parity.journeys.controller import Controller
from parity.journeys.evidence import transition
from parity.journeys.guidance import Guide, bind_semantic_record
from parity.journeys.plan import compile_plan, public_events
from parity.models import Action, Observation, UiElement

GOAL = "Tag Project Notes as reviewed. Archive Project Notes."


def test_verified_visible_editor_compiles_and_binds_only_to_immediate_record_menu():
    web = Observation("web", "https://fixture.invalid/record/1", "Project Notes - Test",
                      (UiElement(1, "link", "label_outline Add a tag"),), "",
                      headings=("Project Notes create",))
    field = UiElement(2, "textbox", "You can add several tags, separated by a comma.",
                      actions=("type", "click"))
    opened = replace(web, elements=(*web.elements, field))
    event = transition(1, GOAL, web, Action("click", "", element=1), opened, "changed")
    compiled = compile_plan(None, GOAL, "webguide", public_events([event]), "test")
    assert compiled["available"]
    fact, = compiled["facts"]
    assert fact["operation"] == "tag-editor"
    article = Observation("android", "fixture/Record", "", (UiElement(3, "button", "More options"),),
                          "Project Notes")
    menu = replace(article, text="", elements=(UiElement(8, "option", "Manage tags"),
                                               UiElement(9, "option", "Share")))
    guide = Guide(GOAL, [fact], "guided")
    assert not bind_semantic_record(fact, menu)[0]
    guide.observe_record_menu(article, Action("click", "", element=3), menu, "changed", True)
    assert bind_semantic_record(fact, menu, guide.record_menu)[0].id == 8
    controller = Controller(GOAL, [fact])
    controller.observe(1, article, Action("click", "", element=3), menu, "", False, True)
    hint = str(controller.hint(menu))
    assert "[8]" in hint and "tag editor" in hint
    assert not bind_semantic_record(fact, replace(menu, location="fixture/Other"), guide.record_menu)[0]
    guide.observe_record_menu(menu, Action("click", "", element=9), menu, "unchanged", True)
    assert not bind_semantic_record(fact, menu, guide.record_menu)[0]


def test_record_switch_and_ambiguous_archive_controls_do_not_get_hints():
    web = Observation("web", "https://fixture.invalid/record/1", "Project Notes - Test",
                      (UiElement(1, "button", "done Mark as read"),), "",
                      headings=("Project Notes create",))
    after = replace(web, elements=(UiElement(1, "button", "unarchive Mark as unread"),))
    a = Action("click", "", element=1)
    event = transition(1, GOAL, web, a, after, "changed")
    fact, = compile_plan(None, GOAL, "webguide", public_events([event]), "test")["facts"]
    assert fact["operation"] == "archive-record"
    wrong = transition(1, GOAL, web, a, replace(after, location="https://fixture.invalid/record/2"), "changed")
    assert not compile_plan(None, GOAL, "webguide", public_events([wrong]), "test")["available"]
    android = Observation("android", "fixture/Record", "", (UiElement(5, "button", "Archive"),
                          UiElement(9, "button", "MARK AS READ")), "Project Notes")
    # Archive and Mark as read are not assumed equivalent: only the verified website label binds.
    assert bind_semantic_record(fact, android)[0].id == 9
    assert bind_semantic_record(fact, replace(android, elements=android.elements[:1]))[1] == "unmatched_control"
    duplicates = replace(android, elements=(UiElement(1, "button", "Mark as Read"), android.elements[1]))
    assert bind_semantic_record(fact, duplicates)[1] == "ambiguous_control"



def test_repeated_form_field_hint_requires_same_named_draft_and_no_blank_android_row():
    goal = "Create Lemon Rice in Dinner for two servings."
    name = UiElement(1, "textbox", "Name", value="Lemon Rice", actions=("type",))
    first = UiElement(2, "textbox", "Ingredients", value="private-ingredient", actions=("type",))
    add = UiElement(3, "button", "Add")
    web = Observation("web", "https://fixture.invalid/recipe/new", "", (name, first, add), "",
                      headings=("Creating new recipe",))
    blank = replace(first, id=4, value="")
    expanded = replace(web, elements=(*web.elements, blank))
    click = Action("click", "", element=3)
    event = transition(1, goal, web, click, expanded, "changed")
    plan = compile_plan(None, goal, "webguide", public_events([event]), "test")
    fact, = plan["facts"]
    assert fact["operation"] == "recipe-row"
    assert "private-ingredient" not in str(plan)
    changed_record = replace(expanded, elements=(replace(name,value="Other Recipe"), first, add, blank))
    assert not transition(1, goal, web, click, changed_record, "changed")["action"].get("semantic_change")
    android = replace(web, platform="android", elements=(name, first, replace(add, name="Add ingredient")))
    assert bind_semantic_record(fact, android, goal=goal)[0].id == 3
    assert not bind_semantic_record(fact, replace(android,elements=(*android.elements,blank)), goal=goal)[0]
    assert not bind_semantic_record(fact, replace(android,elements=(name,first,add)), goal=goal)[0]
