"""Controls whose name does not say which one they are: unnamed fields, repeated names, the main button (2026-12-22)."""
import io

from parity.drivers.android_look import red_fields
from parity.drivers.android_parse import parse_hierarchy
from parity.models import UiElement

PKG = "org.example.app"


def node(cls, box, text="", desc="", rid="", click=False, inner=""):
    x1, y1, x2, y2 = box
    return (f'<node class="android.{cls}" package="{PKG}" text="{text}" content-desc="{desc}" resource-id="{rid}" '
            f'enabled="true" clickable="{str(click).lower()}" bounds="[{x1},{y1}][{x2},{y2}]">{inner}</node>')


def screen(*nodes):
    return parse_hierarchy("<hierarchy>" + node("view.View", (0, 0, 1080, 2400), inner="".join(nodes)) + "</hierarchy>", PKG)


def label(text, box):
    return node("view.View", box, desc=text)


def field(box, text=""):
    return node("widget.EditText", box, text=text, click=True)


# The places are those of Nextcloud Cookbook's recipe form.
FORM = [label("Recipe Name:", (39, 245, 301, 302)), field((39, 315, 1040, 425)),
        label("Recipe Description:", (39, 474, 406, 530)), field((39, 544, 1040, 653)),
        label("Servings:", (39, 1616, 216, 1672)), field((39, 1686, 1040, 1796), "1"),
        label("Preparation time:", (39, 1844, 366, 1900)),
        label("Hours:", (39, 1938, 147, 1985)), field((189, 1914, 372, 2024), "0"),
        label("Minutes", (404, 1938, 536, 1985)), field((569, 1914, 701, 2024), "0")]


def test_an_unnamed_field_is_told_by_the_text_beside_it():
    fields = [e for e in screen(*FORM).elements if e.role == "textbox"]
    assert [e.where for e in fields] == [
        'above it: "Recipe Name:"', 'above it: "Recipe Description:"', 'above it: "Servings:"',
        'above it: "Preparation time:"; left of it: "Hours:"', 'above it: "Preparation time:"; left of it: "Minutes"']
    assert {e.name for e in fields} == {"text field"}  # the name, and so what counts as a change, is as before
    assert 'textbox "text field" (above it: "Recipe Name:")' in fields[0].describe()


def test_a_text_behind_another_control_or_far_away_is_not_given_to_a_field():
    far = screen(label("Welcome", (39, 200, 400, 260)), field((39, 900, 1040, 1010)), field((39, 1040, 1040, 1150)))
    assert all(e.where and "above it" not in e.where for e in far.elements)  # their place instead
    second = screen(label("Name", (39, 300, 200, 340)), field((39, 350, 1040, 400)), field((39, 410, 1040, 460)))
    assert second.elements[0].where == 'above it: "Name"' and "Name" not in second.elements[1].where


def test_a_named_field_and_a_unique_button_get_no_remark():
    obs = screen(node("widget.EditText", (39, 300, 1040, 400), rid=f"{PKG}:id/amount", click=True),
                 node("widget.Button", (39, 500, 1040, 600), text="Save", click=True))
    assert [(e.name, e.where) for e in obs.elements] == [("amount", ""), ("Save", "")]


def test_two_buttons_with_one_name_get_their_place_and_the_main_button_is_named_as_such():
    # Grocy's purchase form: the barcode button in the Product field, and the button that books the purchase.
    obs = screen(node("widget.ImageButton", (912, 582, 1038, 708), desc="Scan", rid=f"{PKG}:id/text_input_end_icon", click=True),
                 node("widget.ImageButton", (892, 2159, 1039, 2306), desc="Scan", rid=f"{PKG}:id/fab_main", click=True))
    barcode, book = obs.elements
    assert barcode.where == "top right, 90% across, 27% down, 12% of the screen wide"
    assert book.where == "this screen's main button; bottom right, 89% across, 93% down, 14% of the screen wide"
    assert (barcode.name, book.name) == ("Scan", "Scan") and barcode.region == "top right"


def test_the_main_button_is_said_even_when_its_name_is_unique_or_missing():
    for rid in ("fab_main", "fab", "addFab", "floating_action_button"):
        button, = screen(node("widget.ImageButton", (892, 2159, 1039, 2306), desc="Scan", rid=f"{PKG}:id/{rid}", click=True)).elements
        assert button.where.startswith("this screen's main button; bottom right"), rid
    other, = screen(node("widget.ImageButton", (892, 2159, 1039, 2306), desc="Scan", rid=f"{PKG}:id/fabric_picker", click=True)).elements
    assert other.where == ""


def test_a_label_drawn_inside_a_field_names_it():
    """Jetpack Compose: the label is a text of its own under the field's node (Trackhop, Kitshn; 2026-12-22)."""
    def compose(box, value, *inner):
        return node("widget.EditText", box, text=value, click=True, inner="".join(inner))

    def text(words, box):
        return node("widget.TextView", box, text=words)

    empty = compose((39, 900, 1040, 1040), "", text("Username", (80, 950, 300, 1000)))
    used = compose((39, 1100, 1040, 1240), "tester", text("optional", (80, 1160, 300, 1200)),
                   text("Address away from home", (80, 1090, 500, 1120)))
    bare = compose((39, 1300, 1040, 1440), "tester", text("tester", (80, 1350, 300, 1400)))
    fields = [e for e in screen(empty, used, bare).elements if e.role == "textbox"]
    assert [(e.name, e.value) for e in fields] == [
        ("Username", ""), ("Address away from home", "tester"), ("text field", "tester")]


