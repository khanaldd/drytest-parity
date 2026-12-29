"""The tool's end of noidle/ParityAgent.java: a program that stays on the device for one run.

Reading the screen with `uiautomator dump` takes about 2.5 s on the emulator and every `adb shell input` 0.25 s,
because each starts a new program; the helper answers a reading in about 50 ms and gives the same layout (measured
2026-12-21). Anything that goes wrong here raises LinkError, and the driver goes back to the adb commands.
"""

from __future__ import annotations

import base64
import os
import re
import socket
import struct
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..errors import EnvError

START_S = 12.0
REPLY_S = 12.0  # while it starts
READING_S = 40.0  # later: an app that draws all the time answers slowly (12 s for Grocy's purchase form on GitHub's phone)


class LinkError(Exception):
    """The helper did not start, did not answer or stopped."""


class Refused(Exception):
    """The helper answered that it could not do this one thing."""


@dataclass(frozen=True)
class Reading:
    idle: bool
    keyboard: bool
    location: str
    xml: str
    tips: str
    said: str = ""  # package, tab, words: a short message (toast) the app showed since the last input
    beyond: str = ""  # what the scrolling areas hold out of view, one line each (android_parse.with_beyond)
    parts: str = ""  # the parts of a text that can be tapped on their own, one line each (android_parse.with_text_parts)


