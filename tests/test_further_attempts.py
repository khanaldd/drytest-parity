"""The run goes on where it used to end: after a first "done", after a step the screen cannot take, after a loop; and the sheet does
not call the website run's own record "already there" (2027-01-01: 15 bugs missed by the run with memory)."""
from parity import report_hints
from parity.config import Limits
from parity.loop import ATTEMPT_STEPS, MAX_ATTEMPTS, _ways_gone, run_steps
from parity.models import COMPLETED, STALLED, Action, StepRecord
from parity.policy import LLMPolicy

from test_bug_stop import Agent, FakeDriver
from test_report_hints import Client, lists


def _run(agent, **kwargs):
    driver, seen = FakeDriver(), []
    driver.platform = "android"
    ask = agent.next_action
    agent.next_action = lambda ctx: seen.append(ctx) or ask(ctx)
    options = dict(free_values=True, limits=Limits(max_steps=60, max_stall=5, decision_retries=0), stats={})
    options.update(kwargs)
    return run_steps(driver=driver, policy=agent, goal="save", hints=[], log=lambda _: None, **options), seen, options["stats"]


def test_done_starts_another_attempt_until_all_are_used():
    result, seen, stats = _run(Agent([]))
    # once the question about the report, then one refusal for each further attempt, then done counts
    assert result.status == COMPLETED and len(result.steps) == 1 + MAX_ATTEMPTS and stats["attempts"] == MAX_ATTEMPTS
    assert "starts attempt 2" in seen[2].feedback and "(1) done" in seen[2].feedback and seen[2].think


def test_no_attempt_without_steps_left_or_outside_a_report():
    result, _, stats = _run(Agent([]), limits=Limits(max_steps=ATTEMPT_STEPS, max_stall=5, decision_retries=0))
    assert result.status == COMPLETED and "attempts" not in stats
    result, _, stats = _run(Agent([]), free_values=False)
    assert result.status == COMPLETED and len(result.steps) == 1


def reply(**changes):
    return {"intent": "look further", "action": "scroll", "element": -1, "text": "", "submit": False, "direction": "down",
            "reason": "", **changes}


BLOCKED = reply(action="click", element=4)  # a control that is switched off


class Fixed(Client):
    def decide(self, system, user, schema, **extra):
        self.extra = [*getattr(self, "extra", []), extra]
        return super().decide(system, user, schema)


def test_a_step_the_screen_cannot_take_does_not_end_the_run():
    client = Fixed(BLOCKED, reply(action="click", element=1, intent="save"), *[reply(action="done", reason="saved")] * 9)
    client.name, client.supports_effort = "llm", True
    result, seen, stats = _run(LLMPolicy(client, decision_retries=0))
    assert result.status == COMPLETED and stats["invalid_decisions"] == 1
    assert "is disabled" in result.steps[0].error and "is disabled" in seen[1].feedback
    assert client.extra[:2] == [{"effort": "medium"}, {}]  # longer only at the start and after something went wrong


def test_only_steps_the_screen_cannot_take_still_end_it():
    client = Fixed(*[BLOCKED] * 20)
    client.name = "llm"
    result, _, _ = _run(LLMPolicy(client, decision_retries=0))
    assert result.status == STALLED and len(result.steps) == 5 and all(extra == {} for extra in client.extra)  # this client cannot


def test_a_restart_names_what_was_used_most():
    steps = [StepRecord(n, "open", {"type": "click"}, {"role": "button", "name": "More options", "nth": 0}, f"app/.Screen{n % 2}")
             for n in range(4)]
    text = _ways_gone(steps)
    assert 'button "More options" 4 times' in text and "Screen0, Screen1" in text and _ways_gone(steps[:1]) == ""


def row(value="", control="Name", page="", saved=""):
    return dict(intent="do it", control=control, value=value, saved=saved, page=page)


