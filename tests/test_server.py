"""The local server's process handling and the Gitea app.ini, on the real operating system.

These start real child processes: a tiny HTTP server stands in for Gitea.
"""

from __future__ import annotations

import os
import socket
import stat
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from parity import server as server_module
from parity.config import load_config
from parity.errors import EnvError
from parity.server import LocalServer, remove_tree
from parity.services import gitea

SHIPPED = Path(__file__).resolve().parent.parent / "config" / "gitea"

STAND_IN = textwrap.dedent(
    """
    import http.server, sys

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b'{"version": "stand-in"}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    http.server.HTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
    """
)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def make_server(tmp_path: Path, port: int, timeout_s: int = 20) -> LocalServer:
    script = tmp_path / "stand_in.py"
    script.write_text(STAND_IN, encoding="utf-8")
    data_dir = tmp_path / "data"
    data_dir.mkdir(exist_ok=True)
    (data_dir / "file.txt").write_text("original", encoding="utf-8")
    return LocalServer(
        command=[sys.executable, str(script), str(port)],
        data_dir=data_dir,
        snapshot_dir=tmp_path / "snapshot",
        health_url=f"http://127.0.0.1:{port}/health",
        start_timeout_s=timeout_s,
        state_dir=tmp_path / "state",
    )


def wait_until(predicate, timeout_s: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.1)
    return predicate()


# ----- liveness -----


def test_alive_is_true_for_this_process_and_does_not_signal_it():
    # On Windows os.kill(pid, 0) would send Ctrl+C here and interrupt the test run.
    assert server_module._alive(os.getpid())


def test_alive_is_false_for_an_exited_process():
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait(timeout=30)
    assert not server_module._alive(child.pid)


def test_alive_is_false_for_impossible_ids():
    assert not server_module._alive(2**31 - 2)


def test_alive_is_true_for_a_running_child():
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        assert server_module._alive(child.pid)
    finally:
        child.kill()
        child.wait(timeout=30)
    assert not server_module._alive(child.pid)


def test_kill_stops_a_process_this_session_did_not_start_as_its_own():
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        server_module._kill(child.pid)
        child.wait(timeout=15)
    finally:
        if child.poll() is None:
            child.kill()
    assert not server_module._alive(child.pid)


# ----- start, stop, snapshot -----


def test_start_stop_and_pid_file(tmp_path):
    port = free_port()
    server = make_server(tmp_path, port)
    server.start()
    try:
        assert server.healthy()
        assert server.version() == "stand-in"
        pid = int((tmp_path / "state" / "server.pid").read_text(encoding="ascii"))
        assert server_module._alive(pid)
        server.start()  # already running: a no-op
    finally:
        server.stop()
    assert not server.healthy()
    assert not server_module._alive(pid)
    assert not (tmp_path / "state" / "server.pid").exists()
    server.stop()  # stopping twice is harmless


def test_stop_reaches_a_server_left_behind_by_an_earlier_run(tmp_path):
    port = free_port()
    first = make_server(tmp_path, port)
    first.start()
    pid = int((tmp_path / "state" / "server.pid").read_text(encoding="ascii"))
    leftover = first._process
    try:
        # A new invocation only knows the pid file, not the process object.
        second = make_server(tmp_path, port)
        second.stop()
        assert wait_until(lambda: leftover.poll() is not None, 15)
        assert not server_module._alive(pid)
        assert not second.healthy()
        assert not (tmp_path / "state" / "server.pid").exists()
    finally:
        if leftover.poll() is None:
            leftover.kill()
        leftover.wait(timeout=15)


def test_start_after_a_leftover_reuses_the_healthy_server(tmp_path):
    port = free_port()
    first = make_server(tmp_path, port)
    first.start()
    leftover = first._process
    try:
        second = make_server(tmp_path, port)
        second.start()  # the recorded server is alive and healthy: nothing new is started
        assert second._process is None
        second.stop()
        assert wait_until(lambda: leftover.poll() is not None, 15)
    finally:
        if leftover.poll() is None:
            leftover.kill()
        leftover.wait(timeout=15)


def test_a_stale_pid_file_is_ignored(tmp_path):
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait(timeout=30)
    port = free_port()
    server = make_server(tmp_path, port)
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "server.pid").write_text(str(child.pid), encoding="ascii")
    server.start()
    try:
        assert server.healthy()
    finally:
        server.stop()


def test_a_reply_that_is_not_http_is_not_healthy(tmp_path):
    # A connection to a dynamic port nobody listens on can land on itself: the client then
    # reads back its own request line. That must mean "not up yet", not a crash of start().
    with socket.create_server(("127.0.0.1", 0)) as listener:

        def echo() -> None:
            for _ in range(2):
                connection, _address = listener.accept()
                with connection:
                    connection.sendall(connection.recv(4096))

        thread = threading.Thread(target=echo, daemon=True)
        thread.start()
        server = make_server(tmp_path, listener.getsockname()[1])
        assert server.healthy() is False
        assert server.version() == "unknown"
        thread.join(timeout=5)


def test_another_program_on_the_port_is_refused(tmp_path):
    port = free_port()
    (tmp_path / "other").mkdir()
    other = make_server(tmp_path / "other", port)
    other.start()
    try:
        server = make_server(tmp_path, port)
        with pytest.raises(EnvError, match="something else is already answering"):
            server.start()
    finally:
        other.stop()


