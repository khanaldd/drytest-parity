"""Turn a `uiautomator dump` XML document into an Observation.

Pure functions with no device access, so they can be unit-tested against saved
XML. The screen is read from the layout tree only; screenshots are not used.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import replace

from ..errors import EnvError
from ..models import Observation, UiElement

_BOUNDS = re.compile(r"^\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]$")
_IGNORED_PACKAGES = {"com.android.systemui"}
# Windows that are never part of the app's screen: the on-screen keyboard and overlays.
_IGNORED_WINDOW_TYPES = {"TYPE_INPUT_METHOD", "TYPE_ACCESSIBILITY_OVERLAY", "TYPE_MAGNIFICATION_OVERLAY"}
NAMELESS = "text field"  # a text field without a label, a hint or an id
# Paperless shows a document's text as one label. Cut at 100 characters, the letter's "no answer is needed" was hidden from
# the agent, which marked it for an answer (pap-a, 2026-12-21). These limits only stop a runaway text.
_MAX_NAME = 1200
_MAX_VALUE = 1200
_MAX_TEXT = 4000
_MAX_ELEMENTS = 250


def _flag(node: ET.Element, name: str) -> bool:
    return node.get(name, "false") == "true"


def _bounds(node: ET.Element) -> tuple[int, int, int, int] | None:
    match = _BOUNDS.match(node.get("bounds", ""))
    if not match:
        return None
    x1, y1, x2, y2 = (int(g) for g in match.groups())
    if x2 <= x1 or y2 <= y1:
        return None
    return x1, y1, x2, y2


def _cut_off_at_bottom(node: ET.Element, box: tuple[int, int, int, int],
                       screen: tuple[int, int, int, int] | None) -> bool:
    """A vertical scroll view that reaches the screen's bottom edge with content cut off there.

    Android reports such a view as not scrollable when it sits in a half-open bottom sheet (a warning
    whose buttons are below the edge): the sheet moves, not the view. A swipe up still reveals the
    rest, so the screen counts as scrollable. Seen with Grocy Android 3.3.0's compatibility warning.
    """
    cls = node.get("class", "")
    if screen is None or not cls.endswith("ScrollView") or cls.endswith("HorizontalScrollView"):
        return False
    if box[3] < screen[3]:
        return False
    for child in node.iter("node"):
        if child is node:
            continue
        inner = _bounds(child)
        if inner is not None and inner[3] >= box[3]:
            return True
    return False


def _clean(text: str | None) -> str:
    return " ".join((text or "").split())


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _is_text_field(node: ET.Element) -> bool:
    cls = node.get("class", "")
    return cls.endswith("EditText") or cls.endswith("AutoCompleteTextView")


def _is_read_only_field(node: ET.Element) -> bool:
    """A Flutter read-only field that opens a picker when tapped (Waterfly III's date, time and tags).

    Flutter reports it as a plain View that is focusable but not clickable, with its value as `text` or its label as
    `hint`. Flutter's static labels ('Add Transaction') carry their words in content-desc instead, and native and
    Compose texts are TextViews, so neither is taken for a field. Until 2026-12-06 such a field was shown only as
    visible text, and the agent could not set a transaction's date (waterfly-246).
    """
    return (node.get("class", "") == "android.view.View" and _flag(node, "focusable")
            and not _flag(node, "clickable") and _flag(node, "enabled")
            and bool(_clean(node.get("text")) or _clean(node.get("hint"))))


def _is_slider(node: ET.Element) -> bool:
    """A control whose value is the place of its knob. Android's own class, and the one Material, Compose and Flutter give
    to theirs. Android's is not clickable, so it was not listed at all; Material's was a "clickable" that could only be
    tapped in its middle: openHAB's 0-to-1 slider went to 0.4 and nowhere else, in both app runs (2026-12-23)."""
    return node.get("class", "").endswith("SeekBar")


def _is_actionable(node: ET.Element) -> bool:
    return (_is_text_field(node) or _flag(node, "clickable") or _flag(node, "checkable")
            or _flag(node, "long-clickable") or _is_read_only_field(node) or _is_slider(node))


def _is_adapter_list(node: ET.Element) -> bool:
    """A ListView or GridView handles taps on its rows, so the rows are not marked clickable."""
    return node.get("class", "").endswith(("ListView", "GridView"))


_BOXES = ("checkbox", "switch", "radio")


def _role(node: ET.Element) -> str:
    cls = node.get("class", "").rsplit(".", 1)[-1]
    if _is_text_field(node):
        return "textbox"
    if _is_slider(node):
        return "slider"
    if cls.endswith("Switch") or cls.endswith("SwitchCompat") or cls.endswith("ToggleButton"):
        return "switch"
    if cls.endswith("CheckBox") or cls == "CheckedTextView":
        return "checkbox"
    if cls.endswith("RadioButton"):
        return "radio"
    if cls.endswith("Spinner"):
        return "select"
    if cls.endswith("Button") or cls.endswith("ImageView") or cls.endswith("Chip"):
        return "button"
    if _flag(node, "checkable"):
        return "checkbox"
    return "clickable"


def _actions(node: ET.Element, role: str) -> tuple[str, ...]:
    if role == "slider":
        return ("select", "click") if _flag(node, "clickable") else ("select",)
    return ("type", "click") if role == "textbox" else ("click",)


def _own_label(node: ET.Element) -> str:
    return _clean(node.get("text")) or _clean(node.get("content-desc"))


def _descendant_labels(node: ET.Element) -> str:
    seen: list[str] = []
    for child in node.iter():
        if child is node:
            continue
        label = _own_label(child)
        if label and label not in seen:
            seen.append(label)
    return " ".join(seen)


def _resource_tail(node: ET.Element) -> str:
    resource = node.get("resource-id", "")
    return resource.rsplit("/", 1)[-1].replace("_", " ") if resource else ""


def _label_inside(node: ET.Element, value: str) -> str:
    """The label an app draws inside a field, as a text of its own under the field's node (Jetpack Compose).

    The highest text is taken: the label moves to the field's top edge when the field is used, and a placeholder, a unit
    or a remark stands beside or below it. Until 2026-12-22 these texts were dropped, and all text fields of Kitshn and
    Trackhop were called "text field": Trackhop's sign-in took 40 steps, with the password typed into "Username"."""
    found = []
    for order, child in enumerate(node.iter("node")):
        text = _clean(child.get("text"))
        if child is node or not text or text == value or _is_actionable(child):
            continue
        box = _bounds(child)
        found.append((box[1] if box else 1 << 30, order, text))
    return min(found)[2] if found else ""


def _name_and_value(node: ET.Element, role: str) -> tuple[str, str]:
    if role == "textbox":
        text = _clean(node.get("text"))
        hint = _clean(node.get("hint"))
        name = (_clean(node.get("content-desc")) or hint or _label_inside(node, text) or _resource_tail(node)
                or NAMELESS)
        if hint and text == hint:
            # An empty field reports its hint as text on some Android versions. Checked before the password flag:
            # an empty password field read as "•••" until 2026-12-07, so typing the password changed nothing on
            # the screen and the agent was told the step had no visible effect (qBitController's server form).
            value = ""
        elif _flag(node, "password"):
            value = "•••" if text else ""
        else:
            value = text
        return _cut(name, _MAX_NAME), _cut(value, _MAX_VALUE)
    if _is_read_only_field(node) and _clean(node.get("hint")):
        return _cut(_clean(node.get("hint")), _MAX_NAME), _cut(_clean(node.get("text")), _MAX_VALUE)
    name = _own_label(node) or _descendant_labels(node) or _resource_tail(node)
    # A control that only says what it is ("Dropdown menu") and shows what was chosen as a text inside: DHIS2's partner looked
    # the same before and after it was picked, and the agents picked it again and again (dhis2-58142, 2026-12-31).
    inner = _descendant_labels(node) if name and not _clean(node.get("text")) and _clean(node.get("content-desc")) else ""
    shown = inner if inner and len(inner) <= 60 and inner.casefold() not in name.casefold() else ""
    return _cut(name, _MAX_NAME), shown


def _line_beside(node: ET.Element, box: tuple[int, int, int, int], parents: dict[ET.Element, ET.Element]) -> str:
    """The words printed on the line of a switch or check box that has no name of its own; "" when none are its own.

    Compose apps draw the words as a text of their own, next to the box: all switches of Pinkt were 'checkbox ""'. The
    agent told them apart by the picture, but a switch at the screen's edge could not be found again after scrolling to
    it, and the bug's rule never saw "Mark as read on open" being turned on (pinkt-335, 2026-12-23).

    The words are looked for in the nearest part of the screen that has any beside the box, so a text of a screen behind
    it is not taken. A line that begins with a box has its words after the box, any other before it. Words that belong to
    another control, or stand beyond one, are not taken. A title with its explanation below gives the title."""
    x1, y1, x2, y2 = box
    line = {node}
    part = parents.get(node)
    while part is not None:
        line.add(part)
        texts: list[tuple[str, tuple[int, int, int, int]]] = []
        others: list[tuple[int, int, int, int]] = []
        first_box = x1

        def gather(n: ET.Element) -> None:
            nonlocal first_box
            b = _bounds(n)
            if n is node:
                return
            if n not in line and _is_actionable(n):
                if b:
                    others.append(b)
                    if _flag(n, "checkable") and b[1] < y2 and b[3] > y1:
                        first_box = min(first_box, b[0])
                return
            if n not in line and b and (text := _own_label(n)):
                texts.append((text, b))
            for child in n:
                gather(child)

        gather(part)

        def level(b: tuple[int, int, int, int]) -> bool:
            return y1 <= (b[1] + b[3]) / 2 <= y2 or b[1] <= (y1 + y2) / 2 <= b[3]

        def free(a: int, z: int) -> bool:
            return not any(level(c) and a <= (c[0] + c[2]) / 2 <= z for c in others)

        after = first_box <= min((b[0] for _, b in texts if level(b)), default=first_box)
        side = [(t, b) for t, b in texts if (b[0] >= x2 - 2 and free(x2, b[0]) if after else b[2] <= x1 + 2 and free(b[2], x1))]
        beside = [(t, b) for t, b in side if level(b)]
        if beside:
            left = min(b[0] for _, b in beside)
            column = sorted((b for _, b in side if abs(b[0] - left) <= 4), key=lambda b: b[1])
            top = next(b for b in column if level(b))
            for b in reversed(column):  # up from the explanation to its title
                if 0 <= top[1] - b[3] <= (b[3] - b[1]) / 2 and not any(c[1] <= (b[1] + b[3]) / 2 <= c[3] for c in others):
                    top = b
            words = " ".join(t for t, b in sorted(side, key=lambda item: item[1][0]) if top[1] <= (b[1] + b[3]) / 2 <= top[3])
            return words if sum(map(str.isalnum, words)) > 1 else ""
        part = parents.get(part)
    return ""


def _windows(root: ET.Element) -> tuple[list[ET.Element], tuple[int, int, int, int] | None]:
    """The node trees of an all-windows dump (`uiautomator dump --windows`), topmost first.

    A pop-up, such as a drop-down list, is a window of its own. A plain dump shows only
    the focused window, so the options of an open drop-down would be invisible. A window
    can be listed twice (also nested under its parent), so each id is read once.
    """
    seen: set[str] = set()
    windows: list[tuple[int, int, ET.Element]] = []
    union: list[int] | None = None
    for order, window in enumerate(root.iter("window")):
        box = _bounds(window)
        if box is not None:
            union = list(box) if union is None else [min(union[0], box[0]), min(union[1], box[1]),
                                                      max(union[2], box[2]), max(union[3], box[3])]
        key = window.get("id") or f"#{order}"
        if key in seen or window.get("type", "") in _IGNORED_WINDOW_TYPES:
            continue
        seen.add(key)
        hierarchy = window.find("hierarchy")
        if hierarchy is None:
            continue
        try:
            layer = int(window.get("layer", "0"))
        except ValueError:
            layer = 0
        windows.append((layer, order, hierarchy))
    windows.sort(key=lambda item: (-item[0], item[1]))
    return [hierarchy for _, _, hierarchy in windows], (tuple(union) if union else None)  # type: ignore[return-value]


def _where(box: tuple[int, int, int, int], screen: tuple[int, int, int, int] | None) -> str:
    """Where an element sits on the screen, in words and percent, e.g. 'bottom right, 89% across, 89% down'."""
    if screen is None:
        return "no label"
    width = max(1, screen[2] - screen[0])
    height = max(1, screen[3] - screen[1])
    across = ((box[0] + box[2]) / 2 - screen[0]) / width
    down = ((box[1] + box[3]) / 2 - screen[1]) / height
    column = "left" if across < 1 / 3 else ("right" if across > 2 / 3 else "centre")
    row = "top" if down < 1 / 3 else ("bottom" if down > 2 / 3 else "middle")
    place = "centre" if (row, column) == ("middle", "centre") else f"{row} {column}"
    wide = round(100 * (box[2] - box[0]) / width)
    return (f"no label; {place}, {round(100 * across)}% across, {round(100 * down)}% down, "
            f"{wide}% of the screen wide")


def _place(box: tuple[int, int, int, int], screen: tuple[int, int, int, int] | None) -> str:
    return _where(box, screen).replace("no label; ", "").replace("no label", "")


_FAB = re.compile(r"(^| )(fab|floating action button)( |$)")


def _is_main_button(node: ET.Element) -> bool:
    """A floating action button, by the word Android and its apps use for it in the control's own id.

    It does the screen's main action, but its label can say something else: Grocy's is "Scan" on every screen, also
    where it makes a product or books a purchase, and both app runs lost some 20 steps looking for the button
    (grocy-758, 2026-12-22)."""
    words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", _resource_tail(node)).casefold()
    return not _clean(node.get("text")) and bool(_FAB.search(words))


def _text_beside(box: tuple[int, int, int, int], texts: list[tuple[str, tuple[int, int, int, int]]],
                 controls: list[tuple[int, int, int, int]], screen: tuple[int, int, int, int] | None) -> str:
    """The words printed left of a field and above it, for a field that carries no name of its own.

    Only what stands there is said, not that it is the field's label. A text belongs to the field only if no other
    control stands between the two."""
    if screen is None:
        return ""
    x1, y1, x2, y2 = box
    others = [c for c in controls if c != box]
    left = [(t, b) for t, b in texts if y1 <= (b[1] + b[3]) / 2 <= y2 and b[2] <= x1 + 2
            and not any(b[2] <= (c[0] + c[2]) / 2 <= x1 and c[1] < y2 and c[3] > y1 for c in others)]
    beside = max(left, key=lambda item: item[1][2], default=None)
    top = min(y1, beside[1][1]) if beside else y1
    reach = (screen[3] - screen[1]) * 0.06
    above = [(t, b) for t, b in texts if (beside is None or b != beside[1]) and b[3] <= top + reach / 4 and top - b[3] <= reach
             and b[1] < y1 and b[0] < x2 and (b[2] > x1 or beside)
             and not any(b[3] <= (c[1] + c[3]) / 2 <= y1 and c[0] < x2 and c[2] > x1 for c in others)]
    over = max(above, key=lambda item: (item[1][3], item[1][0]), default=None)
    parts = [f'above it: "{_cut(over[0], 60)}"'] if over else []
    if beside:
        parts.append(f'left of it: "{_cut(beside[0], 60)}"')
    return "; ".join(parts)


def _on_the_line_of(element: UiElement, elements: list[UiElement], texts: list[tuple[str, tuple[int, int, int, int]]]) -> str:
    """The words nearest to a small control without a name on its own line: the icon beside "Add to meal plan" picks its day,
    the one beside a project's name opens its members (kitchenowl-759, moneybuster-75, 2026-12-31)."""
    x1, y1, x2, y2 = element.bounds  # type: ignore[misc]
    middle = (y1 + y2) / 2
    near = []
    for words, box in [*texts, *((e.name, e.bounds) for e in elements if e.name and e.bounds and e.id != element.id)]:
        if box[1] <= middle <= box[3] and box[3] - box[1] <= 3 * (y2 - y1) and (box[2] <= x1 + 2 or box[0] >= x2 - 2):
            near.append((min(abs(x1 - box[2]), abs(box[0] - x2)), words))
    return min(near)[1] if near else ""


def _told_apart(elements: list[UiElement], main: set[int], texts: list[tuple[str, tuple[int, int, int, int]]],
                screen: tuple[int, int, int, int] | None) -> list[UiElement]:
    """The elements, with a remark for each one whose name does not say which one it is.

    A field without a name gets the text beside it: Cookbook's recipe form was eleven times "text field"
    (nccookbook-118, 2026-12-22). Controls with the same name get their place. The remark is only shown: the names,
    and so what counts as a change of the screen, stay as they were."""
    same = Counter((e.role, e.name) for e in elements if e.role in ("button", "clickable", "textbox", "slider"))
    controls = [e.bounds for e in elements if e.bounds]
    told = []
    for e in elements:
        remark = ""
        if e.bounds and e.name:
            twin = same[(e.role, e.name)] > 1
            if e.role == "textbox" and (twin or e.name == NAMELESS):
                remark = _text_beside(e.bounds, texts, controls, screen)
            if not remark and twin:
                remark = _place(e.bounds, screen)
        if e.bounds and not e.name and e.role in ("button", "clickable", "checkbox", "switch", "radio"):
            line = _on_the_line_of(e, elements, texts)
            if line:
                remark = f'{e.where or "no label"}; on the line of "{_cut(line, 50)}"'
        if e.bounds and e.id in main:
            remark = "; ".join(x for x in ("" if e.name else "no label", "this screen's main button", _place(e.bounds, screen)) if x)
        told.append(replace(e, where=remark) if remark else e)
    return told


def _hidden_controls(tree: ET.Element, screen: tuple[int, int, int, int] | None) -> set[ET.Element]:
    """Controls that lie completely behind a bar or a button the app draws over them.

    Android lists such a control as if it could be used, but the tap goes to what is drawn on top: the "See all" of
    Tempo's playlists lay behind the bottom bar, and tapping it opened the bar's Download (sub-b, 2026-12-21).

    What is drawn later is known only where Android gives the two branches a different drawing-order. Flutter and
    Compose give 0 to every node: nothing is hidden there. A cover is a control, or a bar: a strip over the whole
    width, at most a fifth of the screen high, that holds at least two controls,
    or one at the bottom edge (Grocy's bar with only the menu hid "Master data": 7 taps in vain, grocy-596, 2026-12-31).
    """
    if screen is None:
        return set()
    width, height = screen[2] - screen[0], screen[3] - screen[1]
    hidden: set[ET.Element] = set()

    def inside(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
        return b[0] <= a[0] and b[1] <= a[1] and a[2] <= b[2] and a[3] <= b[3]

    def visit(node: ET.Element) -> tuple[list, list]:
        """The controls and the covers of this branch, each with its rectangle."""
        branches = []
        for child in node:
            order = child.get("drawing-order", "")
            branches.append((int(order) if order.isdigit() else 0, *visit(child)))
        for order, controls, _ in branches:
            over = [box for other, _, covers in branches if other > order for box in covers]
            hidden.update(n for n, box in controls if any(inside(box, b) for b in over))
        controls = [c for _, found, _ in branches for c in found]
        covers = [box for _, _, found in branches for box in found]
        box = _bounds(node) if node.tag == "node" else None
        if box is not None and node.get("package", "") not in _IGNORED_PACKAGES:
            bar = (box[2] - box[0] >= 0.95 * width and box[3] - box[1] <= height / 5
                   and len(controls) >= (1 if box[3] >= screen[3] - height * 0.07 else 2))
            if _is_actionable(node):
                controls = [*controls, (node, box)]
                # A long-press or a disabled control does not take a tap for sure.
                if _flag(node, "clickable") and _flag(node, "enabled"):
                    covers = [*covers, box]
            elif bar:
                covers = [*covers, box]
        return controls, covers

    visit(tree)
    # The field being typed into stays listed: it takes the text without a tap.
    return {n for n in hidden if not _flag(n, "focused")}


def _dial(outer: ET.Element) -> list[tuple[str, tuple[int, int, int, int]]]:
    """The numbers of a clock face: children of one view that are short numbers in one circle, or two (24 hours).

    Material's time picker takes the tap on the face itself and lists its numbers as plain texts, so no run could choose an hour on
    the clock: Squeezer's alarm was typed in every time, the one way that works (squeezer-694, 2027-01-02)."""
    found = [(_clean(child.get("text")), box) for child in outer
             if not _is_actionable(child) and (box := _bounds(child)) is not None and re.fullmatch(r"\d{1,2}", _clean(child.get("text")))]
    if len(found) not in (12, 24) or len({text for text, _ in found}) != len(found):
        return []
    middles = [((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for _, b in found]
    xs, ys = [x for x, _ in middles], [y for _, y in middles]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    far = sorted(math.hypot(x - cx, y - cy) for x, y in middles)
    rings = [far[n:n + 12] for n in range(0, len(far), 12)]
    return found if all(ring[0] > 0 and ring[-1] <= ring[0] * 1.15 for ring in rings) else []


def parse_hierarchy(xml_text: str, app_package: str, location: str = "") -> Observation:
    """Build the Observation for one dumped screen (a plain dump or an all-windows dump)."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise EnvError(f"the UI dump is not valid XML: {exc}") from exc
    screen: tuple[int, int, int, int] | None = None
    if root.tag == "displays":
        trees, screen = _windows(root)
    elif root.tag == "hierarchy":
        trees = [root]
        for node in root.iter("node"):
            screen = _bounds(node)
            if screen is not None:
                break
    else:
        raise EnvError(f"unexpected UI dump root element <{root.tag}>")

    elements: list[UiElement] = []
    texts: list[str] = []
    packages: list[str] = []
    can_scroll = False

    def on_screen(box: tuple[int, int, int, int]) -> bool:
        if screen is None:
            return True
        cx, cy = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
        return screen[0] <= cx <= screen[2] and screen[1] <= cy <= screen[3]

    groups = []
    printed: list[tuple[str, tuple[int, int, int, int]]] = []  # plain texts with their place, for _text_beside
    main: set[int] = set()  # ids of floating action buttons
    behind: list[str] = []  # names of hidden controls: still visible evidence for the checks, as before
    hidden: set[ET.Element] = set()
    parents: dict[ET.Element, ET.Element] = {}

    def walk(node: ET.Element, inside_actionable: bool, list_row: bool = False) -> None:
        nonlocal can_scroll
        package = node.get("package", "")
        if package in _IGNORED_PACKAGES or node in knobs:
            return
        box = _bounds(node)
        actionable = False
        if box is not None and on_screen(box):
            if package and package not in packages:
                packages.append(package)
            if _flag(node, "scrollable") or _cut_off_at_bottom(node, box, screen):
                can_scroll = True
            if 1 < len(node) <= 8 and not _is_adapter_list(node):
                labels = [_own_label(c) for c in node if _bounds(c) and on_screen(_bounds(c))]
                labels = [s for s in labels if s]
                if len(labels) > 1:
                    groups.append(" ".join(labels))
            if (node.get("class", "").endswith("RatingBar") and _flag(node, "enabled") and not inside_actionable
                    and len(elements) < _MAX_ELEMENTS):
                # A RatingBar is focusable, not clickable, and has no label: it was left out, and no arm could rate a
                # song in Tempo's Rate dialog (Navidrome sub-b, 2026-12-20). A tap on a star sets that many stars.
                # The dump does not give the number of stars. Android's default is 5, and its stars are higher than
                # wide: Tempo's five are 126x150 each, and width over height gave 4, so "star 4" saved a 5 (live,
                # 2026-12-21). It is taken as 5 whenever five stars of a usual shape fill the bar.
                x1, y1, x2, y2 = box
                ratio = (x2 - x1) / max(1, y2 - y1)
                count = 5 if 3.5 <= ratio <= 6 else max(1, min(10, round(ratio)))
                shown = _clean(node.get("text"))
                for k in range(1, count + 1):
                    star = (x1 + (k - 1) * (x2 - x1) // count, y1, x1 + k * (x2 - x1) // count, y2)
                    elements.append(UiElement(
                        id=len(elements), role="button", name=f"Rating star {k} of {count}",
                        value=shown if k == 1 else "", enabled=True, checked=None, actions=("click",), bounds=star,
                        where="", region=_where(star, screen).split(",")[0].replace("no label; ", ""),
                        selected=False, focused=_flag(node, "focused"), autocomplete=False))
                return
            if node in hidden:
                behind.append(_name_and_value(node, _role(node))[0])
                for child in node:
                    walk(child, True, False)
                return
            row = list_row and not _is_actionable(node) and not inside_actionable
            if (_is_actionable(node) or row) and len(elements) < _MAX_ELEMENTS:
                actionable = True
                role = "option" if row else _role(node)
                name, value = _name_and_value(node, role)
                # Findroid's "Offline Mode" was the switch "switchWidget", its name in the code (findroid-406, 2027-01-01).
                coded = role in _BOXES and bool(name) and not _own_label(node) and not _descendant_labels(node)
                if (not name or coded) and role in _BOXES:
                    words = _cut(_line_beside(node, box, parents), _MAX_NAME) or name
                    if not any(e.name == words and e.role in _BOXES and e.bounds != box for e in elements):
                        name = words  # a second one with the same words keeps its place as its only mark
                # Two nodes with the same role, label and rectangle are one control to the user and to a tap (a
                # Flutter list mid-animation dumped Waterfly's Green Grocer row twice; the agent deleted the "copy"
                # and re-entered the purchase, 2026-12-20). Rows in different places stay separate records.
                if any(e.role == role and e.name == name and e.value == value and e.bounds == box for e in elements):
                    for child in node:
                        walk(child, True, False)
                    return
                if role == "button" and _is_main_button(node):
                    main.add(len(elements))
                elements.append(
                    UiElement(
                        id=len(elements),
                        role=role,
                        name=name,
                        value=value,
                        enabled=_flag(node, "enabled"),
                        checked=_flag(node, "checked") if _flag(node, "checkable") else None,
                        actions=_actions(node, role),
                        bounds=box,
                        where="" if name else _where(box, screen),
                        region=_where(box, screen).split(",")[0].replace("no label; ", "") if name else "",
                        selected=_flag(node, "selected"),
                        focused=_flag(node, "focused"),
                        autocomplete=node.get("class", "").endswith("AutoCompleteTextView"),
                        several=node.get("class", "").endswith("MultiAutoCompleteTextView"),
                        hold=role == "clickable" and bool(name) and _flag(node, "long-clickable"),
                    )
                )
            elif not inside_actionable:
                label = _own_label(node)
                if label:
                    printed.append((label, box))
                if label and label not in texts:
                    texts.append(label)
        rows = _is_adapter_list(node) and _flag(node, "enabled")
        if actionable and screen is not None and box is not None and (box[3] - box[1]) > (screen[3] - screen[1]) / 2:
            actionable = False  # the page itself, not a control of it: its texts are still shown (wger-1149, 2026-12-31)
        for child in node:
            walk(child, inside_actionable or actionable, rows)

    for tree in trees:
        parents = {child: outer for outer in tree.iter() for child in outer}
        hidden = _hidden_controls(tree, screen)
        # Material lists a slider's knob as a second slider inside the first; the name of the first already has its words.
        knobs = {inner for outer in tree.iter("node") if _is_slider(outer) for inner in outer.iter("node") if inner is not outer}
        for top in tree:
            if top.tag == "node":
                walk(top, False)
        for outer in tree.iter("node"):
            for number, box in _dial(outer):
                if outer not in hidden and on_screen(box) and len(elements) < _MAX_ELEMENTS:
                    elements.append(UiElement(id=len(elements), role="button", name=f"{number} on the clock face", bounds=box))

    foreign = [p for p in packages if p != app_package]
    title = app_package if not foreign else "also on screen: " + ", ".join(foreign)
    return Observation(
        platform="android",
        location=location,
        title=title,
        elements=tuple(_told_apart(elements, main, printed, screen)),
        text=_cut(" | ".join(texts), _MAX_TEXT),
        groups=tuple(dict.fromkeys(groups + [el.name for el in elements if el.name]
                                   + [name for name in behind if name])),
        can_scroll=can_scroll,
    )


def with_text_parts(observation: Observation, lines: str) -> Observation:
    """The screen with the parts of its texts that can be tapped on their own, as the helper on the device lists them.

    A text can take no tap as a whole and still hold parts that do. Nextcloud Deck draws the boxes of a card's description
    ("- [ ] Buy milk") that way: the layout has one text and no control, so no app run could tick a box (Deck #1720,
    2026-12-23). A part that is a control of the layout too is not listed twice."""
    elements = list(observation.elements)
    for line in lines.split("\n"):
        place, _, words = line.partition("\t")
        box, name = _bounds(ET.Element("node", bounds=place)), _cut(_clean(words), _MAX_NAME)
        if box is None or not name or len(elements) >= _MAX_ELEMENTS:
            continue
        x, y = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
        if not any(e.name == name and e.bounds is not None and e.bounds[0] <= x <= e.bounds[2] and e.bounds[1] <= y <= e.bounds[3]
                   for e in elements):
            elements.append(UiElement(id=len(elements), role="clickable", name=name, bounds=box, in_text=True))
    return observation if len(elements) == len(observation.elements) else replace(observation, elements=tuple(elements))


_MOST_BEYOND = 40  # controls out of view that are listed
_MOST_TEXT_BEYOND = 400
_FLAGS = {"c": "clickable", "l": "long-clickable", "k": "checkable", "x": "checked", "e": "enabled", "p": "password",
          "s": "selected", "f": "focusable"}


def with_beyond(observation: Observation, lines: str) -> Observation:
    """The screen with what its scrolling areas hold out of view, as the helper on the device lists it.

    A website's agent is given the whole page, and the browser scrolls to what it clicks. The phone's agent was given
    the visible part only, so it had to swipe through every form and list to learn what is not there: GitNex's
    Milestones is a button at the far end of a bar that shows only its first ones, and the app runs without memory
    opened it 13 to 22 steps after they had begun to look for it;
    Grocy's settings and Trackhop's options were scrolled to their end and once more (2026-12-22). A list that makes
    its rows only when they come into view has none to report; it says whether it can go further."""
    elements = list(observation.elements)
    texts: list[str] = []
    areas: list[tuple[int, str, str]] = []
    number = -1
    listed: set[tuple[str, str, str]] = set()
    for line in lines.split("\n"):
        part = line.split("\t")
        if part[0] == "A" and len(part) >= 4:
            box = _bounds(ET.Element("node", bounds=part[1]))
            if box is not None:
                areas.append(((box[2] - box[0]) * (box[3] - box[1]), part[2], part[3]))
        if part[0] != "N":
            continue
        number += 1
        if len(part) != 9:
            continue
        _, way, cls, flags, text, desc, hint, resource, inner = part
        if way not in ("down", "up", "right", "left"):
            continue
        node = ET.Element("node", {"class": cls, "text": text, "content-desc": desc, "hint": hint, "resource-id": resource,
                                   **{name: "true" for letter, name in _FLAGS.items() if letter in flags}})
        if inner:
            ET.SubElement(node, "node", text=inner)
        if not (_is_actionable(node) or "t" in flags):
            if (label := _own_label(node)) and label not in texts:
                texts.append(label)
            continue
        role = _role(node)
        name, value = _name_and_value(node, role)
        if not name or (name == NAMELESS and not value) or (role, name, way) in listed or len(listed) >= _MOST_BEYOND:
            continue  # nothing the agent could choose it by
        listed.add((role, name, way))
        elements.append(UiElement(
            id=len(elements), role=role, name=name, value=value, enabled="e" in flags,
            checked="x" in flags if "k" in flags else None, actions=_actions(node, role),
            selected="s" in flags, beyond=way, place=(number, text or desc or inner)))
    scroll = observation.scroll
    if not scroll and (upright := [a for a in areas if not re.search(r"Horizontal|ViewPager", a[2])]):
        # The largest area that goes up and down. One that names neither way is left out: not every app reports them.
        scroll = {"f": "there is more below", "b": "the app says that there is nothing more below (a reader or a feed can still go on)",
                  "fb": "there is more above and below"}.get(max(upright)[1], "")
    if len(elements) == len(observation.elements) and not texts and scroll == observation.scroll:
        return observation
    return replace(observation, elements=tuple(elements), text_beyond=_cut(" | ".join(texts), _MOST_TEXT_BEYOND),
                   scroll=scroll)
