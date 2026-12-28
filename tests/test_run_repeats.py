"""The memory arm repeats its own proven opening taps for the next record; what saves stays with the model."""
import pytest

from parity.journeys.controller import Controller
from parity.journeys.learned import RunLearning, website_order
from parity.models import Action, Observation, UiElement

SONGS = ("Harbor Lights", "Kettle", "Low Water", "Semaphore", "Slow Orbit")
STEPS = "\n".join(["Search for Harbor Lights", "Open Songs", "Select Harbor Lights", "Select Slow Orbit",
                   'Select Low Water (control "Row")', "Select Semaphore", "Select Kettle",
                   "Add selected 5 songs to a playlist -> website showed: Select a playlist:"])


def ui(*rows):
    return Observation("android", "app/.Main", "", tuple(
        UiElement(i, r[0], r[1], actions=("type", "click") if r[0] == "textbox" else ("click",))
        for i, r in enumerate(rows)), "")


def playlist(songs=SONGS):
    rows = [("button", "Play"), ("button", "Shuffle"), ("clickable", "Home"), ("clickable", "Download")]
    for song in songs:
        rows += [("clickable", song + " Someone"), ("clickable", "more button")]
    return ui(*rows)


MENU = ui(*(("clickable", n) for n in ("Play next", "Add to queue", "Rate", "Add to playlist", "Go to album")))


def chooser(count):
    mix = [("clickable", f"Gym Mix {count} tracks")] if count else []
    return ui(("clickable", "Four Stars Plus"), *mix, ("button", "Create"), ("button", "Cancel"))


NAME = ui(("textbox", "Playlist Name"), ("button", "Save"), ("button", "Cancel"))


def tap(obs, name, nth=0):
    return Action("click", "", element=[e.id for e in obs.elements if e.name == name][nth])


def more(song):
    return tap(playlist(), "more button", SONGS.index(song))


def go(learn, before, action, after, effect="changed", **kw):
    learn.observe(before, action, after, effect, True, **kw)


def first(learn, song="Harbor Lights"):
    go(learn, playlist(), more(song), MENU)
    go(learn, MENU, tap(MENU, "Add to playlist"), chooser(0))
    go(learn, chooser(0), tap(chooser(0), "Create"), NAME)
    go(learn, NAME, Action("type", "", element=0, text="Gym Mix"), NAME)
    go(learn, NAME, tap(NAME, "Save"), playlist())


def add(learn, song, count):
    go(learn, playlist(), more(song), MENU)
    go(learn, MENU, tap(MENU, "Add to playlist"), chooser(count))
    go(learn, chooser(count), tap(chooser(count), f"Gym Mix {count} tracks"), playlist())


def test_the_choice_that_opened_the_chooser_is_repeated_and_the_saving_tap_is_not():
    learn = RunLearning(steps=STEPS)
    first(learn)
    assert learn.repeat(playlist()) is None  # one record is not yet an order
    go(learn, playlist(), more("Slow Orbit"), MENU)
    item, _ = learn.repeat(MENU)
    assert item.name == "Add to playlist"
    go(learn, MENU, tap(MENU, item.name), chooser(1))
    assert learn.repeated and learn.repeat(chooser(1)) is None
    go(learn, chooser(1), tap(chooser(1), "Gym Mix 1 tracks"), playlist())
    item, _ = learn.repeat(playlist())
    assert playlist().elements[item.id - 1].name == "Low Water Someone"


def test_the_last_record_of_the_order_ends_it():
    learn = RunLearning(steps=STEPS)
    first(learn)
    for count, song in enumerate(("Slow Orbit", "Low Water", "Semaphore", "Kettle"), 1):
        add(learn, song, count)
    assert learn.repeat(playlist()) is None


def test_another_order_than_the_websites_is_left_to_the_model():
    learn = RunLearning(steps=STEPS)
    first(learn)
    add(learn, "Kettle", 1)
    assert learn.repeat(playlist()) is None
    assert RunLearning().order == []


def test_a_record_that_had_its_round_is_opened_for_something_else():
    learn = RunLearning(steps=STEPS)
    first(learn)
    add(learn, "Slow Orbit", 1)
    go(learn, playlist(), more("Harbor Lights"), MENU)
    assert learn.repeat(MENU) is None


def test_another_menu_another_list_or_an_unfinished_round_is_not_repeated():
    other = ui(*(("clickable", e.name) for e in MENU.elements), ("clickable", "Remove download"))
    learn = RunLearning(steps=STEPS)
    first(learn)
    go(learn, playlist(), more("Slow Orbit"), other)
    assert learn.repeat(other) is None

    elsewhere = ui(("clickable", "Library"), ("clickable", "Settings"), ("clickable", "Kettle Someone"), ("clickable", "more button"))
    learn = RunLearning(steps=STEPS)
    first(learn)
    go(learn, elsewhere, tap(elsewhere, "more button"), MENU)
    assert learn.repeat(MENU) is None

    learn = RunLearning(steps=STEPS)
    go(learn, playlist(), more("Harbor Lights"), MENU)
    go(learn, MENU, tap(MENU, "Add to playlist"), chooser(0))
    go(learn, chooser(0), Action("back", ""), MENU)
    go(learn, MENU, Action("back", ""), playlist())
    go(learn, playlist(), more("Slow Orbit"), MENU)
    assert learn.repeat(MENU) is None


