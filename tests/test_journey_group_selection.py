from dataclasses import replace

from parity.journeys.controller import Controller
from parity.journeys.evidence import transition
from parity.journeys.plan import compile_plan
from parity.models import Action, Observation, UiElement


def click(item, checked):
    return UiElement(item, "checkbox", "Row" if item else "", checked=checked)


def selection(before, after):
    return transition(1, "Tag every unread bookmark", before, Action("click", "select", element=0),
                      after, "selected")["action"]


def test_master_tap_requires_several_other_controls_to_change_together():
    view = Observation("web", "", "", (click(0, False), click(2, False), click(4, False)), "")
    after = replace(view, elements=(click(0, True), click(3, True), click(5, True)))
    assert selection(view, after)["selected_group"] is True
    for bad in ((click(0, True), click(2, True), click(4, False)), (click(0, True), click(2, True)),
                (click(0, True), click(2, True), click(4, True), click(6, True))):
        assert not selection(view, replace(after, elements=bad)).get("selected_group")
    assert not selection(replace(view, elements=(click(0, False), click(2, True), click(4, True))), after).get("selected_group")


def compile_steps(goal, actions):
    events = {f"W{i}":dict(context="bookmarks", action=a, outcome="changed", before=dict(area="bookmarks"),
                           after=dict(area="bookmarks")) for i,a in enumerate(actions, 1)}
    return compile_plan(None, goal, "webguide", events, "run")["facts"]


def test_matched_group_and_confirm_reach_eligible_android_filter():
    select = dict(kind="click", target="", checked_now=True, multi_checked=False, selected_group=True)
    batch = dict(kind="click", target="Bulk edit")
    tags = dict(kind="select", option="Add tags")
    read = dict(kind="select", option="Mark as read")
    confirm = dict(kind="click", target="Confirm")
    filtered = dict(kind="click", target="Untagged")
    goal = "Tag every untagged bookmark."
    proof = [filtered, batch, select, tags, confirm]
    facts = compile_steps(goal, proof)
    assert [f for f in facts if f["id"] == "empty-tags"]
    for incomplete in (proof[1:], proof[:-1], [filtered,batch,dict(select,selected_group=False),tags,confirm],
                       [filtered,batch,select,dict(select,checked_now=False,selected_group=False),tags,confirm]):
        assert not any(f["id"]=="empty-tags" for f in compile_steps(goal, incomplete))
    review = "Mark every unread bookmark read and add a tag to each."
    pair = compile_steps(review,[batch,select,tags,confirm,select,read,confirm])
    assert any(f["id"]=="tag-before-read" for f in pair)
    typed = dict(kind="type", target="Tag names...", input="done")
    goal_with_tag = "Tag every unread bookmark with 'done' and mark each read."
    actions = [batch,select,tags,typed,confirm,select,read,confirm]
    tag = next(f for f in compile_steps(goal_with_tag, actions) if f["id"] == "tag-before-read")
    assert tag["value"] == "done" and "W4" in tag["evidence_ids"]
    assert not any(f.get("value") for f in compile_steps(review, actions))
    menu = Observation("android", "", "", (UiElement(7, "button", "All"), UiElement(3,"button","Untagged"),
                                             UiElement(91,"button","Read Later")), "Menu")
    for g, p, expected in ((goal,facts,3), (review,pair,91)):
        c = Controller(g,p)
        assert c.prepare(menu,False,"",1,99,1700)[2].element == expected
        assert not Controller(g).prepare(menu,False,"",1,99,1700)[2]
        assert not Controller(g,p).prepare(menu,True,"",1,99,1700)[2]
