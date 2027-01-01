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
from parity.policy import bank_text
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


def test_the_memory_items_go_to_the_end_of_the_system_message(tmp_path, monkeypatch):
    monkeypatch.delenv("PARITY_BANK_FILE", raising=False)
    assert bank_text() == ""
    (tmp_path / "bank.md").write_text("Below are some memory items\n\n# Memory Item 1\n", encoding="utf-8")
    monkeypatch.setenv("PARITY_BANK_FILE", str(tmp_path / "bank.md"))
    assert bank_text() == "\n\nBelow are some memory items\n\n# Memory Item 1"


def test_every_ready_bug_has_its_recorded_website_run():
    runs = json.loads((ROOT / "scripts" / "other_tools" / "website-runs.json").read_text(encoding="utf-8"))
    assert len(runs) == 99 and all(isinstance(number, int) for number in runs.values())
    assert all((ROOT / "config" / bug).is_dir() for bug in runs)


def test_every_tool_is_connected_everywhere():
    import run_other_tool
    from parity.other_tools import TOOLS

    workflow = (ROOT / ".github/workflows/bugs.yml").read_text(encoding="utf-8")
    setup = (ROOT / "scripts/other_tools/setup.sh").read_text(encoding="utf-8")
    assert set(run_other_tool.TOOLS) == {*TOOLS, "reasoningbank"}
    for tool in TOOLS:
        compile((ROOT / f"scripts/other_tools/{tool.replace('-', '_')}_adapter.py").read_text(encoding="utf-8"), tool, "exec")
        assert f"  {tool}) url=" in setup and f'"{tool}"' in workflow and workflow.count(tool) >= 4
