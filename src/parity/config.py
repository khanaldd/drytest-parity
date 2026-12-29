"""Loading and strict validation of the TOML configuration.

Unknown keys are errors. A typo in a config file should stop the run, not be
silently ignored.
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .dates import DATE_NAMES
from .errors import ConfigError

_REQUIRED = object()
_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
_ID = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_ENV_NAME = re.compile(r"^[A-Z_][A-Z0-9_]*$")
_VARIABLE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PLATFORMS = ("web", "android")
# A fresh random value for every journey run. Names built from it ("parity-{run_tag}") are unique
# to the run, so a hosted service needs no reset, and a cleanup can only remove the run's own things.
RUN_TAG = "run_tag"
# {server}: the address the agent of this run signs in to: the website URL, or http://<android host> in the app.
BUILT_IN_VARIABLES = ("username", "password", "email", "owner", "token", "web_url", "android_host", "server",
                      RUN_TAG, *sorted(DATE_NAMES))


def _check_variable_name(name: str, where: str) -> None:
    if not _VARIABLE.match(name):
        raise ConfigError(f"{where}: '{name}' must be a placeholder name (letters, digits and _)")


def render(template: str, variables: dict[str, str], where: str) -> str:
    """Replace {name} placeholders. A placeholder with no value is an error."""

    def substitute(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in variables:
            raise ConfigError(f"{where}: no value for placeholder {{{key}}}")
        return str(variables[key])

    return _PLACEHOLDER.sub(substitute, template)


def _table(parent: dict[str, Any], key: str, where: str, required: bool = True) -> dict[str, Any]:
    value = parent.get(key)
    if value is None:
        if required:
            raise ConfigError(f"{where}: missing table [{key}]")
        return {}
    if not isinstance(value, dict):
        raise ConfigError(f"{where}: [{key}] must be a table")
    return value


def _take(table: dict[str, Any], key: str, kind: type, where: str, default: Any = _REQUIRED) -> Any:
    if key not in table:
        if default is _REQUIRED:
            raise ConfigError(f"{where}: missing key '{key}'")
        return default
    value = table[key]
    # bool is a subclass of int in Python; never accept one for the other.
    if kind is int and isinstance(value, bool):
        raise ConfigError(f"{where}: '{key}' must be an integer")
    if not isinstance(value, kind):
        raise ConfigError(f"{where}: '{key}' must be of type {kind.__name__}")
    return value


def _no_extra(table: dict[str, Any], allowed: set[str], where: str) -> None:
    extra = set(table) - allowed
    if extra:
        raise ConfigError(f"{where}: unknown key(s) {sorted(extra)}; allowed: {sorted(allowed)}")


def _string_list(table: dict[str, Any], key: str, where: str, default: Any = _REQUIRED) -> tuple[str, ...]:
    value = _take(table, key, list, where, default)
    if any(not isinstance(item, str) for item in value):
        raise ConfigError(f"{where}: '{key}' must be a list of strings")
    return tuple(value)


def _string_map(value: Any, where: str) -> dict[str, str]:
    if not isinstance(value, dict) or any(not isinstance(v, str) for v in value.values()):
        raise ConfigError(f"{where}: must be a table of string values")
    return dict(value)


def _check_id(value: str, where: str) -> str:
    if not _ID.match(value):
        raise ConfigError(f"{where}: id '{value}' must use lowercase letters, digits, '-' and '_'")
    return value


HOSTED = "hosted"  # [server] kind of a real service on the internet: no local server, no snapshot
LOCAL_KINDS = ("gitea",)  # [server] kinds the tool builds and resets itself
SERVER_KINDS = (*LOCAL_KINDS, HOSTED)
HTTP_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")


@dataclass(frozen=True)
class ServerConfig:
    kind: str
    binary: str = ""
    port: int = 0
    data_dir: str = ""
    snapshot_dir: str = ""
    health_path: str = "/"
    start_timeout_s: int = 60
    web_url: str = ""  # hosted only: the website, e.g. https://github.com
    api_url: str = ""  # hosted only: the API the probes read, e.g. https://api.github.com
    account_field: str = ""  # hosted only: the field of the health_path reply that holds the account name

    @property
    def hosted(self) -> bool:
        return self.kind == HOSTED

    @property
    def url(self) -> str:
        """The website's address."""
        if self.hosted:
            return self.web_url
        # 127.0.0.1, not localhost: the server listens on IPv4 only, and on Windows a
        # request to localhost tries ::1 first and waits about 2 s for it to be refused.
        return f"http://127.0.0.1:{self.port}"

    @property
    def api_base(self) -> str:
        """Where probes and prepare/cleanup calls go."""
        return self.api_url if self.hosted else self.url


@dataclass(frozen=True)
class ApiConfig:
    auth_header: str
    auth_value: str
    token_env: str = ""  # hosted: the environment variable (.env) that holds the API token
    headers: tuple[tuple[str, str], ...] = ()  # extra headers on every API call


@dataclass(frozen=True)
class AccountConfig:
    username: str
    password: str  # local test servers only; a hosted account's password comes from password_env
    email: str
    password_env: str = ""  # hosted: the environment variable (.env) that holds the password, if any


@dataclass(frozen=True)
class ApiCall:
    """One API call that prepares a journey or cleans up after it. Strings may use placeholders.

    `save` keeps values from the answer for later calls, probes and paths, as
    (placeholder name, selector) pairs. A selector is a dotted path through the answer,
    where a part such as [name={album}] picks the first list entry whose field equals the
    filled-in value: "id", "data.id", "[albumName=parity-{run_tag}].id".
    """

    method: str
    path: str
    body: Any
    ok: tuple[int, ...]
    save: tuple[tuple[str, str], ...] = ()
    # The body is sent form-encoded (`form = { ... }` in the config), not as JSON: qBittorrent's API reads
    # nothing else.
    form: bool = False


