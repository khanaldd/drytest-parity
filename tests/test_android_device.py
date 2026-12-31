"""Device preparation against a fake adb, a fake emulator list and a fake launcher. No device is used."""

import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from parity.config import load_config
from parity.drivers.android import Adb
from parity.drivers.android_device import (
    ANIMATION_SCALES,
    DevicePreparer,
    expand_path,
    launch_detached,
    list_avds,
    parse_devices,
)
from parity.errors import ConfigError, EnvError

SHIPPED = Path(__file__).resolve().parents[1] / "config" / "gitea"
PKG = "org.mian.gitnex"
# A program name that exists nowhere, so the host (WSL with Windows' adb.exe, for example) cannot change the result.
BASE = replace(load_config(SHIPPED).service.android, avd="Test_AVD", apk="", serial="", boot_timeout_s=60,
               adb="parity-test-adb")


def reply(text=""):
    return SimpleNamespace(returncode=0, stdout=text.encode(), stderr=b"")


class FakeProcess:
    """Stands in for the started emulator process: poll() is None while it runs, else its exit code."""

    def __init__(self, exit_code=None):
        self.exit_code = exit_code

    def poll(self):
        return self.exit_code


class FakeDevice:
    """A fake adb with one emulator, emulator-5554.

    `console` is how its console port answers `adb emu avd name`: True (it runs),
    False (nothing listens: the emulator has exited) or "hang" (no reply in time).
    `offline_polls` is how many `adb devices` calls list it as offline first.
    """

    def __init__(self, *, connected=True, installed=True, animations="1.0", boot_polls=0,
                 devices_text=None, install_works=True, console=True, offline_polls=0):
        self.connected = connected
        self.installed = installed
        self.animations = {key: animations for key in ANIMATION_SCALES}
        self.animations["heads_up_notifications_enabled"] = "0"
        self.boot_polls = boot_polls  # how many boot checks answer "not yet"
        self.devices_text = devices_text
        self.install_works = install_works
        self.console = console
        self.offline_polls = offline_polls
        self.calls: list[str] = []

    def __call__(self, command, capture_output=True, timeout=None):
        args = command[1:]
        if args[:1] == ["-s"]:
            args = args[2:]
        joined = " ".join(args)
        self.calls.append(joined)
        if joined == "emu avd name":
            if self.console == "hang":
                raise subprocess.TimeoutExpired(command, timeout)
            if self.console:
                return reply("Test_AVD\r\nOK\r\n")
            return SimpleNamespace(returncode=1, stdout=b"",
                                   stderr=b"error: could not connect to TCP port 5554: cannot connect")
        if joined == "devices":
            if self.offline_polls > 0:
                self.offline_polls -= 1
                return reply("List of devices attached\nemulator-5554\toffline\n")
            if self.devices_text is not None:
                return reply(self.devices_text)
            return reply("List of devices attached\n" + ("emulator-5554\tdevice\n" if self.connected else ""))
        if joined == "shell getprop sys.boot_completed":
            if self.boot_polls > 0:
                self.boot_polls -= 1
                return reply("")
            return reply("1\n")
        if joined == "shell pm path android":
            return reply("package:/system/framework/framework-res.apk\n")
        if joined == f"shell pm path {PKG}":
            return reply("package:/data/app/base.apk\n" if self.installed else "")
        if joined.startswith("install -r "):
            self.installed = self.install_works
            return reply("Success\n" if self.install_works else "Failure [INSTALL_FAILED_NO_MATCHING_ABIS]\n")
        if joined.startswith("shell settings get global "):
            return reply(self.animations[joined.rsplit(" ", 1)[1]] + "\n")
        if joined.startswith("shell settings put global "):
            _, _, _, _, key, value = joined.split(" ")
            self.animations[key] = value
            return reply("")
        if joined == "shell getprop ro.build.version.release":
            return reply("17\n")
        if joined == f"shell dumpsys package {PKG}":
            return reply("    versionCode=1500 minSdk=26\n    versionName=15.0.0\n")
        return reply("")


def preparer(device, android=BASE, *, avds=("Test_AVD",), on_launch=None, processes=None, tmp_path=Path("."), fresh=False):
    """A DevicePreparer on fakes. Each launch returns the next of `processes` (None when they run out)."""
    launched = []
    logs = []
    pending = list(processes or [])

    def launcher(command, log_path):
        launched.append((command, log_path))
        if on_launch:
            on_launch()
        return pending.pop(0) if pending else None

    def runner(command, capture_output=True, timeout=None):
        assert command[1:] == ["-list-avds"]
        return reply("INFO    | Storing crashdata in: C:\\tmp\n" + "".join(f"{name}\n" for name in avds))

    clock = iter(range(0, 10_000, 3))
    prep = DevicePreparer(
        Adb(serial=android.serial, runner=device), android, logs.append,
        emulator_log=tmp_path / "emulator.log", launcher=launcher, runner=runner,
        sleep=lambda _s: None, clock=lambda: next(clock), fresh=fresh,
    )
    return prep, launched, logs


