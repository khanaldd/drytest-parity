"""Runs GUI-explorer (ACL 2025, https://github.com/JiuTian-VL/GUI-explorer as set in setup.sh) on the app that is open.

PARITY_TOOL_PHASE=explore: its own exploration_and_mining.py with its default settings, ended after PARITY_MAX_ACTIONS actions in
all; what it has mined goes to PARITY_KNOWLEDGE. PARITY_TOOL_PHASE=test: its agent gets the bug report as its task, with its own
two servers (embedding on the processor, retrieval over that knowledge only: nothing of the knowledge base it is published with).
"""
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

from bridge import Action, Stop, claim, fill

source, out = os.environ["PARITY_TOOL_SOURCE"], os.environ["PARITY_TOOL_OUT"]
knowledge = os.environ["PARITY_KNOWLEDGE"]
os.environ.update(TURN_ON_DEMO_MODE="False", SERVER_EMBEDDING_DEVICE="cpu", CLIENT_EMBEDDING_DEVICE="server",
                  SERVER_EMBEDDING_ENDPOINT="http://127.0.0.1:8765", RAG_SERVER_ENDPOINT="http://127.0.0.1:8769",
                  KNOWLEDGE_BASE_ABSOLUTE_ROOT_PATH=knowledge, HF_ENDPOINT="https://huggingface.co")
os.chdir(source)
sys.path.insert(0, source)

from MLLM_Agent import GUI_explorer as agent_code  # noqa: E402
from utils.utils import save_object_to_disk  # noqa: E402

KINDS = {"click": "click", "double_tap": "click", "long_press": "long_press", "input_text": "type", "scroll": "scroll",
         "swipe": "scroll", "navigate_back": "back", "keyboard_enter": "press", "wait": "wait"}
phase, limit, serial = os.environ["PARITY_TOOL_PHASE"], int(os.environ["PARITY_MAX_ACTIONS"]), os.environ["PARITY_SERIAL"]
_execute = agent_code.execute_adb_action
taken, inside = 0, False


class Explored(Exception):
    """The exploration has had its actions."""


def execute(action, device_controller, screen_elements=None, screen_size=None):
    global taken, inside
    if inside or action.action_type == "answer":  # typing starts with a click of its own: one action, as in our own runs
        return _execute(action, device_controller, screen_elements, screen_size)
    if phase == "explore" and taken >= limit:
        raise Explored
    x, y, name = action.x, action.y, ""
    if action.index is not None and screen_elements and 0 <= action.index < len(screen_elements):
        element = screen_elements[action.index]
        name = element.text or element.content_description or ""
        if element.bbox_pixels is not None:
            x, y = (int(value) for value in element.bbox_pixels.center)
    kind = KINDS.get(action.action_type, action.action_type)
    doing = Action(device_controller.u2d, kind, x, y, name, raw=action.json_str(), direction=action.direction,
                   text="Enter" if kind == "press" else action.text, submit=kind == "type")
    told, action.text = action.text, fill(action.text)
    taken, inside = taken + 1, True
    try:
        if kind == "type" and not device_controller.u2d.is_input_ime_installed():
            # It types through the keyboard of its library ("adb broadcasts the input"). The library brings that keyboard onto the
            # phone only after a first try another way, and clearing a field that other way fails on newer Android versions.
            device_controller.u2d.set_input_ime(True)
        result = _execute(action, device_controller, screen_elements, screen_size)
    except Exception as exc:
        doing.done(error=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        action.text, inside = told, False
    doing.done()
    return result


agent_code.execute_adb_action = execute
# Its file format, packed less tightly: at its level 20 a task of 30 steps takes minutes to save, with the same content.
agent_code.save_object_to_disk = lambda what, path, compress_level=3: save_object_to_disk(what, path, 3)


def without_pictures(steps):
    """A step keeps five full pictures (40 MB) that only the saved file needs; 100 of them do not fit beside the phone."""
    for step in steps:
        for name, value in step.items():
            if name.endswith(("screenshot", "screenshot_with_som")):
                step[name] = None
    return steps


def server(module, port, minutes):
    log = open(os.path.join(out, f"{module.replace('.', '-')}.txt"), "ab")
    process = subprocess.Popen([sys.executable, "-m", module], cwd=source, stdout=log, stderr=subprocess.STDOUT)
    end = time.monotonic() + minutes * 60
    while time.monotonic() < end:
        if process.poll() is not None:
            break
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5)
            return process
        except urllib.error.HTTPError:
            return process
        except OSError:
            time.sleep(2)
    process.kill()
    raise RuntimeError(f"{module} did not start; see its log")


