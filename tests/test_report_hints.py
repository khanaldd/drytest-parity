"""The hint sheet of report mode: what the app is told about the task, and never what should come out of it."""
import json
from types import SimpleNamespace

import pytest

from parity import report_hints
from parity.errors import PolicyError
from parity.llm_openai import reply_format_instructions
from parity.models import RunRecord, StepRecord
from parity.report_memory import HEADING, ReportGuide

TAG = "ab12cd34"
REPORT = f"BUG REPORT\n\nBuying 2 kilograms adds 2000 kilograms. Kilogramme is the default unit. End names with {TAG}."
PRODUCT = "Make a product with the unit Kilogramme."


def step(index, intent, kind="click", text="", name="", stored=None, error=None, element=1):
    action = {"type": kind, "element": element, **({"text": text} if text else {})}
    return StepRecord(index, intent, action, {"role": "textbox", "name": name, "nth": 0} if name else None, "/x", True, error,
                      stored or {})


def record(**changes):
    return RunRecord("j", "web", REPORT, **{**dict(params={}, policy="llm", run_tag=TAG, versions={"task": "report"}, steps=[
        step(1, "Enter the password", "type", "<<password>>", "Password"),
        step(2, "Enter the name", "type", f"Flour {TAG}", "Name"),
        step(3, "Save the product", name="Save", stored={"product": 1}),
        step(4, "Enter the amount", "type", "2", "Amount"),
        step(5, "Book the purchase", name="OK", stored={"stock": 1}),
        step(6, "Check that the stock shows 2 Kilogramme", name="Stock"),
        step(7, "Finished", "done"),
    ]), **changes})


def lists(do=(), there=(), leave=(), course=()):
    return {"there": list(there), "do": list(do), "leave": list(leave), "course": list(course)}


class Client:
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def decide(self, system, user, schema):
        self.prompts.append(user)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return json.dumps(reply)

    def usage(self):
        return {"calls": len(self.prompts), "input_tokens": 10, "output_tokens": 5}


def pages(folder, **screens):
    (folder / "steps").mkdir()
    for name, text in screens.items():
        (folder / "steps" / f"step-{name[1:]}-screen.txt").write_text(text, encoding="utf-8")
    return folder


def test_the_call_sees_neither_the_sign_in_nor_what_came_after_the_last_save(tmp_path):
    run = record()
    run.state_after = {"stock": {"status": 200, "data": [{"amount": 7391}]}}
    client = Client(lists([PRODUCT]))
    report_hints.prepare(client, run, pages(tmp_path, s06='visible text: Stock | You have 7391 now\n[1] textbox "Stock amount" value="7391"\n'))
    steps = client.prompts[0].split("WEBSITE STEPS")[1]
    assert "password" not in steps.casefold() and "Check that the stock" not in steps and "Finished" not in steps
    assert "7391" not in client.prompts[0] and "Book the purchase" in steps


def test_what_the_pages_showed_reaches_the_call(tmp_path):
    folder = pages(
        tmp_path,
        s02='visible text: No products yet\n[1] textbox "Name"\n[2] select "Unit" value="Kilogramme" options=["Gramme", "Kilogramme"]\n',
        s03='visible text: Product\n[1] button "Save"\n[2] select "Unit" value="Kilogramme" options=["Gramme", "Kilogramme"]\n'
            '[3] checkbox "Active" checked\n[4] textbox "watch_id" value="7"\n',
        s04='visible text: Purchase\n[1] textbox "Amount"\n',
        s05='visible text: Purchase\n[1] button "OK"\n[2] textbox "Amount" value="2"\n[3] textbox "Location" value="Fridge"\n')
    rows = {row["intent"]: row["page"] for row in report_hints.website_steps(record(), folder)}
    assert "no products yet" in rows["Enter the name"]
    assert "Unit: Kilogramme; Active: on" in rows["Save the product"] and "watch_id" not in rows["Save the product"]
    # The amount was filled in by the agent: only what it left alone is told as left alone.
    assert "Location: Fridge" in rows["Book the purchase"] and "Amount" not in rows["Book the purchase"]
    assert not any(row["page"] for row in report_hints.website_steps(record()))  # without the evidence, as before


def test_a_refusal_and_the_choices_on_offer_reach_the_call(tmp_path):
    steps = [step(1, "Save the plan", name="Create"), step(2, "Choose a meal type", "select", "Lunch", "Meal type"),
             step(3, "Save again", name="Create", stored={"plan": 1})]
    folder = pages(tmp_path, s01='visible text: Plan\n[1] button "Create"\n',
                   s02='visible text: Plan | Meal type is required\n[1] select "Meal type" options=["Lunch", "Dinner"]\n',
                   s03='visible text: Plan\n[1] button "Create"\n')
    first, second, _ = report_hints.website_steps(record(steps=steps), folder)
    assert first["page"] == "nothing was saved, the page said: Meal type is required"
    assert second["page"] == "choices offered: Lunch, Dinner"


