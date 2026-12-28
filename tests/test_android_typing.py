"""Typing on Android: the cursor must be in the named field, and what the field holds afterwards is read back.

Paperless Mobile, 2026-12-21 (pap-b-storage-paths, launch-1-20261221-102055 run5 and run7): a tap on the storage path
field left the cursor in the name field, so the path template was typed into the name; and the Flutter fields dropped
the end of a typed piece when the next piece (or the keyboard closing) overtook it, so '{created_year}/Receipts/' was
kept as '{created_year}/Rece' and the first 48-character piece of a long template lost its end. The fake device below
keeps a field's text and cursor as Android does (MOVE_END, DEL, FORWARD_DEL, typed text at the cursor), and every test
checks what the field finally holds, so a repair that only looks right cannot pass.
"""

import pytest

from parity.errors import ActionError
from parity.models import Action
from parity.policy import validate_action
from test_android import FakeAdb, driver_with, hierarchy, node

NAME = "[40,200][1040,320]"
PATH = "[40,640][1040,1500]"  # the storage path field's box holds its helper line and the variable chips
PATH_MOVED = "[40,400][1040,1260]"  # the same field after the keyboard opened and the form scrolled up


def form(name_focused=True, path_focused=False, path_bounds=PATH, name_text="Invoices", path_text=""):
    chips = "".join(
        node("android.widget.Button", f"[{x1},{y1}][{x2},{y2}]", desc=label, clickable=True)
        for x1, y1, x2, y2, label in [
            (40, 1010, 480, 1100, "Archive Serial Number"), (500, 1010, 830, 1100, "Correspondent"),
            (40, 1120, 370, 1210, "Document Type"), (390, 1120, 550, 1210, "Tags"),
            (570, 1120, 720, 1210, "Title"), (740, 1120, 1000, 1210, "Created at"),
            (40, 1220, 390, 1290, "Created at (year)"), (410, 1220, 800, 1290, "Created at (month)"),
        ])
    return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children="".join([
        node("android.widget.EditText", NAME, text=name_text, hint="Name", focusable=True,
             focused=name_focused),
        node("android.widget.EditText", path_bounds, text=path_text,
             desc="Storage Path Select to autofill path variable", focusable=True,
             focused=path_focused),
        chips,
    ])))


def typing(fake, text, element=1, observation_xml=None):
    driver = driver_with(fake)
    observation = driver.observe()
    driver.act(Action("type", "enter the path", element=element, text=text), observation)
    return driver


def taps(fake):
    return [tuple(int(v) for v in c.split()[2:4]) for c in fake.shell_commands() if c.startswith("input tap")]


def texts(fake):
    return [c for c in fake.shell_commands() if c.startswith("input text")]


TEMPLATE = "{correspondent}/{created_year}/{created_year}-{created_month} {title}"


# ----- the cursor is in the field the agent named -----


def test_a_field_whose_centre_is_covered_is_tapped_on_its_input_line():
    fake = FakeAdb(dumps=[form(), form(), form(name_focused=False, path_focused=True)], echo=PATH)
    driver = typing(fake, "{title}")
    x, y = taps(fake)[0]
    assert 640 <= y <= 640 + 0.25 * (1500 - 640)  # the input line on top, not a gap between the chips
    assert fake.typed == "{title}" and driver.typed_check == "verified"


def test_a_tap_that_leaves_the_cursor_in_another_field_types_nothing_there():
    # Both dumps after the tap: the name field still has the focus. One more tap, then an error; the name is untouched.
    fake = FakeAdb(dumps=[form(), form(), form(), form(), form()], echo=NAME, typed="Invoices")
    with pytest.raises(ActionError, match="'Name' kept the focus, so nothing was typed"):
        typing(fake, TEMPLATE)
    assert texts(fake) == [] and fake.typed == "Invoices"
    assert len(taps(fake)) == 2 and taps(fake)[1][1] < 640 + 0.25 * (1500 - 640)


def test_a_second_tap_that_moves_the_cursor_lets_the_text_be_typed():
    fake = FakeAdb(dumps=[form(), form(), form(), form(name_focused=False, path_focused=True)], echo=PATH)
    driver = typing(fake, "{title}")
    assert len(taps(fake)) == 2 and fake.typed == "{title}" and driver.typed_check == "verified"