def test_parse_devices():
    text = "* daemon started successfully\nList of devices attached\nemulator-5554\toffline\nR58M\tdevice usb:1\n\n"
    assert parse_devices(text) == [("emulator-5554", "offline"), ("R58M", "device")]
    assert parse_devices("List of devices attached\n") == []


def test_list_avds_skips_log_lines():
    def runner(command, capture_output=True, timeout=None):
        return reply("INFO    | Storing crashdata in: C:\\x\nPixel_10a\nSmall_Phone\n")

    assert list_avds("emulator", runner) == ["Pixel_10a", "Small_Phone"]


def test_expand_path_handles_variables_and_home(monkeypatch):
    monkeypatch.setenv("PARITY_TEST_DIR", "/data/apks")
    assert expand_path("$PARITY_TEST_DIR/app.apk").as_posix().endswith("/data/apks/app.apk")
    assert "~" not in str(expand_path("~/app.apk"))


def test_a_ready_device_is_used_as_it_is():
    device = FakeDevice(animations="0")
    prep, launched, _ = preparer(device)
    report = prep.prepare()
    assert launched == []
    assert (report.serial, report.started_emulator, report.installed_app) == ("emulator-5554", False, False)
    assert report.changed_animations == ()
    assert (report.android, report.app_version) == ("17", "15.0.0")
    assert not any(call.startswith("install") for call in device.calls)


def test_no_device_starts_the_emulator_and_waits_for_the_boot(tmp_path):
    device = FakeDevice(connected=False, boot_polls=2)
    prep, launched, logs = preparer(device, on_launch=lambda: setattr(device, "connected", True), tmp_path=tmp_path)
    report = prep.prepare()
    assert report.started_emulator is True
    command, log_path = launched[0]
    assert command == ["emulator", "-avd", "Test_AVD", "-no-snapshot", "-netdelay", "none", "-netspeed", "full"]
    assert log_path == tmp_path / "emulator.log"
    assert any("starting the emulator 'Test_AVD'" in line for line in logs)
    assert device.calls.count("shell getprop sys.boot_completed") == 3


def test_no_device_and_no_avd_is_a_clear_error():
    prep, launched, _ = preparer(FakeDevice(connected=False), replace(BASE, avd=""))
    with pytest.raises(EnvError, match="no Android device is connected, and \\[android\\] avd is empty"):
        prep.prepare()
    assert launched == []


def test_an_unknown_avd_lists_the_ones_that_exist():
    prep, launched, _ = preparer(FakeDevice(connected=False), avds=("Pixel_10a", "Other"))
    with pytest.raises(EnvError, match="'Test_AVD' does not exist. Available: Pixel_10a, Other"):
        prep.prepare()
    assert launched == []


def test_a_device_that_never_boots_times_out():
    # The emulator runs (its console answers) but never comes online.
    device = FakeDevice(devices_text="List of devices attached\nemulator-5554\toffline\n")
    prep, launched, _ = preparer(device)
    with pytest.raises(EnvError, match="not ready within 60s \\(last seen: emulator-5554 offline\\)"):
        prep.prepare()
    assert launched == []


def test_an_exited_emulator_that_adb_still_lists_is_replaced(tmp_path):
    # Seen on 2026-11-11: after a crash, adb listed emulator-5554 as offline for ten minutes.
    device = FakeDevice(devices_text="List of devices attached\nemulator-5554\toffline\n", console=False)

    def new_emulator_comes_up():
        device.devices_text, device.console = None, True

    prep, launched, logs = preparer(device, on_launch=new_emulator_comes_up, tmp_path=tmp_path)
    report = prep.prepare()
    assert len(launched) == 1
    assert (report.serial, report.started_emulator) == ("emulator-5554", True)
    assert any("emulator-5554 is still listed by adb, but no emulator answers there" in line for line in logs)


def test_a_console_that_does_not_reply_in_time_counts_as_exited():
    device = FakeDevice(devices_text="List of devices attached\nemulator-5554\toffline\n", console="hang")

    def new_emulator_comes_up():
        device.devices_text, device.console = None, True

    prep, launched, _ = preparer(device, on_launch=new_emulator_comes_up)
    assert prep.prepare().started_emulator is True
    assert len(launched) == 1


