"""What only the picture of a screen shows, and the text the agent reads does not.

An app can mark what it refuses by colour alone: MoneyBuster paints a required field that is empty in red, Grocy turns the
label of a refused choice red. The agent reads the screen as text, so it saw that saving "had no visible effect" and
tried again, for up to 25 steps, with memory and without (moneybuster-75, grocy-778, 2026-12-22).
"""
from __future__ import annotations

import io
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable, Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..models import Observation, UiElement

_ROLES = ("textbox", "select", "clickable", "checkbox", "switch", "radio")  # buttons can be red by design (delete, stop)
_SHARE = 0.004  # a red label is about one part in a hundred of its row, a red edge a little less
_MOST = 4  # more red fields than this are the app's own colours


def red_fields(png: bytes, elements: Iterable[UiElement]) -> list[str]:
    """The names of the fields that are painted, framed or labelled in red, top to bottom. [] when it cannot be told."""
    from PIL import Image

    fields = [e for e in elements if e.bounds and e.role in _ROLES and (e.name or e.where)]
    try:
        picture = Image.open(io.BytesIO(png)).convert("HSV")
    except (OSError, ValueError):
        return []
    width, height = picture.size
    found = []
    for e in fields:
        x1, y1, x2, y2 = e.bounds  # type: ignore[misc]
        box = max(0, x1), max(0, y1), min(width, x2), min(height, y2)
        if box[2] - box[0] < 20 or box[3] - box[1] < 20 or (box[3] - box[1]) > height / 4:
            continue  # a sliver, or a card with pictures in it
        pixels = picture.crop(box).tobytes()
        total = len(pixels) // 3
        red = sum(1 for hue, colour, light in zip(pixels[::3], pixels[1::3], pixels[2::3])
                  if (hue <= 8 or hue >= 238) and colour >= 75 and light >= 120)
        if red / total >= _SHARE:
            found.append((y1, e.name or e.where))
    names = list(dict.fromkeys(name for _, name in sorted(found)))
    return names if len(names) <= _MOST and len(found) < max(2, len(fields)) else []


_WIDE = 0.15  # of the screen: a narrower control without a label is an icon, and has no words to read
READER = Path(__file__).with_name("read_words.ps1")
READER_ELSEWHERE = Path(__file__).with_name("read_words.py")  # the same questions and answers, with Tesseract
Line = tuple[str, tuple[int, int, int, int]]


def with_spots(observation: Observation, size: tuple[int, int]) -> Observation:
    """The screen with places to tap where the app lists nothing: a reader's or player's page.

    Komelia's reader lists no control until its page is tapped. The agent could only click listed controls, so whether it
    ever saw the reader's settings hung on one tap that was meant for a short notice and went through it to the page in 7
    of 8 runs; in the eighth the notice was still there, and the run spent 50 steps on keys (komelia-109, 2026-12-22)."""
    if observation.elements and (observation.text or len(observation.elements) > 3):
        return observation
    width, height = size
    if any(e.bounds and e.bounds[0] < width * 0.75 and e.bounds[2] > width * 0.25
           and e.bounds[1] < height * 0.65 and e.bounds[3] > height * 0.35 for e in observation.elements):
        return observation
    first = max((e.id for e in observation.elements), default=-1) + 1
    top, bottom = int(height * 0.45), int(height * 0.55)
    places = (("the middle of the page", 0.4, 0.6), ("the left side of the page", 0.03, 0.13),
              ("the right side of the page", 0.87, 0.97))
    return replace(observation, spots=tuple(
        UiElement(first + n, "place", name, bounds=(int(width * left), top, int(width * right), bottom))
        for n, (name, left, right) in enumerate(places)))


_STRIPS = 48
_LINE_GAP = 8  # empty pixel rows between two lines of text