def test_a_field_the_keyboard_moved_is_found_by_its_name_and_not_taken_for_another_field():
    moved = form(name_focused=False, path_focused=True, path_bounds=PATH_MOVED)
    fake = FakeAdb(dumps=[form(), form(), moved], echo=PATH_MOVED)
    driver = typing(fake, "{created_year}/Receipts/")
    assert len(taps(fake)) == 1  # no second tap at the old rectangle, where something else is now
    assert fake.typed == "{created_year}/Receipts/" and driver.typed_check == "verified"


def test_a_focused_field_whose_label_gained_its_hint_is_the_same_field():
    # Paperless Mobile's server address (live, 2026-12-21): focused, 'Server Address' read 'Server Address
    # http://192.168.1.50:8000'. The check took it for another field and refused to type.
    def connect(focused):
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children="".join([
            node("android.widget.EditText", "[40,300][1040,420]", hint="Server Address",
                 desc="Server Address http://192.168.1.50:8000" if focused else "", focusable=True, focused=focused),
            node("android.widget.Button", "[40,760][1040,880]", text="Continue", clickable=True)])))
    fake = FakeAdb(dumps=[connect(False), connect(False), connect(True)], echo="[40,300][1040,420]")
    driver = typing(fake, "http://10.0.2.2:29325", element=0)
    assert fake.typed == "http://10.0.2.2:29325" and driver.typed_check == "verified" and len(taps(fake)) == 1


def test_a_moved_field_whose_label_gained_its_hint_is_not_taken_for_another_field():
    def connect(focused, bounds):
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
            "android.widget.EditText", bounds, hint="Server Address",
            desc="Server Address http://192.168.1.50:8000" if focused else "", focusable=True, focused=focused)))
    fake = FakeAdb(dumps=[connect(False, "[40,1300][1040,1420]"), connect(False, "[40,1300][1040,1420]"),
                          connect(True, "[40,600][1040,720]")], echo="[40,600][1040,720]")
    driver = typing(fake, "http://10.0.2.2:29325", element=0)
    assert fake.typed == "http://10.0.2.2:29325" and driver.typed_check == "verified"


def _account_form(focus):
    """Read You's account form: the first field has no name until the cursor is in it, and the keyboard moves all."""
    up = 60 if focus else 0
    rows = [("Server URL" if focus == 0 else "", 500), ("Username", 700), ("Password", 900)]
    return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children="".join(
        node("android.widget.EditText", f"[80,{y + up}][1000,{y + 140 + up}]", text="", desc=name, focusable=True,
             focused=(focus == i)) for i, (name, y) in enumerate(rows))))


def test_a_field_that_gets_its_name_with_the_cursor_is_the_same_field():
    # readyou-398 (by hand, 2026-12-24): "'Server URL' kept the focus, so nothing was typed", in the very field that was tapped
    fake = FakeAdb(dumps=[_account_form(None), _account_form(None), _account_form(0)], echo="[80,500][1000,640]")
    driver = typing(fake, "http://10.0.2.2:12850", element=0)
    assert fake.typed == "http://10.0.2.2:12850" and len(taps(fake)) == 1
    assert driver.typed_check == "verified"


def test_a_field_without_a_name_is_not_taken_for_the_named_one_that_kept_the_cursor():
    fake = FakeAdb(dumps=[_account_form(None), _account_form(None)] + [_account_form(1)] * 4)
    with pytest.raises(ActionError, match="'Username' kept the focus"):
        typing(fake, "http://10.0.2.2:12850", element=0)
    assert texts(fake) == []


def _server_dialog(shift, name_text, user_text, focus):
    rows = [("Server Name", name_text), ("Username", user_text)]
    return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children="".join(
        node("android.widget.EditText", f"[154,{718 + 215 * i + shift}][926,{865 + 215 * i + shift}]", text=text,
             hint=hint, focusable=True, focused=(focus == hint)) for i, (hint, text) in enumerate(rows))))