def test_a_run_whose_save_shows_only_later_still_gives_hints():
    steps = [step(1, "Paste the tracks", "type", "Song 3", "Tracks"), step(2, "Create the sync", name="Create sync"),
             step(3, "Look at the resulting order", name="Playlists"), step(4, "Finished", "done")]
    assert [row["intent"] for row in report_hints.website_steps(record(steps=steps, status="completed"))] == [
        "Paste the tracks", "Create the sync"]
    # A run that got stuck has still shown what it met until then.
    assert len(report_hints.website_steps(record(steps=steps, status="stalled"))) == 2
    # One that entered nothing leaves at least where it went; one that says it is done must have entered something.
    assert [row["intent"] for row in report_hints.website_steps(record(steps=steps[2:], status="stalled"))] == ["Look at the resulting order"]
    assert report_hints.website_steps(record(steps=steps[2:], status="completed")) == []


def test_a_finished_run_that_saved_nothing_still_tells_what_it_chose():
    """kitshn-352, 2026-12-30: the run was cut off at its password, and the app run made a recipe that was there already."""
    steps = [step(1, "Enter the password", "type", "<<password>>", "Password*"), step(2, "Sign in", name="Sign In"),
             step(3, "Open the recipe selector", name="Recipe"), step(4, "Select the available recipe", name="Parity Stew"),
             step(5, "Look at the selection it offers", name="Parity Stew"), step(6, "Finished", "done")]
    # It only opened things: the way there is told, the look at what came of it is not (findroid-406, 2027-01-02).
    assert [row["intent"] for row in report_hints.website_steps(record(steps=steps, status="completed"))] == [
        "Open the recipe selector", "Select the available recipe"]
    steps[3].target["role"] = "option"
    finished = record(steps=steps, status="completed")
    assert [row["intent"] for row in report_hints.website_steps(finished)] == ["Open the recipe selector", "Select the available recipe"]
    assert "(this agent saved nothing)" in report_hints.prepare(Client(lists([], there=["the recipe Parity Stew"])), finished)["prompt"]
    assert report_hints.website_memory(finished) == "full"
    stuck = [row["intent"] for row in report_hints.website_steps(record(steps=steps, status="stalled"))]
    assert stuck == ["Open the recipe selector", "Select the available recipe", "Look at the selection it offers"]


def test_a_website_run_that_leaves_nothing_says_so_to_the_app_run(monkeypatch):
    from parity.orchestrator import usable_guide

    monkeypatch.setenv("PARITY_TASK", "report")
    empty = record(steps=[step(1, "Scroll down", "scroll")], status="stuck")
    client = Client(lists([PRODUCT]))
    assert report_hints.prepare(client, empty)["reason"] == "no_steps"
    assert usable_guide(empty) and report_hints.website_memory(empty) == "none"
    assert any(report_hints.NOTHING in line for line in report_hints.sheet(empty, {}))
    part = record(steps=[step(1, "Open the list", name="Lists")], status="stuck")
    report_hints.prepare(Client(lists([PRODUCT])), part)
    assert report_hints.website_memory(part) == "partial"


def test_a_typed_address_or_a_text_of_several_lines_does_not_hide_its_step():
    """Pinkt's sheet said to leave the URL as the app offers it: the step that typed it had been left out (2026-12-23)."""
    steps = [step(1, "Enter https://example.com/ as the address", "type", "https://example.com/?key=abc", "URL"),
             step(2, "Paste two songs", "type", "Artist - Song 3\r\nArtist - Song 1\n", "One song per line"),
             step(3, "Enter the key", "type", "<<password>>", "Key"), step(4, "Save it", name="Save", stored={"bookmarks": 1})]
    rows = report_hints.website_steps(record(steps=steps))
    assert [(row["control"], row["value"]) for row in rows] == [
        ("URL", "(a web address)"), ("One song per line", "Artist - Song 3 / Artist - Song 1"), ("Save", "")]
    assert rows[0]["intent"] == "Enter (a web address) as the address"
    kept, refused = report_hints.clean(lists(["a bookmark with URL (a web address)"], leave=["the URL of the bookmark"]), REPORT, rows)
    assert kept == [("do", "a bookmark with URL (a web address)")] and "the form held nothing" in refused[0][1]


def test_a_line_about_the_result_or_with_an_invented_name_is_dropped():
    good = ["Make a product with the unit Kilogramme for everything.", "Then buy 2 Kilogramme of it.",
            "Make sure the project has a member."]
    bad = ["The stock should show 2 Kilogramme.", "The website stored 2, not 2000.", "Check that the amount is right.",
           "If 2000 appears, correct it to 2.", "Enter 0.002 so that 2 is saved.", "Choose the location Pantry.",
           "Make 'Flour OWN'.", "Use the calendar {other}."]
    kept, refused = report_hints.clean(lists([*good, *bad]), REPORT, report_hints.website_steps(record()))
    assert kept == [("do", line) for line in good] and [line for line, _ in refused] == bad


def test_lines_that_cannot_be_used_are_asked_for_once_more_with_the_reason():
    client = Client(lists([PRODUCT, "Choose the location Pantry."]), lists([PRODUCT, "Buy 2 Kilogramme of that product."]))
    audit = report_hints.prepare(client, record())
    assert "Choose the location Pantry. (Pantry: not in REPORT or WEBSITE STEPS)" in client.prompts[1]
    assert audit["hints"] == ["do: " + PRODUCT, "do: Buy 2 Kilogramme of that product."] and audit["dropped"] == 0
    # A second answer with less in it does not replace the first.
    audit = report_hints.prepare(Client(lists([PRODUCT, "Choose the location Pantry."]), lists()), record())
    assert audit["hints"] == ["do: " + PRODUCT] and audit["dropped"] == 1


