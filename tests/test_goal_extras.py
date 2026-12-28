"""The website run's extras (steps the goal does not ask for) leave the results to reach and are marked in the steps."""

import json

from parity.journeys.plan import EXTRA, compile_plan, goal_extras, load_plan

GOAL = "Record the $145 router expense for Harbor Dental."
VIEW = dict(headings=["New Expense"], messages=[], facts=[], groups=[])


def event(intent, kind="click", typed="", saved=False, milestone=""):
    return dict(context="create", action=dict(kind=kind, target=intent.split()[-1]), outcome="changed", before=VIEW,
                after=VIEW, route=dict(intent=intent, typed=typed, saved=saved, milestone=milestone))


SOURCE = {"W1": event("Enter client Harbor Dental", "type", "Harbor Dental"), "W2": event("Enter amount 145", "type", "145"),
          "W3": event("Mark expense paid"), "W4": event("Save router expense", saved=True, milestone="expense")}


class Judge:
    chat_url = "http://muse/thread/1"

    def __init__(self, reply):
        self.reply, self.asked = reply, []

    def decide(self, system, prompt, schema):
        self.asked.append(prompt)
        if isinstance(self.reply, Exception):
            raise self.reply
        return json.dumps(dict(extras=self.reply))

    def usage(self):
        return dict(calls=1, input_tokens=10, output_tokens=2)


def remedies(extras):
    data = compile_plan(None, GOAL, "webguide", SOURCE, "id", extras)
    facts = load_plan(json.loads(json.dumps(data)), data["sha"], "id", "webguide", GOAL)
    return {f["id"]: f["remedy"] for f in facts}


def test_an_extra_leaves_the_results_and_stays_marked_in_the_steps():
    whole, trimmed = remedies(()), remedies(["W3"])
    assert "Mark expense paid" in whole["website-route"] and EXTRA not in whole["website-steps"]
    assert "Mark expense paid" not in trimmed["website-route"] and "Save router expense" in trimmed["website-route"]
    assert "Mark expense paid" + EXTRA in trimmed["website-steps"]


def test_only_the_goal_and_the_website_run_are_judged():
    judge = Judge("W3")
    found = goal_extras(judge, GOAL, SOURCE)
    assert found["extras"] == ["W3"] and found["reason"] == "judged" and found["session"]
    assert judge.asked[0].startswith("GOAL\n" + GOAL) and "W3 Mark expense paid" in judge.asked[0]


def test_what_the_goal_needs_cannot_be_judged_away():
    # W4 reached a checked part of the task, W2 is the only step with the goal's 145, W9 does not exist.
    assert goal_extras(Judge("W2, W4, W9"), GOAL, SOURCE)["extras"] == []
    assert goal_extras(Judge("W1, W2, W3"), GOAL, SOURCE)["extras"] == ["W3"]


def test_a_failed_judgement_leaves_the_memory_as_it_is():
    found = goal_extras(Judge(RuntimeError("no answer")), GOAL, SOURCE)
    assert found["extras"] == [] and found["reason"] == "RuntimeError"
    many = {f"W{n}": event(f"Tick box {n}") for n in range(1, 6)}
    assert goal_extras(Judge("W1 W2 W3 W4"), GOAL, many)["reason"] == "too_many"