def test_a_tap_that_left_the_focus_in_the_field_above_types_nothing():
    # Tempo's server form (live, 2026-12-21): the user name went into the server name field.
    fake = FakeAdb(dumps=[_server_dialog(0, "", "", "Server Name")] * 2 + [_server_dialog(0, "", "", "Server Name")] * 3)
    with pytest.raises(ActionError, match="'Server Name' kept the focus"):
        typing(fake, "tester", element=1)
    assert texts(fake) == []


def test_a_field_that_moved_into_another_fields_place_is_not_read_for_it():
    # After the tap the dialog moved down one row: the server name field (holding 'tester' from an earlier mistake)
    # now sits at the user name field's old rectangle. The read-back finds the user name field by its name.
    before = _server_dialog(0, "tester", "", "Server Name")
    moved = "[154,1148][926,1295]"
    fake = FakeAdb(dumps=[before, before, _server_dialog(215, "tester", "", "Username")], echo=moved)
    driver = typing(fake, "tester2", element=1)
    assert fake.typed == "tester2" and driver.typed_check == "verified"
    # The text landed in the neighbour: the user name field is read by its name, and it is empty. An error, never
    # the neighbour's text taken for it.
    fake = FakeAdb(dumps=[before, before, _server_dialog(215, "tester2", "", "")])
    with pytest.raises(ActionError, match="typed 7 characters but the field holds 0"):
        typing(fake, "tester2", element=1)
    # A screen without a field of that name: unknown.
    only_name = hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
        "android.widget.EditText", "[154,933][926,1080]", text="tester2", hint="Server Name", focusable=True)))
    fake = FakeAdb(dumps=[before, before, only_name])
    assert typing(fake, "tester2", element=1).typed_check == "unknown"


def test_no_field_saying_it_has_the_focus_is_not_taken_for_a_wrong_focus():
    # Some screens report no focused node. The text is typed and read back at the field; nothing else is assumed.
    unknown = form(name_focused=False, path_focused=False)
    fake = FakeAdb(dumps=[form(), form(), unknown], echo=PATH)
    driver = typing(fake, "{title}")
    assert fake.typed == "{title}" and driver.typed_check == "verified"


def test_a_field_that_cannot_be_found_afterwards_is_unknown_not_verified():
    # After the tap the form shows two fields of that name in new places and none says it has the focus.
    two = hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children="".join([
        node("android.widget.EditText", "[40,100][1040,200]", desc="Storage Path Select to autofill path variable"),
        node("android.widget.EditText", "[40,300][1040,400]", desc="Storage Path Select to autofill path variable")])))
    fake = FakeAdb(dumps=[form(), form(), two])
    driver = typing(fake, "{title}")
    assert driver.typed_check == "unknown"


# ----- what the field holds is what was typed -----


def test_the_lost_end_of_a_short_text_is_typed_after_what_is_there():
    fake = FakeAdb(dumps=[form(), form(), form(name_focused=False, path_focused=True)], echo=PATH,
                   drop=lambda piece, n: piece[:-5] if n == 1 else piece)
    driver = typing(fake, "{created_year}/Receipts/")
    assert fake.typed == "{created_year}/Receipts/"
    assert texts(fake)[-1] == "input text 'ipts/'" and driver.typed_check == "repaired"


def test_the_lost_end_of_a_first_piece_is_typed_before_the_next_piece():
    # Run7 step 19: the field kept '{correspondent}/{created_year}/{createdreated_month} {title}'.
    fake = FakeAdb(dumps=[form(), form(), form(name_focused=False, path_focused=True)], echo=PATH,
                   drop=lambda piece, n: piece[:-9] if n == 1 else piece)
    driver = typing(fake, TEMPLATE)
    assert fake.typed == TEMPLATE and driver.typed_check == "repaired"
    assert not any(c.startswith("input keyevent 123 67") for c in fake.shell_commands())  # nothing was deleted


def test_characters_lost_in_the_middle_are_replaced_by_the_whole_text():
    # A key lost inside a piece leaves a field that is not a prefix of the text: it is emptied and typed again.
    fake = FakeAdb(dumps=[form(), form(), form(name_focused=False, path_focused=True)], echo=PATH,
                   drop=lambda piece, n: piece.replace("-", "", 1) if n == 1 else piece)
    driver = typing(fake, "{created_year}-{created_month}")
    assert fake.typed == "{created_year}-{created_month}" and driver.typed_check == "repaired"
    assert "input keycombination 113 29" in fake.shell_commands()  # emptied before typing again


