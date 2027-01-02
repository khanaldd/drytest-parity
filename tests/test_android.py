"""The Android driver against saved layout XML and a fake adb. No device is involved."""

import threading
from pathlib import Path
from types import SimpleNamespace

import re

import pytest

from parity.drivers.android import (
    Adb,
    AndroidDriver,
    NOIDLE_DEX,
    ScreenRecorder,
    _delete_count,
    encode_input_text,
    quote_for_device_shell,
)
from parity.drivers.android_parse import parse_hierarchy
from parity.errors import ActionError, EnvError
from parity.models import Action

PKG = "org.example.app"


def node(cls, bounds, text="", desc="", rid="", children="", **flags):
    attrs = {
        "clickable": "false", "checkable": "false", "checked": "false", "enabled": "true",
        "scrollable": "false", "long-clickable": "false", "password": "false",
    }
    package = flags.pop("package", PKG)
    hint = flags.pop("hint", None)
    attrs.update({key.replace("_", "-"): str(value).lower() for key, value in flags.items()})
    extra = "".join(f' {key}="{value}"' for key, value in attrs.items())
    if hint is not None:
        extra += f' hint="{hint}"'
    return (f'<node class="{cls}" package="{package}" text="{text}" content-desc="{desc}" '
            f'resource-id="{rid}" bounds="{bounds}"{extra}>{children}</node>')


def hierarchy(*nodes):
    return '<?xml version="1.0" encoding="UTF-8"?><hierarchy rotation="0">' + "".join(nodes) + "</hierarchy>"


LOGIN_XML = hierarchy(node(
    "android.widget.FrameLayout", "[0,0][1080,2400]",
    children="".join([
        node("android.widget.TextView", "[40,100][1040,180]", text="Welcome back"),
        node("android.widget.EditText", "[40,300][1040,420]", text="", rid=f"{PKG}:id/instance_url", hint="Instance URL"),
        node("android.widget.EditText", "[40,460][1040,580]", text="secret", rid=f"{PKG}:id/token", password=True),
        node("android.widget.CheckBox", "[40,620][600,700]", text="Remember me", checkable=True, checked=True, clickable=True),
        node("android.widget.Button", "[40,760][1040,880]", text="LOGIN", clickable=True),
        node("android.widget.Button", "[40,900][1040,1020]", text="SKIP", clickable=True, enabled=False),
        node("android.widget.ImageView", "[960,40][1040,120]", desc="More options", clickable=True),
        node("android.widget.LinearLayout", "[0,1100][1080,1300]", clickable=True, children="".join([
            node("android.widget.TextView", "[40,1110][600,1180]", text="tester/demo"),
            node("android.widget.TextView", "[40,1190][600,1260]", text="Seed repository"),
        ])),
        node("androidx.recyclerview.widget.RecyclerView", "[0,1300][1080,2300]", scrollable=True),
        node("android.widget.Button", "[40,2500][1040,2600]", text="Below the screen", clickable=True),
        node("android.widget.Button", "[0,0][0,0]", text="Zero size", clickable=True),
        node("android.widget.TextView", "[0,0][1080,60]", text="12:00", package="com.android.systemui"),
    ]),
))


def test_parse_lists_actionable_elements_in_order():
    observation = parse_hierarchy(LOGIN_XML, PKG, f"{PKG}/.LoginActivity")
    described = [el.describe() for el in observation.elements]
    assert described == [
        '[0] textbox "Instance URL"',
        '[1] textbox "token" value="•••"',
        '[2] checkbox "Remember me" checked',
        '[3] button "LOGIN"',
        '[4] button "SKIP" (disabled)',
        '[5] button "More options"',
        '[6] clickable "tester/demo Seed repository"',
    ]
    assert observation.elements[0].actions == ("type", "click")
    assert observation.elements[3].bounds == (40, 760, 1040, 880)
    assert observation.location == f"{PKG}/.LoginActivity"


def test_parse_text_digest_excludes_names_already_used_and_system_ui():
    observation = parse_hierarchy(LOGIN_XML, PKG)
    assert observation.text == "Welcome back"
    assert observation.can_scroll is True
    assert observation.title == PKG


def test_parse_reports_other_apps_on_screen():
    xml = hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", package="com.android.permissioncontroller",
                         children=node("android.widget.Button", "[100,1000][900,1100]", text="Allow", clickable=True,
                                       package="com.android.permissioncontroller")))
    observation = parse_hierarchy(xml, PKG)
    assert observation.title == "also on screen: com.android.permissioncontroller"
    assert observation.elements[0].name == "Allow"


def _bottom_sheet(scroll_cls, text_bounds, scroll_bounds="[0,1371][1080,2400]"):
    """Grocy Android 3.3.0's compatibility warning as uiautomator dumped it on 2026-12-03 (half-open sheet)."""
    return hierarchy(node(
        "android.widget.FrameLayout", "[0,0][1080,2400]", children="".join([
            node("android.view.View", "[0,0][1080,2400]", rid=f"{PKG}:id/touch_outside", clickable=True),
            node("android.widget.TextView", "[298,1241][782,1326]", text="Compatibility issues"),
            node(scroll_cls, scroll_bounds, focusable=True,
                 children=node("android.widget.TextView", text_bounds, text="This app version is not compatible")),
        ])))


def test_a_scroll_view_cut_off_at_the_screens_bottom_counts_as_scrollable():
    # Android flags the warning's scroll view as not scrollable (the sheet moves, not the view), but its
    # buttons are below the edge and a swipe up shows them.
    cut_off = parse_hierarchy(_bottom_sheet("android.widget.ScrollView", "[42,1413][1038,2400]"), PKG)
    assert cut_off.can_scroll is True
    # Content that ends above the edge, a view that ends above the edge, or a sideways scroll view: nothing more below.
    assert parse_hierarchy(_bottom_sheet("android.widget.ScrollView", "[42,1413][1038,2000]"), PKG).can_scroll is False
    assert parse_hierarchy(_bottom_sheet("android.widget.ScrollView", "[42,1413][1038,2100]",
                                         scroll_bounds="[0,1371][1080,2100]"), PKG).can_scroll is False
    assert parse_hierarchy(_bottom_sheet("android.widget.HorizontalScrollView", "[42,1413][1038,2400]"),
                           PKG).can_scroll is False
    assert parse_hierarchy(_bottom_sheet("android.widget.FrameLayout", "[42,1413][1038,2400]"), PKG).can_scroll is False


def test_a_flutter_read_only_field_is_a_control():
    # Waterfly III's transaction form (dumped on Big_Phone, 2026-12-06): the date, the time and the tags are plain
    # Views, focusable but not clickable; tapping the date opens the date picker. The heading carries its words in
    # content-desc and stays text.
    view = "android.view.View"
    xml = hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2337]", children="".join([
        node(view, "[189,100][608,173]", desc="Add Transaction", focusable=True),
        node(view, "[168,882][598,1050]", text="December 6, 2026", focusable=True, hint=""),
        node(view, "[640,882][948,1050]", text="20:40", focusable=True, hint=""),
        node(view, "[116,1565][838,1733]", focusable=True, hint="Tags"),
        node(view, "[116,1800][838,1900]", text="Not focusable"),
    ])))
    observation = parse_hierarchy(xml, PKG)
    assert [(e.role, e.name, e.value) for e in observation.elements] == [
        ("clickable", "December 6, 2026", ""), ("clickable", "20:40", ""), ("clickable", "Tags", "")]
    assert "Add Transaction" in observation.text and "Not focusable" in observation.text