def test_names_the_website_run_made_up_reach_neither_the_call_nor_the_sheet():
    run = record()
    run.goal += f"\n\nTEST NOTES: End the name of anything you create with the code {TAG}."
    client = Client(lists([PRODUCT, "Buy 2 Kilogramme of 'Flour OWN'."]), PolicyError("lost"))
    audit = report_hints.prepare(client, run)
    assert TAG not in client.prompts[0] and "TEST NOTES" not in client.prompts[0] and "Flour OWN" in client.prompts[0]
    assert audit["hints"] == ["do: " + PRODUCT] and audit["dropped"] == 1


def test_a_record_made_ready_for_the_test_becomes_the_app_runs_own():
    run = record(params={"calendar": f"cal{TAG}"})
    run.steps[3] = step(4, f"Choose the calendar cal{TAG}", name=f"cal{TAG}")
    client = Client(lists(["Make an event in {calendar}."], there=["The calendar {calendar}"]))
    report_hints.prepare(client, run)
    assert "{calendar}" in client.prompts[0] and TAG not in client.prompts[0]
    lines = report_hints.sheet(run, {"run_tag": "99ff00aa", "calendar": "cal99ff00aa"})
    assert "1. The calendar cal99ff00aa" in lines and "2. Make an event in cal99ff00aa." in lines


def test_the_sheet_survives_saving_and_its_lines_are_numbered_through():
    run = record()
    audit = report_hints.prepare(Client(PolicyError("lost"), lists([PRODUCT], ["Unit Kilogramme"], ["the price"])), run)
    assert audit["reason"] == "ready" and audit["asked"] == 2
    again = RunRecord.from_dict(json.loads(json.dumps(run.to_dict())))
    lines = report_hints.sheet(again, {"run_tag": "99ff00aa"})
    titles = report_hints.TITLES
    assert lines == [report_hints.HEADING, titles["there"], "1. Unit Kilogramme", titles["do"], "2. " + PRODUCT,
                     titles["leave"], "3. the price", report_hints.REPORTED, report_hints.FOOTER]
    assert report_hints.line_count(lines) == 3 and report_hints.line_count([HEADING, "1. a step"]) == 0
    assert report_hints.line_count([]) == 0


def test_a_failed_call_leaves_no_sheet():
    run = record()
    audit = report_hints.prepare(Client(PolicyError("lost"), PolicyError("lost")), run)
    assert audit["reason"] == "PolicyError" and report_hints.website_memory(run) == "none"
    assert report_hints.sheet(None, {}) == []


def test_a_model_without_a_schema_is_told_the_three_lists():
    text = reply_format_instructions(report_hints.SCHEMA)
    assert all(f'"{kind}" (a list of strings' in text for kind in report_hints.KINDS)


def test_the_sheet_is_the_same_on_every_screen_and_a_line_for_one_screen_is_held_back_on_a_private_one(monkeypatch):
    sheet = [report_hints.HEADING, "1. Buy 2 Kilogramme."]
    obs = SimpleNamespace(elements=(), headings=(), messages=())
    monkeypatch.setattr("parity.report_memory.private_screen", lambda o: False)
    monkeypatch.setattr(ReportGuide, "_scoped", lambda self, o: "")
    assert ReportGuide([HEADING], [], operations=[], sheet=sheet)(obs, False) == sheet
    assert ReportGuide([HEADING], [], operations=[])(obs, False) == []
    monkeypatch.setattr(ReportGuide, "_scoped", lambda self, o: "Enter Amount")
    # The same text on every screen: a changed text replaces the model's chat, and that step takes twice as long.
    assert ReportGuide([HEADING], [], operations=[], sheet=sheet)(obs, False) == sheet
    assert ReportGuide([HEADING], [], operations=[])(obs, False) == [HEADING, "Enter Amount"]
    monkeypatch.setattr("parity.report_memory.private_screen", lambda o: True)
    assert ReportGuide([HEADING], [], operations=[], sheet=sheet)(obs, False) == sheet
    assert ReportGuide([HEADING], [], operations=[])(obs, False) == []


def test_a_run_with_a_sheet_keeps_one_chat_through_the_sign_in():
    """The sheet was held back while the app asked to sign in, and the model's chat was replaced each time it went: the first
    answer in the new one took 5.3 s instead of 2.5 s, 22 times in 23 runs. The APK alone keeps one chat (2026-12-23)."""
    from parity.llm_openai import MuseChat
    from helpers import element, screen
    home = screen("/home", element(0, "button", "Add"))
    login = screen("/login", element(0, "textbox", "User name"), element(1, "password", "Password"), element(2, "button", "Sign in"))
    from parity.memory_scope import private_screen
    assert private_screen(login) and not private_screen(home)
    guide = ReportGuide([HEADING], [], operations=[], sheet=[report_hints.HEADING, "1. a bill"])
    chat = MuseChat(require_fresh=True)
    for number, page in enumerate((home, login, login, home, login, home)):
        chat.scope_decision("report", "sign in as tester", guide(page, False))
        assert chat.started == (number > 0)
        if not number:
            chat.remember("https://example.test/thread/one")
            chat.started = True
    assert chat.url == "https://example.test/thread/one"