def parse_selector(selector: str) -> list[str | tuple[str, str]]:
    """'results.[name=x].id' -> ['results', ('name', 'x'), 'id']. Raises ValueError when malformed."""
    parts: list[str | tuple[str, str]] = []
    index = 0
    while index < len(selector):
        if selector[index] == "[":
            end = selector.find("]", index)
            inner = selector[index + 1 : end] if end != -1 else ""
            if end == -1 or "=" not in inner or not inner.split("=", 1)[0].strip():
                raise ValueError(f"'{selector}': a filter is written [field=value]")
            field_name, value = inner.split("=", 1)
            parts.append((field_name.strip(), value))
            index = end + 1
        else:
            end = index
            while end < len(selector) and selector[end] not in ".[":
                end += 1
            if end == index:
                raise ValueError(f"'{selector}': an empty part")
            parts.append(selector[index:end])
            index = end
        if index < len(selector) and selector[index] == ".":
            index += 1
            if index == len(selector):
                raise ValueError(f"'{selector}': ends with '.'")
    if not parts:
        raise ValueError("the selector is empty")
    return parts


def call_placeholders(call: ApiCall) -> set[str]:
    """Every {name} a call needs: in its path, its body and its save filters."""
    names = set(_PLACEHOLDER.findall(call.path))

    def walk(value: Any) -> None:
        if isinstance(value, str):
            names.update(_PLACEHOLDER.findall(value))
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)

    walk(call.body)
    for _, selector in call.save:
        for part in parse_selector(selector):
            if isinstance(part, tuple):
                names.update(_PLACEHOLDER.findall(part[1]))
    return names


@dataclass(frozen=True)
class MailConfig:
    """How to recognise this service's sign-in code in the test mailbox.

    Where the mailbox is (host, account, password) is personal and lives in .env
    (PARITY_MAIL_*), not in this file.
    """

    from_contains: str
    subject_contains: str
    code_pattern: str
    wait_s: int


@dataclass(frozen=True)
class WebConfig:
    headless: bool
    alert_selectors: tuple[str, ...]
    viewport: tuple[int, int] = (1280, 900)  # a site can hide its wide layout's menu from the page (KitchenOwl)
    # Where a run of a bug report opens the website, for one whose front page has no link to its sign-in (WordPress).
    start_path: str = "/"


@dataclass(frozen=True)
class CaldavConfig:
    """[android.caldav]: the calendar account DAVx5 gives the phone before every app run (drivers/android_setup.py)."""

    url: str
    calendar: str  # the calendar's name on the server; may hold the site's {variables}. "" when the app keeps tasks
    apk: str
    version_code: int
    apk_url: str = ""
    task_lists: tuple[str, ...] = ()  # in place of `calendar`: the lists of a task app that DAVx5 fills (jtx Board)
    address_books: tuple[str, ...] = ()  # in place of `calendar`: the address books of a contacts app (Simple Contacts)


@dataclass(frozen=True)
class NextcloudConfig:
    """[android.nextcloud]: the Nextcloud app, signed in to the test server before every app run (drivers/android_setup.py). Apps
    such as Deck have no sign-in of their own and ask Android for its account."""

    url: str
    apk: str
    version_code: int
    apk_url: str = ""


# A link in an app's own scheme: not a web page, and none of the schemes Android itself or a browser handles.
APP_LINK = re.compile(r"(?!(?:https?|file|content|intent|javascript|data|market|tel|sms|mailto):)[a-z][a-z0-9+.\-]*://[^\s'\"\\]+")


@dataclass(frozen=True)
class AndroidConfig:
    package: str
    host: str
    reset: str
    snapshot_name: str
    serial: str
    adb: str
    reverse_ports: tuple[int, ...]
    avd: str = ""  # virtual device to start when no device is connected ("" = never start one)
    emulator: str = "emulator"  # the emulator program
    apk: str = ""  # APK to install when the app is missing ("" = never install)
    apk_url: str = ""  # where to download `apk` from when that file is missing (an https:// address)
    # Bug mode (dataset/): `apk` is the version before a bug's fix. With version_code set, the device must
    # hold exactly that version: another version is uninstalled first. `app.sh <site> --apk after` uses the
    # fixed version instead (apk_fixed, version_code_fixed).
    version_code: int = 0
    apk_fixed: str = ""
    apk_fixed_url: str = ""
    version_code_fixed: int = 0
    boot_timeout_s: int = 600
    grant: tuple[str, ...] = ()  # runtime permissions granted before every run
    file_window: bool = False  # the app cannot be set up without Android's window for files and folders, and no `files` are given
    show_touches: bool = True  # Android draws a dot where each tap lands, so people can follow the run
    # Start each journey by opening <web url><start_path> as a link the app handles itself
    # (for apps that open their website's links, such as GitHub's). "/" still uses the launcher.
    open_links: bool = False
    # A link in the app's own scheme that opens it at its sign-in for the test server, for an app that refuses a local
    # address typed by hand (WooCommerce asks WordPress.com about every address). {server} and {username} are filled in,
    # escaped for a link. The same for every app run, with or without memory; "" = the app is opened by its launcher.
    start_link: str = ""
    # Sign the app in again at the start of every journey, after the journey's [[prepare]] calls made its test
    # data. An app shows its own copy of the server's data, filled at sign-in; signing in after the data exists
    # makes the app start from what the server holds, as the website does. Hosted (Docker) sites only.
    sign_in_per_journey: bool = False
    # Files the journey needs (a photo to upload, a document to attach): names of files in config/<site>/files/.
    # The app gets them in the phone's Download folder before every journey; the website gets them when its page
    # opens the browser's file chooser.
    files: tuple[str, ...] = ()
    timezone: str = ""  # the phone's time zone during an app run, and the browser's in a website run ("" = their own)
    # Folders the app makes for itself on the phone's shared storage. Android keeps them when the app is removed, so a fresh start
    # empties them as well: names such as "odk" for /sdcard/odk, never one of the phone's own folders.
    own_folders: tuple[str, ...] = ()
    caldav: CaldavConfig | None = None
    nextcloud: NextcloudConfig | None = None


# The folders of Android's shared storage that belong to the phone, not to one app.
PHONE_FOLDERS = frozenset(("alarms", "android", "audiobooks", "dcim", "documents", "download", "downloads", "movies", "music", "notifications",
                           "pictures", "podcasts", "recordings", "ringtones"))
LLM_PROVIDERS = ("claude", "openai", "ollama", "groq", "openrouter", "gemini", "compatible")


@dataclass(frozen=True)
class LlmConfig:
    """The [llm] defaults from service.toml. Environment variables can override them (llm_select.py)."""

    provider: str
    model: str
    effort: str
    max_tokens: int
    refusal_fallback: bool
    base_url: str = ""
    structured: str = "json_schema"


