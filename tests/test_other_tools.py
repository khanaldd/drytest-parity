"""Other published tools under our conditions: the host they talk to, the sign-in text, the judge."""
import json
import subprocess
import sys
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from parity.bugsign import BugWatch, parse_live
from parity.evidence import Evidence
from parity.models import COMPLETED, CRASHED, POLICY_ERROR, STEP_LIMIT
from parity.other_tools import ToolHost, ToolPolicy, follow, needs_sign_in, target_of, task_text
from parity.stopping import DataWatch

ROOT = Path(__file__).resolve().parents[1]
XML = ('<hierarchy rotation="0"><node class="android.widget.FrameLayout" package="app" bounds="[0,0][1080,2400]" text="" '
       'content-desc="" resource-id="" clickable="false" enabled="true">'
       '<node class="android.widget.EditText" package="app" bounds="[0,100][1080,300]" text="" hint="Title" content-desc="" '
       'resource-id="app:id/title" clickable="true" enabled="true" focusable="true"/>'
       '<node class="android.widget.Button" package="app" bounds="[0,400][500,500]" text="Save" content-desc="" resource-id="" '
       'clickable="true" enabled="true"/></node></hierarchy>')


class Phone:
    def __init__(self):
        self.crash, self.reopened = None, 0

    def crash_report(self):
        return self.crash

    def reopen_after_crash(self):
        self.crash, self.reopened = None, self.reopened + 1

    def screenshot(self, path):
        Path(path).write_bytes(b"png")


def host(tmp_path, **more):
    settings = dict(tool="rebl", package="app", policy=ToolPolicy("rebl", "luna"), driver=Phone(), log=lambda _: None,
                    max_actions=100, recorder=Evidence(tmp_path, lambda t: t), sleep=lambda _: None, model="luna", key="secret")
    return ToolHost(**{**settings, **more})


def post(url, data):
    request = urllib.request.Request(url, data=json.dumps(data).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request) as reply:
        return json.loads(reply.read())


def watched(states):
    """The stored data after each action; the bug: an entry without its title, once Save was pressed."""
    live = parse_live({"after": [{"click": "save"}], "when": [{"probe": "notes", "item": [{"field": "title", "op": "==", "value": ""}]}]})
    left = list(states)
    watch = DataWatch(lambda: left.pop(0) if len(left) > 1 else left[0], {"notes": {"data": []}})
    return {"watch": watch, "bug_watch": BugWatch(live, {"notes": {"data": []}}, settle_s=0)}


def test_the_control_is_named_as_our_driver_names_it():
    assert target_of(XML, "app", 100, 450, "click")["name"] == "Save"
    assert target_of(XML, "app", 100, 200, "type")["role"] == "textbox"
    assert target_of(XML, "app", None, None, "back") is None
    assert target_of("not xml", "app", 1, 1, "click", "Save")["name"] == "Save"


def test_the_status_bar_is_not_taken_for_the_screen():
    """ReBL's first trial: uiautomator2 lists the status bar first, and every control of the app was left without our name."""
    inner = XML.replace('<hierarchy rotation="0">', "").replace("</hierarchy>", "").replace('class="android.widget.FrameLayout"',
                                                                                    'window-type="1" window-layer="0" class="android.widget.FrameLayout"', 1)
    dump = ("<?xml version='1.0' encoding='UTF-8' standalone='yes' ?><hierarchy rotation=\"0\"><node window-type=\"3\" window-layer=\"1\" "
            'class="android.widget.FrameLayout" package="com.android.systemui" bounds="[0,0][1080,63]"/>' + inner + "</hierarchy>")
    assert target_of(dump, "app", 100, 450, "click", "app:id/save")["name"] == "Save"
    assert target_of(dump, "app", 100, 200, "type", "[0,100][1080,300]")["name"] == "Title"


def test_a_bug_in_the_data_that_the_step_rule_misses_is_told(tmp_path):
    from run_other_tool import data_alone
    one = host(tmp_path, **watched([{"notes": {"data": [{"title": ""}]}}]))
    live = one.bug_watch.signature
    try:
        post(one.url + "/step", dict(type="back", xml=XML))
    finally:
        one.close()
    record = type("Record", (), {"steps": one.steps, "state_before": {"notes": {"data": []}}})
    assert one.bug_step is None and data_alone(record, tmp_path, live)


def test_every_tool_gets_the_whole_sign_in_text_and_the_report():
    signin = "Sign in to the server http://10.0.2.2:1 as 'tester' with the password <<password>>. The list 'A' is there."
    text = task_text("THE REPORT", signin)
    assert text.startswith("THE REPORT") and signin in text and "connected to its account already" in text and "the word itself" in text
    assert "counts only once it is saved or sent" in text  # our own agent is told that the test reads the server
    none = "No sign-in is needed: the calendar is there."
    assert needs_sign_in(signin) and not needs_sign_in(none) and not needs_sign_in("")
    assert none in task_text("R", none) and "connected to its account" not in task_text("R", none)


