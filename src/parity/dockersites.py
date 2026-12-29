"""Test servers in Docker Desktop for the second set of sites.

  ./servers.sh list            every site: its address, whether it runs, whether its account exists
  ./servers.sh up <site>       start it; the first time also create the test account and API key
  ./servers.sh down <site>     stop it; its data stays
  ./servers.sh reset <site>    stop it and delete its data, its saved account and saved sign-ins
  ./servers.sh logs <site>     follow its log
  ./servers.sh info <site>     where it is and how to sign in to it by hand

Each site is docker/<site>/compose.yml, run as the Compose project "parity-<site>". Ports
are published on 127.0.0.1 only, so nothing is reachable from the network; the emulator reaches
them at 10.0.2.2:<port>. The data lives in Docker volumes, not in the OneDrive folder.

The test account and its API key are made through the server's own API or command line, never by
hand, and kept in <state>/servers.env (PARITY_<SITE>_PASSWORD, PARITY_<SITE>_TOKEN), which the
tool reads when it starts. Neither value is ever printed.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import string
import subprocess
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import ServiceConfig, load_config
from .dates import host_timezone
from .docker_ownership import PREFIX
from .dotenv import parse_env_text
from .errors import ConfigError, EnvError
from .files import swap_in
from .server import remove_tree
from .sites import host_of
from .state import api_headers, http_json

Log = Callable[[str], None]
Runner = Callable[..., subprocess.CompletedProcess[str]]


# What a busy registry or a short break of the network says while images are downloaded (2026-12-28: ghcr.io, "toomanyrequests").
IMAGE_NOT_SENT = re.compile(r"toomanyrequests|too many requests|TLS handshake timeout|i/o timeout|connection reset|unexpected EOF|"
                            r"50[0234] (Internal|Bad|Service|Gateway)", re.I)
IMAGE_PAUSES_S = (15, 30, 60)


@dataclass
class SiteContext:
    """What a site's account recipe gets: the server's address, the account to make, and Docker."""

    name: str
    base_url: str
    username: str
    email: str
    password: str
    log: Log
    compose: Callable[..., str]
    http: Callable[..., tuple[int, Any]] = http_json

    def first_answer(self, url: str, headers: dict[str, str], limit_s: float = 120.0) -> tuple[int, Any]:
        """The answer to a set-up's first question to an app that was added a moment ago: asked again while the server does not know
        the app yet (404) or refuses for a while (429, 503). Two Nextcloud servers failed there on GitHub (2026-12-29)."""
        deadline = time.monotonic() + limit_s
        while True:
            status, answer = self.http("GET", url, headers)
            if status not in (404, 429, 503) or time.monotonic() > deadline:
                return status, answer
            time.sleep(3)

    def wait_for(self, url: str, limit_s: float = 180.0) -> None:
        """Until `url` answers with 200. A helper container that still starts refuses or drops the connection, which is no
        failure yet (collect-3033 ended its set-up there, 2026-12-24)."""
        deadline = time.monotonic() + limit_s
        while True:
            try:
                status = self.http("GET", url, {})[0]
            except EnvError as exc:
                status = str(exc)
            if status == 200:
                return
            if time.monotonic() > deadline:
                raise EnvError(f"{url} did not answer within {limit_s:.0f} s ({status}); see: ./servers.sh logs {self.name}")
            time.sleep(2)

    def run(self, service: str, *command: str) -> str:
        """A command inside one of the site's running containers (docker compose exec -T)."""
        return self.compose("exec", "-T", service, *command)


@dataclass(frozen=True)
class DockerSite:
    name: str
    ready_path: str  # any HTTP answer here means the server is up
    first_start_s: int  # the first start downloads images and prepares the database
    make_account: Callable[[SiteContext], str]  # creates the test account; returns its API token
    sign_in: str  # what the Android app asks for, shown by `info`
    notes: str = ""


SITES: dict[str, DockerSite] = {}  # filled in by docker_recipes.py


def new_password() -> str:
    """Letters and digits only: adb types printable ASCII, and no shell or URL ever needs quoting."""
    alphabet = string.ascii_letters + string.digits
    while True:
        password = "Pt" + "".join(secrets.choice(alphabet) for _ in range(18))
        if any(c.isdigit() for c in password) and any(c.islower() for c in password[2:]):
            return password


# ----- servers.env -----


