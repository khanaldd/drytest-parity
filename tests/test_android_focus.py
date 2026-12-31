"""Typing on Android when the first screen reports no focused field, and other input that must not go astray.

The fake device here holds several fields. A tap decides which one gets the cursor, typed keys go to that one only, and
every dump is made from what the fields hold, so a test sees a neighbour that was overwritten.
"""

import re
from types import SimpleNamespace

import pytest

from parity.drivers.android import ACCOUNT_WINDOWS, NEXTCLOUD, REOPENS, tap_point
from parity.errors import ActionError, EnvError
from parity.models import Action
from test_android import PKG, FakeAdb, driver_with, hierarchy, node

NAME, PATH = "[40,200][1040,320]", "[40,640][1040,760]"


class Fields(FakeAdb):
    """land(taps so far, x, y) names the field a tap puts the cursor in (None: it stays where it was)."""

    def __init__(self, values, land, reports_focus=True, drop=None):
        super().__init__()
        self.values, self.land, self.reports_focus, self.lose = dict(values), land, reports_focus, drop
        self.focus, self.count, self.all, self.sent = None, 0, False, 0

    def xml(self):
        boxes = {"Name": NAME, "Path": PATH}
        return hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children="".join(
            node("android.widget.EditText", boxes[k], text=v, hint=k, focusable=True,
                 focused=self.reports_focus and self.focus == k) for k, v in self.values.items())))

    def __call__(self, command, capture_output=True, timeout=None):
        joined = " ".join(command[1:])
        shell = joined[len("shell "):] if joined.startswith("shell ") else joined
        self.dumps = [self.xml()]
        if m := re.match(r"input tap (\d+) (\d+)", shell):
            self.count += 1
            self.focus = self.land(self.count, int(m[1]), int(m[2])) or self.focus
        elif shell.startswith("input keycombination"):
            self.all = True
        elif self.focus and shell.startswith("input keyevent"):
            for code in shell.split()[2:]:
                if code in ("67", "112"):
                    self.values[self.focus] = "" if self.all else self.values[self.focus][:-1]
                    self.all = False
        elif self.focus and shell.startswith("input text "):
            piece = shell[len("input text "):][1:-1].replace("%s", " ")
            self.sent += 1
            piece = self.lose(piece, self.sent) if self.lose else piece
            self.values[self.focus] = ("" if self.all else self.values[self.focus]) + piece
            self.all = False
        return super().__call__(command, capture_output, timeout)


def type_into(fake, name, text):
    driver = driver_with(fake)
    obs = driver.observe()
    assert not any(e.focused for e in obs.elements)  # nothing said it had the focus when the agent decided
    target = next(e for e in obs.elements if e.name == name)
    driver.act(Action("type", "enter it", element=target.id, text=text), obs)
    return driver


def test_a_tap_landing_in_a_neighbour_does_not_overwrite_it_while_the_target_already_holds_the_value():
    # The target holds the wanted text already, so reading it back can never show that the text went elsewhere.
    fake = Fields({"Name": "Invoices", "Path": "a/b"}, land=lambda n, x, y: "Name")
    with pytest.raises(ActionError, match="'Name' kept the focus, so nothing was typed"):
        type_into(fake, "Path", "a/b")
    assert fake.values == {"Name": "Invoices", "Path": "a/b"}


def test_a_tap_landing_in_a_neighbour_does_not_overwrite_it_when_the_target_is_empty():
    fake = Fields({"Name": "Invoices", "Path": ""}, land=lambda n, x, y: "Name")
    with pytest.raises(ActionError, match="nothing was typed"):
        type_into(fake, "Path", "a/b")
    assert fake.values == {"Name": "Invoices", "Path": ""}


def test_a_second_tap_that_reaches_the_field_types_there_only():
    fake = Fields({"Name": "Invoices", "Path": "a/b"}, land=lambda n, x, y: "Name" if n == 1 else "Path")
    driver = type_into(fake, "Path", "a/b")
    assert fake.values == {"Name": "Invoices", "Path": "a/b"} and driver.typed_check == "verified"


