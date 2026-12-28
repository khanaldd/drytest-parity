"""The phone setup some apps need before a run: DAVx5 with the test calendar, and a time zone."""

import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from parity.config import CaldavConfig, NextcloudConfig, load_config
from parity.drivers.android import NEXTCLOUD
from parity.drivers.android_device import ZONE_NOTE, restore_zone
from parity.drivers.android_setup import DAVX5, PhoneSetup, nodes
from parity.errors import ConfigError, EnvError


def screen(*rows):
    return "<?xml version='1.0'?><hierarchy>" + "".join(
        f'<node text="{text}" content-desc="{desc}" bounds="[{x1},{y1}][{x2},{y2}]"/>'
        for text, desc, (x1, y1, x2, y2) in rows) + "</hierarchy>"


# DAVx5 4.5.9's own screens on the emulator, 2026-12-22.
LOGIN = screen(("Login with URL and user name", "", (147, 410, 1059, 473)), ("Continue", "", (95, 2212, 242, 2265)))
PASSWORD = screen(("tester", "", (21, 809, 1059, 977)), ("Password", "", (158, 1040, 356, 1103)),
                  ("Login", "", (95, 1392, 186, 1445)))
NAME = screen(("Account name", "", (63, 252, 275, 294)), ("Finish", "", (95, 2212, 195, 2265)))
ACCOUNT = screen(("Contact birthdays", "", (63, 895, 420, 958)), ("", "synchronize this collection", (901, 884, 1038, 968)),
                 ("Personal", "", (63, 1192, 241, 1255)), ("", "synchronize this collection", (901, 1181, 1038, 1265)),
                 ("", "Synchronize now", (612, 2190, 675, 2253)))


class Phone:
    """Answers adb as the emulator did, screen after screen."""

    def __init__(self, version="405090005", synced=True):
        self.commands, self.zone, self.note = [], "America/New_York", ""
        self.version, self.synced, self.now = version, synced, LOGIN

    def run(self, *args, timeout=30, check=True):
        self.commands.append(" ".join(args))
        return "Success"

    def shell(self, command, timeout=30, check=True):
        self.commands.append(command)
        if command.startswith("cat /data/local/tmp/parity-setup.xml"):
            return self.now
        if command.startswith("input tap"):
            x, y = map(int, command.split()[2:])
            self.now = {(168, 2238): PASSWORD, (140, 1418): NAME, (145, 2238): ACCOUNT}.get((x, y), self.now)
        if command.startswith("dumpsys package"):
            return f"    versionCode={self.version} minSdk=24"
        if command.startswith("content query"):
            return "Row: 0 account_type=bitfire.at.davdroid, calendar_displayName=Personal, sync_events=1" if self.synced else ""
        if command == "getprop persist.sys.timezone":
            return self.zone + "\n"
        if command.startswith("cmd alarm set-timezone"):
            self.zone = command.split()[-1].strip("'")
        if command.startswith("echo"):
            self.note = command.split("'")[1]
        if command.startswith(f"cat {ZONE_NOTE}"):
            return self.note
        if command.startswith(f"rm -f {ZONE_NOTE}"):
            self.note = ""
        return ""


def make(phone, tmp_path, *, caldav=True, timezone=""):
    apk = tmp_path / "davx5.apk"
    apk.write_bytes(b"PK")
    config = CaldavConfig(url="http://10.0.2.2:9239/remote.php/dav/", calendar="Personal", apk=str(apk),
                          version_code=405090005) if caldav else None
    time_now = [0.0]
    return PhoneSetup(phone, SimpleNamespace(timezone=timezone, caldav=config, nextcloud=None, adb="adb", package="at.techbee.jtx"), lambda _: None,
                      calendar="Personal", username="tester", password="s3cret",
                      sleep=lambda s: time_now.__setitem__(0, time_now[0] + s), clock=lambda: time_now[0])