def test_parse_empty_field_that_reports_its_hint_as_text():
    xml = hierarchy(node("android.widget.EditText", "[0,0][500,100]", text="Search", hint="Search"))
    field = parse_hierarchy(xml, PKG).elements[0]
    assert (field.name, field.value) == ("Search", "")


def test_parse_rejects_garbage():
    with pytest.raises(EnvError, match="not valid XML"):
        parse_hierarchy("<hierarchy><node", PKG)
    with pytest.raises(EnvError, match="unexpected UI dump root"):
        parse_hierarchy("<html></html>", PKG)


def test_fingerprint_ignores_position_but_not_content():
    moved = LOGIN_XML.replace("[40,760][1040,880]", "[40,770][1040,890]")
    renamed = LOGIN_XML.replace("LOGIN", "SIGN IN")
    base = parse_hierarchy(LOGIN_XML, PKG).fingerprint()
    assert parse_hierarchy(moved, PKG).fingerprint() == base
    assert parse_hierarchy(renamed, PKG).fingerprint() != base


# ----- text encoding -----


def test_encode_input_text():
    assert encode_input_text("hello world") == "hello%sworld"
    assert encode_input_text("a'b\"c$d") == "a'b\"c$d"
    for bad in ("", "café", "line\nbreak", "100%s"):
        with pytest.raises(ActionError):
            encode_input_text(bad)


def test_quote_for_device_shell():
    assert quote_for_device_shell("abc") == "'abc'"
    assert quote_for_device_shell("it's") == "'it'\\''s'"


def test_delete_count():
    assert _delete_count("") == 0
    assert _delete_count("abc") == 3
    assert _delete_count("•••") == 64
    assert _delete_count("long text…") == 500


# ----- adb wrapper and driver -----


class FakeAdb:
    """Records every adb call and answers from a table of canned replies."""

    def __init__(self, dumps=None, replies=None, echo=None, drop=None, typed="", tap_cursor=None, ignore_end=False,
                 mask=False, select_all="works"):
        self.calls: list[list[str]] = []
        self.dumps = list(dumps or [LOGIN_XML])
        self.replies = replies or {}
        # echo: the bounds of a field that shows what is typed, like a device (None: dumps are served as given).
        # drop(piece, number): what of the number-th typed piece the field keeps (a field that loses keys).
        self.echo, self.drop, self.typed, self.pieces = echo, drop, typed, 0
        # Where a tap leaves the cursor in the field (None: where it was); Flutter puts it where the finger hit.
        self.cursor, self.tap_cursor = len(typed), tap_cursor
        self.ignore_end = ignore_end  # Flutter's fields ignore MOVE_END
        self.mask = mask  # a password field: the dump shows one bullet per character
        # Ctrl+A: "works" selects all, "ignored" does nothing, "unknown" is an old Android without keycombination.
        self.select_all, self.selected = select_all, False

    def _type(self, joined):
        """A field's text and cursor, as the device keeps them: 123 moves the cursor to the end (MOVE_END), 67 deletes
        before it (DEL), 112 after it (FORWARD_DEL), 66 is a line break and `input text` inserts at the cursor."""
        command = joined[len("shell "):] if joined.startswith("shell ") else joined
        if command == "input keycombination 113 29":
            self.selected = self.select_all == "works"
            return
        if self.selected and (command.startswith("input text ") or command.startswith("input keyevent 67")):
            self.typed, self.cursor = "", 0  # typing or Delete replaces the selection
            if command.startswith("input keyevent 67"):
                command = "input keyevent " + " ".join(command.split()[3:])
        self.selected = False
        if command.startswith("input text "):
            piece = command[len("input text "):]
            piece = piece[1:-1].replace("'\\''", "'").replace("%s", " ")
            self.pieces += 1
            kept = self.drop(piece, self.pieces) if self.drop else piece
            self.typed = self.typed[:self.cursor] + kept + self.typed[self.cursor:]
            self.cursor += len(kept)
        elif command.startswith("input keyevent "):
            for code in command.split()[2:]:
                if code == "123":
                    self.cursor = self.cursor if self.ignore_end else len(self.typed)
                elif code == "67" and self.cursor > 0:
                    self.typed = self.typed[:self.cursor - 1] + self.typed[self.cursor:]
                    self.cursor -= 1
                elif code == "112":
                    self.typed = self.typed[:self.cursor] + self.typed[self.cursor + 1:]
                elif code == "66":
                    self.typed = self.typed[:self.cursor] + "\n" + self.typed[self.cursor:]
                    self.cursor += 1
        elif command.startswith("input tap ") and self.tap_cursor is not None:
            self.cursor = min(self.tap_cursor, len(self.typed))

    def _echoed(self, xml):
        if self.echo is None:
            return xml
        shown = ("•" * len(self.typed) if self.mask else self.typed).replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace("\n", "&#10;")
        return re.sub(r'text="[^"]*"([^>]*bounds="' + re.escape(self.echo) + '")',
                      lambda m: f'text="{shown}"' + m.group(1), xml, count=1)

    def __call__(self, command, capture_output=True, timeout=None):
        args = command[1:]
        self.calls.append(args)
        joined = " ".join(args)
        if self.echo is not None:
            self._type(joined)
        if "keycombination" in joined and self.select_all == "unknown":
            return SimpleNamespace(returncode=0, stdout=b"Error: Unknown command: keycombination", stderr=b"")
        for key, value in self.replies.items():
            if key in joined:
                return SimpleNamespace(returncode=0, stdout=value.encode(), stderr=b"")
        if "uiautomator dump /dev/tty" in joined:
            xml = self._echoed(self.dumps.pop(0) if len(self.dumps) > 1 else self.dumps[0])
            return SimpleNamespace(returncode=0, stdout=(xml + "UI hierchary dumped to: /dev/tty").encode(), stderr=b"")
        if "get-state" in joined:
            return SimpleNamespace(returncode=0, stdout=b"device\n", stderr=b"")
        if "wm size" in joined:
            return SimpleNamespace(returncode=0, stdout=b"Physical size: 1080x2400\n", stderr=b"")
        if "dumpsys activity" in joined:
            return SimpleNamespace(
                returncode=0,
                stdout=f"  mResumedActivity: ActivityRecord{{abc u0 {PKG}/.ui.MainActivity t12}}\n".encode(), stderr=b"")
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    def shell_commands(self) -> list[str]:
        return [call[1] for call in self.calls if call[0] == "shell"]


def driver_with(fake: FakeAdb, **kwargs) -> AndroidDriver:
    return AndroidDriver(Adb(runner=fake), package=PKG, sleep=lambda _s: None, settle_timeout_s=5, **kwargs)


