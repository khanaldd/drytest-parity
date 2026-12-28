"""What some apps need on the phone besides themselves, made before a run's clock starts and undone after it.

`[android] timezone`: a bug that shows only in some time zones (KitchenOwl #759 needs one east of UTC).
`[android.caldav]`: calendar apps such as Etar and Fossify Calendar keep their events in Android's own calendar store
and have no server sign-in. DAVx5 joins that store with a CalDAV server, so it is installed fresh, signed in to the
test account and given the run's calendar. Both APK runs and the control with the fixed app get exactly the same.
A task app such as jtx Board is filled by DAVx5 in the same way, with task lists in place of the calendar, and Android's own
contacts store with an address book, for contacts apps such as Simple Contacts.
`[android.nextcloud]`: Nextcloud's smaller apps, such as Deck, take the account of the Nextcloud app. That app is installed fresh
and signed in with its own sign-in link; choosing the account in the tested app is part of the run (ACCOUNT_WINDOWS in android.py).
"""

from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from typing import Any

from ..errors import EnvError
from .android import NEXTCLOUD, Adb, quote_for_device_shell
from .android_device import ZONE_NOTE, expand_path, path_for, restore_zone, zone_of

DAVX5 = "at.bitfire.davdroid"
# The apps DAVx5 can keep tasks in. It fills only one of them, jtx Board before the others.
TASK_APPS = ("at.techbee.jtx", "org.tasks", "org.dmfs.tasks")
_STORE = "content://com.android.calendar/calendars"
_DUMP = "/data/local/tmp/parity-setup.xml"


def nodes(xml: str) -> list[tuple[str, tuple[int, int, int, int]]]:
    """(text or description, bounds) of everything labelled on the screen, in the order of the layout."""
    start = xml.find("<hierarchy")
    try:
        root = ET.fromstring(xml[start:xml.rfind(">") + 1]) if start >= 0 else None
    except ET.ParseError:
        root = None
    found = []
    for node in root.iter("node") if root is not None else ():
        box = [int(n) for n in re.findall(r"-?\d+", node.get("bounds", ""))]
        for label in (node.get("text"), node.get("content-desc")):
            if label and len(box) == 4:
                found.append((label, (box[0], box[1], box[2], box[3])))
    return found