def test_a_text_that_keeps_losing_characters_is_an_error_with_what_the_field_holds():
    fake = FakeAdb(dumps=[form(), form(), form(name_focused=False, path_focused=True)], echo=PATH,
                   drop=lambda piece, n: piece.replace("-", ""))
    with pytest.raises(ActionError, match="typed 30 characters but the field holds 29"):
        typing(fake, "{created_year}-{created_month}")
    assert fake.typed == "{created_year}{created_month}"


@pytest.mark.parametrize("ignore_end", [False, True])
def test_replacing_a_value_deletes_it_wherever_the_tap_left_the_cursor(ignore_end):
    # Flutter puts the cursor where the finger hit, here in the middle of the old value, and ignores End.
    fake = FakeAdb(ignore_end=ignore_end, dumps=[form(path_text="old/value"), form(path_text="old/value"), form(name_focused=False, path_focused=True, path_text="old/value")],
                   echo=PATH, typed="old/value", tap_cursor=3)
    driver = typing(fake, "{title}")
    assert fake.typed == "{title}" and driver.typed_check == "verified"


@pytest.mark.parametrize("typed, shown", [("12.50", "12,50"), ("2025-05-12", "05/12/2025"), ("//- ", "//-")])
def test_a_value_the_app_shows_its_own_way_is_left_alone(typed, shown):
    after = form(name_focused=False, path_focused=True, path_text=shown)
    fake = FakeAdb(dumps=[form(), form(), after])
    driver = typing(fake, typed)
    assert driver.typed_check == "shown_differently"
    assert len(texts(fake)) == 1  # typed once: no loop of retyping a formatted value


def test_a_masked_field_of_the_right_length_is_masked_not_verified():
    after = form(name_focused=False, path_focused=True, path_text="•" * 7)
    fake = FakeAdb(dumps=[form(), form(), after])
    driver = typing(fake, "s3cr3t!")
    assert driver.typed_check == "masked" and len(texts(fake)) == 1


def test_a_field_that_hides_its_text_is_unknown():
    # A field that is not in the dump any more (a custom view took its place) cannot be read back.
    gone = hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]"))
    fake = FakeAdb(dumps=[form(), form(), gone])
    driver = typing(fake, "{title}")
    assert driver.typed_check == "unknown" and len(texts(fake)) == 1


def test_a_masked_value_is_emptied_by_its_real_length_in_batches():
    # wger's sign-in (2026-12-21): the password shows as a mask; 64 Backspaces and 64 Deletes in one command timed out.
    def login(text):
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
            "android.widget.EditText", "[40,460][1040,580]", text=text, hint="Password", password=True,
            focusable=True, focused=True)))
    fake = FakeAdb(dumps=[login("••••••••••")], echo="[40,460][1040,580]", typed="old-secret", ignore_end=True,
                   mask=True)
    driver = driver_with(fake)
    observation = driver.observe()
    driver.act(Action("type", "password", element=0, text="n3w-pass"), observation)
    assert not any(c.startswith("input keyevent 123 67") for c in fake.shell_commands())  # selected, not 129 keys
    assert fake.typed == "n3w-pass" and driver.typed_check == "masked"  # its length, not its content, was seen


def test_an_app_that_ignores_select_all_has_its_old_value_removed_key_by_key():
    # Ctrl+A does nothing in this field: the new text lands next to the old one, the read-back finds the old text
    # around it, and the field is emptied key by key and typed again.
    fake = FakeAdb(dumps=[form(path_text="old/value"), form(path_text="old/value"),
                          form(name_focused=False, path_focused=True, path_text="old/value")],
                   echo=PATH, typed="old/value", select_all="ignored")
    driver = typing(fake, "{title}")
    assert fake.typed == "{title}" and driver.typed_check == "repaired"
    assert any(c.startswith("input keyevent 123 67") for c in fake.shell_commands())