def test_adb_adds_serial_and_reports_failures():
    seen = []

    def runner(command, capture_output=True, timeout=None):
        seen.append(command)
        return SimpleNamespace(returncode=1, stdout=b"", stderr=b"device offline")

    adb = Adb(serial="emulator-5554", runner=runner)
    with pytest.raises(EnvError, match="device offline"):
        adb.run("get-state")
    assert seen[0] == ["adb", "-s", "emulator-5554", "get-state"]
    assert adb.run("get-state", check=False) == ""


def test_adb_missing_binary_is_an_environment_error():
    def runner(command, capture_output=True, timeout=None):
        raise FileNotFoundError("adb")

    with pytest.raises(EnvError, match="adb was not found"):
        Adb(runner=runner).run("devices")


def test_observe_waits_until_two_dumps_agree():
    loading = LOGIN_XML.replace("Welcome back", "Loading")
    fake = FakeAdb(dumps=[loading, LOGIN_XML, LOGIN_XML])
    observation = driver_with(fake).observe()
    assert observation.text == "Welcome back"
    assert observation.location == f"{PKG}/.ui.MainActivity"
    assert sum("uiautomator dump /dev/tty" in " ".join(call) for call in fake.calls) == 3


def test_dump_falls_back_to_a_file_when_the_terminal_dump_fails():
    fake = FakeAdb(replies={"uiautomator dump /dev/tty": "ERROR: null root node", "cat /sdcard": LOGIN_XML})
    observation = driver_with(fake).observe()
    assert observation.elements[3].name == "LOGIN"
    # The old file goes first, so a failed dump can never be answered by an earlier screen's file.
    shell = fake.shell_commands()
    assert shell.index("rm -f /sdcard/parity_window_dump.xml") < shell.index("uiautomator dump /sdcard/parity_window_dump.xml")


def test_a_failed_file_dump_does_not_read_an_old_file():
    # On the device, `cat` of a file a failed dump did not replace returns the old screen; here the file is gone.
    fake = FakeAdb(replies={"uiautomator dump /dev/tty": "ERROR: null root node",
                            "uiautomator dump /sdcard": "ERROR: null root node"})
    with pytest.raises(EnvError, match="could not dump the Android UI"):
        driver_with(fake)._dump()
    assert fake.shell_commands().count("rm -f /sdcard/parity_window_dump.xml") == 3


NOT_IDLE = "ERROR: could not get idle state.\n"


def test_a_screen_that_never_becomes_idle_is_read_without_waiting():
    fake = FakeAdb(replies={"uiautomator dump --windows /dev/tty": NOT_IDLE, "uiautomator dump /dev/tty": NOT_IDLE,
                            "app_process /system/bin NoIdleDump": "parity-noidle-exit=0\n",
                            "cat /data/local/tmp/parity_noidle_dump.xml": LOGIN_XML})
    driver = driver_with(fake)
    assert driver.observe().elements[3].name == "LOGIN"
    driver.observe()
    flat = [" ".join(call) for call in fake.calls]
    pushes = [call for call in flat if call.startswith("push ")]
    assert len(pushes) == 1 and pushes[0].endswith(" /data/local/tmp/parity-noidle.dex")  # once per driver
    assert str(NOIDLE_DEX) in pushes[0] and NOIDLE_DEX.is_file()
    assert driver.not_idle_reads >= 2
    # A screen that is not idle says nothing about --windows: the driver keeps using it.
    assert driver._all_windows is True
    assert not any(call.startswith("exec-out cat /sdcard") for call in flat)


def test_a_failed_not_idle_reading_is_an_environment_error():
    fake = FakeAdb(replies={"uiautomator dump --windows /dev/tty": NOT_IDLE,
                            "app_process /system/bin NoIdleDump": "ERROR: no window to read\nparity-noidle-exit=2\n"})
    with pytest.raises(EnvError, match="never becomes idle: ERROR: no window to read"):
        driver_with(fake)._dump()


ICONS_XML = hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2337]", children="".join([
    node("android.widget.Button", "[0,63][147,210]", desc="Back", clickable=True),
    node("android.widget.Button", "[891,273][1017,399]", clickable=True),
    node("android.widget.Button", "[838,1544][964,1670]", clickable=True),
    node("android.widget.Button", "[530,693][656,819]", clickable=True),
])))


def test_unlabelled_buttons_are_named_by_their_tooltips():
    # Waterfly III's transaction form (Big_Phone, 2026-12-06): Flutter gives these icon buttons only a tooltip.
    tips = "[0,63][147,210]\tBack\n[891,273][1017,399]\tAttachments\n[838,1544][964,1670]\tLink to Bill\n"
    fake = FakeAdb(dumps=[ICONS_XML], replies={"NoIdleDump --tooltips": "parity-tooltips-exit=0\n",
                                                "cat /data/local/tmp/parity_tooltips.txt": tips})
    driver = driver_with(fake)
    observation = driver.observe()
    assert [(e.name, e.where == "") for e in observation.elements] == [
        ("Back", True), ("Attachments", True), ("Link to Bill", True), ("", False)]  # the last one has no tooltip
    driver.observe()
    flat = [" ".join(call) for call in fake.calls]
    assert sum(call.startswith("push ") for call in flat) == 1 and driver.tooltip_reads == 2


def test_tooltips_are_read_only_when_something_is_unlabelled_and_given_up_after_a_failure():
    fake = FakeAdb()  # LOGIN_XML: every element has a label
    driver_with(fake).observe()
    assert not any("--tooltips" in " ".join(call) for call in fake.calls)
    failing = FakeAdb(dumps=[ICONS_XML], replies={"NoIdleDump --tooltips": "ERROR: no window\nparity-tooltips-exit=2\n"})
    driver = driver_with(failing)
    assert driver.observe().elements[1].name == ""  # the run goes on without the names
    driver.observe()
    assert sum("--tooltips" in " ".join(call) for call in failing.calls) == 1  # not asked again


def test_the_not_idle_reader_is_built_from_its_source():
    source = (NOIDLE_DEX.parent / "NoIdleDump.java").read_text(encoding="utf-8")
    assert "dumpWindowToFile" in source and "TimeoutException" in source and "getTooltipText" in source
    dex = NOIDLE_DEX.read_bytes()
    assert dex.startswith(b"dex\n") and b"NoIdleDump" in dex and b"dumpWindowToFile" in dex
    assert b"getTooltipText" in dex and b"--tooltips" in dex  # the .dex was rebuilt after the source changed


def test_click_taps_the_centre_of_the_element():
    fake = FakeAdb()
    driver = driver_with(fake)
    observation = driver.observe()
    driver.act(Action("click", "press login", element=3), observation)
    assert fake.shell_commands()[-1] == "input tap 540 820"


def test_type_into_an_empty_field_taps_types_and_checks_the_keyboard():
    fake = FakeAdb(replies={"dumpsys input_method": "mInputShown=true"}, echo="[40,300][1040,420]")
    driver = driver_with(fake)
    observation = driver.observe()
    before = len(fake.shell_commands())
    driver.act(Action("type", "enter url", element=0, text="10.0.2.2:3000 x"), observation)
    assert fake.shell_commands()[before:] == [
        "input tap 540 360",
        "input text '10.0.2.2:3000%sx'",
        "dumpsys input_method",
        "input keyevent 4",
    ]