def test_an_unchanged_value_is_not_verified_when_no_field_reports_the_focus():
    # Nothing tells where the text went: the target reads the same as before either way.
    fake = Fields({"Name": "Invoices", "Path": "a/b"}, land=lambda n, x, y: "Path", reports_focus=False)
    assert type_into(fake, "Path", "a/b").typed_check == "unknown"


def test_a_changed_value_is_verified_without_a_reported_focus():
    fake = Fields({"Name": "Invoices", "Path": "old"}, land=lambda n, x, y: "Path", reports_focus=False)
    driver = type_into(fake, "Path", "a/b")
    assert fake.values == {"Name": "Invoices", "Path": "a/b"} and driver.typed_check == "verified"


def test_a_repair_is_not_typed_into_a_field_that_took_the_focus():
    # The first text loses its end, then the form moves the focus on: the missing end must not go to the neighbour.
    fake = Fields({"Name": "Invoices", "Path": ""}, land=lambda n, x, y: "Path" if n == 1 else None)

    def lose(piece, number):
        if number > 1:
            return piece
        fake.moved = True
        return piece[:-2]

    fake.lose = lose
    original = fake.xml
    def xml():
        if getattr(fake, "moved", False):
            fake.focus, fake.moved = "Name", False
        return original()
    fake.xml = xml
    with pytest.raises(ActionError, match="'Name'"):
        type_into(fake, "Path", "a/bcd")
    assert fake.values["Name"] == "Invoices"


# ----- the strip at the bottom of the screen that belongs to Android's gestures -----

INSETS = "InsetsSource id=a3050005 type=mandatorySystemGestures frame=[0,2316][1080,2400] visible=true flags= sideHint=BOTTOM"


def box(x1, y1, x2, y2):
    return SimpleNamespace(id=0, role="textbox", enabled=True, bounds=(x1, y1, x2, y2), name="Task Rate")


def test_a_control_reaching_into_the_gesture_strip_is_tapped_above_it():
    # Invoice Ninja inv-a, 2026-12-21: Task Rate at [66,2260][1014,2400] was tapped at y 2330; the launcher opened.
    x, y = tap_point(box(66, 2260, 1014, 2400), [], 2316)
    assert x == 540 and 2260 < y < 2316


def test_a_tap_outside_the_strip_and_a_control_wholly_inside_it_are_unchanged():
    assert tap_point(box(0, 0, 1080, 2400), [], 2316) == (540, 1200)
    assert tap_point(box(66, 2320, 1014, 2400), [], 2316) == (540, 2360)
    assert tap_point(box(66, 2260, 1014, 2400), []) == (540, 2330)


def test_the_driver_reads_where_the_strip_starts():
    low = node("android.widget.Button", "[66,2260][1014,2400]", text="Save", clickable=True)
    fake = FakeAdb(dumps=[hierarchy(node("android.widget.FrameLayout", "[0,0][1080,2400]", children=low))],
                   replies={"dumpsys window displays": INSETS})
    driver = driver_with(fake)
    obs = driver.observe()
    driver.act(Action("click", "save", element=obs.elements[0].id), obs)
    tap = next(c for c in fake.shell_commands() if c.startswith("input tap"))
    assert int(tap.split()[3]) < 2316


# ----- Android's own "isn't responding" dialog over the tested app -----


APP_XML = hierarchy(node("android.widget.Button", "[40,760][1040,880]", text="More options", clickable=True))


def dialog(package="android", wait="android:id/aerr_wait"):
    rows = [node("android.widget.TextView", "[120,920][960,1000]", text="App isn't responding", package=package),
            node("android.widget.Button", "[120,1100][960,1200]", text="Close app", rid="android:id/aerr_close",
                 clickable=True, package=package),
            node("android.widget.Button", "[120,1250][960,1350]", text="Wait", rid=wait, clickable=True,
                 package=package)]
    return hierarchy(node("android.widget.FrameLayout", "[90,900][990,1500]", children="".join(rows), package=package))


