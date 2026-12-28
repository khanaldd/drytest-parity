"""The LLM types only what it was given (loop.value_given), and the system prompt states every rule the tool enforces."""

from helpers import FakeDriver

from parity.config import Limits
from parity.loop import run_steps, value_given
from parity.models import COMPLETED, Action
from parity.policy import ScriptedPolicy
from parity.prompts import SYSTEM_PROMPT


class Agent:
    name = "llm-stand-in"

    def __init__(self, steps):
        self.steps, self.feedbacks = list(steps), []

    def next_action(self, ctx):
        self.feedbacks.append(ctx.feedback)
        return self.steps.pop(0) if self.steps else Action("done", "finish", reason="done")

    def usage(self):
        return {}


def run(driver, policy, goal="Save the title 'Monthly report'.", hints=(), signin=""):
    return run_steps(driver=driver, policy=policy, goal=goal, hints=list(hints), log=lambda _line: None,
                     signin=signin, limits=Limits(max_steps=10, max_stall=5, decision_retries=0))


def test_an_invented_value_is_refused_and_never_typed():
    driver = FakeDriver()
    agent = Agent([Action("type", "title", element=0, text="Weekly summary"),
                   Action("type", "title", element=0, text="Monthly report"), Action("click", "save", element=1)])
    result = run(driver, agent)
    assert result.status == COMPLETED and driver.title == "Monthly report"
    assert [a.text for a in driver.actions if a.type == "type"] == ["Monthly report"]  # the invented one never ran
    assert result.steps[0].error.startswith('REFUSED, not performed: the value "Weekly summary" is not written')
    assert agent.feedbacks[1] == result.steps[0].error


def test_values_from_the_goal_the_memory_and_the_sign_in_are_typed():
    assert value_given("Monthly", ["Save the title 'Monthly report'."])  # a piece, to search
    assert value_given("monthly  REPORT", ["Save the title 'Monthly report'."])  # case and spacing do not count
    assert value_given("Friday dinner", ["goal", '  - Comment: "Friday dinner"'])  # the EXACT STEPS block
    assert value_given("http://10.0.2.2:9218", ["goal", "Server address: http://10.0.2.2:9218"])  # the SIGN-IN text
    assert value_given("<<password>>", ["goal"]) and value_given("", ["goal"])
    assert not value_given("<<password>> extra", ["goal"]) and not value_given("-1", ["no due date"])


def test_fixed_steps_type_what_they_were_written_with():
    driver = FakeDriver()
    result = run(driver, ScriptedPolicy([{"action": "type", "target": "Title", "text": "Anything"},
                                         {"action": "click", "target": "Save"}]))
    assert result.status == COMPLETED and driver.title == "Anything"


def test_the_system_prompt_states_the_rules_the_tool_enforces():
    text = " ".join(SYSTEM_PROMPT.split())
    assert "Type only values that are written in the GOAL, in the EXACT STEPS block or in the SIGN-IN block" in text
    assert "the test refuses a typed value it was not given" in text
    assert "Do only the part marked NOW, with exactly its values" in text and "never do it again" in text
    assert "the LAST RESULT says REFUSED or NOT ACCEPTED" in text
    assert "it ends the run by itself" in text and "only after it has seen you go round in circles" in text
    assert "REFERENCE block" not in text and "Avoid" not in text  # the old memory's wording is gone


def test_the_system_prompt_names_the_memorys_way_to_a_form_as_a_hint():
    from parity.guide import Guide, GuidePart

    guide = Guide(parts=[GuidePart(stores={"milestones": 1}, values=[], save="Create milestone",
                                   path=["Issues", "Milestones", "New milestone"])])
    line = guide.prompt_lines("full", {"run_tag": "x"})[2]
    assert line.startswith("  - the way to it on the website: ") and '"Issues" > "Milestones"' in line
    assert '"The way to it on the website"' in SYSTEM_PROMPT and "not as steps to copy" in SYSTEM_PROMPT


def test_the_system_prompt_explains_the_tests_notes_and_the_one_attempt_rule():
    assert 'Some elements end with a note after "<-". The test wrote it' in SYSTEM_PROMPT
    assert '"tried at step N: ..."' in SYSTEM_PROMPT and "RUN MEMORY block" in SYSTEM_PROMPT
    assert "Do each part of the task once" in SYSTEM_PROMPT and "do not go back to check the result" in SYSTEM_PROMPT


def test_the_prompt_gives_every_condition_the_same_general_advice_about_dialogs_and_forms():
    text = " ".join(SYSTEM_PROMPT.split())
    assert "taller than the screen" in text and "scroll inside it" in text
    assert "required field you left empty" in text and "icon buttons without a label" in text
    # general advice only: it names no application, no control of one, and nothing about a bug
    for word in ("grocy", "due date", "Never overdue", "Scan", "bug"):
        assert word.lower() not in text.lower().replace("buggy", "")


def test_an_app_run_is_never_told_to_close_the_keyboard():
    """The tool closes it. Told to do it, the agent went back with no keyboard open and lost its form (Les Pas #105, 2026-12-24)."""
    from parity.policy import DecisionContext
    from parity.prompts import build_user_prompt

    screen = FakeDriver().observe()
    prompts = {platform: build_user_prompt(DecisionContext(goal="BUG REPORT (x)\n\nTitle", platform=platform, observation=screen,
                                                           history=[], hints=[], feedback=None, step_index=0, max_steps=9))
               for platform in ("web", "android")}
    assert "keyboard" not in prompts["web"]
    assert "never go back to close it" in prompts["android"] and "dismiss" not in prompts["android"].lower()