def test_type_keeps_native_autocomplete_suggestions_available():
    field = node("android.widget.AutoCompleteTextView", "[84,773][1038,917]", hint="Product", focused=True)
    fake = FakeAdb(dumps=[hierarchy(field)], replies={"dumpsys input_method": "mInputShown=true"},
                   echo="[84,773][1038,917]")
    driver = driver_with(fake)
    observation = driver.observe()
    assert observation.elements[0].autocomplete
    before = len(fake.shell_commands())
    driver.act(Action("type", "Find Rice", element=0, text="Ri"), observation)
    assert fake.shell_commands()[before:] == ["input text 'Ri'"]


def test_type_into_a_focused_field_does_not_tap_it():
    # Waterfly III's date dialog in text mode (Big_Phone, 2026-12-06): the field has the focus and the whole screen as
    # its bounds; a tap at their centre hit the area around the dialog and closed it.
    dialog = hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2337]", children="".join([
        node("android.widget.EditText", "[0,63][1080,2337]", text="12/6/2026", desc="Select date Enter Date",
             focused=True, focusable=True),
        node("android.widget.Button", "[583,1741][761,1867]", desc="OK", clickable=True),
    ])))
    fake = FakeAdb(dumps=[dialog], replies={"dumpsys input_method": "mInputShown=true"})
    driver = driver_with(fake)
    observation = driver.observe()
    assert observation.elements[0].focused and not observation.elements[1].focused
    before = len(fake.shell_commands())
    driver.act(Action("type", "enter the date", element=0, text="01/15/2024"), observation)
    sent = fake.shell_commands()[before:]
    assert not any(command.startswith("input tap") for command in sent)
    # The old date is selected and deleted (Ctrl+A, Delete), then the new one typed.
    assert sent[:3] == ["input keycombination 113 29", "input keyevent 67", "input text '01/15/2024'"]


def test_type_replaces_existing_text_and_submits():
    fake = FakeAdb()
    driver = driver_with(fake)
    observation = driver.observe()
    before = len(fake.shell_commands())
    driver.act(Action("type", "enter token", element=1, text="abc", submit=True), observation)
    commands = fake.shell_commands()[before:]
    assert commands[0] == "input tap 540 520"
    # Select all and delete: the field empties wherever the tap left the cursor, in two commands, not 2n keys.
    assert commands[1:3] == ["input keycombination 113 29", "input keyevent 67"]
    assert commands[3:] == ["input text 'abc'", "input keyevent 66"]


def test_without_key_combinations_the_value_is_emptied_key_by_key():
    # An old Android without `input keycombination`: End, Backspace and Delete by the value's real length (the dump
    # shows one bullet per character of a password; here the fake's 'secret'), not a guess of 64.
    fake = FakeAdb(select_all="unknown")
    driver = driver_with(fake)
    observation = driver.observe()
    before = len(fake.shell_commands())
    driver.act(Action("type", "enter token", element=1, text="abc", submit=True), observation)
    commands = fake.shell_commands()[before:]
    assert commands[2] == "input keyevent " + " ".join(["123"] + ["67"] * 6 + ["112"] * 6)


def test_a_long_value_is_emptied_in_batches_of_keys():
    # wger's password field (2026-12-21): 129 keys in one command ran past adb's 30 seconds.
    from parity.drivers.android import CLEAR_BATCH, _clearing_keys
    commands = _clearing_keys(64)
    assert all(len(c.split()) - 2 <= CLEAR_BATCH for c in commands)
    keys = [k for c in commands for k in c.split()[2:]]
    assert keys == ["123"] + ["67"] * 64 + ["112"] * 64


def test_type_multiline_text_presses_enter_between_lines():
    # Forgejo release notes need Markdown headings on their own lines (2026-12-20): every line was refused.
    field = node("android.widget.EditText", "[84,773][1038,917]", hint="Notes", focused=True)
    fake = FakeAdb(dumps=[hierarchy(field)], echo="[84,773][1038,917]")
    driver = driver_with(fake)
    observation = driver.observe()
    before = len(fake.shell_commands())
    driver.act(Action("type", "notes", element=0, text="## Features\r\n- #3 Maps\n\n## Bug fixes"), observation)
    typed = [c for c in fake.shell_commands()[before:] if c.startswith("input text") or c == "input keyevent 66"]
    assert typed == ["input text '##%sFeatures'", "input keyevent 66", "input text '-%s#3%sMaps'",
                     "input keyevent 66", "input keyevent 66", "input text '##%sBug%sfixes'"]


def test_multiline_text_with_an_untypeable_line_types_nothing():
    field = node("android.widget.EditText", "[84,773][1038,917]", hint="Notes", focused=True)
    fake = FakeAdb(dumps=[hierarchy(field)])
    driver = driver_with(fake)
    observation = driver.observe()
    before = len(fake.shell_commands())
    with pytest.raises(ActionError):
        driver.act(Action("type", "notes", element=0, text="fine\ncafé"), observation)
    assert not any(c.startswith("input text") for c in fake.shell_commands()[before:])
    with pytest.raises(ActionError):
        driver.act(Action("type", "notes", element=0, text="\n\n"), observation)


def test_keyboard_is_left_alone_when_it_is_not_showing():
    fake = FakeAdb(replies={"dumpsys input_method": "mInputShown=false"}, echo="[40,300][1040,420]")
    driver = driver_with(fake)
    observation = driver.observe()
    driver.act(Action("type", "enter url", element=0, text="x"), observation)
    assert "input keyevent 4" not in fake.shell_commands()


def test_scroll_dismisses_the_keyboard_before_swiping_over_a_focused_field():
    field = node("android.widget.EditText", "[84,773][1038,917]", text="https://example.test", focused=True)
    fake = FakeAdb(dumps=[hierarchy(field)], replies={"dumpsys input_method": "mInputShown=true"})
    driver = driver_with(fake)
    observation = driver.observe()
    driver.act(Action("scroll", "see more", direction="down"), observation)
    commands = fake.shell_commands()
    assert commands.index("input keyevent 4") < next(i for i, c in enumerate(commands) if c.startswith("input swipe"))


def test_scroll_dismisses_the_keyboard_also_when_no_listed_field_has_the_focus():
    """Deck's description had just changed to its view, and the swipe over the open keyboard wrote "to" into the text
    (Deck #1720, 2026-12-23)."""
    fake = FakeAdb(dumps=[hierarchy(node("android.widget.Button", "[84,773][1038,917]", text="Edit description"))],
                   replies={"dumpsys input_method": "mInputShown=true"})
    driver = driver_with(fake)
    driver.act(Action("scroll", "see more", direction="down"), driver.observe())
    commands = fake.shell_commands()
    assert commands.index("input keyevent 4") < next(i for i, c in enumerate(commands) if c.startswith("input swipe"))


def test_scroll_and_back():
    fake = FakeAdb()
    driver = driver_with(fake)
    observation = driver.observe()
    driver.act(Action("scroll", "see more", direction="down"), observation)
    assert fake.shell_commands()[-1] == "input swipe 540 1680 540 720 300"
    driver.act(Action("scroll", "go up", direction="up"), observation)
    assert fake.shell_commands()[-1] == "input swipe 540 720 540 1680 300"
    driver.act(Action("back", "leave"), observation)
    assert fake.shell_commands()[-1] == "input keyevent 4"


