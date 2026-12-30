import json

import pytest
from helpers import element, screen

from parity.errors import PolicyError
from parity.models import Action
from parity.policy import (
    DECISION_SCHEMA,
    DecisionContext,
    LLMPolicy,
    ScriptedPolicy,
    match_element,
    parse_decision,
    validate_action,
)

SCREEN = screen(
    "/form",
    element(0, "textbox", "Title"),
    element(1, "button", "Save"),
    element(2, "button", "Locked", enabled=False),
    element(3, "select", "Colour", actions=("select",), options=("Red", "Blue")),
    element(4, "button", "Save draft"),
)


def decision(**overrides) -> str:
    base = {"intent": "do it", "action": "click", "element": 1, "text": "", "submit": False,
            "direction": "none", "reason": ""}
    base.update(overrides)
    return json.dumps(base)


def ctx(observation=SCREEN, feedback="started", step_index=0, hints=()) -> DecisionContext:
    return DecisionContext(goal="save a title", platform="web", observation=observation, history=[], hints=list(hints),
                           feedback=feedback, step_index=step_index, max_steps=10)


# ----- parse_decision -----


def test_parse_valid_click():
    action = parse_decision(decision())
    assert action == Action(type="click", intent="do it", element=1)


def test_parse_type_keeps_text_and_submit():
    action = parse_decision(decision(action="type", element=0, text="hello", submit=True))
    assert (action.type, action.element, action.text, action.submit) == ("type", 0, "hello", True)


def test_parse_drops_fields_that_do_not_apply():
    action = parse_decision(decision(action="done", element=7, text="x", submit=True, direction="down", reason="ok"))
    assert (action.element, action.text, action.submit, action.direction, action.reason) == (None, None, False, None, "ok")


def test_parse_negative_element_becomes_none():
    assert parse_decision(decision(element=-1)).element is None


@pytest.mark.parametrize(
    "raw, fragment",
    [
        ("not json", "not valid JSON"),
        ("[1, 2]", "must be a JSON object"),
        (json.dumps({"intent": "x"}), "wrong fields; missing \\['action'\\]"),
        (json.dumps({"action": "click"}), "wrong fields; missing \\['intent'\\]"),
        (None, "not text"),
        (decision(extra=1), "wrong fields"),
        (decision(element=True), "'element' must be an integer"),
        (decision(element="1"), "'element' must be an integer"),
        (decision(submit="yes"), "'submit' must be true or false"),
        (decision(action="swipe"), "'action' must be one of"),
        (decision(text=None), "'text' must be a string"),
    ],
)
def test_parse_rejects(raw, fragment):
    with pytest.raises(ValueError, match=fragment):
        parse_decision(raw)


def test_parse_fills_in_fields_a_model_left_out():
    action = parse_decision(json.dumps({"intent": "press save", "action": "click", "element": 1}))
    assert action == Action(type="click", intent="press save", element=1)
    done = parse_decision(json.dumps({"intent": "finish", "action": "done", "reason": "saved"}))
    assert (done.type, done.element, done.reason) == ("done", None, "saved")
    # Leaving out the element does not make a click valid: the rules still reject it.
    with pytest.raises(ValueError, match="needs an element"):
        validate_action(parse_decision(json.dumps({"intent": "x", "action": "click"})), SCREEN)


@pytest.mark.parametrize(
    "wrapped",
    [
        "```json\n{body}\n```",
        "Here is my decision:\n{body}\nLet me know if you need anything else.",
        "  {body}  ",
    ],
)
def test_parse_forgives_wrapping_but_not_content(wrapped):
    assert parse_decision(wrapped.replace("{body}", decision())).element == 1
    with pytest.raises(ValueError, match="'element' must be an integer"):
        parse_decision(wrapped.replace("{body}", decision(element="1")))


@pytest.mark.parametrize(
    "reply",
    [
        "<think>The form needs {title} first, then I press Save.</think>\n{body}",
        "<THINKING>maybe {x}?</THINKING>{body}",
        # The chat template wrote the opening tag, so only the closing tag arrives.
        "I should look for {a button}.\n</think>\n\n```json\n{body}\n```",
    ],
)
def test_parse_skips_reasoning_blocks(reply):
    assert parse_decision(reply.replace("{body}", decision())).element == 1