def test_an_offline_emulator_that_still_runs_is_waited_for_not_replaced():
    device = FakeDevice(offline_polls=3, animations="0")  # booting: listed offline, console answers
    prep, launched, _ = preparer(device)
    report = prep.prepare()
    assert launched == []
    assert (report.serial, report.started_emulator) == ("emulator-5554", False)
    assert device.calls.count("emu avd name") == 3  # asked once for each 'offline' listing


def test_an_emulator_that_exits_during_start_up_is_started_once_more(tmp_path):
    device = FakeDevice(connected=False)
    prep, launched, logs = preparer(device, on_launch=lambda: setattr(device, "connected", True),
                                    processes=[FakeProcess(exit_code=1), FakeProcess()], tmp_path=tmp_path)
    report = prep.prepare()
    assert len(launched) == 2
    assert report.serial == "emulator-5554"
    assert any("exited during start-up (exit code 1); starting it once more" in line for line in logs)


def test_an_emulator_that_keeps_exiting_is_reported(tmp_path):
    prep, launched, _ = preparer(FakeDevice(connected=False),
                                 processes=[FakeProcess(exit_code=1), FakeProcess(exit_code=1)], tmp_path=tmp_path)
    with pytest.raises(EnvError, match="exited during start-up \\(exit code 1\\), 2 times. See the end of"):
        prep.prepare()
    assert len(launched) == 2


def test_launch_detached_returns_a_process_that_can_be_watched(tmp_path):
    log = tmp_path / "logs" / "emulator.log"
    process = launch_detached([sys.executable, "-c", "print('started')"], log)
    assert process.wait(timeout=60) == 0
    assert "started" in log.read_text(encoding="utf-8")
    with pytest.raises(EnvError, match="the emulator program was not found"):
        launch_detached([str(tmp_path / "no-such-emulator.exe")], log)


def test_several_devices_need_a_serial():
    text = "List of devices attached\nemulator-5554\tdevice\nemulator-5556\tdevice\n"
    prep, _, _ = preparer(FakeDevice(devices_text=text))
    with pytest.raises(EnvError, match="several Android devices are connected.*Set \\[android\\] serial"):
        prep.prepare()
    chosen, _, _ = preparer(FakeDevice(devices_text=text, animations="0"), replace(BASE, serial="emulator-5556"))
    assert chosen.prepare().serial == "emulator-5556"


def test_a_missing_app_is_installed_from_the_apk(tmp_path):
    apk = tmp_path / "gitnex.apk"
    apk.write_bytes(b"PK")
    device = FakeDevice(installed=False)
    prep, _, logs = preparer(device, replace(BASE, apk=str(apk)))
    report = prep.prepare()
    assert report.installed_app is True
    assert f"install -r {apk}" in device.calls
    assert any("installing org.mian.gitnex" in line for line in logs)


def test_a_missing_app_without_an_apk_is_a_clear_error(tmp_path):
    with pytest.raises(EnvError, match="org.mian.gitnex is not installed on the device. Set \\[android\\] apk"):
        preparer(FakeDevice(installed=False))[0].prepare()
    missing = tmp_path / "nowhere.apk"
    with pytest.raises(EnvError, match="points to a missing file"):
        preparer(FakeDevice(installed=False), replace(BASE, apk=str(missing)))[0].prepare()


def test_a_failed_install_reports_adb_output(tmp_path):
    apk = tmp_path / "gitnex.apk"
    apk.write_bytes(b"PK")
    prep, _, _ = preparer(FakeDevice(installed=False, install_works=False), replace(BASE, apk=str(apk)))
    with pytest.raises(EnvError, match="INSTALL_FAILED_NO_MATCHING_ABIS"):
        prep.prepare()


def test_animations_are_switched_off_only_where_needed():
    device = FakeDevice(animations="0")
    device.animations["transition_animation_scale"] = "1.0"
    report = preparer(device)[0].prepare()
    assert report.changed_animations == ("transition_animation_scale",)
    assert all(value == "0" for value in device.animations.values())
    assert sum(call.startswith("shell settings put global") for call in device.calls) == 1