def isolated(dumps, window=f"Window{{1 u0 Application Not Responding: {PKG}}}"):
    fake = FakeAdb(dumps=dumps, replies={"dumpsys window windows": window})
    driver = driver_with(fake)
    driver.isolate(setup=False)
    return fake, driver


def test_the_not_responding_dialog_of_the_tested_app_is_answered_with_wait():
    # Wallabag (both arms) and Nextcloud Files (nc-e, nc-f), 2026-12-21: this dialog ended the run as a foreign app.
    fake, driver = isolated([dialog(), APP_XML, APP_XML])
    assert [e.name for e in driver.observe().elements] == ["More options"]
    assert [c for c in fake.shell_commands() if c.startswith("input")] == ["input tap 540 1300"]  # Wait, not Close app
    assert driver.not_responding == 1


def test_another_apps_not_responding_dialog_still_stops_the_run():
    fake, driver = isolated([dialog()], window="Window{1 u0 Application Not Responding: com.other.app}")
    with pytest.raises(EnvError, match="isolation failed.*android"):
        driver.observe()
    assert not [c for c in fake.shell_commands() if c.startswith("input")]


@pytest.mark.parametrize("xml", [dialog(wait="android:id/button1"), dialog(package="com.fake.app")])
def test_any_other_foreign_window_still_stops_the_run_and_is_named(xml):
    fake, driver = isolated([xml])
    with pytest.raises(EnvError, match="isolation failed: unknown or external foreground.*(android|com.fake.app)"):
        driver.observe()
    assert not [c for c in fake.shell_commands() if c.startswith("input")]


def test_an_app_that_never_answers_stops_the_run_after_a_few_waits():
    fake, driver = isolated([dialog()])
    with pytest.raises(EnvError, match="not responding"):
        driver.observe()
    assert 1 <= len([c for c in fake.shell_commands() if c.startswith("input tap")]) <= 3


# ----- the agent's own Back on the app's first screen -----


HOME = "com.google.android.apps.nexuslauncher"


class Phone(FakeAdb):
    """A phone where Back leaves the app for `lands` and starting the app brings it to the front."""

    def __init__(self, lands=HOME):
        super().__init__()
        self.front, self.lands = PKG, lands

    def __call__(self, command, capture_output=True, timeout=None):
        joined = " ".join(command)
        if "input keyevent 4" in joined:
            self.front = self.lands
        elif "am start" in joined:
            self.front = PKG
        self.dumps = [hierarchy(node("android.widget.Button", "[40,760][1040,880]", text="More options", clickable=True,
                                     package=self.front))]
        self.replies = {"dumpsys activity activities": f"topResumedActivity=ActivityRecord{{1 u0 {self.front}/.Main t1}}",
                        "category.HOME": f"priority=0 isDefault=true\n{HOME}/.NexusLauncherActivity",
                        "category.LAUNCHER": f"priority=0\n{PKG}/.Main",
                        "-t application/pdf": "priority=0\ncom.docs/.PdfViewer",
                        "action.VIEW": "priority=0\ncom.browser/.Tab"}
        return super().__call__(command, capture_output, timeout)


def go_back(phone):
    driver = driver_with(phone)
    driver.isolate(setup=False)
    obs = driver.observe()
    driver.act(Action("back", "Back"), obs)
    return driver, obs


def test_the_app_is_opened_again_after_a_back_that_left_it():
    phone = Phone()
    driver, obs = go_back(phone)
    assert driver.observe().location.startswith(PKG + "/")
    assert driver.reopened == 1 and "left the app" in driver.left_app
    assert not [c for c in phone.shell_commands() if "input tap" in c or "force-stop" in c or "clear-task" in c]
    driver.act(Action("wait", "Wait"), obs)
    assert not driver.left_app