@dataclass(frozen=True)
class Limits:
    max_steps: int
    max_stall: int
    decision_retries: int
    settle_s: int = 6  # after a journey: wait until two readings of the stored data agree, at most this long
    # Loop guard (tarpit.py): uses of one control without reaching a new screen before the agent is warned, and as
    # many again after the warning before the run is stopped as stuck. LLM runs only; fixed steps are never checked.
    max_repeats: int = 3
    # Report mode, app runs with a live bug rule (bugsign.py): when the run ends with the rule's steps done but the
    # bug not yet shown, the stored data is read again for up to this long. A calendar app's event reaches the server
    # only when its sync adapter uploads it: in Etar #2197 (2026-12-10) 80 seconds after the save, by when the agent
    # had said done. 0: no wait.
    bug_wait_s: int = 0


@dataclass(frozen=True)
class ProbeSpec:
    name: str
    path: str
    keep: tuple[str, ...]
    sort_by: str | None
    items: str = ""  # dotted path to the list inside the reply, e.g. "results" for a paginated API
    # Keep only the list entries whose field (a dotted path, not necessarily one of `keep`) contains this run's
    # tag. Leftovers of earlier or interrupted runs on a server that is not reset then never reach a comparison.
    tagged_by: str = ""
    # Numbers that a person cannot set exactly (a playback position, a timestamp in seconds) are rounded to a
    # step before they are stored and compared: (('currentTime', 60),) stores 306.4 as 300.
    round_to: tuple[tuple[str, float], ...] = ()
    # Read each listed entry's details too: `detail` is a path with {field} placeholders filled from the entry, and
    # the object at `detail_at` in its reply is merged into the entry before `keep`. Piwigo lists an album's photos
    # without their author; pwg.images.getInfo, one photo at a time, has it (2026-12-07).
    detail: str = ""
    detail_at: str = ""
    # With `detail_as`, the details are kept whole under that name in the entry instead of merged into it (a list,
    # such as a Cospend project's bills, cannot be merged); `keep` then names fields in it, such as "bills.*.what".
    detail_as: str = ""


@dataclass(frozen=True)
class ProbeUse:
    label: str
    probe: str
    args: dict[str, str]


@dataclass(frozen=True)
class Expectation:
    label: str
    path: str
    equals: str


@dataclass(frozen=True)
class Journey:
    id: str
    goal: str
    start_path: str
    params: dict[str, str]
    probes: tuple[ProbeUse, ...]
    expect: tuple[Expectation, ...]
    prepare: tuple[ApiCall, ...] = ()  # after the service-wide [[prepare]] calls
    cleanup: tuple[ApiCall, ...] = ()  # before the service-wide [[cleanup]] calls
    # The journey ends the website login (a sign-out): the website sign-in is done again before every run of it,
    # because the saved login no longer works after the first run.
    fresh_login: bool = False
    # Every run starts blank: the website signed out (no saved sign-in), the app with its data wiped, so signing in is
    # part of the journey and its goal gives the server and the account. The test protocol of 2026-12-07: the
    # website run, the app alone and the app with memory all start from nothing; only the memory differs.
    blank: bool = False
    signin: str = ""
    # What the app's runs are told in place of `signin`, where the app starts differently or needs a setting of its own.
    # Element's website agent looked for the app's Labs switch until its run ended (2026-12-22).
    signin_app: str = ""

    def signin_for(self, platform: str) -> str:
        return self.signin_app if platform == "android" and self.signin_app else self.signin


@dataclass(frozen=True)
class SetupJourney:
    id: str
    platform: str
    goal: str
    start_path: str
    verify_present: str | None
    verify_absent: str | None


@dataclass(frozen=True)
class ServiceConfig:
    name: str
    server: ServerConfig
    api: ApiConfig
    account: AccountConfig
    web: WebConfig
    android: AndroidConfig
    llm: LlmConfig
    limits: Limits
    probes: dict[str, ProbeSpec]
    variables: dict[str, str] = field(default_factory=dict)  # [variables]: extra placeholders for every journey
    prepare: tuple[ApiCall, ...] = ()  # [[prepare]]: API calls before every journey (hosted services)
    cleanup: tuple[ApiCall, ...] = ()  # [[cleanup]]: API calls after every journey, even a failed one
    mail: MailConfig | None = None  # [mail]: reading sign-in codes from the test mailbox


@dataclass(frozen=True)
class Config:
    directory: Path
    service: ServiceConfig
    journeys: tuple[Journey, ...]
    setup: tuple[SetupJourney, ...]
    scripts: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    def journey(self, journey_id: str) -> Journey:
        for journey in self.journeys:
            if journey.id == journey_id:
                return journey
        known = ", ".join(j.id for j in self.journeys)
        raise ConfigError(f"no journey with id '{journey_id}'; known journeys: {known}")

    def select(self, journey_ids: list[str] | None) -> tuple[Journey, ...]:
        if not journey_ids:
            return self.journeys
        return tuple(self.journey(journey_id) for journey_id in journey_ids)


def _load_toml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ConfigError(f"config file not found: {path}")
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: invalid TOML: {exc}") from exc


def _env_name(value: str, where: str) -> str:
    if not _ENV_NAME.match(value):
        raise ConfigError(f"{where}: '{value}' is not an environment variable name (A-Z, 0-9 and _)")
    return value


