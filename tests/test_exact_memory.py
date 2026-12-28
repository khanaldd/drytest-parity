"""The exact memory (guide.py): the website run's saving steps with their values, in order, and the tool's progress."""

import json

from parity.errors import EnvError
from parity.guide import Guide, derive_guide
from parity.models import RunRecord, StepRecord
from parity.stopping import DataWatch


def step(index, intent, kind, name=None, role="textbox", text=None, stored=None, location="/", changed=True):
    action = {"type": kind}
    if text is not None:
        action["text"] = text
    return StepRecord(index=index, intent=intent, action=action, target={"role": role, "name": name, "nth": 0}
                      if name else None, location=location, changed=changed, stored=stored)


def grocy_like_run():
    """The shape of the Grocy #758 website run of 2026-12-07: a product form, a purchase with detours."""
    return RunRecord(
        journey_id="new-product-buy", platform="web", goal="g", params={}, policy="llm", run_tag="f0ab06aa",
        status="completed", steps=[
            step(1, "Open Manage master data", "click", "Manage master data", role="link", stored={}),
            step(2, "Start adding a new product", "click", "Add", role="link", stored={}),
            step(3, "Enter the product name", "type", "Name", text="Test Product f0ab06aa", stored={}),
            step(4, "Set the location", "select", "Default location", role="select", text="Fridge", stored={}),
            step(5, "Set the stock unit", "select", "Quantity unit stock", role="select", text="Kilogramme",
                 stored={}),
            step(6, "Save the new product", "click", "Save & return to products", role="button",
                 stored={"product": 1}),
            step(7, "Go to Purchase", "click", "Purchase", role="link", stored={}),
            step(8, "Pick the product", "type", "Product", text="Test Pro", stored={}),
            step(9, "Open the calendar by mistake", "click", "Due date", role="button", stored={}),
            step(10, "Pick the product again", "type", "Product", text="Test Product f0ab06aa", stored={}),
            step(11, "Choose the suggestion", "click", "Test Product f0ab06aa", role="option", stored={}),
            step(12, "Enter the amount", "type", "Amount", text="2", stored={}),
            step(13, "Submit the purchase", "click", "OK", role="button", stored={"stock": 1}),
            step(14, "Check the stock overview", "click", "Stock overview", role="link", stored={}),
            StepRecord(index=15, intent="done", action={"type": "done", "reason": "shown"}, target=None,
                       location="/"),
        ])


def test_the_exact_memory_holds_only_the_saving_parts_with_their_last_values():
    guide = derive_guide(grocy_like_run())
    assert [part.stores for part in guide.parts] == [{"product": 1}, {"stock": 1}]
    first, second = guide.parts
    assert [(v.field, v.value) for v in first.values] == [
        ("Name", "Test Product {run_tag}"), ("Default location", "Fridge"), ("Quantity unit stock", "Kilogramme")]
    assert first.save == "Save & return to products"
    # "Test Pro" was replaced by the full name; the option chosen counts; the calendar detour leaves nothing.
    assert [(v.field, v.value) for v in second.values] == [
        ("Product", "Test Product {run_tag}"), ("choose", "Test Product {run_tag}"), ("Amount", "2")]
    assert second.save == "OK"
    # The way to each form: the links clicked since the part before. The calendar button (a detour) is no link, and
    # the check after the last save (Stock overview) belongs to no part.
    assert first.path == ["Manage master data", "Add"] and second.path == ["Purchase"]


