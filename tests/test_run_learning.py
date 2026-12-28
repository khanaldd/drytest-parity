"""The memory arm's two sources: everything the verified website run did, and what this run itself learned about
the app's screens. Nothing comes from another app run."""
from parity.journeys.controller import STEPS_HEADER, Controller
from parity.journeys.execution import WebsiteExecutor
from parity.journeys.guidance import Guide
from parity.journeys.learned import RunLearning
from parity.journeys.plan import WENT_BACK, compile_plan, extract, load_plan, website_source, website_steps
from parity.models import Action, Observation, UiElement

from test_website_route import GOAL, KOMGA, write_run

NAV = ("Libraries", "Home", "Search", "Settings")


def ui(*elements, headings=()):
    return Observation("android", "app/.Main", "", tuple(
        UiElement(i, role, name, value=value, where=where, actions=actions)
        for i, (role, name, value, where, actions) in enumerate(elements)), "", headings=headings)


def el(role, name="", value="", where="", actions=("click",)):
    return (role, name, value, where, actions)


def book(title, offset=0):
    """A book page: the series link, Read, two unlabelled buttons at the top (their position drifts) and navigation."""
    return ui(el("button", where=f"no label; top left, {27 + offset}% across, 5% down"),
              el("button", where=f"no label; top centre, {39 + offset}% across, 5% down"),
              el("clickable", title), el("clickable", "Read"), el("clickable", "Read incognito"),
              el("clickable", "Download"), *(el("clickable", n) for n in NAV))


MENU = ui(*(el("clickable", n) for n in ("Analyze", "Refresh metadata", "Add to read list", "Mark read")))
EDIT = ui(el("button", "Save"), el("clickable", "Authors"), el("clickable", "Tags"),
          el("textbox", "text field", actions=("type", "click")))


def click(i):
    return Action("click", "", element=i)


def learn_book_buttons():
    learn = RunLearning()
    learn.observe(book("Skyline"), click(1), EDIT, "changed", True)        # the wrong unlabelled button: an editor
    learn.observe(EDIT, Action("back", ""), book("Skyline"), "changed", True)  # straight back without using it
    learn.observe(book("Skyline"), click(0), MENU, "changed", True)        # the right one: the record's menu
    learn.observe(MENU, click(2), ui(el("textbox", "text field", actions=("type",))), "changed", True)
    return learn


def test_a_dead_end_and_the_menu_that_worked_are_named_by_id_on_the_next_record():
    lines = learn_book_buttons().lines(book("Night Shift", offset=7))  # another record, positions drifted
    assert lines[0].startswith("LEARNED IN THIS RUN")
    text = "\n".join(lines)
    assert '[0] opened a menu: Analyze, Refresh metadata, Add to read list, Mark read; this run then used "Add to read list"' in text
    assert "[1] opened a form" in text and "went straight back" in text


def test_lessons_stay_on_their_kind_of_screen():
    other = ui(el("button", where="no label; top left, 27% across, 5% down"), el("clickable", "Comics"),
               el("clickable", "Ongoing"), el("clickable", "6 books"), el("clickable", "Skyline #1"))
    assert learn_book_buttons().lines(other) == []


def test_an_unlabelled_back_arrow_also_ends_a_dead_end():
    learn = RunLearning()
    arrow = ui(el("button", where="no label; top left, 7% across, 3% down"), el("clickable", "Authors"),
               el("clickable", "Tags"), el("textbox", "text field", actions=("type", "click")))
    learn.observe(book("Skyline"), click(1), arrow, "changed", True)
    learn.observe(arrow, click(0), book("Skyline"), "changed", True)
    assert "went straight back" in "\n".join(learn.lines(book("Night Shift")))


def form(own="", foreign="", menu=False, transfer=False):
    names = ("Source account", "Destination account") if transfer else ("Own account", "Foreign account")
    rows = [el("button", where="no label; top centre, 55% across, 29% down"),
            el("textbox", names[0], own, actions=("type", "click")),
            el("textbox", names[1], foreign, actions=("type", "click")),
            el("textbox", "Transaction Title", actions=("type", "click")), el("clickable", "Category"),
            el("clickable", "Tags"), el("clickable", "Budget"), el("button", "Save"), el("button", "Back")]
    if menu:
        rows += [el("clickable", n) for n in ("Withdrawal", "Deposit", "Transfer")]
    return ui(*rows)


def test_a_choice_that_clears_filled_fields_is_remembered_with_its_menu():
    learn = RunLearning()
    learn.observe(form(), Action("type", "", element=1, text="Checking"), form(own="Checking"), "changed", True)
    learn.observe(form(own="Checking"), click(0), form(own="Checking", menu=True), "changed", True)  # drawn over the form
    learn.observe(form(own="Checking", menu=True), click(11), form(transfer=True), "changed", True)
    text = "\n".join(learn.lines(form()))
    assert '[0] opened a menu: Withdrawal, Deposit, Transfer; this run then used "Transfer"' in text
    assert 'Choosing "Transfer" on this form cleared Own account' in text and "make that choice first" in text