def drawn_point(png: bytes, element: UiElement, x: int, y: int) -> tuple[int, int]:
    """The place to tap on a wide control without a name that is blank where the tap would land: the middle of the first
    thing drawn on it. (x, y) as it was when something is drawn there, or when it cannot be told.

    Immich lists a row of its timeline as one control without a name, as wide as the screen. With one photo in the row the
    photo is at the left, a tap in the middle hits the empty rest, and the photo could not be opened (immich-26280,
    2026-12-24)."""
    from PIL import Image, ImageChops

    if element.name or not element.bounds or element.role not in ("clickable", "button"):
        return x, y
    try:
        picture = Image.open(io.BytesIO(png)).convert("RGB")
    except (OSError, ValueError):
        return x, y
    left, top, right, bottom = element.bounds
    left, top, right, bottom = max(0, left), max(0, top), min(picture.width, right), min(picture.height, bottom)
    if right - left < picture.width * 0.6 or bottom - top < 40 or not (left <= x < right and top <= y < bottom):
        return x, y
    edge = (bottom - top) // 8  # a line between two rows is nothing drawn on this one
    row = picture.crop((left, top + edge, right, bottom - edge))
    paper = Image.new("RGB", row.size, picture.getpixel((x, y)))
    difference = ImageChops.difference(row, paper)
    drawn = []  # for each of 48 upright strips of the row: whether it holds anything but the colour under the tap
    for n in range(_STRIPS):
        strip = difference.crop((row.width * n // _STRIPS, 0, row.width * (n + 1) // _STRIPS, row.height))
        drawn.append(max(most for _, most in strip.getextrema()) > 24)
    here = min(_STRIPS - 1, (x - left) * _STRIPS // (right - left))
    if any(drawn[max(0, here - 1):]) or not any(drawn):
        return x, y  # only a row that is empty from there to its right end: a plain picture is one colour as well
    first = last = drawn.index(True)
    while last + 1 < _STRIPS and drawn[last + 1]:
        last += 1
    if last - first < 2:
        return x, y  # a thin mark, not a picture
    return left + (right - left) * (first + last + 1) // (2 * _STRIPS), y


def drawn_lines(png: bytes, bounds: tuple[int, int, int, int]) -> list[tuple[int, int]]:
    """A point at the start of each line drawn inside `bounds`, top to bottom. [] when it cannot be told.

    The ground is the colour that covers most of the area. A line is what is drawn between two empty stretches."""
    from PIL import Image, ImageChops

    try:
        picture = Image.open(io.BytesIO(png)).convert("RGB")
    except (OSError, ValueError):
        return []
    left, top = max(0, bounds[0]), max(0, bounds[1])
    area = picture.crop((left, top, min(picture.width, bounds[2]), min(picture.height, bounds[3])))
    if area.width < 40 or area.height < 40:
        return []
    ground = max(area.resize((area.width // 4, area.height // 4), Image.Resampling.NEAREST).getcolors(1 << 24))[1]
    apart = ImageChops.difference(area, Image.new("RGB", area.size, ground)).convert("L").point(lambda v: 255 if v > 40 else 0)
    points: list[tuple[int, int]] = []
    start, empty = None, 0
    for y in range(area.height + _LINE_GAP):
        box = apart.crop((0, y, area.width, y + 1)).getbbox() if y < area.height else None
        if box:
            start, empty = y if start is None else start, 0
        elif start is not None:
            empty += 1
            if empty >= _LINE_GAP:
                end = y - empty + 1
                if 12 <= end - start <= 200:
                    first = apart.crop((0, start, area.width, end)).getbbox()[0]
                    points.append((left + min(area.width - 1, first + 40), top + (start + end) // 2))
                start, empty = None, 0
    return points


def wordless(observation: Observation, screen: tuple[int, int]) -> list[UiElement]:
    """The controls that have no label in the screen's text and are large enough to show words in the picture."""
    width, height = screen
    return [e for e in observation.elements if not e.name and e.bounds
            and e.bounds[2] - e.bounds[0] >= width * _WIDE and 20 <= e.bounds[3] - e.bounds[1] <= height / 4]


def with_words(observation: Observation, controls: Iterable[UiElement], lines: Iterable[Line]) -> Observation:
    """The screen with the words that are drawn on controls without a label, as a remark on each.

    A Compose or Flutter app can draw a field without telling Android its label. The fields of Kitshn's meal plan entry
    were "clickable, no label"; the agent opened them to learn what they are, and confirming the date picker emptied the
    start date that had been filled in. Three of four app runs then saved a form that was refused and spent 5 to 9 steps
    on the fault (kitshn-451, 2026-12-22). The names stay empty: what counts as the same control, or as a change of the
    screen, is as it was."""
    lines = list(lines)
    found = {}
    for e in controls:
        x1, y1, x2, y2 = e.bounds  # type: ignore[misc]
        inside = [text for text, (a, b, c, d) in lines if a >= x1 - 10 and c <= x2 + 10 and y1 <= (b + d) / 2 <= y2
                  and sum(map(str.isalnum, text)) > 1]  # an icon can be read as one letter
        if inside:
            found[e.id] = " / ".join(inside)[:80]
    if not found:
        return observation
    return replace(observation, elements=tuple(
        replace(e, where=f'{e.where or "no label"}; the picture shows on it: "{found[e.id]}"') if e.id in found else e
        for e in observation.elements))


class ScreenWords:
    """The words in a picture, read by the text recognition that is part of Windows, elsewhere by Tesseract when it is installed.

    One program stays open for the run (it takes a second to start, then about 70 ms for a picture). Anything that goes
    wrong ends its use for the rest of the run: the agent then sees what it saw before."""

    def __init__(self, start: Callable[..., Any] = subprocess.Popen) -> None:
        self._start = start
        self._process: Any = None
        self._answers: queue.Queue[str] = queue.Queue()
        self.works = (os.name == "nt" or bool(shutil.which("tesseract"))) and os.environ.get("PARITY_SCREEN_WORDS", "1") != "0"
        self.pictures = 0

    def _open(self) -> None:
        reader = (["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(READER)]
                  if os.name == "nt" else [sys.executable, "-I", str(READER_ELSEWHERE)])
        self._process = self._start(reader, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace")
        threading.Thread(target=self._listen, args=(self._process.stdout,), daemon=True).start()
        if not self._answers.get(timeout=20).startswith("ready"):
            raise OSError("no text recognition")

    def _listen(self, stream: Any) -> None:
        try:
            for line in stream:
                self._answers.put(line.strip())
        except (OSError, ValueError):
            pass
        self._answers.put("")

    def read(self, picture: Path) -> list[Line]:
        if not self.works:
            return []
        try:
            if self._process is None:
                self._open()
            self._process.stdin.write(str(picture) + "\n")
            self._process.stdin.flush()
            answer = json.loads(self._answers.get(timeout=8))
            self.pictures += 1
            return [(str(text), (int(a), int(b), int(c), int(d))) for text, a, b, c, d in answer.get("lines") or []]
        except (OSError, ValueError, TypeError, AttributeError, queue.Empty):
            self.close()
            self.works = False
            return []

    def close(self) -> None:
        process, self._process = self._process, None
        if process is not None:
            try:
                process.stdin.close()
                process.wait(timeout=3)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                process.kill()