def test_no_line_of_a_sheet_that_is_shown_while_signing_in_is_about_signing_in():
    kept, refused = report_hints.clean(lists(["the user name tester", "a bill"], leave=["the server address"], there=["the password"]),
                                       "A bill of the user tester, server, address, name, password", [])
    assert kept == [("do", "a bill")] and len(refused) == 3


@pytest.mark.parametrize("line, stays", [
    ("Parity Stew is in home recipes", False), ("Parity Stew is on the home page", False), ("the songs are on the dashboard", False),
    ("Song A is on the first page after sign-in", False), ("the recipe is in Home", False),
    ("the meal plan is under Planner", True), ("the songs are in Songs", True), ("Song A is in the album Home Again", True),
    ("the text begins on the first page of the volume", True), ("Complete when the recipe was opened on the home page once", True)])
def test_what_is_on_the_website_s_first_page_is_no_place_to_steer_by(line, stays):
    """Kitshn #352: the agent scrolled the app's home screen for it and waited, "Show all recipes" was in view."""
    report = "Parity Stew, Song A, Songs, Planner, the album Home Again, Home"
    kept, refused = report_hints.clean(lists(course=[line]), report, [])
    assert [text for _, text in kept] == ([line] if stays else []) and len(refused) == (not stays)


def test_a_report_about_the_first_page_keeps_its_place():
    kept, _ = report_hints.clean(lists(course=["the songs are on the dashboard"]), "The songs on the dashboard are doubled", [])
    assert kept


def test_an_example_value_of_the_report_is_named_as_a_field_to_leave():
    # etar-2019: BYDAY=TU in a code sample had the agent choose Tuesday and take the offered day away, two steps.
    assert "the weekday the event repeats on" in report_hints.PROMPT
    kept, refused = report_hints.clean(lists(leave=["the weekday the event repeats on"]), SAMPLE, SERIES)
    assert kept and not refused


@pytest.mark.parametrize("named, hint", [(2, 2), (0, 0), (9, 0), (-1, 0), ("2", 0), (True, 0), (None, 0)])
def test_the_reply_names_the_hint_a_step_works_on(named, hint):
    from parity.policy import split_hint
    raw, number = split_hint(json.dumps({"intent": "x", "memory": named}), 3)
    assert number == hint and json.loads(raw) == {"intent": "x"}


def test_an_answer_without_the_number_or_without_json_is_left_to_the_parser():
    from parity.policy import split_hint
    assert split_hint('{"intent": "x"}', 3) == ('{"intent": "x"}', 0) and split_hint("no json", 3) == ("no json", 0)


def test_what_a_form_already_held_is_told_when_the_agent_changed_it(tmp_path):
    steps = [step(1, "Set the start time", "type", "10:00", "Start time"), step(2, "Enter the title", "type", "Yoga", "Title"),
             step(3, "Save", name="Save", stored={"event": 1})]
    folder = pages(tmp_path, s01='visible text: Event\n[1] textbox "Start time" value="12:00"\n',
                   s02='visible text: Event\n[1] textbox "Title"\n', s03='visible text: Event\n[1] button "Save"\n')
    first, second, _ = report_hints.website_steps(record(steps=steps), folder)
    assert first["page"] == "the form already held 12:00 here" and second["page"] == ""


def test_a_date_of_the_website_agents_own_is_refused_and_one_from_the_report_is_not():
    steps = [step(1, "Set the date to 2026-12-23, or Dec 30", "type", "2026-12-23", "Start", stored={"event": 1})]
    rows = report_hints.website_steps(record(steps=steps))
    kept, refused = report_hints.clean(lists(["An event: start date 2026-12-23", "An event on Dec 30", "An event, 30 minutes"]),
                                       "It lasts 30 minutes.", rows)
    assert [line for _, line in kept] == ["An event, 30 minutes"] and all("date" in why for _, why in refused)
    kept, _ = report_hints.clean(lists(["An event: start date 2026-12-23"]), "It was on 2026-12-23.", rows)
    assert len(kept) == 1


def test_a_stuck_website_run_hands_over_its_sheet_but_only_in_a_report_run(monkeypatch):
    from parity.orchestrator import usable_guide

    run = record(status="stalled")
    monkeypatch.setenv("PARITY_TASK", "report")
    assert not usable_guide(run)
    report_hints.prepare(Client(lists([PRODUCT])), run)
    assert usable_guide(run)
    monkeypatch.setenv("PARITY_TASK", "goal")
    assert not usable_guide(run)