def _parse_server(t: dict[str, Any], w: str) -> ServerConfig:
    kind = _take(t, "kind", str, w)
    if kind not in SERVER_KINDS:
        raise ConfigError(f"{w}: kind must be one of {', '.join(SERVER_KINDS)}")
    if kind == HOSTED:
        _no_extra(t, {"kind", "web_url", "api_url", "health_path", "account_field"}, w)
        server = ServerConfig(
            kind=kind,
            web_url=_take(t, "web_url", str, w).rstrip("/"),
            api_url=_take(t, "api_url", str, w).rstrip("/"),
            health_path=_take(t, "health_path", str, w),
            account_field=_take(t, "account_field", str, w, ""),
        )
        for key in ("web_url", "api_url"):
            if not re.match(r"^https?://[^/\s]+", getattr(server, key)):
                raise ConfigError(f"{w}: '{key}' must be an http:// or https:// address")
        if not server.health_path.startswith("/"):
            raise ConfigError(f"{w}: 'health_path' must start with '/'")
        return server
    _no_extra(t, {"kind", "binary", "port", "data_dir", "snapshot_dir", "health_path", "start_timeout_s"}, w)
    server = ServerConfig(
        kind=kind,
        binary=_take(t, "binary", str, w),
        port=_take(t, "port", int, w),
        data_dir=_take(t, "data_dir", str, w),
        snapshot_dir=_take(t, "snapshot_dir", str, w),
        health_path=_take(t, "health_path", str, w),
        start_timeout_s=_take(t, "start_timeout_s", int, w, 60),
    )
    if not 1 <= server.port <= 65535:
        raise ConfigError(f"{w}: port must be between 1 and 65535")
    if server.data_dir == server.snapshot_dir:
        raise ConfigError(f"{w}: data_dir and snapshot_dir must differ")
    for key in ("data_dir", "snapshot_dir"):
        value = getattr(server, key)
        parts = Path(value).parts
        rooted = Path(value).is_absolute() or value.startswith(("/", "\\")) or ":" in value
        if rooted or ".." in parts or not parts or parts[0] == ".parity":
            raise ConfigError(
                f"{w}: '{key}' is a folder name inside the state folder (.parity, or PARITY_STATE), "
                f"such as \"gitea\"; got '{value}'"
            )
    return server


def _parse_calls(
    raw: Any, where: str, variables: dict[str, str], *, cleanup: bool, saved_before: frozenset[str] = frozenset()
) -> tuple[tuple[ApiCall, ...], frozenset[str]]:
    """[[prepare]] / [[cleanup]] calls, and every name saved so far (saved_before plus these calls').

    A DELETE may only remove what the run itself created: its path must use {run_tag}, a
    variable built from {run_tag}, or a value saved by an earlier call (checked again at
    run time: only values the run created, or found by a filter containing its tag, count).
    """
    if raw is None:
        return (), saved_before
    if not isinstance(raw, list):
        raise ConfigError(f"{where}: must be a list of tables")
    calls: list[ApiCall] = []
    saved = set(saved_before)
    for number, item in enumerate(raw, start=1):
        w = f"{where} #{number}"
        if not isinstance(item, dict):
            raise ConfigError(f"{w}: must be a table")
        _no_extra(item, {"method", "path", "body", "form", "ok", "save"}, w)
        method = _take(item, "method", str, w)
        if method not in HTTP_METHODS:
            raise ConfigError(f"{w}: method must be one of {', '.join(HTTP_METHODS)}")
        path = _take(item, "path", str, w)
        if not path.startswith("/"):
            raise ConfigError(f"{w}: 'path' must start with '/'")
        if "body" in item and "form" in item:
            raise ConfigError(f"{w}: give 'body' (sent as JSON) or 'form' (sent form-encoded), not both")
        form = "form" in item
        body = item.get("form") if form else item.get("body")
        if body is not None and method in ("GET", "DELETE"):
            raise ConfigError(f"{w}: {method} takes no body")
        if body is not None and not isinstance(body, dict | list):
            raise ConfigError(f"{w}: 'body' must be a table or a list")
        if form and (not isinstance(body, dict) or not all(isinstance(value, str) for value in body.values())):
            raise ConfigError(f"{w}: 'form' must be a table of text values")
        default_ok = [200, 201, 202, 204, 404] if cleanup else [200, 201, 202, 204]
        ok = _take(item, "ok", list, w, default_ok)
        if not ok or any(isinstance(code, bool) or not isinstance(code, int) or not 100 <= code <= 599 for code in ok):
            raise ConfigError(f"{w}: 'ok' must list HTTP status codes such as 200 and 204")
        save_table = _string_map(item.get("save", {}), f"{w} save")
        for name, selector in save_table.items():
            _check_variable_name(name, f"{w} save")
            if name in BUILT_IN_VARIABLES or name in variables or name in saved:
                raise ConfigError(f"{w} save: '{name}' is already a placeholder; choose another name")
            try:
                parse_selector(selector)
            except ValueError as exc:
                raise ConfigError(f"{w} save '{name}': {exc}") from exc
        call = ApiCall(method=method, path=path, body=body, ok=tuple(ok), save=tuple(save_table.items()), form=form)
        known = set(BUILT_IN_VARIABLES) | set(variables) | saved
        unknown = sorted(call_placeholders(call) - known)
        if unknown:
            raise ConfigError(f"{w}: unknown placeholder(s) {', '.join('{' + name + '}' for name in unknown)}")
        if method == "DELETE":
            names = _PLACEHOLDER.findall(path)
            if (RUN_TAG not in names and not any(name in saved for name in names)
                    and not any("{" + RUN_TAG + "}" in variables.get(name, "") for name in names)):
                raise ConfigError(
                    f"{w}: a DELETE path must name what this run created, through {{{RUN_TAG}}}, a "
                    f"variable whose value contains {{{RUN_TAG}}}, or a value saved by an earlier call, "
                    f"so it can never remove anything else; got '{path}'"
                )
        saved.update(save_table)
        calls.append(call)
    return tuple(calls), frozenset(saved)


def _parse_mail(t: dict[str, Any], w: str) -> MailConfig | None:
    if not t:
        return None
    _no_extra(t, {"from_contains", "subject_contains", "code_pattern", "wait_s"}, w)
    mail = MailConfig(
        from_contains=_take(t, "from_contains", str, w),
        subject_contains=_take(t, "subject_contains", str, w, ""),
        code_pattern=_take(t, "code_pattern", str, w, r"\b(\d{6})\b"),
        wait_s=_take(t, "wait_s", int, w, 120),
    )
    try:
        groups = re.compile(mail.code_pattern).groups
    except re.error as exc:
        raise ConfigError(f"{w}: 'code_pattern' is not a valid regular expression: {exc}") from exc
    if groups != 1:
        raise ConfigError(f"{w}: 'code_pattern' must have exactly one (group) around the code")
    if not mail.from_contains:
        raise ConfigError(f"{w}: 'from_contains' must not be empty, or any message could be taken for the code")
    if mail.wait_s < 10:
        raise ConfigError(f"{w}: 'wait_s' must be at least 10")
    return mail