def test_the_saved_path_leaves_out_dead_ends_cleared_fields_and_picker_ok():
    learn = RunLearning()
    listing = ui(el("button", "Add Transaction"), el("clickable", "Checking"), el("clickable", "Savings"),
                 *(el("clickable", n) for n in NAV))
    picker = ui(el("clickable", "3"), el("clickable", "4"), el("button", "OK"), el("button", "Cancel"))
    learn.observe(listing, click(0), form(), "changed", True)
    learn.observe(form(), Action("type", "", element=1, text="Checking"), form(own="Checking"), "changed", True)
    learn.observe(form(own="Checking"), click(0), form(own="Checking", menu=True), "changed", True)
    learn.observe(form(own="Checking", menu=True), click(11), form(transfer=True), "changed", True)
    filled = form(own="Loan", foreign="Checking", transfer=True)
    learn.observe(form(transfer=True), Action("type", "", element=1, text="Loan"), form(own="Loan", transfer=True),
                  "changed", True)
    learn.observe(form(own="Loan", transfer=True), Action("type", "", element=2, text="Checking"), filled, "changed", True)
    learn.observe(filled, click(4), picker, "changed", True)
    learn.observe(picker, click(2), filled, "changed", True)  # OK in a picker is not a save
    learn.observe(filled, click(7), listing, "changed", True)
    path = next(line for line in learn.lines(listing) if line.startswith("Path that ended"))
    assert path.endswith('tap "Add Transaction" -> tap unlabelled button (top centre, 55% across, 29% down) -> '
                         'tap "Transfer" -> type "Loan" in "Source account" -> type "Checking" in "Destination account" '
                         '-> tap "Category" -> tap "OK" -> tap "Save"')
    assert '"Own account"' not in path


def test_secrets_are_never_repeated_in_the_path():
    learn = RunLearning()
    learn.observe(form(), Action("type", "", element=3, text="<<password>>"), form(), "changed", True)
    learn.observe(form(), click(7), ui(el("clickable", "Done"), el("clickable", "Home")), "changed", True)
    assert "<<" not in "\n".join(learn.lines(ui(el("clickable", "Done"), el("clickable", "Home"))))


def test_a_tap_that_did_nothing_is_named():
    learn = RunLearning()
    learn.observe(book("Skyline"), click(1), book("Skyline"), "unchanged", True)
    assert "[1] did nothing here." in learn.lines(book("Night Shift"))


def test_learning_is_off_without_website_memory_and_on_with_it(tmp_path):
    alone = Controller(GOAL, [])
    alone.suspended = False
    alone.observe(1, book("Skyline"), click(1), EDIT, "", False, True)
    alone.observe(2, EDIT, Action("back", ""), book("Skyline"), "", False, True)
    ctx, _ = alone.context(book("Night Shift"), False, "", 3, 10, 100)
    assert not alone.learning.enabled and not any("LEARNED IN THIS RUN" in line for line in ctx.run_lines)

    source = website_source(write_run(tmp_path / "web", KOMGA, saved={6, 10}))
    guided = Controller(GOAL, compile_plan(None, GOAL, "webguide", source, "id")["facts"])
    guided.observe(1, book("Skyline"), click(1), EDIT, "", False, True)
    guided.observe(2, EDIT, Action("back", ""), book("Skyline"), "", False, True)
    ctx, advice = guided.context(book("Night Shift"), False, "", 3, 10, 100)
    learned = next(line for line in ctx.run_lines if line.startswith("LEARNED IN THIS RUN"))
    assert "[1] opened a form" in learned
    # Learned lines come from this run, not from the website: they are not counted as website memory.
    assert advice["memory_chars"] < len("\n".join(ctx.run_lines))


def test_learning_never_records_setup_screens():
    controller = Controller(GOAL, [{"id": "website-steps", "operation": "steps", "strength": "demonstrated",
                                    "evidence_ids": ["W1"], "remedy": "Open Libraries"}])
    controller.observe(1, book("Skyline"), click(1), EDIT, "", False, True, setup=True)
    controller.observe(2, EDIT, Action("back", ""), book("Skyline"), "", False, True, setup=True)
    assert controller.learning.lessons == []


def test_website_steps_keep_every_step_value_and_save_but_not_failures(tmp_path):
    steps = [*KOMGA[:3], ("Press a broken control", "click", None, "failed"), *KOMGA[3:]]
    source = website_source(write_run(tmp_path / "web", steps, saved={7}, reached=((7, "list-created"),)))
    fact = website_steps(sorted(((k, e) for k, e in source.items() if not e.get("error")), key=lambda p: int(p[0][1:])))
    lines = fact.remedy.splitlines()
    # Detours are kept, marked as such.
    assert lines[0] == "Open Libraries" and lines[1] == "Cancel add library dialog" + WENT_BACK
    assert not any("broken" in line for line in lines)
    assert 'Type new read list name typing "Crossover Event"' in lines
    assert any(line.startswith("Create Crossover Event read list") and "[server saved a change]" in line
               and "[reached: list-created]" in line for line in lines)
    assert lines[-1] == "Turn to next page (x2)"