def test_the_name_of_a_new_record_is_never_left_out():
    """Etar's event was saved without a title, and the run that had shown the bug was not recognised (etar-2019, 2026-12-22)."""
    rows = [dict(intent="Enter the subject", control="Subject", value="Lunch OWN", saved="", page=""),
            dict(intent="Save", control="Save", value="", saved="yes", page="the form also held: Start time: 10:00; Title: x; End time: 11:00")]
    kept, refused = report_hints.clean({"there": [], "do": [], "leave": [
        "the start time and end time", "the Subject and end time", "the title, start time"]}, "report about an event", rows)
    assert kept == [("leave", "the start time and end time")]
    assert [line for line, why in refused if "needs its name" in why] == ["the Subject and end time", "the title, start time"]


def test_what_only_a_welcome_form_held_is_no_record_that_is_there():
    """The app asks for a company name of its own, and the old one was refused for 15 steps (invoiceninja-234, 2026-12-22)."""
    rows = [dict(intent="Save company setup", control="Save", value="", saved="yes",
                 page="the form also held, untouched: Company Name: Untitled Company; Default calendar: Last used one")]
    kept, refused = report_hints.clean({"there": ["Company Name: Untitled Company", "Default calendar: Last used one"],
                                        "do": [], "leave": []}, "Set the default calendar to the last used one", rows)
    assert kept == [("there", "Default calendar: Last used one")]
    assert [line for line, why in refused if "a form held this" in why] == ["Company Name: Untitled Company"]


BILL = [dict(intent="Name new bill", control="What?", value="Bill OWN", saved="", page=""),
        dict(intent="Set bill amount", control="How much?", value="10", saved="", page=""),
        dict(intent="Pick the day", control="Best before", value="never", saved="", page="the form already held today here"),
        dict(intent="Add a comment", control="Comment", value="Comment OWN", saved="", page=""),
        dict(intent="Name first member", control="New member name", value="Alice OWN", saved="yes", page="")]


def test_a_field_the_website_agent_had_to_fill_is_not_left_as_it_is():
    """MoneyBuster shows its save button only once the bill has an amount (moneybuster-75, 2026-12-22)."""
    kept, refused = report_hints.clean({"there": [], "do": [], "leave": ["How much?, Bill type", "Best before", "What?", "Bill type"]},
                                       "The comment of a new bill is lost", [*BILL, dict(intent="", control="Bill type", value="",
                                                                                          saved="", page="")])
    assert kept == [("leave", "Best before"), ("leave", "Bill type")]
    assert [line for line, _ in refused] == ["How much?, Bill type", "What?"]


def test_one_record_is_enough_unless_the_report_or_a_page_wants_more():
    sheet = {"there": [], "do": ["a member", "another member", "another member (required)"], "leave": []}
    kept, refused = report_hints.clean(sheet, "The comment of a new bill is lost", BILL)
    assert [line for _, line in kept] == ["a member", "another member (required)"] and refused[0][0] == "another member"
    kept, refused = report_hints.clean(sheet, "A bill that two members share has no comment", BILL)
    assert len(kept) == 3 and not refused


def test_a_name_the_website_agent_made_up_is_no_value_to_type():
    kept, _ = report_hints.clean({"there": [], "do": ["a bill, What?: a bill, How much?: 10, Comment: a comment"], "leave": []},
                                 "The comment of a new bill is lost", BILL)
    assert kept == [("do", "a bill, What? (a text of your own), How much?: 10, Comment (a text of your own)")]
    kept, _ = report_hints.clean({"there": [], "do": ["a bill, What?: Lunch"], "leave": []}, "The bill Lunch loses its comment", BILL)
    assert kept == [("do", "a bill, What?: Lunch")]


@pytest.mark.parametrize("held, value", [("0", False), ("0.00", False), ("$0.00", False), ("10", True), ("0.5", True), ("Off", True)])
def test_an_amount_nobody_has_put_in_yet_is_no_value(held, value):
    assert (report_hints._ZERO.fullmatch(held) is None) is value


def test_the_agent_is_told_to_look_only_once_for_what_the_app_lacks():
    """Trackhop's option was missing in the app, and the search for it took 14 of 48 steps (trackhop-96, 2026-12-22)."""
    assert "do not look again" in report_hints.REPORTED


def test_the_agent_is_not_sent_to_look_at_what_came_out():
    """Etar's bug was in the data, and the run with memory opened the event once more: 14 steps against 13 (etar-2197,
    2026-12-23)."""
    assert "say done at once" in report_hints.REPORTED and "open the screen the report speaks of" not in report_hints.REPORTED


SPACE = [dict(intent="Create a space", control="Create a space", value="", saved="", page=""),
         dict(intent="Choose private", control="Private Invite only, best for yourself or teams", value="", saved="", page=""),
         dict(intent="Name it", control="Name", value="Space OWN", saved="", page=""),
         dict(intent="Create", control="Create", value="", saved="yes", page=""),
         dict(intent="Choose", control="Me and my teammates A private space for you and your teammates", value="", saved="", page=""),
         dict(intent="Set access", control="Visible to space members only of this one", value="", saved="",
              page="choices offered: Visible to space members, Private room")]