def _parse_service(data: dict[str, Any], where: str) -> ServiceConfig:
    _no_extra(data, {"name", "server", "api", "account", "web", "android", "llm", "limits", "probes",
                     "variables", "prepare", "cleanup", "mail"}, where)
    name = _check_id(_take(data, "name", str, where), f"{where} name")

    server = _parse_server(_table(data, "server", where), f"{where} [server]")
    hosted = server.hosted

    t = _table(data, "api", where)
    w = f"{where} [api]"
    _no_extra(t, {"auth_header", "auth_value", "token_env", "headers"} if hosted else {"auth_header", "auth_value", "headers"}, w)
    api = ApiConfig(
        auth_header=_take(t, "auth_header", str, w),
        auth_value=_take(t, "auth_value", str, w),
        token_env=_env_name(_take(t, "token_env", str, w), f"{w} token_env") if hosted else "",
        headers=tuple(sorted(_string_map(t.get("headers", {}), f"{w} headers").items())),
    )
    if "{token}" not in api.auth_value:
        raise ConfigError(f"{w}: 'auth_value' must contain {{token}}")

    t = _table(data, "account", where)
    w = f"{where} [account]"
    if hosted:
        # A real account's password never goes in a file that is committed: only the name of
        # the environment variable that holds it.
        _no_extra(t, {"username", "email", "password_env"}, w)
        password_env = _take(t, "password_env", str, w, "")
        account = AccountConfig(
            username=_take(t, "username", str, w),
            password="",
            email=_take(t, "email", str, w, ""),
            password_env=_env_name(password_env, f"{w} password_env") if password_env else "",
        )
    else:
        _no_extra(t, {"username", "password", "email"}, w)
        account = AccountConfig(
            username=_take(t, "username", str, w),
            password=_take(t, "password", str, w),
            email=_take(t, "email", str, w),
        )
    if not account.username:
        raise ConfigError(f"{w}: 'username' must not be empty")

    variables = _string_map(data.get("variables", {}), f"{where} [variables]")
    for key in variables:
        if key in BUILT_IN_VARIABLES:
            raise ConfigError(f"{where} [variables]: '{key}' is a built-in placeholder; choose another name")
        _check_variable_name(key, f"{where} [variables]")
    prepare, prepare_saved = _parse_calls(data.get("prepare"), f"{where} [[prepare]]", variables, cleanup=False)
    cleanup, _ = _parse_calls(data.get("cleanup"), f"{where} [[cleanup]]", variables, cleanup=True,
                              saved_before=prepare_saved)
    if not hosted and (prepare or cleanup):
        raise ConfigError(f"{where}: [[prepare]] and [[cleanup]] are for hosted services; "
                          "a local server is reset from its snapshot instead")
    mail = _parse_mail(_table(data, "mail", where, required=False), f"{where} [mail]")

    t = _table(data, "web", where, required=False)
    w = f"{where} [web]"
    _no_extra(t, {"headless", "alert_selectors", "viewport", "start_path"}, w)
    viewport = t.get("viewport", [1280, 900])
    if not (isinstance(viewport, list) and len(viewport) == 2 and all(type(n) is int and 320 <= n <= 4000 for n in viewport)):
        raise ConfigError(f"{w}: 'viewport' is [width, height] in pixels, each from 320 to 4000")
    start_path = _take(t, "start_path", str, w, "/")
    if not re.fullmatch(r"/(?!/)[\w./-]*", start_path):
        raise ConfigError(f"{w}: 'start_path' is a plain path on the website that starts with '/', such as '/wp-admin/'")
    web = WebConfig(
        headless=_take(t, "headless", bool, w, True),
        alert_selectors=_string_list(t, "alert_selectors", w, []),
        viewport=(viewport[0], viewport[1]),
        start_path=start_path,
    )

    t = _table(data, "android", where)
    w = f"{where} [android]"
    _no_extra(t, {"package", "host", "reset", "snapshot_name", "serial", "adb", "reverse_ports",
                  "avd", "emulator", "apk", "apk_url", "boot_timeout_s", "grant", "file_window", "show_touches", "open_links", "start_link",
                  "version_code", "apk_fixed", "apk_fixed_url", "version_code_fixed", "sign_in_per_journey",
                  "files", "timezone", "own_folders", "caldav", "nextcloud"}, w)
    ports = _take(t, "reverse_ports", list, w, [])
    if any(isinstance(p, bool) or not isinstance(p, int) for p in ports):
        raise ConfigError(f"{w}: 'reverse_ports' must be a list of integers")
    c = _table(t, "caldav", w, required=False)
    cw = f"{where} [android.caldav]"
    _no_extra(c, {"url", "calendar", "task_lists", "address_books", "apk", "apk_url", "version_code"}, cw)
    caldav = CaldavConfig(
        url=_take(c, "url", str, cw), calendar=_take(c, "calendar", str, cw, ""), apk=_take(c, "apk", str, cw),
        version_code=_take(c, "version_code", int, cw), apk_url=_take(c, "apk_url", str, cw, ""),
        task_lists=tuple(_string_list(c, "task_lists", cw, [])), address_books=tuple(_string_list(c, "address_books", cw, [])),
    ) if c else None
    if caldav is not None and [bool(caldav.calendar), bool(caldav.task_lists), bool(caldav.address_books)].count(True) != 1:
        raise ConfigError(f"{cw}: needs either 'calendar' (a calendar app), 'task_lists' (a task app) or 'address_books' (a contacts app)")
    n = _table(t, "nextcloud", w, required=False)
    nw = f"{where} [android.nextcloud]"
    _no_extra(n, {"url", "apk", "apk_url", "version_code"}, nw)
    nextcloud = NextcloudConfig(url=_take(n, "url", str, nw), apk=_take(n, "apk", str, nw), version_code=_take(n, "version_code", int, nw),
                                apk_url=_take(n, "apk_url", str, nw, "")) if n else None
    android = AndroidConfig(
        package=_take(t, "package", str, w),
        # How the device reaches a local test server; a hosted service needs none.
        host=_take(t, "host", str, w, "" if hosted else _REQUIRED),
        reset=_take(t, "reset", str, w, "snapshot"),
        snapshot_name=_take(t, "snapshot_name", str, w, "parity_ready"),
        serial=_take(t, "serial", str, w, ""),
        adb=_take(t, "adb", str, w, "adb"),
        reverse_ports=tuple(ports),
        # PARITY_AVD names this computer's virtual device, whatever the site file was written with.
        avd=os.environ.get("PARITY_AVD", "").strip() or _take(t, "avd", str, w, ""),
        emulator=_take(t, "emulator", str, w, "emulator"),
        apk=_take(t, "apk", str, w, ""),
        apk_url=_take(t, "apk_url", str, w, ""),
        version_code=_take(t, "version_code", int, w, 0),
        apk_fixed=_take(t, "apk_fixed", str, w, ""),
        apk_fixed_url=_take(t, "apk_fixed_url", str, w, ""),
        version_code_fixed=_take(t, "version_code_fixed", int, w, 0),
        boot_timeout_s=_take(t, "boot_timeout_s", int, w, 600),
        grant=tuple(_take(t, "grant", list, w, [])),
        file_window=_take(t, "file_window", bool, w, False),
        show_touches=_take(t, "show_touches", bool, w, True),
        open_links=_take(t, "open_links", bool, w, False),
        start_link=_take(t, "start_link", str, w, ""),
        sign_in_per_journey=_take(t, "sign_in_per_journey", bool, w, hosted),
        files=tuple(_take(t, "files", list, w, [])),
        timezone=_take(t, "timezone", str, w, ""),
        own_folders=tuple(_string_list(t, "own_folders", w, [])),
        caldav=caldav,
        nextcloud=nextcloud,
    )
    for folder in android.own_folders:
        if not re.fullmatch(r"\w[\w-]*", folder, re.ASCII) or folder.lower() in PHONE_FOLDERS:
            raise ConfigError(f"{w}: 'own_folders' names folders that the app itself makes on the phone's storage, by one plain name each; "
                              f"{folder!r} is none")
    if android.start_link and (android.open_links or not APP_LINK.fullmatch(android.start_link)
                               or set(re.findall(r"\{[^}]*\}?", android.start_link)) - {"{server}", "{username}"}):
        raise ConfigError(f"{w}: 'start_link' must be a link in the app's own scheme, such as 'shop://login?site={{server}}', "
                          "and does not go together with 'open_links'")
    if android.timezone and not re.fullmatch(r"[A-Za-z0-9_+\-]+(/[A-Za-z0-9_+\-]+)*", android.timezone):
        raise ConfigError(f"{w}: 'timezone' must be a name such as 'Europe/Amsterdam'")
    if any(not isinstance(name, str) or not re.fullmatch(r"([^./\\][^/\\]*/)?[^./\\][^/\\]*", name) for name in android.files):
        raise ConfigError(f"{w}: 'files' must list plain file names (in the site's files/ folder), at most one folder deep")
    if android.sign_in_per_journey and not hosted:
        raise ConfigError(f"{w}: 'sign_in_per_journey' is for hosted (Docker) sites; a local test server is "
                          "reset from a snapshot that already holds the signed-in app")
    if android.apk_fixed and not (android.version_code > 0 and android.version_code_fixed > 0):
        raise ConfigError(f"{w}: 'apk_fixed' needs 'version_code' and 'version_code_fixed' (the exact versions)")
    if android.apk_fixed_url and (not android.apk_fixed or not android.apk_fixed_url.startswith("https://")):
        raise ConfigError(f"{w}: 'apk_fixed_url' must be an https:// address, and 'apk_fixed' must say where to keep the file")
    if android.apk_url and (not android.apk or not android.apk_url.startswith("https://")):
        raise ConfigError(f"{w}: 'apk_url' must be an https:// address, and 'apk' must say where to keep the file")
    if hosted and android.reset == "snapshot":
        raise ConfigError(f"{w}: a hosted service cannot be reset with an emulator snapshot "
                          "(the server is not on the device); use reset = \"none\"")
    if any(not isinstance(p, str) or not p.startswith("android.permission.") for p in android.grant):
        raise ConfigError(f"{w}: 'grant' must list permission names such as 'android.permission.POST_NOTIFICATIONS'")
    if android.reset not in ("snapshot", "none"):
        raise ConfigError(f"{w}: 'reset' must be 'snapshot' or 'none'")
    if android.boot_timeout_s < 30:
        raise ConfigError(f"{w}: 'boot_timeout_s' must be at least 30")

    t = _table(data, "llm", where)
    w = f"{where} [llm]"
    _no_extra(t, {"provider", "model", "effort", "max_tokens", "refusal_fallback", "base_url", "structured"}, w)
    llm = LlmConfig(
        provider=_take(t, "provider", str, w),
        model=_take(t, "model", str, w),
        effort=_take(t, "effort", str, w, "medium"),
        max_tokens=_take(t, "max_tokens", int, w, 16000),
        refusal_fallback=_take(t, "refusal_fallback", bool, w, True),
        base_url=_take(t, "base_url", str, w, ""),
        structured=_take(t, "structured", str, w, "json_schema"),
    )
    if llm.provider not in LLM_PROVIDERS:
        raise ConfigError(f"{w}: provider must be one of {', '.join(LLM_PROVIDERS)}")
    if not llm.model:
        raise ConfigError(f"{w}: 'model' must not be empty")
    if llm.effort not in ("low", "medium", "high", "xhigh", "max"):
        raise ConfigError(f"{w}: effort must be one of low, medium, high, xhigh, max")
    if llm.structured not in ("json_schema", "json_object", "none"):
        raise ConfigError(f"{w}: structured must be one of json_schema, json_object, none")
    if llm.max_tokens < 1:
        raise ConfigError(f"{w}: max_tokens must be at least 1")

    t = _table(data, "limits", where, required=False)
    w = f"{where} [limits]"
    _no_extra(t, {"max_steps", "max_stall", "decision_retries", "settle_s", "max_repeats", "bug_wait_s"}, w)
    limits = Limits(
        max_steps=_take(t, "max_steps", int, w, 25),
        max_stall=_take(t, "max_stall", int, w, 3),
        decision_retries=_take(t, "decision_retries", int, w, 2),
        settle_s=_take(t, "settle_s", int, w, 6),
        max_repeats=_take(t, "max_repeats", int, w, 3),
        bug_wait_s=_take(t, "bug_wait_s", int, w, 0),
    )
    if not 0 <= limits.settle_s <= 120:
        raise ConfigError(f"{w}: settle_s must be between 0 and 120")
    if not 0 <= limits.bug_wait_s <= 600:
        raise ConfigError(f"{w}: bug_wait_s must be between 0 and 600")
    if not 2 <= limits.max_repeats <= 20:
        raise ConfigError(f"{w}: max_repeats must be between 2 and 20")
    if limits.max_steps < 1 or limits.max_stall < 1 or limits.decision_retries < 0:
        raise ConfigError(f"{w}: max_steps and max_stall must be at least 1, decision_retries at least 0")

    probes: dict[str, ProbeSpec] = {}
    for probe_name, raw in _table(data, "probes", where).items():
        w = f"{where} [probes.{probe_name}]"
        if not isinstance(raw, dict):
            raise ConfigError(f"{w}: must be a table")
        _no_extra(raw, {"path", "keep", "sort_by", "items", "tagged_by", "round", "detail", "detail_at", "detail_as"},
                  w)
        keep = _string_list(raw, "keep", w)
        if not keep:
            raise ConfigError(f"{w}: 'keep' must list at least one field")
        sort_by = raw.get("sort_by")
        if sort_by is not None and (not isinstance(sort_by, str) or sort_by not in keep):
            raise ConfigError(f"{w}: 'sort_by' must be one of the 'keep' fields")
        path = _take(raw, "path", str, w)
        if not path.startswith("/"):
            raise ConfigError(f"{w}: 'path' must start with '/'")
        round_raw = raw.get("round", {})
        if not isinstance(round_raw, dict):
            raise ConfigError(f"{w}: 'round' must be a table of field = step")
        for field, step in round_raw.items():
            if field not in keep:
                raise ConfigError(f"{w}: 'round' field '{field}' must be one of the 'keep' fields")
            if isinstance(step, bool) or not isinstance(step, (int, float)) or step <= 0:
                raise ConfigError(f"{w}: 'round' step of '{field}' must be a positive number")
        detail = _take(raw, "detail", str, w, "")
        detail_at = _take(raw, "detail_at", str, w, "")
        if detail and (not detail.startswith("/") or "{" not in detail):
            raise ConfigError(f"{w}: 'detail' must start with '/' and name a field of the entry, such as {{id}}")
        if detail_at and not detail:
            raise ConfigError(f"{w}: 'detail_at' needs 'detail'")
        detail_as = _take(raw, "detail_as", str, w, "")
        if detail_as and not detail:
            raise ConfigError(f"{w}: 'detail_as' needs 'detail'")
        if detail_as and not any(field == detail_as or field.startswith(detail_as + ".") for field in keep):
            raise ConfigError(f"{w}: 'detail_as' = '{detail_as}' is never kept: name it, or fields in it, in 'keep'")
        probes[probe_name] = ProbeSpec(name=probe_name, path=path, keep=keep, sort_by=sort_by,
                                       items=_take(raw, "items", str, w, ""),
                                       tagged_by=_take(raw, "tagged_by", str, w, ""),
                                       round_to=tuple((str(f), s) for f, s in round_raw.items()),
                                       detail=detail, detail_at=detail_at, detail_as=detail_as)
    if not probes:
        raise ConfigError(f"{where}: at least one probe is required")

    return ServiceConfig(
        name=name, server=server, api=api, account=account, web=web,
        android=android, llm=llm, limits=limits, probes=probes,
        variables=variables, prepare=prepare, cleanup=cleanup, mail=mail,
    )