def test_calendar_account_is_made_from_nothing_and_only_the_named_calendar_is_switched_on(tmp_path):
    phone = Phone()
    setup = make(phone, tmp_path)
    setup.start()
    order = [phone.commands.index(c) for c in ("pm clear com.android.providers.calendar", f"uninstall {DAVX5}")]
    assert order == sorted(order) and any(c.startswith("install -g") for c in phone.commands)
    assert "input tap 969 1223" in phone.commands  # the switch on Personal's row
    assert "input tap 969 926" not in phone.commands  # not Contact birthdays
    setup.stop()
    assert phone.commands[-1] == f"uninstall {DAVX5}"


def test_a_helper_left_by_a_killed_run_is_gone_before_the_first_screen_is_read(tmp_path):
    phone = Phone()
    make(phone, tmp_path).start()
    gone = next(i for i, c in enumerate(phone.commands) if "pkill" in c and "arityAgent" in c)
    assert gone < next(i for i, c in enumerate(phone.commands) if "uiautomator dump" in c)


def test_a_calendar_that_never_arrives_or_another_version_ends_the_setup_without_naming_the_password(tmp_path):
    for phone, words in ((Phone(synced=False), "did not bring the calendar"), (Phone(version="1"), "could not be installed")):
        with pytest.raises(EnvError, match=words) as failed:
            make(phone, tmp_path).start()
        assert "s3cret" not in str(failed.value)


def test_time_zone_is_set_for_the_run_and_given_back_even_after_a_stopped_run(tmp_path):
    phone = Phone()
    setup = make(phone, tmp_path, caldav=False, timezone="Europe/Amsterdam")
    setup.start()
    assert (phone.zone, phone.note) == ("Europe/Amsterdam", "America/New_York")
    setup.stop()
    assert (phone.zone, phone.note) == ("America/New_York", "")
    assert not any(DAVX5 in c for c in phone.commands)
    setup.start()  # this run is stopped before its end; the next run's preparation gives the zone back
    restore_zone(phone)
    assert (phone.zone, phone.note) == ("America/New_York", "")


def test_unreadable_screen_has_no_nodes():
    assert nodes("ERROR: could not get idle state") == [] and nodes("<hierarchy><node") == []


def test_a_new_server_key_is_asked_for_again_while_a_helper_container_still_starts():
    from parity.dockersites import Servers

    servers = object.__new__(Servers)
    replies, waits = [False, False, True], []
    servers.token_works = lambda service, token: replies.pop(0)
    servers._sleep = waits.append
    assert servers._token_accepted_soon(None, "key") and waits == [2.0, 2.0]
    servers.token_works = lambda service, token: False
    waits.clear()
    assert not servers._token_accepted_soon(None, "key") and len(waits) == 14


# ----- a task app (jtx Board): DAVx5 fills its lists, and the app keeps them where only DAVx5 can read them -----

SWITCH = "synchronize this collection"
LISTS = screen(("CalDAV", "", (208, 358, 332, 411)), ("parity-dst", "", (63, 538, 260, 601)), ("", SWITCH, (901, 527, 1038, 611)),
               ("parity-src", "", (63, 835, 259, 898)), ("", SWITCH, (901, 824, 1038, 908)), ("Personal", "", (63, 1132, 241, 1195)),
               ("", SWITCH, (901, 1121, 1038, 1205)), ("", "Synchronize now", (612, 2190, 675, 2253)))
ONE_LIST = (("Synchronization", "", (137, 378, 448, 441)), ("", "Navigate up", (43, 116, 106, 179)))
SYNCED = screen(*ONE_LIST, ("Last sync (tasks)", "", (137, 1050, 470, 1113)), ("Dec 23, 2026 8:14:08 PM", "", (137, 1113, 635, 1176)))


