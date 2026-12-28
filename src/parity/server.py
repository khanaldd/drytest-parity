"""The self-hosted server both clients talk to, and its snapshot.

Every journey starts from the same snapshot of the server's data directory.
That is what makes the web run and the Android run comparable.
"""

from __future__ import annotations

import http.client
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from .errors import EnvError


class LocalServer:
    def __init__(
        self,
        *,
        command: list[str],
        data_dir: Path,
        snapshot_dir: Path,
        health_url: str,
        start_timeout_s: int,
        state_dir: Path,
    ) -> None:
        self._command = command
        self._data_dir = data_dir
        self._snapshot_dir = snapshot_dir
        self._health_url = health_url
        self._start_timeout_s = start_timeout_s
        self._pid_file = state_dir / "server.pid"
        self._log_file = state_dir / "server.log"
        self._process: subprocess.Popen[bytes] | None = None

    def set_log_file(self, path: Path) -> None:
        """Where the server's own output goes from the next start on (each run keeps its own)."""
        path.parent.mkdir(parents=True, exist_ok=True)
        self._log_file = path

    # ----- health -----

    def healthy(self) -> bool:
        try:
            with urllib.request.urlopen(self._health_url, timeout=3) as response:
                return response.status == 200
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
            # HTTPException: the reply was not HTTP. While nothing listens on a port in the system's
            # dynamic range, a connection to it can land on itself and read back its own request.
            return False

    def version(self) -> str:
        """The server's version string, if the health endpoint returns one."""
        try:
            with urllib.request.urlopen(self._health_url, timeout=3) as response:
                payload = json.loads(response.read())
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
            return "unknown"
        return str(payload.get("version", "unknown")) if isinstance(payload, dict) else "unknown"

    # ----- process -----

    def _recorded_pid(self) -> int | None:
        try:
            pid = int(self._pid_file.read_text(encoding="ascii").strip())
        except (OSError, ValueError):
            return None
        return pid if _alive(pid) else None

    def start(self) -> None:
        if self._recorded_pid() is not None:
            if self.healthy():
                return
            self.stop()
        if self.healthy():
            raise EnvError(
                f"something else is already answering at {self._health_url}; "
                "stop it or change [server] port in service.toml"
            )
        if not self._data_dir.is_dir():
            raise EnvError(f"server data directory {self._data_dir} does not exist; run: ./run.sh bootstrap")
        self._pid_file.parent.mkdir(parents=True, exist_ok=True)
        with self._log_file.open("ab") as log:
            try:
                self._process = subprocess.Popen(  # noqa: S603 - command comes from our own recipe
                    self._command, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                    **_detach_options(),
                )
            except FileNotFoundError as exc:
                raise EnvError(f"server binary not found: {self._command[0]}") from exc
        self._pid_file.write_text(str(self._process.pid), encoding="ascii")
        deadline = time.monotonic() + self._start_timeout_s
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                self._pid_file.unlink(missing_ok=True)
                raise EnvError(f"the server exited during start-up; see {self._log_file}")
            if self.healthy():
                return
            time.sleep(0.3)
        self.stop()
        raise EnvError(f"the server did not become healthy within {self._start_timeout_s}s; see {self._log_file}")

    def stop(self) -> None:
        own = self._process is not None
        pid = self._process.pid if self._process is not None else self._recorded_pid()
        if pid is not None and _alive(pid):
            _terminate(pid, own_child=own)
            if not self._wait_gone(pid, 15):
                _kill(pid)
                if not self._wait_gone(pid, 5):
                    raise EnvError(f"could not stop the server process {pid}")
        self._process = None
        self._pid_file.unlink(missing_ok=True)

    def _wait_gone(self, pid: int, timeout_s: float) -> bool:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._process is not None and self._process.pid == pid:
                if self._process.poll() is not None:  # reaps our own child
                    return True
            elif not _alive(pid):
                return True
            time.sleep(0.1)
        return False

    # ----- snapshot -----

    def has_snapshot(self) -> bool:
        return self._snapshot_dir.is_dir()

    def snapshot(self) -> None:
        """Save the data directory. The server must be stopped, so the files are consistent."""
        self.stop()
        if not self._data_dir.is_dir():
            raise EnvError(f"nothing to snapshot: {self._data_dir} does not exist")
        if self._snapshot_dir.exists():
            remove_tree(self._snapshot_dir)
        shutil.copytree(self._data_dir, self._snapshot_dir, symlinks=True)

    def restore(self) -> None:
        """Stop the server, put the snapshot back, and start it again."""
        if not self.has_snapshot():
            raise EnvError(f"no server snapshot at {self._snapshot_dir}; run: ./run.sh bootstrap")
        self.stop()
        if self._data_dir.exists():
            remove_tree(self._data_dir)
        shutil.copytree(self._snapshot_dir, self._data_dir, symlinks=True)
        self.start()