def test_a_way_the_website_agent_picked_itself_is_not_passed_on():
    """Element: "with Me and my teammates" made the app ask for two more rooms: 28 steps, the APK alone 19 (2026-12-23)."""
    sheet = {"there": [], "do": ["a private space with Name, with Me and my teammates", "a private space with Name",
                                 "a room (website: Me and my teammates)"], "leave": [], "course": []}
    kept, refused = report_hints.clean(sheet, "Next to a private space: create a new room for its members", SPACE)
    assert [line for _, line in kept] == sheet["do"][1:]
    assert [line for line, why in refused if "picked this way itself" in why] == sheet["do"][:1]


def test_a_way_the_report_names_a_field_a_button_and_an_option_are_no_picks_of_the_agent():
    report = "Next to a private space of me and my teammates: create a new room"
    assert report_hints._own_picks(report, SPACE) is None
    picks = report_hints._own_picks("Rooms are lost", SPACE)
    assert picks.search("with Me and my teammates") and picks.search("Private Invite only,")
    assert not any(picks.search(text) for text in ("Create a space", "Name", "Create", "Visible to space members"))


def test_what_does_not_exist_is_not_listed_as_already_there():
    """The heading says "do not make it", and Kitshn's recipe has to be made (seen in new sheets, 2026-12-22)."""
    rows = [dict(intent="Look", control="Recipes", value="", saved="", page="the page said: no recipes yet")]
    kept, refused = report_hints.clean({"there": ["no recipes yet", "There are no recipes yet", "Nougat, a recipe"], "do": [],
                                        "leave": []}, "Nougat has no recipe", rows)
    assert kept == [("there", "Nougat, a recipe")] and len(refused) == 2


READING = [
    step(1, "Enter sign-in email", "type", "tester@example.test", "Email"),
    step(2, "Open volume 1", name="1 - Volume 1"),
    step(3, "Open the reader", name="READ", stored={"in_progress": 1}),
    step(4, "Go to the next page", "press", "ArrowRight"),
    step(5, "Go on to the next book", "press", "ArrowRight", stored={"in_progress": 1}),
]


def test_what_came_on_the_pages_of_a_reading_run_reaches_the_call(tmp_path):
    """Komelia's sheet named two books and nothing else, and its app run went on for 62 steps (komelia-109, 2026-12-22)."""
    folder = pages(tmp_path, s02='location: /home\nvisible text: Home\n[1] link "1 - Volume 1"\n',
                   s03='location: /book/1\nvisible text: Home | Volume 1 | 4 pages\n[1] link "READ"\n',
                   s04="location: /book/1/read?page=1\n", s05="location: /book/1/read?page=2\nvisible text: End of the book\n")
    client = Client(lists(course=["Volume 1 has 4 pages"]))
    run = record(steps=READING)
    report_hints.prepare(client, run, folder)
    steps = client.prompts[0].split("WEBSITE STEPS")[1]
    assert "then on the page: Volume 1 / 4 pages" in steps and "page 2 / End of the book" in steps
    assert "tester@example.test" not in steps  # "sign-in" with a hyphen is the sign-in too
    assert report_hints.sheet(run, {"run_tag": "x"})[1:3] == [report_hints.TITLES["course"], "1. Volume 1 has 4 pages"]


def test_a_page_looked_at_for_the_result_is_not_told(tmp_path):
    """The app may be the one that is wrong: an agent told what came out works around the bug."""
    folder = pages(tmp_path, s02='visible text: Home\n[1] link "1 - Volume 1"\n', s03="visible text: Keep Reading holds volume 2 only\n")
    looked = [READING[0], step(2, "Check Keep Reading on Home", name="Home"), *READING[2:]]
    client = Client(lists(course=["Volume 1 has 4 pages"]))
    report_hints.prepare(client, record(steps=looked), folder)
    assert "holds volume 2 only" not in client.prompts[0]


def test_where_a_record_is_made_and_when_the_report_is_complete_pass_but_a_result_does_not():
    rows = [dict(intent="Open the products", control="Master data", value="", saved="", page=""),
            dict(intent="Open the products", control="Products", value="", saved="", page="")]
    kept, refused = report_hints.clean(lists(
        ["a product with the unit Kilogramme (website: Master data > Products)"],
        course=["Complete when 2 kilograms were bought once", "The stock should show 2 kilograms"]), REPORT, rows)
    assert [line for _kind, line in kept] == ["a product with the unit Kilogramme (website: Master data > Products)",
                                             "Complete when 2 kilograms were bought once"] and len(refused) == 1


SERIES = [dict(intent="Save", control="Save", value="", saved="1", page="start time 13:00, 05:00, 1 PM, AM, repeat day Tu, Tuesdays, Wednesdays")]
SAMPLE = "Make an event that repeats until a date.\n```\nRRULE:FREQ=WEEKLY;UNTIL=20260428T130000;BYDAY=TU\nat 13:00 on Tuesday\n```\n"


@pytest.mark.parametrize("line", ["an event, start time 13:00, repeat week", "an event, repeat day Tu", "an event on Tuesdays",
                                  "an event at 1 PM"])
def test_a_time_or_weekday_that_only_a_sample_in_the_report_shows_is_no_field_to_set(line):
    # etar-2019, 2026-12-23: "start time 13:00, repeat day Tu" cost six steps, the APK alone kept what the form offered.
    kept, refused = report_hints.clean(lists([line]), SAMPLE, SERIES)
    assert kept == [] and "chose this time or weekday itself" in refused[0][1]


