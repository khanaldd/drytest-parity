"""Between another tool's code and our test (src/parity/other_tools.py). Runs in the tool's own Python, standard library only."""
import json
import os
import time
import urllib.request

HOST = os.environ.get("PARITY_HOST", "")


class Stop(BaseException):
    """The test has ended the run. No `except Exception` of the tool catches it."""


def ask(path, data):
    request = urllib.request.Request(HOST + path, data=json.dumps(data, default=str).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request) as reply:  # no time limit: the test may have to watch the stored data for a while
        return json.loads(reply.read())


def fill(text):
    """The text with the hidden values (<<password>>) in their places."""
    return ask("/fill", {"text": text})["text"] if isinstance(text, str) and "<<" in text else text


def claim(text):
    ask("/claim", {"text": text})


class Action:
    """One action of the tool: the screen it starts from, then what was done. Use it around the tool's own code."""

    def __init__(self, device, type, x=None, y=None, name="", raw=None, note="", **more):
        try:
            xml = device.dump_hierarchy()
        except Exception as exc:  # noqa: BLE001 - the tool's action is still done and counted
            xml, note = "", f"{note} (screen not read: {exc})"
        try:
            now = device.app_current()
            location = f"{now.get('package')}/{now.get('activity')}"
        except Exception:  # noqa: BLE001
            location = ""
        self.data = dict(type=type, x=x, y=y, name=name, raw=raw, note=note, xml=xml, location=location, **more)
        self.begun = time.monotonic()

    def done(self, error=None):
        answer = ask("/step", dict(self.data, error=error, seconds=round(time.monotonic() - self.begun, 2)))
        if answer.get("stop"):
            raise Stop(answer.get("why"))