def test_the_prompt_shows_the_parts_and_which_one_comes_now():
    guide = derive_guide(grocy_like_run())
    lines = guide.prompt_lines("full", {"run_tag": "1a2b3c4d"}, done=0)
    text = "\n".join(lines)
    # One short header: the rules for reading the parts are in the system prompt (2026-12-08).
    assert lines[0].startswith("EXACT STEPS FROM THE WEBSITE (2 parts, in order") and len(lines[0]) < 300
    # The part that comes now: what the website did in its own words (the saving step's intent), the way to it, the
    # values. A later part is only named: its way and values are shown when it comes now.
    assert 'Part 1 of 2: NOW: the website did "Save the new product"' in text
    assert 'Part 2 of 2: LATER: the website did "Submit the purchase"' in text
    assert '  - Name: "Test Product 1a2b3c4d"' in text
    assert '  - Amount: "2"' not in text and "Purchase" not in text.replace("Submit the purchase", "")
    assert ('  - the way to it on the website: "Manage master data" > "Add" (this app may name or place these '
            'differently)') in text
    assert '  - then the saving step (on the website: "Save & return to products")' in text
    # What the server shows afterwards is the test's to check: the agent is not told (2026-12-07).
    for hidden in ("server then shows", "+1 entry", "product +1", "stock +1", "changed"):
        assert hidden not in text
    for website_only in ("calendar", "Due date", "Stock overview", "Pages the website", "Avoid"):
        assert website_only not in text  # detours, checks, pages and the avoid list are left out
    later = "\n".join(guide.prompt_lines("full", {"run_tag": "1a2b3c4d"}, done=1))
    assert "Part 1 of 2: DONE. Do not do it again." in later
    assert '  - Amount: "2"' in later  # the part that comes now shows its values
    assert "Part 2 of 2: NOW" in later and "Name:" not in later
    assert guide.prompt_lines("none", {"run_tag": "x"}) == []
    assert guide.prompt_lines("local", {"run_tag": "x"}) == []  # the run's own memory only: nothing from the website
    assert guide.prompt_lines("raw", {"run_tag": "x"})[0] == "REFERENCE STEPS (from the web version)"


def test_the_now_parts_labels_are_marked_on_the_matching_elements():
    from helpers import element, screen

    guide = derive_guide(grocy_like_run())
    form = screen("new product", element(0, "button", "btn nav manage master data"), element(1, "textbox", "Name"),
                  element(2, "button", "Save"), element(3, "textbox", "Barcode"), element(4, "button", "OK"))
    marks = guide.marks(form, {"run_tag": "1a2b3c4d"}, done=0)
    assert marks == {0: 'website: "Manage master data"', 1: 'website field "Name": enter "Test Product 1a2b3c4d"',
                     2: 'website saved with "Save & return to products"'}  # every word of "Save" is in the label
    purchase = screen("purchase", element(0, "textbox", "Amount"), element(1, "link", "Purchase"))
    assert guide.marks(purchase, {"run_tag": "x"}, done=1) == {
        0: 'website field "Amount": enter "2"', 1: 'website: "Purchase"'}
    assert guide.marks(purchase, {"run_tag": "x"}, done=2) == {}  # every part done: nothing to mark


def test_progress_is_read_from_the_stored_data():
    guide = derive_guide(grocy_like_run())
    empty = {"product": {"status": 200, "data": []}, "stock": {"status": 200, "data": []}}
    made = {"product": {"status": 200, "data": [{"name": "P"}]}, "stock": {"status": 200, "data": []}}
    bought = {"product": {"status": 200, "data": [{"name": "P"}]}, "stock": {"status": 200, "data": [{"amount": 2000}]}}
    assert [guide.parts_done(empty, now) for now in (empty, made, bought)] == [0, 1, 2]


def test_the_exact_memory_survives_saving_and_loading():
    guide = derive_guide(grocy_like_run())
    again = Guide.from_dict(json.loads(json.dumps(guide.to_dict())))
    assert again.parts == guide.parts
    old = {key: value for key, value in guide.to_dict().items() if key != "parts"}
    assert Guide.from_dict(old).parts == []  # a memory saved before 2026-12-07 has no parts: the old prompt applies
    pathless = guide.to_dict()
    for part in pathless["parts"]:
        del part["path"]
    assert [part.path for part in Guide.from_dict(pathless).parts] == [[], []]  # parts saved before paths existed


def test_a_run_without_stored_readings_gives_no_parts():
    run = grocy_like_run()
    for item in run.steps:
        item.stored = None
    assert derive_guide(run).parts == []


def test_the_data_watch_records_each_step_and_ends_at_the_websites_change():
    readings = iter([{"bills": {"status": 200, "data": []}},
                     {"bills": {"status": 200, "data": [{"comment": None}]}}])
    before = {"bills": {"status": 200, "data": []}}
    watch = DataWatch(lambda: next(readings), before, {"bills": 1})
    assert watch.after_step() == ({}, None)
    assert watch.after_step() == ({"bills": 1}, "bills +1 entry")

    def broken():
        raise EnvError("server not reachable")

    assert DataWatch(broken, before, {"bills": 1}).after_step() == (None, None)


