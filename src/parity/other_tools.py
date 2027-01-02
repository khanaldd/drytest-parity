"""Another research tool (ReBL, GUI-explorer, ScenGen, ReasoningBank) in place of our agent, for a fair comparison (docs/other-tools.md).

What our test gives every tool is the same: the server with its data, the app as newly installed, the sign-in facts of the
config, the bug report. These tools have no way to be told an account, so our agent signs the app in first, with nothing but
the config's sign-in text. Then our phone helper lets go of the phone and the tool works alone, in a process of its own.

The tool reaches two things here, over HTTP on this machine only:
  /v1/chat/completions   the language model. The key stays here; every tool gets the same model; the tokens are counted.
  /step                  told after each of its actions. The stored data is read and the same bug rule is applied as in our own
                         runs (bugsign.py). The run ends where the bug shows, or after as many actions as ours may take.
What the tool itself claims is kept, but it decides nothing."""

from __future__ import annotations

import dataclasses
import json
import os
import re
import signal
import subprocess
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ElementTree
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from .drivers.android_parse import NAMELESS, parse_hierarchy
from .errors import ConfigError, EnvError
from .loop import MAX_REOPENED, LoopResult, run_steps
from .models import COMPLETED, CRASHED, POLICY_ERROR, STEP_LIMIT, StepRecord
from .stopping import DataWatch

TOOLS = ("rebl", "gui-explorer", "scengen", "reasoningbank")
PHASES = ("test", "explore")  # explore: GUI-explorer learns the app first, without the report and without a check for the bug
SIGN_IN_STEPS = 50
SETTLE_S = 1.5  # after an action, before the stored data is read
IDLE_CALLS = 150  # so many replies of the model without one action: the tool goes round in its own loop
TIME_LIMIT_S = {"test": 90 * 60, "explore": 150 * 60}
SLOW_TEST_S = {"gui-explorer": 180 * 60}  # it compares every control of a screen as a picture, here without a graphics card
RETRY_S = (5, 10, 20, 40, 60)
SIGN_IN_GOAL = (
    "Connect the application to its account with the details in the sign-in information, and nothing else. Also finish the pages "
    "the application shows at its first start (welcome, permissions). You are done as soon as the application's main screen "
    "shows after that. The sign-in information may also describe data and later work: do none of that work, and do not open, "
    "create, change or delete anything.")


def chosen_tool() -> tuple[str, str]:
    """(tool, phase) from PARITY_TOOL and PARITY_TOOL_PHASE; ('', 'test') for our own agent."""
    tool, phase = os.environ.get("PARITY_TOOL", "").strip(), os.environ.get("PARITY_TOOL_PHASE", "").strip() or "test"
    if (tool and tool not in TOOLS) or phase not in PHASES:
        raise ConfigError(f"PARITY_TOOL is one of {', '.join(TOOLS)} and PARITY_TOOL_PHASE one of {', '.join(PHASES)}")
    return tool, phase


def needs_sign_in(signin: str) -> bool:
    return bool(signin.strip()) and not re.match(r"\s*no sign-in is needed", signin, re.I)


HOW_IT_IS_JUDGED = (  # our own agent knows it from its system message (prompts.py)
    " The test watches the data that the application stores on its server, and whether the application crashes, not the screen: "
    "what is entered or changed counts only once it is saved or sent.")


def task_text(report: str, signin: str) -> str:
    """What the tool is asked to do: the text our own agents get, the config's facts included."""
    notes = "The application is open on the phone" + (" and connected to its account already." if needs_sign_in(signin) else ".")
    notes += HOW_IT_IS_JUDGED
    if signin.strip():
        notes += (" These are the facts about the account and the data that are there, as every tool of this comparison gets them: "
                  f"{signin.strip()}")
    if "<<" in signin:
        notes += (" A word in double angle brackets, such as <<password>>, stands for a hidden value: where it has to be typed, "
                  "type the word itself and the test puts the value in.")
    return f"{report}\n\nSETUP: {notes}"


_WINDOW_TYPES = {"2": "TYPE_INPUT_METHOD", "4": "TYPE_ACCESSIBILITY_OVERLAY", "6": "TYPE_MAGNIFICATION_OVERLAY"}