def test_parse_reasoning_without_answer_is_rejected():
    with pytest.raises(ValueError, match="not valid JSON"):
        parse_decision("<think>I would click {element 1}</think>")


def test_schema_and_parser_agree_on_fields():
    assert set(DECISION_SCHEMA["required"]) == set(DECISION_SCHEMA["properties"])
    assert DECISION_SCHEMA["additionalProperties"] is False


# ----- validate_action -----


def test_validate_accepts_good_actions():
    validate_action(Action("click", "x", element=1), SCREEN)
    validate_action(Action("type", "x", element=0, text="hi"), SCREEN)
    validate_action(Action("type", "x", element=0, text=""), SCREEN)  # clearing a field is allowed
    validate_action(Action("select", "x", element=3, text="Blue"), SCREEN)
    validate_action(Action("scroll", "x", direction="down"), SCREEN)
    validate_action(Action("back", "x"), SCREEN)
    validate_action(Action("done", "x", reason="saved"), SCREEN)
    validate_action(Action("fail", "x", reason="blocked"), SCREEN)


@pytest.mark.parametrize(
    "action, fragment",
    [
        (Action("click", "x"), "needs an element"),
        (Action("click", "x", element=99), "not on the current screen"),
        (Action("click", "x", element=2), "is disabled"),
        (Action("type", "x", element=1, text="a"), "does not support 'type'"),
        (Action("click", "x", element=3), "does not support 'click'"),
        (Action("type", "x", element=0), "needs text"),
        (Action("select", "x", element=3, text="Green"), "not one of the options"),
        (Action("select", "x", element=3, text=""), "needs the option text"),
        (Action("scroll", "x"), "needs direction"),
        (Action("scroll", "x", direction="sideways"), "needs direction"),
        (Action("back", "x", element=1), "does not take an element"),
        (Action("fail", "x"), "needs a reason"),
        (Action("click", "", element=1), "'intent' must not be empty"),
        (Action("teleport", "x"), "unknown action"),
    ],
)
def test_validate_rejects(action, fragment):
    with pytest.raises(ValueError, match=fragment):
        validate_action(action, SCREEN)


def test_validate_rejects_scroll_when_screen_cannot_scroll():
    fixed = screen("/x", element(0, "button", "A"), can_scroll=False)
    with pytest.raises(ValueError, match="cannot be scrolled"):
        validate_action(Action("scroll", "x", direction="down"), fixed)


@pytest.mark.parametrize("way", ["left", "right", "up"])
def test_a_page_can_be_turned_or_pulled_where_the_screen_does_not_scroll(way):
    """An article that Android does not call scrollable is still turned by a swipe, and a short list refreshed by a pull."""
    validate_action(Action("scroll", "x", direction=way), screen("/x", element(0, "button", "A"), can_scroll=False))


# ----- LLMPolicy -----


class FakeLLM:
    name = "fake-llm"

    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts = []

    def decide(self, system, user, schema):
        self.prompts.append(user)
        return self.replies.pop(0)

    def usage(self):
        return {"calls": len(self.prompts)}


def test_llm_policy_returns_valid_decision():
    policy = LLMPolicy(FakeLLM([decision(element=1)]))
    assert policy.next_action(ctx()).element == 1
    assert policy.name == "fake-llm"


def test_only_a_run_with_the_website_hints_is_asked_which_one_it_works_on():
    from parity.report_hints import HEADING

    class Schemas(FakeLLM):
        def decide(self, system, user, schema):
            self.asked = "memory" in schema["required"]
            return super().decide(system, user, schema)

    named = json.dumps({**json.loads(decision(element=1)), "memory": 2})
    llm = Schemas([named, named, decision(element=1)])
    policy = LLMPolicy(llm)
    assert policy.next_action(ctx(hints=[HEADING, "1. Make a bill", "2. Buy it"])).element == 1
    assert llm.asked and policy.hint == 2
    policy.next_action(ctx(hints=[HEADING, "1. Make a bill"]))
    assert policy.hint == 0  # no such line: a slip in the number is no reason to refuse the step
    policy.next_action(ctx())
    assert not llm.asked and policy.hint == 0


def test_llm_policy_retries_with_the_reason_then_succeeds():
    llm = FakeLLM([decision(element=99), "garbage", decision(element=1)])
    policy = LLMPolicy(llm, decision_retries=2)
    assert policy.next_action(ctx()).element == 1
    assert "not on the current screen" in llm.prompts[1]
    assert "not valid JSON" in llm.prompts[2]
    assert len(policy.rejected) == 2


