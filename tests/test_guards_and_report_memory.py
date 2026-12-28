"""The guard fixes of 2026-12-10 (a refused step can work again after something changed; a field that did not take a
value is typed into again; a typed password is no stall) and the report-mode website memory (report_memory.py)."""

from helpers import element, screen

from parity.config import Limits
from parity.loop import run_steps
from parity.models import COMPLETED, Action, Observation, RunRecord, StepRecord
from parity.prompts import SYSTEM_PROMPT, SYSTEM_PROMPT_REPORT, history_lines
from parity.report_memory import HEADING, current_lines, memory_lines
from parity.tarpit import LoopGuard


class Agent:
    name = "llm-stand-in"

    def __init__(self, steps):
        self.steps = list(steps)
        self.feedbacks = []

    def next_action(self, ctx):
        self.feedbacks.append(ctx.feedback)
        return self.steps.pop(0) if self.steps else Action("done", "finish", reason="done")

    def usage(self):
        return {}


# ----- the loop guard -----


def test_a_refused_step_is_allowed_again_after_a_new_screen_or_a_store():
    guard = LoopGuard()
    bills = screen("/bills", element(0, "button", "Add bill"), element(1, "button", "Members"))
    members = screen("/members", element(0, "button", "Add member"))
    add_bill = Action("click", "add a bill", element=0)
    guard.record(1, bills, add_bill, bills, False)  # no member yet: the button does nothing
    assert guard.refuse(bills, add_bill) is not None
    guard.record(2, bills, Action("click", "members", element=1), members, True)  # a screen not seen before
    assert guard.refuse(bills, add_bill) is None  # MoneyBuster: with a member the button works
    guard.record(3, bills, add_bill, bills, False)
    assert guard.refuse(bills, add_bill) is not None
    guard.state_changed()
    assert guard.refuse(bills, add_bill) is None


def test_typing_is_refused_only_when_the_field_already_shows_the_text():
    guard = LoopGuard()
    empty = screen("/login", element(0, "textbox", "Username", value=""))
    typing = Action("type", "user", element=0, text="tester")
    guard.record(1, empty, typing, empty, False)  # the box did not take it
    assert guard.refuse(empty, typing) is None
    shown = screen("/login", element(0, "textbox", "Username", value="tester"))
    guard.record(2, shown, typing, shown, False)
    assert guard.refuse(shown, typing) is not None


class PasswordForm:
    """A sign-in form whose password box looks the same before and after typing."""

    platform = "web"

    def __init__(self):
        self.signed_in = False

    def observe(self):
        if self.signed_in:
            return screen("/home", element(0, "link", "Home"))
        return screen("/login", element(0, "textbox", "Password", value="••••••"), element(1, "button", "Sign in"))

    def act(self, action, observation):
        if action.type == "click":
            self.signed_in = True

    def crash_report(self):
        return None


def test_a_typed_password_is_no_stall():
    agent = Agent([Action("type", "password", element=0, text="<<password>>"), Action("click", "sign in", element=1)])
    result = run_steps(driver=PasswordForm(), policy=agent, goal="sign in", hints=[], log=lambda _: None,
                       limits=Limits(max_steps=5, max_stall=1, decision_retries=0))
    assert result.status == COMPLETED and len(result.steps) == 3
    assert agent.feedbacks[1].startswith("The hidden value was typed")
    assert "typed (a password box looks the same afterwards)" in history_lines(result.steps[:1])[0]


class SlowField:
    """An app's amount box that takes a typed value only on the third try (Grocy, 2026-12-10)."""

    platform = "android"

    def __init__(self):
        self.tries = 0
        self.value = ""

    def observe(self):
        return Observation(platform="android", location="app/.Main", title="",
                           elements=(element(0, "textbox", "Amount", value=self.value),), text="", can_scroll=False)

    def act(self, action, observation):
        self.tries += 1
        if self.tries >= 3:
            self.value = action.text

    def crash_report(self):
        return None


def test_a_value_the_field_did_not_take_is_typed_again():
    driver = SlowField()
    agent = Agent([Action("type", "amount", element=0, text="2")] * 4)
    result = run_steps(driver=driver, policy=agent, goal="buy the amount 2", hints=[], log=lambda _: None,
                       limits=Limits(max_steps=8, max_stall=3, decision_retries=0))
    assert result.status == COMPLETED and driver.tries == 4
    assert not any(step.error for step in result.steps)


