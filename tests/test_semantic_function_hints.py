"""Website functions reach the APK as hints even when the app exposes them differently.

The website's verified function is mapped to the same named record on Android, not its element one-to-one. A control id
is named only when it is the unique match or an indistinguishable duplicate. Wording follows the fact's own evidence."""
from dataclasses import replace

from parity.journeys.controller import Controller
from parity.journeys.evidence import transition
from parity.journeys.guidance import Guide
from parity.journeys.plan import compile_plan, public_events
from parity.models import Action, Observation, UiElement

GOAL = "Tag Project Notes reviewed. Archive Project Notes. Leave Other Notes unchanged."
RECORD = "project notes"


def fact(operation, step, remedy=None, record=RECORD):
    remedy = remedy or {"tag-editor": "Open the tag editor", "archive-record": "Mark as read"}[operation]
    return {"id": f"semantic-record:{operation}:{step}", "operation": operation, "strength": "demonstrated",
            "evidence_ids": [f"W{step}"], "remedy": remedy, "requirement": "", "record": record, "value": ""}


# The live Wallabag article: a toolbar Mark as Read and a footer MARK AS READ, tags only behind More options.
ARTICLE = Observation("android", "app/ReadArticleActivity", "app", (
    UiElement(0, "button", "Navigate up"), UiElement(1, "button", "Mark as Read"),
    UiElement(3, "button", "More options"), UiElement(9, "button", "MARK AS READ")), "Project Notes")
TAGGED = replace(ARTICLE, elements=(*ARTICLE.elements, UiElement(7, "clickable", "reviewed")))


def run(facts, screens, controller=None):
    """Prepare each screen and feed back a changed effect, as the live loop does. Return the hints in order."""
    controller = controller or Controller(GOAL, facts)
    hints = []
    for index, obs in enumerate(screens):
        ctx, audit, _ = controller.prepare(obs, False, "", index, 30, 60)
        hints.append((audit["reason"], audit["selected"], " ".join(ctx.hints)))
        after = screens[index + 1] if index + 1 < len(screens) else obs
        controller.observe(index, obs, Action("click", "", element=0), after, "", False, True)
    return hints


def no_control_ids(hint):
    return "[" not in hint


def test_function_hint_reaches_screen_without_a_single_control_and_never_directs_a_duplicate():
    tag, archive = fact("tag-editor", 5), fact("archive-record", 8)
    hints = run([tag, archive], [ARTICLE, TAGGED])
    (r1, s1, h1), (r2, s2, h2) = hints
    assert (r1, s1) == ("semantic_function", tag["id"])
    assert "opened this record's tag editor" in h1 and "before using Mark as read" in h1
    assert (r2, s2) == ("semantic_function", archive["id"])
    assert "used Mark as read on this record" in h2 and "after opening its tag editor" in h2
    # Two same-label controls are not proven interchangeable; zero matches do not prove the app shows it differently.
    for hint in (h1, h2):
        assert no_control_ids(hint) and "differently" not in hint and "equivalent for this record" in hint


def test_opened_but_not_saved_editor_is_worded_as_opening_only():
    web = Observation("web", "https://fixture.invalid/view/1", "Project Notes - Test",
                      (UiElement(1, "link", "label_outline Add a tag"),), "", headings=("Project Notes create",))
    field = UiElement(2, "textbox", "You can add several tags, separated by a comma.", actions=("type", "click"))
    opened = replace(web, elements=(*web.elements, field))
    # The editor opened; nothing was typed or saved, so no later event exists.
    event = transition(1, GOAL, web, Action("click", "", element=1), opened, "changed")
    compiled = compile_plan(None, GOAL, "webguide", public_events([event]), "test")
    only, = compiled["facts"]
    assert (only["operation"], only["remedy"]) == ("tag-editor", "Open the tag editor")
    (_, selected, hint), = run([only], [ARTICLE])
    assert selected == only["id"] and "opened this record's tag editor" in hint
    for claim in ("added", "saved", "edited", "editing", "tags were"):
        assert claim not in hint.casefold()


def test_reversed_order_states_demonstrated_order_without_inventing_a_saved_edit_prerequisite():
    archive, tag = fact("archive-record", 3), fact("tag-editor", 7)
    # Plan order deliberately contradicts the website order; the earlier website function is offered first.
    hints = run([tag, archive], [ARTICLE, TAGGED])
    (_, s1, h1), (_, s2, h2) = hints
    assert s1 == archive["id"] and "before opening its tag editor" in h1
    assert s2 == tag["id"] and "after using Mark as read" in h2
    for hint in (h1, h2):
        assert "saved" not in hint and "requested edits" not in hint