def picture(*painted, paper=(255, 255, 255)):
    from PIL import Image

    image = Image.new("RGB", (1080, 2400), paper)
    for colour, box in painted:
        image.paste(colour, box)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def test_a_field_marked_only_in_red_is_named():
    """MoneyBuster paints a required field, Grocy turns the label red: the text of the screen says neither (2026-12-22)."""
    rows = [UiElement(i, role, name, bounds=(40, y, 1040, y + 140)) for i, (role, name, y) in enumerate(
        [("textbox", "Title", 200), ("textbox", "Password", 400), ("clickable", "Convert to Millilitre", 600),
         ("button", "Delete", 800)])]
    background, label = (255, 170, 170), (176, 32, 72)
    marked = picture((background, (40, 400, 1040, 540)), (label, (60, 620, 200, 640)), ((200, 0, 0), (40, 800, 1040, 940)),
                     ((90, 80, 200), (60, 220, 200, 240)))
    assert red_fields(marked, rows) == ["Password", "Convert to Millilitre"]  # a red button is that way by design
    assert red_fields(picture(), rows) == [] and red_fields(b"no picture", rows) == []
    assert red_fields(picture(paper=background), rows) == []  # everything red: the app's own colours


def box(place, name="", desc=""):
    return node(f"view.{name or 'View'}", place, desc=desc).replace("<node ", '<node checkable="true" ')


def named(*nodes):
    return [e.name for e in screen(*nodes).elements if e.checked is not None]


def test_a_switch_without_a_name_gets_the_words_on_its_line():
    # Pinkt's preferences, with their places on the phone (pinkt-335, 2026-12-23).
    rows = [label("Mark as read on open", (42, 1578, 409, 1628)),
            label("Automatically update the bookmark to remove the read later flag", (42, 1639, 880, 1725)), box((901, 1589, 1038, 1715)),
            # Its title stands above the switch's own height, beside three lines of explanation.
            label("Use side panel when available", (42, 1809, 541, 1859)),
            label("Bookmarks always open using the in-app browser", (42, 1870, 880, 1999)), box((901, 1841, 1038, 1967))]
    assert named(*rows) == ["Mark as read on open", "Use side panel when available"]
    switch = screen(*rows).elements[0]
    assert switch.where == "" and 'checkbox "Mark as read on open" unchecked' in switch.describe()


def test_the_words_before_or_after_a_box_go_by_how_the_line_begins():
    before = [label("Private", (42, 1109, 159, 1159)), box((382, 1071, 519, 1197)),
              label("Read later", (561, 1109, 731, 1159)), box((901, 1071, 1038, 1197))]
    after = [box((42, 1071, 168, 1197)), label("Private", (180, 1109, 297, 1159)),
             box((561, 1071, 687, 1197)), label("Read later", (700, 1109, 870, 1159))]
    assert named(*before) == named(*after) == ["Private", "Read later"]


def test_all_words_of_the_line_make_the_name_and_a_row_that_is_a_control_gives_its_own():
    # Kitshn's "Add to shopping": five rows that all begin with "150".
    rows = [node("view.View", (40, 480 + 170 * n, 1040, 640 + 170 * n), click=True, inner=label("150", (80, 535 + 170 * n, 150, 585 + 170 * n))
                 + label("g", (190, 535 + 170 * n, 215, 585 + 170 * n)) + label(food, (280, 535 + 170 * n, 350, 585 + 170 * n))
                 + box((870, 500 + 170 * n, 996, 626 + 170 * n))) for n, food in enumerate(("salt", "water"))]
    assert named(*rows) == ["150 g salt", "150 g water"]


def test_a_box_without_words_of_its_own_stays_without_a_name():
    chip = [box((40, 60, 160, 180)), node("view.View", (200, 60, 420, 180), click=True, inner=label("On deck", (230, 90, 390, 150)))]
    assert named(*chip) == [""]  # the words belong to the control beside it
    far = [label("Theme", (120, 400, 300, 450)), box((120, 600, 260, 740)), box((400, 600, 540, 740))]
    assert named(*far) == ["", ""] and "no label" in screen(*far).elements[0].where
    twice = [label("Remind me", (42, 200, 300, 250)), box((901, 170, 1038, 290)), label("Remind me", (42, 500, 300, 550)), box((901, 470, 1038, 590))]
    assert named(*twice) == ["Remind me", ""]  # the second keeps its place as its mark
    behind = node("view.View", (0, 0, 1080, 2400), inner=label("No pins in this board", (288, 1100, 793, 1170)))
    assert named(behind, node("view.View", (0, 0, 1080, 2400), inner=label("Private", (42, 1109, 159, 1159)) + box((901, 1071, 1038, 1197)))) == ["Private"]