# ----- the report-mode website memory -----


def web_step(index, kind, name, location, *, role="button", text=None, intent="", stored=None, reason=None):
    action = {"type": kind}
    if text is not None:
        action["text"] = text
    if reason is not None:
        action["reason"] = reason
    return StepRecord(index=index, intent=intent or f"{kind} {name}", action=action,
                      target={"role": role, "name": name, "nth": 0} if name else None, location=location,
                      changed=True if kind != "done" else None, stored=stored)


def website_run():
    run = RunRecord(journey_id="j", platform="web", goal="g", params={}, policy="llm", status=COMPLETED,
                    started_at="", run_tag="web12345")
    form = "/transactions/create/withdrawal"
    run.steps = [
        web_step(1, "type", "Username", "/login", role="textbox", text="tester"),
        web_step(2, "type", "Password", "/login", role="textbox", text="<<password>>"),
        web_step(3, "click", "Bills", "/home", role="link"),
        web_step(4, "click", "New bill", "/bills"),
        web_step(5, "type", "Name", "/bills/create", role="textbox", text="Test Bill web12345"),
        web_step(6, "click", "Save", "/bills/create", stored={}),
        web_step(7, "type", "Search", "/bills/7", role="searchbox", text="withdrawal"),
        web_step(8, "type", "Description", form, role="textbox", text="Lunch web12345"),
        web_step(9, "click", "Electricity", form, role="option"),
        web_step(10, "click", "Me and my teammates", form, role="radio"),
        web_step(11, "click", "Store transaction", form,
                 intent="Store the withdrawal by clicking the Store transaction button"),
        web_step(12, "wait", "", form, stored={"transactions": 1}),
        web_step(13, "done", "", form, reason="The transaction shows the bill Electricity."),
    ]
    return run


def test_the_memory_keeps_the_order_the_form_values_and_the_reported_choices():
    report = "BUG REPORT: when entering a transaction with the bill Electricity, the bill is not saved."
    lines = memory_lines(website_run(), {"run_tag": "app67890"}, report)
    assert lines[0] == HEADING
    # The storing step was a wait: the part is named after the click before it, without the control's name. Only
    # the values typed on that form's page are given (not the bill form's Name, the sign-in or the search), with the
    # app run's own tag; of the choices, only the one the report names.
    assert lines[1] == '1. Store the withdrawal; values: Description "Lunch app67890"; chose "Electricity"'
    assert len(lines) == 2
    assert "The transaction shows" not in str(lines)
    assert not any("Store transaction" in line or "Bills" in line or "teammates" in line for line in lines)


def test_an_item_the_website_made_on_another_page_is_named_as_absent():
    # Waterfly, 2026-12-10: the website made a bill "Test Bill <code>" first, then chose it in the transaction.
    run = website_run()
    form = "/transactions/create/withdrawal"
    run.steps[8:9] = [web_step(9, "select", "Bill", form, role="select", text="Test Bill web12345")]
    lines = memory_lines(run, {"run_tag": "app67890"}, "BUG REPORT: the entered bill is not saved.")
    assert lines[1] == '1. Store the withdrawal; values: Description "Lunch app67890"'
    assert lines[2] == ('Made by the website on another page, so not on this run\'s server: "Test Bill app67890". '
                        "Use what this app offers instead.")


def test_sign_in_values_are_left_out_on_a_single_page_website():
    # Navidrome, 2026-12-10: every page of the web player has the address /app/, so the username typed at the
    # sign-in was on the "same page" as the playlist's name.
    run = RunRecord(journey_id="j", platform="web", goal="g", params={}, policy="llm", status=COMPLETED,
                    started_at="", run_tag="web12345")
    run.steps = [
        web_step(1, "type", "Username", "/app/", role="textbox", text="tester"),
        web_step(2, "type", "Server", "/app/", role="textbox", text="http://127.0.0.1:9236"),
        web_step(3, "type", "Name", "/app/", role="textbox", text="Road trip web12345"),
        web_step(4, "type", "Count", "/app/", role="textbox", text="10"),
        web_step(5, "click", "Save", "/app/", stored={"playlists": 1}),
    ]
    signin = "Sign in to the server http://10.0.2.2:9236 as the user 'tester' with the password <<password>>."
    lines = memory_lines(run, {"run_tag": "app67890"}, "report", signin)
    assert lines[1] == '1. click Save; values: Name "Road trip app67890"; Count "10"'