def test_a_server_that_exits_during_start_up_is_reported(tmp_path):
    server = LocalServer(
        command=[sys.executable, "-c", "raise SystemExit(4)"],
        data_dir=tmp_path,
        snapshot_dir=tmp_path / "snapshot",
        health_url=f"http://127.0.0.1:{free_port()}/health",
        start_timeout_s=20,
        state_dir=tmp_path / "state",
    )
    with pytest.raises(EnvError, match="exited during start-up"):
        server.start()
    assert not (tmp_path / "state" / "server.pid").exists()


def test_a_missing_binary_is_reported(tmp_path):
    server = LocalServer(
        command=[str(tmp_path / "no-such-server.exe")],
        data_dir=tmp_path,
        snapshot_dir=tmp_path / "snapshot",
        health_url=f"http://127.0.0.1:{free_port()}/health",
        start_timeout_s=5,
        state_dir=tmp_path / "state",
    )
    with pytest.raises(EnvError, match="server binary not found"):
        server.start()


def test_snapshot_and_restore_round_trip(tmp_path):
    port = free_port()
    server = make_server(tmp_path, port)
    server.start()
    server.snapshot()  # stops the server first, so files are not in use
    assert not server.healthy()
    (tmp_path / "data" / "file.txt").write_text("changed by a journey", encoding="utf-8")
    server.restore()
    try:
        assert server.healthy()
        assert (tmp_path / "data" / "file.txt").read_text(encoding="utf-8") == "original"
    finally:
        server.stop()


# ----- Gitea app.ini -----


def test_app_ini_uses_forward_slashes_and_keeps_ssh_off(tmp_path):
    service = load_config(SHIPPED).service
    data_dir = tmp_path / "gitea data"
    ini = gitea._app_ini(service, data_dir)
    path_lines = [line for line in ini.splitlines() if line.split("=")[0].strip()
                  in ("WORK_PATH", "SSH_ROOT_PATH", "PATH", "ROOT")]
    assert len(path_lines) == 4
    for line in path_lines:
        value = line.split("=", 1)[1].strip()
        assert "\\" not in value
        assert value.startswith(data_dir.as_posix())
    assert "DISABLE_SSH = true" in ini
    assert "START_SSH_SERVER = false" in ini
    assert "SSH_CREATE_AUTHORIZED_KEYS_FILE = false" in ini
    assert f"SSH_ROOT_PATH = {(data_dir / 'ssh').as_posix()}" in ini


def test_server_address_is_ipv4_everywhere(tmp_path):
    # localhost would cost about 2 s per request on Windows (IPv6 tried first).
    service = load_config(SHIPPED).service
    assert service.server.url == f"http://127.0.0.1:{service.server.port}"
    ini = gitea._app_ini(service, tmp_path)
    assert "HTTP_ADDR = 127.0.0.1" in ini
    assert f"ROOT_URL = http://127.0.0.1:{service.server.port}/" in ini
    assert "localhost" not in ini


def test_gitea_command_output_is_decoded_as_utf8(tmp_path):
    script = tmp_path / "speak.py"
    script.write_text("import sys; sys.stdout.buffer.write('Gr\\u00fc\\u00dfe \\u2713'.encode('utf-8'))",
                      encoding="utf-8")
    assert gitea._run([sys.executable, str(script)], "speaking") == "Grüße ✓"


def test_gitea_missing_binary_names_the_setting(tmp_path):
    with pytest.raises(EnvError, match=r"\[server\] binary"):
        gitea._run([str(tmp_path / "gitea-missing.exe"), "migrate"], "gitea migrate")


# ----- removing folders -----


def test_remove_tree_deletes_read_only_files(tmp_path):
    # Git writes its objects read-only; Windows refuses to delete such files directly.
    folder = tmp_path / "repo.git" / "objects" / "03"
    folder.mkdir(parents=True)
    locked = folder / "1e7178"
    locked.write_bytes(b"blob")
    locked.chmod(stat.S_IREAD)
    remove_tree(tmp_path / "repo.git")
    assert not (tmp_path / "repo.git").exists()


def test_remove_tree_of_a_missing_folder_is_harmless(tmp_path):
    remove_tree(tmp_path / "never-created")


def test_snapshot_and_restore_handle_read_only_files(tmp_path):
    port = free_port()
    server = make_server(tmp_path, port)
    readonly = tmp_path / "data" / "object"
    readonly.write_bytes(b"blob")
    readonly.chmod(stat.S_IREAD)
    server.snapshot()
    server.snapshot()  # replaces a snapshot that holds a read-only file
    server.restore()   # replaces a data folder that holds a read-only file
    try:
        assert readonly.read_bytes() == b"blob"
    finally:
        server.stop()


@pytest.mark.skipif(sys.platform == "win32", reason="zombie processes exist on Linux and macOS")
def test_an_exited_child_that_was_not_collected_counts_as_gone():
    import signal

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        os.kill(child.pid, signal.SIGKILL)
        assert wait_until(lambda: not server_module._alive(child.pid), 10)
    finally:
        if child.poll() is None:
            child.kill()
