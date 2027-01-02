"""Android driver: plain adb, no Appium.

Reading the screen uses `uiautomator dump` (the layout tree). Acting uses
`input tap`, `input text`, `input swipe` and key events. A crash is detected
from the device's crash log, independently of the agent.

NOTE: this module has been unit-tested against a fake adb only. It has not been
run on a real device or emulator yet.
"""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import os
import re
import struct
import subprocess
import tempfile
import threading
import xml.etree.ElementTree as ET
import time
import unicodedata
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops

from ..config import APP_LINK
from ..errors import ActionError, EnvError
from .android_look import ScreenWords, drawn_lines, drawn_point, red_fields, with_spots, with_words, wordless
from ..models import PRESS_KEYS, Action, Observation, slider_place
from .android_agent import AgentLink, LinkError, Reading, Refused
from .android_parse import NAMELESS, _bounds, _own_label, parse_hierarchy, with_beyond, with_text_parts

Runner = Callable[..., Any]
_ACTIVITY = re.compile(r"(?:mResumedActivity|topResumedActivity|mFocusedApp)[^\n]*?\s([\w.]+)/([\w.$]+)")
_VERSION = re.compile(r"versionName=(\S+)")


def _plain(text: str) -> str:
    """The text as it looks: every kind of space as one plain space, no signs without a width."""
    return " ".join("".join(c for c in text if unicodedata.category(c) != "Cf").split())


_REMOTE_DUMP = "/sdcard/parity_window_dump.xml"
# `uiautomator dump` refuses a screen that never becomes idle; noidle/NoIdleDump.java reads it anyway.
_NOT_IDLE = "could not get idle state"
NOIDLE_DEX = Path(__file__).resolve().parent / "noidle" / "noidle.dex"
_REMOTE_NOIDLE_DEX = "/data/local/tmp/parity-noidle.dex"
_REMOTE_NOIDLE_DUMP = "/data/local/tmp/parity_noidle_dump.xml"
_NOIDLE_COMMAND = (
    "mkdir -p /data/local/tmp/dalvik-cache && ANDROID_DATA=/data/local/tmp "
    f"CLASSPATH={_REMOTE_NOIDLE_DEX}:/system/framework/uiautomator.jar "
    f"app_process /system/bin NoIdleDump {_REMOTE_NOIDLE_DUMP} 2>&1; echo parity-noidle-exit=$?"
)
# Flutter labels an icon button only by its tooltip, which `uiautomator dump` leaves out; the same program lists the
# tooltips ("[l,t][r,b]<TAB>text" per line). Read only for a screen that has unlabelled elements.
_REMOTE_TOOLTIPS = "/data/local/tmp/parity_tooltips.txt"
_SNAPSHOT_COMMAND = (
    "mkdir -p /data/local/tmp/dalvik-cache && ANDROID_DATA=/data/local/tmp "
    f"CLASSPATH={_REMOTE_NOIDLE_DEX}:/system/framework/uiautomator.jar "
    "app_process /system/bin NoIdleDump --snapshot /data/local/tmp/parity_snapshot.xml 2>&1"
)
_TOOLTIPS_COMMAND = (
    "mkdir -p /data/local/tmp/dalvik-cache && ANDROID_DATA=/data/local/tmp "
    f"CLASSPATH={_REMOTE_NOIDLE_DEX}:/system/framework/uiautomator.jar "
    f"app_process /system/bin NoIdleDump --tooltips {_REMOTE_TOOLTIPS} 2>&1; echo parity-tooltips-exit=$?"
)
_TOOLTIP_LINE = re.compile(r"^\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]\t(.+)$")


def with_tooltips(observation: Observation, tooltips: dict[tuple[int, int, int, int], str]) -> Observation:
    """The observation with each unlabelled element named by the tooltip at exactly its bounds."""
    named = []
    changed = False
    for element in observation.elements:
        tip = tooltips.get(element.bounds) if element.bounds is not None else None
        if tip and element.name and element.region and tip != element.name:
            named.append(dataclasses.replace(element, tooltip=tip))
            changed = True
        elif tip and not element.name:
            named.append(dataclasses.replace(element, name=tip, where=""))
            changed = True
        else:
            named.append(element)
    return dataclasses.replace(observation, elements=tuple(named)) if changed else observation


PICTURE_GRID = (32, 64)  # samples across and down


def picture_signature(raw: bytes, part: tuple[float, float] = (0.06, 0.94)) -> str:
    """A short signature of a raw screen capture (`adb exec-out screencap`, no -p), or '' if it is not one.

    The raw format is the width, the height and the pixel format as 32-bit little-endian numbers (Android 8 and
    later add a 4-byte data space), then the RGBA pixels row by row. The signature samples a 32 x 64 grid, keeps the
    top 4 bits of each colour (so smoothing of edges does not count), and takes only `part` of the height: without the
    top and bottom 6% of the screen, where the status bar's clock changes on its own.
    """
    if len(raw) < 16:
        return ""
    width, height = struct.unpack_from("<II", raw, 0)
    header = len(raw) - width * height * 4
    if width == 0 or height == 0 or header not in (12, 16):
        return ""
    columns, rows = PICTURE_GRID
    top, bottom = int(height * part[0]), int(height * part[1])
    samples = bytearray()
    for row in range(rows):
        y = top + (bottom - top) * (2 * row + 1) // (2 * rows)
        for column in range(columns):
            x = width * (2 * column + 1) // (2 * columns)
            at = header + (y * width + x) * 4
            samples += bytes((raw[at] >> 4, raw[at + 1] >> 4, raw[at + 2] >> 4))
    return hashlib.sha256(bytes(samples)).hexdigest()[:16]