def test_wait_for_bug_reads_until_the_bug_shows(monkeypatch):
    from parity import orchestrator
    from parity.bugsign import BugWatch, parse_live

    sig = parse_live({"after": [{"click": "duplicate"}],
                      "when": [{"probe": "events", "item": [{"field": "attendees", "op": "empty"}]}]})
    readings = iter([{"events": {"status": 200, "data": [{"attendees": "a@x"}]}},
                     {"events": {"status": 200, "data": [{"attendees": "a@x"}, {"attendees": ""}]}}])
    monkeypatch.setattr(orchestrator, "_capture", lambda *args: next(readings))
    steps = [StepRecord(index=7, intent="copy", action={"type": "click"},
                        target={"role": "option", "name": "Duplicate", "nth": 0}, location="app/.Edit")]
    slept = []
    watch = BugWatch(sig, {}, settle_s=0)
    assert orchestrator._wait_for_bug(None, None, {}, "t", watch, steps, 25, sleep=slept.append) == 20
    assert slept == [10, 10]
    monkeypatch.setattr(orchestrator, "_capture", lambda *args: {"events": {"status": 200, "data": []}})
    slept.clear()
    assert orchestrator._wait_for_bug(None, None, {}, "t", watch, steps, 25, sleep=slept.append) is None
    assert slept == [10, 10, 5]
    # A slow reading counts as waiting: this one takes 10 seconds each time.
    slept.clear()
    clock = iter(range(0, 1000, 20))
    assert orchestrator._wait_for_bug(None, None, {}, "t", watch, steps, 60, sleep=slept.append, clock=lambda: next(clock)) is None
    assert slept == [10, 10, 10]


def test_no_memory_when_the_website_stored_nothing():
    run = website_run()
    run.steps = [step for step in run.steps if not step.stored]
    assert memory_lines(run, {"run_tag": "app67890"}, "report") == []
    assert memory_lines(None, {"run_tag": "x"}, "report") == []


def test_prerequisite_must_be_selected_and_the_default_result_is_withheld():
    run = website_run()
    run.steps = [
        web_step(1, "type", "Name", "/recipe", text="Soup web12345"),
        web_step(2, "type", "Servings", "/recipe", text="4"),
        web_step(3, "click", "Create", "/recipe", intent="Create recipe"),
        web_step(4, "click", "Soup web12345", "/plan", role="option"),
        web_step(5, "type", "Title", "/plan", text="Lunch web12345"),
        web_step(6, "click", "Save", "/plan", intent="Save meal", stored={"plan": 1}),
        web_step(7, "done", "", "/plan", reason="Default servings 4.00 saved and worked normally"),
    ]
    lines = memory_lines(run, {"run_tag": "app67890"}, "Report about a default")
    assert len(lines) == 3 and 'Servings "4"' in lines[1] and "Servings" not in lines[2]
    assert "Soup app67890" in lines[1] and "4.00" not in str(lines)
    meal = screen("/plan", element(0, "button", "Save meal"))
    assert "Servings" not in str(current_lines(lines, meal))
    assert current_lines(lines, meal, True) == [HEADING, "1. Create recipe", lines[2]]
    run.steps[3].error = "no matching option"
    assert "Soup" not in str(memory_lines(run, {"run_tag": "app67890"}, "Report"))


def test_unrelated_or_ambiguous_screens_keep_the_order_without_repeating_all_values():
    lines = [HEADING, '1. Create category; values: Name "Work"',
             '2. Save invoice; values: Amount "12"', '3. Record payment; chose "Cash"']
    outline = [HEADING, "1. Create category", "2. Save invoice", "3. Record payment"]
    ended = screen("/overview", text="The last invoice and payment appear in a feed here.")
    both = screen("/menu", element(0, "button", "New invoice"), element(1, "button", "New payment"))
    invoice = screen("/invoice", element(0, "button", "Save invoice"))
    for recovering in (False, True):
        assert current_lines(lines, ended, recovering) == outline
        assert current_lines(lines, both, recovering) == outline
        assert current_lines(lines, invoice, recovering) == [*outline[:2], lines[2], outline[3]]
    login = screen("/login", element(0, "textbox", "Password"))
    assert current_lines(lines, login, True) == []


