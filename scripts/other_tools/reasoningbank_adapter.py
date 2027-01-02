"""Runs the agent of ReasoningBank (ICLR 2026, https://github.com/google-research/reasoning-bank as set in setup.sh) on the app
that is open on the phone, with the memory items that bank.py made.

The agent is the authors' own (WebArena/agents/legacy) with the settings of their run.py: its prompt, its history of thoughts and
actions, its error logs, its retries, temperature 0.7, the screen as text and not as a picture, the memory items at the end of the
system message. A message to the user ends the run, as in WebArena. Nothing of our own agent is in it: no check of the report, no
further attempts, no plans, no loop guard. Changed from here, because it cannot run without:
the browser is a phone (the screen in the text form of its library BrowserGym; its actions, as far as a phone has them, and
long_click, go_back and open_app, which a browser does not need); the words "web" and "browser" in two of its prompts; the address
of the language model. Its limit of 30 answers is replaced by the limit that every tool of this comparison has."""
import math
import os
import sys
import time
import xml.etree.ElementTree as ElementTree
from pathlib import Path

from bridge import Action, claim, fill as real_text

sys.path[:0] = [os.path.join(os.environ.get("PARITY_TOOL_SOURCE", ""), "WebArena"), str(Path(__file__).resolve().parents[2] / "src")]

from parity.drivers.android import _NAME_SIGN, encode_input_text, quote_for_device_shell, tap_point  # noqa: E402
from parity.drivers.android_parse import parse_hierarchy  # noqa: E402 - the same reading of a screen as our own agent's
from parity.models import PRESS_KEYS  # noqa: E402
from parity.other_tools import as_windows  # noqa: E402

KEYS = {**PRESS_KEYS, "Delete": 112}
GREETING = "Hi! I am your UI assistant, I can perform web tasks for you. What can I help you with?"  # BrowserGym's first message
WORDS = {  # in the system message and in the instructions
    "solve a web task based on the content of the page": "solve a task in an Android application based on the content of the screen",
    "interact with the page": "interact with the screen",
    "sent to the browser and you will receive a new page": "sent to the phone and you will receive a new screen",
    "perform tasks using a web browser": "perform tasks using an Android application",
    "access to a web browser that": "access to an Android phone that",
    "the current state of the page": "the current state of the screen",
    "perform web tasks": "perform tasks",
}


def for_a_phone(text: str) -> str:
    for old, new in WORDS.items():
        text = text.replace(old, new)
    return text


# ----- the actions: what the agent is told about them, in BrowserGym's own form and, where the action is the same, its words -----


def scroll(delta_x: float, delta_y: float):
    """
    Scroll horizontally and vertically. Amounts in pixels, positive for right or down scrolling, negative for left or up scrolling.

    Examples:
        scroll(0, 800)
        scroll(-500.2, -1000.5)
    """


def fill(bid: str, value: str):
    """
    Fill out a form field. It focuses the element and enters the text in place of what it holds. It works for textbox elements.

    Examples:
        fill('237', 'example value')
        fill('45', "multi-line\\nexample")
        fill('a12', "example with \\"quotes\\"")
    """


def click(bid: str):
    """
    Click an element.

    Examples:
        click('a51')
        click('b22')
        click('48')
    """


def dblclick(bid: str):
    """
    Double click an element.

    Examples:
        dblclick('12')
    """


def long_click(bid: str):
    """
    Press an element and hold it.

    Examples:
        long_click('12')
    """


def press(bid: str, key_comb: str):
    """
    Focus the matching element and press a key. It accepts these names: KEYS.

    Examples:
        press('88', 'Backspace')
        press('a26', 'Enter')
    """


def focus(bid: str):
    """
    Focus the matching element.

    Examples:
        focus('b455')
    """


def clear(bid: str):
    """
    Clear the input field.

    Examples:
        clear('996')
    """


def drag_and_drop(from_bid: str, to_bid: str):
    """
    Perform a drag & drop. Press the element that will be dragged, move to the element that will receive the drop and let go.

    Examples:
        drag_and_drop('56', '498')
    """


def go_back():
    """
    Press the back key of the phone.

    Examples:
        go_back()
    """


def open_app():
    """
    Bring the application to the front again after it was left.

    Examples:
        open_app()
    """


press.__doc__ = press.__doc__.replace("KEYS", ", ".join(KEYS))
ACTIONS = [scroll, fill, click, dblclick, long_click, press, focus, clear, drag_and_drop, go_back, open_app]


# ----- the screen -----


