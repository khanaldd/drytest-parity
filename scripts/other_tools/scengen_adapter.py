"""Runs ScenGen (TOSEM 2026, https://github.com/TASIRGroup/ScenGen as set in setup.sh) on the app that is open on the phone.

Its loop, prompts, picture reading, choice of controls, own checks and actions are its own code. The bug report is its task
("description"), the facts about the account are its "extra-info". Changed from here, because it cannot run without:
the address of the language model; the app and the task, which come from the test instead of its conf.json; a colour its settings
leave out (for a picture nothing uses); the numbers on the marked screen, which its prompts speak of and its published code does
not draw; the size of the picture in which it looks for blank boxes; the question which app is in front, whose answer newer Android
versions give elsewhere; and the start of the app, which brings back the one that is open instead of opening a second one. Its text
reader is loaded once, not four models again for every screen: it is the one of the four that it asks for, so it reads the same.
"""
import os
import re
import subprocess
import sys

from bridge import Action, Stop, claim, fill

source, serial, package = os.environ["PARITY_TOOL_SOURCE"], os.environ["PARITY_SERIAL"], os.environ["PARITY_PACKAGE"]
MODEL = "ch_ppocr_mobile_v2.0"
os.chdir(source)
sys.path.insert(0, source)
for folder in ("ip", "ocr", "merge", "data/input", "data/script", "data/chat", "data/xml", "data/apk"):
    os.makedirs(folder, exist_ok=True)


def text_reader():
    """Its OCRDetector with the one model that its text detection asks for, made as in its ocr.py."""
    from paddleocr import PaddleOCR
    import testbot.uied.detect_text.text_detection as detection

    model = PaddleOCR(lang="ch", det_model_dir=f"{MODEL}_det_infer", cls_model_dir=f"{MODEL}_cls_infer",
                      rec_model_dir=f"{MODEL}_rec_infer", use_gpu=False, total_process_num=os.cpu_count(), use_mp=True,
                      show_log=False)

    class OneReader:
        def get_model(self, name):
            if name != f"{MODEL}_xx":
                raise RuntimeError(f"ScenGen asks for another text model: {name}")
            return model

    detection.OCRDetector = OneReader


def numbers():
    """Its own drawing of each control's number, which merge.py has switched off: its prompts ask the model for that number."""
    import testbot.uied.detect_merge.merge as merging

    boxes = merging.show_elements

    def show_elements(org_img, eles, **more):
        board = boxes(org_img, eles, **more)
        for element in eles:
            element.visualize_element(board, mark_bbox=False, mark_id=True)
        return board

    merging.show_elements = show_elements


def blank_boxes():
    """It deletes boxes that hold nothing. The boxes are in the measure of its shrunk screen, but it cuts them out of the full
    picture: on a phone of 2400 lines it looks at another place and deletes most controls (first trial, 43 shapes became 1). It
    gets the picture in the size its boxes are measured in."""
    import cv2
    import testbot.uied.detect_merge.merge as merging
    from testbot.uied.detect import WidgetDetector

    remove, height = merging.remove_fragments, WidgetDetector().resize_length

    def remove_fragments(elements, img_path):
        screen = cv2.imread(img_path)
        small = os.path.join("merge", "shrunk.png")
        cv2.imwrite(small, cv2.resize(screen, (int(height * screen.shape[1] / screen.shape[0]), height)))
        return remove(elements, small)

    merging.remove_fragments = remove_fragments


from testbot.uied.CONFIG_UIED import Config  # noqa: E402

Config.COLOR = {}
text_reader()
numbers()
blank_boxes()
if sys.argv[1:] == ["prepare"]:  # setup.sh: the models are fetched, and every part can be loaded
    import testbot.core  # noqa: F401
    sys.exit()

import openai  # noqa: E402
import uiautomator2  # noqa: E402 - only to note the screen and the app in front for the record
from testbot import core, llm  # noqa: E402
from testbot.device import Device, DeviceManager  # noqa: E402