class TaskPhone(Phone):
    """DAVx5 with jtx Board on the phone: the account's page lists the task lists, and each has a page of its own."""

    def shell(self, command, timeout=30, check=True):
        answer = super().shell(command, timeout, check)
        if self.now is ACCOUNT:
            self.now = LISTS
        elif command.startswith("input tap") and self.now is LISTS and int(command.split()[2]) < 200:
            self.now = SYNCED if self.synced else screen(*ONE_LIST)
        elif command == "input tap 74 147":
            self.now = LISTS
        return answer


def task_setup(phone, tmp_path):
    setup = make(phone, tmp_path)
    setup._calendar, setup._task_lists = "", ("parity-src", "parity-dst")
    return setup


def test_a_task_apps_lists_are_switched_on_and_waited_for_on_davx5s_own_pages(tmp_path):
    phone = TaskPhone()
    task_setup(phone, tmp_path).start()
    taps = [c for c in phone.commands if c.startswith("input tap")]
    # Both switches, never Personal's; then the round of all lists; then each list's page and back.
    assert taps[-7:] == ["input tap 969 866", "input tap 969 569", "input tap 643 2221", "input tap 161 866", "input tap 74 147",
                         "input tap 161 569", "input tap 74 147"]
    assert not any(c.startswith("content query") for c in phone.commands)  # Android's calendar store knows no tasks


def test_a_task_app_is_emptied_before_it_is_filled_and_not_again_afterwards(tmp_path):
    """Both app runs of jtx-1815 found no lists: the run emptied the app after DAVx5 had filled it (2026-12-23)."""
    phone = TaskPhone()
    setup = task_setup(phone, tmp_path)
    setup.start()
    assert setup.fills_the_app
    assert phone.commands.count("pm clear at.techbee.jtx") == 1
    assert phone.commands.index("pm clear at.techbee.jtx") < next(i for i, c in enumerate(phone.commands) if "install -g" in c)
    calendar = Phone()
    other = make(calendar, tmp_path)  # a calendar app: Android's store keeps the events, the run empties the app as before
    other.start()
    assert not other.fills_the_app and not any(c.startswith("pm clear at.techbee") for c in calendar.commands)


def test_a_task_app_of_an_earlier_test_cannot_take_the_lists(tmp_path):
    """jtx Board was still on the phone, DAVx5 prefers it, and Tasks.org opened without its list (tasks-1672, 2026-12-24)."""
    phone = TaskPhone()
    setup = task_setup(phone, tmp_path)
    setup.start()
    gone = [c.split()[-1] for c in phone.commands if c.startswith("uninstall")]
    assert {"org.tasks", "org.dmfs.tasks"} <= set(gone) and "at.techbee.jtx" not in gone  # never the tested app itself
    calendar = Phone()
    make(calendar, tmp_path).start()  # a calendar app has nothing to do with them
    assert not any("org.tasks" in c for c in calendar.commands)


@pytest.mark.parametrize("app", ["jtx Board", "Tasks.org", "Tasks"])
def test_an_older_davx5_names_the_task_app_in_its_last_sync(tmp_path, monkeypatch, app):
    # DAVx5 4.4.3.2 with jtx Board 2.09.01, which DAVx5 4.5.9 calls too old (jtx-1583, 2026-12-24)
    monkeypatch.setitem(globals(), "SYNCED", screen(*ONE_LIST, (f"Last sync ({app})", "", (137, 1050, 536, 1113))))
    phone = TaskPhone()
    task_setup(phone, tmp_path).start()
    assert phone.now is LISTS


def test_a_task_list_that_davx5_never_synchronised_ends_the_setup(tmp_path):
    with pytest.raises(EnvError, match=r"'Last sync \(tasks\)' did not appear"):
        task_setup(TaskPhone(synced=False), tmp_path).start()


# ----- a contacts app (Simple Contacts): DAVx5 fills an address book of Android's own contacts store -----

CALENDARS = screen(("CalDAV", "", (208, 358, 332, 411)), ("CardDAV", "", (708, 358, 872, 411)), ("Personal", "", (63, 538, 241, 601)),
                   ("", SWITCH, (901, 527, 1038, 611)), ("", "Synchronize now", (612, 2190, 675, 2253)))