class Screen:
    """One dump of the phone's screen as the accessibility tree that BrowserGym makes its text from."""

    def __init__(self, xml: str, package: str, ids: dict):
        xml = as_windows(xml)
        seen = parse_hierarchy(xml, package)
        self.elements, counted = {}, {}
        for element in seen.elements:
            kind = (element.role, element.name)
            counted[kind] = counted.get(kind, 0) + 1
            # The same control keeps its id as long as it is there, as in a browser.
            self.elements[ids.setdefault((*kind, counted[kind]), str(len(ids) + 1))] = element
        root = ElementTree.fromstring(xml)
        self.area = self._scrolled(root, package)
        self.keyboard = self._keyboard(root)
        self.tree = self._tree(root, package, set(seen.text.split(" | ")))

    @staticmethod
    def _box(node):
        try:
            x1, y1, x2, y2 = (int(n) for n in node.get("bounds", "").replace("][", ",").strip("[]").split(","))
        except ValueError:
            return None
        return (x1, y1, x2, y2) if x2 > x1 and y2 > y1 else None

    def _scrolled(self, root, package):
        boxes = [self._box(node) for node in root.iter("node") if node.get("scrollable") == "true" and node.get("package") == package]
        return max(filter(None, boxes), key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), default=None)

    def _keyboard(self, root):
        """The line at which the open keyboard begins."""
        keys = [self._box(node) for window in root.iter("window") if window.get("type") == "TYPE_INPUT_METHOD"
                for node in window.iter("node") if node.get("clickable") == "true"]
        return min((box[1] for box in keys if box), default=None)

    def _tree(self, root, package, texts):
        nodes = [{"nodeId": "0", "role": {"value": "RootWebArea"}, "name": {"value": package}, "properties": [], "childIds": []}]
        left = dict(self.elements)

        def add(above, role, name, bid=None, value="", properties=()):
            made = {"nodeId": str(len(nodes)), "role": {"value": role}, "name": {"value": name}, "childIds": [],
                    "properties": [{"name": n, "value": {"value": v}} for n, v in properties]}
            if bid is not None:
                made["browsergym_id"] = bid
            if value:
                made["value"] = {"value": value}
            nodes.append(made)
            above["childIds"].append(made["nodeId"])
            return made

        def control(above, bid):
            element = left.pop(bid)
            told = [("where", element.where)] if element.where else []
            told += [("checked", element.checked)] if element.checked is not None else []
            told += [(name, True) for name in ("focused", "selected", "required") if getattr(element, name)]
            told += [("disabled", True)] if not element.enabled else []
            return add(above, element.role, element.name, bid, element.value, told)

        def walk(node, above):
            box = self._box(node)
            bid = next((bid for bid, element in left.items() if box and element.bounds == box), None)
            if bid is not None:
                above = control(above, bid)
            else:
                label = " ".join((node.get("text") or node.get("content-desc") or "").split())
                if label and label in texts:
                    add(above, "StaticText", label)
            for child in node:
                walk(child, above)

        for hierarchy in root.iter("hierarchy"):
            for node in hierarchy:
                walk(node, nodes[0])
        for bid in list(left):  # a star of a rating, a number of a clock face: parts of one node
            control(nodes[0], bid)
        return {"nodes": nodes}

    def text(self):
        from browsergym.utils.obs import flatten_axtree_to_str
        return flatten_axtree_to_str(self.tree)