class Adb:
    """Thin wrapper around the adb command line."""

    def __init__(self, serial: str = "", adb_path: str = "adb", runner: Runner = subprocess.run,
                 popener: Runner = subprocess.Popen) -> None:
        self._path = adb_path
        self._serial = serial
        self._base = [adb_path] + (["-s", serial] if serial else [])
        self._runner = runner
        self._popener = popener

    def with_serial(self, serial: str) -> Adb:
        """The same adb program and runner, aimed at one device."""
        return Adb(serial=serial, adb_path=self._path, runner=self._runner, popener=self._popener)

    def start(self, *args: str) -> Any:
        """Start an adb command without waiting for it (a screen recording). Returns the process."""
        try:
            return self._popener([*self._base, *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except FileNotFoundError as exc:
            raise EnvError(f"adb was not found ({self._base[0]}); install the Android platform tools") from exc

    def run(self, *args: str, timeout: float = 30, check: bool = True) -> str:
        command = [*self._base, *args]
        try:
            result = self._runner(command, capture_output=True, timeout=timeout)
        except FileNotFoundError as exc:
            raise EnvError(f"adb was not found ({self._base[0]}); install the Android platform tools") from exc
        except subprocess.TimeoutExpired as exc:
            raise EnvError(f"adb timed out after {timeout}s: {' '.join(args)}") from exc
        stdout = result.stdout.decode("utf-8", errors="replace") if isinstance(result.stdout, bytes) else result.stdout
        if check and result.returncode != 0:
            stderr = result.stderr.decode("utf-8", errors="replace") if isinstance(result.stderr, bytes) else result.stderr
            raise EnvError(f"adb {' '.join(args)} failed: {(stderr or stdout or '').strip()}")
        return stdout or ""

    def run_bytes(self, *args: str, timeout: float = 30) -> bytes:
        """Run an adb command and return its raw output, for binary data such as screenshots."""
        command = [*self._base, *args]
        try:
            result = self._runner(command, capture_output=True, timeout=timeout)
        except FileNotFoundError as exc:
            raise EnvError(f"adb was not found ({self._base[0]}); install the Android platform tools") from exc
        except subprocess.TimeoutExpired as exc:
            raise EnvError(f"adb timed out after {timeout}s: {' '.join(args)}") from exc
        if result.returncode != 0:
            raise EnvError(f"adb {' '.join(args)} failed")
        return result.stdout if isinstance(result.stdout, bytes) else str(result.stdout).encode()

    def shell(self, command: str, timeout: float = 30, check: bool = True) -> str:
        """Run one command line in the device shell. Quoting is the caller's job."""
        return self.run("shell", command, timeout=timeout, check=check)


class ScreenRecorder:
    """Records the device screen during one journey, as recording-01.mp4, recording-02.mp4, ...

    `screenrecord` stops by itself after at most 180 s, so a longer journey is recorded in pieces of
    SEGMENT_S seconds, one after the other. Stopping sends SIGINT, which makes screenrecord finish its
    file properly; the pieces are then copied into the journey's evidence folder and removed from the
    device. A recording that cannot be made or copied never fails the journey: it is reported in
    `problems` (and so in the log), and the journey goes on without it.
    """

    SEGMENT_S = 170

    def __init__(self, adb: Adb, folder: Path, sleep: Callable[[float], None] = time.sleep) -> None:
        self._adb = adb
        self._folder = folder
        self._sleep = sleep
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._process: Any = None
        self._remote: list[str] = []
        self.problems: list[str] = []
        self._tag = f"{os.getpid()}-{int(time.time())}"

    def start(self) -> None:
        self._thread = threading.Thread(target=self._record, name="parity-screenrecord", daemon=True)
        self._thread.start()

    def _record(self) -> None:
        number = 0
        while not self._stop.is_set():
            number += 1
            remote = f"/sdcard/parity-recording-{self._tag}-{number:02d}.mp4"
            self._remote.append(remote)
            try:
                self._process = self._adb.start("shell", "screenrecord", "--time-limit", str(self.SEGMENT_S), remote)
                self._process.wait()
            except (EnvError, OSError) as exc:
                self.problems.append(f"the screen recording stopped: {exc}")
                return

    def stop(self) -> list[Path]:
        """Stop recording and copy every piece into the folder. Returns the files saved there."""
        self._stop.set()
        for _ in range(3):  # a piece may have started just as the stop was asked for
            self._adb.shell("pkill -INT screenrecord", check=False)
            if self._thread is None:
                break
            self._thread.join(timeout=10)
            if not self._thread.is_alive():
                break
        else:
            self.problems.append("screenrecord did not stop; the last piece may be cut short")
        self._sleep(1.0)  # screenrecord closes its file after the signal
        saved: list[Path] = []
        self._folder.mkdir(parents=True, exist_ok=True)
        for number, remote in enumerate(self._remote, start=1):
            local = self._folder / f"recording-{number:02d}.mp4"
            try:
                self._adb.run("pull", remote, str(local), timeout=180)
            except EnvError as exc:
                self.problems.append(f"could not copy {remote}: {exc}")
            else:
                if local.is_file() and local.stat().st_size > 0:
                    saved.append(local)
            self._adb.shell(f"rm -f {remote}", check=False)
        return saved


def quote_for_device_shell(text: str) -> str:
    """Single-quote a string for the device's shell."""
    return "'" + text.replace("'", "'\\''") + "'"


def encode_input_text(text: str) -> str:
    """Encode text for `input text`, which treats %s as a space.

    Raises ActionError for text adb cannot type reliably, instead of typing
    something different from what was asked.
    """
    if text == "":
        raise ActionError("cannot type an empty string")
    if any(ord(ch) > 126 or ord(ch) < 32 for ch in text):
        raise ActionError("adb can only type printable ASCII text on one line")
    if "%s" in text:
        raise ActionError("adb cannot type the literal sequence '%s'")
    return text.replace(" ", "%s")


def _delete_count(shown_value: str) -> int:
    """How many characters to delete to empty a field, given the value shown to the agent.

    A masked password or a truncated value hides the real length, so those get a
    generous count. Deleting past the start of a field does nothing.
    """
    if not shown_value:
        return 0
    if shown_value == "•••":
        return 64
    if shown_value.endswith("…"):
        return 500
    return len(shown_value)


def _clearing_keys(count: int) -> list[str]:
    """The `input keyevent` commands that empty a field of `count` characters wherever its cursor is.

    End (123) moves the cursor to the end, then Backspace (67) and Delete (112) remove `count` characters before
    and after it. Flutter's fields ignore End, and the tap that focused the field leaves the cursor where it hit:
    in Waterfly III's time picker the cursor sat between the minute's two digits, Backspace alone left one digit,
    and typing "30" over "49" gave "39" (2026-12-06). Deleting past either end of a field does nothing.

    A Flutter field takes each key slowly: 129 keys in one command ran past adb's 30 seconds in wger's password
    field (2026-12-21), so the keys go in commands of at most CLEAR_BATCH keys.
    """
    keys = ["123"] + ["67"] * count + ["112"] * count
    return ["input keyevent " + " ".join(keys[i : i + CLEAR_BATCH]) for i in range(0, len(keys), CLEAR_BATCH)]


def _subsequence(short: str, long: str) -> bool:
    """Whether `short` is `long` with some characters left out (lost keys), keeping their order."""
    rest = iter(long)
    return all(ch in rest for ch in short)


def redrawn_share(before: Path, after: Path, bounds: Any) -> float:
    """The part of a control's own rectangle that has another colour in the second picture, 0 to 1."""
    with Image.open(before) as one, Image.open(after) as two:
        if one.size != two.size:
            return 0.0
        box = (max(0, bounds[0]), max(0, bounds[1]), min(one.width, bounds[2]), min(one.height, bounds[3]))
        if box[2] <= box[0] or box[3] <= box[1]:
            return 0.0
        red, green, blue = ImageChops.difference(one.convert("RGB").crop(box), two.convert("RGB").crop(box)).split()
        strongest = ImageChops.lighter(ImageChops.lighter(red, green), blue).histogram()
    return sum(strongest[41:]) / max(1, sum(strongest))


def _inside(inner: tuple[int, int, int, int], outer: tuple[int, int, int, int]) -> bool:
    return outer[0] <= inner[0] and outer[1] <= inner[1] and inner[2] <= outer[2] and inner[3] <= outer[3]


def tap_point(element: Any, others: Any, strip: int | None = None, again: bool = False) -> tuple[int, int]:
    """Where to tap an element: a point inside it that no other control on the screen covers.

    An element's area can hold other controls: Waterfly III's amount field spans the whole row, and its currency
    button sits in the middle of that area, so a tap at the field's centre opened the currency picker (2026-12-06).
    The centre is used when it is free; otherwise the first free point of a grid inside the element (left part
    first, where a text field's text starts); if every point is covered, the centre.

    `strip` is where the strip of Android's own gestures starts at the bottom of the screen. An element whose centre
    lies in it is tapped in its part above it: Invoice Ninja's Task Rate at the screen's edge was tapped at y 2330 of
    2400, inside the strip, and the launcher came forward and ended the run (inv-a, 2026-12-21).

    `again` is for a field whose first tap gave it no cursor: its input line on top is tried before its centre."""
    x1, y1, x2, y2 = element.bounds
    if getattr(element, "role", "") == "switch" and x2 - x1 > 4 * (y2 - y1):
        # A row with its text on the left and the switch at its right end. Some apps react only on the switch itself:
        # a tap in the middle of Invoice Ninja's Mark Paid row did nothing, and a run spent 17 steps on it (inv-a,
        # 2026-12-21). Where the whole row reacts, its right end does too.
        x1 = x2 - (y2 - y1)
    if strip is not None and (y1 + y2) // 2 >= strip and y1 < strip - 8:
        y2 = strip - 4
    inside = [o.bounds for o in others if o.id != element.id and o.bounds is not None and o.bounds != element.bounds
              and x1 <= o.bounds[0] and y1 <= o.bounds[1] and o.bounds[2] <= x2 and o.bounds[3] <= y2]
    if len(inside) > 2 and getattr(element, "role", "") != "textbox" and x1 == 0 and y2 - y1 > x2 - x1:
        # The dark area around a sheet or dialog spans the screen, and the sheet lies over its middle: the tap that was
        # to close Tempo's song menu landed on the menu itself, in 3 of 3 runs (2026-12-21). It goes above the sheet,
        # well above its first control: the sheet's own title is not a control.
        top, bottom = min(b[1] for b in inside), max(b[3] for b in inside)
        if bottom > (y1 + y2) // 2 and top - y1 > (y2 - y1) // 6:
            return (x1 + x2) // 2, y1 + (top - y1) // 3
    covers = [o.bounds for o in others
              if o.id != element.id and o.bounds is not None
              and (o.bounds[2] - o.bounds[0]) * (o.bounds[3] - o.bounds[1]) < (x2 - x1) * (y2 - y1)]
    covers += _bars_over((x1, y1, x2, y2), [o.bounds for o in others if o.id != element.id and o.bounds is not None])

    def free(x: int, y: int) -> bool:
        return not any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in covers)

    centre = ((x1 + x2) // 2, (y1 + y2) // 2)
    if free(*centre) and not again:
        return centre
    # A text field's box can hold its helper line and buttons below the input line (Paperless Mobile's storage path
    # field holds the rows of path-variable chips): the gaps between those are not the input, and a tap there left
    # the cursor in the field before, so the path was typed into the name (2026-12-21). Its input line is on top.
    rows = (0.12, 0.25, 0.5, 0.7) if getattr(element, "role", "") == "textbox" else (0.5, 0.3, 0.7)
    for fy in rows:
        for fx in (0.12, 0.25, 0.4, 0.6, 0.75, 0.88):
            point = (int(x1 + fx * (x2 - x1)), int(y1 + fy * (y2 - y1)))
            if free(*point):
                return point
    return centre


def _bars_over(box: tuple[int, int, int, int], others: list[Any]) -> list[tuple[int, int, int, int]]:
    """The bars that lie partly over `box`: the space from the first to the last control of a line of controls.

    A floating bar takes the taps between its buttons too, and only its buttons are listed: a photo in Android's own
    picker could not be chosen, because its middle was under the bar with Preview and Done (Les Pas, 2026-12-23).
    Buttons that lie inside the element are its own, and make no bar."""
    bars = []
    for near in others:
        if near[0] < box[2] and near[2] > box[0] and near[1] < box[3] and near[3] > box[1]:
            line = [b for b in others if abs((b[1] + b[3]) - (near[1] + near[3])) <= 16 and b[3] - b[1] < box[3] - box[1]]
            if len(line) > 1 and any(b[0] < box[0] or b[2] > box[2] for b in line):
                bars.append((min(b[0] for b in line), min(b[1] for b in line),
                             max(b[2] for b in line), max(b[3] for b in line)))
    return bars


def slider_point(box: tuple[int, int, int, int], place: float, screen_width: int) -> tuple[int, int]:
    """Where to tap a slider for a place on it (0 to 1). An upright one starts at the bottom.

    The track is shorter than the control: half the knob is kept free at both ends, 16 dp in Android's and in Material's own.
    For its two ends the control's own edge is tapped, which is past the end of the track."""
    x1, y1, x2, y2 = box
    upright = y2 - y1 > 2 * (x2 - x1)
    low, high = (y1, y2) if upright else (x1, x2)
    free = min(round(screen_width * 0.04), (high - low) // 6)
    place = 1 - place if upright else place
    at = low + 2 if place <= 0 else high - 3 if place >= 1 else round(low + free + place * (high - low - 2 * free))
    return ((x1 + x2) // 2, at) if upright else (at, (y1 + y2) // 2)


RENEWALS = 10  # so often a phone helper that stopped is started again in one run
TYPE_CHUNK = 48  # characters per `input text` call
_SEARCH_FIELD = re.compile(r"\b(?:search|find|look up)", re.I)
SUGGESTIONS_WAIT_S = 1.5  # for the list under a search field, which asks the server first
# A sign that opens a list of names or tags while it is typed ("Hi @Mira", "#ship"), and a last letter that is one key.
_NAME_SIGN = re.compile(r"(?:^|\s)[@#][^\n]*(?<=[!-~])\Z")
_WHEEL_FIELD = "numberpicker input"  # the name android_parse gives android:id/numberpicker_input, Android's own
UNCHANGED_WAIT_S = 0.9  # how long a screen may take to show the first answer to a tap
TAPPED_WAIT_S = 2.5  # the same after a tap on a button or a row: an app can ask its server first and show no sign of it (WooCommerce's
# customer list). In 5 of 12 cases a "no visible effect" was followed by a wait that did show the answer (218 runs, 2026-12-24).
KEYBOARD_TOP = 0.62  # the keyboard, with its row of suggestions, begins about here (part of the height)
KEYBOARD_GONE_S = 3.0  # how long it may take to close; an app that draws all the time is slow
KEYBOARD_WAIT_S = 1.5  # how long the keyboard may take to open after a tap on a field
ENTER_WAIT_S = 1.5  # how long an app may take to show something new after a text was confirmed with Enter
LOADING_WAIT_S = 4.0  # how long a screen that says it is loading is read again
CLEAR_BATCH = 33  # keys per `input keyevent` call when emptying a field
KEY_CTRL_LEFT, KEY_A = 113, 29  # Ctrl+A selects all of a field's text
_MOST_LINES = 8  # lines of a tall field that are tapped to find its input line
TYPE_ATTEMPTS = 3  # tries to get a text into a field completely
NOT_RESPONDING_WAITS = 3  # times in a row that an "isn't responding" dialog is answered with Wait
REDRAWN = 0.1  # share of a control that must have another colour before it counts as changed
REDRAWN_IN_TEXT = 0.02  # the same for a part of a text: a tick in its box is 5 % of the line, and a tap leaves no ripple there
HOLD_MS = 900  # a long press; Android's own threshold is 400 to 500 ms
# Keys that move a page on a computer. Most phone apps want a swipe for it: PageDown did nothing in 10 of 10 tries, ArrowDown in
# 8 of 10 (2026-12-22). When such a key changed nothing, the same step swipes.
_PAGE_KEYS = {"PageDown": "down", "ArrowDown": "down", "PageUp": "up", "ArrowUp": "up"}
PLACE_WAIT_S = 3.5  # how long a tapped page may take to answer
JOINED_LINES = 3  # a control with so many lines and no parts can be several rows that the app reports as one
MOVING_READS = 10  # how often the place of a control that is still moving is read before it is tapped
REOPENS = 3  # how often a run may leave the app with Back and have it opened again
def crash_text(log: str, package: str) -> str:
    """The app's latest crash from its first line on. The first lines name the exception; the last 40 of a deep stack do not
    (shiori-48: both runs of 2026-12-31 crashed as reported and counted as not found)."""
    lines = log.strip().splitlines()
    starts = [n for n, line in enumerate(lines) if "FATAL EXCEPTION" in line or line.rstrip().endswith("*** ***")]
    ends = [*starts[1:], len(lines)] if starts else []
    own = [lines[start:end] for start, end in zip(starts, ends, strict=True) if package in "\n".join(lines[start:end])]
    if not own:
        return "\n".join(lines[-40:])
    crash = own[-1]
    causes = [line for line in crash[60:] if "Caused by:" in line]
    return "\n".join([*crash[:60], *causes])


FILE_KINDS = ("application/pdf", "image/jpeg", "video/mp4", "audio/mpeg", "text/plain")  # whose viewers are asked for
# Android's own windows to choose a file. A picture has a second one, the photo picker: its own app on new versions, a part of the
# media store before. Moe Memos opens it, and both app runs ended there after seven good steps (2026-12-23).
FILE_PICKERS = ("com.android.documentsui", "com.google.android.documentsui",
                "com.android.photopicker", "com.google.android.photopicker",
                "com.android.providers.media.module", "com.google.android.providers.media.module",
                # Android's question which app shall choose the file. With one such app on the phone it passes by unseen, and a
                # screen read in that moment ended the run (Talk 14.1, nextcloud-talk-2280, 2026-12-24).
                "com.android.intentresolver")
# Apps that the file picker offers beside the phone's own files; the files of a test are never there.
FILE_SOURCES = ("com.google.android.apps.docs", "com.google.android.apps.photos")
# The windows in which an app without a sign-in of its own (Nextcloud Deck) is given the account of another app: Android's list of
# accounts and the other app's question whether to allow it. Only these two, and only for a site whose settings name that app.
NEXTCLOUD = "com.nextcloud.client"
ACCOUNT_WINDOWS = {NEXTCLOUD: ("android/android.accounts.ChooseTypeAndAccountActivity",
                               "com.nextcloud.client/com.owncloud.android.ui.activity.SsoGrantPermissionActivity")}
SETTLE_READS = 4  # reads of a field after typing, until two agree
_FIELD_CLASSES = ("EditText", "AutoCompleteTextView")


class AndroidDriver:
    platform = "android"

    def __init__(
        self,
        adb: Adb,
        package: str,
        reset: str = "snapshot",
        snapshot_name: str = "parity_ready",
        reverse_ports: tuple[int, ...] = (),
        grant: tuple[str, ...] = (),
        start_url: str = "",
        settle_timeout_s: float = 8.0,
        sleep: Callable[[float], None] = time.sleep,
        record_dir: Path | None = None,
        files: tuple[Path, ...] = (),
        old_files: tuple[str, ...] = (),
        account_app: str = "",
        file_window: bool = False,
    ) -> None:
        self._adb = adb
        self._account_windows = ACCOUNT_WINDOWS.get(account_app, ())
        # Where the journey's screen recording goes (recording-01.mp4, ...); None: no recording.
        self._record_dir = record_dir
        self._recorder: ScreenRecorder | None = None
        self.recordings: list[Path] = []
        self.recording_problems: list[str] = []
        self._package = package
        self.typed_check = ""
        self._elsewhere: str | None = None  # another field that had the focus at the last read of the typed one
        self._labels: list[tuple] = []  # the names of the text fields of the last screens (_with_labels)
        self._order_before: tuple[int, int] | None = None  # which of how many text fields is typed into
        self._typing = ""  # the text being typed
        self._grey: set[str] = set()  # grey words that fields without a name add to their text (_without_grey)
        self.added = False  # the last text was typed on behind what the field held
        self._names_before: set[str] = set()  # the text fields' names on the screen the last text was typed on
        self.not_responding_in_a_row = 0
        self.not_responding = 0  # times Android's "isn't responding" dialog of the tested app was answered with Wait
        self._went_back = False  # the last action was the agent's own Back
        self._home: str | None = None  # the package of the phone's home screen
        self._browser: str | None = None  # the package that opens web addresses, asked once
        self._viewers: set[str] | None = None  # the packages that open files, asked once
        self.left_app = ""  # what to tell the agent when that Back left the app
        self.reopened = 0  # times the app was opened again, after such a Back or after another app that a tap opened
        self._backs = 0  # those after a Back, at most REOPENS in a run
        self._returns = 0  # those from another app since the agent's last action, at most REOPENS
        self._seen_elements = False  # an observation of this driver has listed elements
        self._isolated = self._allow_permissions = self._isolation_failed = False
        self.idle_snapshots = 0
        self.combined_reads = self.snapshot_fallbacks = 0
        self._combined = False
        self._reset = reset
        self._snapshot_name = snapshot_name
        self._reverse_ports = reverse_ports
        self._grant = grant
        self._file_window = file_window
        self._files = files  # pushed to /sdcard/Download/ before the app starts
        self._old_files = old_files  # names under /sdcard/Download/ that this tool's sites use: cleared before that
        # Opened as a link the app handles itself (its own website's address), instead of the
        # launcher, so the journey starts on the same page as on the web. Empty: the launcher.
        self._start_url = start_url
        self._settle_timeout_s = settle_timeout_s
        self._sleep = sleep
        self._all_windows = True  # use `uiautomator dump --windows` until the device rejects it
        self._noidle_pushed = False  # noidle.dex is on the device
        self.not_idle_reads = 0  # screens read without waiting for idle (they never became idle)
        self._tooltips_work = True  # cleared when this device cannot list tooltips
        self._link: AgentLink | None = None  # the helper that stays on the device (use_agent)
        self.agent_note = ""  # why the helper is not in use
        self.renewed = 0  # times a helper that had stopped was started again
        self._renew = False
        self._keyboard_closed = False  # after a text, until the next reading of the screen
        self.said = ""  # the short message (toast) the app showed after the last step
        self._words = ScreenWords()  # reads the words drawn on controls that have no label
        self.brought = 0  # controls out of view that were scrolled to before the step
        self._last_shown = ""  # fingerprint of the last observation given out
        self._tapped = False  # the last action was a tap on a control that is no field
        self._joined: tuple[int, int, int, int] | None = None  # where that tap went, until _press_joined has looked at it
        self._entered: set[tuple[str, str]] | None = None  # the controls shown before a text was confirmed with Enter
        self._bare_places: set[str] = set()  # where a screen with nothing to act on was no loading screen
        self._strip: int | None = None
        self._size: tuple[int, int] | None = None
        self.tooltip_reads = 0  # screens whose unlabelled elements were looked up by their tooltips

    # ----- session -----

    def open(self) -> None:
        state = self._adb.run("get-state", check=False).strip()
        if state != "device":
            raise EnvError(f"no Android device is ready (adb get-state: {state or 'no device'})")
        if self._reset == "snapshot":
            self.load_snapshot()
        self._wait_for_services()
        for port in self._reverse_ports:
            self._adb.run("reverse", f"tcp:{port}", f"tcp:{port}")
        # Empty the device log, so app-log.txt and the crash check see only this journey.
        self._adb.run("logcat", "-b", "main", "-b", "system", "-b", "crash", "-c", check=False)
        self._adb.shell(f"am force-stop {self._package}")
        # After `pm clear` the app has lost its runtime permissions; granting is harmless otherwise.
        for permission in self._grant:
            if permission == "android.permission.SCHEDULE_EXACT_ALARM":
                self._adb.shell(f"cmd appops set {self._package} SCHEDULE_EXACT_ALARM allow")
            elif permission == "android.permission.REQUEST_IGNORE_BATTERY_OPTIMIZATIONS":
                # Not a grantable permission: the app asks Android's battery-optimization dialog for it at its first
                # start, and every Etar run ended there before step 1 (2026-12-10). On the idle whitelist it does not ask.
                self._adb.shell(f"dumpsys deviceidle whitelist +{self._package}", check=False)
            else:
                self._adb.shell(f"pm grant {self._package} {permission}")
        # The home screen behind the app: Back from the app's first screen then leaves to the launcher, not into the
        # app of an earlier test (2026-12-10: Waterfly's and KitchenOwl's agents walked into Komelia and Grocy).
        self._adb.shell("input keyevent KEYCODE_HOME", check=False)
        if self._files and self._old_files:
            # Earlier reports' files stayed on the phone, and a file picker showed them among this one's (2026-12-24).
            self._adb.shell("rm -rf " + " ".join(quote_for_device_shell(f"/sdcard/Download/{name}") for name in self._old_files), check=False)
        for local in self._files:
            self.push_file(local)
        if self._record_dir is not None:
            # Started before the app, so the recording shows the journey from its first screen.
            self._recorder = ScreenRecorder(self._adb, self._record_dir, sleep=self._sleep)
            self._recorder.start()
        if self._start_url:
            self.open_link(self._start_url)
        else:
            self._launch_clean()
        self._sleep(2.0)
        self._bring_to_front()

    def use_agent(self) -> bool:
        """Read and act through the helper that stays on the device; without it the adb commands are used."""
        if self._link is None and NOIDLE_DEX.is_file():
            link = AgentLink(self._adb, NOIDLE_DEX, _REMOTE_NOIDLE_DEX)
            try:
                link.start()
                self._link, self.agent_note = link, ""
            except LinkError as exc:
                self.agent_note = str(exc)[:200]
        return self._link is not None

    def hand_over(self) -> None:
        """Another tool works the phone from here on (other_tools.py): only one program may use Android's UI automation."""
        link, self._link = self._link, None
        if link is not None:
            link.stop()
        self.agent_note = "the phone was handed to another tool"

    def _drop_agent(self, reason: object) -> None:
        # Only one program may use Android's UI automation: the helper has to be gone before `uiautomator dump` runs.
        link, self._link = self._link, None
        self.agent_note = f"stopped: {reason}"[:200]
        self._renew = self.renewed < RENEWALS
        if link is not None:
            link.stop()

    def _tap(self, x: int, y: int) -> None:
        if self._link:
            try:
                return self._link.tap(x, y)
            except Refused as exc:
                raise ActionError(f"Android refused the tap: {exc}") from exc
            except LinkError as exc:
                self._drop_agent(exc)
                raise ActionError("the connection to the phone was renewed; it is not known whether the tap "
                                  "arrived, so look at the screen first") from exc
        self._adb.shell(f"input tap {x} {y}")

    def _key(self, code: int) -> None:
        if self._link:
            try:
                return self._link.key(code)
            except Refused as exc:
                raise ActionError(f"Android refused the key: {exc}") from exc
            except LinkError as exc:
                self._drop_agent(exc)
                raise ActionError("the connection to the phone was renewed; look at the screen first") from exc
        self._adb.shell(f"input keyevent {code}")

    def restart_app(self) -> None:
        """Close the app and start it again at its launcher screen, keeping its data (an account stays signed in).

        Used to leave a loop: the agent starts from the app's start screen again, and what it has stored on the server
        stays. Unlike the start of a journey it clears nothing."""
        self._adb.shell(f"am force-stop {self._package}")
        self._adb.shell("input keyevent KEYCODE_HOME", check=False)
        self._launch_clean()
        self._sleep(2.0)
        self._bring_to_front()

    def reopen_after_crash(self) -> None:
        """Start the app again after a crash. The crash is taken out of the phone's crash list, so that only a new one counts."""
        self._adb.run("logcat", "-b", "crash", "-c", check=False)
        self._isolation_failed = False  # the home screen in front was the crash, not a way out of the app
        self._launch_clean()
        self._sleep(2.0)
        self._bring_to_front()

    def _launcher_component(self) -> str:
        resolved = self._adb.shell(
            "cmd package resolve-activity --brief -a android.intent.action.MAIN "
            f"-c android.intent.category.LAUNCHER {self._package}",
            check=False,
        )
        return next((line.strip() for line in reversed(resolved.splitlines())
                     if line.strip().startswith(self._package + "/")), "")

    def _launch_clean(self) -> None:
        """Start the app's launcher screen in a new, emptied task.

        A force-stop alone is not enough: a browser tab that the app opened (a Custom Tab) stays
        in the app's task, and the plain launcher intent brings that task back with the tab on
        top, so the next journey starts in the browser (seen with GitNex 15.1.0 on 2026-12-01).
        """
        component = self._launcher_component()
        if not component:
            # No `cmd package resolve-activity` (older Android): the launcher intent as before.
            self._adb.shell(f"monkey -p {self._package} -c android.intent.category.LAUNCHER 1")
            return
        intent = ("--activity-clear-task -a android.intent.action.MAIN "
                  f"-c android.intent.category.LAUNCHER -n {component}")
        try:
            output = self._adb.shell("am start -W " + intent, timeout=18, check=False)
        except EnvError as exc:
            if not isinstance(exc.__cause__, subprocess.TimeoutExpired):
                raise
            # The launch wait can hang even when the app already started. Confirm
            # the foreground first. Never deliver input to an unverified window.
            for attempt in range(3):
                if self._location().startswith(self._package + "/"):
                    return
                if attempt < 2:
                    self._sleep(0.5)
            if self._adb.run("get-state", check=False).strip() != "device":
                raise
            # Retry only the clean launch, never the previous tap or transaction.
            # Use a bounded foreground check in place of a second blocking wait.
            self._adb.shell(f"am force-stop {self._package}")
            output = self._adb.shell("am start " + intent, timeout=15, check=False)
            if "Error" not in output:
                self._ensure_app_in_front(attempts=12)
        if "Error" in output and "does not exist" in output:
            # Android 17 names K-9's and Thunderbird's start screen but does not open it by that name (2026-12-28).
            output = self._start_by_package()
            if "Error" not in output:
                self._ensure_app_in_front(attempts=12)
        if "Error" in output:
            raise EnvError(f"could not start {component}: {output.strip()[-300:]}")

    def _start_by_package(self) -> str:
        return self._adb.shell("am start --activity-clear-task -a android.intent.action.MAIN -c android.intent.category.LAUNCHER "
                               f"-p {self._package}", timeout=15, check=False)

    def _bring_to_front(self) -> None:
        """The app in front after its start; once more when another window came up over it just then: a permission question, or an
        app the setup had used (three runs of 2027-01-01 were lost so)."""
        try:
            self._ensure_app_in_front()
        except EnvError:
            if "permissioncontroller/" in self._location():
                self._adb.shell("input keyevent KEYCODE_BACK", check=False)
            self._launch_clean()
            self._sleep(2.0)
            self._ensure_app_in_front()

    def _ensure_app_in_front(self, attempts: int = 5) -> None:
        """A journey must start in the app under test, never in another app left on screen."""
        location = ""
        for attempt in range(attempts):
            location = self._location()
            # Nextcloud Notes opens Android's list of accounts at once at its first start (2026-12-29).
            if location.startswith(self._package + "/") or self._is_account_window(location):
                return
            if attempt < attempts - 1:
                self._sleep(1.0)
        raise EnvError(f"{self._package} is not in front after starting it (in front: {location or 'nothing'}); "
                       "the journey would start in another app")

    def push_file(self, local: Path) -> None:
        """Put a file in the phone's Download folder and ask the media store to list it (pickers read the store).
        A file in a folder of the site's files/ gets that folder there too: two files can have one name (Talk #2280)."""
        folder = local.parent.name + "/" if local.parent.parent.name == "files" else ""
        if folder:
            self._adb.shell(f"mkdir -p {quote_for_device_shell('/sdcard/Download/' + folder)}")
        target = f"/sdcard/Download/{folder}{local.name}"
        output = self._adb.run("push", str(local), target, timeout=120, check=False)
        if "error" in output.lower() or "failed" in output.lower():
            raise EnvError(f"could not put {local.name} on the phone: {output.strip()[-200:]}")
        self._adb.shell(f"am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d file://{target}",
                        check=False)

    def open_link(self, url: str) -> None:
        """Open `url`, a web address or a link in the app's own scheme, in this app (not in a browser) and wait until it is shown."""
        if not re.match(r"^https?://[^\s'\"]+$", url) and not APP_LINK.fullmatch(url):
            raise EnvError(f"refusing to open '{url}': only a plain http(s) address or the app's own link can be opened")
        output = self._adb.shell(
            f"am start -W -a android.intent.action.VIEW -d {quote_for_device_shell(url)} -p {self._package}",
            timeout=60, check=False,
        )
        if "Error" in output or "Status: ok" not in output:
            raise EnvError(f"{self._package} could not open {url}: {output.strip()[-300:] or 'no reply'}")

    def clear_app_data(self) -> None:
        """Reset the app to its freshly installed state. Used once, before the setup journey."""
        self._adb.shell(f"pm clear {self._package}")

    def load_snapshot(self) -> None:
        output = self._adb.run("emu", "avd", "snapshot", "load", self._snapshot_name, timeout=120, check=False)
        if "OK" not in output:
            raise EnvError(
                f"could not load emulator snapshot '{self._snapshot_name}': {output.strip() or 'no reply'}. "
                "Create it with: ./run.sh setup --platform android"
            )
        self._wait_for_boot()

    def save_snapshot(self) -> None:
        output = self._adb.run("emu", "avd", "snapshot", "save", self._snapshot_name, timeout=180, check=False)
        if "OK" not in output:
            raise EnvError(f"could not save emulator snapshot '{self._snapshot_name}': {output.strip() or 'no reply'}")

    def _wait_for_boot(self, timeout_s: float = 120) -> None:
        self._adb.run("wait-for-device", timeout=timeout_s)
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._adb.shell("getprop sys.boot_completed", check=False).strip() == "1":
                return
            self._sleep(1.0)
        raise EnvError("the Android device did not finish booting")

    def _wait_for_services(self, timeout_s: float = 300) -> None:
        """After a snapshot load or a cold start, wait until Android's own services answer.

        sys.boot_completed is already 1 in a restored snapshot, but the system can still be busy
        (on a loaded PC the first `am` or `pm` call has taken over 80 s). Waiting here, with a long
        limit, keeps the ordinary 30 s adb limit meaningful for the journey itself.
        """
        self._adb.shell("pm path android", timeout=timeout_s)
        self._adb.shell("am get-current-user", timeout=timeout_s)

    # ----- reading the screen -----

    def _dump(self) -> str:
        """Return the layout XML of the current screen.

        `--windows` dumps every window, so pop-ups such as drop-down lists are included.
        Older devices do not know the option; then only the focused window is dumped.
        """
        if self._link:
            try:
                return self._link.observe(120, 120, 1200).xml
            except (LinkError, Refused) as exc:
                self._drop_agent(exc)
        if self._all_windows:
            output = self._adb.run("exec-out", "uiautomator", "dump", "--windows", "/dev/tty", timeout=40, check=False)
            start, end = output.find("<?xml"), output.rfind("</displays>")
            if start != -1 and end != -1:
                return output[start : end + len("</displays>")]
            if _NOT_IDLE in output:
                return self._dump_not_idle()  # the device knows --windows; this screen just never settles
            self._all_windows = False
        last = ""
        for _ in range(3):
            output = self._adb.run("exec-out", "uiautomator", "dump", "/dev/tty", timeout=40, check=False)
            start, end = output.find("<?xml"), output.rfind("</hierarchy>")
            if start != -1 and end != -1:
                return output[start : end + len("</hierarchy>")]
            if _NOT_IDLE in output:
                return self._dump_not_idle()
            # Some devices cannot dump to the terminal; go through a file instead. The old file is removed
            # first: a dump that fails leaves it in place, and reading it would show an earlier screen (on
            # 2026-12-03 a GitNex screen from 2026-11-12 was read this way while Grocy was on screen).
            self._adb.shell(f"rm -f {_REMOTE_DUMP}", timeout=20, check=False)
            result = self._adb.shell(f"uiautomator dump {_REMOTE_DUMP}", timeout=40, check=False)
            if _NOT_IDLE in result:
                return self._dump_not_idle()
            output = self._adb.run("exec-out", "cat", _REMOTE_DUMP, timeout=20, check=False)
            start, end = output.find("<?xml"), output.rfind("</hierarchy>")
            if start != -1 and end != -1:
                return output[start : end + len("</hierarchy>")]
            last = output.strip()
            self._sleep(1.0)
        raise EnvError(f"could not dump the Android UI: {last[:200] or 'empty output'}")

    def _dump_not_idle(self) -> str:
        """The layout of a screen that never becomes idle (its app changes it all the time).

        Read with noidle/NoIdleDump.java, which uses uiautomator's own classes but does not insist on an
        idle screen. Only the active window is read (as with the plain dump), and the screen may be caught
        in the middle of a change; observe() still compares two readings.
        """
        if not NOIDLE_DEX.is_file():
            raise EnvError(f"this screen never becomes idle, and {NOIDLE_DEX} (built by its build.sh) is missing")
        self._push_noidle()
        result = self._adb.shell(_NOIDLE_COMMAND, timeout=40, check=False)
        if "parity-noidle-exit=0" not in result:
            raise EnvError(f"could not read the Android UI of a screen that never becomes idle: "
                           f"{result.strip()[:200] or 'no output'}")
        output = self._adb.run("exec-out", "cat", _REMOTE_NOIDLE_DUMP, timeout=20, check=False)
        start, end = output.find("<?xml"), output.rfind("</hierarchy>")
        if start == -1 or end == -1:
            raise EnvError(f"the reading of a screen that never becomes idle is not a layout: {output.strip()[:200]}")
        self.not_idle_reads += 1
        return output[start : end + len("</hierarchy>")]

    def _push_noidle(self) -> None:
        if not self._noidle_pushed:
            self._adb.run("push", str(NOIDLE_DEX), _REMOTE_NOIDLE_DEX, timeout=60)
            self._noidle_pushed = True

    def _tooltips(self) -> dict[tuple[int, int, int, int], str]:
        """The tooltips on the screen, by bounds. A device that cannot list them (before Android 9, or a failing
        reading) is not asked again in this driver's life: the labels are a help, never a reason to stop a run."""
        if not self._tooltips_work or not NOIDLE_DEX.is_file():
            return {}
        self._push_noidle()
        result = self._adb.shell(_TOOLTIPS_COMMAND, timeout=40, check=False)
        if "parity-tooltips-exit=0" not in result:
            self._tooltips_work = False
            return {}
        output = self._adb.run("exec-out", "cat", _REMOTE_TOOLTIPS, timeout=20, check=False)
        self.tooltip_reads += 1
        return self._parse_tips(output)

    @staticmethod
    def _parse_tips(output):
        tips: dict[tuple[int, int, int, int], str] = {}
        for line in output.splitlines():
            match = _TOOLTIP_LINE.match(line.strip())
            if match:
                box = tuple(int(match.group(i)) for i in range(1, 5))
                tips.setdefault(box, " ".join(match.group(5).split()))  # type: ignore[arg-type]
        return tips

    def _snapshot(self):
        """Return one complete, fresh layout and its tooltips or defer to the usual all-window dump."""
        if not self._combined or self._link:
            return None
        try:
            self._push_noidle()
            raw = self._adb.shell(_SNAPSHOT_COMMAND, timeout=8, check=False)
            if "PARITY_RECHECK" in raw:
                self.snapshot_fallbacks += 1
                return None
            match = re.search(r"(?m)^PARITY_XML ([A-Za-z0-9+/=]+)\r?\nPARITY_TIPS ([A-Za-z0-9+/=]*)\r?\nPARITY_DONE\r?$", raw)
            if match:
                xml, tips = (base64.b64decode(s, validate=True).decode("utf-8") for s in match.groups())
                tree = ET.fromstring(xml)
                node = tree.find("node")
                if tree.tag == "hierarchy" and node is not None and node.get("package") == self._package:
                    self.combined_reads += 1
                    return xml, self._parse_tips(tips)
                self.snapshot_fallbacks += 1
                return None
        except (EnvError, ValueError, ET.ParseError):
            pass
        # Unsupported device or interrupted helper. Never consume a partial or stale frame.
        self._combined = False
        self.snapshot_fallbacks += 1
        return None

    def _location(self) -> str:
        if self._link:
            try:
                return self._link.where()[0]
            except (LinkError, Refused) as exc:
                self._drop_agent(exc)
        output = self._adb.shell("dumpsys activity activities", check=False)
        match = _ACTIVITY.search(output)
        return f"{match.group(1)}/{match.group(2)}" if match else ""

    def isolate(self, *, setup: bool, combined: bool = False) -> None:
        """Restrict this driver for an APK trial. An escape invalidates the whole session."""
        self._isolated = True
        self._allow_permissions = setup
        self._combined = combined and NOIDLE_DEX.is_file()

    def _check_owner(self, location: str, title: str = "", *, permission_click: bool = False) -> None:
        if not self._isolated:
            return
        owner, sep, activity = location.partition("/")
        allowed = {self._package}
        if self._allow_permissions and permission_click:
            allowed.update(("com.android.permissioncontroller", "com.google.android.permissioncontroller"))
        # The site gives the phone files to choose from, or the app asks for a folder at its first start (Koharia, 2026-12-29):
        # Android's file picker is part of the task.
        if self._files or self._file_window:
            allowed.update(FILE_PICKERS)
        if self._is_account_window(location):
            allowed.add(owner)
        overlays = set(title.removeprefix("also on screen: ").split(", ")) if title.startswith("also on screen: ") else set()
        if self._isolation_failed or not sep or not activity or owner not in allowed or overlays - allowed:
            self._isolation_failed = True
            foreign = ", ".join(sorted(overlays - allowed)) or location or "nothing"
            raise EnvError(f"APK isolation failed: unknown or external foreground ({foreign})")

    def _is_account_window(self, location: str) -> bool:
        owner, _, activity = location.partition("/")
        return owner + "/" + (owner + activity if activity.startswith(".") else activity) in self._account_windows

    def _reopen_after_back(self, location: str, title: str) -> bool:
        """The agent's own Back on the app's first screen led to the phone's home screen: open the app again.

        Wallabag closes an article by itself once it is marked as read; the Back planned after it left the app, and the
        run ended there (2026-12-21). A person would open the app again. Only directly after a Back, only from the home
        screen, where nothing is tapped, and at most REOPENS times; any other window still ends the run."""
        if not self._isolated or self._isolation_failed or not self._went_back or self._backs >= REOPENS:
            return False
        shown = {location.partition("/")[0]}
        if title.startswith("also on screen: "):
            shown.update(title.removeprefix("also on screen: ").split(", "))
        if shown <= {self._package}:
            return False
        if self._home is None:
            found = self._adb.shell("cmd package resolve-activity --brief -a android.intent.action.MAIN "
                                    "-c android.intent.category.HOME", check=False)
            self._home = next((line.strip().partition("/")[0] for line in reversed(found.splitlines())
                               if "/" in line and " " not in line.strip()), "")
        if not self._home or self._home not in shown:
            return False
        for _ in range(10):  # the home screen is already drawn while Android still names the app
            if self._location().startswith(self._home + "/"):
                break
            self._sleep(0.2)
        else:
            return False
        component = self._launcher_component()
        if not component:
            return False
        self._went_back = False
        self._backs += 1
        self._open_again(component)
        self.left_app = "Back left the app: that was its first screen. The app is open again"
        return True

    def _return_from_browser(self, location: str, title: str) -> bool:
        """A tap opened a web address in the phone's browser: close the browser and go back to the app.

        Linkwarden's arrow beside a link opens the page itself, and both app runs of linkwarden-1617 ended there after
        eight good steps (2026-12-29). A person would come back. Nothing is read or tapped in the browser, the agent
        never sees it, and it is told what happened. The same for a file that the app hands to the phone's viewer: a tap
        on a PDF in Nextcloud ended both tries of an app run (nextcloud-16039, 2026-12-30). Only the phone's own browser
        and viewers; any other window still ends the run. At most REOPENS times in a row without an action of the agent,
        for an app that opens the page by itself: a limit for the whole run took the fourth tap on that PDF for a broken
        phone, and the steps of a run have a limit of their own (2026-12-30)."""
        if not self._isolated or self._isolation_failed or self._returns >= REOPENS:
            return False
        shown = {location.partition("/")[0]}
        if title.startswith("also on screen: "):
            shown.update(title.removeprefix("also on screen: ").split(", "))
        foreign = shown - {self._package, ""}
        if len(foreign) != 1:
            return False
        if self._browser is None:
            self._browser = self._opener("-c android.intent.category.BROWSABLE -d http://example.com")
        viewer = next(iter(foreign))
        if viewer != self._browser and self._viewers is None:
            self._viewers = {self._opener(f"-d content://file/1 -t {kind}") for kind in FILE_KINDS} - {"", "android", self._browser}
        page = bool(self._browser) and viewer == self._browser
        component = self._launcher_component() if page or viewer in (self._viewers or ()) else None
        if not component:
            return False
        self._adb.shell(f"am force-stop {viewer}", check=False)
        self._returns += 1
        self._open_again(component)
        if not page:
            self.left_app = ("That opened the file in another app of the phone, outside the app under test. It is closed and the app "
                             "is in front again: the file was opened, go on in the app")
            return True
        self.left_app = ("That opened a web page in the phone's browser, outside the app, where nothing of this task is done. The "
                         "browser is closed and the app is in front again: use another control")
        return True

    def _close_app_choice(self, location: str) -> bool:
        """Android asks which other app shall open something: close the question with Back, without an answer.

        "Preview" beside a file in Android's file picker asks that. It ended a run of lespas-40 after 93 steps
        (2026-12-30). Nothing outside the app was opened yet. The question which app shall choose a file for the tested
        app is part of the task and stays (FILE_PICKERS)."""
        if (self._files or self._file_window) and location.partition("/")[0] in FILE_SOURCES:
            asks = re.escape(location)  # "Drive" in the side list of the file picker (paperless-mobile-120, 2026-12-31)
        else:
            asks = r"android/\S*\b(?:Resolver|Chooser)Activity\w*" + (
                "" if self._files or self._file_window else r"|com\.android\.intentresolver/\S+")
        if not self._isolated or self._isolation_failed or self._returns >= REOPENS or not re.fullmatch(asks, location):
            return False
        self._sleep(0.5)
        if self._location() != location:
            return True  # it passed by: with one such app on the phone Android goes on by itself
        self._returns += 1
        self._key(4)
        self._sleep(0.5)
        self.left_app = ("That led to another app of the phone. It is closed, and nothing was chosen there: nothing outside the app "
                         "belongs to this task, use another control")
        return True

    def _opener(self, what: str) -> str:
        """The package Android opens this with, or ''."""
        found = self._adb.shell(f"cmd package resolve-activity --brief -a android.intent.action.VIEW {what}", check=False)
        return next((line.strip().partition("/")[0] for line in reversed(found.splitlines())
                     if "/" in line and " " not in line.strip()), "")

    def _open_again(self, component: str) -> None:
        self.reopened += 1
        if "does not exist" in self._adb.shell(f"am start -W -a android.intent.action.MAIN -c android.intent.category.LAUNCHER -n {component}",
                                               timeout=18, check=False):
            self._start_by_package()
        self._ensure_app_in_front()

    def _answer_not_responding(self, xml: str) -> bool:
        """Android's own dialog that the tested app isn't responding: tap Wait, as a person would, and read again.

        It belongs to Android ("android"), so it counted as a foreign app and ended four runs (Wallabag, both arms;
        Files nc-e and nc-f, 2026-12-21: the emulator was busy). Only that dialog, only for the tested app, and never
        "Close app"; any other window still ends the run, and so does an app that stays stuck."""
        if not self._isolated or "android:id/aerr_wait" not in xml:
            return False
        wait = next((n for n in ET.fromstring(xml).iter("node") if n.get("resource-id") == "android:id/aerr_wait"
                     and n.get("package") == "android"), None)
        box = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", wait.get("bounds", "")) if wait is not None else None
        named = re.findall(r"Application Not Responding: ([\w.]+)",
                           self._adb.shell("dumpsys window windows", check=False) or "")
        if box is None or not named or set(named) != {self._package}:
            return False
        if self.not_responding_in_a_row >= NOT_RESPONDING_WAITS:
            self._isolation_failed = True
            raise EnvError(f"the app is not responding: Android asked {NOT_RESPONDING_WAITS} times in a row")
        x1, y1, x2, y2 = (int(v) for v in box.groups())
        self._tap((x1 + x2) // 2, (y1 + y2) // 2)
        self.not_responding += 1
        self.not_responding_in_a_row += 1
        self._sleep(3.0)
        return True

    def _gesture_strip(self, element: Any, observation: Observation) -> int | None:
        """Where Android's gesture strip at the bottom of the screen starts; asked only for the lowest element."""
        x1, y1, x2, y2 = element.bounds
        if (y1 + y2) // 2 < 600 or y2 < max(e.bounds[3] for e in observation.elements if e.bounds):
            return None  # no screen is so short that its bottom strip starts there, or something else is lower
        if self._link and self._strip is not None:
            return self._strip or None  # it does not move during a run
        found = re.search(r"type=mandatorySystemGestures frame=\[0,(\d+)\]\[\d+,\d+\] visible=true[^\n]*sideHint=BOTTOM",
                          self._adb.shell("dumpsys window displays", check=False) or "")
        self._strip = int(found.group(1)) if found else 0
        return self._strip or None

    def _check_input(self, observation: Observation | None = None, *, permission_click: bool = False) -> None:
        if not self._isolated:
            return
        if observation:
            self._check_owner(observation.location, observation.title, permission_click=permission_click)
        current = self._location()
        self._check_owner(current, permission_click=permission_click)
        if observation and current != observation.location:
            # The app went on by itself while the model was thinking (a login page that closes, a splash screen).
            # Nothing is sent to a screen the agent has not seen; it looks again and decides anew. Until 2026-12-22
            # this ended the run: both tries of MoneyBuster alone stopped at the same closing login page.
            raise ActionError("the application went to another screen by itself before this step; nothing was done. "
                              "Decide again from the screen as it is now")

    def peek(self) -> Observation | None:
        """The screen as it is at this moment, without waiting; None without the helper."""
        if not self._link:
            return None
        try:
            reading = self._link.observe(0, 0, 0)
        except (LinkError, Refused) as exc:
            self._drop_agent(exc)
            return None
        observation = self._read(reading)
        self._last_shown = observation.fingerprint()
        return observation

    def _read(self, reading: Reading) -> Observation:
        observation = parse_hierarchy(reading.xml, self._package, reading.location)
        if any(not element.name or (element.region and element.name.lower() in ("scan", "more", "add"))
               for element in observation.elements):
            observation = with_tooltips(observation, self._parse_tips(reading.tips))
        if reading.parts:
            observation = with_text_parts(observation, reading.parts)
        return with_beyond(observation, reading.beyond) if reading.beyond else observation

    def _with_labels(self, observation: Observation) -> Observation:
        """A filled field without a name, with a remark of what it said while it was empty.

        Many apps name a field only by the grey text in it, which is gone with the first letter: Piwigo's sign-in was then
        three times "text field", and an agent put the server address into the password (piwigo-166, 2026-12-30; 34 of the
        99 bugs show such fields). The fields are the same when the screen has as many of them, at the same place across,
        and mostly the same other controls. The names stay as they were, so nothing else changes."""
        if self._grey:
            observation = dataclasses.replace(observation, elements=type(observation.elements)(
                dataclasses.replace(e, value=self._without_grey(e.value), where="; ".join(
                    x for x in (e.where, f'empty, it says "{e.value}"' if e.value in self._grey else "") if x))
                if e.role == "textbox" and e.name == NAMELESS and e.value else e for e in observation.elements))
        boxes = [e for e in observation.elements if e.role == "textbox" and e.bounds and not e.beyond]
        if not boxes:
            return observation
        across = (observation.location, *((e.bounds[0], e.bounds[2]) for e in boxes))
        others = {e.name for e in observation.elements if e.role != "textbox" and e.name}
        names = [e.name for e in boxes]
        for place, around, before in reversed(self._labels):
            if (place == across and others and len(others & around) >= 0.6 * max(len(others), len(around))
                    and all(old == new or NAMELESS in (old, new) or e.value for old, new, e in zip(before, names, boxes))):
                names = [old if new == NAMELESS else new for old, new in zip(before, names)]
                self._labels.remove((place, around, before))
                break
        if any(name != NAMELESS for name in names):
            self._labels = [*self._labels[-11:], (across, others, names)]
        said = {e.id: name for e, name in zip(boxes, names) if e.name == NAMELESS and e.value and name not in (NAMELESS, "")}
        return dataclasses.replace(observation, elements=type(observation.elements)(
            dataclasses.replace(e, where="; ".join(x for x in (f'when it was empty it said "{said[e.id]}"', e.where) if x)) if e.id in said else e
            for e in observation.elements)) if said else observation

    def _with_words(self, observation: Observation) -> Observation:
        """The words drawn on controls that have no label in the screen's text (android_look.with_words)."""
        if not self._words.works or not (controls := wordless(observation, self._screen_size())):
            return observation
        with tempfile.TemporaryDirectory(prefix="parity-words-", ignore_cleanup_errors=True) as folder:
            picture = Path(folder) / "screen.png"
            try:
                self.screenshot(picture)
                if self._link:
                    self._link.finish_shot()
            except (ActionError, EnvError):
                return observation
            return with_words(observation, controls, self._words.read(picture)) if picture.is_file() else observation

    def _press_joined(self, xml: str) -> bool:
        """The click action of a control whose tap changed nothing, when its label joins several rows; a tap at another point
        of it would be a guess. BeeCount's card "Cloud Service, Default Mode, Sync, Cloud not configured" is one control on
        the screen: only its first row reacts, and its middle is the line under that row (beecount-574, 2026-12-24: 97 steps without getting in)."""
        bounds, self._joined = self._joined, None
        if bounds is None or not self._link or self.said:
            return False
        wanted = f"[{bounds[0]},{bounds[1]}][{bounds[2]},{bounds[3]}]"
        joined = any(node.get("bounds") == wanted and node.get("clickable") == "true" and len(node) == 0
                     and len([line for line in (node.get("text") or node.get("content-desc") or "").split("\n") if line.strip()])
                     >= JOINED_LINES
                     for node in ET.fromstring(xml).iter("node"))
        if not joined:
            return False
        try:
            self._link.press(bounds)
        except (LinkError, Refused):
            return False  # the screen has changed after all, or the control has no such action: the next reading tells
        return True

    def _observe_agent(self) -> Observation | None:
        """The settled screen, read through the helper.

        The helper waits until the app has reported no change for a moment. An app can still be fetching: a screen
        that differs from the one before must read the same twice, one that did not change at all gets a little more
        time to answer the last tap, and one that says it is loading is read again until it is done."""
        start = time.monotonic()
        previous: str | None = None
        while self._link:
            try:
                reading = self._link.observe(220, 380, 1500)
            except (LinkError, Refused) as exc:
                self._drop_agent(exc)
                return None
            if self._answer_not_responding(reading.xml):
                start, previous = time.monotonic(), None
                continue
            observation = self._read(reading)
            owner, _, words = reading.said.partition("\t")
            if owner == self._package and words.strip():
                self.said = " ".join(words.split())[:200]
            if (self._reopen_after_back(observation.location, observation.title)
                    or self._return_from_browser(observation.location, observation.title)
                    or self._close_app_choice(observation.location)):
                start, previous = time.monotonic(), None
                continue
            self._check_owner(observation.location, observation.title, permission_click=True)
            shown, waited = observation.fingerprint(), time.monotonic() - start
            loading = ("android.widget.ProgressBar" in reading.xml or bool(re.search(
                r"\b(?:loading|syncing|please wait|refreshing|saving|0\+ items)\b",
                observation.text + " " + " ".join(e.name for e in observation.elements), re.I)))
            empty_start = not observation.elements and not self._seen_elements
            # A new screen with nothing to act on is still being built: Grocy's "Sending test request", Element's and
            # GitNex's first screen after the sign-in. The agent spent 36 steps of three batches on waiting there
            # (2026-12-22). An app that stays like that (a reader's picture) is waited for once.
            bare = (not observation.elements or len(observation.elements) == 1 and not observation.text) and (
                observation.location not in self._bare_places)
            steady = shown == previous
            if shown == self._last_shown:
                done = steady and waited >= (TAPPED_WAIT_S if self._tapped else UNCHANGED_WAIT_S) and not empty_start
            elif loading or empty_start or bare:
                done = steady and waited >= LOADING_WAIT_S and not empty_start
                if done and bare and not loading:
                    self._bare_places.add(observation.location)
            elif self._entered is not None and all(
                    (e.role, e.name) in self._entered or not e.name or (e.role == "textbox" and e.value)
                    for e in observation.elements):
                # Only the text itself has changed so far; a filled field can have another name than the empty one, whose
                # name ended with its example text. Paperless Mobile checks a server address after Enter and shows
                # the fields for the account 0.6 s later; the reading at 0.5 s had none, and both app runs then left the
                # form or emptied it again, up to 22 steps long (2026-12-23).
                done = steady and waited >= ENTER_WAIT_S
            else:
                done = steady
            if done and shown == self._last_shown and self._tapped and self._press_joined(reading.xml):
                start, previous = time.monotonic(), None
                continue
            if done or waited >= self._settle_timeout_s:
                self._seen_elements = self._seen_elements or bool(observation.elements)
                self.not_responding_in_a_row = 0
                self.idle_snapshots += int(reading.idle)
                self._last_shown, self._tapped = shown, False
                if not observation.elements:
                    raw = self._adb.run_bytes("exec-out", "screencap", timeout=30)
                    observation = dataclasses.replace(observation, picture=picture_signature(raw))
                return observation
            previous = shown
            self._sleep(0.12)
        return None

    def observe(self) -> Observation:
        """The settled screen, with places to tap where it lists nothing (android_look.with_spots)."""
        observation = self._with_labels(self._observe_screen())
        if self._keyboard_came_back():
            observation = self._with_labels(self._observe_screen())
        if observation.elements and (observation.text or len(observation.elements) > 3):
            return observation
        return with_spots(observation, self._screen_size())

    def _keyboard_came_back(self) -> bool:
        """Whether the keyboard, closed after a text, was open again when the screen was read; it is closed once more then.

        Paperless Mobile opened it again by itself now and then: "Test connection" was missing from the list, or the tap
        meant for it went to the keyboard (paperless-mobile-120, 2026-12-31)."""
        closed, self._keyboard_closed = self._keyboard_closed, False
        if not closed or not self._link:
            return False
        try:
            return self._link.where()[1] and self._hide_keyboard()
        except LinkError as exc:
            self._drop_agent(exc)
            return False

    def _observe_screen(self) -> Observation:
        """Use a fresh idle dump for settled app screens. Recheck unstable or incomplete screens."""
        if self._link is None and self._renew:
            # The adb commands are the way out for one reading, not for the rest of the run: they read a screen that never
            # rests in 25 s, and type into it so late that the keyboard takes the next tap (grocy-758, 2026-12-28).
            self._renew, stopped = False, self.agent_note
            self.renewed += 1
            if self.use_agent():
                self.agent_note = f"started again {self.renewed} times; {stopped}"[:200]
        if self._link and (observation := self._observe_agent()) is not None:
            return self._with_words(observation)
        deadline = time.monotonic() + self._settle_timeout_s
        previous: str | None = None
        while True:
            noidle = self.not_idle_reads
            snapshot = self._snapshot() if previous is None else None
            xml, tips = snapshot if snapshot else (self._dump(), None)
            if self._answer_not_responding(xml):
                previous = None
                deadline = time.monotonic() + self._settle_timeout_s
                continue
            observation = parse_hierarchy(xml, self._package, self._location())
            if (self._reopen_after_back(observation.location, observation.title)
                    or self._return_from_browser(observation.location, observation.title)
                    or self._close_app_choice(observation.location)):
                previous = None
                deadline = time.monotonic() + self._settle_timeout_s
                continue
            self._check_owner(observation.location, observation.title, permission_click=True)
            fingerprint = observation.fingerprint()
            # The normal uiautomator dump already waits for accessibility idle. Never use the
            # single-read path for a no-idle fallback, permission dialog, spinner or empty tree.
            idle = (self._isolated and previous is None and self.not_idle_reads == noidle
                    and observation.title == self._package and bool(observation.elements)
                    and "android.widget.ProgressBar" not in xml
                    and not re.search(r"\b(?:loading|syncing|please wait|refreshing|saving|0\+ items)\b",
                                      observation.text + " " + " ".join(e.name for e in observation.elements), re.I))
            # A Flutter app builds its accessibility tree a moment after it draws: wger's first screen listed
            # nothing, and the agent clicked numbers that were not there until the run was stopped as stuck
            # (2026-12-21, wgr-a). An empty screen is read again until the deadline, until this driver has seen
            # elements once: an app that draws every screen as one picture waits only on its first screen.
            empty_start = not observation.elements and not self._seen_elements
            if (idle or fingerprint == previous and not empty_start) or time.monotonic() >= deadline:
                self._seen_elements = self._seen_elements or bool(observation.elements)
                self.not_responding_in_a_row = 0
                self.idle_snapshots += int(idle)
                if any(not element.name or (element.region and element.name.lower() in ("scan", "more", "add"))
                       for element in observation.elements):
                    observation = with_tooltips(observation, tips if tips is not None else self._tooltips())
                if not observation.elements:
                    # Nothing listed: the app draws the screen as one picture. Its pixels tell a turned page from
                    # the same page.
                    raw = self._adb.run_bytes("exec-out", "screencap", timeout=30)
                    observation = dataclasses.replace(observation, picture=picture_signature(raw))
                return observation
            previous = fingerprint
            self._sleep(0.4)

    def model_screenshot(self, observation: Observation) -> bytes | None:
        """No safe provider-facing screenshot until app-content-only capture is attested.

        ADB screencap provides the entire composited display; IME, system and
        accessibility surfaces may be absent from the parsed app XML.
        """
        return None

    def _screen_size(self) -> tuple[int, int]:
        if self._size and self._link:
            return self._size
        # `wm size` prints "Physical size: WxH" and, if set, "Override size: WxH".
        # The last one listed is the size in effect.
        sizes = re.findall(r"(\d+)x(\d+)", self._adb.shell("wm size", check=False))
        if not sizes:
            raise ActionError("the screen size is unknown")
        width, height = sizes[-1]
        self._size = int(width), int(height)
        return self._size

    # ----- acting -----

    def act(self, action: Action, observation: Observation) -> None:
        self._went_back, self.left_app, self.said, self._returns = False, "", "", 0
        aim = observation.element(action.element) if action.type == "click" else None
        self._tapped = aim is not None and aim.role not in ("textbox", "place")  # a place waits for its answer itself
        self._joined = None
        self._entered = {(e.role, e.name) for e in observation.elements} if action.type == "type" and action.submit else None
        # A model call may take seconds. Check live foreground again before injecting input. Waiting sends none.
        # Android's own question for a permission is answered or waited for like any dialog. Until 2026-12-23 a wait there
        # ended the run as an escape from the app (trackhop-96, step 23, after 22 good steps).
        self._check_input(None if action.type == "wait" else observation,
                          permission_click=action.type in ("click", "wait", "back"))
        self.typed_check = ""  # what the read-back of a typed text showed (empty: nothing was typed)
        self.piece_repairs = 0  # lost ends of pieces typed again while typing a long text
        try:
            if action.type in ("click", "type", "long_press"):
                element = observation.element(action.element)
                self._names_before = {e.name for e in observation.elements if e.role == "textbox" and e.name}
                if element is not None and element.beyond:
                    element, observation = self._bring(element, observation)
                if element is None or element.bounds is None:
                    raise ActionError("the element has no position on the screen")
                if any(e.id == element.id for e in observation.spots):
                    x, y = (element.bounds[0] + element.bounds[2]) // 2, (element.bounds[1] + element.bounds[3]) // 2
                    if action.type == "long_press":
                        self._hold(element, x, y)
                        return
                    self._tap_page(x, y, observation)
                    return
                # A field that already has the input focus takes the text as it is. Tapping it can do harm: in a
                # Flutter dialog the field's bounds are the whole screen, and a tap at their centre landed on the
                # dark area around the dialog and closed it (Waterfly III's date input, 2026-12-06).
                if self._link:
                    element, observation = self._where_now(element, observation)
                    element, observation = self._from_under_the_keyboard(element, observation)
                if self._link and element.role in ("textbox", "switch", "checkbox") and observation.can_scroll:
                    element, observation = self._into_view(element, observation)
                self._typing, self._order_before, self.added = action.text or "", None, False
                fields = [e.id for e in observation.elements if e.role == "textbox" and not e.beyond]
                if action.type == "type" and element.id in fields:
                    self._order_before = (fields.index(element.id), len(fields))
                if action.type == "type" and element.several and (action.text or "").strip():
                    self._add_entries(element, action.text or "", observation)
                    return
                if action.type == "type" and element.role == "textbox" and element.focused:
                    self._wake_field(element, observation)
                else:
                    x, y = tap_point(element, observation.elements, self._gesture_strip(element, observation))
                    x, y = self._on_the_picture(element, observation, x, y)
                    if action.type == "long_press":
                        self._hold(element, x, y)
                    else:
                        if action.type == "click" and self._link:
                            self._tap_shown(element, x, y)
                        else:
                            self._tap(x, y)
                        self._joined = element.bounds if action.type == "click" and element.role in ("button", "clickable") else None
                # Android's number wheel (a date, a time, a count) shows typed text at once but keeps its old number
                # until Enter: Fossify Calendar went to December 24 with "30" typed, Grocy saved the old due day after
                # 22 steps of typing it again (2026-12-22).
                enter = action.submit or element.name == _WHEEL_FIELD
                if action.type == "type" and self._link and (self._type_on(element, action.text or "")
                                                              or self._type_direct(element, action.text or "")):
                    if enter:
                        self._check_input()
                        self._key(66)
                    elif not element.autocomplete:
                        self._hide_keyboard_after(element, action.text or "")
                elif action.type == "type":
                    if getattr(self, "_left", None) is not None:
                        element = dataclasses.replace(element, value=self._left)
                        self._left = None
                    self._sleep(0.5)
                    # The keys go to whatever field has the focus, so where the tap put it is read before anything is
                    # deleted or typed. Until 2026-12-21 this was done only when another field had the focus before
                    # the tap; a tap that landed in a neighbour on a screen without a focused field then overwrote
                    # the neighbour, and a target that already held the text "verified" it.
                    holds = element.value == (action.text or "")
                    sure = element.focused
                    if element.role == "textbox" and not sure and (holds or any(
                            e.role == "textbox" and e.id != element.id for e in observation.elements)):
                        sure = self._ensure_focus(element)
                    count = _delete_count(element.value)
                    if element.value and count != len(element.value):
                        # A masked or shortened value hides its length; the dump has one bullet per character.
                        shown = self._field_text(element)
                        count = len(shown) if shown is not None else count
                    self._replace_text(count, action.text or "", element)
                    self.typed_check = self._verify_typed(element, action.text or "")
                    if holds and not sure and self.typed_check == "verified":
                        self.typed_check = "unknown"  # it read the same before: nothing shows where the keys went
                    if enter:
                        self._check_input()
                        self._key(66)
                    elif not element.autocomplete:
                        # Back can dismiss a native autocomplete popup before the agent can choose a result.
                        self._hide_keyboard_after(element, action.text or "")
            elif action.type == "select":
                self._slide(action, observation)
            elif action.type == "scroll":
                # Swiping across the soft keyboard can gesture-type into an already focused field. Dismiss it before
                # computing swipe bounds, also when no field on the list has the focus: Deck's description had just
                # changed to its view, the keyboard was still open, and the swipe wrote "to" into the text (Deck #1720,
                # 2026-12-23). Nothing is pressed when no keyboard is showing.
                closed = self._hide_keyboard()
                width, height = self._screen_size()
                self._check_input()
                if action.direction in ("left", "right") and action.text:
                    # One row, named by its text, moved to that side by the finger.
                    y = self._row_of(action.text, observation)
                    near, far = int(width * 0.15), int(width * 0.85)
                    start, end = (far, near) if action.direction == "left" else (near, far)
                    self._swipe(start, y, end, y)
                elif action.direction in ("left", "right"):
                    # Sideways, across the middle: "right" shows what is to the right (the next page of a reader),
                    # so the finger moves from right to left.
                    y = height // 2
                    near, far = int(width * 0.2), int(width * 0.8)
                    start, end = (far, near) if action.direction == "right" else (near, far)
                    self._swipe(start, y, end, y)
                else:
                    self._swipe_page(action.direction or "down", closed, observation)
            elif action.type == "press":
                code = PRESS_KEYS.get(action.text or "")
                if code is None:
                    raise ActionError(f"unknown key '{action.text}'")
                field = next((e for e in observation.elements if e.focused and e.role == "textbox"), None)
                if field is not None and code == 66:
                    self._wake_field(field, observation)
                self._key(code)
                way = _PAGE_KEYS.get(action.text or "")
                if way and not any(e.focused for e in observation.elements) and self._still_shows(observation, 0.6):
                    closed = self._hide_keyboard()
                    self._check_input()
                    self._swipe_page(way, closed)
            elif action.type == "back":
                self._key(4)
                self._went_back = True
            elif action.type == "wait":
                self._sleep(1.0)
                self._still_shows(observation, 4.0)  # returns as soon as something changes
            else:
                raise ActionError(f"action '{action.type}' cannot be executed on Android")
        except EnvError as exc:
            if self._isolation_failed:
                raise
            raise ActionError(str(exc)) from exc
        if not self._link:
            self._sleep(0.3)  # the helper itself waits for the app's answer

    def _slide(self, action: Action, observation: Observation) -> None:
        """Put a slider at a place along it, by a tap there. Android's own and Material's go to where their track is tapped."""
        element, place = observation.element(action.element), slider_place(action.text)
        if element is not None and element.beyond:
            element, observation = self._bring(element, observation)
        if element is None or element.bounds is None or element.role != "slider" or place is None:
            raise ActionError("only a slider takes a place in percent")
        if self._link:
            element, observation = self._where_now(element, observation)
        self._check_input()
        self._tap_shown(element, *slider_point(element.bounds, place, self._screen_size()[0]))

    def _tap_shown(self, element: Any, x: int, y: int) -> None:
        """Tap; once more when the control had hidden itself and the tap only brought it back.

        A player hides its controls after a few seconds, while the agent still thinks: nine of ten taps on Findroid's time line
        did no more than show it again (findroid-406, 2027-01-01)."""
        hidden = getattr(self, "_gone", False)
        self._tap(x, y)
        if not hidden or not self._link:
            return
        self._gone = False
        for _ in range(5):
            self._sleep(0.15)
            now = self.peek()
            if now and any((e.role, e.bounds) == (element.role, element.bounds) for e in now.elements):
                self._check_input()
                self._tap(x, y)
                return

    def _where_now(self, element: Any, observation: Observation) -> tuple[Any, Observation]:
        """The control at the place it has at this moment, read again until it stands still.

        Seconds pass between the reading and the tap. Waterfly III's piggy bank dialog grew in between, when its chart
        arrived: five taps went to the place its button had left, and both APK runs failed there (fin-c, 2026-12-21).
        A control that is not found again is tapped where it was, as before."""
        alike = [e.id for e in observation.elements if (e.role, e.name) == (element.role, element.name)]
        nth, last = alike.index(element.id), element.bounds
        self._gone = False
        found: tuple[Any, Observation] = (element, observation)
        for _ in range(MOVING_READS):
            now = self.peek()
            same = [e for e in now.elements if (e.role, e.name) == (element.role, element.name)] if now else []
            if now is None or len(same) != len(alike) or same[nth].bounds is None:
                if now and now.elements and not any(e.bounds == element.bounds and e.role == element.role for e in now.elements):
                    self._sleep(0.1)  # read twice: a screen that is just being drawn may lack a control for a moment
                    again = self.peek()
                    self._gone = bool(again and again.elements and again.location == observation.location and not any(
                        e.bounds == element.bounds and e.role == element.role for e in again.elements))
                return found
            found = same[nth], now
            if same[nth].bounds == last:
                return found
            last = same[nth].bounds
            self._sleep(0.1)
        return found

    def _from_under_the_keyboard(self, element: Any, observation: Observation) -> tuple[Any, Observation]:
        """A control in the lower part of the screen while the keyboard shows: the keyboard is closed first.

        A keyboard can open again after the tool has closed it and looked at the screen. The tap on "Test connection" then
        pressed the comma, the server address was wrong from there on, and the run never signed in (paperless-mobile-120,
        2026-12-31). A control above the keyboard is tapped as it is: a list of suggestions may need the keyboard."""
        middle = (element.bounds[1] + element.bounds[3]) // 2
        if element.focused or middle < self._screen_size()[1] * KEYBOARD_TOP:
            return element, observation
        try:
            if not self._link.where()[1] or not self._hide_keyboard():  # type: ignore[union-attr]
                return element, observation
        except (LinkError, Refused) as exc:
            self._drop_agent(exc)
            return element, observation
        return self._where_now(element, observation)

    def _bring(self, element: Any, observation: Observation) -> tuple[Any, Observation]:
        """A control of this screen that is out of view, scrolled to first, as a browser does before it clicks."""
        way = f"scroll {element.beyond} to it first"
        if not self._link or element.place is None:
            raise ActionError(f"'{element.name}' is out of view: {way}")
        self._check_input()
        try:
            self._link.show(*element.place)
        except Refused as exc:
            raise ActionError(f"'{element.name}' is out of view and could not be brought into view ({exc}): {way}") from exc
        except LinkError as exc:
            self._drop_agent(exc)
            raise ActionError(f"'{element.name}' is out of view: {way}") from exc
        moved = self._observe_agent()

        def found(seen: Any) -> list[Any]:
            return [e for e in seen.elements if not e.beyond and (e.role, e.name) == (element.role, element.name)] if seen else []

        now = found(moved)
        if moved and not now:  # brought to the edge, where the app's own bar covers it
            width, height = self._screen_size()
            start, end = (0.4, 0.6) if element.beyond == "up" else (0.6, 0.4)
            self._swipe(width // 2, int(height * start), width // 2, int(height * end))
            moved = self._observe_agent()
            now = found(moved)
        if len(now) != 1:
            raise ActionError(f"the screen was scrolled to '{element.name}', but it is not clear which control that is now: "
                              "look at the screen again" if now else f"'{element.name}' did not come into view: {way}")
        self.brought += 1
        return now[0], moved  # type: ignore[return-value]

    def _into_view(self, element: Any, observation: Observation) -> tuple[Any, Observation]:
        """A form field cut off by the bottom edge, moved up first, as a browser does before it types.

        A tap on the visible part of Invoice Ninja's Task Rate, at the very bottom, gave it no focus: three steps to
        scroll and type again, in both APK runs (2026-12-21)."""
        width, height = self._screen_size()
        if element.bounds[3] < height * 0.96:
            return element, observation
        alike = [e.id for e in observation.elements if (e.role, e.name) == (element.role, element.name)]
        self._hide_keyboard()
        self._check_input()
        self._swipe(width // 2, int(height * 0.62), width // 2, int(height * 0.34))
        moved = self._observe_agent()
        now = [e for e in moved.elements if (e.role, e.name) == (element.role, element.name)] if moved else []
        if len(now) == len(alike) and now[alike.index(element.id)].bounds:
            return now[alike.index(element.id)], moved
        raise ActionError(f"'{element.name}' was at the edge of the screen and is not where it was after scrolling to "
                          "it: look at the screen again")

    def _hold(self, element: Any, x: int, y: int) -> None:
        """Press and hold a control; once more beside its label when the label only showed its own tooltip.

        The middle of KitchenOwl's planned meal is its title, and a title held there shows a tooltip with the same words:
        the card, which removes the meal when held, never got the press (kol-b, 2026-12-22)."""
        def labels() -> Counter[str]:
            found = (_own_label(node) for node in ET.fromstring(self._dump()).iter("node"))
            return Counter(" ".join(label.split()).casefold() for label in found if label)

        before = labels()
        self._swipe(x, y, x, y, HOLD_MS)
        self._sleep(0.3)
        after, name = labels(), " ".join(element.name.split()).casefold()
        shown = after - before
        if shown and not before - after and all(label in name for label in shown):
            x1, y1, x2, y2 = element.bounds
            self._swipe(x1 + (x2 - x1) * 3 // 20, y1 + (y2 - y1) * 3 // 20, x1 + (x2 - x1) * 3 // 20,
                        y1 + (y2 - y1) * 3 // 20, HOLD_MS)

    def _row_of(self, text: str, observation: Observation) -> int:
        """The height of the row that shows `text`; of the last one when several do.

        Rows that only react to a swipe are not controls, and the agent sees them as plain text: Tempo's playlist
        editor removes a song this way and no other (sub-a, 2026-12-21)."""
        wanted = " ".join(text.split()).casefold()
        shown = [(e.name, e.bounds) for e in observation.elements if e.bounds]
        shown += [(_own_label(n), _bounds(n)) for n in ET.fromstring(self._dump()).iter("node")
                  if n.get("package", self._package) == self._package]
        for same in (lambda name: name == wanted, lambda name: name.startswith(wanted)):
            hits = [box for name, box in shown if name and box and same(" ".join(name.split()).casefold())]
            if hits:
                box = max(hits, key=lambda b: b[1])
                return (box[1] + box[3]) // 2
        raise ActionError(f"no row on this screen shows '{text}'")

    def _tap_page(self, x: int, y: int, before: Observation) -> None:
        """Tap a place of a page and wait for its answer: something newly listed, or another picture in its middle. A
        notice that goes away by itself is none.

        Komelia's reader answers a tap only 3.3 s after it opened, however early the tap came (12 of 12 tries,
        2026-12-22). Read before that, the tap seems to have done nothing, and a second one takes its answer back."""
        def page() -> str:
            return picture_signature(self._adb.run_bytes("exec-out", "screencap", timeout=30), (0.2, 0.8))

        shown = page() if self._link else ""
        self._tap(x, y)
        known, end = {(e.role, e.name) for e in before.elements}, time.monotonic() + PLACE_WAIT_S
        while self._link:
            self._sleep(0.3)
            now = self.peek()
            if (now is None or {(e.role, e.name) for e in now.elements} - known or page() != shown
                    or time.monotonic() >= end):
                return

    def _still_shows(self, before: Observation, wait: float) -> bool:
        """Whether nothing on the screen changes for `wait` seconds; False without the helper, when it cannot be told
        quickly."""
        end = time.monotonic() + wait
        while self._link:
            self._sleep(0.3)
            now = self.peek()
            if now is not None and not now.elements:
                now = dataclasses.replace(now, picture=picture_signature(
                    self._adb.run_bytes("exec-out", "screencap", timeout=30)))
            if now is None or now.fingerprint() != before.fingerprint():
                return False
            if time.monotonic() >= end:
                return True
        return False

    def _swipe_page(self, way: str, whole: bool = True, observation: Observation | None = None) -> None:
        """Move the page up or down with the finger, across the middle of the screen. Not `whole`: above an open keyboard."""
        width, height = self._screen_size()
        x = width // 2
        top, bottom = (int(height * 0.3), int(height * 0.7)) if whole else (int(height * 0.2), int(height * 0.54))
        if whole and way == "up" and observation is not None:
            # A sheet that begins lower down: a finger that starts above it closes it (vicu-98: three unsaved tasks, 2026-12-31).
            edges = [e.bounds[1] for e in observation.elements if e.bounds and not e.beyond and e.bounds[3] - e.bounds[1] < height / 2]
            if edges and min(edges) > top:
                top = min(int(min(edges) + height * 0.05), int(height * 0.6))
                bottom = int(height * 0.9)
        start, end = (bottom, top) if way == "down" else (top, bottom)
        self._swipe(x, start, x, end)

    def _swipe(self, x1: int, y1: int, x2: int, y2: int, ms: int = 300) -> None:
        if self._link:
            try:
                return self._link.swipe(x1, y1, x2, y2, ms)
            except Refused as exc:
                raise ActionError(f"Android refused the swipe: {exc}") from exc
            except LinkError as exc:
                self._drop_agent(exc)
        self._adb.shell(f"input swipe {x1} {y1} {x2} {y2} {ms}")

    def _wake_field(self, element: Any, observation: Observation) -> None:
        """Tap a field that has the focus while the keyboard is closed, and wait for the keyboard.

        A Flutter field goes on saying that it has the focus after its keyboard was closed, but takes neither a text nor
        Enter then. Android's reading shows the new text all the same, so the step looked done while the application held
        the old one: Paperless Mobile's sign-in form did nothing for up to 22 steps (2026-12-23). Not for a field that is
        as large as the screen: a Flutter dialog reports it so, and a tap in its middle closes the dialog."""
        if not self._link or element.bounds is None or (
                element.bounds[3] - element.bounds[1] >= self._screen_size()[1] * 0.8):
            return
        try:
            if self._link.where()[1]:
                return
            self._check_input()
            self._tap(*tap_point(element, observation.elements, self._gesture_strip(element, observation)))
            end = time.monotonic() + KEYBOARD_WAIT_S
            while time.monotonic() < end and not self._link.where()[1]:
                self._sleep(0.1)
        except (LinkError, Refused) as exc:
            self._drop_agent(exc)

    def _without_grey(self, text: str, element: Any = None) -> str:
        """A field's text without the grey words of the empty field.

        Some Flutter apps give a field's text as "what was typed, grey words" and name neither. Piwigo's agents took the grey
        words for rubbish behind the address and spent 61 and 85 steps on removing it (piwigo-139, 2026-12-31). They are known
        as such once a text was typed into a field that said them, and it then reads "text, words"."""
        said = element.value if element is not None and element.name == NAMELESS else ""
        typed, _, rest = text.rpartition(", ")

        def grey(words: str) -> bool:  # Piwigo adds its own "https://" and "/" to the words, in one state and not in another
            return bool(typed) and words in rest and len(rest) <= len(words) + 12

        if said and grey(said) and self._typing.startswith(typed):
            self._grey.add(said)
        if text in self._grey:
            return ""
        return typed if any(grey(words) for words in self._grey) else text

    def _type_on(self, element: Any, text: str) -> bool:
        """Type only what is new, when a text begins with what the field already holds.

        Putting in the whole text anew turns what is more than letters into letters: a mention in a chat became plain text, and
        the run counted as having met the bug that does just that (nextcloud-talk-5420, 2026-12-31). A text that begins with a
        space goes on behind what is there. False: the field is to be filled in the usual way."""
        shown, behind = element.value.strip(), text[:1] == " "
        if element.role != "textbox" or not shown or not (behind or (len(shown) >= 3 and _plain(text).startswith(_plain(shown)))):
            return False
        held, target, other = self._locate(element)
        if not held or not held.strip() or "•" in held or target is None or not target.focused or other or text == held:
            return False
        if behind:
            # A space alone is typed as it is: it wiped the mention it was to stand behind (nextcloud-talk-5420, 2027-01-01).
            text = held + (text.lstrip(" ") if held.endswith(" ") and text.strip() else text)
        elif not text.startswith(held):
            # A space too many at the end of what it holds ("Mira Holm  " for "Mira Holm hello"), or signs in it that only look
            # like the ones typed: a mention's space that does not break. The agent cannot see either, and the whole text was
            # typed anew over the mention (nextcloud-talk-5420, 2027-01-01).
            begun = re.match(r"\s+".join(re.escape(word) for word in _plain(held).split()), text)
            if begun is None:
                return False
            rest = text[begun.end():]
            text = held + (rest.lstrip(" ") if held[-1:].isspace() else rest)
        self._check_input()
        self._adb.shell(f"input keycombination {KEY_CTRL_LEFT} 123", check=False)  # to the end of the text
        try:
            if text == held:
                pass  # it holds all of it already
            elif text[len(held):].strip():
                self._replace_text(0, text[len(held):], element)
            else:  # _replace_text takes no text of spaces alone; the field was then emptied after all
                for _ in text[len(held):]:
                    self._adb.shell("input keyevent 62")
        except ActionError:
            return False
        self._sleep(0.3)
        now = self._locate(element)[0]
        if _plain(now or "") != _plain(text):
            return False
        self.typed_check, self.added = "verified", True
        return True

    def _type_direct(self, element: Any, text: str) -> bool:
        """Put a text into the field in one go, through the action Android offers for it, and read it back.

        The field has been tapped. Nothing is written until the field itself (or, when the screen has only this one,
        no other) has the focus. False: this field does not take a text this way, or does not show it afterwards; the
        keys are used then, with their own checks, on what the field holds by then (`_left`)."""
        self._left: str | None = None
        if element.role != "textbox":
            return False
        # An app lists the people for an "@" only when a key is pressed, not for a text that is put in at once: Element's
        # list of members never opened, in both app runs (element-1506, 2026-12-30). The last letter is such a key then.
        last = text[-1:] if _NAME_SIGN.search(text) else ""
        looked = False
        try:
            for attempt in range(10):
                held, target, _ = self._locate(element)
                if attempt == 3 and target is not None and target.bounds is not None and not target.focused:
                    self._tap_again(target)  # the first tap only closed a list of suggestions that lay over the form
                    continue
                if target is not None and target.bounds is not None and target.focused:
                    self._check_input()
                    try:
                        if last and held:
                            self._link.set_text(target.bounds, "")  # type: ignore[union-attr]
                            self._sleep(0.3)  # Element lists no names for a text that replaces another one
                        self._link.set_text(target.bounds, text[:-1] if last else text)  # type: ignore[union-attr]
                        if last:
                            self._press_last(last, text)
                        break
                    except Refused as exc:
                        # A sheet slides up with the keyboard: the field has moved since it was located.
                        if "no such field" not in str(exc):
                            raise
                elif attempt >= 5:
                    if looked or not self._tap_the_lines(target):
                        return False
                    looked = True
                    continue
                self._sleep(0.1)
            else:
                return False
        except Refused:
            return False
        except LinkError as exc:
            self._drop_agent(exc)
            return False
        shown = None
        for _ in range(4):
            shown, target, other = self._locate(element)
            if shown == text.replace("\r\n", "\n"):
                self.typed_check = "verified"
                return True
            self._sleep(0.1)
        if last and shown is not None and not (shown and set(shown) <= {"•", "*"} and len(shown) == len(text)):
            # The key was lost or went to another place in the text: the whole text at once, as for any other.
            try:
                if target is not None and target.bounds is not None:
                    self._link.set_text(target.bounds, text)  # type: ignore[union-attr]
                    shown, target, other = self._locate(element)
            except Refused:
                pass
            except LinkError as exc:
                self._drop_agent(exc)
                return False
            if shown == text:
                self.typed_check = "verified"
                return True
        if shown is None:
            self.typed_check = "unknown"  # Android says the field took it, and it cannot be read
            return True
        if shown and set(shown) <= {"•", "*"} and len(shown) == len(text):
            self.typed_check = "masked"
            return True
        if shown and shown != element.value and len(text) <= TYPE_CHUNK:
            self.typed_check = "shown_differently"  # the app formats it: a date, an amount
            return True
        self._left = shown
        return False

    def _press_last(self, letter: str, text: str = "") -> None:
        """Press the last letter of a text with a name sign in it, and give the app a moment to show its list."""
        def listed() -> list[str]:
            shown = self._read(self._link.observe(100, 150, 600))  # type: ignore[union-attr]
            return [e.name for e in shown.elements if e.role != "textbox"]

        before = listed()
        self._check_input()
        self._adb.shell("input text " + quote_for_device_shell(encode_input_text(letter)))
        end = time.monotonic() + SUGGESTIONS_WAIT_S
        while len(now := listed()) <= len(before) and time.monotonic() < end:
            self._sleep(0.2)
        new = [name for name in dict.fromkeys(now) if name and now.count(name) > before.count(name)][:5]
        if len(now) > len(before) and new:
            self.left_app = ("While you typed, the app opened a list: " + ", ".join(f'"{name}"' for name in new) + ". The typed letters "
                             "alone are plain text; to refer to an entry, tap it in the list")
        elif re.search(r"@\w+ \w", text):
            self.left_app = ("The app opened no list of names for this text. Most apps list a person only for the first letters of the name: "
                             "type @ and the first name alone, then tap the person in the list")

    def _replace_text(self, delete_count: int, text: str, element: Any = None, keys: bool = False) -> None:
        if delete_count > 0:
            self._check_input()
            selected = False
            if not keys:
                # Select all, then one Delete: a Flutter field takes about a quarter second per key, so emptying a
                # 66-character path key by key took half a minute (Paperless Mobile, 2026-12-21). A device without
                # key combinations says so, and the keys are used; one that ignores them leaves the old text, which
                # the read-back finds around the new text and empties key by key.
                answer = self._adb.shell(f"input keycombination {KEY_CTRL_LEFT} {KEY_A}", check=False)
                selected = not re.search(r"error|unknown|usage", answer or "", re.I)
                if selected:
                    self._adb.shell("input keyevent 67")
            if not selected:
                for command in _clearing_keys(delete_count):
                    self._check_input()
                    self._adb.shell(command)
        if text:
            # `input text` types one line; a line break is the Enter key (Markdown release notes need real lines:
            # Forgejo's notes were saved as one line when the whole entry was refused, 2026-12-20).
            lines = text.replace("\r\n", "\n").split("\n")
            if not any(line.strip() for line in lines):
                raise ActionError("cannot type an empty string")
            for line in lines:
                if line:
                    encode_input_text(line)  # refuse text adb cannot type before typing any of it
            for number, line in enumerate(lines):
                if number:
                    self._check_input()
                    self._adb.shell("input keyevent 66")
                # A long text (an access token is about 1000 characters) is typed in small pieces: in one piece
                # adb or the app can drop characters, and a token that is cut short is just a wrong token.
                for start in range(0, len(line), TYPE_CHUNK):
                    self._check_input()
                    piece = line[start : start + TYPE_CHUNK]
                    self._adb.shell("input text " + quote_for_device_shell(encode_input_text(piece)))
                    if start + TYPE_CHUNK < len(line):
                        self._sleep(0.1)
                        if element is not None and len(lines) == 1:
                            # A Flutter field applies typed keys a moment later and drops the end of a piece that
                            # the next piece overtakes (Paperless Mobile, 2026-12-21): wait until it has caught up,
                            # and type the end it lost before the next piece.
                            expected = line[: start + TYPE_CHUNK]
                            shown = self._settle(element, expected)
                            if self._elsewhere:
                                raise ActionError(f"'{self._elsewhere}' took the focus while '{element.name}' was being "
                                                  "typed, so the rest was not typed")
                            if shown is not None and shown != expected and expected.startswith(shown):
                                self._check_input()
                                self._adb.shell("input keyevent 123")
                                self._adb.shell("input text " + quote_for_device_shell(
                                    encode_input_text(expected[len(shown):])))
                                self.piece_repairs += 1

    def _locate(self, element: Any) -> tuple[str | None, Any, str | None]:
        """From a fresh dump: the full text of the field `element` names (None: not found or not readable), the field
        itself as it is now, and the name of another field that holds the input focus (None: no other field does, or
        it cannot be told apart from this one).

        The field is found by its rectangle, else as the only text field of the same name on the screen: opening the
        keyboard scrolls a form, and the field moves (2026-12-21). Two fields of that name that both moved cannot be
        told apart, and neither is taken for the other."""
        snapshot = self._snapshot()  # the active window only, in half the time of the dump of all windows
        if snapshot:
            found = self._locate_in(snapshot[0], element)
            if found[1] is not None:
                return found
        return self._locate_in(self._dump(), element)

    def _locate_in(self, xml: str, element: Any) -> tuple[str | None, Any, str | None]:
        boxes = [e for e in parse_hierarchy(xml, self._package).elements if e.role == "textbox"]

        def named(e):
            # A focused field can add its hint to its label ('Server Address' became 'Server Address
            # http://192.168.1.50:8000' in Paperless Mobile, 2026-12-21): one name may extend the other.
            return bool(e.name and element.name) and (e.name.startswith(element.name) or element.name.startswith(e.name))

        def overlap(e):
            if e.bounds is None or element.bounds is None:
                return 0.0
            (a1, b1, a2, b2), (x1, y1, x2, y2) = e.bounds, element.bounds
            inter = max(0, min(a2, x2) - max(a1, x1)) * max(0, min(b2, y2) - max(b1, y1))
            smaller = min((a2 - a1) * (b2 - b1), (x2 - x1) * (y2 - y1))
            return inter / smaller if smaller > 0 else 0.0

        # A rectangle alone never names the field: the keyboard shifts a dialog, and another field then sits where
        # this one was (Tempo's server form, live 2026-12-21: the user name went into the server name, and the
        # read-back at the old rectangle "verified" it). The name must match too; an unnamed field goes by place.
        same = [e for e in boxes if named(e)] if element.name else boxes
        if element.name == NAMELESS:
            # A field without a name can get one with the cursor: Read You shows a field's label only then, and the
            # address could not be typed ('Server URL' kept the focus, readyou-398, 2026-12-24). It is the only field
            # with the cursor and a name that no field had before; an old name that only grew is an old field.
            fresh = [e for e in boxes if e.focused and e.name and e.name != NAMELESS and not any(
                e.name.startswith(old) or old.startswith(e.name) for old in self._names_before if old != NAMELESS)]
            if len(fresh) == 1:
                same = fresh
        if element.name and not same:
            # A field named by its hint alone loses that name with its first character (an amount's "0.00"), and every
            # such text was reported as unread. Same place, no name of its own, and the old name is nowhere.
            # The keyboard can have moved it by then (a dialog's only field).
            same = [e for e in boxes if e.name == NAMELESS and (e.bounds == element.bounds or len(boxes) == 1)]
        target = None
        if element.name == NAMELESS and self._order_before and self._order_before[1] == len(boxes) > 1 and boxes[self._order_before[0]] in same:
            # Fields without names keep their order when the keyboard pushes the form up, not their places: the address went
            # into the password (piwigo-166, 2026-12-31).
            target = boxes[self._order_before[0]]
        if target is None:
            target = next((e for e in same if e.bounds == element.bounds), None)
        if target is None:
            covering = sorted((e for e in same if overlap(e) > 0.5), key=overlap, reverse=True)
            target = covering[0] if covering else None
        if target is None and element.name:
            target = same[0] if len(same) == 1 else None
        other = None
        for e in boxes:
            if e.focused and (target is None or e.bounds != target.bounds):
                if target is None and named(e):
                    continue  # perhaps this very field, moved: not known to be another one
                other = e.name or "another field"
                break
        if target is None or target.bounds is None:
            return None, target, other
        wanted = f"[{target.bounds[0]},{target.bounds[1]}][{target.bounds[2]},{target.bounds[3]}]"
        for node in ET.fromstring(xml).iter("node"):
            if node.get("bounds") == wanted and node.get("class", "").endswith(_FIELD_CLASSES):
                text = node.get("text", "")
                # An empty field reports its hint as its text on some Android versions.
                text = self._without_grey(text, element)
                return ("" if text and text == node.get("hint") else text), target, other
        return None, target, other

    def _field_text(self, element: Any) -> str | None:
        return self._locate(element)[0]

    def _tap_again(self, target: Any) -> None:
        """A second tap on a field as it is on the screen now, at a point no other control covers.

        It went to the middle of the field's top until 2026-12-21. Waterfly III's currency button lies there, so an
        amount typed after a title with suggestions opened the currency list, in both APK arms of fin-a and fin-c."""
        elements = parse_hierarchy(self._dump(), self._package).elements
        here = next((e for e in elements if e.role == "textbox" and e.bounds == target.bounds), target)
        self._check_input()
        self._tap(*tap_point(here, elements, again=True))

    def _tap_the_lines(self, target: Any) -> bool:
        """Tap each line that is drawn in a tall text field without the focus until it has it.

        Immich reports the whole sheet of a photo's details as one text field: date, description, file name. The
        description's line is one of five, and both taps went to others, so nothing could be typed (immich-4691,
        2026-12-24). A line that belongs to another control is left alone."""
        if target is None or target.bounds is None or target.bounds[3] - target.bounds[1] < self._screen_size()[1] // 8:
            return False
        others = [e.bounds for e in parse_hierarchy(self._dump(), self._package).elements
                  if e.bounds is not None and e.bounds != target.bounds and _inside(e.bounds, target.bounds)]
        try:
            picture = self._adb.run_bytes("exec-out", "screencap", "-p", timeout=15)
        except (ActionError, EnvError):
            return False
        for x, y in drawn_lines(picture, target.bounds)[:_MOST_LINES]:
            if any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in others):
                continue
            self._check_input()
            self._tap(x, y)
            self._sleep(0.3)
            _, now, other = self._locate(target)
            if other is not None:
                return False
            if now is not None and now.focused:
                return True
        return False

    def _ensure_focus(self, element: Any, typed: bool = False) -> bool:
        """After the tap, the cursor must not be in another field: typing goes wherever the focus is. A tap that left
        it in the name field of Paperless Mobile put a storage path there (2026-12-21). One more tap on the field's
        input line (its top), then nothing is typed rather than another field changed. Returns whether the field
        itself says it has the focus; when no field says so, nothing is known either way (False), and the text is
        typed and read back."""
        _, target, other = self._locate(element)
        if other is not None and target is not None and target.bounds is not None:
            self._tap_again(target)
            self._sleep(0.5)
            _, target, other = self._locate(element)
        if other is not None:
            raise ActionError(f"the tap did not put the cursor in '{element.name}': '{other}' kept the focus, so "
                              + ("the missing text was not typed" if typed else "nothing was typed"))
        return bool(target is not None and target.focused)

    def _settle(self, element: Any, expected: str) -> str | None:
        """Read the field until it shows `expected` or two reads agree (late keys have arrived); its last text."""
        shown, _, self._elsewhere = self._locate(element)
        for _ in range(SETTLE_READS):
            if shown is None or shown == expected:
                return shown
            self._sleep(0.4)
            again, _, self._elsewhere = self._locate(element)
            if again == shown:
                return shown
            shown = again
        return shown

    def _add_entries(self, element: Any, text: str, observation: Observation) -> None:
        """Add the entries of `text` to a field that holds a list of them; those it has already are left alone.

        Such a field makes an entry of what is typed when a comma follows. Text put in at once, or typed over the old
        content, replaced the entries: Etar's event kept only the last of two guests, and the two app runs spent 20 and
        50 steps on it (etar-2197, 2026-12-22)."""
        def parts(value: str) -> list[str]:
            return [entry for part in re.split(r"[,;\n]", value) if (entry := " ".join(part.split()))]

        there = {entry.strip("<> ").casefold() for entry in parts(element.value)}
        new = [entry for entry in parts(text) if entry.strip("<> ").casefold() not in there]
        if not new:
            return
        if not element.focused:
            if element.value:  # the lower right corner: a tap on an entry opens or selects it
                self._tap(element.bounds[2] - 12, element.bounds[3] - 12)
            else:
                self._tap(*tap_point(element, observation.elements, self._gesture_strip(element, observation)))
            self._sleep(0.5)
            self._ensure_focus(element)
        self._check_input()
        self._adb.shell("input keycombination 113 123", check=False)  # Ctrl+End: behind the last entry
        if element.value and element.value.rstrip()[-1:] not in (",", ";"):
            self._adb.shell("input text " + quote_for_device_shell(encode_input_text(", ")))
        for entry in new:
            self._check_input()
            self._adb.shell("input text " + quote_for_device_shell(encode_input_text(entry + ", ")))
        self._sleep(0.3)
        shown = self._field_text(element)
        self.typed_check = ("unknown" if shown is None else
                            "verified" if all(entry.casefold() in shown.casefold() for entry in new) else
                            "shown_differently")  # an entry can show the name of a known contact

    def _verify_typed(self, element: Any, text: str) -> str:
        """After typing, read the field back; what is known about it: verified, repaired, masked (a password of the
        right length), shown_differently (a short text the app formats: a date, an amount, trimmed spaces) or
        unknown (the field could not be found or read). Missing characters are typed again; a long text (a token)
        must arrive exactly. Until 2026-12-21 only long texts were read back, at the field's old rectangle: a Flutter
        form dropped the end of short texts when the keyboard closed, and of the first piece of long ones."""
        lines = text.replace("\r\n", "\n")
        repaired = False
        for attempt in range(TYPE_ATTEMPTS):
            shown = self._settle(element, lines)
            if shown is None:
                return "unknown"
            if shown == lines:
                return "repaired" if repaired or self.piece_repairs else "verified"
            stale = len(shown) > len(lines) and lines in shown  # the old text was not removed
            if stale:
                pass
            elif bool(shown) and set(shown) <= {"•", "*"}:
                if len(shown) == len(lines):
                    return "masked"
                if len(shown) > len(lines) and len(lines) <= TYPE_CHUNK:
                    return "shown_differently"  # a mask of its own length, not lost keys
            else:
                lost = len(shown) < len(lines) and _subsequence(shown, lines)
                if len(lines) <= TYPE_CHUNK and (not lost or shown == lines.strip()):
                    return "shown_differently"
            if attempt + 1 == TYPE_ATTEMPTS:
                raise ActionError(f"typed {len(text)} characters but the field holds {len(shown)}; the text was not "
                                  "entered completely")
            repaired = True
            if self._elsewhere:  # the focus went to another field meanwhile: the repair must not go there
                self._ensure_focus(element, typed=True)
            if shown and lines.startswith(shown) and "\n" not in lines and not stale:
                self._adb.shell("input keyevent 123")  # the cursor to the end, after what is there
                self._replace_text(0, lines[len(shown):])  # only the end is missing
            else:
                self._replace_text(len(shown) + 8, text, keys=stale)  # empty the field and type it again
        return "unknown"

    def _hide_keyboard_after(self, element: Any, text: str) -> None:
        """Close the keyboard after a text; a search field gets the cursor back when its list of suggestions went too.

        Android names its own fields with suggestions (`autocomplete`), a Flutter or Compose field does not say that it
        is one. wger's "Search exercise to add" lists the exercises only while the keyboard is open: the step showed the
        typed word and no result (wger-1149, by hand, 2026-12-24). Only rows with the typed words count, and only when
        not one of them is left."""
        words = " ".join(text.split()).casefold()
        if not self._link or len(words) < 2 or not _SEARCH_FIELD.search(element.name):
            self._keyboard_closed = self._hide_keyboard()
            return
        try:
            end = time.monotonic() + SUGGESTIONS_WAIT_S
            while not (listed := self._rows_with(words)) and time.monotonic() < end:
                self._sleep(0.2)
            self._hide_keyboard()
            if not listed or not self._link or self._rows_with(words):
                return
            _, target, _ = self._locate(element)
            if target is not None and target.bounds is not None:
                self._tap_again(target)
        except (LinkError, Refused) as exc:
            self._drop_agent(exc)

    def _rows_with(self, words: str) -> bool:
        """Whether the screen has a control to press, not a text field, that holds these words."""
        shown = self._read(self._link.observe(150, 200, 800))  # type: ignore[union-attr]
        return any(e.role != "textbox" and words in e.name.casefold() for e in shown.elements)

    def _hide_keyboard(self) -> bool:
        """Close the keyboard and see that it is gone. False: it is still open, so nothing may be swiped across it.

        Grocy's purchase form took the Back key for itself, and nobody looked: the keyboard hid half the form, and each
        scroll wrote a word into its product field, in both app runs (grocy-778, 2026-12-29). Then the keyboard's own
        arrow at the bottom left closes it. Not a second Back: one that comes late would leave the screen."""
        # Back closes the keyboard only while it is showing; otherwise it would leave the screen.
        if self._link:
            try:
                if not self._link.where()[1]:
                    return True
                self._check_input()
                self._key(4)
                if self._keyboard_gone():
                    return True
                width, height = self._screen_size()
                self._check_input()
                self._tap(int(width * 0.105), int(height * 0.974))
                return self._keyboard_gone()
            except (LinkError, Refused) as exc:
                self._drop_agent(exc)
        if "mInputShown=true" in self._adb.shell("dumpsys input_method", check=False):
            self._check_input()
            self._adb.shell("input keyevent 4")
        return True

    def _keyboard_gone(self) -> bool:
        end = time.monotonic() + KEYBOARD_GONE_S
        while self._link.where()[1]:  # type: ignore[union-attr]
            if time.monotonic() >= end:
                return False
            self._sleep(0.1)
        return True

    # ----- reporting -----

    def crash_report(self) -> str | None:
        log = self._adb.run("logcat", "-b", "crash", "-d", "-v", "brief", check=False)
        # Java names the exception; a crash in native code (SIGSEGV in a library) leaves ">>> package <<<" instead
        # (BeeCount, 2026-12-25: the run was called an environment error).
        if ("FATAL EXCEPTION" in log and self._package in log) or f">>> {self._package} <<<" in log:
            return crash_text(log, self._package)
        return None

    def _on_the_picture(self, element: Any, observation: Observation, x: int, y: int) -> tuple[int, int]:
        """The place to tap on a row that is one control without a name and holds no other one (android_look.drawn_point)."""
        if element.name or element.role not in ("clickable", "button"):
            return x, y
        x1, y1, x2, y2 = element.bounds
        width, height = self._screen_size()
        if x2 - x1 < width * 0.6 or y2 - y1 > height / 2 or any(
                other.id != element.id and other.bounds and x1 <= other.bounds[0] and y1 <= other.bounds[1]
                and other.bounds[2] <= x2 and other.bounds[3] <= y2 for other in observation.elements):
            return x, y
        try:
            return drawn_point(self._adb.run_bytes("exec-out", "screencap", "-p", timeout=15), element, x, y)
        except (ActionError, EnvError):
            return x, y

    def redrawn(self, before: Path, element: Any) -> bool:
        """Whether a tapped control now looks different although the layout reads the same.

        Waterfly III's switch between saving and spending has no name and no state, only another arrow and colour, and a
        rating star only fills: "no visible effect" was said of 26 such taps in the saved runs (2026-12-21). They changed
        22 to 94 % of the control, everything else below 6 %. The second picture lets a tap's ripple fade first."""
        if element is None or element.bounds is None or element.role == "textbox" or not Path(before).is_file():
            return False
        now = Path(before).with_name("after-tap.png")
        try:
            for wait in (0.0, 0.4):
                self._sleep(wait)
                now.unlink(missing_ok=True)
                self.screenshot(now)
                if self._link:
                    self._link.finish_shot()
                if redrawn_share(before, now, element.bounds) < (REDRAWN_IN_TEXT if element.in_text else REDRAWN):
                    return False
            return True
        except (OSError, ActionError, EnvError):
            return False  # without a picture nothing is claimed
        finally:
            now.unlink(missing_ok=True)

    def screenshot(self, path: Any) -> None:
        if self._link:
            try:
                return self._link.screenshot(Path(path))
            except (LinkError, Refused) as exc:
                self._drop_agent(exc)
        data = self._adb.run_bytes("exec-out", "screencap", "-p", timeout=30)
        if not data.startswith(b"\x89PNG"):
            raise ActionError("the device returned no PNG screenshot")
        path.write_bytes(data)

    def picture_allowed(self) -> bool:
        """Only the test's own emulator may be shown to the model (picture.py), never a person's phone."""
        # Without a serial in the site's settings adb takes the one phone there is: asked for its name, not guessed. On GitHub
        # no picture was sent at all until this was seen (2027-01-01).
        serial = str(getattr(self._adb, "_serial", "") or "")
        try:
            return (serial or str(self._adb.run("get-serialno", check=False)).strip()).startswith("emulator-")
        except EnvError:
            return False

    def finish_picture(self) -> None:
        if self._link:
            self._link.finish_shot()

    def red_fields(self, observation: Observation) -> list[str]:
        """The fields the app marks in red now: what it refuses, where only the colour says so (android_look.py)."""
        return red_fields(self._adb.run_bytes("exec-out", "screencap", "-p", timeout=15), observation.elements)

    def app_log(self) -> str:
        """The device log since the journey started (main, system and crash buffers)."""
        log = self._adb.run("logcat", "-d", "-v", "threadtime", "-b", "main", "-b", "system", "-b", "crash",
                            timeout=60, check=False)
        lines = log.splitlines()
        return "\n".join(lines[-20000:])

    def versions(self) -> dict[str, str]:
        package_info = self._adb.shell(f"dumpsys package {self._package}", check=False)
        match = _VERSION.search(package_info)
        code = re.search(r"\bversionCode=(\d+)", package_info)
        return {
            **({"version_code": code.group(1)} if code else {}),
            "app": f"{self._package} {match.group(1) if match else 'unknown'}",
            "android": self._adb.shell("getprop ro.build.version.release", check=False).strip() or "unknown",
        }

    def close(self) -> None:
        link, self._link = self._link, None
        if link is not None:
            link.stop()
        self._words.close()
        if self._recorder is not None:
            recorder, self._recorder = self._recorder, None
            self.recordings = recorder.stop()
            self.recording_problems = list(recorder.problems)