def _reads(*states):
    items = iter(states)
    return lambda: next(items)


def s(**probes):
    return {name: {"status": 200, "data": data} for name, data in probes.items()}


def test_a_thing_made_and_then_changed_is_followed_part_by_part():
    # qBitController: the website adds the torrent (+1), then sets its share ratio (changed). The run must not end
    # after the add, or the ratio step (where the bug is) would never be tried.
    before = s(torrents=[])
    added, limited = s(torrents=[{"ratio": -2}]), s(torrents=[{"ratio": 2}])
    watch = DataWatch(_reads(added, added, limited), before, parts=[{"torrents": 1}, {"torrents": None}])
    assert watch.after_step() == ({"torrents": 1}, None) and watch.done == 1
    assert watch.after_step() == ({}, None) and watch.done == 1  # the ratio not stored (the bug): the run goes on
    assert watch.after_step() == ({"torrents": None}, "torrents +1 entry; torrents changed") and watch.done == 2


def test_two_parts_made_in_one_step_are_both_found():
    before = s(product=[], stock=[])
    both = s(product=[{"name": "P"}], stock=[{"amount": 2}])
    watch = DataWatch(_reads(both), before, parts=[{"product": 1}, {"stock": 1}])
    assert watch.after_step()[1] == "product +1 entry; stock +1 entry" and watch.done == 2


def test_without_parts_the_net_change_decides():
    watch = DataWatch(_reads(s(bills=[{"x": 1}])), s(bills=[]), wanted={"bills": 1})
    assert watch.after_step() == ({"bills": 1}, "bills +1 entry")


def test_lists_that_appear_with_their_parent_are_counted_from_nothing():
    # GitNex, blank (2026-12-07): before the repository exists its milestones and issues cannot be read (404, no
    # data). Creating it makes them readable and empty, which is no change of theirs; the milestone made next is +1.
    missing = {"status": 404, "data": None}
    before = {"repo": missing, "milestones": missing, "issues": missing}
    made = s(repo={"name": "release-x"}, milestones=[], issues=[])
    milestone = s(repo={"name": "release-x"}, milestones=[{"title": "v2.0"}], issues=[])
    issue = s(repo={"name": "release-x"}, milestones=[{"title": "v2.0"}], issues=[{"title": "Notes"}])
    website = DataWatch(_reads(made, milestone, issue), before)
    assert [website.after_step()[0] for _ in range(3)] == [{"repo": None}, {"milestones": 1}, {"issues": 1}]
    parts = [{"repo": None}, {"milestones": 1}, {"issues": 1}]
    app = DataWatch(_reads(made, made, milestone, issue), before, parts=parts)
    assert app.after_step() == ({"repo": None}, None) and app.done == 1
    assert app.after_step() == ({}, None) and app.done == 1
    assert app.after_step() == ({"milestones": 1}, None) and app.done == 2
    assert app.after_step() == ({"issues": 1}, "repo changed; milestones +1 entry; issues +1 entry") and app.done == 3


def test_the_way_to_a_form_drops_the_websites_back_and_forth():
    from parity.guide import _way

    way = []
    for label in ("Issues", "Pull requests", "Issues", "Milestones", "New milestone"):
        way = _way(way, label)
    assert way == ["Issues", "Milestones", "New milestone"]


def test_links_named_after_their_address_are_left_out_of_the_way():
    # Komga and Forgejo, 2026-12-07: links without text are named 'link to /book/0SF8RX7N558BX', 'link to /repo/create'.
    run = RunRecord(journey_id="j", platform="web", goal="g", params={}, policy="llm", run_tag="", status="completed",
                    steps=[step(1, "open the book", "click", "link to /book/0SF8RX7N558BX", role="link", stored={}),
                           step(2, "go to the series", "click", "Seed series", role="link", stored={}),
                           step(3, "read", "click", "READ", role="link", stored={"in_progress": 1})])
    assert derive_guide(run).parts[0].path == ["Seed series"]


def test_progress_spec_marks_a_part_saved_by_a_key_press_only_when_the_website_pressed_a_key():
    guide = derive_guide(grocy_like_run())
    spec = guide.progress_spec({"run_tag": "1a2b3c4d"})
    assert [part.key_save for part in spec] == [False, False]  # the website saved both parts with a button
    assert spec[0].values[0] == "Test Product 1a2b3c4d" and spec[0].save == "Save & return to products"