def test_old_android_without_key_combinations_empties_a_masked_value_by_its_length_in_batches():
    def login(text):
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
            "android.widget.EditText", "[40,460][1040,580]", text=text, hint="Password", password=True,
            focusable=True, focused=True)))
    fake = FakeAdb(dumps=[login("••••••••••")], echo="[40,460][1040,580]", typed="old-secret", ignore_end=True,
                   mask=True, select_all="unknown")
    driver = driver_with(fake)
    observation = driver.observe()
    driver.act(Action("type", "password", element=0, text="n3w-pass"), observation)
    clears = [c for c in fake.shell_commands() if c.startswith("input keyevent 123")]
    assert clears == ["input keyevent " + " ".join(["123"] + ["67"] * 10 + ["112"] * 10)]
    assert fake.typed == "n3w-pass" and driver.typed_check == "masked"


def test_a_password_that_lost_keys_is_typed_again_not_taken_as_masked():
    # The dump shows one bullet per character: a mask shorter than the password means keys were lost.
    def login(text):
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
            "android.widget.EditText", "[40,460][1040,580]", text=text, hint="Password", password=True,
            focusable=True, focused=True)))
    fake = FakeAdb(dumps=[login("")], echo="[40,460][1040,580]", drop=lambda piece, n: piece[:-3] if n == 1 else piece,
                   mask=True)
    driver = driver_with(fake)
    observation = driver.observe()
    driver.act(Action("type", "password", element=0, text="n3w-pass"), observation)
    assert fake.typed == "n3w-pass" and driver.typed_check == "masked"
    assert len([c for c in fake.shell_commands() if c.startswith("input text")]) == 2  # typed again after the loss


# ----- a rating bar's stars can be tapped -----


def test_a_rating_bar_is_listed_star_by_star_and_a_star_is_tapped_where_it_is():
    # Tempo's Rate dialog (Navidrome sub-b, 2026-12-20): res/layout/dialog_rating is a RatingBar (5 stars, step 1, no
    # label) between a title and Cancel/Save. It was left out of the screen, and no arm of the run could rate a song.
    from parity.drivers.android_parse import parse_hierarchy
    dialog = hierarchy(node("android.widget.FrameLayout", "[60,900][1020,1500]", children="".join([
        node("android.widget.TextView", "[120,940][960,1010]", text="Rate"),
        node("android.widget.RatingBar", "[240,1060][840,1180]", focusable=True),
        node("android.widget.Button", "[560,1380][760,1470]", text="Cancel", clickable=True),
        node("android.widget.Button", "[780,1380][980,1470]", text="Save", clickable=True),
    ])))
    observation = parse_hierarchy(dialog, "x")
    names = [e.name for e in observation.elements]
    assert names == [f"Rating star {k} of 5" for k in range(1, 6)] + ["Cancel", "Save"]
    fake = FakeAdb(dumps=[dialog])
    driver = driver_with(fake)
    seen = driver.observe()
    driver.act(Action("click", "five stars", element=4), seen)
    x, y = taps(fake)[-1]
    assert 720 <= x <= 840 and 1060 <= y <= 1180


def test_a_disabled_or_absent_rating_bar_adds_nothing():
    from parity.drivers.android_parse import parse_hierarchy
    shown = hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children="".join([
        node("android.widget.RatingBar", "[240,1060][840,1180]", enabled=False),
        node("android.widget.Button", "[780,1380][980,1470]", text="Save", clickable=True),
    ])))
    assert [e.name for e in parse_hierarchy(shown, "x").elements] == ["Save"]


# ----- sliders -----


def _slider_screen(value="0.0"):
    # openHAB 3.8.0's sitemap row (2026-12-23): a row that can be tapped, in it Material's slider, in it the slider's knob as a
    # second SeekBar, which alone has the words.
    knob = node("android.widget.SeekBar", "[168,470][294,596]", desc=f"Value, {value}", focusable=True)
    return hierarchy(node("android.view.ViewGroup", "[0,390][1080,620]", clickable=True, children="".join([
        node("android.widget.TextView", "[189,410][500,470]", text="Test Item"),
        node("android.widget.SeekBar", "[189,470][1038,596]", clickable=True, focusable=True, children=knob)])))