class AgentLink:
    def __init__(self, adb: Any, dex: Path, remote_dex: str) -> None:
        self._adb = adb
        self._name = f"parity-{os.getpid()}-{int(time.time() * 1000) % 1000000}"
        self._command = ("mkdir -p /data/local/tmp/dalvik-cache && ANDROID_DATA=/data/local/tmp "
                         f"CLASSPATH={remote_dex}:/system/framework/uiautomator.jar "
                         f"exec app_process /system/bin ParityAgent {self._name}")
        self._dex, self._remote = dex, remote_dex
        self._process: Any = None
        self._port = 0
        self._main: socket.socket | None = None
        self._shots: socket.socket | None = None
        self._saving: threading.Thread | None = None
        self.requests = 0

    def start(self) -> None:
        try:
            self._adb.run("push", str(self._dex), self._remote, timeout=60)
            # One left by a run that was killed holds Android's only UI automation, and the next could not start.
            self._adb.run("shell", "pkill -f '[P]arityAgent'", check=False)
            self._process = self._adb.start("shell", self._command)
            self._port = int(self._adb.run("forward", "tcp:0", f"localabstract:{self._name}").strip())
        except (EnvError, ValueError) as exc:
            self.stop()
            raise LinkError(str(exc)) from exc
        deadline = time.monotonic() + START_S
        while True:
            # adb accepts the connection before the program listens; only an answer shows that it is there.
            try:
                self._main = self._connect()
                self._ask(self._main, "where")
                self._shots = self._connect()
                self._main.settimeout(READING_S)
                return
            except (OSError, LinkError, Refused) as exc:
                self._close(self._main)
                self._main = None
                if time.monotonic() >= deadline or self._process.poll() is not None:
                    self.stop()
                    raise LinkError(f"the helper on the device did not start: {exc}") from exc
                time.sleep(0.1)

    def _connect(self) -> socket.socket:
        link = socket.create_connection(("127.0.0.1", self._port), timeout=REPLY_S)
        link.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return link

    @staticmethod
    def _close(link: socket.socket | None) -> None:
        if link is not None:
            try:
                link.close()
            except OSError:
                pass

    @staticmethod
    def _exactly(link: socket.socket, count: int) -> bytes:
        data = bytearray()
        while len(data) < count:
            piece = link.recv(count - len(data))
            if not piece:
                raise LinkError("the helper closed the connection")
            data += piece
        return bytes(data)

    def _frame(self, link: socket.socket) -> bytes:
        return self._exactly(link, struct.unpack(">I", self._exactly(link, 4))[0])

    def _ask(self, link: socket.socket | None, request: str) -> str:
        if link is None:
            raise LinkError("the helper is not connected")
        self.requests += 1
        try:
            link.sendall((request + "\n").encode("utf-8"))
            answer = self._frame(link).decode("utf-8", errors="replace")
        except (OSError, struct.error) as exc:
            raise LinkError(f"no answer from the helper: {exc}") from exc
        if answer.startswith("OK"):
            return answer[2:]
        raise Refused(answer[4:200])

    # ----- what the driver asks for -----

    def observe(self, quiet_ms: int, first_ms: int, max_ms: int) -> Reading:
        answer = self._ask(self._main, f"observe {quiet_ms} {first_ms} {max_ms}")
        facts, _, rest = answer.partition("\x01")
        xml, _, tips = rest.partition("\x01")
        tips, _, said = tips.partition("\x01")
        said, _, beyond = said.partition("\x01")
        beyond, _, parts = beyond.partition("\x01")
        values = dict(re.findall(r"(\w+)=(\S*)", facts))
        if not xml.lstrip().startswith("<"):
            raise LinkError("the helper sent no layout")
        return Reading(values.get("idle") == "1", values.get("keyboard") == "1", values.get("activity", ""), xml, tips,
                       said, beyond, parts)

    def where(self) -> tuple[str, bool]:
        """(the activity in front, whether the keyboard shows)"""
        values = dict(re.findall(r"(\w+)=(\S*)", self._ask(self._main, "where")))
        return values.get("activity", ""), values.get("keyboard") == "1"

    def tap(self, x: int, y: int) -> None:
        self._ask(self._main, f"tap {x} {y}")

    def swipe(self, x1: int, y1: int, x2: int, y2: int, ms: int) -> None:
        self._ask(self._main, f"swipe {x1} {y1} {x2} {y2} {ms}")

    def key(self, code: int, meta: int = 0) -> None:
        self._ask(self._main, f"key {code} {meta}")

    def text(self, text: str) -> None:
        self._ask(self._main, "text " + base64.b64encode(text.encode("utf-8")).decode("ascii"))

    def set_text(self, bounds: tuple[int, int, int, int], text: str) -> None:
        encoded = base64.b64encode(text.encode("utf-8")).decode("ascii")
        self._ask(self._main, "set " + " ".join(map(str, bounds)) + (" " + encoded if encoded else ""))

    def press(self, bounds: tuple[int, int, int, int]) -> None:
        """The click action of the control with these bounds, as a screen reader gives it: no touch, no point."""
        self._ask(self._main, "press " + " ".join(map(str, bounds)))

    def show(self, number: int, label: str) -> None:
        """Bring a part that is out of view, by its line number in the last reading, into view."""
        encoded = base64.b64encode(label.encode("utf-8")).decode("ascii")
        self._ask(self._main, f"show {number}" + (" " + encoded if encoded else ""))

    def screenshot(self, path: Path) -> None:
        """Returns once the picture is taken; compressing and saving it go on while the run goes on."""
        self.finish_shot()
        self._ask(self._shots, "shot")
        self._saving = threading.Thread(target=self._save, args=(path,), daemon=True)
        self._saving.start()

    def _save(self, path: Path) -> None:
        try:
            data = self._frame(self._shots)  # type: ignore[arg-type]
            if data.startswith(b"\x89PNG"):
                path.write_bytes(data)
        except (OSError, LinkError, struct.error):
            pass  # one missing picture never stops a run

    def finish_shot(self) -> None:
        if self._saving is not None:
            self._saving.join(REPLY_S)
            self._saving = None

    def stop(self) -> None:
        self.finish_shot()
        if self._main is not None:
            try:
                self._ask(self._main, "quit")
            except (LinkError, Refused):
                pass
        self._close(self._main)
        self._close(self._shots)
        self._main = self._shots = None
        if self._port:
            self._adb.run("forward", "--remove", f"tcp:{self._port}", check=False)
            self._port = 0
        if self._process is not None:
            try:
                self._process.wait(timeout=5)
            except Exception:  # noqa: BLE001 - it is told to end either way
                self._process.kill()
            self._process = None