def explore():
    """exploration_and_mining.py as it is, but the exploration ends at the limit, and the mining leaves out the steps it would
    fall over: those without a screen after them (an answer of the model that was no action) and those outside the app."""
    run = agent_code.GUI_explorer.run

    def run_capped(self, task, max_rounds=30, **more):
        if taken >= limit:
            raise Explored
        return without_pictures(run(self, task, max_rounds=min(max_rounds, limit - taken), **more))

    agent_code.GUI_explorer.run = run_capped
    # It begins without knowledge, and its server would load what is mined only when it is started again: every search of the
    # exploration finds nothing. Said at once here, instead of after a minute of the processor for each screen.
    agent_code.retrieval_batch_api = lambda queries, **_: [[] for _ in queries]
    with open("exploration_and_mining.py", encoding="utf-8") as file:
        code = file.read()
    for old, new in (("    auto_exploration(\n        package_name=args", "    until_the_limit(auto_exploration)(\n        package_name=args"),
                     ("            update_trajectory_to_knowledge(\n", "            usable_steps(update_trajectory_to_knowledge)(\n")):
        if code.count(old) != 1:
            raise RuntimeError("exploration_and_mining.py is not the version this was written for")
        code = code.replace(old, new)

    def until_the_limit(function):
        def explore_until(**more):
            try:
                function(**more)
            except Explored:
                print(f"the exploration has had its {limit} actions")
        return explore_until

    def usable_steps(function):
        def mine(trajectory_data, knowledge_data, **more):
            steps = [step for step in trajectory_data
                     if step["after_screenshot"] is not None and step["top_app_package_name"] in knowledge_data]
            print(f"mining {len(steps)} of {len(trajectory_data)} steps")
            try:
                function(trajectory_data=steps, knowledge_data=knowledge_data, **more)
            except Exception as exc:  # noqa: BLE001 - what the other trajectories taught is kept
                print(f"this trajectory could not be mined to its end: {type(exc).__name__}: {exc}")
        return mine

    os.makedirs(knowledge, exist_ok=True)
    save_object_to_disk({}, os.path.join(knowledge, "knowledge_data.pkl"), compress_level=20)
    sys.argv = ["exploration_and_mining.py", "-device_serial", serial, "-package_name", os.environ["PARITY_PACKAGE"],
                "-output_dir", os.path.join(out, "exploration")]
    exec(compile(code, "exploration_and_mining.py", "exec"),
         {"__name__": "__main__", "__file__": "exploration_and_mining.py", "until_the_limit": until_the_limit,
          "usable_steps": usable_steps})
    from utils.memory import load_knowledge_raw_data
    found = sum(len(app["knowledge"]) for app in load_knowledge_raw_data(knowledge).values())
    shutil.rmtree(os.path.join(out, "exploration"), ignore_errors=True)  # gigabytes of pictures, mined now
    claim(f"explored with {taken} actions, {found} pieces of knowledge")


def test():
    with open(os.environ["PARITY_TASK_FILE"], encoding="utf-8") as file:
        task = file.read()
    step = agent_code.GUI_explorer.step

    def step_and_forget(self, goal):
        without_pictures(self.history)
        return step(self, goal)

    agent_code.GUI_explorer.step = step_and_forget
    agent_code.save_object_to_disk = lambda *_, **__: None  # our record of the run has every screen
    steps = agent_code.GUI_explorer(device_serial=serial).run(task, max_rounds=limit, step_data_output_dir=os.path.join(out, "agent"))
    claim(f"GUI-explorer: {steps[-1].get('summary') if steps else 'nothing done'}")


servers = []
try:
    servers.append(server("utils.embedding_pipeline", 8765, 20))
    if phase == "explore":
        from utils.memory import load_memory
        load_memory([])  # one picture goes through its model: a fault there shows now, not after an hour of exploring
        explore()
    else:
        servers.append(server("utils.retrieval", 8769, 30))
        test()
except Stop as stop:
    print(f"stopped by the test: {stop}")
finally:
    for process in servers:
        process.kill()