@pytest.mark.parametrize("line", ["an event at 05:00 on Wednesdays", "an event at 5:00 AM", "an event, repeat week, end on date",
                                  "one entry of it, start time 13:00 (changed)", "the list Saturn with the song Sunrise"])
def test_a_time_the_user_names_or_changes_and_words_that_only_look_like_days_stay(line):
    report = "I add an event every wednesday at 5 AM, then change one entry to another time. Saturn, Sunrise."
    kept, refused = report_hints.clean(lists([line]), report, SERIES)
    assert [text for _, text in kept] == [line] and refused == []


def test_how_a_form_of_the_website_was_set_when_it_opened_is_not_told():
    # fossify-1019, 2026-12-23: the app opened with its local calendar.
    kept, refused = report_hints.clean(lists(course=[
        "the new-event form first showed Personal as the selected calendar", "Road is selected by default",
        "after page 4 comes an end-of-book page, then the next volume opens at page 1"]),
        "The calendar of a new event. Personal, Road", [dict(intent="page 4", control="", value="", saved="", page="page 1")])
    assert [text[:12] for _, text in kept] == ["after page 4"] and len(refused) == 2


def test_the_call_asks_which_of_several_alike_entries_was_taken():
    assert "say which one the agent took, by its place" in report_hints.PROMPT


@pytest.mark.parametrize("line, stays", [
    ("Complete when that event was saved in {calendar} and another one was begun", True),
    ("Complete when a bill has been saved", True), ("Complete when a bill was saved once", True),
    ("Complete when a bill was saved as unpaid", False), ("Complete when a bill was saved in manual mode", False),
    ("Complete when a bill was saved and is shown as unpaid", False), ("Complete when the wrong bill was saved", False),
    ("the bill was saved", False)])
def test_a_save_may_complete_the_report_but_not_what_was_saved(line, stays):
    kept, _ = report_hints.clean(lists(course=[line]), "A bill, another event", [], ("calendar",))
    assert bool(kept) == stays


def test_the_app_run_is_told_that_a_sample_in_the_report_sets_no_field():
    assert "only in a sample of code or stored data, can stay as the app offers it" in report_hints.REPORTED


@pytest.mark.parametrize("line", ["an event, repeat ends on the UNTIL date in the report", "an event before the report's end date",
                                  "an event at the time shown in the report"])
def test_a_date_of_a_sample_is_not_asked_for_by_pointing_at_the_report(line):
    kept, refused = report_hints.clean(lists([line]), SAMPLE, SERIES)
    assert kept == [] and "only in a sample" in refused[0][1]
    kept, _ = report_hints.clean(lists([line]), "The UNTIL date is 2026-04-28 and the end date is lost", SERIES)
    assert kept  # the user's own words name one


def test_a_date_the_form_has_ready_may_still_be_named_without_the_report():
    kept, _ = report_hints.clean(lists(["an event, repeat weekly, repeat ends on a date"], leave=["the repeat end date"]), SAMPLE, SERIES)
    assert len(kept) == 2


@pytest.mark.parametrize("line, stays", [
    ("Complete when a page was saved once, and the server was checked to see if it has an archive", False),
    ("Complete when a page was saved, and checked on Nextcloud", False),
    ("Complete when an event was created and synchronised, then changed", False),
    ("Complete when a page was saved and looked at on the website", False),
    ("Complete when a page was saved once", True),
    ("Complete when \"Create archive by default\" was switched on and a page was saved", True),  # a setting's own name
    ("Complete when the playlist has been synced to Road once", True),  # the reported action itself
    ("Complete when an event was changed, and sync has been forced", True),
    ("Complete when Room access was looked at in Room settings", True),
    ("Complete when a page was shared and the suggested title was checked", True)])
def test_the_line_that_ends_the_report_names_no_look_at_the_server_and_no_sync_after_a_save(line, stays):
    # kashcal-292 and shiori-49, 2026-12-23: the agent opened the app's menu to look for a way to synchronise.
    kept, refused = report_hints.clean(lists(course=[line]), "Nextcloud, Road, Room access in Room settings, Create archive", [])
    assert bool(kept) == stays and bool(refused) != stays


def test_what_is_on_the_screen_already_is_not_looked_for_elsewhere():
    """Four articles were in view, and the agent opened the menu to look for the website's Unread feed (capy-983)."""
    assert "do not look for the place the line gives" in report_hints.REPORTED
    assert "only filters or sorts what there is" in report_hints.PROMPT


def test_the_first_sheet_stands_when_the_second_question_fails():
    """The gateway failed on the second question in a trial, and the usable lines of the first were gone (2026-12-23)."""
    class Failing(Client):
        def decide(self, system, user, schema):
            if not self.replies:
                raise OSError("the gateway does not answer")
            return super().decide(system, user, schema)
    audit = report_hints.prepare(Failing(lists([PRODUCT, "Choose the location Pantry."])), record())
    assert audit["hints"] == ["do: " + PRODUCT] and audit["reason"] == "ready" and audit["dropped"] == 1