class PhoneSetup:
    def __init__(self, adb: Adb, android: Any, log: Callable[[str], None], *, calendar: str = "", username: str = "",
                 password: str = "", task_lists: tuple[str, ...] = (), address_books: tuple[str, ...] = (), sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._adb, self._android, self._log = adb, android, log
        self._calendar, self._username, self._password = calendar, username, password
        self._task_lists, self._address_books = task_lists, address_books
        self._sleep, self._clock = sleep, clock

    @property
    def fills_the_app(self) -> bool:
        """The tested app itself holds what this setup brings (a task app's synchronised lists, or the Nextcloud app's own
        account): the setup empties the app first, and it must not be emptied again afterwards. Both app runs of jtx-1815
        started without their lists (2026-12-23)."""
        return bool(self._task_lists) or self._signs_in_the_app

    @property
    def _signs_in_the_app(self) -> bool:
        """The tested app is the Nextcloud app itself. From 3.34 on it signs in through Chrome, outside of the app: a run
        would end there, so the setup signs it in, by the same link as for Deck (nextcloud-16039, 2026-12-24)."""
        return self._android.nextcloud is not None and self._android.package == NEXTCLOUD

    def start(self) -> None:
        if self._android.timezone:
            self._set_zone(self._android.timezone)
        if self._android.caldav is not None:
            self._add_calendar_account()
        if self._android.nextcloud is not None:
            self._add_nextcloud_account()

    def stop(self) -> None:
        restore_zone(self._adb)
        if self._android.caldav is not None:
            self._adb.run("uninstall", DAVX5, timeout=120, check=False)
        if self._android.nextcloud is not None and not self._signs_in_the_app:
            self._adb.run("uninstall", NEXTCLOUD, timeout=120, check=False)

    # ----- time zone -----

    def _set_zone(self, zone: str) -> None:
        own = zone_of(self._adb)
        if own == zone:
            return
        self._adb.shell(f"echo {quote_for_device_shell(own)} > {ZONE_NOTE}")
        self._adb.shell(f"cmd alarm set-timezone {quote_for_device_shell(zone)}", check=False)
        if zone_of(self._adb) != zone:
            raise EnvError(f"the phone's time zone could not be set to {zone} (it is {zone_of(self._adb) or 'unknown'})")
        self._log(f"  the phone's time zone is {zone} for this run (its own is {own})")

    def _install(self, package: str, name: str, wanted: Any, purpose: str) -> None:
        """The app at exactly the version the site names, without anything an earlier run left in it."""
        apk = expand_path(wanted.apk)
        if not apk.is_file():
            raise EnvError(f"{name} is needed for {purpose}, and its APK is missing: {apk} ({wanted.apk_url})")
        self._adb.run("uninstall", package, timeout=120, check=False)  # removes its account and its data as well
        output = self._adb.run("install", "-g", path_for(self._android.adb, apk), timeout=300, check=False)
        found = re.search(r"versionCode=(\d+)", self._adb.shell(f"dumpsys package {package}", check=False))
        if not found or int(found[1]) != wanted.version_code:
            raise EnvError(f"{name} {wanted.version_code} could not be installed: {output.strip()[-200:]}")

    # ----- the account of the Nextcloud app -----

    def _add_nextcloud_account(self) -> None:
        nextcloud = self._android.nextcloud
        self._install(NEXTCLOUD, "the Nextcloud app", nextcloud, "this app's account")
        link = f"nc://login/server:{nextcloud.url}&user:{self._username}&password:{self._password}"
        # Never raised or logged with its command: the link holds the password.
        self._adb.shell(f"am start -W -a android.intent.action.VIEW -d {quote_for_device_shell(link)} {NEXTCLOUD}", timeout=60, check=False)
        account = f"Account {{name={self._username}@{nextcloud.url.split('://', 1)[-1].rstrip('/')}, type=nextcloud}}"
        deadline = self._clock() + 60
        while account not in self._adb.shell("dumpsys account", check=False):
            if self._clock() >= deadline:
                raise EnvError("the Nextcloud app did not sign in to the test server within 60 s")
            self._sleep(1.0)
        self._adb.shell("input keyevent KEYCODE_HOME", check=False)
        self._log("  the Nextcloud app is installed fresh and signed in to the test server")

    # ----- the calendar account -----

    def _add_calendar_account(self) -> None:
        caldav = self._android.caldav
        # The helper of a run that was killed keeps Android's only UI automation, and no screen could be read here: both
        # tries of Fossify #641 waited 60 s for a sign-in page that was there (2026-12-22).
        self._adb.run("shell", "pkill -f '[P]arityAgent'", check=False)
        # Events of earlier runs stay in Android's calendar store when the calendar app is removed.
        self._adb.shell("pm clear com.android.providers.calendar", check=False)
        if self._address_books or self._calendar:  # contacts of earlier runs kept on the phone itself; a calendar app shows their birthdays
            self._adb.shell("pm clear com.android.providers.contacts", check=False)
        if self.fills_the_app:
            self._adb.shell(f"pm clear {self._android.package}")
        if self._task_lists:
            # jtx Board of an earlier test took the lists of Tasks.org, which then opened without them (tasks-1672, 2026-12-24).
            for app in TASK_APPS:
                if app != self._android.package:
                    self._adb.run("uninstall", app, timeout=120, check=False)
        self._install(DAVX5, "DAVx5", caldav, "this app's calendars")
        self._adb.shell(f"dumpsys deviceidle whitelist +{DAVX5}", check=False)
        self._adb.shell(f"am start -W -n {DAVX5}/.ui.setup.LoginActivity --es url {quote_for_device_shell(caldav.url)} "
                        f"--es username {quote_for_device_shell(self._username)}", timeout=60, check=False)
        self._wait_for("Login with URL and user name")
        self._tap("Continue")
        self._tap("Password")
        self._sleep(1.0)
        # Never raised with its command: the command holds the password.
        self._adb.shell(f"input text {quote_for_device_shell(self._password)}", check=False)
        self._tap("Login")
        self._tap("Finish")
        self._wait_for("Synchronize now")
        if self._address_books:
            self._tap("CardDAV")  # the account's page opens on the calendars when the server has some (contacts-182, 2026-12-24)
        for name in self._task_lists or self._address_books or (self._calendar,):
            self._switch_on(name)
        self._tap("Synchronize now")
        for name in self._task_lists or self._address_books:
            self._wait_until_synchronised(name)
        deadline = self._clock() + 60
        while self._calendar and not self._in_store(self._calendar):
            if self._clock() >= deadline:
                raise EnvError(f"DAVx5 did not bring the calendar '{self._calendar}' to the phone within 60 s")
            self._sleep(2.0)
        self._adb.shell("input keyevent KEYCODE_HOME", check=False)
        what = (f"the task lists {', '.join(self._task_lists)}" if self._task_lists else f"the address book {', '.join(self._address_books)}"
                if self._address_books else f"the calendar '{self._calendar}'")
        self._log(f"  DAVx5 is installed fresh and syncs {what} with the test server")

    def _screen(self) -> list[tuple[str, tuple[int, int, int, int]]]:
        self._adb.shell(f"uiautomator dump {_DUMP} >/dev/null 2>&1", timeout=40, check=False)
        return nodes(self._adb.shell(f"cat {_DUMP}; rm -f {_DUMP}", check=False))

    def _wait_for(self, label: str, *, starts: str = "", limit_s: float = 60) -> tuple[int, int, int, int]:
        """The place of this label, or of one that starts so, where another version words the rest differently."""
        deadline = self._clock() + limit_s
        while True:
            seen = self._screen()
            for text, box in seen:
                if text == label or (starts and text.startswith(starts)):
                    return box
            if self._clock() >= deadline:
                there = " | ".join(text[:40] for text, _ in seen[:15]) or "nothing that has a label"
                raise EnvError(f"setting up DAVx5: '{label}' did not appear within {int(limit_s)} s; the screen shows: {there}")
            self._sleep(1.0)

    def _press(self, box: tuple[int, int, int, int]) -> None:
        self._adb.shell(f"input tap {(box[0] + box[2]) // 2} {(box[1] + box[3]) // 2}")

    def _tap(self, label: str) -> None:
        self._press(self._wait_for(label))

    def _switch_on(self, calendar: str) -> None:
        """The switch on the calendar's own row."""
        name = self._wait_for(calendar)
        middle = (name[1] + name[3]) / 2
        switches = [box for text, box in self._screen()
                    if text == "synchronize this collection" and box[1] <= middle <= box[3]]
        if len(switches) != 1:
            raise EnvError(f"setting up DAVx5: the calendar '{calendar}' has no switch of its own")
        self._press(switches[0])
        self._sleep(1.0)

    def _wait_until_synchronised(self, name: str) -> None:
        """Until DAVx5's own page of the list says when it was last synchronised. Tasks are kept by the task app itself, where
        only DAVx5 may read them, and an empty address book leaves nothing in the phone's contacts; DAVx5 was installed a moment
        ago, so any time given there is from this setup."""
        self._tap(name)
        # DAVx5 4.4 names the app that keeps the tasks in the brackets: jtx Board 2.09 takes no newer DAVx5 (jtx-1583, 2026-12-24).
        self._wait_for("Last sync (contacts)" if self._address_books else "Last sync (tasks)", starts="Last sync (")
        self._tap("Navigate up")

    def _in_store(self, calendar: str) -> bool:
        rows = self._adb.shell(f"content query --uri {_STORE} --projection account_type:calendar_displayName:sync_events",
                               check=False)
        return any("account_type=bitfire.at.davdroid" in row and f"calendar_displayName={calendar}, sync_events=1" in row
                   for row in rows.splitlines())
