"""The website memory says what to reach and how the website did it, without the website's own mechanics.

The step sequences are taken from verified website runs of 2026-12-20/21."""
from parity.journeys.plan import NO_CHANGE, WENT_BACK, website_route, website_steps


def view(heading="", messages=(), fields=()):
    return dict(area="other", headings=[heading] if heading else [], messages=list(messages), rows=[],
                fields=[dict(field=f, value="") for f in fields])


def run(*steps):
    """Each step: (intent, kind) and options: target, typed, saved, milestone, before, after, outcome, action extras."""
    events = []
    for n, (intent, kind, *rest) in enumerate(steps, 1):
        o = dict(rest[0]) if rest else {}
        events.append((f"W{n}", dict(
            context=o.get("context", "other"), outcome=o.get("outcome", "changed"), error=False,
            action=dict(kind=kind, target=o.get("target", ""), **o.get("action", {})),
            before=o.get("before", view()), after=o.get("after", view()),
            route=dict(intent=intent, typed=o.get("typed", ""), saved=o.get("saved", False),
                       milestone=o.get("milestone", "")))))
    return events


def steps(*items):
    return website_steps(run(*items)).remedy.splitlines()


DOWN = dict(action=dict(key="ArrowDown"))


def test_picking_from_a_website_list_is_one_entry_and_one_choice():
    assert steps(("Enter Pasta product for inventory", "type", dict(typed="Pasta")),
                 ("Show Pasta search results", "press", DOWN),
                 ("Re-enter Pasta product", "type", dict(typed="Pasta")),
                 ("Wait for Pasta results", "wait", dict(outcome="unchanged")),
                 ("Highlight Pasta result", "press", DOWN),
                 ("Select Pasta from results", "click", dict(target="Pasta")),
                 ("Save Pasta inventory at 0", "click", dict(saved=True))) == [
        "Enter Pasta product", "Select Pasta from results", "Save Pasta inventory at 0 [server saved a change]"]


def test_a_tap_on_a_field_is_merged_into_its_entry_and_keeps_the_field_name():
    assert steps(("Click Amount", "click", dict(target="Amount")), ("Enter 23.50", "type", dict(typed="23.50")),
                 ("Click Mia split field", "click"), ("Set Mia split to 8", "type", dict(typed="8")),
                 ("Click Tom split", "click"), ("Enter 2", "type", dict(typed="2"))) == [
        'Enter 23.50 (control "Amount")', "Set Mia split to 8", 'Enter 2 (control "Tom split")']


def test_a_choice_or_a_button_before_an_entry_is_not_a_field_tap():
    # Tandoor names the next field after the recipe just chosen, so both steps report the same control.
    kept = steps(("Select Spinach quiche", "click", dict(target="Spinach quiche")),
                 ("Set meal type to Dinner", "type", dict(target="Spinach quiche", typed="Dinner")),
                 ("Click add button to create new recipe book", "click"),
                 ("Enter new book name Batch Cooking", "type", dict(typed="Batch Cooking")))
    assert kept[0] == "Select Spinach quiche" and "Click add button to create new recipe book" in kept


def test_the_same_value_for_two_records_stays_two_entries():
    assert len(steps(("Set Mia split to 2", "type", dict(typed="2")), ("Set Tom split to 2", "type", dict(typed="2")),
                     ("Save", "click", dict(saved=True)))) == 3


def test_an_item_ticked_again_is_ticked_once_and_other_items_stay():
    assert steps(("Tick Eggs as bought", "click"), ("Mark Eggs as done", "click"),
                 ("Tick off Eggs item", "click", dict(saved=True)),
                 ("Tick off Spinach item", "click", dict(saved=True))) == [
        "Tick off Eggs item [server saved a change]", "Tick off Spinach item [server saved a change]"]


def test_two_saved_changes_of_the_same_kind_are_never_merged():
    lines = steps(("Tick off Eggs", "click", dict(saved=True)), ("Mark Eggs item done", "click", dict(saved=True)))
    assert len(lines) == 2


def test_a_wait_hands_its_save_and_milestone_to_the_step_it_waited_for():
    assert steps(("Confirm squash merge", "click", dict(saved=True)),
                 ("Wait for merge result", "wait", dict(saved=True, milestone="merged"))) == [
        "Confirm squash merge [server saved a change] [reached: merged]"]


def test_a_round_trip_that_saved_nothing_is_marked_and_the_way_before_it_is_not():
    overview, entries, edit = view("Stock overview"), view("Stock entries"), view("Edit stock entry")
    lines = steps(("Open stock overview", "click", dict(after=overview)),
                  ("Open stock entries", "click", dict(before=overview, after=entries)),
                  ("Open milk stock entry", "click", dict(before=entries, after=edit)),
                  ("Return to stock overview", "click", dict(before=edit, after=overview)),
                  ("Open Consume", "click", dict(before=overview, after=view("Consume"))))
    assert [WENT_BACK in line for line in lines] == [False, True, True, True, False]


def test_a_return_after_a_choice_or_a_save_is_not_a_detour():
    form, picker = view("Add expense"), view("Category")
    chosen = steps(("Open category picker", "click", dict(before=form, after=picker)),
                   ("Select Groceries category", "click", dict(before=picker, after=picker)),
                   ("Return to the expense", "click", dict(before=picker, after=form)))
    assert not any(WENT_BACK in line for line in chosen)
    # Tandoor tan-b: "nothing saved" here would invite a second plan for the same meal.
    saved = steps(("Create Chili Prep plan", "click", dict(saved=True)), ("Close Chili meal plan dialog", "click"),
                  ("Close meal plan dialog with X", "click"))
    assert not any(WENT_BACK in line for line in saved)


def test_only_a_save_that_neither_server_nor_website_confirmed_is_marked():
    lines = steps(("Save merge settings", "click"), ("Open PR #4", "click"),
                  ("Save Batch Cooking", "click", dict(after=view(messages=["Updated"]))), ("Open Meal Plan", "click"),
                  ("Save title", "click"), ("Open list", "click", dict(saved=True)))
    assert [NO_CHANGE in line for line in lines] == [True, False, False, False, False, False]


def test_results_hold_every_value_of_a_long_form_and_the_records_but_no_navigation():
    goal = "Merge pull request #4 and file the letter of Lakeside Bank."
    events = run(("Open Documents", "click"), ("Enter correspondent Lakeside Bank", "type", dict(typed="Lakeside Bank")),
                 ("Enter document type", "type", dict(typed="Statement")), ("Select it", "click"),
                 ("Set document title", "type", dict(typed="Lakeside Bank - 2025-04")), ("Set date", "click"),
                 ("Remove inbox tag", "click"), ("Save and go to next", "click", dict(saved=True)),
                 ("Open settings", "click"), ("Set default merge to squash", "click"), ("Save merge settings", "click"),
                 ("Open PR #4", "click"), ("Confirm merge", "click", dict(saved=True)))
    first, second = website_route(events, goal).remedy.splitlines()
    assert all(v in first for v in ("Lakeside Bank", '"Statement"', "2025-04", "Remove inbox tag"))
    assert "Open Documents" not in first
    assert second == "Open PR #4 -> Confirm merge"
