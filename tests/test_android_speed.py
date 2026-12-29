"""The batch runner's look at the emulator's speed (drivers/android_speed.py)."""
from __future__ import annotations

from pathlib import Path

import pytest

from parity.drivers import android_speed
from parity.drivers.android_agent import LinkError


class Phone:
    def __init__(self, boots_after: int = 3) -> None:
        self.calls: list[str] = []
        self.killed, self.asked, self.boots_after = False, 0, boots_after

    def run(self, *args: str, **more: object) -> str:
        self.calls.append(" ".join(args))
        self.killed |= args[:2] == ("emu", "kill")
        return "" if self.killed else "device\n"

    def shell(self, command: str, **more: object) -> str:
        self.calls.append(command)
        if "boot_completed" in command:
            self.asked += 1
            return "1\n" if self.asked >= self.boots_after else ""
        return "package:/system/framework/framework-res.apk" if command.startswith("pm path") else ""


class Link:
    def __init__(self, seconds: float, now: list[float], starts: bool = True) -> None:
        self.seconds, self.now, self.starts, self.stopped = seconds, now, starts, False

    def start(self) -> None:
        if not self.starts:
            raise LinkError("no answer")

    def observe(self, *waits: int) -> None:
        self.now[0] += self.seconds

    def stop(self) -> None:
        self.stopped = True


def test_the_time_of_one_reading():
    now = [0.0]
    link = Link(0.14, now)
    assert android_speed.reading_ms(Phone(), link, lambda: now[0], lambda s: None) == 140 and link.stopped


def test_a_phone_that_does_not_answer_has_no_speed():
    assert android_speed.reading_ms(Phone(), Link(1, [0.0], starts=False), sleep=lambda s: None) is None


def test_the_same_virtual_device_is_started_anew():
    phone, started = Phone(), []
    assert android_speed.restart_emulator(phone, "emulator", "Test_AVD", Path("e.log"), lambda c, p: started.append(c), lambda s: None)
    assert started == [["emulator", "-avd", "Test_AVD", "-port", "5554", *android_speed.EMULATOR_ARGS]]
    assert phone.calls[0] == "emu kill"


def test_an_emulator_that_does_not_come_back_is_told():
    assert not android_speed.restart_emulator(Phone(boots_after=99), "e", "A", Path("e.log"), lambda c, p: None, lambda s: None, tries=5)


@pytest.mark.parametrize("speeds,restarted", [([130], False), ([420, 135], True), ([None, 135], True), ([None, None], True)])
def test_only_a_slow_or_hanging_emulator_is_renewed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, speeds: list, restarted: bool):
    (tmp_path / "emulator").mkdir()
    for name in ("emulator", "emulator.exe"):
        (tmp_path / "emulator" / name).write_text("")
    monkeypatch.setenv("ANDROID_HOME", str(tmp_path))
    monkeypatch.setenv("PARITY_AVD", "Test_AVD")
    left, said, renewed = list(speeds), [], []
    monkeypatch.setattr(android_speed, "reading_ms", lambda adb: left.pop(0))
    monkeypatch.setattr(android_speed, "restart_emulator", lambda *a: renewed.append(a) or True)
    assert android_speed.keep_fast(said.append, tmp_path / "e.log", Phone()) == speeds[-1]
    assert bool(renewed) == restarted and not left
    assert ("PROBLEM" in said[-1]) == (speeds[-1] is None)


def test_a_phone_that_is_not_the_tools_own_emulator_is_left_alone(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.delenv("PARITY_AVD", raising=False)
    phone = Phone()
    assert android_speed.keep_fast(print, tmp_path / "e.log", phone) is None and phone.calls == []


def test_failed_restart_does_not_return_stale_reading(monkeypatch, tmp_path):
    (tmp_path / "emulator").mkdir()
    (tmp_path / "emulator" / "emulator").touch()
    (tmp_path / "emulator" / "emulator.exe").touch()
    monkeypatch.setenv("ANDROID_HOME", str(tmp_path))
    monkeypatch.setenv("PARITY_AVD", "Test_AVD")
    monkeypatch.setattr(android_speed, "reading_ms", lambda adb: 420)
    monkeypatch.setattr(android_speed, "restart_emulator", lambda *args: False)
    assert android_speed.keep_fast(lambda _: None, tmp_path / "e.log", Phone()) is None
