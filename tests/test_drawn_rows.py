"""A row that is one control without a name: the tap goes to what is drawn on it (android_look.drawn_point)."""
import io

from PIL import Image, ImageDraw

from parity.drivers.android_look import drawn_lines, drawn_point
from parity.models import UiElement
from test_android import hierarchy, node
from test_android_agent import FakeLink, linked

ROW = (0, 551, 1080, 817)


def picture(*boxes, paper=(250, 248, 255)):
    image = Image.new("RGB", (1080, 2400), paper)
    for box in boxes:
        ImageDraw.Draw(image).rectangle(box, fill=(200, 90, 70))
    data = io.BytesIO()
    image.save(data, "PNG")
    return data.getvalue()


def row(name="", bounds=ROW, role="clickable"):
    return UiElement(3, role, name, bounds=bounds)


def test_a_tap_on_the_empty_rest_of_a_row_goes_to_its_only_photo():
    # Immich's timeline with one photo (immich-26280, 2026-12-24): the photo is 266 wide, the control 1080.
    x, y = drawn_point(picture((0, 551, 266, 817)), row(), 540, 684)
    assert 60 <= x <= 200 and y == 684


def test_the_first_of_several_photos_is_taken():
    x, _ = drawn_point(picture((0, 551, 200, 817), (240, 551, 440, 817)), row(), 700, 684)
    assert x <= 200


def test_a_row_that_shows_something_where_the_tap_lands_is_tapped_there():
    assert drawn_point(picture((400, 551, 700, 817)), row(), 540, 684) == (540, 684)
    assert drawn_point(picture((0, 551, 1080, 817)), row(), 540, 684) == (540, 684)  # one photo as wide as the screen


def test_nothing_changes_for_an_empty_row_a_named_one_a_narrow_one_or_a_broken_picture():
    photo = picture((0, 551, 266, 817))
    assert drawn_point(picture(), row(), 540, 684) == (540, 684)
    assert drawn_point(picture((0, 551, 1080, 553)), row(), 540, 684) == (540, 684)  # a line between two rows
    assert drawn_point(picture((0, 551, 12, 817)), row(), 540, 684) == (540, 684)  # a mark at the edge is no picture
    assert drawn_point(photo, row("March 14"), 540, 684) == (540, 684)
    assert drawn_point(photo, row(role="textbox"), 540, 684) == (540, 684)
    assert drawn_point(photo, row(bounds=(0, 551, 500, 817)), 400, 684) == (400, 684)
    assert drawn_point(b"no picture", row(), 540, 684) == (540, 684)


# ----- a text field as tall as a sheet: which of its lines is the input (drawn_lines, AndroidDriver._tap_the_lines) -----

SHEET = (0, 1762, 1080, 2400)
LINES = ((44, 1850, 560, 1880), (44, 1948, 320, 1972), (44, 2050, 160, 2070), (150, 2170, 470, 2230))  # date, input, title, file


class Sheet(FakeLink):
    """Immich's details of a photo: one text field for the whole sheet; only its second line takes the focus."""

    def __init__(self, line=LINES[1], cover="", **more):
        super().__init__(**more)
        self.line, self.cover = line, cover

    def xml(self):
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
            "android.widget.EditText", "[0,1762][1080,2400]", text=self.value, hint="Thu, Mar 12&#10;Add description...&#10;pier.jpg",
            focusable=True, focused=self.focused) + self.cover))

    def tap(self, x, y):
        self.sent.append(("tap", x, y))
        self.focused = self.line is not None and self.line[1] - 10 <= y <= self.line[3] + 10


def typed_into(link, png):
    driver, _ = linked(link)
    driver._adb.run_bytes = lambda *args, **more: png
    field = next(e for e in driver.observe().elements if e.role == "textbox")
    return driver._type_direct(field, "Alpha harbour at dawn"), [s[2] for s in link.sent if s[0] == "tap"]


def test_the_lines_of_a_sheet_are_found_at_their_start():
    points = drawn_lines(picture(*LINES), SHEET)
    assert [round(y, -1) for _, y in points] == [1860, 1960, 2060, 2200] and all(44 <= x <= 200 for x, _ in points)


def test_no_line_is_found_in_an_empty_field_a_photo_or_a_broken_picture():
    assert drawn_lines(picture(), SHEET) == [] and drawn_lines(b"no picture", SHEET) == []
    assert drawn_lines(picture((0, 1800, 700, 2300)), SHEET) == []  # one thing 500 high is a picture, not a line


def test_the_text_goes_into_the_line_of_the_sheet_that_takes_the_focus():
    link = Sheet()
    done, taps = typed_into(link, picture(*LINES))
    assert done and link.value == "Alpha harbour at dawn"
    assert 1940 <= taps[-1] <= 1980 and not [y for y in taps if 2050 <= y <= 2070]  # and no line after it was touched


def test_a_sheet_without_an_input_line_gets_no_text_and_a_line_of_another_control_no_tap():
    link = Sheet(line=None)
    assert typed_into(link, picture(*LINES))[0] is False and not [s for s in link.sent if s[0] == "set"]
    button = node("android.widget.Button", "[0,2020][1080,2100]", text="DETAILS", clickable=True)
    _, taps = typed_into(Sheet(line=None, cover=button), picture(*LINES))
    assert not [y for y in taps if 2020 <= y <= 2100]


def test_an_ordinary_field_without_the_focus_is_not_searched():
    link = FakeLink(focus=False)
    done, taps = typed_into(link, picture((44, 230, 300, 260)))
    assert done is False and len(taps) <= 1  # only the second tap that was there before