class Phone:
    """BrowserGym's environment with a phone in the place of the browser."""

    def __init__(self, device, package, sleep=time.sleep):
        self.device, self.package, self.sleep, self.ids = device, package, sleep, {}
        self.error, self.messages, self.at = "", [], (0, 0)

    def read(self, xml=None):
        for again in range(5):
            try:
                return Screen(xml if xml and not again else self.device.dump_hierarchy(), self.package, self.ids)
            except Exception:  # noqa: BLE001 - a screen in the middle of a change cannot be read
                if again == 4:
                    raise
                self.sleep(1)

    def observe(self):
        return {"axtree_txt": self.read().text(), "pruned_html": "", "last_action_error": self.error,
                "chat_messages": list(self.messages), "goal": ""}

    def run(self, calls):
        """One answer of the agent: its actions one after another; an error leaves out the rest, as in BrowserGym."""
        self.error = ""
        try:
            for name, arguments in calls:
                plain = [a for a in arguments if not hasattr(a, "name")]
                named = {a.name: a.value for a in arguments if hasattr(a, "name")}
                getattr(self, f"do_{name}")(*plain, **named)
                if self.messages[-1]["role"] == "assistant":
                    return
        except Exception as exc:  # noqa: BLE001 - the agent reads it and goes on
            self.error = f"{type(exc).__name__}: {exc}"

    # Each of them is one action for the test, whether it worked or not.

    def _do(self, kind, raw, act, bid=None, **more):
        action = Action(self.device, kind, raw=raw, **more)
        try:
            element = None
            if bid is not None:
                element = self._find(action, bid)
            act(element)
        except Exception as exc:
            action.done(error=f"{type(exc).__name__}: {exc}")
            raise
        action.done()

    def _find(self, action, bid):
        screen = self.read(action.data["xml"])
        element = screen.elements.get(str(bid))
        if element is not None and element.bounds and screen.keyboard is not None and self._point(element, screen)[1] >= screen.keyboard:
            self.device.press("back")  # closes the keyboard, which lies over the element
            self.sleep(0.7)
            screen = self.read()
            element = screen.elements.get(str(bid))
        if element is None or not element.bounds:
            raise ValueError(f'Could not find element with bid "{bid}"')
        self.at = x, y = self._point(element, screen)
        action.data.update(x=x, y=y, name=element.name)
        return element

    @staticmethod
    def _point(element, screen):
        """A point of it that no other control covers, as for our own agent: a tap on the middle of what surrounds an open menu
        would land on the menu. A browser makes sure of this by itself."""
        return tap_point(element, screen.elements.values())

    def _focus(self, element):
        """Only a tap can focus a text field. Anything else would be pressed by it, which a browser's focus does not do."""
        if element.role == "textbox" and not element.focused:
            self.device.click(*self.at)
            self.sleep(0.7)

    def _enter(self, element, value):
        if element.role != "textbox":  # refused before anything is touched, as in a browser
            raise ValueError("Element is not a textbox element")
        self._focus(element)
        field = self.device(focused=True)
        if not field.exists:
            raise ValueError("Element could not be focused")
        text = real_text(value)
        if not _NAME_SIGN.search(text):
            return field.set_text(text)
        # A browser's fill() tells the page that a text was entered. Some apps list the people for an "@" only when a key is
        # pressed, so the last letter is a key, as for our own agent.
        field.set_text("")
        self.sleep(0.3)
        field.set_text(text[:-1])
        self.device.shell("input text " + quote_for_device_shell(encode_input_text(text[-1])))
        self.sleep(0.7)
        if field.get_text() != text:  # the key was lost: the whole text at once, as for our own agent
            field.set_text(text)

    def do_noop(self, wait_ms=1000):
        self._do("wait", f"noop({wait_ms})", lambda _: self.sleep(min(float(wait_ms), 10000) / 1000))

    def do_send_msg_to_user(self, text):
        self.messages.append({"role": "assistant", "message": str(text)})

    def do_click(self, bid):
        self._do("click", f"click({bid!r})", lambda _: self.device.click(*self.at), bid)

    def do_dblclick(self, bid):
        self._do("click", f"dblclick({bid!r})", lambda _: self.device.double_click(*self.at), bid)

    def do_long_click(self, bid):
        self._do("long_press", f"long_click({bid!r})", lambda _: self.device.long_click(*self.at, 1.0), bid)

    def do_focus(self, bid):
        self._do("click", f"focus({bid!r})", self._focus, bid)

    def do_fill(self, bid, value):
        self._do("type", f"fill({bid!r}, {value!r})", lambda e: self._enter(e, str(value)), bid, text=str(value))

    def do_clear(self, bid):
        self._do("type", f"clear({bid!r})", lambda e: self._enter(e, ""), bid, text="")

    def do_press(self, bid, key_comb):
        def act(element):
            if key_comb not in KEYS:
                raise ValueError(f"Unknown key: {key_comb!r}. The names are {', '.join(KEYS)}")
            self._focus(element)
            self.device.shell(["input", "keyevent", str(KEYS[key_comb])])
        self._do("press", f"press({bid!r}, {key_comb!r})", act, bid, text=str(key_comb))

    def do_drag_and_drop(self, from_bid, to_bid):
        action_raw = f"drag_and_drop({from_bid!r}, {to_bid!r})"

        def act(_):
            screen = self.read()
            to = screen.elements.get(str(to_bid))
            if to is None or not to.bounds:
                raise ValueError(f'Could not find element with bid "{to_bid}"')
            self.device.drag(*self.at, *self._point(to, screen), 1.0)
        self._do("drag", action_raw, act, from_bid)

    def do_scroll(self, delta_x, delta_y):
        def act(_):
            screen = self.read()
            if screen.keyboard is not None:
                self.device.press("back")
                self.sleep(0.7)
                screen = self.read()
            width, height = self.device.window_size()
            x1, y1, x2, y2 = screen.area or (0, int(height * 0.1), width, int(height * 0.9))
            x, y = (x1 + x2) // 2, (y1 + y2) // 2
            most_x, most_y = (x2 - x1) * 0.6, (y2 - y1) * 0.6
            times = min(8, max(1, math.ceil(max(abs(delta_x) / most_x, abs(delta_y) / most_y))))
            dx = max(-most_x, min(most_x, delta_x / times)) / 2
            dy = max(-most_y, min(most_y, delta_y / times)) / 2
            for _ in range(times):
                self.device.swipe(int(x + dx), int(y + dy), int(x - dx), int(y - dy), 0.4)
        way = ("down" if delta_y > 0 else "up") if abs(delta_y) >= abs(delta_x) else ("right" if delta_x > 0 else "left")
        self._do("scroll", f"scroll({delta_x}, {delta_y})", act, direction=way)

    def do_go_back(self):
        self._do("back", "go_back()", lambda _: self.device.press("back"))

    def do_open_app(self):
        self._do("open_app", "open_app()", lambda _: self.device.app_start(self.package))