class BookPhone(TaskPhone):
    """The account's page opens on its calendars; the address books are on the tab CardDAV."""

    def shell(self, command, timeout=30, check=True):
        answer = super().shell(command, timeout, check)
        if command == "input tap 790 384":
            self.now = LISTS
        elif self.now is LISTS and "input tap 790 384" not in self.commands:
            self.now = CALENDARS
        return answer


def book_setup(phone, tmp_path):
    setup = make(phone, tmp_path)
    setup._calendar, setup._address_books = "", ("parity-src",)
    return setup


def test_an_address_book_is_switched_on_and_waited_for_even_when_it_is_empty(tmp_path, monkeypatch):
    monkeypatch.setitem(globals(), "SYNCED", screen(*ONE_LIST, ("Last sync (contacts)", "", (137, 1050, 536, 1113))))
    phone = BookPhone()
    setup = book_setup(phone, tmp_path)
    setup.start()
    # Contacts of earlier runs are gone before DAVx5 comes; the book is found by DAVx5's own page, not by the contacts in it.
    assert phone.commands.index("pm clear com.android.providers.contacts") < next(
        i for i, c in enumerate(phone.commands) if "install -g" in c)
    assert [c for c in phone.commands if c.startswith("input tap")][-5:] == ["input tap 790 384", "input tap 969 866", "input tap 643 2221",
                                                                            "input tap 161 866", "input tap 74 147"]
    assert not any(c.startswith("content query") for c in phone.commands)
    # Android keeps the contacts, not the app: the run may empty the app afterwards, as for a calendar app.
    assert not setup.fills_the_app and not any(c.startswith("pm clear at.techbee") for c in phone.commands)


def test_contacts_are_cleared_for_a_calendar_app_too_but_not_for_a_task_app(tmp_path):
    for phone, setup, cleared in ((Phone(), make, True), (TaskPhone(), task_setup, False)):  # a calendar app can show the contacts' birthdays
        setup(phone, tmp_path).start()
        assert ("pm clear com.android.providers.contacts" in phone.commands) is cleared


def test_an_address_book_that_davx5_never_synchronised_ends_the_setup(tmp_path):
    with pytest.raises(EnvError, match=r"'Last sync \(contacts\)' did not appear"):
        book_setup(BookPhone(synced=False), tmp_path).start()


# ----- the Nextcloud app's account (Deck) -----


class NextcloudPhone(Phone):
    def __init__(self, signs_in=True):
        super().__init__(version="30340190")
        self.signs_in, self.accounts = signs_in, "Account {name=tester@10.0.2.2:9999, type=nextcloud}"

    def shell(self, command, timeout=30, check=True):
        if command.startswith("am start") and "nc://login/" in command and self.signs_in:
            self.accounts += "\nAccount {name=tester@10.0.2.2:12400, type=nextcloud}"
        if command == "dumpsys account":
            self.commands.append(command)
            return self.accounts
        return super().shell(command, timeout, check)


def nextcloud_setup(phone, tmp_path, said):
    apk = tmp_path / "nextcloud.apk"
    apk.write_bytes(b"PK")
    setup = make(phone, tmp_path, caldav=False)
    setup._android.nextcloud = NextcloudConfig(url="http://10.0.2.2:12400", apk=str(apk), version_code=30340190)
    setup._log = said.append
    return setup


def test_the_nextcloud_app_is_installed_fresh_signed_in_and_removed_after_the_run(tmp_path):
    phone, said = NextcloudPhone(), []
    setup = nextcloud_setup(phone, tmp_path, said)
    setup.start()
    removed, installed, opened = (next(i for i, c in enumerate(phone.commands) if words in c)
                                  for words in (f"uninstall {NEXTCLOUD}", "install -g", "nc://login/"))
    assert removed < installed < opened
    assert "server:http://10.0.2.2:12400&user:tester&password:s3cret" in phone.commands[opened] and phone.commands[opened].endswith(NEXTCLOUD)
    assert "s3cret" not in " ".join(said)
    setup.stop()
    assert phone.commands[-1] == f"uninstall {NEXTCLOUD}"


