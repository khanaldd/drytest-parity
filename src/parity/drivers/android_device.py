"""Getting the Android device ready before a run.

  1. Find the device. If none is connected and [android] avd names a virtual device,
     check that it exists and start the emulator, detached, so it keeps running
     after the tool exits. An emulator that has exited (crashed) can stay in adb's
     list as 'offline' for minutes; it is recognised by its console not answering,
     and a new one is started.
  2. Wait until Android has finished booting and its package manager answers. If the
     emulator this tool started exits during start-up, it is started once more.
  3. Install the app under test from [android] apk if it is missing. An app that comes
     only from the Play Store (store_wait_s > 0): open its Play Store page on the device
     and wait until a person has tapped Install.
  4. Switch the three animation scales off, so screens settle quickly, and switch
     Android's "show taps" on, so a person watching sees where each tap lands.

Every step checks its result and stops with a message that says what to do.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import AndroidConfig
from ..errors import EnvError
from ..runs import host_name
from .android import Adb

STORE = "com.android.vending"
OLD_APP_NOTICE_OFF = "debug.wm.disable_deprecated_target_sdk_dialog"
ANIMATION_SCALES = ("window_animation_scale", "transition_animation_scale", "animator_duration_scale")
# -no-snapshot: boot from scratch and never save or restore the automatic "quick boot" snapshot.
# On a loaded Windows PC the restored guest sometimes never resumed (adb "offline", no taps
# accepted, so every run failed), while a cold boot always came up (about a minute).
# PARITY_EMULATOR_ARGS adds what a computer without a screen needs (GitHub Actions: "-no-window -no-audio ...").
EMULATOR_ARGS = ("-no-snapshot", "-netdelay", "none", "-netspeed", "full",
                 *os.environ.get("PARITY_EMULATOR_ARGS", "").split())
# A second start covers an emulator that exits at once because a crashed one
# still holds the virtual device for a few seconds.
EMULATOR_START_ATTEMPTS = 2

# Starts the emulator; returns the process (anything with poll()), or None if it cannot be watched.
Launcher = Callable[[list[str], Path], Any]
Runner = Callable[..., Any]


INSTALL_ATTEMPTS = 3
INSTALL_PAUSE_S = 10.0


@dataclass(frozen=True)
class DeviceReport:
    serial: str
    started_emulator: bool
    android: str
    app_version: str
    installed_app: bool
    changed_animations: tuple[str, ...]


def parse_devices(output: str) -> list[tuple[str, str]]:
    """(serial, state) pairs from `adb devices`."""
    devices = []
    for line in output.splitlines():
        line = line.strip()
        if not line or line.startswith(("List of devices", "*")):
            continue
        parts = line.split()
        if len(parts) >= 2:
            devices.append((parts[0], parts[1]))
    return devices


_PERCENT_VAR = re.compile(r"%([A-Za-z_][A-Za-z0-9_]*)%")


ZONE_NOTE = "/data/local/tmp/parity-timezone"  # the phone's own time zone, kept while a run uses another one


def zone_of(adb: Any) -> str:
    return str(adb.shell("getprop persist.sys.timezone", check=False)).strip()


def restore_zone(adb: Any) -> None:
    """Give the phone its own time zone back, also after a run that was stopped before its end."""
    own = str(adb.shell(f"cat {ZONE_NOTE} 2>/dev/null", check=False)).strip()
    if re.fullmatch(r"[A-Za-z]+(/[A-Za-z0-9_+\-]+)+|UTC|GMT", own):
        adb.shell(f"cmd alarm set-timezone {own}", check=False)
        if zone_of(adb) == own:
            adb.shell(f"rm -f {ZONE_NOTE}", check=False)


def expand_path(raw: str) -> Path:
    """A path from the config: %VARS% and $VARS (on every platform) and ~ are expanded."""
    expanded = _PERCENT_VAR.sub(lambda match: os.environ.get(match.group(1), match.group(0)), raw)
    return Path(os.path.expandvars(os.path.expanduser(expanded)))


def is_windows_program(program: str, host: str | None = None) -> bool:
    """True in WSL when `program` is a Windows .exe used through interop (Windows' adb, for example)."""
    if (host or host_name()) != "wsl":
        return False
    found = shutil.which(program) or program
    return os.path.realpath(found).lower().endswith(".exe")


def path_for(program: str, path: Path, runner: Runner = subprocess.run, host: str | None = None) -> str:
    """A path as `program` needs it: a Windows program run from WSL needs C:\\... instead of /mnt/c/...."""
    if is_windows_program(program, host):
        result = runner(["wslpath", "-w", str(path)], capture_output=True, timeout=30)
        output = result.stdout.decode("utf-8", errors="replace") if isinstance(result.stdout, bytes) else result.stdout
        if result.returncode == 0 and output and output.strip():
            return output.strip()
    return str(path)


def launch_detached(command: list[str], log_path: Path) -> subprocess.Popen[bytes]:
    """Start a program that must keep running after this tool exits, and return its process."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("ab") as log:
        options: dict[str, Any] = {"stdout": log, "stderr": subprocess.STDOUT, "stdin": subprocess.DEVNULL}
        try:
            if sys.platform == "win32":
                flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
                try:
                    # Leave the job object of the calling terminal too, if it allows that,
                    # so closing the terminal does not close the emulator.
                    return subprocess.Popen(
                        command, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **options
                    )
                except PermissionError:
                    return subprocess.Popen(command, creationflags=flags, **options)
            return subprocess.Popen(command, start_new_session=True, **options)
        except FileNotFoundError as exc:
            raise EnvError(
                f"the emulator program was not found ({command[0]}); set [android] emulator in service.toml "
                "to its full path (Windows: %LOCALAPPDATA%\\Android\\Sdk\\emulator\\emulator.exe)"
            ) from exc


def list_avds(emulator: str, runner: Runner = subprocess.run) -> list[str]:
    try:
        result = runner([emulator, "-list-avds"], capture_output=True, timeout=60)
    except FileNotFoundError as exc:
        raise EnvError(f"the emulator program was not found ({emulator}); set [android] emulator in service.toml") from exc
    except subprocess.TimeoutExpired as exc:
        raise EnvError("listing the virtual devices timed out") from exc
    output = result.stdout.decode("utf-8", errors="replace") if isinstance(result.stdout, bytes) else result.stdout
    # The emulator prints log lines (starting with INFO, WARNING, ...) next to the names.
    return [line.strip() for line in (output or "").splitlines()
            if line.strip() and " " not in line.strip() and not line.startswith(("INFO", "WARNING", "ERROR"))]


def _fetch_bytes(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "parity-test-tool"})  # noqa: S310
    with urllib.request.urlopen(request, timeout=300) as response:  # noqa: S310 - https only (config check)
        return bytes(response.read())


class DevicePreparer:
    def __init__(
        self,
        adb: Adb,
        android: AndroidConfig,
        log: Callable[[str], None],
        *,
        emulator_log: Path,
        launcher: Launcher = launch_detached,
        runner: Runner = subprocess.run,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        store_wait_s: float = 0,
        fetch: Callable[[str], bytes] | None = None,
        fresh: bool = False,
    ) -> None:
        self._fresh = fresh  # install the app again even when the wanted version is there
        self._adb = adb
        self._android = android
        self._store_wait_s = store_wait_s  # how long to wait for a Play Store install (0: do not offer one)
        self._fetch = fetch or _fetch_bytes
        self._log = log
        self._emulator_log = emulator_log
        self._launcher = launcher
        self._runner = runner
        self._sleep = sleep
        self._clock = clock
        self._emulator: Any = None  # the emulator process this preparer started, if any
        self._starts = 0

    # ----- the whole sequence -----

    def prepare(self) -> DeviceReport:
        started = self._ensure_device()
        serial = self._wait_until_ready()
        if self._fresh:
            # Apps of earlier tests stay cached and take the memory the tested app needs.
            self._adb.shell("am kill-all", check=False)
            # kill-all spares an app with a running service: Ultrasonic played on for hours after its own run
            # (2026-12-22). Apps the phone came with are left alone.
            for line in self._adb.shell("pm list packages -3", check=False).splitlines():
                other = line.strip().removeprefix("package:")
                if re.fullmatch(r"[A-Za-z][\w.]+", other) and other != self._android.package:
                    self._adb.shell(f"am force-stop {other}", check=False)
        restore_zone(self._adb)
        installed = self._ensure_app()
        changed = self._animations_off()
        self._show_touches()
        self._no_full_screen_notice()
        self._no_old_app_notice()
        self._no_pop_ups()
        self._no_store_updates()
        report = DeviceReport(
            serial=serial,
            started_emulator=started,
            android=self._adb.shell("getprop ro.build.version.release", check=False).strip() or "unknown",
            app_version=self._app_version(),
            installed_app=installed,
            changed_animations=changed,
        )
        self._log(f"  device {report.serial}: Android {report.android}, "
                  f"{self._android.package} {report.app_version}")
        return report

    # ----- 1. find or start the device -----

    def _emulator_answers(self, serial: str) -> bool:
        """Whether an emulator runs on the console port that `serial` names (emulator-5554: port 5554)."""
        try:
            output = self._adb.with_serial(serial).run("emu", "avd", "name", timeout=20, check=False)
        except EnvError:
            return False
        return output.strip().endswith("OK")

    def _devices(self, *, report_dead: bool = False) -> list[tuple[str, str]]:
        """`adb devices`, without emulators that have exited but are still listed as 'offline'."""
        devices = []
        for serial, state in parse_devices(self._adb.run("devices", check=False)):
            if state == "offline" and serial.startswith("emulator-") and not self._emulator_answers(serial):
                if report_dead:
                    self._log(f"  {serial} is still listed by adb, but no emulator answers there (it has exited)")
                continue
            devices.append((serial, state))
        return devices

    def _launch(self) -> None:
        avd = self._android.avd
        self._log(f"  starting the emulator '{avd}' (log: {self._emulator_log}); the first boot can take minutes")
        self._emulator = self._launcher([self._android.emulator, "-avd", avd, *EMULATOR_ARGS], self._emulator_log)
        self._starts += 1

    def _ensure_device(self) -> bool:
        devices = self._devices(report_dead=True)
        wanted = self._android.serial
        if wanted:
            if any(serial == wanted for serial, _ in devices):
                return False
        elif len(devices) > 1:
            listed = ", ".join(f"{serial} ({state})" for serial, state in devices)
            raise EnvError(f"several Android devices are connected: {listed}. Set [android] serial in service.toml")
        elif devices:
            return False

        avd = self._android.avd
        if not avd:
            raise EnvError(
                "no Android device is connected, and [android] avd is empty, so no emulator can be started. "
                "Start the emulator, or set avd in service.toml"
            )
        available = list_avds(self._android.emulator, self._runner)
        if avd not in available:
            raise EnvError(
                f"the virtual device '{avd}' does not exist. Available: {', '.join(available) or 'none'}. "
                "Set [android] avd in service.toml to one of them, or create it in Android Studio's Device Manager"
            )
        self._launch()
        return True

    # ----- 2. wait for the boot -----

    def _wait_until_ready(self) -> str:
        deadline = self._clock() + self._android.boot_timeout_s
        last = "no device"
        while True:
            exit_code = self._emulator.poll() if self._emulator is not None else None
            if exit_code is not None:
                if self._starts >= EMULATOR_START_ATTEMPTS:
                    raise EnvError(
                        f"the emulator exited during start-up (exit code {exit_code}), {self._starts} times. "
                        f"See the end of {self._emulator_log}"
                    )
                self._log(f"  the emulator exited during start-up (exit code {exit_code}); starting it once more")
                self._sleep(10.0)
                self._launch()
                continue
            devices = self._devices()
            ready = [serial for serial, state in devices if state == "device"
                     and (not self._android.serial or serial == self._android.serial)]
            if ready:
                if (self._adb.shell("getprop sys.boot_completed", check=False).strip() == "1"
                        and "package:" in self._adb.shell("pm path android", check=False)):
                    return ready[0]
                last = "booting"
            elif devices:
                last = ", ".join(f"{serial} {state}" for serial, state in devices)
            if self._clock() >= deadline:
                raise EnvError(
                    f"the Android device was not ready within {self._android.boot_timeout_s}s (last seen: {last}). "
                    f"If it stays 'offline', restart it, or run: adb kill-server. Emulator log: {self._emulator_log}"
                )
            self._sleep(3.0)

    # ----- 3. the app -----

    def _installed(self) -> bool:
        return "package:" in self._adb.shell(f"pm path {self._android.package}", check=False)

    def _app_version(self) -> str:
        for line in self._adb.shell(f"dumpsys package {self._android.package}", check=False).splitlines():
            line = line.strip()
            if line.startswith("versionName="):
                return line.split("=", 1)[1]
        return "unknown"

    def _installed_version_code(self) -> int:
        for line in self._adb.shell(f"dumpsys package {self._android.package}", check=False).splitlines():
            match = re.search(r"versionCode=(\d+)", line)
            if match:
                return int(match.group(1))
        return 0

    def _accounts(self) -> tuple[list[str], set[str]]:
        """The kinds of the accounts Android holds, one entry each, and the kinds this app's own account service makes."""
        text = self._adb.shell("dumpsys account", check=False)
        own = set(re.findall(r"type=([^},\s]+)\},? ComponentInfo\{" + re.escape(self._android.package) + "/", text))
        return re.findall(r"Account \{name=.*?, type=([^}]+)\}", text), own

    def _wait_for_no_account(self, own: set[str]) -> None:
        """A removed app's accounts go with it, a moment later. One that stayed would sign the next run in (ownCloud, 2026-12-23)."""
        for _ in range(20):
            if not own & set(self._accounts()[0]):
                return
            self._sleep(0.5)
        raise EnvError(f"{self._android.package} was uninstalled, and Android still holds its account: the run would not start fresh. "
                       "Remove it in the phone's settings, under Passwords and accounts")

    def _can_renew(self) -> bool:
        return self._fresh and bool(self._android.apk) and expand_path(self._android.apk).is_file()

    def _ensure_app(self) -> bool:
        package = self._android.package
        wanted = self._android.version_code
        if self._installed():
            right = not wanted or self._installed_version_code() == wanted
            if right and not self._can_renew():
                return False
            # A bug's APK must be exactly that version: an older or newer one is removed first (this also
            # clears the app's data, so it has to be signed in again).
            self._log(f"  removing {package} for a fresh install" if right else
                      f"  {package} {self._installed_version_code()} is installed, but version code {wanted} "
                      "is needed: uninstalling it first")
            own = self._accounts()[1] if self._fresh else set()
            output = self._adb.run("uninstall", package, timeout=120, check=False)
            if self._installed():
                raise EnvError(f"could not uninstall {package}: {output.strip()[-300:] or 'no output'}")
            if own:
                self._wait_for_no_account(own)
            if not self._android.apk:
                raise EnvError(f"{package} was uninstalled, and [android] apk does not say which version to install")
        if not self._android.apk:
            if self._store_wait_s > 0:
                self._wait_for_store_install()
                return True
            raise EnvError(
                f"{package} is not installed on the device. Set [android] apk in service.toml to its APK file, "
                "or install it with: adb install <file.apk>"
            )
        apk = expand_path(self._android.apk)
        if not apk.is_file() and self._android.apk_url:
            self._download(self._android.apk_url, apk)
        if not apk.is_file():
            raise EnvError(f"{package} is not installed, and [android] apk points to a missing file: {apk}")
        if self._fresh:
            for folder in self._android.own_folders:  # ODK Collect 1.23 keeps its forms there, also when it is removed (2026-12-24)
                self._adb.shell(f"rm -rf /sdcard/{folder}", check=False)
        self._log(f"  installing {package} from {apk}")
        said = []
        for attempt in range(INSTALL_ATTEMPTS):  # no agent has begun yet, so another try takes nothing from a run
            # From the second try on: Android 14 and later refuse an app made for a much older Android unless told otherwise.
            old = ["--bypass-low-target-sdk-block"] if attempt else []
            try:
                said.append(self._adb.run("install", "-r", *old, path_for(self._android.adb, apk), timeout=300).strip())
            except EnvError as exc:  # holds what adb wrote to its error output
                said.append(str(exc))
            if self._installed():
                break
            if attempt + 1 < INSTALL_ATTEMPTS:
                self._log(f"  not installed: {said[-1][-300:] or 'no output'}; once more")
                self._sleep(INSTALL_PAUSE_S)  # a phone that has just started may not take apps yet
        else:
            raise EnvError(f"installing {apk} failed: {' | '.join(text[-250:] or 'no output' for text in said)}")
        if wanted and self._installed_version_code() != wanted:
            raise EnvError(f"{apk} is version code {self._installed_version_code()}, not the {wanted} that service.toml "
                           "names: the file is not the APK this bug needs")
        return True

    def _download(self, url: str, target: Path) -> None:
        """Fetch the APK once, over HTTPS, into `target`. A half-finished download never stays behind."""
        self._log(f"  downloading {self._android.package} from {url}")
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".part")
        try:
            data = self._fetch(url)
        except (urllib.error.URLError, OSError) as exc:
            raise EnvError(f"downloading {url} failed: {exc}") from exc
        if not data.startswith(b"PK\x03\x04"):
            raise EnvError(f"{url} did not return an APK file (an APK is a zip archive)")
        partial.write_bytes(data)
        partial.replace(target)
        self._log(f"  saved {len(data) // 1024} KB to {target}")

    def _wait_for_store_install(self) -> None:
        """Open the app's Play Store page on the device; wait until a person has installed it."""
        package = self._android.package
        if "package:" not in self._adb.shell("pm path com.android.vending", check=False):
            raise EnvError(
                f"{package} is not installed, and this device has no Play Store. Use an emulator image "
                "with Google Play, or set [android] apk in service.toml to the app's APK file"
            )
        self._adb.shell(f"pm enable {STORE}", check=False)  # an earlier run may have switched it off
        self._adb.shell(f"am start -a android.intent.action.VIEW -d market://details?id={package} "
                        "-p com.android.vending", check=False)
        self._log(f"  {package} is not installed. Its Play Store page is now open on the emulator:")
        self._log("  tap Install there (sign in to Google Play first if it asks). The test starts by itself "
                  f"once the app is installed; waiting at most {int(self._store_wait_s // 60)} minutes.")
        deadline = self._clock() + self._store_wait_s
        next_note = self._clock() + 60
        while not self._installed():
            if self._clock() >= deadline:
                raise EnvError(f"{package} was not installed within {int(self._store_wait_s)} s; "
                               "install it from the Play Store on the emulator and start again")
            if self._clock() >= next_note:
                self._log(f"  still waiting for {package} to be installed from the Play Store")
                next_note = self._clock() + 60
            self._sleep(5.0)
        # The Play Store installs, then optimises; give it a moment before the app is started.
        self._sleep(5.0)
        self._log(f"  {package} is installed")

    # ----- 4. animations -----

    def _show_touches(self) -> None:
        wanted = "1" if self._android.show_touches else "0"
        if self._adb.shell("settings get system show_touches", check=False).strip() != wanted:
            self._adb.shell(f"settings put system show_touches {wanted}")

    def _no_full_screen_notice(self) -> None:
        # Android shows "Viewing full screen - To exit, swipe down from the top - Got it" the first time an app
        # hides the system bars. The notice belongs to the system UI, which the agent is not shown, and it covered
        # Komelia's reader in both app runs of 2026-12-07. Marking it as seen is test-device setup, like the
        # animations: the app under test is not changed.
        if self._adb.shell("settings get secure immersive_mode_confirmations", check=False).strip() != "confirmed":
            self._adb.shell("settings put secure immersive_mode_confirmations confirmed")

    def _no_old_app_notice(self) -> None:
        # Android opens an app of 2018 with its own window "This app was built for an older version of Android". It
        # belongs to the system, so the run ended there before its first step (WordPress 10.9 on 2026-12-24). This is
        # Android's own switch for that window; it is gone after a restart of the phone. The app is not changed.
        if self._adb.shell(f"getprop {OLD_APP_NOTICE_OFF}", check=False).strip() != "1":
            self._adb.shell(f"setprop {OLD_APP_NOTICE_OFF} 1", check=False)

    def _no_pop_ups(self) -> None:
        # A notification that pops up over the app is drawn by the system UI, which the agent is not shown. An
        # event's own reminder did so at 15:57 on 2026-12-23: it covered Etar's toolbar, the tap on "More options"
        # hit it, and the same tap was then refused as one without effect. Whether that happens depends on the
        # clock, not on the arm. Notifications still arrive and are in the notification shade as before.
        if self._adb.shell("settings get global heads_up_notifications_enabled", check=False).strip() != "0":
            self._adb.shell("settings put global heads_up_notifications_enabled 0")

    def _no_store_updates(self) -> None:
        # The Play Store of a new phone updates Google's own services in its first minutes. Android then closes every app
        # that uses them, the tested one too: six of the 198 app runs of 2026-12-30 found the home screen in front after
        # two or three steps and began again. The store is switched off, as in a phone's settings; it stays installed.
        if self._android.apk and "package:" + STORE in self._adb.shell(f"pm list packages -e {STORE}", check=False).split():
            self._adb.shell(f"pm disable-user --user 0 {STORE}", check=False)

    def _animations_off(self) -> tuple[str, ...]:
        changed = []
        for key in ANIMATION_SCALES:
            current = self._adb.shell(f"settings get global {key}", check=False).strip()
            if current not in ("0", "0.0"):
                self._adb.shell(f"settings put global {key} 0")
                changed.append(key)
        return tuple(changed)