def test_what_the_website_run_made_is_not_there_already():
    rows = [row("Test Product OWN", saved="yes"), row(control="Test Product OWN", page="choices offered: Test Product OWN, Milk")]
    sheet = lists(there=["Test Product: in stock", "Milk"])
    kept, refused = report_hints.clean(sheet, "Buy a product, it is in stock", rows)
    assert kept == [("there", "Milk")] and "made this record itself" in refused[0][1]
    # a name the pages also show without the run's code was there before
    rows = [row("Mira Holm OWN", saved="yes"), row(control='Add participant "Mira Holm"')]
    assert report_hints.clean(lists(there=["Mira Holm"]), "Talk to someone", rows)[0] == [("there", "Mira Holm")]


def test_a_service_that_refuses_the_thinking_gets_the_call_without_it():
    from parity.policy import DECISION_SCHEMA
    from test_llm_clients import chat_reply, decision, fake_api, openai_client, openai_error

    def answer(_method, _path, _headers, body):
        return openai_error(400, "unknown field") if "reasoning_effort" in body else chat_reply(decision())

    with fake_api(answer) as (url, seen):
        client = openai_client(url)
        for _ in range(2):
            assert client.decide("s", "u", DECISION_SCHEMA, effort="high") == decision()
    assert [request["body"].get("reasoning_effort") for request in seen] == ["high", None, None]
    assert not client.supports_effort and client.usage()["effort_fallbacks"] == 1


def test_from_the_second_attempt_on_the_sheet_no_longer_says_to_stop():
    from parity.report_memory import ReportGuide
    from test_bug_stop import FakeDriver

    sheet = [report_hints.HEADING, "1. Milk", report_hints.REPORTED, report_hints.FOOTER]
    guide = ReportGuide([], (), report="r", sheet=sheet)
    screen = FakeDriver().observe()
    assert report_hints.REPORTED in guide(screen, False)
    guide.next_attempt()
    assert report_hints.REPORTED not in guide(screen, False) and report_hints.REPORTED_AGAIN in guide(screen, False)
    assert report_hints.line_count(guide(screen, False)) == 1


def test_the_plan_is_written_first_and_stays_in_view():
    client = Fixed(reply(action="type", element=0, text="Hello", plan="1. the title  2. save"), *[reply(action="done", reason="saved")] * 9)
    client.name = "llm"
    result, _, stats = _run(LLMPolicy(client, decision_retries=0))
    assert result.status == COMPLETED and result.steps[0].error is None and stats["plans"] == 1
    assert "turning point" in client.prompts[0] and "YOUR PLAN (written at step 1" in client.prompts[1]
    assert "1. the title 2. save" in client.prompts[1] and "turning point" not in client.prompts[1]
    assert "turning point" in client.prompts[2]  # the refused done


def test_what_is_typed_and_not_sent_has_to_be_sent_before_the_next_attempt():
    # nextcloud-talk-5420 (2027-01-02): the broken text stood in the message box four times and was never sent.
    from parity.loop import NEXT_ATTEMPT, REPORT_CHECK
    for text in (REPORT_CHECK, NEXT_ATTEMPT):
        assert "not been saved or sent yet" in text or "not saved or sent yet" in text
        assert "reads the server, not the screen" in text


def test_each_further_attempt_has_its_own_difference():
    # squeezer-694 (2027-01-02): nine alarms in five attempts, all by the same menu; the bug is behind the settings.
    from parity.loop import ATTEMPT_WAYS
    assert len(ATTEMPT_WAYS) == MAX_ATTEMPTS - 1
    _, seen, _ = _run(Agent([]))
    said = [ctx.feedback for ctx in seen if "starts attempt" in (ctx.feedback or "")]
    assert len(said) == len(ATTEMPT_WAYS)
    for text, way in zip(said, ATTEMPT_WAYS):
        assert way in text and sum(other in text for other in ATTEMPT_WAYS) == 1


def test_a_mention_of_a_user_name_is_no_sign_in():
    line = "Select the first user name with `@` before the space is removed."
    report = "Type @ and select the first user name, then remove the space."
    assert report_hints.clean({"through": [line]}, report, [])[0] == [("through", line)]
    assert report_hints.clean({"through": ["Enter the user name and password."]}, report, [])[0] == []