def _parse_journeys(
    data: dict[str, Any], probes: dict[str, ProbeSpec], where: str, service: ServiceConfig | None = None
) -> tuple[tuple[Journey, ...], tuple[SetupJourney, ...]]:
    service_variables = service.variables if service is not None else {}
    hosted = service is not None and service.server.hosted
    _no_extra(data, {"journey", "setup"}, where)
    journeys: list[Journey] = []
    seen: set[str] = set()
    raw_journeys = data.get("journey", [])
    if not isinstance(raw_journeys, list) or not raw_journeys:
        raise ConfigError(f"{where}: at least one [[journey]] is required")
    for index, raw in enumerate(raw_journeys):
        w = f"{where} journey #{index + 1}"
        if not isinstance(raw, dict):
            raise ConfigError(f"{w}: must be a table")
        _no_extra(raw, {"id", "goal", "start_path", "params", "probes", "expect", "prepare", "cleanup", "fresh_login",
                        "blank", "signin", "signin_app"}, w)
        journey_id = _check_id(_take(raw, "id", str, w), w)
        w = f"{where} journey '{journey_id}'"
        if journey_id in seen:
            raise ConfigError(f"{w}: duplicate id")
        seen.add(journey_id)
        params = _string_map(raw.get("params", {}), f"{w} params")
        for key in params:
            _check_variable_name(key, f"{w} params")
            if key in service_variables:
                raise ConfigError(f"{w} params: '{key}' is already defined in [variables] of service.toml")
        fresh_login = _take(raw, "fresh_login", bool, w, False)
        if fresh_login and not hosted:
            raise ConfigError(f"{w}: fresh_login is for hosted (Docker) sites; a local test server is reset instead")
        blank = _take(raw, "blank", bool, w, False)
        if blank and fresh_login:
            raise ConfigError(f"{w}: a blank journey signs in as part of its goal; fresh_login does not apply")
        known_variables = {**service_variables, **params}
        service_saved = frozenset(name for call in (service.prepare if service is not None else ())
                                  for name, _ in call.save)
        clash = sorted(service_saved & set(params))
        if clash:
            raise ConfigError(f"{w} params: {clash} are saved by [[prepare]] in service.toml; choose other names")
        prepare, journey_saved = _parse_calls(raw.get("prepare"), f"{w} prepare", known_variables, cleanup=False,
                                              saved_before=service_saved)
        cleanup, _ = _parse_calls(raw.get("cleanup"), f"{w} cleanup", known_variables, cleanup=True,
                                  saved_before=journey_saved)
        if not hosted and (prepare or cleanup):
            raise ConfigError(f"{w}: prepare and cleanup are for hosted services; "
                              "a local server is reset from its snapshot instead")

        uses: list[ProbeUse] = []
        labels: set[str] = set()
        raw_probes = _take(raw, "probes", list, w)
        if not raw_probes:
            raise ConfigError(f"{w}: at least one probe is required, or there is nothing to compare")
        for raw_use in raw_probes:
            if not isinstance(raw_use, dict):
                raise ConfigError(f"{w}: each probe entry must be a table")
            _no_extra(raw_use, {"probe", "args", "label"}, f"{w} probes")
            probe_name = _take(raw_use, "probe", str, f"{w} probes")
            if probe_name not in probes:
                raise ConfigError(f"{w}: unknown probe '{probe_name}'; known: {sorted(probes)}")
            label = _take(raw_use, "label", str, f"{w} probes", probe_name)
            if label in labels:
                raise ConfigError(f"{w}: probe label '{label}' is used twice; set a distinct 'label'")
            labels.add(label)
            args = _string_map(raw_use.get("args", {}), f"{w} probe '{label}' args")
            needed = set(_PLACEHOLDER.findall(probes[probe_name].path))
            if set(args) != needed:
                raise ConfigError(
                    f"{w}: probe '{label}' needs args {sorted(needed)} but got {sorted(args)}"
                )
            uses.append(ProbeUse(label=label, probe=probe_name, args=args))

        expects: list[Expectation] = []
        for raw_expect in raw.get("expect", []):
            if not isinstance(raw_expect, dict):
                raise ConfigError(f"{w}: each expect entry must be a table")
            _no_extra(raw_expect, {"probe", "path", "equals"}, f"{w} expect")
            label = _take(raw_expect, "probe", str, f"{w} expect")
            if label not in labels:
                raise ConfigError(f"{w}: expect refers to probe label '{label}', which this journey does not use")
            expects.append(
                Expectation(
                    label=label,
                    path=_take(raw_expect, "path", str, f"{w} expect"),
                    equals=_take(raw_expect, "equals", str, f"{w} expect"),
                )
            )

        start_path = _take(raw, "start_path", str, w, "/")
        if not start_path.startswith("/"):
            raise ConfigError(f"{w}: 'start_path' must start with '/'")
        journeys.append(
            Journey(
                id=journey_id, goal=_take(raw, "goal", str, w), start_path=start_path,
                params=params, probes=tuple(uses), expect=tuple(expects),
                prepare=prepare, cleanup=cleanup, fresh_login=fresh_login, blank=blank,
                signin=_take(raw, "signin", str, w, ""), signin_app=_take(raw, "signin_app", str, w, ""),
            )
        )

    setups: list[SetupJourney] = []
    for index, raw in enumerate(data.get("setup", [])):
        w = f"{where} setup #{index + 1}"
        if not isinstance(raw, dict):
            raise ConfigError(f"{w}: must be a table")
        _no_extra(raw, {"id", "platform", "goal", "start_path", "verify_present", "verify_absent"}, w)
        setup_id = _check_id(_take(raw, "id", str, w), w)
        if setup_id in seen:
            raise ConfigError(f"{w}: id '{setup_id}' is already used")
        seen.add(setup_id)
        platform = _take(raw, "platform", str, w)
        if platform not in PLATFORMS:
            raise ConfigError(f"{w}: platform must be one of {PLATFORMS}")
        start_path = _take(raw, "start_path", str, w, "/")
        if not start_path.startswith("/"):
            raise ConfigError(f"{w}: 'start_path' must start with '/'")
        setups.append(
            SetupJourney(
                id=setup_id, platform=platform, goal=_take(raw, "goal", str, w), start_path=start_path,
                verify_present=_take(raw, "verify_present", str, w, None),
                verify_absent=_take(raw, "verify_absent", str, w, None),
            )
        )
    return tuple(journeys), tuple(setups)