def test_android_config_accepts_the_new_keys_and_checks_the_timeout(tmp_path):
    import shutil

    android = load_config(SHIPPED).service.android
    assert android.avd and android.emulator and android.apk.endswith(".apk") and android.boot_timeout_s >= 30
    target = tmp_path / "cfg"
    shutil.copytree(SHIPPED, target)
    path = target / "service.toml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("boot_timeout_s = 600", "boot_timeout_s = 5"), encoding="utf-8")
    with pytest.raises(ConfigError, match="'boot_timeout_s' must be at least 30"):
        load_config(target)
    path.write_text(text.replace("boot_timeout_s = 600", "boot_timeout_s = 600\nboot_delay = 1"), encoding="utf-8")
    with pytest.raises(ConfigError, match="boot_delay"):
        load_config(target)
    assert "android.permission.ACCESS_LOCAL_NETWORK" in android.grant
    path.write_text(text.replace('grant = ["android.permission.ACCESS_LOCAL_NETWORK"', 'grant = ["LOCAL_NETWORK"'),
                    encoding="utf-8")
    with pytest.raises(ConfigError, match="'grant' must list permission names"):
        load_config(target)


def test_device_command_is_registered():
    from parity.cli import build_parser

    assert build_parser().parse_args(["device"]).func.__name__ == "cmd_device"


def test_android_tests_refuse_a_sign_in_made_for_an_older_server(tmp_path):
    import json

    from parity.orchestrator import App

    app = App(tmp_path, load_config(SHIPPED), print)
    app.android_state.parent.mkdir(parents=True)  # creates the state folder too
    app.secrets_file.write_text(json.dumps({"token": "first-token"}), encoding="utf-8")
    with pytest.raises(EnvError, match="has not been signed in yet"):
        app.check_android_setup()
    app.android_state.write_text(json.dumps({"token": app.token_fingerprint()}), encoding="utf-8")
    app.check_android_setup()  # matches: no error
    assert "first-token" not in app.android_state.read_text(encoding="utf-8")
    app.secrets_file.write_text(json.dumps({"token": "second-token"}), encoding="utf-8")
    with pytest.raises(EnvError, match="signed in to an older test server"):
        app.check_android_setup()
    app.android_state.write_text("{not json", encoding="utf-8")
    with pytest.raises(EnvError, match="is damaged"):
        app.check_android_setup()


def _android_app(tmp_path, monkeypatch, outcomes, prepared):
    """An App whose journeys end as listed in `outcomes`, and whose device preparation is recorded."""
    import json

    from parity import orchestrator
    from parity.models import COMPLETED, RunRecord
    from parity.orchestrator import App

    app = App(tmp_path, load_config(SHIPPED), lambda _line: None)
    app.android_state.parent.mkdir(parents=True)  # creates the state folder too
    app.secrets_file.write_text(json.dumps({"token": "t"}), encoding="utf-8")
    app.android_state.write_text(json.dumps({"token": app.token_fingerprint()}), encoding="utf-8")
    reference = RunRecord(journey_id="star-repo", platform="web", goal="g", params={}, policy="scripted",
                          status=COMPLETED, state_before={"a": 1}, state_after={"a": 2})
    monkeypatch.setattr(app.memory, "load_reference", lambda _id: reference)
    monkeypatch.setattr(app, "preflight", lambda _kind: None)
    monkeypatch.setattr(app.server, "stop", lambda: None)
    monkeypatch.setattr(app, "prepare_device", lambda force=False: prepared.append(force))
    runs, starts = iter(outcomes), []
    app.starts = starts

    def fake_run(_app, journey, platform, _policy, _hints, evidence=None, reference=None, start=None):
        status, message = next(runs)
        starts.append(start)
        return RunRecord(journey_id=journey.id, platform=platform, goal="g", params={}, policy="scripted",
                         status=status, message=message, state_before={"a": 1}, state_after={"a": 2})

    monkeypatch.setattr(orchestrator, "run_journey", fake_run)
    return app, orchestrator


def test_a_lost_device_is_restarted_and_the_journey_tried_once_more(tmp_path, monkeypatch):
    from parity.models import COMPLETED, ENV_ERROR

    prepared: list[bool] = []
    app, orchestrator = _android_app(tmp_path, monkeypatch,
                                     [(ENV_ERROR, "adb timed out"), (COMPLETED, "")], prepared)
    results = orchestrator.test(app, (app.config.journey("star-repo"),), "android", "scripted")
    assert prepared == [False, True]  # once at the start, once forced after the failure
    assert app.starts == [None, {"a": 1}]  # the second try has to begin with what the first one began with
    assert results[0].verdict.kind == "PARITY_OK"