def test_the_run_ends_where_the_same_rule_sees_the_bug(tmp_path):
    bad = {"notes": {"data": [{"title": ""}]}}
    one = host(tmp_path, **watched([bad]))
    try:
        # The data alone is not the bug: the report's step has to be done.
        assert post(one.url + "/step", dict(type="back", xml=XML))["stop"] is False
        assert post(one.url + "/step", dict(type="click", x=100, y=450, xml=XML))["stop"] is True
        assert one.bug_step == 2 and one.over[0] == COMPLETED
        assert post(one.url + "/step", dict(type="back", xml=XML))["stop"] is True and len(one.steps) == 2
    finally:
        one.close()
    rows = [json.loads(line) for line in (tmp_path / "steps.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [row["target"] and row["target"]["name"] for row in rows] == [None, "Save"]
    assert json.loads((tmp_path / "steps" / "step-02-state.json").read_text(encoding="utf-8")) == bad


def test_a_failed_action_is_a_step_but_not_the_reported_one(tmp_path):
    one = host(tmp_path, **watched([{"notes": {"data": [{"title": ""}]}}]))
    try:
        assert post(one.url + "/step", dict(type="click", x=100, y=450, xml=XML, error="not found"))["stop"] is False
        assert one.bug_step is None and len(one.steps) == 1
    finally:
        one.close()


def test_the_limit_and_crashes_are_those_of_our_own_runs(tmp_path):
    one = host(tmp_path, max_actions=2)
    try:
        assert post(one.url + "/step", dict(type="back"))["stop"] is False
        assert post(one.url + "/step", dict(type="back"))["stop"] is True and one.over[0] == STEP_LIMIT
    finally:
        one.close()
    crashing = host(tmp_path)  # a crash bug: the crash ends the run
    crashing.driver.crash = "FATAL EXCEPTION"
    data = host(tmp_path, **watched([{"notes": {"data": []}}]))  # a data bug: the app is opened again
    data.driver.crash = "FATAL EXCEPTION"
    exploring = host(tmp_path, max_actions=None)
    exploring.driver.crash = "FATAL EXCEPTION"
    try:
        assert post(crashing.url + "/step", dict(type="back"))["stop"] is True and crashing.over[0] == CRASHED
        assert post(data.url + "/step", dict(type="back"))["stop"] is False and data.driver.reopened == 1
        assert post(exploring.url + "/step", dict(type="back"))["stop"] is False and exploring.driver.reopened == 1
    finally:
        for each in (crashing, data, exploring):
            each.close()


@pytest.fixture
def model():
    """A pretend language model that refuses a temperature."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.headers["Authorization"], body))
            code, answer = 200, {"model": body["model"], "choices": [{"message": {"content": "[]"}}],
                                 "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
            if "temperature" in body:
                code, answer = 400, {"error": {"message": "unsupported parameter: temperature"}}
            data = json.dumps(answer).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", seen
    server.shutdown()


def test_every_tool_asks_the_same_model_and_never_sees_the_key(tmp_path, model):
    url, seen = model
    one = host(tmp_path, base_url=url)
    try:
        for _ in range(2):
            post(one.url + "/v1/chat/completions", {"model": "gpt-4", "temperature": 0.3, "max_tokens": 300, "stop": None, "n": 1,
                                                    "messages": [{"role": "user", "content": [{"type": "image_url"}]}]})
    finally:
        one.close()
    assert [key for key, _ in seen] == ["Bearer secret"] * 3  # one refusal, then without the temperature
    assert all(body["model"] == "luna" and "max_tokens" not in body and "stop" not in body for _, body in seen)
    assert one.policy.usage() == {"calls": 2, "input_tokens": 20, "output_tokens": 10}
    kept = (tmp_path / "tool-llm.jsonl").read_text(encoding="utf-8")
    assert "(a picture)" in kept and "secret" not in kept


def ended(one, tmp_path, code):
    output = tmp_path / "out.txt"
    with output.open("wb") as file:
        process = subprocess.Popen([sys.executable, "-c", code], stdout=file, stderr=subprocess.STDOUT)
    try:
        return follow(one, process, 60, output, pause_s=0.05, leave_s=0.2)
    finally:
        one.close()


def test_how_a_run_ended(tmp_path):
    claimed = host(tmp_path)
    claimed.claim = "done"
    result = ended(claimed, tmp_path, "pass")
    assert result.status == COMPLETED and "done" in result.message and result.bug_step is None  # its claim decides nothing
    broken = ended(host(tmp_path), tmp_path, "raise ValueError('no such key')")
    assert broken.status == POLICY_ERROR and "no such key" in broken.message
    stuck = host(tmp_path)
    stuck.over = (STEP_LIMIT, "100 actions")
    assert ended(stuck, tmp_path, "import time; time.sleep(30)").status == STEP_LIMIT
    lost = host(tmp_path)
    lost.lost = "API error 402"
    from run_long_journeys import MODEL_LOST
    result = ended(lost, tmp_path, "import time; time.sleep(30)")
    assert MODEL_LOST.search(f"journey ended: {result.status} ({result.message})")


class Device:
    """What the adapter of ReasoningBank asks of uiautomator2."""

    def __init__(self, xml, field="android.widget.EditText"):
        self.xml, self.field, self.did, self.shown = xml, field, [], "Hello @mi"

    def dump_hierarchy(self):
        return self.xml

    def app_current(self):
        return {"package": "app", "activity": ".Main"}

    def window_size(self):
        return 1080, 2400

    def __call__(self, focused):
        return type("Field", (), {"exists": True, "info": {"className": self.field},
                                  "set_text": lambda _, text: self.did.append(("set_text", text)),
                                  "get_text": lambda _: self.shown})()

    def __getattr__(self, name):
        return lambda *values: self.did.append((name, *values))


@pytest.fixture
def adapter(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts" / "other_tools"))
    import bridge
    import reasoningbank_adapter
    yield lambda one: monkeypatch.setattr(bridge, "HOST", one.url) or reasoningbank_adapter


def phone_for(module, device):
    phone = module.Phone(device, "app", lambda _: None)
    phone.messages = [{"role": "user", "message": "THE REPORT"}]
    return phone


def test_reasoningbank_acts_on_the_phone_and_every_action_counts(tmp_path, adapter):
    one = host(tmp_path, tool="reasoningbank", fill=lambda text: text.replace("<<password>>", "hidden"))
    device = Device(XML)
    try:
        phone = phone_for(adapter(one), device)
        title, save = phone.read().elements
        phone.run([("fill", [title, "my <<password>>"]), ("click", [save]), ("go_back", []), ("open_app", [])])
        assert phone.error == ""
        phone.run([("click", ["99"]), ("click", [save])])  # an error leaves out the rest of the answer, and the agent is told
        assert "Could not find element with bid" in phone.error
    finally:
        one.close()
    assert device.did == [("click", 540, 200), ("set_text", "my hidden"), ("click", 250, 450), ("press", "back"), ("app_start", "app")]
    assert [step.action["type"] for step in one.steps] == ["type", "click", "back", "open_app", "click"]
    assert one.steps[0].action["text"] == "my <<password>>" and one.steps[1].target["name"] == "Save" and one.steps[4].error


def test_reasoningbank_leaves_a_control_alone_that_takes_no_text(tmp_path, adapter):
    """Etar-1686, first trial: a text meant for the search field went to "Collapse", and the refused action closed the search."""
    one, device = host(tmp_path, tool="reasoningbank"), Device(XML)
    try:
        phone = phone_for(adapter(one), device)
        phone.run([("fill", [list(phone.read().elements)[1], "x"])])
        assert "not a textbox" in phone.error and device.did == [] and one.steps[0].error
    finally:
        one.close()


def test_reasoningbank_taps_a_control_where_no_other_lies_over_it(tmp_path, adapter):
    """Grocy-758, trial: "touch outside" was tapped in its middle, on the open menu, which stayed open."""
    rows = "".join(f'<node class="android.widget.Button" package="app" bounds="[0,{y}][1080,{y + 190}]" text="Row {y}" '
                   'content-desc="" resource-id="" clickable="true" enabled="true"/>' for y in range(900, 2300, 200))
    xml = ('<hierarchy rotation="0"><node class="android.widget.FrameLayout" package="app" bounds="[0,0][1080,2400]" text="" content-desc="" '
           'resource-id="" clickable="false" enabled="true"><node class="android.view.View" package="app" bounds="[0,0][1080,2400]" text="" '
           f'content-desc="touch outside" resource-id="" clickable="true" enabled="true"/>{rows}</node></hierarchy>')
    one, device = host(tmp_path, tool="reasoningbank"), Device(xml)
    try:
        phone = phone_for(adapter(one), device)
        phone.run([("click", [next(bid for bid, e in phone.read().elements.items() if e.name == "touch outside")])])
    finally:
        one.close()
    assert phone.error == "" and device.did[0][0] == "click" and device.did[0][2] < 900
    assert one.steps[0].target["name"] == "touch outside"


def test_reasoningbank_types_the_last_letter_of_a_mention_as_a_key(tmp_path, adapter):
    one, device = host(tmp_path, tool="reasoningbank"), Device(XML)
    try:
        phone = phone_for(adapter(one), device)
        phone.run([("fill", [list(phone.read().elements)[0], "Hello @mi"])])
    finally:
        one.close()
    assert phone.error == "" and device.did[1:3] == [("set_text", ""), ("set_text", "Hello @m")]
    assert device.did[3][0] == "shell" and device.did[3][1].startswith("input text") and "i" in device.did[3][1][10:]
    assert len(device.did) == 4  # the field shows the whole text


def test_reasoningbank_enters_the_text_again_when_the_key_was_lost(tmp_path, adapter):
    one, device = host(tmp_path, tool="reasoningbank"), Device(XML)
    device.shown = "Hello @m"
    try:
        phone = phone_for(adapter(one), device)
        phone.run([("fill", [list(phone.read().elements)[0], "Hello @mi"])])
    finally:
        one.close()
    assert device.did[-1] == ("set_text", "Hello @mi")


def test_reasoningbank_ends_with_its_message(tmp_path, adapter):
    one = host(tmp_path, tool="reasoningbank")
    try:
        phone = phone_for(adapter(one), Device(XML))
        phone.run([("send_msg_to_user", ["done"]), ("go_back", [])])
        assert phone.messages[-1] == {"role": "assistant", "message": "done"} and one.steps == []
    finally:
        one.close()


def test_reasoningbank_closes_the_keyboard_that_lies_over_a_control(tmp_path, adapter):
    keys = ('<node window-type="2" class="android.widget.FrameLayout" package="keys" bounds="[0,420][1080,2400]">'
            '<node class="android.view.View" package="keys" clickable="true" bounds="[0,420][1080,2400]"/></node></hierarchy>')
    dump = XML.replace('<node class="android.widget.FrameLayout"', '<node window-type="1" class="android.widget.FrameLayout"', 1)
    device = Device(dump.replace("</hierarchy>", keys))
    one = host(tmp_path, tool="reasoningbank")
    try:
        phone = phone_for(adapter(one), device)
        phone.run([("click", [next(bid for bid, e in phone.read().elements.items() if e.name == "Save")])])
    finally:
        one.close()
    assert device.did == [("press", "back"), ("click", 250, 450)]


def test_reasoningbank_reads_the_screen_in_its_order_and_keeps_the_ids(tmp_path, adapter):
    one = host(tmp_path, tool="reasoningbank")
    text = ('<node class="android.widget.TextView" package="app" bounds="[0,310][1080,390]" text="Required" content-desc="" '
            'resource-id="" clickable="false" enabled="true"/>')
    xml = XML.replace('<node class="android.widget.Button"', text + '<node class="android.widget.Button"')
    try:
        module, ids = adapter(one), {}
        nodes = module.Screen(xml, "app", ids).tree["nodes"][1:]
        assert [(n["role"]["value"], n["name"]["value"]) for n in nodes] == [("textbox", "Title"), ("StaticText", "Required"), ("button", "Save")]
        later = module.Screen(xml.replace("[0,400][500,500]", "[0,900][500,999]"), "app", ids)
        assert [n.get("browsergym_id") for n in later.tree["nodes"][1:]] == [n.get("browsergym_id") for n in nodes]
    finally:
        one.close()


def test_reasoningbank_gets_nothing_of_our_own_agent():
    """The authors' agent, with its settings; only the words for a browser are replaced, and never in the report."""
    from parity.policy import LLMPolicy
    code = (ROOT / "scripts/other_tools/reasoningbank_adapter.py").read_text(encoding="utf-8")
    assert not any(name in code for name in ("REPORT_CHECK", "NOTHING_STORED", "NEXT_ATTEMPT", "parity.loop", "parity.policy", "screenshot("))
    for setting in ("temperature=0.7", "use_screenshot=False", "use_thinking=True", "use_history=True", "multi_actions=True", "use_memory=False"):
        assert setting in code
    assert "PARITY_BANK_FILE" not in Path(sys.modules[LLMPolicy.__module__].__file__).read_text(encoding="utf-8")


def test_every_ready_bug_has_its_recorded_website_run():
    runs = json.loads((ROOT / "scripts" / "other_tools" / "website-runs.json").read_text(encoding="utf-8"))
    assert len(runs) == 99 and all(isinstance(number, int) for number in runs.values())
    assert all((ROOT / "config" / bug).is_dir() for bug in runs)


def test_every_tool_is_connected_everywhere():
    import run_other_tool
    from parity.other_tools import TOOLS

    workflow = (ROOT / ".github/workflows/bugs.yml").read_text(encoding="utf-8")
    setup = (ROOT / "scripts/other_tools/setup.sh").read_text(encoding="utf-8")
    assert set(run_other_tool.TOOLS) == set(TOOLS)
    for tool in TOOLS:
        compile((ROOT / f"scripts/other_tools/{tool.replace('-', '_')}_adapter.py").read_text(encoding="utf-8"), tool, "exec")
        assert f"  {tool}) url=" in setup and f'"{tool}"' in workflow and workflow.count(tool) >= 4