def test_archive_label_comes_from_verified_evidence_and_is_never_equated_with_mark_as_read():
    archive = fact("archive-record", 4, remedy="Archive")
    (_, selected, hint), = run([archive], [ARTICLE])
    assert selected == archive["id"]
    assert "used Archive on this record" in hint and "Mark as read" not in hint and no_control_ids(hint)
    # Even a single control is not asserted equivalent across Archive and Mark as read, in either direction.
    for remedy, label in (("Archive", "Mark as Read"), ("Mark as read", "Archive")):
        single = replace(ARTICLE, elements=(UiElement(0, "button", "Navigate up"), UiElement(5, "button", label)))
        (reason, _, hint), = run([fact("archive-record", 4, remedy=remedy)], [single])
        assert reason == "semantic_function" and "[5]" not in hint
    # Under its own verified label, a single control is the unique match.
    single = replace(ARTICLE, elements=(UiElement(0, "button", "Navigate up"), UiElement(5, "button", "Archive")))
    (reason, _, hint), = run([archive], [single])
    assert reason == "semantic_record" and "[5]" in hint


def test_unknown_function_evidence_gets_no_function_wording():
    odd = fact("archive-record", 4, remedy="Star")
    (reason, selected, hint), = run([odd], [ARTICLE])
    assert not selected and not hint


def test_earlier_unsupported_or_unhinted_function_never_starves_a_later_one():
    # An earlier same-record fact this guide cannot word or bind never blocks the later website function,
    # and the order sentence mentions only functions with verified wording.
    unsupported, archive = fact("tag-editor", 2, remedy="Edit labels"), fact("archive-record", 6)
    (_, selected, hint), = run([unsupported, archive], [ARTICLE])
    assert selected == archive["id"] and "tag" not in hint and "labels" not in hint
    # Hint exposure is not completion: the earlier function is offered first (website order), the later one next,
    # and neither hint asserts that the other finished.
    tag = fact("tag-editor", 2)
    hints = run([tag, fact("archive-record", 6)], [TAGGED, TAGGED])
    assert [s for _, s, _ in hints] == [tag["id"], "semantic-record:archive-record:6"]
    for _, _, hint in hints:
        assert not any(w in hint for w in ("saved", "completed", "finished", "done"))
    # An earlier function that the agent completed without any hint does not hold back the later one forever:
    # the earlier hint is spent once, never repeated, and the later one follows on the next screen.
    hints = run([tag, fact("archive-record", 6)], [TAGGED, TAGGED, TAGGED])
    assert [s for _, s, _ in hints] == [tag["id"], "semantic-record:archive-record:6", ""]


def test_same_instance_unhinted_earlier_function_does_not_hold_back_the_later_hint():
    # One live controller. The earlier same-record function is real on the website, but this guide never hints it:
    # the agent opened the tag editor itself (an untitled editor screen proves no record), and the earlier fact's
    # evidence is not one this guide can word. The old exposure gate would hold the archive hint back forever.
    earlier, archive = fact("tag-editor", 2, remedy="Edit labels"), fact("archive-record", 6)
    controller = Controller(GOAL, [earlier, archive])
    editor = replace(ARTICLE, text="", elements=(UiElement(4, "textbox", "Tags", actions=("type", "click")),
                                                 UiElement(5, "button", "Save")))
    hints = run([earlier, archive], [editor, TAGGED, TAGGED], controller)
    assert not any(k[0] == earlier["id"] and n for k, n in controller.guide.exposures.items())
    assert [s for _, s, _ in hints] == ["", archive["id"], ""]
    assert "saved" not in hints[1][2] and "tag" not in hints[1][2]


def test_function_hint_needs_the_same_named_record_and_is_given_once():
    tag = fact("tag-editor", 5)
    other = replace(ARTICLE, text="Other Notes")
    assert run([tag], [other])[0][1] == ""
    # Once given, the same function hint is not repeated on later screens of the record.
    assert [s for _, s, _ in run([tag], [ARTICLE, TAGGED])] == [tag["id"], ""]


def test_blank_replay_location_does_not_carry_a_menu_but_a_live_location_does():
    tag = fact("tag-editor", 5)
    menu = replace(ARTICLE, text="", elements=(UiElement(2, "option", "Manage tags"), UiElement(4, "option", "Share")))
    press = Action("click", "", element=3)
    live = Guide(GOAL, [tag], "adaptive")
    live.observe_record_menu(ARTICLE, press, menu, "changed", True)
    assert live.record_menu
    # ui.jsonl blanks the location for privacy. That replay cannot prove the same view, so no carry: a replay artifact.
    replayed = Guide(GOAL, [tag], "adaptive")
    replayed.observe_record_menu(replace(ARTICLE, location=""), press, replace(menu, location=""), "changed", True)
    assert replayed.record_menu is None