def test_a_device_that_cannot_be_restarted_leaves_the_environment_error(tmp_path, monkeypatch):
    from parity.models import ENV_ERROR

    prepared: list[bool] = []
    app, orchestrator = _android_app(tmp_path, monkeypatch, [(ENV_ERROR, "no device")], prepared)

    def refuse(force=False):
        prepared.append(force)
        if force:
            raise EnvError("the emulator did not boot")

    monkeypatch.setattr(app, "prepare_device", refuse)
    results = orchestrator.test(app, (app.config.journey("star-repo"),), "android", "scripted")
    assert prepared == [False, True]
    assert results[0].verdict.kind == "TARGET_ERROR"


def test_the_web_target_is_never_retried_this_way(tmp_path, monkeypatch):
    from parity.models import ENV_ERROR

    prepared: list[bool] = []
    app, orchestrator = _android_app(tmp_path, monkeypatch, [(ENV_ERROR, "browser failed")], prepared)
    results = orchestrator.test(app, (app.config.journey("star-repo"),), "web", "scripted")
    assert prepared == []
    assert results[0].verdict.kind == "TARGET_ERROR"


def test_show_touches_is_switched_on_when_configured():
    device = FakeDevice(animations="0")
    preparer(device)[0].prepare()
    assert "shell settings put system show_touches 1" in device.calls
    quiet = FakeDevice(animations="0")
    preparer(quiet, replace(BASE, show_touches=False))[0].prepare()
    assert "shell settings put system show_touches 0" in quiet.calls


def test_androids_notice_about_old_apps_is_switched_off_once():
    put = "shell setprop debug.wm.disable_deprecated_target_sdk_dialog 1"
    device = FakeDevice(animations="0")
    preparer(device)[0].prepare()
    assert device.calls.count(put) == 1

    class Set(FakeDevice):
        def __call__(self, command, capture_output=True, timeout=None):
            if " ".join(command[1:]).endswith("getprop debug.wm.disable_deprecated_target_sdk_dialog"):
                self.calls.append("asked")
                return reply("1\n")
            return super().__call__(command, capture_output, timeout)

    again = Set(animations="0")
    preparer(again)[0].prepare()
    assert "asked" in again.calls and put not in again.calls


def test_expand_path_understands_percent_variables_everywhere(monkeypatch):
    monkeypatch.setenv("PARITY_APK_HOME", "/opt/apks")
    assert expand_path("%PARITY_APK_HOME%/app.apk").as_posix().endswith("/opt/apks/app.apk")
    assert "%NOT_SET_ANYWHERE%" in str(expand_path("%NOT_SET_ANYWHERE%/app.apk"))


def test_paths_for_windows_programs_are_translated_only_in_wsl(tmp_path):
    from parity.drivers.android_device import is_windows_program, path_for

    exe = tmp_path / "adb.exe"
    exe.write_bytes(b"MZ")
    seen = []

    def runner(command, capture_output=True, timeout=None):
        seen.append(command)
        return reply("C:\\Users\\me\\app.apk\n")

    assert is_windows_program(str(exe), host="wsl") is True
    assert is_windows_program(str(exe), host="linux") is False
    assert path_for(str(exe), Path("/mnt/c/Users/me/app.apk"), runner, host="wsl") == "C:\\Users\\me\\app.apk"
    assert seen == [["wslpath", "-w", str(Path("/mnt/c/Users/me/app.apk"))]]
    assert path_for("adb", Path("/home/me/app.apk"), runner, host="linux") == str(Path("/home/me/app.apk"))


# ----- an app that comes from the Play Store (app.sh) -----


class StoreDevice(FakeDevice):
    """The app is missing; it counts as installed once it has been looked for more than `installs_after` times."""

    def __init__(self, installs_after, has_store=True):
        super().__init__(installed=False)
        self.installs_after = installs_after
        self.has_store = has_store
        self.checks = 0

    def __call__(self, command, capture_output=True, timeout=None):
        args = command[1:]
        if args[:1] == ["-s"]:
            args = args[2:]
        joined = " ".join(args)
        if joined == "shell pm path com.android.vending":
            self.calls.append(joined)
            return reply("package:/product/app/Phonesky.apk\n" if self.has_store else "")
        if joined == f"shell pm path {PKG}":
            self.checks += 1
            self.installed = self.checks > self.installs_after
        return super().__call__(command, capture_output, timeout)


def _store_preparer(device, wait_s):
    logs = []
    clock = iter(range(0, 1_000_000, 5))
    prep = DevicePreparer(
        Adb(serial="", runner=device), BASE, logs.append, emulator_log=Path("emulator.log"),
        launcher=lambda _command, _log: None, runner=lambda *_a, **_k: reply(""),
        sleep=lambda _s: None, clock=lambda: next(clock), store_wait_s=wait_s,
    )
    return prep, logs