def test_llm_policy_gives_up_after_retries():
    policy = LLMPolicy(FakeLLM([decision(element=2)] * 3), decision_retries=2)
    with pytest.raises(PolicyError, match="no valid decision after 3 attempts"):
        policy.next_action(ctx())


def test_llm_policy_never_returns_a_disabled_element():
    policy = LLMPolicy(FakeLLM([decision(element=2)]), decision_retries=0)
    with pytest.raises(PolicyError):
        policy.next_action(ctx())


def test_prompt_contains_goal_screen_and_hints():
    llm = FakeLLM([decision(element=1)])
    context = ctx()
    # The memory's lines arrive already headed and numbered (guide.Guide.prompt_lines).
    context.hints = ["REFERENCE FROM THE WEBSITE (the same journey)", "1. Open the form"]
    LLMPolicy(llm).next_action(context)
    prompt = llm.prompts[0]
    assert "save a title" in prompt
    assert '[1] button "Save"' in prompt
    assert "(disabled)" in prompt
    assert "\nREFERENCE FROM THE WEBSITE (the same journey)\n1. Open the form\n" in prompt


# ----- match_element and ScriptedPolicy -----


def test_match_prefers_exact_name():
    assert match_element(SCREEN, "Save").id == 1  # not "Save draft"


def test_match_is_case_insensitive_and_falls_back_to_contains():
    assert match_element(SCREEN, "save DRAFT").id == 4
    assert match_element(SCREEN, "draft").id == 4


def test_match_ambiguous_is_an_error():
    twins = screen("/x", element(0, "button", "Delete"), element(1, "link", "Delete"))
    with pytest.raises(PolicyError, match="ambiguous"):
        match_element(twins, "Delete")
    assert match_element(twins, "Delete", role="link").id == 1
    assert match_element(twins, "Delete", nth=0).id == 0
    with pytest.raises(PolicyError, match="nth=5"):
        match_element(twins, "Delete", nth=5)


def test_match_missing_is_an_error():
    with pytest.raises(PolicyError, match="no element named 'Publish'"):
        match_element(SCREEN, "Publish")


def test_scripted_policy_walks_steps_then_says_done():
    policy = ScriptedPolicy([
        {"action": "type", "target": "Title", "text": "Hello", "intent": "Enter title"},
        {"action": "click", "target": "Save", "role": "button"},
    ])
    first = policy.next_action(ctx())
    assert (first.type, first.element, first.text, first.intent) == ("type", 0, "Hello", "Enter title")
    second = policy.next_action(ctx(step_index=1))
    assert (second.type, second.element) == ("click", 1)
    assert policy.next_action(ctx(step_index=2)).type == "done"


def test_scripted_policy_stops_on_error_feedback():
    policy = ScriptedPolicy([{"action": "click", "target": "Save"}])
    with pytest.raises(PolicyError, match="scripted step 0 failed"):
        policy.next_action(ctx(feedback="ERROR: the step could not be performed"))


def test_scripted_policy_rejects_disallowed_step():
    policy = ScriptedPolicy([{"action": "click", "target": "Locked"}], max_waits=0)
    with pytest.raises(PolicyError, match="'Locked' is shown but disabled"):
        policy.next_action(ctx())


def test_scripted_fail_step_carries_reason():
    policy = ScriptedPolicy([{"action": "fail", "reason": "no such feature"}])
    action = policy.next_action(ctx())
    assert (action.type, action.reason) == ("fail", "no such feature")


def test_scripted_policy_waits_for_an_element_that_has_not_appeared_yet():
    loading = screen("/form", element(0, "button", "Cancel"))
    policy = ScriptedPolicy([{"action": "click", "target": "Save"}], max_waits=2)
    first = policy.next_action(ctx(loading))
    assert (first.type, first.element) == ("wait", None)
    assert "Wait for 'Save'" in first.intent
    assert policy.next_action(ctx(loading)).type == "wait"
    found = policy.next_action(ctx(SCREEN))  # the same step, now that the element is there
    assert (found.type, found.element) == ("click", 1)
    assert policy.next_action(ctx(SCREEN)).type == "done"