def as_windows(xml: str) -> str:
    """A dump of uiautomator2, which both tools read the screen with, in the form of our own driver's dump of all windows. It
    lists the windows side by side, the status bar first: read as one tree, that strip was taken for the whole screen and every
    control of the app lay outside it (first trial, 2027-01-01)."""
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError:
        return xml
    if root.tag != "hierarchy" or not any(node.get("window-type") for node in root):
        return xml
    made = ElementTree.Element("displays")
    for number, node in enumerate(root):
        kind = node.get("window-type", "")
        window = ElementTree.SubElement(made, "window", {
            "id": str(number), "type": _WINDOW_TYPES.get(kind, kind), "layer": node.get("window-layer", "0"),
            "bounds": node.get("bounds", "")})
        ElementTree.SubElement(window, "hierarchy").append(node)
    return ElementTree.tostring(made, encoding="unicode")


def target_of(xml: str, package: str, x: Any, y: Any, kind: str, fallback: str = "") -> dict[str, Any] | None:
    """The control at a place of the screen, named as our own driver names it: the bug rules ask for these names."""
    if x is None or y is None:
        return None
    if re.fullmatch(r"\[\d+,\d+\]\[\d+,\d+\]", fallback):
        fallback = ""  # a place is no name
    try:
        elements = parse_hierarchy(as_windows(xml), package).elements
    except EnvError:
        elements = ()
    there = [e for e in elements if e.bounds and e.bounds[0] <= x <= e.bounds[2] and e.bounds[1] <= y <= e.bounds[3]]
    if kind == "type" and any(e.role == "textbox" for e in there):
        there = [e for e in there if e.role == "textbox"]
    best = min(there, key=lambda e: (e.bounds[2] - e.bounds[0]) * (e.bounds[3] - e.bounds[1]), default=None)
    if best is None:
        return {"role": "place", "name": fallback} if fallback else None
    name = fallback if best.name in ("", NAMELESS) and fallback else best.name
    return {"role": best.role, "name": name, **({"where": best.where} if best.where else {})}


class ToolPolicy:
    """Stands where our agent's policy stands in the run's record: the tool's name and the tokens it used."""

    client = None

    def __init__(self, tool: str, model: str) -> None:
        self.name = f"{tool} with {model}"
        self.used = {"calls": 0, "input_tokens": 0, "output_tokens": 0}

    def usage(self) -> dict[str, int]:
        return dict(self.used)