def test_typing_unsupported_text_is_an_action_error_and_types_nothing():
    fake = FakeAdb()
    driver = driver_with(fake)
    observation = driver.observe()
    with pytest.raises(ActionError, match="printable ASCII"):
        driver.act(Action("type", "enter name", element=0, text="café"), observation)
    assert not any(command.startswith("input text") for command in fake.shell_commands())


def test_open_checks_the_device_loads_the_snapshot_and_launches_the_app():
    fake = FakeAdb(replies={"snapshot load": "OK", "getprop sys.boot_completed": "1"})
    driver_with(fake, reverse_ports=(3000,)).open()
    flat = [" ".join(call) for call in fake.calls]
    assert flat[0] == "get-state"
    assert "emu avd snapshot load parity_ready" in flat
    assert "reverse tcp:3000 tcp:3000" in flat
    assert f"shell am force-stop {PKG}" in flat
    assert f"shell monkey -p {PKG} -c android.intent.category.LAUNCHER 1" in flat
    assert flat.index("emu avd snapshot load parity_ready") < flat.index(f"shell am force-stop {PKG}")


RESOLVED = "priority=0 preferredOrder=0 match=0x108000 specificIndex=-1 isDefault=false\n" + f"{PKG}/.ui.MainActivity\n"


def test_open_starts_the_launcher_screen_in_an_emptied_task():
    # A browser tab the app opened stays in its task; a plain launcher intent would bring it back.
    fake = FakeAdb(replies={"getprop sys.boot_completed": "1", "resolve-activity": RESOLVED,
                            "am start": "Status: ok\nActivity: x\n"})
    driver_with(fake, reset="none").open()
    flat = [" ".join(call) for call in fake.calls]
    start = ("shell am start -W --activity-clear-task -a android.intent.action.MAIN "
             f"-c android.intent.category.LAUNCHER -n {PKG}/.ui.MainActivity")
    assert start in flat
    assert flat.index(f"shell am force-stop {PKG}") < flat.index(start)
    assert not any("monkey" in line for line in flat)


def test_open_refuses_to_start_a_journey_in_another_app():
    chrome = "  mResumedActivity: ActivityRecord{abc u0 com.android.chrome/org.chromium.chrome.CustomTabActivity t5}\n"
    fake = FakeAdb(replies={"getprop sys.boot_completed": "1", "resolve-activity": RESOLVED,
                            "am start": "Status: ok\n", "dumpsys activity": chrome})
    with pytest.raises(EnvError, match=r"not in front .*com\.android\.chrome/"):
        driver_with(fake, reset="none").open()
    assert sum("dumpsys activity" in " ".join(call) for call in fake.calls) >= 10  # it waited, started the app once more and waited again


def test_a_start_screen_that_cannot_be_opened_by_name_is_opened_by_its_package():
    fake = FakeAdb(replies={"getprop sys.boot_completed": "1", "resolve-activity": RESOLVED, f"LAUNCHER -p {PKG}": "Starting: Intent",
                            f"LAUNCHER -n {PKG}": "Error type 3\nError: Activity class {x} does not exist."})
    driver_with(fake, reset="none").open()
    assert any(f"-p {PKG}" in " ".join(call) and "am start" in " ".join(call) for call in fake.calls)


def test_open_reports_a_failed_start():
    fake = FakeAdb(replies={"getprop sys.boot_completed": "1", "resolve-activity": RESOLVED,
                            "am start": "Error: Activity class does not exist."})
    with pytest.raises(EnvError, match="could not start"):
        driver_with(fake, reset="none").open()


def test_open_fails_clearly_without_a_device_or_snapshot():
    with pytest.raises(EnvError, match="no Android device is ready"):
        driver_with(FakeAdb(replies={"get-state": "offline"})).open()
    with pytest.raises(EnvError, match="could not load emulator snapshot"):
        driver_with(FakeAdb(replies={"snapshot load": "KO: unknown snapshot"})).open()


def test_reset_none_skips_the_snapshot():
    fake = FakeAdb()
    driver_with(fake, reset="none").open()
    assert not any("snapshot" in " ".join(call) for call in fake.calls)


def test_crash_report_needs_both_the_marker_and_the_package():
    crash = f"E/AndroidRuntime: FATAL EXCEPTION: main\nE/AndroidRuntime: Process: {PKG}, PID: 1\n"
    assert driver_with(FakeAdb(replies={"logcat -b crash -d": crash})).crash_report().startswith("E/AndroidRuntime")
    native = f"F/DEBUG   (28719): pid: 28356, tid: 28393, name: IplrVkFenceWait  >>> {PKG} <<<\nF/DEBUG   (28719): signal 11 (SIGSEGV)\n"
    assert "SIGSEGV" in driver_with(FakeAdb(replies={"logcat -b crash -d": native})).crash_report()
    assert driver_with(FakeAdb(replies={"logcat -b crash -d": native.replace(PKG, "com.other")})).crash_report() is None
    other = "E/AndroidRuntime: FATAL EXCEPTION: main\nE/AndroidRuntime: Process: com.other, PID: 1\n"
    assert driver_with(FakeAdb(replies={"logcat -b crash -d": other})).crash_report() is None
    assert driver_with(FakeAdb()).crash_report() is None


def test_versions():
    fake = FakeAdb(replies={"dumpsys package": "    versionName=9.1.0\n", "getprop ro.build.version.release": "14\n"})
    assert driver_with(fake).versions() == {"app": f"{PKG} 9.1.0", "android": "14"}


# ----- all-windows dumps (uiautomator dump --windows) -----


def window(wid, layer, bounds, *nodes, title="", wtype="TYPE_APPLICATION", children=""):
    return (f'<window index="0" title="{title}" bounds="{bounds}" active="false" focused="false" id="{wid}" '
            f'layer="{layer}" type="{wtype}"><hierarchy rotation="0">{"".join(nodes)}</hierarchy>{children}</window>')


def displays(*windows):
    return ('<?xml version="1.0" encoding="UTF-8"?><displays><display id="0">' + "".join(windows)
            + "</display></displays>")


POPUP = window(
    143, 1, "[84,844][996,1156]",
    node("android.widget.FrameLayout", "[84,844][996,1156]", children=node(
        "android.widget.ListView", "[84,865][996,1135]", focusable=True, children="".join([
            node("android.widget.TextView", "[84,865][996,1000]", text="HTTPS"),
            node("android.widget.TextView", "[84,1000][996,1135]", text="HTTP"),
        ]))),
    title="Popup Window",
)
MAIN = window(
    140, 0, "[0,0][1080,2424]",
    node("android.widget.FrameLayout", "[0,0][1080,2424]", children="".join([
        node("android.widget.Spinner", "[84,700][996,840]", clickable=True,
             children=node("android.widget.TextView", "[84,700][900,840]", text="HTTPS")),
        node("android.widget.EditText", "[84,1200][996,1340]", text="", hint="Token"),
        node("android.widget.Button", "[84,1550][996,1670]", text="LOGIN", clickable=True),
    ])),
    title="GitNex", children=POPUP,  # the pop-up is listed again inside its parent
)
STATUS_BAR = window(121, 2, "[0,0][1080,142]",
                    node("android.widget.FrameLayout", "[0,0][1080,142]", package="com.android.systemui",
                         children=node("android.widget.TextView", "[40,40][200,100]", text="2:23",
                                       package="com.android.systemui")),
                    wtype="TYPE_SYSTEM")