def typed(index, intent, name, text, enter=False, stored=None):
    record = step(index, intent, "type", name, text=text, stored=stored)
    if enter:
        record.action["submit"] = True
    return record


def recipe_run():
    """nccookbook #118: three ingredients and three instructions typed into one box each, Enter after every one."""
    return RunRecord(
        journey_id="create-recipe", platform="web", goal="g", params={}, policy="llm", run_tag="bfb588b1",
        status="completed", steps=[
            typed(1, "Enter the name", "Name", "Pancakes bfb588b1"),
            typed(2, "First ingredient", "Ingredients", "200 g flour", enter=True),
            typed(3, "Second ingredient", "Ingredients", "2 eggs", enter=True),
            typed(4, "Third ingredient", "Ingredients", "300 ml milk", enter=True),
            typed(5, "First instruction", "Instructions", "Mix the flour and the eggs", enter=True),
            typed(6, "Second instruction", "Instructions", "Whisk in the milk", enter=True),
            typed(7, "Third instruction", "Instructions", "Fry the batter in a hot pan", enter=True),
            step(8, "Save the recipe", "click", "Save changes", role="button", stored={"recipes": 1}),
        ])


def test_a_list_keeps_every_value_not_only_the_last():
    guide = derive_guide(recipe_run())
    values = [(v.field, v.value) for v in guide.parts[0].values]
    assert values == [("Name", "Pancakes {run_tag}"),
                      ("Ingredients", "200 g flour"), ("Ingredients", "2 eggs"), ("Ingredients", "300 ml milk"),
                      ("Instructions", "Mix the flour and the eggs"), ("Instructions", "Whisk in the milk"),
                      ("Instructions", "Fry the batter in a hot pan")]
    text = "\n".join(guide.prompt_lines("full", {"run_tag": "1a2b3c4d"}, done=0))
    assert text.count("Ingredients:") == 3 and "300 ml milk" in text and "200 g flour" in text
    # The memory survives saving and loading, and the progress tracker expects all of the values.
    again = Guide.from_dict(json.loads(json.dumps(guide.to_dict())))
    assert again.parts == guide.parts
    assert len(guide.progress_spec({"run_tag": "x"})[0].values) == 7


def test_a_list_is_one_mark_with_all_its_values_in_order():
    from helpers import element, screen

    guide = derive_guide(recipe_run())
    form = screen("new recipe", element(0, "textbox", "Ingredients"), element(1, "textbox", "Name"))
    marks = guide.marks(form, {"run_tag": "x"}, done=0)
    assert marks[0] == 'website field "Ingredients": enter "200 g flour", then "2 eggs", then "300 ml milk"'


def test_a_search_typed_again_with_enter_is_still_one_value():
    record = RunRecord(
        journey_id="j", platform="web", goal="g", params={}, policy="llm", run_tag="ab12cd34", status="completed", steps=[
            typed(1, "Search", "Product", "Test Pro", enter=True),
            typed(2, "Search again", "Product", "Test Product ab12cd34", enter=True),  # a refinement of the first
            typed(3, "Same value again", "Product", "Test Product ab12cd34", enter=True),
            step(4, "Save", "click", "OK", role="button", stored={"stock": 1}),
        ])
    values = [(v.field, v.value) for v in derive_guide(record).parts[0].values]
    assert values == [("Product", "Test Product {run_tag}")]


def test_a_field_typed_without_enter_is_replaced_as_before():
    record = RunRecord(
        journey_id="j", platform="web", goal="g", params={}, policy="llm", run_tag="t", status="completed", steps=[
            typed(1, "Amount", "Amount", "1"), typed(2, "Amount corrected", "Amount", "2"),
            typed(3, "Note", "Note", "first", enter=True), typed(4, "Note corrected", "Note", "second"),
            step(5, "Save", "click", "OK", role="button", stored={"stock": 1}),
        ])
    values = [(v.field, v.value) for v in derive_guide(record).parts[0].values]
    assert values == [("Amount", "2"), ("Note", "second")]