@pytest.mark.parametrize("choice", ["Remove from playlist", "Delete"])
def test_a_destructive_choice_is_never_repeated(choice):
    menu = ui(("clickable", "Play next"), ("clickable", choice), ("clickable", "Rate"))
    confirm = ui(("button", "Confirm"), ("button", "Keep"))
    learn = RunLearning(steps=STEPS)
    go(learn, playlist(), more("Harbor Lights"), menu)
    go(learn, menu, tap(menu, choice), confirm)
    go(learn, confirm, tap(confirm, "Confirm"), playlist())
    go(learn, playlist(), more("Slow Orbit"), menu)
    assert learn.repeat(menu) is None


def test_a_choice_that_acted_at_once_is_not_repeated():
    learn = RunLearning(steps=STEPS)
    go(learn, playlist(), more("Harbor Lights"), MENU)
    go(learn, MENU, tap(MENU, "Play next"), playlist())
    go(learn, playlist(), more("Slow Orbit"), MENU)
    assert learn.repeat(MENU) is None


def test_a_repeat_that_shows_something_else_or_is_undone_ends_the_repeating():
    learn = RunLearning(steps=STEPS)
    first(learn)
    go(learn, playlist(), more("Slow Orbit"), MENU)
    learn.repeat(MENU)
    go(learn, MENU, tap(MENU, "Add to playlist"), ui(("clickable", "Sign in again"), ("clickable", "Later")))
    assert not learn.repeating

    learn = RunLearning(steps=STEPS)
    first(learn)
    go(learn, playlist(), more("Slow Orbit"), MENU)
    learn.repeat(MENU)
    go(learn, MENU, tap(MENU, "Add to playlist"), chooser(1))
    go(learn, chooser(1), Action("back", ""), MENU)
    assert not learn.repeating


def test_an_error_breaks_the_round():
    learn = RunLearning(steps=STEPS)
    first(learn)
    go(learn, playlist(), more("Slow Orbit"), MENU, error="the tap failed")
    assert learn.repeat(MENU) is None


def test_the_note_holds_the_last_record_only_and_no_wrong_turn():
    library = ui(*(("clickable", n) for n in ("Albums", "Artists", "Four Stars Plus", "See all", "Home")))
    downloads = ui(("button", "Search"), ("clickable", "Home"), ("clickable", "Library"))
    learn = RunLearning(steps=STEPS)
    go(learn, library, tap(library, "See all"), downloads)
    go(learn, downloads, tap(downloads, "Library"), library)
    go(learn, library, tap(library, "Four Stars Plus"), playlist())
    first(learn)
    note = learn.lines(playlist())[-1]
    assert "See all" not in note and note.endswith('tap "Create" -> type "Gym Mix" in "Playlist Name" -> tap "Save"')
    add(learn, "Slow Orbit", 1)
    assert learn.lines(playlist())[-1].endswith(
        'values): tap "more button" -> tap "Add to playlist" -> tap "Gym Mix 1 tracks"')


def test_the_order_comes_from_steps_done_the_same_way():
    assert website_order(STEPS) == [["harbor lights", "slow orbit", "low water", "semaphore", "kettle"]]
    assert website_order("Select A song\nSelect B song") == []


def run_controller(plan, variant="adaptive"):
    c = Controller("Put every song into the playlist 'Gym Mix'.", plan, variant)
    c.suspended = False
    screens = [(playlist(), more("Harbor Lights"), MENU), (MENU, tap(MENU, "Add to playlist"), chooser(0)),
               (chooser(0), tap(chooser(0), "Create"), NAME),
               (NAME, Action("type", "", element=0, text="Gym Mix"), NAME), (NAME, tap(NAME, "Save"), playlist()),
               (playlist(), more("Slow Orbit"), MENU)]
    for n, (before, action, after) in enumerate(screens, 1):
        c.prepare(before, False, "", n, 50, 900)
        c.observe(n, before, action, after, "", False, True)
    return c


PLAN = [dict(id="website-steps", operation="steps", strength="demonstrated", evidence_ids=["W1"], remedy=STEPS)]


def test_the_memory_arm_makes_the_tap_and_reports_it_as_its_own():
    c = run_controller(PLAN)
    _, audit, action = c.prepare(MENU, False, "", 7, 50, 900)
    assert action and MENU.element(action.element).name == "Add to playlist"
    assert audit["local"] and audit["selected"] == "own-run" and not audit["memory"]
    c.observe(7, MENU, action, chooser(1), "", False, True)
    assert c.execution.last_check == "matched"
    assert c.prepare(chooser(1), False, "", 8, 50, 900)[2] is None


def test_the_apk_alone_arm_and_setup_never_repeat():
    assert run_controller([]).prepare(MENU, False, "", 7, 50, 900)[2] is None
    assert run_controller(PLAN).prepare(MENU, True, "sign in", 7, 50, 900)[2] is None