_SCRIPT_STEP_KEYS = {"action", "target", "role", "nth", "text", "submit", "direction", "intent", "reason"}


def _parse_scripts(data: dict[str, Any], known_ids: set[str], where: str) -> dict[str, list[dict[str, Any]]]:
    """Scripts are keyed '<journey-or-setup-id>.<platform>'."""
    scripts: dict[str, list[dict[str, Any]]] = {}
    for item_id, per_platform in data.items():
        if item_id not in known_ids:
            raise ConfigError(f"{where}: script for unknown journey or setup id '{item_id}'")
        if not isinstance(per_platform, dict):
            raise ConfigError(f"{where} [{item_id}]: must be a table keyed by platform")
        for platform, body in per_platform.items():
            w = f"{where} [{item_id}.{platform}]"
            if platform not in PLATFORMS:
                raise ConfigError(f"{w}: platform must be one of {PLATFORMS}")
            if not isinstance(body, dict):
                raise ConfigError(f"{w}: must be a table")
            _no_extra(body, {"steps"}, w)
            steps = _take(body, "steps", list, w)
            for number, step in enumerate(steps, start=1):
                if not isinstance(step, dict):
                    raise ConfigError(f"{w} step {number}: must be a table")
                _no_extra(step, _SCRIPT_STEP_KEYS, f"{w} step {number}")
                _take(step, "action", str, f"{w} step {number}")
            scripts[f"{item_id}.{platform}"] = steps
    return scripts


def load_config(directory: Path, scripts_file: str | None = None) -> Config:
    """Load service.toml and journeys.toml, plus an optional scripts file, from a directory."""
    directory = directory.resolve()
    service_path = directory / "service.toml"
    journeys_path = directory / "journeys.toml"
    service = _parse_service(_load_toml(service_path), str(service_path))
    journeys, setups = _parse_journeys(_load_toml(journeys_path), service.probes, str(journeys_path), service)
    scripts: dict[str, list[dict[str, Any]]] = {}
    if scripts_file is not None:
        scripts_path = directory / scripts_file
        known = {j.id for j in journeys} | {s.id for s in setups}
        scripts = _parse_scripts(_load_toml(scripts_path), known, str(scripts_path))
    missing = [name for name in service.android.files if not (directory / "files" / name).is_file()]
    if missing:
        raise ConfigError(f"{service_path} [android] files: not in {directory / 'files'}: {', '.join(missing)}")
    return Config(directory=directory, service=service, journeys=journeys, setup=setups, scripts=scripts)