def read_servers_env(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    return parse_env_text(path.read_text(encoding="utf-8"), str(path))


@contextmanager
def _file_lock(path: Path, *, wait_s: float = 20.0, stale_s: float = 60.0) -> Iterator[None]:
    """An exclusive lock for `path`, shared by every process (several servers.sh may run at once)."""
    lock = path.with_name(path.name + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + wait_s
    while True:
        try:
            handle = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(handle)
            break
        except (FileExistsError, PermissionError):
            # On Windows a lock file that is being deleted at this moment answers 'permission denied'
            # instead of 'exists'. Both mean: someone holds it, try again.
            try:
                if time.time() - lock.stat().st_mtime > stale_s:
                    lock.unlink(missing_ok=True)  # left behind by a process that died
                    continue
            except OSError:
                pass
            if time.monotonic() > deadline:
                raise EnvError(f"could not lock {path}: another servers.sh is writing it") from None
            time.sleep(0.05)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def update_servers_env(path: Path, changes: dict[str, str], remove: tuple[str, ...] = ()) -> None:
    """Add or change `changes` and delete `remove`, keeping everything else another process wrote meanwhile.

    The file is read again under a lock, so two servers.sh running at once never lose each other's entries.
    Owner-only on systems that have file modes.
    """
    with _file_lock(path):
        values = read_servers_env(path)
        values.update(changes)
        for key in remove:
            values.pop(key, None)
        lines = ["# Test accounts of the Docker servers (servers.sh). Written by the tool; do not commit."]
        lines += [f"{key}={value}" for key, value in sorted(values.items())]
        temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        temporary.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
        swap_in(temporary, path)
        try:
            path.chmod(0o600)
        except OSError:
            pass


# ----- the manager -----


class Servers:
    def __init__(
        self,
        root: Path,
        env_file: Path,
        sessions_dir: Path,
        log: Log,
        *,
        runner: Runner = subprocess.run,
        http: Callable[..., tuple[int, Any]] = http_json,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.root = root
        self.env_file = env_file
        self.sessions_dir = sessions_dir
        self.log = log
        self._runner = runner
        self._http = http
        self._sleep = sleep
        self._clock = clock
        self._extra_env: dict[str, str] = {}  # passed to every docker command (the account's password)

    # ----- lookups -----

    def site(self, name: str) -> tuple[DockerSite, ServiceConfig]:
        site = SITES.get(name)
        if site is None:
            known = ", ".join(sorted(SITES)) or "none"
            raise ConfigError(f"'{name}' is not a Docker test server; known: {known}")
        service = load_config(self.root / "config" / name).service
        if not service.server.hosted or host_of(service.server.url) != "127.0.0.1":
            raise ConfigError(f"config/{name}/service.toml must describe a hosted server at http://127.0.0.1:<port>")
        return site, service

    def compose_file(self, name: str) -> Path:
        path = self.root / "docker" / name / "compose.yml"
        if not path.is_file():
            raise ConfigError(f"missing {path}")
        return path

    # ----- Docker -----

    def _docker(self, *args: str, timeout: float = 1800, check: bool = True) -> str:
        try:
            result = self._runner(["docker", *args], capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=timeout, env={**os.environ, "PARITY_TZ": host_timezone(), **self._extra_env})
        except FileNotFoundError as exc:
            raise EnvError("the docker command was not found; install Docker Desktop and open it once") from exc
        except subprocess.TimeoutExpired as exc:
            raise EnvError(f"docker {' '.join(args[:4])} did not finish within {int(timeout)} s") from exc
        if check and result.returncode != 0:
            raise EnvError(f"docker {' '.join(args[:6])} failed: {(result.stderr or result.stdout).strip()[-800:]}")
        return result.stdout

    def compose(self, name: str, *args: str, timeout: float = 1800, check: bool = True) -> str:
        return self._docker("compose", "-f", str(self.compose_file(name)), "-p", f"{PREFIX}{name}", *args,
                            timeout=timeout, check=check)

    def _verify_checkout_project(self, name: str, service: ServiceConfig, *, creating: bool = False) -> None:
        """Do not mutate a project or credentials merely because its global name matches."""
        from .docker_ownership import owner_for, verify_project

        root = self.root.resolve()
        for path in (self.env_file, self.sessions_dir, self.sessions_dir / name):
            if path.is_symlink() or not path.resolve().is_relative_to(root) or path.resolve() != path.absolute():
                raise EnvError(f"Docker ownership check refused for {PREFIX}{name}: "
                               "cached state is outside the checkout or linked. No project or credentials changed")

        def compose_config():
            # Compose interpolation is read-only and gets no token or stored credentials.
            prior = self._extra_env
            try:
                self._extra_env = {service.account.password_env: "ownership-validation-only",
                                   "PARITY_CHECKOUT_OWNER": owner_for(root)}
                return json.loads(self.compose(name, "config", "--format", "json", timeout=30))
            finally:
                self._extra_env = prior

        verify_project(root, name, service, lambda *args: self._docker(*args, timeout=30),
                       compose_config, creating=creating)

    def require_docker(self) -> None:
        try:
            self._docker("info", "--format", "{{.ServerVersion}}", timeout=60)
        except EnvError as exc:
            raise EnvError("Docker Desktop is not running: open it, wait until it shows 'Engine running', "
                           f"and run this again ({exc})") from exc

    def running(self, name: str) -> bool:
        return bool(self.compose(name, "ps", "--status", "running", "-q", timeout=60, check=False).strip())

    # ----- the account -----

    def token_works(self, service: ServiceConfig, token: str) -> bool:
        url = service.server.api_base + service.server.health_path
        try:
            status, reply = self._http("GET", url, api_headers(service, token))
        except EnvError:
            return False
        if status != 200:
            return False
        field = service.server.account_field
        return not field or (isinstance(reply, dict) and str(reply.get(field)) == service.account.username)

    def _token_accepted_soon(self, service: ServiceConfig, token: str, tries: int = 15) -> bool:
        """A new key, asked for a while: a helper container beside the server may answer some seconds after it
        (Etar #2019 on 2026-12-22: refused once, accepted a moment later)."""
        for left in range(tries - 1, -1, -1):
            if self.token_works(service, token):
                return True
            if left:
                self._sleep(2.0)
        return False

    def wait_until_up(self, url: str, timeout_s: float) -> None:
        deadline = self._clock() + timeout_s
        next_note = self._clock() + 30
        while True:
            try:
                status, _ = self._http("GET", url, {})
                if status < 500:
                    return
            except EnvError:
                pass
            if self._clock() >= deadline:
                raise EnvError(f"{url} did not answer within {int(timeout_s)} s; see: ./servers.sh logs <site>")
            if self._clock() >= next_note:
                self.log("  still starting (the first start downloads images and prepares the database)")
                next_note = self._clock() + 30
            self._sleep(3.0)

    # ----- commands -----

    def up(self, name: str) -> None:
        site, service = self.site(name)
        self.require_docker()
        self._verify_checkout_project(name, service, creating=True)
        base = service.server.url
        values = read_servers_env(self.env_file)
        token_key, password_key = service.api.token_env, service.account.password_env
        if not values.get(password_key):
            # The server is created with this password, so it is chosen and saved before it starts.
            values[password_key] = new_password()
            update_servers_env(self.env_file, {password_key: values[password_key]})
        from .docker_ownership import owner_for
        self._extra_env = {password_key: values[password_key], "PARITY_CHECKOUT_OWNER": owner_for(self.root)}
        self.log(f"Starting '{name}' in Docker (project {PREFIX}{name}); the first start can take several minutes")
        for pause_s in (*IMAGE_PAUSES_S, None):  # `up` goes on where the last try stopped
            try:
                self.compose(name, "up", "-d")
                break
            except EnvError as exc:
                if pause_s is None or not IMAGE_NOT_SENT.search(str(exc)):
                    raise
                self.log(f"  the server's images did not arrive; once more in {pause_s} s ({str(exc)[-150:]})")
                self._sleep(pause_s)
        self.wait_until_up(base + site.ready_path, site.first_start_s)
        self.log(f"  {name} answers at {base}")
        token = values.get(token_key, "")
        if token and self.token_works(service, token):
            self.log(f"  the test account '{service.account.username}' and its API key work")
        else:
            password = values[password_key]
            self.log(f"  creating the test account '{service.account.username}' and its API key")
            context = SiteContext(
                name=name, base_url=base, username=service.account.username, email=service.account.email,
                password=password, log=self.log,
                compose=lambda *args: self.compose(name, *args, timeout=600), http=self._http,
            )
            token = site.make_account(context)
            if not self._token_accepted_soon(service, token):
                raise EnvError(f"the API key made for '{name}' is not accepted by "
                               f"{service.server.api_base}{service.server.health_path}")
            values[token_key] = token
            update_servers_env(self.env_file, {token_key: token})
            self.log(f"  saved in {self.env_file} as {password_key} and {token_key} (never printed)")
        self.info(name)

    def down(self, name: str) -> None:
        _, service = self.site(name)
        self.require_docker()
        self._verify_checkout_project(name, service)
        from .docker_ownership import owner_for
        self._extra_env = {service.account.password_env: read_servers_env(self.env_file).get(service.account.password_env) or "stop-only",
                           "PARITY_CHECKOUT_OWNER": owner_for(self.root)}
        self.compose(name, "down")
        self.log(f"Stopped '{name}'. Its data is kept; ./servers.sh up {name} starts it again.")

    def reset(self, name: str) -> None:
        _, service = self.site(name)
        self.require_docker()
        self._verify_checkout_project(name, service)
        # A compose file requires the account's password even to stop the server. After an earlier reset there is
        # none saved (2026-12-07: a second reset of waterfly-255 failed); a placeholder then serves `down`, which
        # creates nothing with it.
        password_key = service.account.password_env
        from .docker_ownership import owner_for
        self._extra_env = {password_key: read_servers_env(self.env_file).get(password_key) or "reset-only",
                           "PARITY_CHECKOUT_OWNER": owner_for(self.root)}
        self.compose(name, "down", "--volumes", "--remove-orphans")
        update_servers_env(self.env_file, {}, remove=(service.api.token_env, password_key))
        sessions = self.sessions_dir / name
        if sessions.is_dir():
            if sessions.resolve().parent != self.sessions_dir.resolve() or sessions.is_symlink():
                raise EnvError(f"unexpected saved sign-in directory: {sessions}")

            remove_tree(sessions)
        self.log(f"Deleted '{name}': its data, its test account and the saved sign-ins. "
                 f"./servers.sh up {name} starts it from nothing.")

    def logs(self, name: str) -> None:
        self.site(name)
        subprocess.run(["docker", "compose", "-f", str(self.compose_file(name)), "-p", f"{PREFIX}{name}",  # noqa: S603
                        "logs", "--follow", "--tail", "100"], check=False)

    def info(self, name: str) -> None:
        site, service = self.site(name)
        port = service.server.url.rsplit(":", 1)[-1]
        self.log(f"{name}:")
        self.log(f"  website          {service.server.url}")
        self.log(f"  from the app     http://{service.android.host or '10.0.2.2:' + port}")
        self.log(f"  account          {service.account.username}")
        self.log(f"  password         in {self.env_file}, as {service.account.password_env}")
        self.log(f"  app signs in by  {site.sign_in}")
        if site.notes:
            self.log(f"  note             {site.notes}")
        self.log(f"  next             ./web.sh {name}    then    ./app.sh {name}")

    def list(self) -> None:
        values = read_servers_env(self.env_file)
        docker_ok = True
        try:
            self.require_docker()
        except EnvError as exc:
            docker_ok = False
            self.log(str(exc))
        self.log(f"{'site':<11} {'website':<24} {'state':<10} account")
        for name in sorted(SITES):
            try:
                _, service = self.site(name)
            except ConfigError as exc:
                self.log(f"{name:<11} (configuration problem: {exc})")
                continue
            state = ("running" if self.running(name) else "stopped") if docker_ok else "unknown"
            account = "made" if values.get(service.api.token_env) else "not yet"
            self.log(f"{name:<11} {service.server.url:<24} {state:<10} {account}")
        self.log("Start one with: ./servers.sh up <site>")


def load_recipe_files(root: Path) -> None:
    """Import docker/<site>/recipe.py for every site. A recipe registers its DockerSite in SITES."""
    import importlib.util

    for path in sorted((root / "docker").glob("*/recipe.py")):
        name = "parity_recipe_" + re.sub(r"\W", "_", path.parent.name)
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is None or spec.loader is None:
            raise ConfigError(f"cannot load {path}")
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except Exception as exc:  # noqa: BLE001 - one broken recipe must not hide the others
            raise ConfigError(f"{path} could not be loaded: {exc}") from exc


def servers_for(root: Path, env_file: Path, log: Log) -> Servers:
    from . import docker_recipes  # noqa: F401 - registers the first sites

    load_recipe_files(root)

    state = os.environ.get("PARITY_STATE", "").strip()
    state_dir = Path(os.path.expanduser(state)) if state else root / ".parity"
    if not state_dir.is_absolute():
        state_dir = root / state_dir
    return Servers(root, env_file, state_dir / "sessions", log)