KEYBOARD = window(150, 3, "[0,1500][1080,2424]",
                  node("android.widget.FrameLayout", "[0,1500][1080,2424]", package="com.google.android.inputmethod",
                       children=node("android.widget.Button", "[0,1600][100,1700]", text="q", clickable=True,
                                     package="com.google.android.inputmethod")),
                  wtype="TYPE_INPUT_METHOD")
ALL_WINDOWS = displays(STATUS_BAR, POPUP, MAIN, KEYBOARD)


def test_all_windows_dump_lists_the_popup_first_once_and_skips_keyboard_and_bars():
    observation = parse_hierarchy(ALL_WINDOWS, PKG)
    assert [el.describe() for el in observation.elements] == [
        '[0] option "HTTPS"',
        '[1] option "HTTP"',
        '[2] select "HTTPS"',
        '[3] textbox "Token"',
        '[4] button "LOGIN"',
    ]
    assert observation.elements[1].actions == ("click",)
    assert observation.elements[1].bounds == (84, 1000, 996, 1135)
    assert observation.title == PKG  # neither the keyboard nor the status bar counts as another app


def test_all_windows_dump_uses_the_display_not_the_status_bar_as_the_screen():
    # The first node is the 142-pixel status bar; elements below it must still count as on screen.
    # MAIN carries the pop-up nested inside it, so the options are found there too.
    observation = parse_hierarchy(displays(STATUS_BAR, MAIN), PKG)
    assert [el.name for el in observation.elements] == ["HTTPS", "HTTP", "HTTPS", "Token", "LOGIN"]


def test_list_rows_that_are_clickable_themselves_are_not_doubled():
    rows = node("android.widget.ListView", "[0,0][1080,600]", children="".join([
        node("android.widget.LinearLayout", "[0,0][1080,300]", clickable=True,
             children=node("android.widget.TextView", "[0,0][1080,300]", text="Row one")),
    ]))
    observation = parse_hierarchy(hierarchy(rows), PKG)
    assert [el.describe() for el in observation.elements] == ['[0] clickable "Row one"']


def test_rows_of_a_disabled_list_are_not_offered():
    rows = node("android.widget.ListView", "[0,0][1080,600]", enabled=False,
                children=node("android.widget.TextView", "[0,0][1080,300]", text="Row one"))
    assert parse_hierarchy(hierarchy(rows), PKG).elements == ()


def test_driver_prefers_the_all_windows_dump():
    fake = FakeAdb(replies={"uiautomator dump --windows /dev/tty": ALL_WINDOWS + "UI hierchary dumped to: /dev/tty"})
    observation = driver_with(fake).observe()
    assert observation.elements[1].name == "HTTP"
    assert not any(" ".join(call) == "exec-out uiautomator dump /dev/tty" for call in fake.calls)


def test_driver_falls_back_to_the_plain_dump_and_remembers_it():
    fake = FakeAdb(replies={"uiautomator dump --windows": "Error: unknown option --windows"})
    driver = driver_with(fake)
    driver.observe()
    driver.observe()
    windows_calls = sum("--windows" in " ".join(call) for call in fake.calls)
    assert windows_calls == 1
    assert any(" ".join(call) == "exec-out uiautomator dump /dev/tty" for call in fake.calls)


def test_open_grants_the_configured_permissions_before_launching():
    fake = FakeAdb(replies={"snapshot load": "OK", "getprop sys.boot_completed": "1"})
    driver_with(fake, grant=("android.permission.ACCESS_LOCAL_NETWORK",)).open()
    flat = [" ".join(call) for call in fake.calls]
    grant = f"shell pm grant {PKG} android.permission.ACCESS_LOCAL_NETWORK"
    assert grant in flat
    assert flat.index(grant) < flat.index(f"shell monkey -p {PKG} -c android.intent.category.LAUNCHER 1")


def test_a_failed_grant_stops_the_run():
    def runner(command, capture_output=True, timeout=None):
        joined = " ".join(command[1:])
        if "pm grant" in joined:
            return SimpleNamespace(returncode=255, stdout=b"",
                                   stderr=b"Exception: has not requested permission android.permission.CAMERA")
        return FakeAdb(replies={"getprop sys.boot_completed": "1"})(command, capture_output, timeout)

    driver = AndroidDriver(Adb(runner=runner), package=PKG, reset="none", grant=("android.permission.CAMERA",),
                           sleep=lambda _s: None)
    with pytest.raises(EnvError, match="has not requested permission"):
        driver.open()


def test_open_waits_patiently_for_android_services_before_the_first_app_command():
    timeouts: dict[str, float] = {}

    def runner(command, capture_output=True, timeout=None):
        timeouts[" ".join(command[1:])] = timeout
        return FakeAdb(replies={"snapshot load": "OK", "getprop sys.boot_completed": "1"})(command, capture_output, timeout)

    AndroidDriver(Adb(runner=runner), package=PKG, sleep=lambda _s: None).open()
    assert timeouts["shell pm path android"] == 300
    assert timeouts["shell am get-current-user"] == 300
    assert timeouts[f"shell am force-stop {PKG}"] == 30  # the journey's own commands keep the normal limit
    order = list(timeouts)
    assert order.index("shell am get-current-user") < order.index(f"shell am force-stop {PKG}")


# ----- long text (an access token) is typed in pieces and read back -----


def _with_field_text(text):
    """LOGIN_XML with the first text field holding `text`."""
    return LOGIN_XML.replace(
        f'text="" content-desc="" resource-id="{PKG}:id/instance_url"',
        f'text="{text}" content-desc="" resource-id="{PKG}:id/instance_url"')


def _long_text(count=100):
    return "".join(chr(ord("a") + i % 26) for i in range(count))


def _typed_pieces(fake):
    return [command for command in fake.shell_commands() if command.startswith("input text")]


def test_a_long_text_is_typed_in_pieces_and_checked_afterwards():
    text = _long_text(100)
    fake = FakeAdb(dumps=[LOGIN_XML, LOGIN_XML, _with_field_text(text)])
    driver = driver_with(fake)
    observation = driver.observe()
    driver.act(Action("type", "enter the token", element=0, text=text), observation)
    pieces = _typed_pieces(fake)
    assert [len(p) - len("input text ''") for p in pieces] == [48, 48, 4]
    assert "".join(p[len("input text '"):-1] for p in pieces) == text
    assert not any(c.startswith("input keyevent 123") for c in fake.shell_commands())  # nothing needed retyping


def test_a_field_that_lost_characters_is_cleared_and_typed_again():
    # The device keeps the field's text and cursor; the first try loses keys inside the second piece (not its end).
    text = _long_text(100)
    fake = FakeAdb(echo="[40,300][1040,420]", drop=lambda piece, n: piece[:10] + piece[20:] if n == 2 else piece)
    driver = driver_with(fake)
    observation = driver.observe()
    driver.act(Action("type", "enter the token", element=0, text=text), observation)
    assert len(_typed_pieces(fake)) == 6  # three pieces, then three again
    assert fake.shell_commands().count("input keycombination 113 29") == 1  # the wrong value was deleted
    assert fake.typed == text and driver.typed_check == "repaired"