def test_an_app_from_the_play_store_is_waited_for_after_opening_its_page():
    device = StoreDevice(installs_after=2)
    prep, logs = _store_preparer(device, 900)
    report = prep.prepare()
    assert report.installed_app is True
    assert any(f"market://details?id={PKG}" in call for call in device.calls)
    assert any("tap Install" in line for line in logs)
    assert any(f"{PKG} is installed" in line for line in logs)


def test_waiting_for_the_play_store_has_a_limit_and_needs_a_store():
    prep, _ = _store_preparer(StoreDevice(installs_after=10**9), 30)
    with pytest.raises(EnvError, match="was not installed within 30 s"):
        prep.prepare()
    prep, _ = _store_preparer(StoreDevice(installs_after=5, has_store=False), 900)
    with pytest.raises(EnvError, match="has no Play Store"):
        prep.prepare()


# ----- bug mode: the device must hold exactly the version a bug needs -----


class VersionedDevice(FakeDevice):
    """A fake device that remembers which version code is installed, like a real one."""

    def __init__(self, installed_code, install_gives=2000, **kwargs):
        super().__init__(installed=installed_code is not None, **kwargs)
        self.code = installed_code
        self.install_gives = install_gives

    def __call__(self, command, capture_output=True, timeout=None):
        args = command[1:]
        if args[:1] == ["-s"]:
            args = args[2:]
        joined = " ".join(args)
        if joined == f"shell dumpsys package {PKG}":
            self.calls.append(joined)
            return reply(f"    versionCode={self.code} minSdk=26\n" if self.code else "")
        if joined == f"uninstall {PKG}":
            self.calls.append(joined)
            self.installed, self.code = False, None
            return reply("Success\n")
        if joined.startswith("install -r "):
            self.calls.append(joined)
            self.installed, self.code = True, self.install_gives
            return reply("Success\n")
        return super().__call__(command, capture_output, timeout)


def _bug_android(tmp_path, code):
    apk = tmp_path / "before.apk"
    apk.write_bytes(b"PK")
    return replace(BASE, apk=str(apk), version_code=code)


def test_the_wanted_version_already_installed_is_left_alone(tmp_path):
    device = VersionedDevice(2000)
    report = preparer(device, _bug_android(tmp_path, 2000))[0].prepare()
    assert report.installed_app is False
    assert not any(call.startswith(("uninstall", "install")) for call in device.calls)


def test_another_version_is_uninstalled_and_the_wanted_one_installed(tmp_path):
    device = VersionedDevice(3000, install_gives=2000)
    prep, _, logs = preparer(device, _bug_android(tmp_path, 2000))
    assert prep.prepare().installed_app is True
    assert device.code == 2000
    assert device.calls.index(f"uninstall {PKG}") < next(i for i, c in enumerate(device.calls) if c.startswith("install -r"))
    assert any("3000 is installed, but version code 2000 is needed" in line for line in logs)


def test_a_file_of_the_wrong_version_is_refused(tmp_path):
    device = VersionedDevice(None, install_gives=1999)
    with pytest.raises(EnvError, match="is version code 1999, not the 2000"):
        preparer(device, _bug_android(tmp_path, 2000))[0].prepare()


def test_without_a_version_code_any_installed_version_is_kept(tmp_path):
    device = VersionedDevice(3000)
    preparer(device, replace(BASE, apk=str(tmp_path / "x.apk")))[0].prepare()
    assert not any(call.startswith("uninstall") for call in device.calls)


def test_the_fixed_apk_replaces_the_apk_for_a_run(tmp_path):
    from parity.orchestrator import App

    config = load_config(SHIPPED)
    android = replace(config.service.android, apk="before.apk", version_code=10, apk_fixed="after.apk",
                      apk_fixed_url="https://example.org/after.apk", version_code_fixed=11)
    app = App(tmp_path, replace(config, service=replace(config.service, android=android)), lambda _line: None)
    assert app.android_for_run().apk == "before.apk"
    app.fixed_apk = True
    run = app.android_for_run()
    assert (run.apk, run.apk_url, run.version_code) == ("after.apk", "https://example.org/after.apk", 11)
    app.fixed_apk = False
    app.service.android  # unchanged
    plain = App(tmp_path, config, lambda _line: None)
    plain.fixed_apk = True
    with pytest.raises(ConfigError, match="not a bug-mode site"):
        plain.android_for_run()


