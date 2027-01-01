"""Runs ReBL (ISSTA 2024, https://github.com/datareviewtest/ReBL as set in setup.sh) on the app that is open on the phone.

Its loop, prompts, screen reading and actions are its own code, unchanged. Changed from here, because it cannot run without:
the address of the language model (its code names gpt-4), the folder its chat history goes to, the place of its prompt file
when a conversation is summarised, and its crash check, whose call and definition do not have the same arguments.
"""
import os
import shutil
import sys

from bridge import Action, Stop, claim, fill

source = os.path.join(os.environ["PARITY_TOOL_SOURCE"], "Automation")
os.chdir(source)
sys.path.insert(0, source)
os.makedirs("chat_history", exist_ok=True)
shutil.copy("prompts/training_prompts_ori.json", "training_prompts_ori.json")

import openai  # noqa: E402

openai.api_base = os.environ["OPENAI_API_BASE"]
import bug_validation  # noqa: E402
import handle_command as actions  # noqa: E402
import reproduction  # noqa: E402

KINDS = {"click": "click", "long_click": "long_press", "set_text": "type", "scroll": "scroll", "swipe": "scroll",
         "back": "back", "Navigate up": "back", "wait": "wait"}
_handle = actions.handle_command


def place(device, command, elements):
    """The centre of the control a command is for, found the way ReBL's own execute() finds it, and the control's words."""
    feature = command.get("feature")
    if not isinstance(feature, str):
        return None, None, ""
    element, _ = actions.get_element(elements, command)
    bounds = element.attrib.get("bounds", "") if element is not None else feature
    centre = actions.get_center_if_coordinate(bounds)
    if centre is None:
        try:
            box = actions.locate_ui_object(device, feature, None, command.get("index", 0)).info["bounds"]
            centre = [(box["left"] + box["right"]) // 2, (box["top"] + box["bottom"]) // 2]
        except Exception:  # noqa: BLE001 - ReBL will not find it either
            return None, None, feature
    return centre[0], centre[1], feature


def handle(command, device, elements, package):
    if command.get("action") == "complete":
        return _handle(command, device, elements, package)
    if command.get("action") == "multiple_selection" and isinstance(command.get("features"), list) and command["features"]:
        command = dict(command, feature=command["features"][0])
    x, y, name = place(device, command, elements)
    kind = KINDS.get(command.get("action"), str(command.get("action")))
    if command.get("action") == "multiple_selection":
        kind = "long_press"
    action = Action(device, kind, x, y, name, raw=command, text=command.get("input_text"),
                    direction=command.get("to_direction") or command.get("target_direction"))
    real = dict(command, input_text=fill(command["input_text"])) if command.get("input_text") else command
    try:
        status = _handle(real, device, elements, package)
    except Exception as exc:
        action.done(error=f"{type(exc).__name__}: {exc}")
        raise
    action.done(error=None if status is True or status is None else f"ReBL: {status}")
    return status


_convert, said = reproduction.convert_message_to_command_list, []


def convert(message):
    """What ReBL says about the bug ends its run, whether it is 'success' or 'fail'."""
    commands = _convert(message)
    said[:] = [command for command in commands[:1] if isinstance(command, dict) and command.get("result")]
    return commands


reproduction.convert_message_to_command_list = convert
reproduction.handle_command = handle
reproduction.check_crash = lambda *args: bug_validation.check_crash(args[3] if len(args) > 1 else args[0])

# read_bug_report() takes the app's name from the 12th character of the path up to "_issue".
folder = "./BRs/apps/"
os.makedirs(folder, exist_ok=True)
report = f"{folder}{os.environ['PARITY_PACKAGE']}_issue.txt"
shutil.copy(os.environ["PARITY_TASK_FILE"], report)
try:
    reproduction.main(os.environ["PARITY_SERIAL"].removeprefix("emulator-"), report)
    claim(f"ReBL says: {said[0]}" if said else "ReBL saw a crash or an error message")
except Stop as stop:
    print(f"stopped by the test: {stop}")