# Komga-shaped website: the record is named by the page title, the function is a menu item on that record's page.
READ_GOAL = "Create a read list 'Crossover Event' with Skyline #4 and Night Shift #2. Leave Skyline #3 alone."


def komga(title="Komga - Skyline #4", location="/book/1", items=("Analyze", "Add to read list", "Mark as read")):
    menu = tuple(UiElement(30 + i, "menuitem", name) for i, name in enumerate(items))
    page = Observation("web", location, title, (UiElement(1, "button", "More"),), "Skyline in Comics")
    return page, replace(page, elements=(*page.elements, *menu))


def menu_click(goal, before, after, label):
    target = next(e for e in before.elements if e.name == label)
    return transition(1, goal, before, Action("click", "", element=target.id), after, "changed")


def test_record_menu_function_from_a_titled_record_page_compiles_with_its_verified_label():
    page, opened = komga()
    dialog = replace(page, text="Add to read list Crossover Event CREATE")
    event = menu_click(READ_GOAL, opened, dialog, "Add to read list")
    assert event["action"]["semantic_change"] == {"control": "menu-function", "before": "menu", "after": "invoked"}
    assert event["action"]["semantic_record"] == "skyline 4"
    only, = compile_plan(None, READ_GOAL, "webguide", public_events([event]), "test")["facts"]
    assert (only["operation"], only["remedy"], only["record"]) == ("record-function", "Add to read list", "skyline 4")


def test_record_menu_function_abstains_without_proof():
    page, opened = komga()
    dialog = replace(page, text="Add to read list Crossover Event CREATE")
    cases = (
        # a value choice, not a function
        (READ_GOAL, opened, dialog, "Analyze"),
        # a function whose object the goal does not name
        ("Create a read list 'Crossover Event' with Skyline #4.", opened, dialog, "Mark as read"),
        # the page moved to another record
        (READ_GOAL, opened, replace(dialog, location="/book/2", title="Komga - Night Shift #2"), "Add to read list"),
        # the record is not named in the goal (found by a filter on the website)
        (READ_GOAL, komga(title="Komga - Nightwatch Annual")[1], dialog, "Add to read list"),
        # nothing changed on screen
        (READ_GOAL, opened, opened, "Add to read list"),
        # the same label twice in one menu
        (READ_GOAL, komga(items=("Add to read list", "Add to read list"))[1], dialog, "Add to read list"),
    )
    for goal, before, after, label in cases:
        event = menu_click(goal, before, after, label)
        facts = compile_plan(None, goal, "webguide", public_events([event] if event else []), "t")["facts"]
        assert not [f for f in facts if f["operation"] == "record-function"], label


def test_record_function_reaches_android_by_function_and_binds_only_its_verified_label():
    page, opened = komga()
    event = menu_click(READ_GOAL, opened, replace(page, text="dialog"), "Add to read list")
    fact, = compile_plan(None, READ_GOAL, "webguide", public_events([event]), "test")["facts"]
    book = Observation("android", "app/BookActivity", "app", (UiElement(2, "button", "More options"),
                       UiElement(3, "button", "Read")), "Skyline #4")
    controller = Controller(READ_GOAL, [fact])
    ctx, audit, _ = controller.prepare(book, False, "", 1, 30, 60)
    hint = " ".join(ctx.hints)
    assert audit["reason"] == "semantic_function"
    assert 'used "Add to read list" from this record\'s menu' in hint and "[" not in hint
    # The immediately observed overflow menu carries the record; only the exact verified label binds.
    menu = replace(book, text="", elements=(UiElement(8, "option", "Add to readlist"),
                                            UiElement(9, "option", "Add to read list")))
    controller.observe(1, book, Action("click", "", element=2), menu, "", False, True)
    _, audit, action = controller.prepare(menu, False, "", 2, 30, 60)
    assert audit["local"] and (action.type, action.element) == ("click", 9)  # opened by memory, not only hinted
    # Another record's screen gets nothing.
    other = Controller(READ_GOAL, [fact])
    ctx, audit, _ = other.prepare(replace(book, text="Skyline #3"), False, "", 1, 30, 60)
    assert not ctx.hints