def test_the_reports_own_pause_and_free_choices_are_kept():
    """avocook-129 (saved before the reload the report speaks of) and nextcloud-deck-1887 (the website's pick of a field), 2026-12-29."""
    from parity.prompts import SYSTEM_PROMPT_REPORT

    assert "keeps that pause" in report_hints.PROMPT and "one field of the card changed" in report_hints.PROMPT
    assert "is only an example" in report_hints.REPORTED and "waiting it speaks of included" in report_hints.REPORTED
    # Both app runs read these two, with and without memory.
    assert 'choose "wait" once right after that action' in SYSTEM_PROMPT_REPORT
    assert "the sign-in is not finished, also when it said that the settings were saved" in SYSTEM_PROMPT_REPORT
    for line in ("after the new line is typed, the form stays open for some seconds before it is saved",
                 "Complete when one field of the card was changed and the card was saved"):
        assert not report_hints.RESULT.search(report_hints._SAVE_DONE.sub("", line))


def test_the_sheet_says_to_type_the_exact_number():
    # wger-1084: stepper taps overshot the named weight. Type the number and read it back.
    assert "type the exact number if the field takes typing" in report_hints.REPORTED
    assert "do not tap a stepper past the named value" in report_hints.REPORTED


def test_what_the_last_page_of_a_run_without_a_save_showed_is_not_told(tmp_path):
    steps = [step(1, "Open the film", name="Parity Movie"), step(2, "Return to the list", name="Movies"), step(3, "Finished", "done")]
    folder = pages(tmp_path, s01="visible text: Movies\n", s02="visible text: Play\n[1] button \"Play\"\n", s03="visible text: 40 percent left\n")
    rows = report_hints.website_steps(record(steps=steps, status="completed"), folder)
    assert [row["intent"] for row in rows] == ["Open the film", "Return to the list"]
    assert "Play" in rows[0]["page"] and rows[1]["page"] == ""


def verdicts(**found):
    return {"lines": [{"number": int(n[1:]), "verdict": verdict} for n, verdict in found.items()]}


def test_lines_that_reverse_the_report_ask_for_more_or_repeat_it_are_taken_out():
    """contacts-182 (the fields to hide were left as they are), element-3938 (a second member), 2027-01-02."""
    run = record()
    sheet = lists([PRODUCT, "A colour for the unit."], there=["the unit Kilogramme"],
                  course=["Buy 2 kilograms.", "Complete when that product was bought."])
    look = verdicts(n1="extra", n2="keep", n3="extra", n4="repeats", n5="repeats")
    client = Client(sheet, look, look)
    audit = report_hints.prepare(client, run)
    assert audit["hints"] == ["there: the unit Kilogramme", "do: " + PRODUCT, "course: Complete when that product was bought."]
    assert audit["dropped"] == 2 and ["Buy 2 kilograms.", "next to the report: repeats"] in audit["refused"]
    assert "A colour" not in run.versions[report_hints.KEY]
    reversed_ = report_hints.prepare(Client(sheet, *[verdicts(n1="reverses", n5="reverses")] * 2), record())
    assert len(reversed_["hints"]) == 4  # what is there stays, the other is gone


def test_what_is_there_and_the_place_of_a_record_stay_whatever_the_second_look_says():
    """jtx-1583, 2027-01-02: "the umbrella task in the task list parity1583" was taken out, and with it where the task goes."""
    kept = [("there", "the list Pantry7"), ("do", "a product in the list Pantry7"), ("do", "a product with Unit (required)"),
            ("do", "a product in {calendar}"), ("do", "a product with a picture"), ("through", "Leave the unit as it is.")]
    def look(verdict):
        return report_hints.review(Client(*[verdicts(**{f"n{n}": verdict for n in range(1, 7)})] * 2), REPORT, kept)
    assert look("extra")[0] == kept[:4]
    assert look("reverses")[0] == kept[:1]


def test_how_far_to_go_stays_though_the_report_says_it_and_two_looks_must_agree():
    """komelia-109, 2027-01-02."""
    kept = [("course", "Read in continuous mode."), ("through", "Read to the end and go on into another chapter."), ("do", "a second person")]
    first, second = verdicts(n1="repeats", n2="repeats", n3="extra"), verdicts(n1="repeats", n2="repeats", n3="keep")
    assert report_hints.review(Client(first, second), REPORT, kept)[0] == kept[1:]
    assert report_hints.review(Client(first, first), REPORT, kept)[0] == kept[1:2]
    assert report_hints.review(Client(first, PolicyError("lost")), REPORT, kept)[0] == kept


@pytest.mark.parametrize("reply", [PolicyError("lost"), {"lines": [{"number": 9, "verdict": "extra"}]}, {"lines": None}, {}])
def test_the_sheet_stands_when_the_second_look_fails(reply):
    audit = report_hints.prepare(Client(lists([PRODUCT]), reply), record())
    assert audit["hints"] == ["do: " + PRODUCT] and audit["reason"] == "ready" and audit["dropped"] == 0


def test_the_call_is_told_what_a_condition_is_and_where_a_record_goes():
    assert "A side remark, a guess, a wish, a question" in report_hints.PROMPT
    assert "says into which one, by name, when one was there already" in report_hints.PROMPT