def test_back_into_another_app_or_too_many_times_still_stops_the_run():
    driver, _ = go_back(Phone(lands="com.other.app"))
    with pytest.raises(EnvError, match="isolation failed"):
        driver.observe()
    driver, obs = go_back(Phone())
    for _ in range(REOPENS - 1):
        driver.observe()
        driver.act(Action("back", "Back"), obs)
    driver.observe()
    driver.act(Action("back", "Back"), obs)
    with pytest.raises(EnvError, match="isolation failed"):
        driver.observe()


def test_the_home_screen_without_a_back_still_stops_the_run():
    phone = Phone()
    driver = driver_with(phone)
    driver.isolate(setup=False)
    driver.observe()
    phone.front = HOME
    with pytest.raises(EnvError, match="isolation failed"):
        driver.observe()


def test_the_windows_that_give_an_app_an_account_belong_only_to_a_site_that_names_the_other_app():
    # Nextcloud Deck #1887 (2026-12-23): Deck has no sign-in; it asks Android for the Nextcloud app's account.
    chooser, question = "android/.accounts.ChooseTypeAndAccountActivity", "com.nextcloud.client/com.owncloud.android.ui.activity.SsoGrantPermissionActivity"
    for windows, title in ((chooser, "also on screen: android"), ("android/android.accounts.ChooseTypeAndAccountActivity", ""), (question, "")):
        driver = driver_with(FakeAdb(dumps=[APP_XML]))
        driver.isolate(setup=False)
        with pytest.raises(EnvError, match="isolation failed"):
            driver._check_owner(windows, title)
        driver = driver_with(FakeAdb(dumps=[APP_XML]))
        driver._account_windows = ACCOUNT_WINDOWS[NEXTCLOUD]
        driver.isolate(setup=False)
        driver._check_owner(windows, title)
    for other in ("com.nextcloud.client/com.owncloud.android.ui.activity.FileDisplayActivity", "android/.accounts.ChooseAccountTypeActivity"):
        driver = driver_with(FakeAdb(dumps=[APP_XML]))
        driver._account_windows = ACCOUNT_WINDOWS[NEXTCLOUD]
        driver.isolate(setup=False)
        with pytest.raises(EnvError, match="isolation failed"):
            driver._check_owner(other)


@pytest.mark.parametrize("picker", [
    "com.google.android.documentsui/com.android.documentsui.picker.PickActivity",
    "com.google.android.photopicker/com.android.photopicker.MainActivity",
    "com.google.android.providers.media.module/com.android.providers.media.photopicker.PhotoPickerActivity",
    "com.android.intentresolver/.ChooserActivityLauncher"])
def test_the_phones_file_picker_belongs_only_to_a_site_that_gives_files(tmp_path, picker):
    # Trackhop #96 (2026-12-22): the app's "File" source opens Android's picker, and every run ended there. The same for the
    # photo picker with Moe Memos #399 (2026-12-23), and for the window that Talk 14.1 passes through on its way to the picker
    # (nextcloud-talk-2280, 2026-12-24).
    for files, allowed in (((tmp_path / "Library.xml",), True), ((), False)):
        driver = driver_with(FakeAdb(dumps=[APP_XML]))
        driver._files = files
        driver.isolate(setup=False)
        if allowed:
            driver._check_owner(picker)
            with pytest.raises(EnvError, match="isolation failed"):
                driver._check_owner("com.android.settings/.Settings")
        else:
            with pytest.raises(EnvError, match="isolation failed"):
                driver._check_owner(picker)
    # Koharia asks for a folder at its first start, with no files given (2026-12-29).
    driver = driver_with(FakeAdb(dumps=[APP_XML]))
    driver._file_window = True
    driver.isolate(setup=False)
    driver._check_owner(picker)