def test_website_steps_reach_the_agent_and_are_never_hints_or_local_actions(tmp_path):
    source = website_source(write_run(tmp_path / "web", KOMGA, saved={6, 10}))
    assert any(f.id == "website-steps" for f in extract(source, GOAL))
    data = compile_plan(None, GOAL, "webguide", source, "id")
    facts = load_plan(data, data["sha"], "id", "webguide", GOAL)
    steps = [f for f in facts if f["id"] == "website-steps"]
    assert steps and not WebsiteExecutor(GOAL, steps, "adaptive").plan
    controller = Controller(GOAL, facts)
    controller.suspended = False
    assert Guide(GOAL, steps, "adaptive").select(controller, book("Skyline"))["hint"] == ""
    ctx, advice = controller.context(book("Skyline"), False, "", 1, 10, 100)
    block = next(line for line in ctx.run_lines if line.startswith(STEPS_HEADER))
    assert "W1. Open Libraries" in block and 'W5. Type new read list name typing "Crossover Event"' in block
    assert advice["memory"] and advice["memory_chars"] >= len(block)
    ctx, _ = controller.context(book("Skyline"), True, "sign in", 1, 10, 100)
    assert not any(line.startswith(STEPS_HEADER) for line in ctx.run_lines)


def test_closing_a_menu_with_back_is_a_dead_end_not_a_use():
    learn = RunLearning()
    menu = ui(el("clickable", "Reorder"), el("clickable", "Delete"), el("button", "Back"))
    learn.observe(book("Skyline"), click(1), menu, "changed", True)
    learn.observe(menu, click(2), book("Skyline"), "changed", True)
    text = "\n".join(learn.lines(book("Night Shift")))
    assert "went straight back" in text and 'used "Back"' not in text


def test_back_that_leaves_the_menu_open_is_never_a_use():
    learn = RunLearning()
    menu = ui(el("clickable", "Reorder"), el("clickable", "Delete"), el("button", "Back"), el("clickable", "Step 1"))
    learn.observe(book("Skyline"), click(1), menu, "changed", True)
    learn.observe(menu, click(2), ui(el("clickable", "Reorder"), el("clickable", "Delete")), "changed", True)
    assert 'used "Back"' not in "\n".join(learn.lines(book("Night Shift")))


def test_a_tap_that_consumes_the_value_just_typed_is_not_a_reset():
    """Linkding's tag field (2026-12-20): typing a tag and tapping Add empties the field. Nothing was undone."""
    learn = RunLearning()
    tags = lambda value="": ui(el("textbox", "text field", value, actions=("type", "click")), el("button", "Save"),
                               el("clickable", "Add"), el("clickable", "Notes"), el("clickable", "Title"),
                               el("clickable", where="no label; bottom right, 70% across, 92% down"))
    learn.observe(tags(), Action("type", "", element=0, text="review"), tags("review"), "changed", True)
    learn.observe(tags("review"), click(5), tags(), "changed", True)
    assert not learn.resets and not any(line.startswith("Choosing") for line in learn.lines(tags()))


def test_leaving_the_form_by_an_unlabelled_save_is_not_a_reset():
    learn = RunLearning()
    edit = ui(el("textbox", "text field", "https://x.test/6", actions=("type", "click")),
              el("textbox", "text field", "Sample list", actions=("type", "click")),
              el("clickable", where="no label; bottom right, 70% across, 92% down"), *(el("clickable", n) for n in NAV))
    learn.observe(edit, click(2), ui(el("clickable", "Sample list"), el("clickable", "Archive bookmark"),
                                     *(el("clickable", n) for n in NAV)), "changed", True)
    assert not learn.resets


def test_backing_out_of_a_named_control_never_warns_against_it():
    learn = RunLearning()
    confirm = ui(el("clickable", "Create merge commit"), el("clickable", "Cancel"), el("clickable", "Squash"))
    page = ui(el("button", "Merge"), el("clickable", "Files"), el("clickable", "Commits"), *(el("clickable", n) for n in NAV))
    learn.observe(page, click(0), confirm, "changed", True)
    learn.observe(confirm, Action("back", ""), page, "changed", True)
    learn.observe(page, click(1), page, "unchanged", True)
    assert learn.lines(page) == []


def test_starting_a_new_entry_from_a_menu_is_not_a_reset():
    """Firefly: "Add Transaction" picked from a menu over a filled form opens a blank one. Nothing was reset."""
    learn = RunLearning()
    filled = form(own="Checking", foreign="Loan")
    over = ui(*[(e.role, e.name, e.value, e.where, e.actions) for e in filled.elements],
              el("clickable", "Add Transaction"), el("clickable", "Deposit"), el("clickable", "Withdrawal"))
    learn.observe(filled, click(0), over, "changed", True)
    learn.observe(over, click(9), form(), "changed", True)
    assert not learn.resets