def test_config_checks_the_bug_mode_keys(tmp_path):
    import shutil

    target = tmp_path / "cfg"
    shutil.copytree(SHIPPED, target)
    path = target / "service.toml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('boot_timeout_s = 600', 'boot_timeout_s = 600\napk_fixed = "after.apk"'), encoding="utf-8")
    with pytest.raises(ConfigError, match="'apk_fixed' needs 'version_code' and 'version_code_fixed'"):
        load_config(target)


def test_a_failed_sign_in_before_a_journey_does_not_restart_the_device(tmp_path, monkeypatch):
    from parity.models import ENV_ERROR
    from parity.orchestrator import SIGN_IN_FAILED

    prepared: list[bool] = []
    app, orchestrator = _android_app(tmp_path, monkeypatch, [(ENV_ERROR, f"{SIGN_IN_FAILED}: 401")], prepared)
    results = orchestrator.test(app, (app.config.journey("star-repo"),), "android", "scripted")
    assert prepared == [False]  # only the preparation at the start: a sign-in failure is not a lost device
    assert results[0].verdict.kind not in ("PARITY_OK", "STATE_MISMATCH")


def test_the_full_screen_notice_is_marked_as_seen_once():
    # Android's "Viewing full screen ... Got it" notice belongs to the system UI, which the agent is not shown; it
    # covered Komelia's reader (2026-12-07).
    device = FakeDevice(animations="0")
    preparer(device)[0].prepare()
    put = "shell settings put secure immersive_mode_confirmations confirmed"
    assert device.calls.count(put) == 1

    class Seen(FakeDevice):
        def __call__(self, command, capture_output=True, timeout=None):
            if " ".join(command[1:]).endswith("settings get secure immersive_mode_confirmations"):
                self.calls.append("get immersive")
                return reply("confirmed\n")
            return super().__call__(command, capture_output, timeout)

    seen = Seen(animations="0")
    preparer(seen)[0].prepare()
    assert put not in seen.calls and "get immersive" in seen.calls


def test_notifications_do_not_pop_up_over_the_app():
    # An event's own reminder covered Etar's toolbar for six seconds and took the tap on "More options" (2026-12-23).
    put = "shell settings put global heads_up_notifications_enabled 0"
    device = FakeDevice(animations="0")
    device.animations["heads_up_notifications_enabled"] = "null"  # as on a new emulator
    preparer(device)[0].prepare()
    preparer(device)[0].prepare()
    assert device.calls.count(put) == 1  # already off the second time


def test_the_play_store_does_not_update_the_phone_during_a_test():
    # An update of Google's services closed the tested app at the start of six runs (2026-12-30).
    off = "shell pm disable-user --user 0 com.android.vending"

    class Store(FakeDevice):
        enabled = True

        def __call__(self, command, capture_output=True, timeout=None):
            joined = " ".join(command)
            if joined.endswith("pm list packages -e com.android.vending"):
                return reply("package:com.android.vending\n" if self.enabled else "")
            if joined.endswith(off):
                self.enabled = False
            return super().__call__(command, capture_output, timeout)

    device = Store(animations="0")
    preparer(device, replace(BASE, apk="app.apk"))[0].prepare()
    preparer(device, replace(BASE, apk="app.apk"))[0].prepare()
    assert device.calls.count(off) == 1
    device = Store(animations="0")
    preparer(device, replace(BASE, apk=""))[0].prepare()  # this app comes from the store
    assert off not in device.calls


# ----- a fresh copy of the app for every run -----


class AccountDevice(VersionedDevice):
    """The app's account service is known to Android; `account` says whether an account of it is signed in."""

    def __init__(self, code, *, account=False, sticky=False, **more):
        super().__init__(code, **more)
        self.account, self.sticky = account, sticky

    def __call__(self, command, capture_output=True, timeout=None):
        if " ".join(command).endswith(f"uninstall {PKG}") and not self.sticky:
            self.account = False  # Android deletes an app's accounts with the app
        if " ".join(command).endswith("shell dumpsys account"):
            self.calls.append("shell dumpsys account")
            held = "    Account {name=me@10.0.2.2, type=cloud}\n" if self.account else ""
            return reply("  Accounts: 1\n" + held + "    Account {name=x, type=com.other}\n"
                         f"    ServiceInfo: AuthenticatorDescription {{type=cloud}}, ComponentInfo{{{PKG}/a.Service}}, uid 1\n"
                         "    ServiceInfo: AuthenticatorDescription {type=com.other}, ComponentInfo{com.other/a.S}, uid 2\n")
        return super().__call__(command, capture_output, timeout)