class ToolHost:
    """The two addresses, and the run as it is known from them."""

    def __init__(self, *, tool: str, package: str, policy: ToolPolicy, driver: Any, log: Callable[[str], None],
                 max_actions: int | None, recorder: Any = None, watch: Any = None, bug_watch: Any = None,
                 fill: Callable[[str], str] | None = None, model: str = "", base_url: str = "", key: str = "",
                 reasoning: str | None = None, sleep: Callable[[float], None] = time.sleep) -> None:
        self.tool, self.package, self.policy, self.driver, self.log = tool, package, policy, driver, log
        self.max_actions, self.recorder, self.watch, self.bug_watch = max_actions, recorder, watch, bug_watch
        self.fill = fill or (lambda text: text)
        self.model, self.base_url, self._key, self.reasoning = model, base_url.rstrip("/"), key, reasoning
        self.sleep = sleep
        self.steps: list[StepRecord] = []
        self.over: tuple[str, str] | None = None  # (status, why) once the run has to end
        self.crash: str | None = None
        self.bug_step: int | None = None
        self.crashes = 0
        self.lost = ""  # why the model could not be reached
        self.idle_calls = 0
        self.claim = ""  # what the tool said about its own result
        self._left_out: set[str] = set()  # request fields the model refuses
        self._calls = 0
        self._lock = threading.Lock()
        self._count = threading.Lock()
        self._since = time.monotonic()
        host = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_: Any) -> None:
                pass

            def do_POST(self) -> None:  # noqa: N802 - the name http.server asks for
                data = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                code, answer = host.answer(self.path, data)
                body = json.dumps(answer).encode("utf-8")
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:  # the tool has gone
                    pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def answer(self, path: str, data: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        if path.endswith("/chat/completions"):
            return self.chat(data)
        if path == "/step":
            with self._lock:
                try:
                    return 200, self.step(data)
                except EnvError as exc:
                    self.over = self.over or ("env", str(exc))
                    return 200, {"stop": True, "why": str(exc)}
        if path == "/fill":
            return 200, {"text": self.fill(str(data.get("text") or ""))}
        if path == "/claim":
            self.claim = str(data.get("text") or "")[:500]
            return 200, {}
        return 404, {"error": {"message": f"no such address: {path}"}}

    # ----- the language model -----

    def chat(self, data: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        """Pass one request on, with our model and key. A limit on the length of the answer is left out: this model's thinking
        counts towards it, and the tools' limits were set for models that do not think."""
        body = {name: value for name, value in data.items()
                if value is not None and name not in ("max_tokens", "max_completion_tokens", *self._left_out)}
        body["model"] = self.model
        if self.reasoning:
            body["reasoning_effort"] = self.reasoning
        problem = ""
        for pause in (*RETRY_S, None):
            request = urllib.request.Request(
                self.base_url + "/chat/completions", data=json.dumps(body).encode("utf-8"),
                headers={"Authorization": f"Bearer {self._key}", "Content-Type": "application/json", "User-Agent": "parity"})
            try:
                with urllib.request.urlopen(request, timeout=300) as reply:
                    answer = json.loads(reply.read())
                if not (answer.get("choices") or [{}])[0].get("message"):
                    raise ValueError(f"a reply without a message: {str(answer)[:200]}")
                self._used(data, answer)
                return 200, answer
            except urllib.error.HTTPError as exc:
                said = exc.read().decode("utf-8", "replace")
                problem = f"API error {exc.code}: {said[:300]}"
                if exc.code == 400:
                    refused = next((name for name in ("temperature", "stop", "n") if name in body and name in said), None)
                    if refused:
                        self._left_out.add(refused)
                        del body[refused]
                        continue
                if exc.code < 500 and exc.code not in (408, 409, 429):
                    if exc.code in (401, 402, 403):
                        self.lost = problem
                    self._keep(data, {"error": problem})
                    return exc.code, {"error": {"message": said[:1000], "type": "refused"}}
            except (OSError, ValueError) as exc:
                problem = f"{type(exc).__name__}: {exc}"[:300]
            if pause is not None:
                self.sleep(pause)
        self.lost = problem
        self._keep(data, {"error": problem})
        return 502, {"error": {"message": problem, "type": "lost"}}

    def _used(self, asked: dict[str, Any], answer: dict[str, Any]) -> None:
        usage = answer.get("usage") or {}
        with self._count:
            self.policy.used["calls"] += 1
            self.policy.used["input_tokens"] += int(usage.get("prompt_tokens") or 0)
            self.policy.used["output_tokens"] += int(usage.get("completion_tokens") or 0)
            self.idle_calls += 1
        self._keep(asked, {"said": answer["choices"][0]["message"].get("content"), "usage": usage})

    def _keep(self, asked: dict[str, Any], answer: dict[str, Any]) -> None:
        """Every exchange in tool-llm.jsonl, the pictures left out, and of a long conversation only its last two messages."""
        if self.recorder is None:
            return
        messages = []
        for message in (asked.get("messages") or [])[-2:]:
            content = message.get("content")
            if isinstance(content, list):
                content = [part.get("text") or "(a picture)" for part in content]
            messages.append({"role": message.get("role"), "content": content})
        with self._count:
            self._calls += 1
            row = {"call": self._calls, "after_action": len(self.steps), "asked_for": asked.get("model"),
                   "messages": len(asked.get("messages") or []), "last": messages, **answer}
            self.recorder.append("tool-llm.jsonl", json.dumps(row, ensure_ascii=False))

    # ----- the actions -----

    def step(self, data: dict[str, Any]) -> dict[str, Any]:
        """One action of the tool that is done (or failed): write it down and look whether the bug shows."""
        if self.over:
            return {"stop": True, "why": self.over[1]}
        index = len(self.steps) + 1
        kind, xml = str(data.get("type") or "wait"), str(data.get("xml") or "")
        action: dict[str, Any] = {"type": kind, "tool": data.get("raw")}
        for name in ("text", "direction", "submit"):
            if data.get(name):
                action[name] = data[name]
        step = StepRecord(index, str(data.get("note") or "")[:400], action,
                          target_of(xml, self.package, data.get("x"), data.get("y"), kind, str(data.get("name") or "")),
                          str(data.get("location") or ""), error=str(data["error"])[:300] if data.get("error") else None,
                          source=self.tool)
        self.steps.append(step)
        self.idle_calls = 0
        act_s = float(data.get("seconds") or 0)
        decide_s = max(0.0, time.monotonic() - self._since - act_s)
        self.log(f"step {index}: {step.describe()}" + (f"  FAILED: {step.error}" if step.error else ""))
        self.sleep(SETTLE_S)
        if self.recorder is not None:
            if xml:
                self.recorder.write_text(f"steps/step-{index:02d}-screen.xml", xml)
            self.recorder.tool_step(step, decide_s, act_s, self.policy.usage(), self.driver)
        if self.watch is not None and step.error is None:
            step.stored, _ = self.watch.after_step()
            if step.stored is not None and isinstance(self.watch, DataWatch):
                if self.recorder is not None:
                    self.recorder.write_json(f"steps/step-{index:02d}-state.json", self.watch.last)
                if self.bug_watch is not None:
                    shown = self.bug_watch.after_step(self.steps, self.watch.last)
                    if shown is not None and self.bug_watch.confirm(self.watch.read_now, self.steps):
                        self.bug_step = index
                        self.over = (COMPLETED, f"ended by the test after step {index}: the reported bug shows in the stored data "
                                                f"({shown})")
        crash = self.driver.crash_report()
        if crash:
            self._crashed(crash)
        if self.over is None and self.max_actions and index >= self.max_actions:
            self.over = (STEP_LIMIT, f"{index} actions, as many as every tool may take")
        self._since = time.monotonic()
        return {"stop": self.over is not None, "why": self.over[1] if self.over else ""}

    def _crashed(self, crash: str) -> None:
        """The same rule as for our own runs: a crash ends the run, unless the report is about stored data."""
        exploring = self.max_actions is None
        if self.over is None and not exploring and (self.bug_watch is None or self.crashes >= MAX_REOPENED):
            self.crash, self.over = crash, (CRASHED, "the app under test crashed")
        elif self.over is None:
            self.crashes += 1
            self.log(f"the app crashed, not the reported bug: opened again ({self.crashes})")
            self.driver.reopen_after_crash()


def sign_in(*, app: Any, driver: Any, signin: str, folder: Path, log: Callable[[str], None],
            fill: Callable[[str], str]) -> dict[str, Any]:
    """Our agent signs the app in with the config's text. What it cost is kept apart: it is part of no tool's result."""
    from .evidence import Evidence
    from .policy import LLMPolicy
    from .llm_select import build_client
    from .prompts import system_prompt

    begun = time.monotonic()
    policy = LLMPolicy(build_client(app.llm_settings(), os.environ, app.muse_chat), app.service.limits.decision_retries)
    policy.system_prompt = system_prompt("goal")
    folder.mkdir(parents=True, exist_ok=True)
    result = run_steps(
        driver=driver, policy=policy, goal=SIGN_IN_GOAL, hints=[], signin=signin, fill=fill, hide=app.redact,
        limits=dataclasses.replace(app.service.limits, max_steps=min(SIGN_IN_STEPS, app.service.limits.max_steps)),
        log=lambda text: log(f"sign-in: {text}"), recorder=Evidence(folder, app.redact))
    used = policy.usage()
    spent = {"status": result.status, "message": result.message, "steps": len(result.steps),
             "seconds": round(time.monotonic() - begun, 1),
             "tokens": int(used.get("input_tokens", 0)) + int(used.get("output_tokens", 0))}
    (folder / "sign-in.json").write_text(json.dumps(spent, indent=2) + "\n", encoding="utf-8")
    return spent


def start_tool(tool: str, phase: str, host: ToolHost, *, task_file: Path, serial: str, folder: Path) -> subprocess.Popen:
    """The tool's adapter in the tool's own Python (scripts/other_tools). It gets no key of ours."""
    home = os.environ.get("PARITY_TOOL_HOME", "").strip()
    if not home:
        raise ConfigError("PARITY_TOOL_HOME is not set: run scripts/other_tools/setup.sh first")
    python = Path(home) / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    adapter = Path(__file__).resolve().parents[2] / "scripts" / "other_tools" / f"{tool.replace('-', '_')}_adapter.py"
    env = {name: value for name, value in os.environ.items()
           if not re.search(r"KEY|TOKEN|SECRET|PASSWORD", name) and not name.startswith(("PARITY_LLM", "PYTHON"))}
    env.update(PARITY_HOST=host.url, PARITY_TOOL_SOURCE=str(Path(home) / "source"), PARITY_TOOL_PHASE=phase,
               PARITY_TASK_FILE=str(task_file), PARITY_PACKAGE=host.package, PARITY_SERIAL=serial,
               PARITY_TOOL_OUT=str(folder), PARITY_MAX_ACTIONS=str(host.max_actions or 100), PYTHONUNBUFFERED="1", PYTHONUTF8="1",
               OPENAI_API_KEY="kept-by-the-test", OPENAI_BASE_URL=host.url + "/v1", OPENAI_API_BASE=host.url + "/v1",
               OPENAI_API_MODEL=host.model)
    output = (folder / "tool-output.txt").open("ab")
    try:
        return subprocess.Popen([str(python), str(adapter)], env=env, stdin=subprocess.DEVNULL, stdout=output,
                                stderr=subprocess.STDOUT, start_new_session=os.name != "nt")
    finally:
        output.close()


def _end(process: subprocess.Popen) -> None:
    """Stop the tool, and the servers of its own that it may have left behind: they are in its process group."""
    if os.name != "nt":
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):  # nothing of the group is left
            pass
    if process.poll() is None:
        process.kill()
        process.wait(timeout=30)


def follow(host: ToolHost, process: subprocess.Popen, limit_s: float, output: Path, pause_s: float = 1.0,
           leave_s: float = 60.0) -> LoopResult:
    """Wait until the tool or the test ends the run, and say how it ended."""
    begun, told = time.monotonic(), None
    while (code := process.poll()) is None:
        if host.over and told is None:
            told = time.monotonic()  # its next question is answered with stop: time to leave by itself
        if told is not None and time.monotonic() - told > leave_s:
            break
        if host.lost:
            break
        if host.over is None and time.monotonic() - begun > limit_s:
            host.over = (STEP_LIMIT, f"the tool was still at work after {limit_s / 60:.0f} minutes")
        if host.over is None and host.idle_calls > IDLE_CALLS:
            host.over = (STEP_LIMIT, f"{host.idle_calls} replies of the model in a row without an action")
        time.sleep(pause_s)
    _end(process)
    with host._lock:  # an action that is still being judged
        pass
    if host.over and host.over[0] == "env":
        raise EnvError(host.over[1])
    if host.over:
        status, why = host.over
    elif host.lost:
        status, why = POLICY_ERROR, f"no reply from the model: {host.lost}"
    elif code:
        said = [line for line in output.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()]
        status, why = POLICY_ERROR, f"the tool stopped with an error of its own: {said[-1][:300] if said else f'exit {code}'}"
    else:
        status, why = COMPLETED, f"the tool ended by itself: {host.claim or 'it says nothing about its result'}"
    return LoopResult(status, why, host.steps, host.crash, bug_step=host.bug_step)


def run_other_tool(*, app: Any, tool: str, phase: str, policy: ToolPolicy, driver: Any, report: str, signin: str,
                   folder: Path, recorder: Any, log: Callable[[str], None], fill: Callable[[str], str], watch: Any,
                   bug_watch: Any, started: Callable[[dict[str, Any]], None], failed: str) -> LoopResult:
    """Sign in, hand the phone over, let the tool work. `started` is called with what the sign-in cost when the tool begins."""
    spent: dict[str, Any] = {"status": "not needed", "steps": 0, "seconds": 0.0, "tokens": 0}
    if needs_sign_in(signin):
        spent = sign_in(app=app, driver=driver, signin=signin, folder=folder / "sign-in", log=log, fill=fill)
        if spent["status"] != COMPLETED:
            if spent["status"] == POLICY_ERROR:
                return LoopResult(POLICY_ERROR, spent["message"], [])
            raise EnvError(f"{failed}: {spent['status']} ({spent['message']})")
    driver.hand_over()
    settings = app.llm_settings()
    exploring = phase == "explore"
    task_file = folder / "task.txt"
    task_file.write_text(task_text(report, signin), encoding="utf-8")
    host = ToolHost(
        tool=tool, package=app.service.android.package, policy=policy, driver=driver, log=log, recorder=recorder, fill=fill,
        max_actions=None if exploring else app.service.limits.max_steps,
        watch=None if exploring else watch, bug_watch=None if exploring else bug_watch,
        model=settings.model, base_url=settings.base_url or "https://api.openai.com/v1",
        key=os.environ.get(settings.key_env, "") if settings.key_env else "",
        reasoning=settings.reasoning)
    process = None
    try:
        if recorder is not None:
            recorder.tool_start(driver)
        if host.bug_watch is not None and host.watch is not None:
            now = host.watch.read_now()
            if now is not None and host.bug_watch.shows([], now):
                spent["bug_shown"] = True  # a bug of the sign-in itself: no tool may be credited with it
                log("WARNING: the stored data shows the reported bug before the tool has done anything")
        started(spent)
        process = start_tool(tool, phase, host, task_file=task_file, serial=app.service.android.serial or "emulator-5554",
                             folder=folder)
        limit = SLOW_TEST_S.get(tool, TIME_LIMIT_S[phase]) if phase == "test" else TIME_LIMIT_S[phase]
        return follow(host, process, limit, folder / "tool-output.txt")
    finally:
        if process is not None:
            _end(process)
        host.close()