def test_distinct_editable_fields_locate_one_part_when_titles_differ():
    lines = [HEADING, '1. Save recipe; values: Name "Soup"; Ingredients "Stock; beans"; Servings "4"',
             '2. Plan dinner; values: Name "Tuesday"; Date "May 1"']
    generic = screen("/edit", element(0, "textbox", "Name"))
    servings = screen("/edit", element(0, "textbox", "Name"), element(1, "textbox", "Servings"))
    assert current_lines(lines, generic, True) == [HEADING, "1. Save recipe", "2. Plan dinner"]
    assert current_lines(lines, servings, True) == [HEADING, lines[1], "2. Plan dinner"]
    both = screen("/edit", element(0, "textbox", "Name"), element(1, "textbox", "Servings"),
                  element(2, "textbox", "Date"))
    assert current_lines(lines, both, True) == [HEADING, '1. Save recipe; values: Servings "4"',
                                               '2. Plan dinner; values: Date "May 1"']


def test_long_handoff_drops_whole_details_and_keeps_the_missing_record_warning():
    lines = [HEADING, '1. Save invoice; values: Description "' + 'x' * 640 + '"',
             '2. Record payment; chose "Cash"']
    invoice = screen("/invoice", element(0, "button", "Save invoice"))
    assert current_lines(lines, invoice) == [HEADING, "1. Save invoice", "2. Record payment"]

    outline = [HEADING, *(f"{n}. Review the saved invoice and compare its source record" for n in range(1, 32)),
               'Made by the website on another page, so not on this run\'s server: "Missing contact". '
               'Use what this app offers instead.']
    shown = current_lines(outline, invoice, True)
    assert len("\n".join(shown)) <= 640
    assert shown[:-2] == outline[:len(shown) - 2]
    assert shown[-2] == "Further website steps are omitted."
    assert shown[-1].startswith("Records made on another website page may be missing here.")


def test_unlabelled_editors_keep_the_order_and_withhold_unmatched_values():
    editor = screen("/dialog", element(0, "textbox", ""))
    lines = [HEADING, '1. Save recipe; values: Name "Soup"', '2. Plan dinner; values: Date "May 1"']
    assert current_lines(lines, editor, True) == [HEADING, "1. Save recipe", "2. Plan dinner"]
    assert current_lines(lines[:2], editor) == [HEADING, "1. Save recipe"]
    long_lines = [*lines[:2], '2. Plan dinner; values: Notes "' + 'x' * 640 + '"']
    assert current_lines(long_lines, editor, True) == [HEADING, "1. Save recipe", "2. Plan dinner"]


def test_report_memory_excludes_credentials_and_incomplete_sources():
    run = website_run()
    run.steps.insert(-3, web_step(9, "type", "API key", "/transactions/create/withdrawal", text="private-value"))
    assert "private-value" not in str(memory_lines(run, {"run_tag": "X"}, "report"))
    for status in ("stuck", "step_limit", "gave_up", "env_error"):
        run.status = status
        assert not memory_lines(run, {"run_tag": "X"}, "report")
    run.status = COMPLETED
    run.expect_failures = ["nothing persisted"]
    assert not memory_lines(run, {"run_tag": "X"}, "report")


def test_the_report_prompt_describes_the_website_memory_and_no_notes():
    assert "The WEBSITE MEMORY block, when present" in SYSTEM_PROMPT_REPORT
    assert "The EXACT STEPS block, when present" not in SYSTEM_PROMPT_REPORT
    assert "Some elements end with a note" not in SYSTEM_PROMPT_REPORT
    assert "The EXACT STEPS block, when present" in SYSTEM_PROMPT  # goal mode is unchanged


def test_long_goal_needs_its_own_verified_changed_record_and_usable_guide(monkeypatch):
    from parity.orchestrator import usable_guide
    monkeypatch.setenv("PARITY_TASK", "goal")
    monkeypatch.setenv("PARITY_LONG_GOAL", "1")
    record = website_run()
    record.versions["task"] = "goal"
    record.state_before = {"transactions": {"status": 200, "data": []}}
    record.state_after = {"transactions": {"status": 200, "data": [{"id": 1}]}}
    assert usable_guide(record)
    record.versions["task"] = "report"
    assert not usable_guide(record)
    record.versions["task"] = "goal"
    record.state_after = record.state_before
    assert not usable_guide(record)