def test_a_long_text_typed_completely_is_verified_and_typed_once():
    text = _long_text(100)
    fake = FakeAdb(echo="[40,300][1040,420]")
    driver = driver_with(fake)
    observation = driver.observe()
    driver.act(Action("type", "enter the token", element=0, text=text), observation)
    assert fake.typed == text and driver.typed_check == "verified" and len(_typed_pieces(fake)) == 3


def test_a_text_that_never_arrives_completely_is_an_error_not_a_silent_wrong_value():
    text = _long_text(100)
    fake = FakeAdb(dumps=[LOGIN_XML, LOGIN_XML, _with_field_text(text[:60])])
    driver = driver_with(fake)
    observation = driver.observe()
    with pytest.raises(ActionError, match="typed 100 characters but the field holds 60"):
        driver.act(Action("type", "enter the token", element=0, text=text), observation)


def test_a_masked_field_of_the_right_length_is_accepted():
    text = _long_text(100)
    fake = FakeAdb(dumps=[LOGIN_XML, LOGIN_XML, _with_field_text("•" * 100)])
    driver = driver_with(fake)
    observation = driver.observe()
    driver.act(Action("type", "enter the token", element=0, text=text), observation)
    assert len(_typed_pieces(fake)) == 3


# ----- icon buttons without a label are told apart by where they sit -----


def test_unlabelled_buttons_are_described_by_their_place_on_the_screen():
    from parity.drivers.android_parse import parse_hierarchy

    xml = hierarchy(node(
        "android.widget.FrameLayout", "[0,0][1080,2400]",
        children="".join([
            node("android.widget.Button", "[60,2180][150,2280]", clickable=True),  # a bin icon in the bottom bar
            node("android.widget.Button", "[892,2055][1037,2200]", clickable=True),  # a large round pencil button
            node("android.widget.Button", "[40,760][1040,880]", text="LOGIN", clickable=True),
        ]),
    ))
    observation = parse_hierarchy(xml, PKG)
    lines = observation.render()
    assert '[0] button "" (no label; bottom left, 10% across, 93% down, 8% of the screen wide)' in lines
    assert '[1] button "" (no label; bottom right, 89% across, 89% down, 13% of the screen wide)' in lines
    assert '[2] button "LOGIN"' in lines and "LOGIN\" (" not in lines  # a labelled element gets no place
    # The place is for the agent only: two screens that differ only in it are the same screen.
    assert observation.elements[0].signature() == ("button", "", "", True, None)


# ----- screen recording -----


class FakeRecordingDevice:
    """A fake adb for recordings: `screenrecord` runs until `pkill -INT screenrecord` (as on a device),
    or until its time limit, simulated by `finish_piece`; `pull` writes the piece to the local path."""

    def __init__(self, pieces_before_stop: int = 1):
        self.calls: list[str] = []
        self.started: list[str] = []
        self.pieces_before_stop = pieces_before_stop
        self._running: list[threading.Event] = []
        self.lock = threading.Lock()

    def runner(self, command, capture_output=True, timeout=None):
        joined = " ".join(command[1:])
        with self.lock:
            self.calls.append(joined)
        if "pkill -INT screenrecord" in joined:
            for event in self._running:
                event.set()
        if command[1:2] == ["pull"]:
            Path(command[3]).write_bytes(b"mp4 " + command[2].encode())
        if "get-state" in joined:
            return SimpleNamespace(returncode=0, stdout=b"device\n", stderr=b"")
        if "getprop sys.boot_completed" in joined:
            return SimpleNamespace(returncode=0, stdout=b"1\n", stderr=b"")
        if "dumpsys activity" in joined:
            return SimpleNamespace(returncode=0, stdout=f"  mResumedActivity: ActivityRecord{{a u0 {PKG}/.Main t1}}\n".encode(),
                                   stderr=b"")
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    def popener(self, command, stdout=None, stderr=None):
        joined = " ".join(command[1:])
        with self.lock:
            self.calls.append(joined)
            self.started.append(command[-1])
            done = threading.Event()
            # The first pieces end at their time limit by themselves; the last one runs until stopped.
            if len(self.started) < self.pieces_before_stop:
                done.set()
            self._running.append(done)
        return SimpleNamespace(wait=lambda: done.wait(5))


def test_screen_recorder_records_in_pieces_and_copies_them(tmp_path):
    device = FakeRecordingDevice(pieces_before_stop=3)
    recorder = ScreenRecorder(Adb(runner=device.runner, popener=device.popener), tmp_path, sleep=lambda _s: None)
    recorder.start()
    for _ in range(100):  # until the third piece is running
        if len(device.started) == 3:
            break
        threading.Event().wait(0.02)
    saved = recorder.stop()
    assert [path.name for path in saved] == ["recording-01.mp4", "recording-02.mp4", "recording-03.mp4"]
    assert all(path.read_bytes().startswith(b"mp4 /sdcard/parity-recording-") for path in saved)
    assert sum("screenrecord --time-limit 170 /sdcard/parity-recording-" in call for call in device.calls) == 3
    assert sum(call.startswith("shell rm -f /sdcard/parity-recording-") for call in device.calls) == 3
    assert recorder.problems == []


def test_a_recording_that_cannot_be_started_does_not_stop_the_journey(tmp_path):
    def broken(command, stdout=None, stderr=None):
        raise FileNotFoundError("adb")

    device = FakeRecordingDevice()
    recorder = ScreenRecorder(Adb(runner=device.runner, popener=broken), tmp_path, sleep=lambda _s: None)
    recorder.start()
    saved = recorder.stop()
    assert any("screen recording stopped" in problem for problem in recorder.problems)
    assert all(not path.is_file() or path.stat().st_size > 0 for path in saved)


def test_driver_records_from_before_the_app_starts_until_it_closes(tmp_path):
    device = FakeRecordingDevice()
    driver = AndroidDriver(Adb(runner=device.runner, popener=device.popener), package=PKG, reset="none",
                           sleep=lambda _s: None, record_dir=tmp_path)
    driver.open()
    driver.close()
    record = next(i for i, call in enumerate(device.calls) if "screenrecord" in call)
    launch = next(i for i, call in enumerate(device.calls) if "android.intent.category.LAUNCHER" in call)
    assert record < launch
    assert [path.name for path in driver.recordings] == ["recording-01.mp4"]
    assert driver.recording_problems == []


def test_driver_without_record_dir_records_nothing():
    device = FakeRecordingDevice()
    driver = AndroidDriver(Adb(runner=device.runner, popener=device.popener), package=PKG, reset="none",
                           sleep=lambda _s: None)
    driver.open()
    driver.close()
    assert not any("screenrecord" in call for call in device.calls)
    assert driver.recordings == []


def test_files_are_pushed_to_the_download_folder_before_the_app_starts(tmp_path):
    photo = tmp_path / "seed.jpg"
    photo.write_bytes(b"\xff\xd8\xff")
    fake = FakeAdb(replies={"snapshot load": "OK", "getprop sys.boot_completed": "1"})
    driver_with(fake, reset="none", files=(photo,)).open()
    flat = [" ".join(call) for call in fake.calls]
    push = flat.index(f"push {photo} /sdcard/Download/seed.jpg")
    scan = next(i for i, call in enumerate(flat) if "MEDIA_SCANNER_SCAN_FILE" in call and "seed.jpg" in call)
    start = next(i for i, call in enumerate(flat) if "am start" in call or "monkey" in call)
    assert push < scan < start