def _label_list(rows):
    """A non-adapter list of plain labels with one toolbar control, as uiautomator dumps it."""
    def node(cls, text="", desc="", clickable=False, bounds="[0,0][1080,100]", children="", scrollable=False):
        return (f'<node class="{cls}" package="app" text="{text}" content-desc="{desc}" '
                f'clickable="{str(clickable).lower()}" enabled="true" focusable="false" '
                f'scrollable="{str(scrollable).lower()}" bounds="{bounds}">{children}</node>')
    body = "".join(node("android.widget.TextView", r, bounds=f"[0,{100 + 100 * i}][1080,{200 + 100 * i}]")
                   for i, r in enumerate(rows))
    return ('<hierarchy rotation="0">' + node("android.widget.FrameLayout", bounds="[0,0][1080,2000]", children=
            node("android.widget.Button", desc="Archive", clickable=True, bounds="[900,0][1080,100]")
            + node("android.view.View", scrollable=True, bounds="[0,100][1080,1900]", children=body)) + "</hierarchy>")


def test_parsed_list_starting_with_the_record_does_not_bind_when_another_named_record_is_listed():
    from parity.drivers.android_parse import parse_hierarchy

    archive = fact("archive-record", 8, remedy="Archive")
    listed = parse_hierarchy(_label_list(["Project Notes", "Other Notes"]), "app", "app/ListActivity")
    ctx, audit, _ = Controller(GOAL, [archive]).prepare(listed, False, "", 1, 30, 60)
    assert not ctx.hints and audit["reason"] == "no_matching_fact"
    # A true detail view (title then body text) still binds the unique verified control.
    detail = parse_hierarchy(_label_list(["Project Notes", "Synthetic body text."]), "app", "app/DetailActivity")
    ctx, audit, _ = Controller(GOAL, [archive]).prepare(detail, False, "", 1, 30, 60)
    assert audit["reason"] == "semantic_record" and "[0]" in " ".join(ctx.hints)
    # The verified menu carry is unchanged: an article titled by the record, then its overflow menu.
    tag = fact("tag-editor", 5)
    menu = replace(ARTICLE, text="", elements=(UiElement(2, "option", "Manage tags"), UiElement(4, "option", "Share")))
    guide = Guide(GOAL, [tag], "adaptive")
    guide.observe_record_menu(ARTICLE, Action("click", "", element=3), menu, "changed", True)
    assert guide.record_menu


# Komelia (2026-12-20, step 33 -> 34): the book page's menu opens from an unlabelled button, and its items are plain
# clickable elements, not menu items. The record still binds to that menu; an edit form opened the same way does not.
KOMELIA_BOOK = Observation("android", "komelia/.MainActivity", "komelia", (
    UiElement(0, "button", ""), UiElement(1, "button", ""), UiElement(2, "clickable", "Night Shift"),
    UiElement(3, "clickable", "Read"), UiElement(5, "clickable", "Download")),
    "Night Shift #2 | Book 2 · 24 pages | Size")
KOMELIA_MENU = Observation("android", "komelia/.MainActivity", "komelia", tuple(
    UiElement(i, "clickable", name) for i, name in enumerate(("Analyze", "Refresh metadata", "Add to read list", "Mark read"))), "")


def test_unlabelled_book_menu_keeps_the_record_and_binds_its_function():
    add = {"id": "semantic-record:record-function:ns2", "operation": "record-function", "strength": "demonstrated",
           "evidence_ids": ["W31"], "remedy": "Add to read list", "requirement": "", "record": "night shift 2", "value": ""}
    goal = "Create a read list 'Crossover Event' with the unread ones among Skyline #4 and Night Shift #2."
    guide = Guide(goal, [add], "adaptive")
    guide.observe_record_menu(KOMELIA_BOOK, Action("click", "", element=1), KOMELIA_MENU, "changed", True)
    assert guide.record_menu
    from parity.journeys.guidance import bind_semantic_record
    control, reason = bind_semantic_record(add, KOMELIA_MENU, guide.record_menu, goal)
    assert reason == "semantic_record" and control.name == "Add to read list"


def test_unlabelled_button_opening_a_form_or_a_page_carries_no_record():
    guide = Guide(READ_GOAL, [], "adaptive")
    form = replace(KOMELIA_MENU, elements=(UiElement(0, "textbox", "Title", actions=("type",)),
                                          UiElement(1, "clickable", "Save"), UiElement(2, "clickable", "Cancel")))
    guide.observe_record_menu(KOMELIA_BOOK, Action("click", "", element=1), form, "changed", True)
    assert guide.record_menu is None
    # Controls of the page behind are still there: a scrolled page or a tab, not a menu over the record.
    page = replace(KOMELIA_MENU, elements=(UiElement(0, "clickable", "Read"), UiElement(1, "clickable", "Analyze")))
    guide.observe_record_menu(KOMELIA_BOOK, Action("click", "", element=1), page, "changed", True)
    assert guide.record_menu is None
    # A labelled control is not an overflow opener.
    guide.observe_record_menu(KOMELIA_BOOK, Action("click", "", element=3), KOMELIA_MENU, "changed", True)
    assert guide.record_menu is None