def test_an_app_that_opens_the_list_of_accounts_at_its_start_has_started():
    """nextcloud-notes-1104 (2026-12-29); only for a site that names the other app."""
    driver = driver_with(FakeAdb(dumps=[APP_XML]))
    driver._location = lambda: "android/.accounts.ChooseTypeAndAccountActivity"
    with pytest.raises(EnvError, match="is not in front"):
        driver._ensure_app_in_front()
    driver._account_windows = ACCOUNT_WINDOWS[NEXTCLOUD]
    driver._ensure_app_in_front()


def test_a_web_page_that_a_tap_opened_is_closed_and_the_app_comes_back():
    phone = Phone()
    driver = driver_with(phone)
    driver.isolate(setup=False)
    obs = driver.observe()
    for times in range(REOPENS):
        phone.front = "com.browser"
        assert driver.observe().location.startswith(PKG + "/") and driver.reopened == times + 1
        assert "browser" in driver.left_app and "am force-stop com.browser" in " ".join(phone.shell_commands())
        driver.act(Action("wait", "Wait"), obs)
        assert not driver.left_app
    assert not [c for c in phone.shell_commands() if "input tap" in c]
    # The next tap that opens a page is answered as well, and the Backs of the run have their own limit.
    phone.front = "com.browser"
    assert driver.observe().location.startswith(PKG + "/")
    driver.act(Action("back", "Back"), obs)
    assert driver.observe().location.startswith(PKG + "/") and "left the app" in driver.left_app


def test_an_app_that_opens_the_page_again_by_itself_still_stops_the_run():
    phone = Phone()
    driver = driver_with(phone)
    driver.isolate(setup=False)
    driver.observe()
    for _ in range(REOPENS):
        phone.front = "com.browser"
        driver.observe()
    phone.front = "com.browser"
    with pytest.raises(EnvError, match="isolation failed"):
        driver.observe()


def test_a_file_that_a_tap_opened_in_the_phones_viewer_is_closed_and_the_app_comes_back():
    phone = Phone()
    driver = driver_with(phone)
    driver.isolate(setup=False)
    driver.observe()
    phone.front = "com.docs"
    assert driver.observe().location.startswith(PKG + "/") and driver.reopened == 1
    assert "opened the file" in driver.left_app and "am force-stop com.docs" in " ".join(phone.shell_commands())
    phone.front = "com.other.app"  # an app that opens neither web pages nor files
    with pytest.raises(EnvError, match="isolation failed"):
        driver.observe()


def test_the_apps_of_the_run_before_are_stopped():
    from types import SimpleNamespace

    from parity.drivers.android_speed import stop_apps

    said = []
    stop_apps(SimpleNamespace(shell=lambda text, check=True: said.append(text) or "package:a.b\r\npackage:c.d_e\n"))
    assert said == ["pm list packages -3", "am force-stop a.b", "am force-stop c.d_e"]


@pytest.mark.parametrize("question, files, closed", [
    ("android/com.android.internal.app.ResolverActivity", True, True), ("com.android.intentresolver/.ChooserActivity", False, True),
    ("com.google.android.apps.docs/.app.GetContentActivity", True, True), ("com.google.android.apps.docs/.app.GetContentActivity", False, False),
    ("com.android.intentresolver/.ChooserActivity", True, False), ("android/.accounts.ChooseTypeAndAccountActivity", True, False)])
def test_the_question_which_other_app_shall_open_something_is_closed(question, files, closed):
    driver = driver_with(FakeAdb(dumps=[APP_XML]))
    driver._files = files
    driver.isolate(setup=False)
    keys = []
    driver._location, driver._key = (lambda: question), keys.append
    assert driver._close_app_choice(question) is closed
    assert keys == ([4] if closed else []) and ("nothing was chosen" in driver.left_app) is closed
    driver._location = lambda: PKG + "/.Main"  # Android went on by itself: no Back in the app
    assert driver._close_app_choice(question) is closed and len(keys) == closed