def test_a_failed_push_is_an_environment_error(tmp_path):
    photo = tmp_path / "seed.jpg"
    photo.write_bytes(b"x")
    fake = FakeAdb(replies={"snapshot load": "OK", "getprop sys.boot_completed": "1",
                            "push": "adb: error: failed to copy"})
    with pytest.raises(EnvError, match="could not put seed.jpg on the phone"):
        driver_with(fake, reset="none", files=(photo,)).open()


def test_a_tap_avoids_another_control_inside_the_elements_area():
    """Waterfly III's amount field spans the whole row and its currency button sits at the row's centre: a tap at
    the field's centre opened the currency picker (2026-12-06). The tap must land on a free part of the field."""
    from types import SimpleNamespace

    from parity.drivers.android import tap_point

    field = SimpleNamespace(id=4, bounds=(63, 462, 1017, 630))
    currency = SimpleNamespace(id=5, bounds=(446, 483, 641, 609))
    x, y = tap_point(field, [field, currency])
    assert 63 <= x <= 1017 and 462 <= y <= 630
    assert not (446 <= x <= 641 and 483 <= y <= 609)
    # A free centre is kept; a bigger element around the target (a list row) does not move the tap.
    row = SimpleNamespace(id=1, bounds=(0, 400, 1080, 700))
    assert tap_point(currency, [row, field, currency]) == ((446 + 641) // 2, (483 + 609) // 2)
    # Everything covered: the centre, as before.
    cover = SimpleNamespace(id=9, bounds=(60, 460, 1018, 629))
    assert tap_point(field, [field, cover]) == ((63 + 1017) // 2, (462 + 630) // 2)


def test_typing_taps_the_free_part_of_a_field(tmp_path):
    xml = hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children="".join([
        node("android.widget.EditText", "[63,462][1017,630]", text="", hint="0.00", clickable=True, focusable=True),
        node("android.widget.Button", "[446,483][641,609]", desc="EUR", clickable=True),
    ])))
    fake = FakeAdb(dumps=[xml], echo="[63,462][1017,630]")
    driver = driver_with(fake)
    observation = driver.observe()
    amount = next(e for e in observation.elements if e.role == "textbox")
    driver.act(Action("type", "amount", element=amount.id, text="12.50"), observation)
    taps = [call[1] for call in fake.calls if call[0] == "shell" and call[1].startswith("input tap")]
    x, y = (int(v) for v in taps[0].split()[2:4])
    assert not (446 <= x <= 641 and 483 <= y <= 609)


def test_an_empty_password_field_that_reports_its_hint_reads_as_empty():
    # qBitController's server form (2026-12-07): the empty field reports text="Password" and hint="Password". It read
    # as "•••" before anything was typed, so typing the password changed nothing the agent could see.
    def form(text):
        return hierarchy(node("android.widget.EditText", "[40,460][1040,580]", text=text, rid=f"{PKG}:id/edit_password",
                              password=True, hint="Password"))
    empty = parse_hierarchy(form("Password"), PKG, f"{PKG}/.Add").elements[0]
    typed = parse_hierarchy(form("••••••••"), PKG, f"{PKG}/.Add").elements[0]
    assert (empty.name, empty.value) == ("Password", "")
    assert (typed.name, typed.value) == ("Password", "•••")


@pytest.mark.parametrize("foreground,retries,ok", [("immediate", 0, True), ("after_retry", 1, True), ("foreign", 1, False)])
def test_clean_launch_timeout_is_bounded_and_checks_the_package(foreground, retries, ok):
    import subprocess

    starts = []
    def run(command, capture_output=True, timeout=None):
        line = " ".join(command)
        response = ""
        if "resolve-activity" in line:
            response = RESOLVED
        elif "am start " in line:
            starts.append(line)
            if " -W " in line:
                raise subprocess.TimeoutExpired(command, timeout)
        elif "dumpsys activity" in line:
            owner = PKG if foreground == "immediate" or (foreground == "after_retry" and len(starts) == 2) else "another.app"
            response = f"  mResumedActivity: ActivityRecord{{abc u0 {owner}/.MainActivity t5}}\n"
        elif "get-state" in line:
            response = "device"
        assert "input tap" not in line
        return SimpleNamespace(returncode=0, stdout=response.encode(), stderr=b"")
    driver = driver_with(run, reset="none")
    if ok:
        driver._launch_clean()
    else:
        with pytest.raises(EnvError, match="not in front"):
            driver._launch_clean()
    assert len(starts) == 1 + retries
    if retries:
        assert starts[0].replace(" -W ", " ") == starts[1]


def test_identical_overlapping_rows_are_one_control_but_rows_in_two_places_are_two():
    # Waterfly III (2026-12-20): one Green Grocer row on screen, two identical nodes in the dump.
    row = "Green Grocer Green Grocer Groceries €63.15 Visa"
    same = hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children="".join([
        node("android.view.View", "[0,700][1080,900]", desc=row, clickable=True),
        node("android.view.View", "[0,700][1080,900]", desc=row, clickable=True),
        node("android.view.View", "[0,500][1080,700]", desc="Shell Shell Fuel €38.00 Visa", clickable=True)])))
    names = [e.name for e in parse_hierarchy(same, PKG).elements]
    assert names.count(row) == 1 and len(names) == 2
    # Two real purchases of the same amount are listed in two places: both stay.
    twice = hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children="".join([
        node("android.view.View", "[0,700][1080,900]", desc=row, clickable=True),
        node("android.view.View", "[0,900][1080,1100]", desc=row, clickable=True)])))
    assert [e.name for e in parse_hierarchy(twice, PKG).elements].count(row) == 2


def _face(numbers, radii, grid=False):
    import math
    out = []
    for n, text in enumerate(numbers):
        angle, r = math.radians(30 * (n % 12)), radii[n // 12]
        x, y = (200 + 90 * (n % 4), 1000 + 90 * (n // 4)) if grid else (540 + r * math.sin(angle), 1320 - r * math.cos(angle))
        out.append(node("android.widget.TextView", f"[{int(x) - 40},{int(y) - 40}][{int(x) + 40},{int(y) + 40}]", text=text))
    return parse_hierarchy(hierarchy(node("android.view.ViewGroup", "[0,0][1080,2400]", children="".join(out))), PKG)


def test_the_numbers_of_a_clock_face_can_be_tapped():
    hours = ["12", *map(str, range(1, 12))]
    seen = _face(hours, [262])
    assert [e.name for e in seen.elements][9] == "9 on the clock face" and len(seen.elements) == 12
    assert "click" in seen.elements[9].actions and seen.elements[9].bounds == (238, 1280, 318, 1360)
    assert len(_face([*hours, "00", *map(str, range(13, 24))], [262, 170]).elements) == 24
    assert not _face(hours, [262], grid=True).elements  # twelve months or days in rows
    assert not _face(hours[:7], [262]).elements