def test_the_nextcloud_app_itself_is_signed_in_not_emptied_and_stays_after_the_run(tmp_path):
    # nextcloud-16039 (2026-12-24): 3.34.1 signs in through Chrome, where a run would end. The app under test is the one signed in.
    phone = NextcloudPhone()
    setup = nextcloud_setup(phone, tmp_path, [])
    assert not setup.fills_the_app  # Deck: its account is in another app, so Deck itself is still emptied before the run
    setup._android.package = NEXTCLOUD
    assert setup.fills_the_app
    setup.start()
    assert any("nc://login/" in command for command in phone.commands)
    phone.commands.clear()
    setup.stop()
    assert not any("uninstall" in command for command in phone.commands)


def test_a_nextcloud_app_that_does_not_sign_in_ends_the_setup_without_naming_the_password(tmp_path):
    with pytest.raises(EnvError, match="did not sign in") as failed:  # an account at another server does not count
        nextcloud_setup(NextcloudPhone(signs_in=False), tmp_path, []).start()
    assert "s3cret" not in str(failed.value)


def test_the_settings_name_a_calendar_or_task_lists_and_the_account_app(tmp_path):
    root = Path(__file__).resolve().parents[1] / "config"
    own = load_config(root / "nextcloud-16039").service.android
    assert own.package == NEXTCLOUD and own.nextcloud.version_code == own.version_code and own.nextcloud.apk == own.apk
    jtx, deck, etar = (load_config(root / name).service.android for name in ("jtx-1815", "nextcloud-deck-1887", "etar-2197"))
    assert jtx.caldav.task_lists == ("parity-src", "parity-dst") and not jtx.caldav.calendar and jtx.nextcloud is None
    assert deck.nextcloud.version_code == 30340190 and deck.caldav is None
    assert etar.caldav.calendar and not etar.caldav.task_lists and etar.nextcloud is None
    site = tmp_path / "jtx-1815"
    shutil.copytree(root / "jtx-1815", site)
    text = (site / "service.toml").read_text(encoding="utf-8")
    (site / "service.toml").write_text(text.replace('task_lists = ["parity-src", "parity-dst"]\n', 'address_books = ["Contacts"]\n'),
                                       encoding="utf-8")
    books = load_config(site).service.android.caldav
    assert books.address_books == ("Contacts",) and not books.task_lists and not books.calendar
    for lists in ("", 'calendar = "Personal"\ntask_lists = ["parity-src"]\n',
                  'address_books = ["Contacts"]\ntask_lists = ["parity-src"]\n'):  # neither, and two of the three
        (site / "service.toml").write_text(text.replace('task_lists = ["parity-src", "parity-dst"]\n', lists), encoding="utf-8")
        with pytest.raises(ConfigError, match="either 'calendar'"):
            load_config(site)


def test_a_recipe_waits_for_a_helper_container_that_still_drops_connections(monkeypatch):
    """collect-3033's adapter was asked while it started, and the dropped connection ended the set-up (2026-12-24)."""
    from parity import dockersites

    clock = [0.0]
    monkeypatch.setattr(dockersites.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(dockersites.time, "sleep", lambda seconds: clock.__setitem__(0, clock[0] + seconds))
    answers = [EnvError("Remote end closed connection"), (502, None), (200, None)]

    def http(method, url, headers):
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, EnvError):
            raise answer
        return answer

    ctx = dockersites.SiteContext(name="x", base_url="", username="", email="", password="", log=print, compose=None, http=http)
    ctx.wait_for("http://127.0.0.1:1/up")
    assert clock[0] == 4.0
    answers[:] = [EnvError("refused")]
    with pytest.raises(EnvError, match="did not answer within 10 s .refused."):
        ctx.wait_for("http://127.0.0.1:1/up", 10)
