"""Recipe for a self-hosted Gitea test server.

Creates a private Gitea instance inside the project folder (SQLite, bound to
127.0.0.1), one test account, one API token, and a small fixed data set. The
Android emulator reaches it at 10.0.2.2, which maps to the host's 127.0.0.1.
"""

from __future__ import annotations

import base64
import subprocess
from collections.abc import Callable
from pathlib import Path

from ..config import ServiceConfig
from ..errors import EnvError
from ..server import LocalServer, remove_tree
from ..state import http_json

SEED_REPO = "demo"


def config_path(data_dir: Path) -> Path:
    return data_dir / "app.ini"


def server_command(service: ServiceConfig, data_dir: Path) -> list[str]:
    return [service.server.binary, "web", "--config", str(config_path(data_dir)), "--work-path", str(data_dir)]


def _ini_path(path: Path) -> str:
    """A path for app.ini. Forward slashes work on every platform and need no escaping."""
    return path.as_posix()


def _app_ini(service: ServiceConfig, data_dir: Path) -> str:
    port = service.server.port
    return f"""\
APP_NAME = Parity test server
RUN_MODE = prod
WORK_PATH = {_ini_path(data_dir)}

[server]
PROTOCOL = http
HTTP_ADDR = 127.0.0.1
HTTP_PORT = {port}
; The same address the tool uses (ServerConfig.url), so links and cookies match.
DOMAIN = 127.0.0.1
ROOT_URL = {service.server.url}/
DISABLE_SSH = true
START_SSH_SERVER = false
; Keep every SSH file inside the test folder. Without these two lines Gitea
; rewrites ~/.ssh/authorized_keys of the user who starts it.
SSH_ROOT_PATH = {_ini_path(data_dir / 'ssh')}
SSH_CREATE_AUTHORIZED_KEYS_FILE = false
OFFLINE_MODE = true
LFS_START_SERVER = false

[database]
DB_TYPE = sqlite3
PATH = {_ini_path(data_dir / 'data' / 'gitea.db')}

[repository]
ROOT = {_ini_path(data_dir / 'data' / 'repositories')}
DEFAULT_BRANCH = main

[security]
INSTALL_LOCK = true
PASSWORD_COMPLEXITY = off
MIN_PASSWORD_LENGTH = 8

[service]
DISABLE_REGISTRATION = true
REQUIRE_SIGNIN_VIEW = false
ENABLE_CAPTCHA = false

[session]
PROVIDER = file
SESSION_LIFE_TIME = 315360000

[picture]
DISABLE_GRAVATAR = true

[actions]
ENABLED = false

[packages]
ENABLED = false

[mailer]
ENABLED = false

[cron.update_checker]
ENABLED = false

[other]
SHOW_FOOTER_VERSION = false

[log]
MODE = console
LEVEL = Warn
"""


def _run(command: list[str], what: str) -> str:
    try:
        result = subprocess.run(  # noqa: S603
            command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180
        )
    except FileNotFoundError as exc:
        raise EnvError(
            f"{command[0]} was not found; install Gitea (macOS: brew install gitea; Windows: see README), "
            "or set [server] binary in service.toml to its full path"
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise EnvError(f"{what} timed out") from exc
    if result.returncode != 0:
        raise EnvError(f"{what} failed: {(result.stderr or result.stdout).strip()[-600:]}")
    return result.stdout


def bootstrap(service: ServiceConfig, data_dir: Path, server: LocalServer, log: Callable[[str], None]) -> dict[str, str]:
    """Build the server from nothing and snapshot it. Returns the secrets to store."""
    server.stop()
    if data_dir.exists():
        remove_tree(data_dir)
    (data_dir / "data").mkdir(parents=True)
    ini = config_path(data_dir)
    ini.write_text(_app_ini(service, data_dir), encoding="utf-8")
    base = [service.server.binary, "--config", str(ini), "--work-path", str(data_dir)]
    account = service.account

    log("  creating the database")
    _run([*base, "migrate"], "gitea migrate")
    log(f"  creating the test account '{account.username}'")
    _run(
        [*base, "admin", "user", "create", "--username", account.username, "--password", account.password,
         "--email", account.email, "--admin", "--must-change-password=false"],
        "creating the test account",
    )

    log("  starting the server")
    server.start()
    url = service.server.url
    basic = base64.b64encode(f"{account.username}:{account.password}".encode()).decode()

    status, reply = http_json(
        "POST", f"{url}/api/v1/users/{account.username}/tokens",
        {"Authorization": f"Basic {basic}"}, {"name": "parity", "scopes": ["all"]},
    )
    if status != 201 or not isinstance(reply, dict) or not reply.get("sha1"):
        raise EnvError(f"could not create an API token (HTTP {status}): {reply}")
    token = str(reply["sha1"])
    auth = {"Authorization": f"token {token}"}

    log(f"  seeding repository '{SEED_REPO}' with one issue")
    status, reply = http_json(
        "POST", f"{url}/api/v1/user/repos", auth,
        {"name": SEED_REPO, "description": "Seed repository", "private": False, "auto_init": True,
         "default_branch": "main"},
    )
    if status != 201:
        raise EnvError(f"could not create the seed repository (HTTP {status}): {reply}")
    status, reply = http_json(
        "POST", f"{url}/api/v1/repos/{account.username}/{SEED_REPO}/issues", auth,
        {"title": "Seed issue", "body": "This issue exists before every journey."},
    )
    if status != 201:
        raise EnvError(f"could not create the seed issue (HTTP {status}): {reply}")

    log("  saving the snapshot")
    server.snapshot()
    return {"token": token}