_WINDOWS = sys.platform == "win32"


class HostedService:
    """Takes LocalServer's place for a service on the internet, such as GitHub.

    There is nothing to start, stop, snapshot or restore. Each journey instead works in
    things made for that run alone ([[prepare]] / [[cleanup]] in service.toml, fixtures.py).
    """

    def __init__(self, web_url: str) -> None:
        self._web_url = web_url

    def set_log_file(self, path: Path) -> None:
        return None

    def healthy(self) -> bool:
        return True

    def version(self) -> str:
        return f"hosted: {self._web_url}"

    def start(self) -> None:
        return None

    def stop(self) -> None:
        return None

    def has_snapshot(self) -> bool:
        return True

    def snapshot(self) -> None:
        return None

    def restore(self) -> None:
        return None


def remove_tree(path: Path, attempts: int = 10) -> None:
    """Delete a folder tree, also on Windows.

    Git stores its objects as read-only files, which Windows refuses to delete, so
    the read-only flag is cleared first. A file can also be held open for a moment
    by a process that is just exiting, a virus scanner or a sync client, so a
    failed attempt is retried for a few seconds before the error is raised.
    """

    def clear_readonly_and_retry(function, name, _error) -> None:
        os.chmod(name, stat.S_IWRITE)
        function(name)

    for attempt in range(attempts):
        try:
            if sys.version_info >= (3, 12):
                shutil.rmtree(path, onexc=clear_readonly_and_retry)
            else:  # pragma: no cover - Python 3.11
                shutil.rmtree(path, onerror=clear_readonly_and_retry)
            return
        except FileNotFoundError:
            return
        except OSError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.5)


def _detach_options() -> dict[str, object]:
    """Start the server in its own process group, so Ctrl+C in this terminal does not reach it."""
    if _WINDOWS:
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def _alive(pid: int) -> bool:
    if _WINDOWS:
        return _alive_windows(pid)
    # An exited child of this process stays as a zombie until it is collected, and
    # signal 0 still reaches a zombie. Collect it if it is ours, and treat any zombie as gone.
    try:
        reaped, _ = os.waitpid(pid, os.WNOHANG)
        if reaped == pid:
            return False
    except ChildProcessError:
        pass  # not our child
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return not _is_zombie(pid)


def _is_zombie(pid: int) -> bool:
    """Linux: the process has exited but its parent has not collected it yet."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace")
    except OSError:
        return False  # no /proc (macOS) or the process is gone
    # The state follows the command name, which is in parentheses and may contain spaces.
    return stat.rsplit(")", 1)[-1].split()[:1] == ["Z"]


def _terminate(pid: int, *, own_child: bool) -> None:
    """Ask the process to stop, so it can close its database cleanly."""
    if not _WINDOWS:
        _signal(pid, signal.SIGTERM)
    elif own_child:
        # Our child leads its own process group (see _detach_options) and shares
        # this console, so it can receive Ctrl+Break. Go programs treat that as an
        # interrupt and shut down gracefully.
        try:
            os.kill(pid, signal.CTRL_BREAK_EVENT)
        except OSError:
            _kill(pid)
    else:
        # A server left behind by an earlier run: it is in another console, or none,
        # and its id may not be a process group of ours. Sending a console event to
        # such an id can reach every process on this console, including this one.
        # Stop it without asking; SQLite's journal keeps the database consistent.
        _kill(pid)


def _kill(pid: int) -> None:
    """Stop the process and its children without asking."""
    if _WINDOWS:
        _taskkill(pid)
    else:
        _signal(pid, signal.SIGKILL)


def _signal(pid: int, sig: signal.Signals) -> None:
    try:
        os.kill(pid, sig)
    except ProcessLookupError:
        pass


def _taskkill(pid: int) -> None:
    command = ["taskkill", "/PID", str(pid), "/T", "/F"]
    try:
        subprocess.run(command, capture_output=True, timeout=30, check=False)  # noqa: S603, S607
    except (OSError, subprocess.TimeoutExpired):
        pass  # the caller checks afterwards whether the process is gone


# Windows API constants for the liveness check.
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259
_ERROR_ACCESS_DENIED = 5


def _alive_windows(pid: int) -> bool:
    """True while a process with this id exists and has not exited.

    os.kill(pid, 0) must not be used on Windows: signal 0 is CTRL_C_EVENT there.
    """
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.CloseHandle.restype = wintypes.BOOL

    if pid <= 0:
        return False
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        # The process exists but belongs to someone we may not inspect.
        return ctypes.get_last_error() == _ERROR_ACCESS_DENIED
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True
        # A process that really exits with 259 is reported as alive; Gitea does not do that.
        return code.value == _STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)
