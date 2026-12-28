"""Test helper, synthetic only: the real policy, controller, compiler, evidence and checks on a scripted journey."""
import json
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]

from parity.evidence import Evidence
from parity.journey_loop import append
from parity.journey_plan import compile_plan, load_plan, public_docs, public_events
from parity.journey_verify import PROBES, load_task, score
from parity.llm_guard import RequestIdGuard
from parity.loop import run_steps
from parity.models import Observation, UiElement
from parity.policy import LLMPolicy

DIR = ROOT / "tests/data/gui/config/pilot-grocy"
TASK = load_task(DIR, "g1-buy-and-use-stock")
IDS = dict(pantry_id="13", bag_id="9")


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def stock(amount):
    products = [dict(id=51, name="Rice", location_id=13, qu_id_stock=9)] if amount is not None else []
    log = [dict(product_id=51, transaction_type=op, amount=n, undone=0, location_id=13)
           for op, n in (("purchase", 6), ("consume", -2))[:2 if amount == 4 else 1]] if amount else []
    entries = [dict(product_id=51, location_id=13, amount=amount)] if amount else []
    return {k: dict(status=200, data=v) for k, v in zip(PROBES, (products, log, entries))}


def proposal(web):
    ids = ["W3", "W4", "W5"] if web else ["D2"]
    rule = dict(when="Purchase", requirement="A due date is required", remedy="Never overdue",
                strength="explicit", evidence_ids=ids)
    return dict(nodes=[dict(id="purchase", outcome="Purchase Rice", requires=[], entity="product",
                            values=dict(name="Rice", quantity="6", unit="Bag"), concepts=["purchase", "product"],
                            cue="Rice purchased", constraints=[rule] if web else [], evidence_ids=ids)])


class SyntheticMuse:
    name = "SYNTHETIC fake Muse"

    def __init__(self, web=False):
        self.web = web
        self.prompts = []

    def usage(self):
        return dict(calls=len(self.prompts), input_tokens=None, output_tokens=None, unknown_usage=1)

    def decide(self, system, user, schema):
        self.prompts.append(user)
        if "plan_json" in schema["properties"]:
            return json.dumps(dict(plan_json=json.dumps(proposal(self.web)), request_id="demo"))
        choose = len(self.prompts) == (4 if self.web else 3)
        return json.dumps(dict(request_id="demo", intent="Choose date" if choose else "Continue",
                               action="select" if choose else "click", element=1 if choose else 0,
                               text="Never overdue" if choose else "", submit=False, direction="none", reason=""))


def client(fake):
    return RequestIdGuard(fake, "synthetic", new_id=lambda: "demo")


class Driver:
    def __init__(self, web, wrong):
        self.web, self.wrong = web, wrong
        self.platform = "web" if web else "android"
        self.index = 0

    def observe(self):
        def page(title, button, date=None, message="", groups=()):
            elements = [UiElement(0, "button", button)]
            if date is not None:
                elements += [UiElement(1, "select", "Due date", value=date, actions=("select",), options=("Never overdue",)),
                             UiElement(2, "textbox", "Product", value="Rice"), UiElement(3, "textbox", "Amount in Bags", "6")]
            return Observation(self.platform, "", "", tuple(elements), message, headings=(title,), groups=groups,
                               messages=(message,) if message else ())

        screens = [page("Login", "Sign in"), page("Stock overview", "Purchase"), page("Purchase", "Save", "")]
        if self.web:
            screens.append(page("Purchase", "Save", "", "A due date is required"))
        screens += [page("Purchase", "Save", "Never overdue"), page("Consume", "Consume", message="Rice purchased"),
                    page("Consume", "Back", message="Rice consumed", groups=("Rice Stock amount: 4 Bags",))]
        return screens[min(len(screens)-1, self.index)]

    def act(self, action, obs):
        self.index += 1

    def read_now(self):
        offset = self.index - int(self.web)
        return stock(4 if offset >= 5 and not self.wrong else 6 if offset >= 4 else 0)

    def crash_report(self):
        return None


def demo(output):
    from parity.journey_verify import JourneyWatch
    output.mkdir(parents=True)
    stages = [dict(site="pilot-grocy", journey=TASK.journey, condition=kind, repeat=1)
              for kind in ("website", "goal", "docplan", "webguide")]
    for stage in stages:
        stage.update(protocol="v2", trial="synthetic-" + stage["condition"], synthetic=True)
    (output / "schedule.json").write_text(json.dumps(dict(stages=stages, protocol="v2", synthetic=True,
                                                       variant="adaptive")), encoding="utf-8")
    plans = {}
    example = dict(synthetic=True, prompts={}, note="Scripted actions. No measured performance or live Muse usage.")

    def prepare(web, source):
        kind = "webguide" if web else "docplan"
        data = compile_plan(client(SyntheticMuse(web)), TASK.goal, kind, source, "synthetic")
        assert data["available"], data
        plans[kind] = load_plan(data, data["sha"], "synthetic", kind, TASK.goal)
        example[kind] = plans[kind]
        (output / f"synthetic-{kind}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")

    prepare(False, public_docs((DIR / "docs" / (TASK.journey + ".md")).read_text(encoding="utf-8")))
    for stage in stages:
        kind = stage["condition"]
        web = kind == "website"
        driver, fake = Driver(web, kind == "docplan"), SyntheticMuse(web)
        folder = output / stage["trial"]
        recorder = Evidence(folder, str, screenshots=False)
        # The scripted replies exercise prompt parity in a fixed call order.
        # The live adaptive executor is tested separately against a counting policy.
        evaluator = JourneyWatch(TASK, stock(None), IDS, plans.get(kind, []), variant="advice")
        result = run_steps(driver=driver, policy=LLMPolicy(client(fake)), goal=TASK.goal, hints=[],
                           limits=SimpleNamespace(max_steps=6 if web else 5, max_repeats=3), log=lambda _: None,
                           recorder=recorder, watch=driver, milestone_watch=evaluator)
        final = driver.read_now()
        marks = evaluator.to_dict(final, result.status)
        recorder.write_json("milestones.json", marks)
        recorder.write_json("record.json", dict(synthetic=True, status=result.status, state_before=stock(None),
                            state_after=final, versions={"pilot_task_sha": TASK.sha}, usage=fake.usage(),
                            steps=[asdict(s) for s in result.steps]))
        checked = score(folder, TASK)
        assert checked["verified"] == (kind != "docplan"), (kind, checked)
        append(output / "attempts.jsonl", dict(stage, score=checked, available=kind in plans,
                                               accepted=dict(evidence=str(folder))))
        if web:
            events = lines(folder / "visible.jsonl")
            example["visible"] = events[1:4]
            prepare(True, public_events(events))
        else:
            example["prompts"][kind] = fake.prompts[2]
        if kind == "webguide":
            example.update(decision=result.steps[2].action, selected=lines(folder / "guidance.jsonl")[2],
                           suppressed=lines(folder / "guidance.jsonl")[-1], subsequent_prompt=fake.prompts[-1],
                           checks=marks["checks"], clean_completion=checked["verified"])
    (output / "synthetic-example.json").write_text(json.dumps(example, indent=2, ensure_ascii=False), encoding="utf-8")
