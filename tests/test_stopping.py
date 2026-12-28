"""The tool ends an app run when the stored data shows the website's change (stopping.py), and does not accept a
give-up before the loop guard has seen the agent go round in circles (loop.py)."""

from helpers import FakeDriver

from parity.config import Limits
from parity.loop import GIVE_UP_REFUSED, run_steps
from parity.models import COMPLETED, GAVE_UP, STALLED, Action
from parity.policy import ScriptedPolicy
from parity.stopping import change_made, website_change


def state(**probes):
    return {name: {"status": 200, "data": data} for name, data in probes.items()}


def test_a_new_entry_ends_the_run_whatever_its_fields_hold():
    # MoneyBuster #75 (2026-12-07): the website stores one bill with its comment; the app's first save stores one
    # bill without it. The run ends there, before the agent can reopen the bill and type the comment again.
    wanted = website_change(state(bills=[], project={"nb_bills": 0}),
                            state(bills=[{"what": "Pizza", "comment": "Friday dinner"}], project={"nb_bills": 1}))
    assert wanted == {"bills": 1, "project": None}
    before = state(bills=[], project={"nb_bills": 0})
    assert change_made(wanted, before, before) is None
    assert change_made(wanted, before, state(bills=[], project={"nb_bills": 0})) is None
    reason = change_made(wanted, before, state(bills=[{"what": "Pizza", "comment": None}], project={"nb_bills": 1}))
    assert reason == "bills +1 entry, project changed"


def test_every_change_of_a_multi_part_task_is_waited_for():
    # Grocy #758: the product is made first, the purchase stores the stock entry; gitnex-long: milestone, then issue.
    wanted = website_change(state(product=[], stock=[]), state(product=[{"name": "P"}], stock=[{"amount": 2}]))
    before = state(product=[], stock=[])
    assert change_made(wanted, before, state(product=[{"name": "P"}], stock=[])) is None  # product only: go on
    assert change_made(wanted, before, state(product=[{"name": "P"}], stock=[{"amount": 2000}])) == \
        "product +1 entry, stock +1 entry"


def test_a_change_the_buggy_app_never_makes_leaves_the_end_to_the_agent():
    # Komelia #105: the website stores progress for both books; the buggy app never stores the second one.
    wanted = website_change(state(finished=[], in_progress=[]),
                            state(finished=[{"name": "Seed volume 1"}], in_progress=[{"name": "Seed volume 2"}]))
    before = state(finished=[], in_progress=[])
    assert change_made(wanted, before, state(finished=[{"name": "Seed volume 1"}], in_progress=[])) is None


def test_a_changed_field_counts_and_nothing_to_wait_for_never_ends_a_run():
    # qBitController #119: the website changes the seed torrent's ratio limit; the list keeps one entry.
    wanted = website_change(state(torrents=[{"ratio_limit": -2}]), state(torrents=[{"ratio_limit": 2}]))
    assert wanted == {"torrents": None}
    before = state(torrents=[{"ratio_limit": -2}])
    assert change_made(wanted, before, before) is None
    assert change_made(wanted, before, state(torrents=[{"ratio_limit": 2.5}])) == "torrents changed"
    assert website_change(before, before) == {} and change_made({}, before, before) is None


class Agent:
    name = "llm-stand-in"

    def __init__(self, steps):
        self.steps, self.feedbacks = list(steps), []

    def next_action(self, ctx):
        self.feedbacks.append(ctx.feedback)
        return self.steps.pop(0) if self.steps else Action("done", "finish", reason="done")

    def usage(self):
        return {}


class Watch:
    """Stands for stopping.DataWatch: says the change is made once `done()` is true."""

    def __init__(self, done, reason):
        self.is_done, self.reason, self.calls = done, reason, 0
        self.done = 0  # parts done, as the real watch counts them (the loop reads it)

    def after_step(self):
        self.calls += 1
        return ({"items": 1} if self.is_done() else {}), (self.reason if self.is_done() else None)


def run(driver, policy, watch=None, max_stall=8):
    lines = []
    result = run_steps(driver=driver, policy=policy, goal="type Hi, Hi! or 30", hints=[], log=lines.append, watch=watch,
                       limits=Limits(max_steps=20, max_stall=max_stall, decision_retries=0))
    return result, lines


def test_the_tool_ends_the_run_when_the_check_says_the_change_is_made():
    driver = FakeDriver()
    agent = Agent([Action("type", "title", element=0, text="Hi"), Action("click", "save", element=1),
                   Action("click", "check it again", element=0), Action("type", "fix it", element=0, text="Hi!")])
    result, lines = run(driver, agent, watch=Watch(lambda: driver.saved, "items +1 entry"))
    assert result.status == COMPLETED and len(result.steps) == 2  # nothing after the save was performed
    assert [step.stored for step in result.steps] == [{}, {"items": 1}]  # each step records what it stored
    assert result.message.startswith("ended by the tool after step 2") and "items +1 entry" in result.message
    assert any("ENDED BY THE TOOL after step 2" in line for line in lines)


def test_giving_up_is_refused_until_the_agent_is_seen_going_round_in_circles():
    agent = Agent([Action("fail", "this cannot be done", reason="no save button"),
                   Action("type", "title", element=0, text="Hi"), Action("click", "save", element=1)])
    result, lines = run(FakeDriver(), agent)
    assert result.status == COMPLETED  # the agent went on and finished
    assert result.steps[0].error == GIVE_UP_REFUSED and agent.feedbacks[1] == GIVE_UP_REFUSED
    assert any("giving up is not accepted yet" in line for line in lines)


def test_a_give_up_repeated_without_end_is_stopped_by_the_stall_limit():
    result, _ = run(FakeDriver(), Agent([Action("fail", "x", reason="no")] * 10), max_stall=3)
    assert result.status == STALLED and len(result.steps) == 3


def test_fixed_steps_may_still_give_up():
    result, _ = run(FakeDriver(), ScriptedPolicy([{"action": "fail", "reason": "blocked by a wall"}]))
    assert result.status == GAVE_UP


def test_a_give_up_after_the_loop_warning_is_accepted():
    from test_tarpit import MinuteField  # typing "30" gives 39, 9, 39, 9, ...: warned at step 5

    typing = Action("type", "minutes", element=0, text="30")
    agent = Agent([typing] * 5 + [Action("fail", "the field keeps the wrong value", reason="minutes stay 39")])
    result, _ = run(MinuteField(), agent)
    assert result.status == GAVE_UP and len(result.steps) == 6 and result.message == "minutes stay 39"