def test_a_fresh_run_removes_the_app_and_installs_the_same_apk_again(tmp_path):
    device = AccountDevice(2000, install_gives=2000)
    prep, _, logs = preparer(device, _bug_android(tmp_path, 2000), fresh=True)
    assert prep.prepare().installed_app is True
    install = next(i for i, c in enumerate(device.calls) if c.startswith("install -r"))
    assert device.calls.index("shell am kill-all") < device.calls.index(f"uninstall {PKG}") < install
    assert any("fresh install" in line for line in logs)


def test_a_fresh_run_removes_the_folder_that_the_app_left_on_the_phones_storage(tmp_path):
    """ODK Collect 1.23 keeps its forms in /sdcard/odk, which Android leaves there when the app is removed."""
    device = AccountDevice(2000, install_gives=2000)
    preparer(device, replace(_bug_android(tmp_path, 2000), own_folders=("odk",)), fresh=True)[0].prepare()
    gone = device.calls.index("shell rm -rf /sdcard/odk")
    assert device.calls.index(f"uninstall {PKG}") < gone < next(i for i, c in enumerate(device.calls) if c.startswith("install -r"))
    kept = AccountDevice(1000, install_gives=2000)  # not a fresh start: only another version is put in, what the app has stays
    preparer(kept, replace(_bug_android(tmp_path, 2000), own_folders=("odk",)))[0].prepare()
    assert not any("rm -rf" in call for call in kept.calls)


@pytest.mark.parametrize("folder", ["", ".", "..", "/", "*", "odk/forms", "../data", "Download", "DCIM", "android", "a b", "$X"])
def test_only_a_folder_of_the_app_itself_can_be_named_for_removal(tmp_path, folder):
    shutil.copytree(Path(__file__).parents[1] / "config" / "grocy-758", tmp_path / "site")
    path = tmp_path / "site" / "service.toml"
    path.write_text(path.read_text(encoding="utf-8").replace("show_touches = true", f"show_touches = true\nown_folders = ['{folder}']"), encoding="utf-8")
    with pytest.raises(ConfigError, match="own_folders"):
        load_config(tmp_path / "site")
    path.write_text(path.read_text(encoding="utf-8").replace(f"['{folder}']", "['odk']"), encoding="utf-8")
    assert load_config(tmp_path / "site").service.android.own_folders == ("odk",)


def test_an_app_that_keeps_an_account_on_the_device_is_removed_with_it_for_a_fresh_run(tmp_path):
    # ownCloud #4222 (2026-12-23): the account of an earlier start stayed, and the run began half signed in.
    device = AccountDevice(2000, account=True, install_gives=2000)
    prep, _, _ = preparer(device, _bug_android(tmp_path, 2000), fresh=True)
    assert prep.prepare().installed_app is True and device.account is False
    assert f"uninstall {PKG}" in device.calls and any(call.startswith("install") for call in device.calls)


def test_a_run_that_is_not_fresh_keeps_the_app_and_its_account(tmp_path):
    # Nextcloud Files keeps its sign-in as an Android account; a journey that starts signed in needs it.
    device = AccountDevice(2000, account=True)
    assert preparer(device, _bug_android(tmp_path, 2000))[0].prepare().installed_app is False
    assert device.account and not any(call.startswith(("uninstall", "install")) for call in device.calls)


def test_a_fresh_run_does_not_start_while_android_still_holds_the_apps_account(tmp_path):
    device = AccountDevice(2000, account=True, sticky=True, install_gives=2000)
    with pytest.raises(EnvError, match="still holds its account"):
        preparer(device, _bug_android(tmp_path, 2000), fresh=True)[0].prepare()


def test_an_app_without_its_apk_file_is_never_removed(tmp_path):
    device = AccountDevice(2000)
    preparer(device, replace(BASE, apk=str(tmp_path / "gone.apk"), version_code=2000), fresh=True)[0].prepare()
    assert not any(call.startswith("uninstall") for call in device.calls)


def test_a_fresh_run_stops_the_apps_left_over_from_earlier_runs(tmp_path):
    class Leftovers(AccountDevice):
        def __call__(self, command, capture_output=True, timeout=None):
            if " ".join(command).endswith("shell pm list packages -3"):
                return reply(f"package:org.moire.ultrasonic\r\npackage:{PKG}\r\n")
            return super().__call__(command, capture_output, timeout)

    device = Leftovers(2000, install_gives=2000)
    preparer(device, _bug_android(tmp_path, 2000), fresh=True)[0].prepare()
    assert [c for c in device.calls if "force-stop" in c] == ["shell am force-stop org.moire.ultrasonic"]
    device = Leftovers(2000)
    preparer(device, _bug_android(tmp_path, 2000))[0].prepare()
    assert not any("force-stop" in c for c in device.calls)