def ultrasonic_like_run():
    """Ultrasonic #528: sign-in fields and the playlist's name typed, then the saving step 'ADD'."""
    return RunRecord(
        journey_id="queue-to-playlist", platform="web", goal="g", params={}, policy="llm", run_tag="d9465a93",
        status="completed", steps=[
            step(1, "Open the album", "click", "First Album", role="link", stored={}),
            typed(2, "Username", "Username", "tester"),
            typed(3, "Password", "Password", "<<password>>"),
            typed(4, "Playlist name", "Name", "Road trip d9465a93"),
            step(5, "Add the songs", "click", "ADD", role="button", stored={"playlists": 1}),
        ])


ULTRASONIC_GOAL = ("Sign in to the music server http://10.0.2.2:9236 as the user 'tester' with the password <<password>>. "
                   "Then make a new playlist named 'Road trip d9465a93' with these four songs. Start at 'First Album'.")


def test_with_the_goal_the_memory_does_not_repeat_what_the_goal_says():
    guide = derive_guide(ultrasonic_like_run())
    variables = {"run_tag": "d9465a93"}
    without = "\n".join(guide.prompt_lines("full", variables, done=0))
    assert '"Road trip d9465a93"' in without and "First Album" in without and '"ADD"' in without  # as before
    lean = "\n".join(guide.prompt_lines("full", variables, done=0, goal=ULTRASONIC_GOAL))
    # Every value, the way to the form and the saving control's name are the goal's or the website's own: not given.
    for repeated in ("Road trip", "Username", "Password", "tester", "First Album", "ADD", "saving step", "the way to it"):
        assert repeated not in lean
    assert lean.startswith("EXACT STEPS FROM THE WEBSITE (1 part") and "Part 1 of 1: NOW: the website did" in lean
    assert len(lean) < len(without) * 0.6


def test_what_the_goal_does_not_say_is_still_given():
    guide = derive_guide(ultrasonic_like_run())
    short_goal = "Make a new playlist and sign in as the user 'tester'."
    lean = "\n".join(guide.prompt_lines("full", {"run_tag": "d9465a93"}, done=0, goal=short_goal))
    assert '  - Name: "Road trip d9465a93"' in lean and '  - Password: "<<password>>"' in lean
    assert "tester" not in lean.split("NOW")[1].replace('the website did', '')  # the goal has the username


def test_a_value_is_in_the_goal_only_as_whole_words():
    from parity.guide import _in_goal

    assert _in_goal("a recipe for 4 servings", "4") and not _in_goal("order d9465a93", "4")
    assert _in_goal("named 'Road trip x1'", "Road trip x1") and not _in_goal("named 'Road trips'", "Road trip")
    assert not _in_goal("anything", "") and not _in_goal("anything", "  ")


def test_a_field_is_marked_only_on_a_box_of_the_same_name_and_not_when_the_goal_has_the_value():
    from helpers import element, screen

    guide = derive_guide(ultrasonic_like_run())
    form = screen("add server", element(0, "button", "Navigate up"), element(1, "textbox", "Name"),
                  element(2, "textbox", "Password"), element(3, "button", "Show password"),
                  element(4, "clickable", "Force plain password authentication"), element(5, "button", "SAVE"))
    # Without the goal: Password is marked on its own box only (it was on three elements by words), Name on its box.
    plain = guide.marks(form, {"run_tag": "d9465a93"}, done=0)
    assert set(plain) == {1, 2} and 'enter "<<password>>"' in plain[2]
    # With the goal that states the values, no field is marked: the goal gives them with their context.
    assert guide.marks(form, {"run_tag": "d9465a93"}, done=0, goal=ULTRASONIC_GOAL) == {}
    # A button that has the field's words is not the field.
    assert 3 not in plain and 4 not in plain


def test_the_website_agents_clause_naming_its_control_is_left_out_with_the_goal():
    from parity.guide import _without_control

    assert _without_control("Save the recipe by clicking the Save changes button") == "Save the recipe"
    assert _without_control("Confirm adding the selected songs to the new playlist.") == (
        "Confirm adding the selected songs to the new playlist.")
    assert _without_control("Submit the form using the green button.") == "Submit the form"
    assert _without_control("by clicking OK") == "by clicking OK"  # nothing would be left: kept as it was
    record = recipe_run()
    record.steps[-1].intent = "Save the recipe by clicking the Save changes button"
    text = "\n".join(derive_guide(record).prompt_lines("full", {"run_tag": "x"}, done=0, goal="Save the recipe."))
    assert 'the website did "Save the recipe"' in text and "Save changes" not in text