def test_a_slider_is_one_control_and_goes_to_the_place_the_agent_names():
    from parity.drivers.android_parse import parse_hierarchy
    observation = parse_hierarchy(_slider_screen(), "x")
    sliders = [e for e in observation.elements if e.role == "slider"]
    assert [(e.name, e.actions) for e in sliders] == [("Value, 0.0", ("select", "click"))]
    assert "from 0% at its start to 100% at its end" in sliders[0].describe()
    fake = FakeAdb(dumps=[_slider_screen()])
    driver = driver_with(fake)
    seen = driver.observe()
    number = next(e.id for e in seen.elements if e.role == "slider")
    for text, least, most in (("100%", 1030, 1037), ("0%", 189, 195), ("50%", 611, 616), ("90%", 900, 960)):
        action = Action("select", "move the slider", element=number, text=text)
        validate_action(action, seen)
        driver.act(action, seen)
        x, y = taps(fake)[-1]
        assert least <= x <= most and y == 533, (text, x, y)


@pytest.mark.parametrize("text", ["1", "1.0", "0.9", "110%", "-5%", "right", "%"])
def test_a_slider_takes_only_a_place_in_percent(text):
    from parity.drivers.android_parse import parse_hierarchy
    seen = parse_hierarchy(_slider_screen(), "x")
    number = next(e.id for e in seen.elements if e.role == "slider")
    with pytest.raises(ValueError, match="is a slider"):
        validate_action(Action("select", "move it", element=number, text=text), seen)


def test_androids_own_slider_is_listed_although_it_is_not_clickable():
    from parity.drivers.android_parse import parse_hierarchy
    shown = hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children="".join([
        node("android.widget.SeekBar", "[100,2000][980,2060]", focusable=True),
        node("android.widget.ProgressBar", "[100,1900][980,1910]")])))
    assert [(e.role, e.actions) for e in parse_hierarchy(shown, "x").elements] == [("slider", ("select",))]


def test_an_upright_slider_starts_at_the_bottom():
    from parity.drivers.android import slider_point
    box = (500, 800, 600, 1600)
    assert slider_point(box, 0, 1080)[1] > 1590 and slider_point(box, 1, 1080)[1] < 810
    assert slider_point(box, 0.75, 1080)[1] < slider_point(box, 0.25, 1080)[1]


# ----- an app that has not built its accessibility tree yet -----


def _empty():
    return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]"))


def _signin():
    return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
        "android.widget.Button", "[40,760][1040,880]", text="Log in", clickable=True)))


def test_an_empty_first_screen_is_read_again_until_its_elements_appear():
    # wger, 2026-12-21: the first dump listed nothing; a moment later the sign-in form was there.
    fake = FakeAdb(dumps=[_empty(), _empty(), _empty(), _signin(), _signin()])
    driver = driver_with(fake)
    assert [e.name for e in driver.observe().elements] == ["Log in"]


def test_an_app_that_draws_every_screen_as_a_picture_waits_only_once():
    fake = FakeAdb(dumps=[_empty()], replies={"screencap": "png"})
    driver = driver_with(fake)
    driver._settle_timeout_s = 0  # the deadline has passed: return what is there
    assert driver.observe().elements == ()
    driver._settle_timeout_s = 5
    driver._seen_elements = True  # after elements were seen once, an empty screen is not waited for again
    before = sum("uiautomator dump" in " ".join(c) for c in fake.calls)
    assert driver.observe().elements == ()
    assert sum("uiautomator dump" in " ".join(c) for c in fake.calls) - before <= 3


def test_tempos_real_rating_bar_has_five_stars_and_star_four_is_the_fourth():
    # Tempo's bar as dumped on the device (2026-12-21): five stars of 126x150. Four were listed, and the tap on
    # "star 4 of 4" at x 776 saved 5 stars on the server.
    from parity.drivers.android_parse import parse_hierarchy
    xml = hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=node(
        "android.widget.RatingBar", "[225,1107][855,1257]", focusable=True)))
    stars = parse_hierarchy(xml, "x").elements
    assert [e.name for e in stars] == [f"Rating star {k} of 5" for k in range(1, 6)]
    for k, e in enumerate(stars):
        x = (e.bounds[0] + e.bounds[2]) // 2
        assert 225 + 126 * k < x < 225 + 126 * (k + 1)