# Its version of the library does not know OPENAI_BASE_URL: without this it would ask OpenAI itself.
llm.client = openai.OpenAI(base_url=os.environ["OPENAI_BASE_URL"])
phone = uiautomator2.connect(serial)
KINDS = {"touch": "click", "input": "type", "scroll": "scroll", "back": "back", "wait": "wait"}


def adb(*words):
    return subprocess.run(["adb", "-s", serial, "shell", *words], capture_output=True, text=True).stdout.strip()


def first_screen(*of):
    """package/activity that Android opens for an app, or for the home button."""
    found = re.findall(r"^\S+/\S+$", adb("cmd", "package", "resolve-activity", "--brief", "-a", "android.intent.action.MAIN", *of),
                       re.M)
    return found[-1] if found else ""


class Phone(DeviceManager):
    def get_current_app_message(self):
        now = phone.app_current()
        return now.get("package") or "", now.get("activity") or ""

    def launch_app(self, app_package, app_launch_activity):
        adb("am", "start", "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER",
            "-n", f"{app_package}/{app_launch_activity}")
        return f"start {app_package}"

    def op_input(self, text):
        said = super().op_input(fill(text))
        return said if "<<" not in text else "input text (with a hidden value)"


_execute = core.ActionExecutor.execute


def execute(self, memory):
    """One action of ScenGen, as its executor does it. Filling a field starts with a touch: one action, as in our own runs."""
    action, x, y, error = memory.performed_actions[-1], None, None, None
    kind, control = KINDS.get(action["action-type"], action["action-type"]), action.get("target-widget")
    text, direction = action.get("input-text"), action.get("scroll-direction")
    if kind == "back" and action["intent"] == "NEED-BACK":  # it takes its last action back: for a text, by deleting it
        undone = memory.performed_actions[-2]
        kind = {"input": "press", "scroll": "scroll"}.get(undone["action-type"], "back")
        text = "Delete" if kind == "press" else None
    if kind in ("click", "type"):
        if isinstance(control, dict) and control.get("position"):
            ratio = self.device_manager.resize_ratio or 1
            x, y = (int(value // ratio) for value in self.get_touch_coordinate(control["position"], action.get("position") or "self"))
        elif kind == "click":
            error = "ScenGen: unknown widget position"
        if kind == "type" and text is None:
            error = "ScenGen: no text for input action"
    # a control without a name of its own gets the text read from the picture, never the model's words for it
    name = str(control.get("text_content") or "").replace("\n", " ") if isinstance(control, dict) else ""
    doing = Action(phone, kind, x, y, name, raw={key: value for key, value in action.items() if key != "screenshot"},
                   note=action.get("intent") or "", text=text, direction=str(direction).lower() if direction else None)
    try:
        _execute(self, memory)
    except Exception as exc:
        doing.done(error=f"{type(exc).__name__}: {exc}")
        raise
    doing.done(error=error)


core.ActionExecutor.execute = execute
with open(os.environ["PARITY_TASK_FILE"], encoding="utf-8") as file:
    report, _, facts = file.read().partition("\n\nSETUP: ")
opens = first_screen("-c", "android.intent.category.LAUNCHER", package).partition("/")[2]
try:
    if not opens:
        raise RuntimeError(f"{package} has no first screen")
    core.APPS["app"] = {"id": "app", "name": package, "package": package, "launch-activity": opens}
    core.SCENARIOS["bug"] = {"id": "bug", "name": "bug report", "description": report.strip(),
                             "extra-info": {"setup": facts.strip()}}
    manager = Phone(device=Device(device_id=serial), base_dir=source)
    manager.default_package = first_screen("-c", "android.intent.category.HOME").partition("/")[0]  # left the app: it opens it again
    agent = core.TestAgent(device_manager=manager, base_dir=source)
    agent.initialize(app_id="app", scenario_id="bug")
    while agent.state not in ("FAILED", "END", "ERROR"):
        agent.step()
    claim({"END": "ScenGen says: the task is completed", "FAILED": "ScenGen gave up: its corrections did not help",
           "ERROR": "ScenGen stopped: an answer of the model it could not use"}[agent.state])
except Stop as stop:
    print(f"stopped by the test: {stop}")
