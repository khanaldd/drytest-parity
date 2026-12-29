"""Is the emulator still as fast as it was when it started?

An emulator that runs for hours gets slow, and restarting Android inside it does not help: after 11 hours one reading
of the screen took 390 to 625 ms and nearly all processor time went to the kernel; the same emulator program started anew
took 55 to 140 ms (2026-12-22). Over that day a tap went from 1.0 to 1.8 s in every app, so runs of the morning and of
the evening could not be compared by time. The batch runner looks before each app run.

On 2026-12-23 the emulator stopped answering within a minute, in the middle of a run (four hours old; the PC had just been
unplugged): 26 s for a step instead of 5, no reading in 30 s. The look before the next bug only said that it could not measure.
A phone that gives no reading is started anew as well."""
from __future__ import annotations

import os
import re
import time
from collections.abc import Callable
from pathlib import Path
from statistics import median
from typing import Any

from ..errors import EnvError
from .android import _REMOTE_NOIDLE_DEX, NOIDLE_DEX, Adb
from .android_agent import AgentLink, LinkError, Refused
from .android_device import EMULATOR_ARGS, launch_detached

# Reading the start page of Android's own Settings; 125 to 140 when fresh, 390 and more when worn. Another computer has
# another normal value: PARITY_SLOW_MS sets it there.
SLOW_MS = int(os.environ.get("PARITY_SLOW_MS") or 260)
SERIAL = "emulator-5554"


def reading_ms(adb: Any, link: Any = None, clock: Callable[[], float] = time.monotonic,
               sleep: Callable[[float], None] = time.sleep) -> int | None:
    """The median time of one screen reading in ms; None when the phone cannot be asked."""
    try:
        adb.shell("am start -W -n com.android.settings/.Settings", check=False)
        sleep(2.0)
        link = link or AgentLink(adb, NOIDLE_DEX, _REMOTE_NOIDLE_DEX)
        link.start()
        try:
            taken = []
            for _ in range(15):
                begun = clock()
                link.observe(0, 0, 0)
                taken.append(clock() - begun)
        finally:
            link.stop()
        adb.shell("am force-stop com.android.settings", check=False)
        adb.shell("input keyevent KEYCODE_HOME", check=False)
        return round(median(taken) * 1000)
    except (EnvError, LinkError, Refused, OSError):
        return None


def restart_emulator(adb: Any, emulator: str, avd: str, log: Path, launch: Callable[..., Any] = launch_detached,
                     sleep: Callable[[float], None] = time.sleep, tries: int = 90) -> bool:
    """End the emulator and start the same virtual device anew. Its apps and data stay; True when it is ready."""
    adb.run("emu", "kill", check=False)
    for _ in range(30):
        if adb.run("get-state", check=False).strip() != "device":
            break
        sleep(1.0)
    sleep(3.0)  # the ended program still holds the virtual device for a moment
    launch([emulator, "-avd", avd, "-port", SERIAL.rsplit("-", 1)[1], *EMULATOR_ARGS], log)
    for _ in range(tries):
        sleep(2.0)
        if (adb.shell("getprop sys.boot_completed", check=False).strip() == "1"
                and "package:" in adb.shell("pm path android", check=False)):
            sleep(30.0)  # Android's own work after a start
            return True
    return False


def keep_fast(say: Callable[[str], None], log: Path, adb: Any = None) -> int | None:
    """Look at the phone's speed and renew the emulator when it has become slow. Returns the reading time in ms.

    Only the emulator this tool uses (PARITY_AVD names its virtual device); any other phone is left alone."""
    avd = os.environ.get("PARITY_AVD", "")
    sdk = Path(os.environ.get("ANDROID_HOME") or Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk")
    emulator = sdk / "emulator" / ("emulator.exe" if os.name == "nt" else "emulator")
    adb = adb or Adb(serial=SERIAL, adb_path=str(sdk / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")))
    if not avd:
        return None
    before = reading_ms(adb)
    say("the phone does not answer" if before is None else f"the phone reads a screen in {before} ms")
    if not emulator.is_file() or (before is not None and before <= SLOW_MS):
        return before
    say(f"the emulator {'hangs' if before is None else 'has become slow'}: it is started anew")
    if not restart_emulator(adb, str(emulator), avd, log):
        say("PROBLEM: the emulator did not come back within three minutes")
        return None
    after = reading_ms(adb)
    say("PROBLEM: the phone does not answer after the new start either" if after is None
        else f"the phone reads a screen in {after} ms after the new start")
    return after


def stop_apps(adb: Any = None) -> None:
    """Stop every app that was installed on the phone; Android's own go on."""
    sdk = Path(os.environ.get("ANDROID_HOME") or Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk")
    adb = adb or Adb(serial=SERIAL, adb_path=str(sdk / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")))
    for package in re.findall(r"^package:([\w.]+)\s*$", adb.shell("pm list packages -3", check=False) or "", re.M):
        adb.shell(f"am force-stop {package}", check=False)