# ----- the authors' agent -----


def make_agent(memory_path):
    from agents.legacy import dynamic_prompting as prompting
    from agents.legacy.agent import GenericAgentArgs
    from agents.legacy.utils import chat_api
    from browsergym.core.action.highlevel import HighLevelActionSet
    from langchain_openai import ChatOpenAI

    # Its import of this class is commented out. The test answers each request and repeats it itself when the service fails.
    chat_api.ChatOpenAI = lambda **more: ChatOpenAI(**more, timeout=3600, max_retries=0)
    prompting._get_action_space = lambda flags: HighLevelActionSet(
        subsets=["chat", "custom"], custom_actions=ACTIONS, multiaction=flags.multi_actions, strict=flags.is_strict,
        demo_mode=flags.demo_mode)
    prompting.SystemPrompt._prompt = for_a_phone(prompting.SystemPrompt._prompt)
    instructions = prompting.ChatInstructions.__init__

    def for_phone(self, chat_messages, visible=True):
        instructions(self, [], visible)
        said = self._prompt
        instructions(self, chat_messages, visible)
        self._prompt = for_a_phone(said) + self._prompt[len(said):]  # the report keeps its own words

    prompting.ChatInstructions.__init__ = for_phone
    return GenericAgentArgs(  # run.py, word for word but for the model; its name only chooses the way to count tokens
        chat_model_args=chat_api.ChatModelArgs(model_name="openai/gpt-4o", temperature=0.7, max_total_tokens=128_000,
                                               max_input_tokens=126_000, max_new_tokens=65_536),
        flags=prompting.Flags(use_html=False, use_ax_tree=True, use_thinking=True, use_error_logs=True, use_memory=False,
                              use_history=True, use_diff=False, use_past_error_logs=True, use_action_history=True,
                              multi_actions=True, use_abstract_example=True, use_concrete_example=True, use_screenshot=False,
                              enable_chat=True, demo_mode="default", memory_path=memory_path)).make_agent()


def work(agent, phone, task):
    """BrowserGym's loop: observe, ask, act, until the agent sends a message or has no valid answer. The test ends it otherwise."""
    from browsergym.core.action.parsers import highlevel_action_parser

    phone.messages = [{"role": "assistant", "message": for_a_phone(GREETING)}, {"role": "user", "message": task}]
    while True:
        answer, _ = agent.get_action(phone.observe())
        if answer is None:
            return "no valid answer after its 6 tries"
        phone.run(sum(highlevel_action_parser.search_string(answer).as_list(), []))
        if phone.messages[-1]["role"] == "assistant":
            return f"its message to the user: {phone.messages[-1]['message']}"


if __name__ == "__main__":
    from bridge import Stop

    if sys.argv[1:] == ["prepare"]:  # setup.sh: everything loads, and the token counter is fetched
        from agents.legacy.utils.llm_utils import count_tokens
        make_agent(None)
        print("ready", count_tokens("ready", model="openai/gpt-4o"))
        raise SystemExit
    import uiautomator2

    try:
        claim(work(make_agent(os.environ["PARITY_BANK_FILE"]),
                   Phone(uiautomator2.connect(os.environ["PARITY_SERIAL"]), os.environ["PARITY_PACKAGE"]),
                   Path(os.environ["PARITY_TASK_FILE"]).read_text(encoding="utf-8")))
    except Stop as stop:
        print(f"stopped by the test: {stop}")