def test_scripted_policy_gives_up_after_its_waits():
    loading = screen("/form", element(0, "button", "Cancel"))
    policy = ScriptedPolicy([{"action": "click", "target": "Publish"}], max_waits=1)
    assert policy.next_action(ctx(loading)).type == "wait"
    with pytest.raises(PolicyError, match="no element named 'Publish'.*waited 1 times"):
        policy.next_action(ctx(loading))


def test_scripted_policy_wait_budget_is_per_step():
    loading = screen("/form", element(0, "button", "Cancel"))
    policy = ScriptedPolicy([{"action": "click", "target": "Save"}, {"action": "click", "target": "Save draft"}],
                            max_waits=1)
    assert policy.next_action(ctx(loading)).type == "wait"
    assert policy.next_action(ctx(SCREEN)).element == 1
    assert policy.next_action(ctx(loading)).type == "wait"  # the second step has its own budget
    assert policy.next_action(ctx(SCREEN)).element == 4


def test_scripted_policy_waits_for_a_disabled_control_to_be_enabled():
    # MoneyBuster 0.1.12 enables CONNECT only after it has checked the server address in the background.
    checking = screen("/settings", element(0, "button", "CONNECT", enabled=False))
    ready = screen("/settings", element(0, "button", "CONNECT"))
    policy = ScriptedPolicy([{"action": "click", "target": "CONNECT"}], max_waits=1)
    assert policy.next_action(ctx(checking)).type == "wait"
    assert (policy.next_action(ctx(ready)).type, policy.next_action(ctx(ready)).type) == ("click", "done")
    stuck = ScriptedPolicy([{"action": "click", "target": "CONNECT"}], max_waits=1)
    assert stuck.next_action(ctx(checking)).type == "wait"
    with pytest.raises(PolicyError, match="'CONNECT' is shown but disabled.*waited 1 times"):
        stuck.next_action(ctx(checking))


def test_scripted_policy_does_not_wait_out_an_ambiguous_name():
    policy = ScriptedPolicy([{"action": "click", "target": "Sav"}])
    with pytest.raises(PolicyError, match="ambiguous"):
        policy.next_action(ctx())


def test_system_prompt_keeps_the_agent_in_the_app_under_test():
    # Without this rule an agent that could not find a feature opened the website in the
    # phone's browser and tried a guessed password (GitNex, 2026-12-01). Finishing the task on
    # the website would make the app's run match the reference without the app doing anything.
    from parity.prompts import SYSTEM_PROMPT

    text = " ".join(SYSTEM_PROMPT.split())
    assert "Do the task in this application only." in text
    assert "Do not switch to another app or a web browser" in text
    assert "do not guess passwords" in text


def test_parse_takes_first_balanced_object_not_last_brace():
    # transdroid-618, 2026-12-30: prose with a brace after the decision corrupted first-{ to last-}.
    assert parse_decision(decision() + " done {soon}").element == 1


def test_non_json_replies_get_extra_tries():
    # transdroid-618 lost all three arms at step 1 to three non-JSON replies.
    replies = iter(["", "thinking out loud", "still no json", decision()])

    class Client:
        name = "stand-in"

        def decide(self, system, user, schema):
            return next(replies)

        def preflight(self):
            pass

        def usage(self):
            return {}

    policy = LLMPolicy(Client(), decision_retries=2)
    assert policy.next_action(ctx()).element == 1


def test_a_non_json_retry_carries_the_decision_skeleton():
    # transdroid-618: prose twice, then valid JSON. The retry prompt must change for real.
    llm = FakeLLM(["I will click Save now.", "still prose, no json", decision(element=1)])
    policy = LLMPolicy(llm, decision_retries=2)
    assert policy.next_action(ctx()).element == 1
    retry = llm.prompts[1]
    assert "not valid JSON" in retry
    assert '"intent": "..."' in retry and '"action": "click"' in retry and '"element": -1' in retry
    assert "first character of your reply must be the opening brace" in retry
    assert "Write nothing before or after the JSON object" in retry


def test_a_non_json_failure_carries_the_reply_head():
    llm = FakeLLM(["x" * 300] * 10)
    policy = LLMPolicy(llm, decision_retries=0)
    with pytest.raises(PolicyError) as caught:
        policy.next_action(ctx())
    message = str(caught.value)
    assert "reply head:" in message and "x" * 200 in message and "x" * 201 not in message
