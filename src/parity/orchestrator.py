"""The phases of a parity run.

  bootstrap  build the test server and snapshot it
  setup      sign in once per platform and keep that session
  learn      run each journey on the web and store it as the reference (memory)
  test       run each journey on the target and compare it with the reference

A local test server (Gitea) is restored from the same snapshot before every journey run.
A hosted service (GitHub) cannot be reset: every journey run gets a fresh random tag, works
in things created for it by [[prepare]] API calls ("parity-<tag>"), and removes them with
[[cleanup]] calls afterwards. The tag is replaced by "{run_tag}" in the stored data, so two
runs that created differently named things are still compared field by field.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from secrets import token_hex
from typing import Any
from urllib.parse import quote

from .compare import (
    CANDIDATE_BUGS,
    ENV_MISMATCH,
    PARITY_OK,
    STATE_MISMATCH,
    TARGET_CRASHED,
    TARGET_ERROR,
    Verdict,
    compare,
)
from .config import ApiCall, Config, Journey, SetupJourney, render
from .dates import dates_used
from .drivers.android import NEXTCLOUD, Adb, AndroidDriver
from .drivers.android_device import DevicePreparer, DeviceReport
from .drivers.android_setup import PhoneSetup
from .drivers.base import Driver
from .drivers.web import WebDriver
from .errors import AppCrashed, ConfigError, EnvError
from .cost import NO_PRICE_HINT, add_usage, cost_usd, describe, resolve_price
from .evidence import Evidence
from .fixtures import run_calls
from .guide import (
    DEFAULT_MEMORY_LEVEL,
    DEFAULT_PROGRESS,
    EXACT_LEVELS,
    MEMORY_LEVELS,
    PROGRESS_SOURCES,
    RUN_MEMORY_LEVELS,
    Guide,
    derive_guide,
)
from .bugsign import BugWatch, gate_step, load_live
from .pilot import MilestoneWatch
from .pilot import condition as pilot_condition_of
from .pilot import guide_lines as pilot_guide_lines
from .pilot import guide_text as pilot_guide_text
from .pilot import load_tasks as load_pilot_tasks
from .pilot import sha as pilot_sha
from .progress import ActionProgress
from . import report_hints
from .report_memory import HEADING, ReportGuide, memory_lines as report_memory_lines, usable_report, whole_list
from .trail import TrailSession, open_trails, part_key
from .llm_openai import REPORT_MUSE_ISOLATION_FAILED, MuseChat
from .llm_select import LlmSettings, build_client, resolve_llm
from .loop import run_steps
from .stopping import DataWatch, reference_parts, website_change
from .mailbox import Mailbox, MailboxSettings
from .memory import MemoryStore
from .models import COMPLETED, CRASHED, ENV_ERROR, EXPECT_FAILED, POLICY_ERROR, UNSTABLE, RunRecord
from .other_tools import ToolPolicy, chosen_tool, run_other_tool
from .policy import LLMPolicy, Policy, ScriptedPolicy
from .report_task import load_report, report_file, report_goal, task_mode
from .replay import fill_script, replay_script
from .runs import Results, Run
from .secretvalues import SecretValues, hide_secrets
from .server import HostedService, LocalServer
from .services import gitea
from .state import (
    TAG_MARK,
    api_headers,
    capture_state,
    check_expectations,
    diff_states,
    http_json,
    mask_run_tag,
)
from .ways import KnownWay, app_id
from .ways import choose as choose_way
from .ways import load as load_ways

POLICY_KINDS = ("llm", "scripted")
MANUAL = "manual"  # setup only: a person signs in by hand while the tool waits
SETUP_POLICY_KINDS = (*POLICY_KINDS, MANUAL)
_RECIPES = {"gitea": gitea}
_SHORTEST_SECRET = 4  # shorter values would blank out ordinary words in the logs


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _env_dir(name: str, default: Path, root: Path) -> Path:
    """A folder from an environment variable (relative to the project root), or the default."""
    value = os.environ.get(name, "").strip()
    if not value:
        return default
    path = Path(os.path.expanduser(value))
    return (path if path.is_absolute() else root / path).resolve()


@dataclass
class JourneyResult:
    journey: Journey
    reference: RunRecord | None
    target: RunRecord | None
    verdict: Verdict


class App:
    """Everything one invocation needs: paths, config, the server and the memory."""

    def __init__(
        self,
        root: Path,
        config: Config,
        log: Callable[[str], None],
        *,
        show_browser: bool = False,
        screenshots: bool = True,
        memory_level: str = DEFAULT_MEMORY_LEVEL,
        record: bool = False,
        progress: str = DEFAULT_PROGRESS,
    ) -> None:
        if memory_level not in MEMORY_LEVELS:
            raise ConfigError(f"memory level must be one of {', '.join(MEMORY_LEVELS)}")
        if progress not in PROGRESS_SOURCES:
            raise ConfigError(f"progress must be one of {', '.join(PROGRESS_SOURCES)}")
        self.progress = progress  # where the memory's DONE/NOW marks come from (guide.PROGRESS_SOURCES)
        self.trail_autopilot = os.environ.get("PARITY_TRAIL_AUTOPILOT", "on").strip().lower() not in ("0", "off", "no")
        # Every app run records the way it takes, for the runs that replay paths (level drive), whatever its own level.
        self.share_paths = os.environ.get("PARITY_SHARE_PATHS", "on").strip().lower() not in ("0", "off", "no")
        self.root = root.resolve()
        self.show_browser = show_browser  # overrides [web] headless for this invocation
        self.screenshots = screenshots  # one screenshot per step in the run's evidence
        # A video of every journey in its evidence folder (never of a sign-in, which shows the secrets).
        self.record = record
        self.memory_level = memory_level  # how much of the memory the target agent is given (guide.py)
        self.ask: Callable[[str], str] = input  # waits for the person in a manual sign-in
        # One Muse side chat for this whole run of this app (PARITY_LLM_SIDECHAT). With PARITY_MUSE_CHAT_FILE
        # several commands share it: bug.sh gives the website run and both app runs of one bug the same chat.
        chat_file = os.environ.get("PARITY_MUSE_CHAT_FILE", "").strip()
        mode = task_mode()
        batch_mode = mode == "report" or (mode == "goal" and os.getenv("PARITY_LONG_GOAL") == "1")
        report_ledger = os.environ.get("PARITY_REPORT_MUSE_SESSIONS", "").strip() if batch_mode else ""
        report_sessions = None
        # PARITY_LLM_SIDECHAT=off: the model is reached through its maker's own API. Nothing is remembered between two
        # requests there (each one carries the task, all steps so far and the screen), so there is no chat to check.
        if report_ledger and os.environ.get("PARITY_LLM_SIDECHAT", "").strip().lower() != "off":
            settings = resolve_llm(config.service.llm, os.environ)
            model = settings.model.casefold()
            if settings.kind == "openai" and settings.base_url and (model == "muse" or model.startswith("muse-")):
                report_sessions = Path(report_ledger)
        self.muse_chat = MuseChat(Path(chat_file) if chat_file and not batch_mode and mode != "pilot" else None,
                                  require_fresh=mode == "pilot" or report_sessions is not None,
                                  report_sessions=report_sessions)
        self._chat_logged = False
        self.sign_in_policy: str | None = None  # who signs in again for a fresh_login journey (set by web.sh/app.sh)
        self.fixed_apk = False  # bug mode: use the APK from after the bug's fix (app.sh --apk after)
        self._device_ready: DeviceReport | None = None
        self.config = config
        self._raw_log = log
        self._redact: list[str] = [config.service.account.password]
        self.service = config.service
        # Internal state (server data, snapshot, sessions, token): PARITY_STATE, default <root>/.parity.
        # Results (memory, runs, logs, reports): PARITY_RESULTS, default <root>/results.
        self.state_dir = _env_dir("PARITY_STATE", self.root / ".parity", self.root)
        self.results = Results(_env_dir("PARITY_RESULTS", self.root / "results", self.root), self.service.name)
        self.data_dir = (self.state_dir / self.service.server.data_dir).resolve()
        self.snapshot_dir = (self.state_dir / self.service.server.snapshot_dir).resolve()
        # Saved sign-ins, one folder per site, so signing in to one site never replaces another's.
        sessions = self.state_dir / "sessions" / self.service.name
        self.web_state = sessions / "web-state.json"
        self.android_state = sessions / "android-setup.json"
        if not self.service.server.hosted:
            self._migrate_sessions()
        self.secrets_file = self.state_dir / "secrets.json"
        self.memory = MemoryStore(self.results.memory_dir)
        self.run: Run | None = None
        self._migrate_memory()
        self.server: LocalServer | HostedService
        if self.service.server.hosted:
            self.recipe = None
            self.server = HostedService(self.service.server.url)
        else:
            recipe = _RECIPES.get(self.service.server.kind)
            if recipe is None:
                raise ConfigError(f"[server] kind '{self.service.server.kind}' is unknown; known: {sorted(_RECIPES)}")
            self.recipe = recipe
            self.server = LocalServer(
                command=recipe.server_command(self.service, self.data_dir),
                data_dir=self.data_dir,
                snapshot_dir=self.snapshot_dir,
                health_url=self.service.server.url + self.service.server.health_path,
                start_timeout_s=self.service.server.start_timeout_s,
                state_dir=self.state_dir,
            )

    def add_secret(self, value: str) -> None:
        """Blank `value` out of every log line and evidence file from now on."""
        if len(value) >= _SHORTEST_SECRET and value not in self._redact:
            self._redact.append(value)

    def redact(self, text: str) -> str:
        """The text with the account password, the API token and sign-in codes blanked out."""
        return hide_secrets(text, self._redact)

    def log(self, message: str) -> None:
        """A timestamped progress line, on the terminal and in the run's log.txt, secrets blanked out."""
        stamp = datetime.now().strftime("%H:%M:%S")
        for line in self.redact(message).splitlines() or [""]:
            text = f"{stamp}  {line}" if line.strip() else ""
            self._raw_log(text)
            if self.run is not None:
                self.run.write_log(text)

    def _migrate_sessions(self) -> None:
        """The local test server's sign-ins used to sit directly in the state folder; move them once."""
        for new in (self.web_state, self.android_state):
            old = self.state_dir / new.name
            if old.is_file() and not new.exists():
                new.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(old), str(new))

    def _migrate_memory(self) -> None:
        """Memory used to live in <state>/memory/<service>; move it to the results folder once."""
        old = self.state_dir / "memory" / self.service.name
        new = self.results.memory_dir
        if old.is_dir() and not new.exists():
            new.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(old), str(new))
            self.log(f"Moved the memory from {old} to {new}")

    # ----- runs: one numbered folder per command that runs journeys -----

    def start_run(self, command: list[str], policy_kind: str | None) -> Run:
        details: dict[str, Any] = {"service": self.service.name, "policy": policy_kind, "llm": None,
                                   "memory": self.memory_level}
        if policy_kind == "llm":
            details["llm"] = self.llm_settings().describe()
        self.run = self.results.new_run(command, details)
        self.server.set_log_file(self.run.path / "server.log")
        self.log(f"{self.run.name} of '{self.service.name}' started: parity {' '.join(command)}")
        self.log(f"Run folder: {self.run.path}")
        self.log(f"Follow this log from another window with: run.ps1 watch   (or ./run.sh watch)")
        return self.run

    def adopt_run(self, run: Run) -> None:
        """Write into a run another App started (the demo uses two configs in one run)."""
        self.run = run
        self.server.set_log_file(run.path / "server.log")

    def finish_run(self, outcome: str) -> None:
        if self.run is not None:
            totals = self.run.llm_totals
            if totals.get("calls"):
                self.log(f"LLM total for {self.run.name}: {int(totals['calls'])} calls, "
                         f"{int(totals['input_tokens']):,} tokens in, {int(totals['output_tokens']):,} out"
                         + (f"; estimated cost ${totals['cost_usd']:.4f} (tentative)" if totals.get("cost_usd")
                            else "; " + NO_PRICE_HINT))
            self.log(f"{self.run.name} finished: {outcome}")
            self.log(f"Everything is in {self.run.path}")
            self.run.finish(outcome)

    def new_evidence(self, phase: str, journey_id: str, *, screenshots: bool = True) -> Evidence | None:
        if self.run is None:
            return None
        return Evidence(self.run.journey_dir(phase, journey_id), self.redact,
                        screenshots=self.screenshots and screenshots)

    def log_verdict(self, journey_id: str, platform: str, verdict: Verdict, evidence: Evidence | None) -> None:
        if verdict.kind == PARITY_OK:
            meaning = "match: the app stored the same data as the website"
        elif verdict.kind in CANDIDATE_BUGS:
            meaning = "CANDIDATE BUG: a person must triage it"
        else:
            meaning = "inconclusive: no result, not a bug"
        tag = f"[{platform}] {journey_id}"
        self.log(f"{tag}  RESULT  {verdict.kind}  ({meaning})")
        self.log(f"{tag}    why: {verdict.summary}")
        for difference in verdict.differences[:12]:
            self.log(f"{tag}    - {difference.describe()}")
        if len(verdict.differences) > 12:
            self.log(f"{tag}    ... and {len(verdict.differences) - 12} more differences (see report.md)")
        for note in verdict.notes:
            if note and "\n" not in note:
                self.log(f"{tag}    note: {note}")
        if evidence is not None:
            self.log(f"{tag}    evidence: {evidence.folder}")

    # ----- secrets and template variables -----

    def secrets(self) -> dict[str, str]:
        if not self.secrets_file.is_file():
            raise EnvError("the test server has not been set up yet; run: ./run.sh bootstrap")
        try:
            data = json.loads(self.secrets_file.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise EnvError(f"{self.secrets_file} is damaged; run: ./run.sh bootstrap") from exc
        if not isinstance(data, dict) or not isinstance(data.get("token"), str):
            raise EnvError(f"{self.secrets_file} has no token; run: ./run.sh bootstrap")
        if data["token"] not in self._redact:
            self._redact.append(data["token"])
        return data

    def token(self) -> str:
        """The API token: from bootstrap (local test server) or from .env (hosted service)."""
        if not self.service.server.hosted:
            return self.secrets()["token"]
        name = self.service.api.token_env
        value = os.environ.get(name, "").strip()
        if not value:
            raise EnvError(f"the API token for '{self.service.name}' is not set: put {name}=... in .env "
                           "(see .env.example for what it needs)")
        self.add_secret(value)
        return value

    def password(self) -> str:
        """The account password: from service.toml (local test server) or from .env (hosted service)."""
        account = self.service.account
        if not self.service.server.hosted:
            return account.password
        value = os.environ.get(account.password_env, "") if account.password_env else ""
        if not value:
            raise EnvError(f"the password of '{account.username}' is not set: "
                           + (f"put {account.password_env}=... in .env" if account.password_env
                              else "set [account] password_env in service.toml and put the password in .env"))
        self.add_secret(value)
        return value

    def variables(self, params: dict[str, str] | None = None, run_tag: str = "") -> dict[str, str]:
        """The values of the {placeholders} in goals, paths, probes and calls.

        For a hosted service the password and the token are not among them: they would end up in
        the LLM's prompt. Goals name them with <<password>> and <<token>> instead (secretvalues.py).
        """
        account = self.service.account
        base = {
            "username": account.username,
            "email": account.email,
            "owner": account.username,
            "web_url": self.service.server.url,
            "android_host": self.service.android.host,
            "server": self.service.server.url,
            "run_tag": run_tag,
            **dates_used(self.config.directory),
        }
        if not self.service.server.hosted:
            base["password"] = account.password
            base["token"] = self.secrets()["token"]
        for key, value in self.service.variables.items():
            base[key] = render(value, base, f"[variables] {key}")
        merged = dict(base)
        for key, value in (params or {}).items():
            if key in base:
                raise ConfigError(f"journey param '{key}' clashes with a built-in variable")
            merged[key] = render(value, base, f"param '{key}'")
        return merged

    def secret_values(self, since: datetime) -> SecretValues:
        """<<password>>, <<token>> and, with a [mail] table, <<email_code>> (a code sent after `since`)."""
        providers: dict[str, Callable[[], str]] = {"password": self.password, "token": self.token}
        mail = self.service.mail
        if mail is not None:
            box: list[Mailbox] = []

            def email_code() -> str:
                if not box:
                    settings = MailboxSettings.from_env(os.environ)
                    self.add_secret(settings.password)
                    box.append(Mailbox(settings, mail))
                return box[0].wait_for_code(since)

            providers["email_code"] = email_code
        return SecretValues(providers, self.add_secret)

    def token_fingerprint(self) -> str:
        """Identifies the server's API token without revealing it."""
        return hashlib.sha256(self.secrets()["token"].encode()).hexdigest()[:16]

    def android_signature(self) -> dict[str, str]:
        """What the app's saved sign-in must match: the test server's token, or the hosted account."""
        if self.service.server.hosted:
            return {"account": self.service.account.username}
        return {"token": self.token_fingerprint()}

    def check_android_setup(self) -> None:
        """The app's saved sign-in must belong to the current server, or every journey fails."""
        try:
            recorded = json.loads(self.android_state.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise EnvError("the Android app has not been signed in yet; run: setup --platform android") from None
        except ValueError as exc:
            raise EnvError(f"{self.android_state} is damaged; run: setup --platform android") from exc
        if not isinstance(recorded, dict):
            raise EnvError(f"{self.android_state} is damaged; run: setup --platform android")
        for key, value in self.android_signature().items():
            if recorded.get(key) != value:
                what = ("an older test server (bootstrap or demo has run since)" if key == "token"
                        else f"another account than '{value}'")
                raise EnvError(f"the Android app is signed in to {what}; run: setup --platform android")

    def fixture_calls(self, journey: Journey, phase: str) -> tuple[ApiCall, ...]:
        """Service-wide calls around the journey's own: prepare = service, journey; cleanup = journey, service."""
        if phase == "prepare":
            return self.service.prepare + journey.prepare
        return journey.cleanup + self.service.cleanup

    def run_fixtures(
        self, journey: Journey, variables: dict[str, str], run_tag: str, phase: str, tag: str, own: set[str]
    ) -> None:
        """The prepare or cleanup calls. `own` collects the ids this run created, across both phases."""
        calls = self.fixture_calls(journey, phase)
        if not calls:
            return
        run_calls(
            calls, base_url=self.service.server.api_base, headers=api_headers(self.service, self.token()),
            variables=variables, run_tag=run_tag, what=phase, log=lambda message: self.log(f"{tag}{message}"),
            keep_going=phase == "cleanup", own_values=own,
        )

    def llm_settings(self) -> LlmSettings:
        """The LLM actually in use: service.toml, overridden by the environment and .env."""
        settings = resolve_llm(self.service.llm, os.environ)
        if self.muse_chat.report_sessions is not None:
            return replace(settings, sidechat=True, compact_repeat=False, request_id=True)
        return settings

    def preflight(self, policy_kind: str) -> None:
        """Check hosted credentials before touching the selected model/client."""
        if self.service.server.hosted:
            self.token()
        if policy_kind == "llm":
            settings = self.llm_settings()
            self.log(f"LLM: {settings.describe()}")
            build_client(settings, os.environ, self.muse_chat).preflight()
        elif policy_kind not in ("scripted", MANUAL):
            raise ConfigError(f"unknown policy '{policy_kind}'; use one of {SETUP_POLICY_KINDS}")

    def android_for_run(self) -> Any:
        """[android] as it applies to this run: for the fixed APK, the fixed file and version replace the others."""
        android = self.service.android
        if not self.fixed_apk:
            return android
        if not android.apk_fixed:
            raise ConfigError(f"'{self.service.name}' has no [android] apk_fixed: it is not a bug-mode site")
        return replace(android, apk=android.apk_fixed, apk_url=android.apk_fixed_url,
                       version_code=android.version_code_fixed)

    def prepare_device(self, *, force: bool = False, store_wait_s: float = 0) -> DeviceReport:
        """Start the emulator if needed, install the app, switch animations off.

        Done once per invocation, unless `force` asks for it again (after the device was lost).
        With store_wait_s, an app that is missing and has no APK file is installed by a person
        from its Play Store page, which the tool opens on the device.
        """
        if force or self._device_ready is None:
            android = self.android_for_run()
            self.log("Preparing the Android device")
            self._device_ready = DevicePreparer(
                Adb(serial=android.serial, adb_path=android.adb), android, self.log,
                emulator_log=self.results.device_dir / "emulator.log", store_wait_s=store_wait_s,
                # Only where every journey starts with the app's data wiped anyway, and never halfway through a run.
                fresh=(os.getenv("PARITY_FRESH_APP") == "1" and not force and
                       all(journey.blank for journey in self.config.journeys)),
            ).prepare()
        return self._device_ready

    def phone_setup(self, variables: dict[str, str]) -> PhoneSetup | None:
        """The time zone and the account of another app this site's app needs on the phone; None for the other sites."""
        android = self.service.android
        caldav = android.caldav
        account = caldav is not None or android.nextcloud is not None
        if not account and not android.timezone:
            return None
        return PhoneSetup(
            Adb(serial=android.serial, adb_path=android.adb), android, self.log,
            calendar=render(caldav.calendar, variables, "[android.caldav] calendar") if caldav else "",
            task_lists=tuple(render(name, variables, "[android.caldav] task_lists") for name in caldav.task_lists) if caldav else (),
            address_books=caldav.address_books if caldav else (),
            username=self.service.account.username if account else "", password=self.password() if account else "",
        )

    # ----- factories -----

    def make_driver(self, platform: str, start_path: str, *, for_setup: bool = False,
                    record_dir: Path | None = None, signed_out: bool = False) -> Driver:
        """`record_dir`: where the journey's video goes; never given for a sign-in (it shows the secrets)."""
        if for_setup:
            record_dir = None
        if platform == "web":
            return WebDriver(
                base_url=self.service.server.url,
                start_path=start_path,
                storage_state=None if for_setup or signed_out else self.web_state,
                headless=self.service.web.headless and not self.show_browser,
                alert_selectors=self.service.web.alert_selectors,
                viewport=self.service.web.viewport,
                timezone=self.service.android.timezone,  # the website's user lives where the phone's user lives
                record_dir=record_dir,
                upload_files=tuple(self.config.directory / "files" / name for name in self.service.android.files),
            )
        if platform == "android":
            android = self.service.android
            open_link = android.open_links and start_path != "/" and not for_setup
            app_link = "" if for_setup else (android.start_link.replace("{server}", quote(f"http://{android.host}", safe=""))
                                             .replace("{username}", quote(self.service.account.username, safe="")))
            return AndroidDriver(
                Adb(serial=android.serial, adb_path=android.adb),
                package=android.package,
                reset="none" if for_setup else android.reset,
                snapshot_name=android.snapshot_name,
                reverse_ports=android.reverse_ports,
                grant=android.grant,
                file_window=android.file_window,
                files=tuple(self.config.directory / "files" / name for name in android.files),
                old_files=tuple(sorted({path.name for path in self.config.directory.parent.glob("*/files/*")})),
                account_app=NEXTCLOUD if android.nextcloud else "",
                start_url=self.service.server.url + start_path if open_link else app_link,
                record_dir=record_dir,
            )
        raise ConfigError(f"unknown platform '{platform}'")

    def make_policy(self, kind: str, item_id: str, platform: str, variables: dict[str, str]) -> Policy:
        if kind == MANUAL:
            raise ConfigError("--policy manual is only for setup: a person signs in, the journeys run by themselves")
        if kind == "llm":
            client = build_client(self.llm_settings(), os.environ, self.muse_chat)
            return LLMPolicy(client, self.service.limits.decision_retries)
        if kind == "scripted":
            key = f"{item_id}.{platform}"
            steps = self.config.scripts.get(key)
            if steps is None:
                raise ConfigError(f"no scripted steps for '{key}'; add them to the scripts file or use --policy llm")
            rendered = [
                {k: render(v, variables, f"script '{key}'") if isinstance(v, str) else v for k, v in step.items()}
                for step in steps
            ]
            return ScriptedPolicy(rendered)
        raise ConfigError(f"unknown policy '{kind}'; use one of {POLICY_KINDS}")


# ----- bootstrap -----


def check_access(app: App) -> None:
    """The hosted server answers and accepts the test account's token."""
    server, account = app.service.server, app.service.account
    url = server.api_base + server.health_path
    app.log(f"Checking API access to '{app.service.name}' at {url} as '{account.username}'")
    try:
        status, reply = http_json("GET", url, api_headers(app.service, app.token()))
    except EnvError as exc:
        if "127.0.0.1" in url or "localhost" in url:
            raise EnvError(f"the '{app.service.name}' server on this PC does not answer ({exc}). "
                           f"Start it with: ./servers.sh up {app.service.name}") from exc
        raise
    if status != 200:
        raise EnvError(f"GET {url} answered HTTP {status}: the token in {app.service.api.token_env} is not accepted")
    if server.account_field:
        found = reply.get(server.account_field) if isinstance(reply, dict) else None
        if found != account.username:
            raise EnvError(f"the token in {app.service.api.token_env} belongs to '{found}', "
                           f"not to the test account '{account.username}' in service.toml")
    app.log("API access works. A hosted service has no test server to build; next: setup --platform web")


def bootstrap(app: App) -> None:
    if app.service.server.hosted:
        check_access(app)
        return
    app.log(f"Bootstrapping the '{app.service.name}' test server at {app.service.server.url}")
    app.state_dir.mkdir(parents=True, exist_ok=True)
    try:
        secrets = app.recipe.bootstrap(app.service, app.data_dir, app.server, app.log)
    finally:
        app.server.stop()
    app.secrets_file.write_text(json.dumps(secrets, indent=2) + "\n", encoding="utf-8")
    app.secrets_file.chmod(0o600)
    app.web_state.unlink(missing_ok=True)  # an old session belongs to the old server
    app.android_state.unlink(missing_ok=True)  # so does the app's saved sign-in
    app.log("Bootstrap finished. The server is stopped and its snapshot is saved.")


# ----- setup -----


def _names(observation: Any) -> set[str]:
    return {element.name.strip().casefold() for element in observation.elements}


_LOGIN_PAGE = re.compile(r"/(log[_-]?in|sign[_-]?in|auth/sign|users/sign|accounts/login)(\b|/|$)", re.IGNORECASE)


def looks_like_login_page(location: str) -> bool:
    """Whether a website address is a sign-in page. A saved login that has expired lands on one."""
    return bool(_LOGIN_PAGE.search(location.split("?", 1)[0]))


def _verify_setup(setup: SetupJourney, driver: Driver) -> None:
    observation = driver.observe()
    if observation.platform == "web" and looks_like_login_page(observation.location):
        raise EnvError(f"setup '{setup.id}': the website shows its sign-in page ({observation.location}), "
                       "so the sign-in did not hold")
    names = _names(observation)
    if setup.verify_present and setup.verify_present.casefold() not in names:
        raise EnvError(f"setup '{setup.id}': expected to see '{setup.verify_present}' afterwards, but it is missing")
    if setup.verify_absent and setup.verify_absent.casefold() in names:
        raise EnvError(f"setup '{setup.id}': '{setup.verify_absent}' is still shown, so the setup did not take effect")


def _wait_for_person(app: App, platform: str, tag: str, goal: str) -> None:
    """--policy manual: a person signs in by hand (password, two-factor code, CAPTCHA) while the tool waits."""
    where = "the browser window that just opened" if platform == "web" else "the emulator window"
    app.log(f"{tag}  A PERSON SIGNS IN NOW, in {where}.")
    app.log(f"{tag}    task: {goal}")
    app.log(f"{tag}    <<password>> means the password in .env; type it yourself. Nothing you type is recorded.")
    app.log(f"{tag}    When the signed-in page is shown, come back here and press Enter (Ctrl+C cancels).")
    try:
        app.ask("Press Enter when you are signed in: ")
    except EOFError:
        raise ConfigError("--policy manual needs a terminal, to wait for the person signing in") from None
    app.log(f"{tag}  the person says the sign-in is done; checking")


def setup(app: App, platform: str, policy_kind: str) -> None:
    """Sign in once on a platform, keep the session, and re-snapshot the server."""
    matching = [s for s in app.config.setup if s.platform == platform]
    if len(matching) != 1:
        raise ConfigError(f"journeys.toml must define exactly one [[setup]] for platform '{platform}'")
    item = matching[0]
    app.preflight(policy_kind)
    app.web_state.parent.mkdir(parents=True, exist_ok=True)
    if platform == "android":
        app.prepare_device()
    manual = policy_kind == MANUAL
    variables = app.variables(run_tag=token_hex(4))
    goal = render(item.goal, variables, f"setup '{item.id}' goal")
    policy = None if manual else app.make_policy(policy_kind, item.id, platform, variables)
    policy_name = "a person, by hand" if policy is None else policy.name
    phase = f"setup-{platform}"
    tag = f"[{platform}] {item.id}"
    app.log(f"== {phase}: sign in once on {platform} ({policy_name}) ==")
    # No screenshots while signing in: the token or password is visible on screen, and text
    # can be blanked out of the evidence but pictures cannot.
    evidence = app.new_evidence(phase, item.id, screenshots=False)
    if evidence is not None:
        evidence.write_text("goal.txt", goal + "\n")
    if manual and platform == "web":
        app.show_browser = True  # the person needs to see the browser
    try:
        app.server.restore()
        driver = app.make_driver(platform, render(item.start_path, variables, f"setup '{item.id}' start_path"),
                                 for_setup=True)
        try:
            if isinstance(driver, AndroidDriver):
                driver.clear_app_data()
            driver.open()
            if policy is None:
                _wait_for_person(app, platform, tag, goal)
            else:
                try:
                    result = run_steps(
                        driver=driver, policy=policy, goal=goal, hints=[], limits=app.service.limits,
                        log=lambda message: app.log(f"{tag}  {message}"), recorder=evidence,
                        fill=app.secret_values(datetime.now(UTC)).fill, hide=app.redact,
                    )
                finally:
                    _save_app_log(driver, evidence)
                if result.status != COMPLETED:
                    app.log(f"{tag}  RESULT  SETUP FAILED  ({result.status})")
                    app.log(f"{tag}    why: {result.message}")
                    raise EnvError(f"setup '{item.id}' ended as '{result.status}': {result.message}")
            _verify_setup(item, driver)
            if isinstance(driver, WebDriver):
                driver.save_storage(app.web_state)
            elif isinstance(driver, AndroidDriver) and app.service.android.reset == "snapshot":
                # Only an emulator has snapshots. On a phone (reset = "none") the signed-in
                # app simply stays signed in; each journey restarts it with force-stop.
                driver.save_snapshot()
            if isinstance(driver, AndroidDriver):
                app.android_state.write_text(
                    json.dumps({**app.android_signature(), "snapshot": app.service.android.snapshot_name,
                                "signed_in_at": _now()}, indent=2) + "\n",
                    encoding="utf-8",
                )
        finally:
            driver.close()
        if platform == "web":
            # Prove the saved session works in a brand-new browser.
            check = app.make_driver("web", "/")
            try:
                check.open()
                _verify_setup(item, check)
            finally:
                check.close()
        # The session now exists on the server too, so it must be part of the snapshot.
        app.server.snapshot()
    finally:
        app.server.stop()
    app.log(f"{tag}  RESULT  SETUP OK  (signed in and saved)")
    if app.run is not None:
        app.run.record_phase(phase, {"setup": "ok", "policy": policy_name})


def _setup_item(app: App, platform: str) -> SetupJourney:
    matching = [s for s in app.config.setup if s.platform == platform]
    if len(matching) != 1:
        raise ConfigError(f"journeys.toml must define exactly one [[setup]] for platform '{platform}'")
    return matching[0]


def web_session_works(app: App) -> bool:
    """Whether the saved website session still signs in (sessions on real websites expire)."""
    if not app.web_state.is_file():
        app.log("[web] no saved sign-in for this website yet")
        return False
    item = _setup_item(app, "web")
    app.server.restore()
    driver = app.make_driver("web", "/")
    try:
        driver.open()
        try:
            _verify_setup(item, driver)
        except EnvError as exc:
            app.log(f"[web] the saved sign-in no longer works ({exc})")
            return False
    finally:
        driver.close()
    return True


def app_signed_in(app: App, attempts: int = 4, pause_s: float = 3.0) -> bool:
    """Whether the app on the device is signed in to the right server or account.

    Checks the record that setup wrote, then the app itself: an app that was reinstalled
    from the Play Store since setup is signed out again. The app's first screen can take
    a few seconds to load, so it is looked at more than once.
    """
    try:
        app.check_android_setup()
    except EnvError as exc:
        app.log(f"[android] {exc}")
        return False
    item = _setup_item(app, "android")
    app.server.restore()  # a local test server must be up for the app to show its signed-in screen
    driver = app.make_driver("android", "/")
    try:
        driver.open()
        problem = ""
        for attempt in range(attempts):
            try:
                _verify_setup(item, driver)
                return True
            except EnvError as exc:
                problem = str(exc)
            if attempt + 1 < attempts:
                time.sleep(pause_s)
        app.log(f"[android] the app is not signed in ({problem})")
        return False
    finally:
        driver.close()


def describe_plan(app: App, target: str, journeys: tuple[Journey, ...], policy_kind: str) -> list[str]:
    """What a web.sh or app.sh run is about to test, in plain lines for the log and plan.txt."""
    service = app.service
    hosted = service.server.hosted
    if policy_kind == "llm":
        try:
            decider = f"the LLM: {app.llm_settings().describe()}"
        except ConfigError as exc:
            decider = f"the LLM, but its settings in .env are not usable: {exc}"
    else:
        decider = "no LLM: fixed steps from scripts.toml"
    site = (f"{service.server.url} (not reset between journeys: each journey run gets a random tag, makes "
            "its own things and removes them afterwards ([[prepare]] and [[cleanup]] in service.toml))" if hosted
            else f"{service.server.url} (a private test server, reset before every journey)")
    lines = [
        "WHAT THIS RUN TESTS",
        f"  site        {service.name}: {site}",
    ]
    if target == "web":
        lines += [
            "  where       the website, in a Chromium window you can watch (each element is outlined",
            "              in pink before it is used)",
            f"  steps by    {decider}",
            "  result      each journey that finishes and passes its checks is saved as memory for the app",
            f"              test, in {app.results.memory_dir}",
            "  pass means  REFERENCE LEARNED: the website did the task and stored the expected data",
        ]
    else:
        lines += [
            f"  where       the Android app {service.android.package}, on the emulator (watch its window;",
            "              a dot shows where each tap lands)",
            f"  steps by    {decider}",
            f"  memory      the website test's results in {app.results.memory_dir}, given to the agent at",
            f"              level '{app.memory_level}' (none, local, raw, plan, full, oracle)",
            *(["  guide       this is an APK + website memory run: the website's steps are given to the agent with every decision "
               "after sign-in (the level above belongs to an older, separate memory)"]
              if os.environ.get("PARITY_PILOT_GUIDE", "").strip() else []),
            "  pass means  PARITY_OK: the app stored the same data on the server as the website did.",
            "              Any difference is a CANDIDATE BUG for a person to check.",
        ]
    lines.append(f"  journeys    {len(journeys)}")
    if task_mode() == "report":
        lines.append(f"  task        the bug report as its reporter wrote it, for every agent (PARITY_TASK=report): "
                     f"{report_file(app.root, service.name)}; the journeys' goals are not given")
    for number, journey in enumerate(journeys, start=1):
        if task_mode() == "report":
            lines.append(f"    {number}. {journey.id}")
            continue
        try:
            goal = render(journey.goal, app.variables(journey.params, run_tag="<tag>"), journey.id)
        except (ConfigError, EnvError):
            goal = journey.goal  # the test server is not built yet, so placeholders stay as written
        goal = " ".join(goal.split())
        if len(goal) > 150:
            goal = goal[:147] + "..."
        lines.append(f"    {number}. {journey.id:<15} {goal}")
    lines += [
        f"  saved in    {app.results.root}",
        "  follow      this window shows every step; from another window: ./run.sh watch",
    ]
    return lines


# ----- running one journey -----


def _capture(app: App, journey: Journey, variables: dict[str, str], run_tag: str) -> dict[str, Any]:
    """The probed data, with this run's tag replaced by "{run_tag}" so two runs compare field by field."""
    state = capture_state(app.service, journey, variables, app.service.server.api_base, app.token())
    return mask_run_tag(state, run_tag)


_SETTLE_STEP_S = 1.5


def sign_in_kind(configured: str | None, policy_kind: str, *, replay: bool) -> str:
    """Who signs the app in again before a journey: the site's own choice (--sign-in), else the journey's policy; a
    replay's fixed steps are for the journey, not the sign-in, so a replay without a configured choice uses the LLM."""
    return configured or ("llm" if replay else policy_kind)


@dataclass(frozen=True)
class PathsPlan:
    file: Path  # where the run's trails are kept
    seed: Path | None  # read when `file` has none yet
    mode: str  # route or drive (trail.py)
    record_only: bool  # the run only records: nothing is shown to the agent or performed for it


def paths_plan(level: str, fixed_apk: bool, share: bool, has_memory: bool, folder: Path) -> PathsPlan | None:
    """Which trails a run at this memory level uses. `trail` keeps its own file (the taps up to each form, as before).
    `drive` replays the shared paths of the APK: what any earlier completed run of it took, whatever that run's level;
    an APK with none of its own starts from those of the other one (the fixed APK from the APK with the bug, the APK
    with the bug from the fixed one: the way that worked on the version that works is tried on the version under test,
    as in regression testing). Every other level records the way it takes into the shared paths (unless `share` is
    off), and is itself unchanged by that."""
    apk = "after" if fixed_apk else "before"
    if level == "trail" and has_memory:
        return PathsPlan(folder / f"trail-{apk}.json", None, "route", False)
    if level == "drive" and has_memory:
        other = "paths-before.json" if fixed_apk else "paths-after.json"
        return PathsPlan(folder / f"paths-{apk}.json", folder / other, "drive", False)
    if share:
        return PathsPlan(folder / f"paths-{apk}.json", None, "drive", True)
    return None


def code_fingerprint() -> str:
    """Eight hex digits that name the tool's code (every .py file of the package): written into each run's record, so
    results of runs made with different versions of the code are never taken for one experiment."""
    digest = hashlib.sha256()
    for path in sorted(Path(__file__).parent.rglob("*.py")):
        digest.update(path.relative_to(Path(__file__).parent).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:8]


def _data_watch(
    app: App, journey: Journey, variables: dict[str, str], run_tag: str, reference: RunRecord | None, run: RunRecord,
) -> DataWatch | None:
    """Reads the stored data after every step (stopping.DataWatch): each step records what it stored, and an app
    run ends once the app has made the change the website run made. None when the journey reads nothing."""
    if not journey.probes:
        return None
    wanted = None
    if reference is not None and reference.state_before and reference.state_after:
        wanted = website_change(reference.state_before, reference.state_after)
    parts = reference_parts(reference.steps) if reference is not None else []
    return DataWatch(lambda: _capture(app, journey, variables, run_tag), run.state_before, wanted, parts)


_BUG_POLL_S = 10  # how often the stored data is read while waiting for a bug to show after the run (bug_wait_s)


def _wait_for_bug(
    app: App, journey: Journey, variables: dict[str, str], run_tag: str, bug_watch: BugWatch, steps: list[Any],
    limit_s: int, sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
) -> int | None:
    """Read the stored data every _BUG_POLL_S seconds for up to `limit_s` seconds after a run: the seconds waited when
    it shows the reported bug (bugsign.BugWatch), else None. The reading itself counts too: a calendar's adapter answers
    only after 10 seconds while the event is not there, and 180 seconds became 380 (etar-2019, 2026-12-22)."""
    waited, slept, start = 0, 0, clock()
    since: int | None = None  # a rule with hold_s: shown from here on
    while waited < limit_s:
        pause = min(_BUG_POLL_S, limit_s - waited)
        sleep(pause)
        slept += pause
        waited = max(slept, int(clock() - start))
        try:
            state = _capture(app, journey, variables, run_tag)
        except EnvError:
            continue
        if bug_watch.shows(steps, state):
            since = waited if since is None else since
            if waited - since >= bug_watch.signature.hold_s:
                return since
        else:
            since = None
    return None


def _settled_state(
    app: App, journey: Journey, variables: dict[str, str], run_tag: str,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """The stored data once it has stopped changing.

    A client may send its last request after the screen has settled (apps often upload in the
    background). One reading taken too early would look like a difference between the two
    clients, so the data is read again until two readings in a row agree, for at most
    [limits] settle_s seconds.
    """
    state = _capture(app, journey, variables, run_tag)
    waited = 0.0
    while waited < app.service.limits.settle_s:
        sleep(_SETTLE_STEP_S)
        waited += _SETTLE_STEP_S
        again = _capture(app, journey, variables, run_tag)
        if again == state:
            break
        state = again
    return state


# The start of an ENV_ERROR message when the app could not be signed in before a journey: not a device failure,
# so the device is not restarted for it.
SIGN_IN_FAILED = "the app could not be signed in before the journey"
# Read by scripts/run_long_journeys.py, which makes the run once more on a server that is reset.
DATA_CHANGED = "the first try had already changed the server's data"


def _signin_text(app: App, platform: str, variables: dict[str, str]) -> str:
    """The platform's sign-in goal, for an app journey: an app that starts signed out can then recover."""
    if platform != "android" and task_mode() != "report":
        return ""
    for item in app.config.setup:
        if item.platform == platform:
            try:
                return " ".join(render(item.goal, variables, f"setup '{item.id}' goal").split())
            except ConfigError:
                return ""
    return ""


def _account_llm(app: App, run: RunRecord, policy_kind: str, tag: str, policy: Any = None) -> None:
    """Log this journey run's LLM calls, tokens and tentative cost, and add them to the run's totals."""
    if not run.usage.get("calls"):
        return
    price = resolve_price(app.llm_settings().kind, os.environ) if policy_kind == "llm" else None
    run.cost_usd = round(cost_usd(run.usage, price), 6)
    run.cost_basis = price.basis if price is not None else "no price set"
    app.log(f"{tag}  LLM use: {describe(run.usage, price)}")
    client = getattr(policy, "client", None)
    if (task_mode() != "pilot" and app.muse_chat.report_sessions is None and not app._chat_logged
            and (getattr(client, "chat_url", None) or getattr(client, "session_notes", []))):
        app._chat_logged = True  # the chat belongs to the whole run, so it is named once
        if client.chat_url:
            app.log(f"Muse side chat of this run of '{app.service.name}' (every journey of this run is in it): "
                    f"{client.chat_url}")
        for note in client.session_notes:
            app.log(f"WARNING  {note}")
    if app.run is not None:
        app.run.add_llm_usage(run.usage, run.cost_usd)


def log_llm_total(app: App, label: str, runs: list[RunRecord]) -> None:
    """One line with the LLM calls, tokens and tentative cost of the given journey runs."""
    usage: dict[str, float] = {}
    cost = 0.0
    for run in runs:
        add_usage(usage, run.usage, run.cost_usd)
        cost += run.cost_usd
    if not usage.get("calls"):
        return
    priced = any(run.cost_basis and run.cost_basis != "no price set" for run in runs)
    note = f"; estimated cost ${cost:.4f} (tentative)" if priced else "; " + NO_PRICE_HINT
    app.log(f"{label}  LLM total: {int(usage['calls'])} calls, {int(usage['input_tokens']):,} tokens in, "
            f"{int(usage['output_tokens']):,} out{note}")


def _save_app_log(driver: Any, evidence: Evidence | None) -> None:
    """The browser console (web) or the device log (android) of this journey, into its evidence."""
    if evidence is None:
        return
    reader = getattr(driver, "app_log", None)
    if reader is None:
        return
    try:
        evidence.write_text("app-log.txt", reader() + "\n")
    except Exception as exc:  # noqa: BLE001 - evidence must never stop a journey
        evidence.write_text("app-log.txt", f"(could not read the app log: {exc})\n")


def memory_log_lines(tag: str, level: str, hints: list[str]) -> list[str]:
    """The run log's account of the memory: how much, then every line of it, as the agent gets it.

    The same lines are part of the prompt of every step (prompts.build_user_prompt), between the goal and
    "STEPS SO FAR"; the log shows them once, so a reader sees what the agent was given without opening files.
    """
    if not hints:
        return [f"{tag}  memory given to the agent: level '{level}', nothing (the agent gets only the goal)"]
    lines = [f"{tag}  memory given to the agent: level '{level}', {len(hints)} lines, in the prompt of every "
             "step (between the goal and the steps so far):"]
    if hints[0] == HEADING:
        lines = [f"{tag}  website guide available for screen-specific retrieval ({len(hints)} lines)"]
    lines += [f"{tag}    | {hint}" for hint in hints]
    lines.append(f"{tag}    (end of the memory)")
    return lines


def same_task_goal(journey, pilot_task) -> bool:
    """The journey is the v2 task: the same goal as written. Compared before placeholders such as {friday} are filled,
    since the task keeps them as written (2026-12-20: a goal naming its dates failed every run on this check)."""
    return journey.goal == pilot_task.goal


def run_journey(
    app: App,
    journey: Journey,
    platform: str,
    policy_kind: str,
    guide: Guide | None,
    evidence: Evidence | None = None,
    make_policy: Callable[[dict[str, str]], Policy] | None = None,
    reference: RunRecord | None = None,
    start: dict[str, Any] | None = None,
) -> RunRecord:
    """Reset (snapshot) or prepare (hosted), run one journey on one platform, and record the state around it.

    `start` is the data a first try began with: this second try ends before its first step when the server holds other data.

    `guide` is the memory of the website run; the agent receives it at the App's memory level.
    The website run itself (learn) has none.
    """
    run_tag = token_hex(4)
    variables = app.variables(journey.params, run_tag=run_tag)
    if platform == "android":
        variables["server"] = f"http://{app.service.android.host}"  # the emulator reaches the host's server here
    report_mode = task_mode() == "report"
    long_goal = task_mode() == "goal" and os.getenv("PARITY_LONG_GOAL") == "1"
    website_route = report_mode or long_goal
    pilot_mode = task_mode() == "pilot"
    signin = "" if journey.blank else _signin_text(app, platform, variables)
    if report_mode:
        goal = report_goal(load_report(app.root, app.service.name), run_tag)
        if journey.signin:
            signin = render(journey.signin_for(platform), variables, f"journey '{journey.id}' sign-in")
    else:
        goal = render(journey.goal, variables, f"journey '{journey.id}' goal")
        if (pilot_mode or long_goal) and journey.signin:
            signin = render(journey.signin_for(platform), variables, f"journey '{journey.id}' sign-in")
    # A replay brings its own fixed steps, built with this run's values.
    tool, tool_phase = chosen_tool() if platform == "android" and report_mode else ("", "")
    policy = (ToolPolicy(tool, app.llm_settings().model) if tool else make_policy(variables) if make_policy is not None
              else app.make_policy(policy_kind, journey.id, platform, variables))
    tag = f"[{platform}] {journey.id}"
    memory_goal = "" if report_mode else goal  # the memory is left whole when the goal holds none of its values
    hints = (guide.prompt_lines(app.memory_level, variables, goal=memory_goal)
             if guide is not None and not website_route else [])
    if website_route and guide is not None:
        if not usable_guide(reference) or reference.journey_id != journey.id:
            raise ConfigError("Missing verified website memory for this report")
        report_forms = []
        report_selections = []
        report_operations = []
        hints = report_memory_lines(reference, variables, goal if report_mode else "", signin,
                                    forms=report_forms, selections=report_selections,
                                    operations=report_operations) if app.memory_level == "full" else []
    hint_sheet = (report_hints.sheet(reference, variables)
                  if report_mode and platform == "android" and guide is not None and app.memory_level == "full" else [])
    if long_goal and platform == "android":
        hint_sheet = whole_list(hints)
    if website_route and guide is not None and app.memory_level == "full" and not hints and not hint_sheet:
        raise ConfigError("Report guide has no transferable steps after sign-in filtering")
    given = hint_sheet or hints  # with a sheet the agent gets nothing else of the website (ReportGuide)
    pilot_task = None
    pilot_condition = ""
    pilot_guide, pilot_guide_from = "", ""
    v2 = pilot_mode and os.getenv("PARITY_PILOT_PROTOCOL") == "v2"
    plan = []
    if v2:
        from .journey_verify import JourneyWatch, fixture_digest, load_task, digest
        from .journey_plan import load_plan
        pilot_task = load_task(app.config.directory, journey.id)
        pilot_condition = pilot_condition_of(platform)
        hints = []
        settings = app.llm_settings()
        if (settings.model != os.getenv("PARITY_EXPECT_MODEL") or settings.provider != "compatible"
                or not settings.request_id or not same_task_goal(journey, pilot_task) or not journey.blank
                or guide is not None):
            raise ConfigError("v2 goal, isolation or model mismatch")
        pilot_guide_from = os.getenv("PARITY_FALLBACK", "")
        if pilot_condition in ("docplan", "webguide") and not pilot_guide_from:
            try:
                data = json.loads(Path(os.environ["PARITY_PLAN"]).read_text(encoding="utf-8"))
                # The plan was compiled for the task's goal as written (placeholders and all), like the task itself.
                plan = load_plan(data, os.environ["PARITY_PLAN_SHA"], os.environ["PARITY_IDENTITY"],
                                 pilot_condition, pilot_task.goal)
                pilot_guide_from = pilot_condition
                pilot_guide = data["sha"]
            except (ValueError, KeyError, OSError, TypeError):
                pilot_guide_from = "invalid_or_stale_plan"
        if pilot_condition == "webguide" and not plan:
            raise ConfigError(f"Cannot launch a guided APK without verified website facts ({pilot_guide_from})")
    elif pilot_mode:
        # The journey pilot (pilot.py): the condition decides the one GUIDE block; nothing else from the website.
        pilot_task = load_pilot_tasks(app.config.directory, set(app.service.probes)).get(journey.id)
        if pilot_task is None:
            raise ConfigError(f"PARITY_TASK=pilot: journey '{journey.id}' has no task in {app.config.directory}/pilot.toml")
        pilot_condition = pilot_condition_of(platform)
        pilot_guide, pilot_guide_from = pilot_guide_text(pilot_task, pilot_condition)
        hints = pilot_guide_lines(pilot_guide)
        app.log(f"{tag}  pilot condition '{pilot_condition}'" + (f", guide from {pilot_guide_from}"
                                                                  if pilot_guide_from else ""))
        for line in hints:
            app.log(f"{tag}    | {line}")
    app.log(f"{tag}  goal: {goal}")
    if report_mode and platform == "android" and signin:
        # Forms that ask for the address in parts: one run left the port the form offered, one typed http:// into the host name
        # (tremotesf-53, tremotesf-292, 2026-12-31).
        for host, port in dict.fromkeys(re.findall(r"http://([\w.-]+):(\d+)", signin)):
            signin += f" (In a form with parts: host {host}, port {port}, http without TLS.)"
    if (report_mode or pilot_mode) and signin:
        app.log(f"{tag}  sign-in given (config): {signin}")
    if guide is not None:
        for line in memory_log_lines(tag, app.memory_level, given):
            app.log(line)
    run = RunRecord(
        journey_id=journey.id, platform=platform, goal=goal,
        params={key: variables[key] for key in (*app.service.variables, *journey.params)},
        policy=policy.name, started_at=_now(), run_tag=run_tag,
    )
    if evidence is not None:
        evidence.write_text("goal.txt", goal + "\n")
        if signin:
            evidence.write_text("signin.txt", signin + "\n")
        if guide is not None or platform == "android":
            evidence.write_text("memory-given.txt", ("\n".join(given) or "(nothing: memory level 'none')") + "\n")
            evidence.write_text("memory-level.txt", app.memory_level + "\n")  # read by the step report
            evidence.write_text("memory-progress.txt", app.progress + "\n")
    started = datetime.now(UTC)
    own: set[str] = set()  # ids this run created; only these (or names with its tag) may be deleted
    phone: PhoneSetup | None = None
    try:
        app.server.restore()
        run.versions["server"] = app.server.version()
        app.run_fixtures(journey, variables, run_tag, "prepare", f"{tag}  ", own)
        run.state_before = _capture(app, journey, variables, run_tag)
        if evidence is not None:
            evidence.write_json("state_before.json", run.state_before)
        if start and diff_states(start, run.state_before):
            # The first try had shared the file already when its phone failed. The second one showed the bug and counted
            # for nothing, as it had not begun with the website's data (nextcloud-16039, APK alone, 2026-12-30).
            raise EnvError(DATA_CHANGED)
        if platform == "android":
            phone = app.phone_setup(variables)
            if phone is not None:
                phone.start()
        if platform == "android" and app.service.android.sign_in_per_journey and not journey.blank:
            app.log(f"{tag}  signing the app in again, now that this journey's test data exists on the server")
            # A replay (fixed steps from make_policy) signs in again too: otherwise the app still holds the earlier
            # run's data, which cleanup has removed (MoneyBuster, 2026-12-07: "Project sync failed ... 403"). The
            # sign-in is not part of the replayed journey, so without fixed sign-in steps the LLM does it.
            try:
                setup(app, "android", sign_in_kind(app.sign_in_policy, policy_kind, replay=make_policy is not None))
            except EnvError as exc:
                raise EnvError(f"{SIGN_IN_FAILED}: {exc}") from exc
        start_path = (app.service.web.start_path if platform == "web" else "/") if report_mode else render(journey.start_path, variables, f"journey '{journey.id}' start_path")
        watch = _data_watch(app, journey, variables, run_tag,
                            None if (website_route and app.progress == "actions") or pilot_mode else reference, run)
        memory = None
        agent_progress = None
        replan = None
        part_values = None
        if (guide is not None and guide.parts and watch is not None and platform == "android" and app.share_paths
                and app.memory_level not in EXACT_LEVELS):
            # Not shown to the agent: only what the paths of a run need (which part its own steps have reached).
            agent_progress = ActionProgress(guide.progress_spec(variables))
            part_values = (lambda part: guide.part_values(variables, part))
        if (guide is not None and guide.parts and watch is not None and app.memory_level in EXACT_LEVELS
                and not website_route):
            # The exact memory shows which of its parts are done and which comes now: from the agent's own steps
            # (the default: the website's memory is then all the agent is told) or from the stored data (progress
            # "server": feedback from the oracle, kept to measure its effect).
            if app.progress == "actions":
                agent_progress = ActionProgress(guide.progress_spec(variables))
                part_now = lambda: agent_progress.done  # noqa: E731
            else:
                part_now = lambda: watch.done  # noqa: E731
            memory = (lambda: guide.prompt_lines(app.memory_level, variables, done=part_now(), goal=memory_goal,
                                                 whole=report_mode))
            if not report_mode:
                replan = (lambda: guide.replan_text(variables, part_now()))
            part_values = (lambda part: guide.part_values(variables, part))
        marks = None
        report_route = None
        if website_route and (hints or hint_sheet) and platform == "android":
            report_route = ReportGuide(hints, report_forms, selections=report_selections, report=goal,
                                       operations=report_operations, sheet=hint_sheet, signin=signin)
        # Both APK runs of a report are watched for the reported bug with the same rules, and end where it shows.
        signature = load_live(app.root, app.service.name) if report_mode and platform == "android" else None
        bug_watch = BugWatch(signature, run.state_before) if signature is not None and watch is not None else None
        if bug_watch is not None:
            app.log(f"{tag}  the run ends when the stored data shows the reported bug: {signature.note or 'see signature.json'}")
        if (guide is not None and guide.parts and watch is not None and app.memory_level in EXACT_LEVELS
                and not website_route):
            # The NOW part's labels, marked on the elements of the screen that seem to match them.
            marks = (lambda observation: guide.marks(observation, variables, part_now(), goal=memory_goal))
        trail = None
        known_at_start = 0  # parts that had a recorded way when the run began (a run that only records: none)
        if platform == "android" and guide is not None and guide.parts and watch is not None:
            plan = paths_plan(app.memory_level, app.fixed_apk, app.share_paths, memory is not None,
                              app.results.memory_dir.parent / "trails")
            if plan is not None:
                trails, note = open_trails(plan.file, seed=plan.seed)
                trail = TrailSession(trails, [part_key(i, part.intent) for i, part in enumerate(guide.parts)],
                                     autopilot=app.trail_autopilot, mode=plan.mode, record_only=plan.record_only)
                if plan.record_only:
                    note = note or f"this run records the way it takes ({plan.file.name}) for the runs that replay paths"
                if note:
                    app.log(f"{tag}  {note}")
                if not trail.record_only:
                    known = sum(1 for index in range(len(guide.parts)) if trail.way(index))
                    known_at_start = known
                    app.log(f"{tag}  trails of earlier runs: {known} of {len(guide.parts)} parts have a known way"
                            + ("" if app.trail_autopilot else " (autopilot off: they are only shown as notes)"))
        run.versions["memory_progress"] = app.progress if memory is not None else "-"
        # The run's own memory: an app run at a level that has it (the website's runs are the reference: none).
        # Not in report mode: only the APK with memory had it (level full), so it was a second difference between
        # the two APK runs besides the website's memory (2026-12-10).
        run_memory = (platform == "android" and app.memory_level in RUN_MEMORY_LEVELS and not website_route
                      and not pilot_mode)
        milestone_watch = (MilestoneWatch(pilot_task, run.state_before, usage=getattr(policy, "usage", None),
                                          variables=variables)
                           if pilot_task is not None and watch is not None and not v2 else None)
        if v2:
            budget_policy = os.getenv("PARITY_TASK_BUDGET", "capped")
            if budget_policy not in ("capped", "open_ended"):
                raise ConfigError("Unknown v2 task budget policy")
            milestone_watch = JourneyWatch(pilot_task, run.state_before, variables, plan,
                                           os.getenv("PARITY_VARIANT", "adaptive"), budget_policy)
            run.versions.update(protocol="v2", pilot_budget_policy=budget_policy, pilot_trial=os.getenv("PARITY_TRIAL"),
                                pilot_identity=os.getenv("PARITY_IDENTITY"), pilot_model=settings.model,
                                pilot_available=str(bool(plan)), pilot_variant=milestone_watch.variant,
                                pilot_plan_sha=pilot_guide, pilot_fixture=fixture_digest(run.state_before, milestone_watch.ids))
        if pilot_task is not None:
            if watch is None:
                raise ConfigError(f"journey '{journey.id}' reads no probes: the pilot's checks have nothing to read")
            run.versions.update(pilot_condition=pilot_condition, pilot_guide_sha=pilot_sha(pilot_guide),
                                pilot_guide_from=pilot_guide_from, pilot_task_sha=pilot_task.sha)
        record_dir = evidence.folder if app.record and evidence is not None else None
        driver = app.make_driver(platform, start_path, record_dir=record_dir, signed_out=journey.blank)
        try:
            if journey.blank and isinstance(driver, AndroidDriver) and not (phone is not None and phone.fills_the_app):
                driver.clear_app_data()  # the app as freshly installed: signed out, nothing cached
            if (v2 or website_route) and isinstance(driver, AndroidDriver):
                driver.isolate(setup=True, combined=website_route)
                run.versions["apk_isolation"] = "1"
            run.started_at = _now()  # the clock starts as the site or app is opened: what was set up before is not counted
            driver.open()
            if (v2 or website_route) and isinstance(driver, AndroidDriver):
                run.versions["device_agent"] = "1" if driver.use_agent() else "0"
                if driver.agent_note:
                    app.log(f"{tag}  phone helper not in use, adb commands instead: {driver.agent_note}")
            run.versions.update(driver.versions())
            run.versions["code"] = code_fingerprint()
            run.versions["task"] = "pilot" if pilot_mode else "report" if report_mode else "goal"
            if long_goal:
                run.versions["batch_goal"] = hashlib.sha256(journey.goal.encode("utf-8")).hexdigest()
            loop_stats: dict[str, int] = {}
            known = None
            if website_route and platform == "android" and app.memory_level == "full" and (
                    ways_file := os.environ.get("PARITY_KNOWN_WAYS", "").strip()):
                # A run with experience: what earlier runs WITH memory did in this app (ways.py). Off unless asked for.
                known_steps, known_note, whole = choose_way(load_ways(Path(ways_file)), app_id(run.versions), goal, signin)
                known = KnownWay(known_steps, run_tag, app.redact, whole)
                run.versions["known_way"] = known_note
                app.log(f"{tag}  known way: {known_note}")
            if tool:
                def tool_started(spent: dict[str, Any]) -> None:
                    run.started_at = _now()  # the sign-in before it is the test's work, not the tool's
                    run.versions.update(tool=tool, tool_phase=tool_phase, sign_in_status=str(spent["status"]),
                                        sign_in_steps=str(spent["steps"]), sign_in_s=str(spent["seconds"]),
                                        sign_in_tokens=str(spent["tokens"]))
                    if spent.get("bug_shown"):
                        run.versions["bug_shown_before_tool"] = "1"
            result = run_other_tool(
                app=app, tool=tool, phase=tool_phase, policy=policy, driver=driver, report=goal, signin=signin,
                folder=evidence.folder, recorder=evidence, log=lambda message: app.log(f"{tag}  {message}"),
                fill=app.secret_values(started).fill, watch=watch, bug_watch=bug_watch, started=tool_started,
                failed=SIGN_IN_FAILED,
            ) if tool else run_steps(
                driver=driver, policy=policy, goal=goal, hints=hints, limits=app.service.limits,
                log=lambda message: app.log(f"{tag}  {message}"), recorder=evidence,
                fill=app.secret_values(started).fill,
                signin=signin,
                hide=app.redact, watch=watch, memory=memory, report_route=report_route,
                run_memory=run_memory, marks=marks,
                trail=trail, part_values=part_values, replan=replan, stats=loop_stats, agent_progress=agent_progress,
                run_tag=run_tag, free_values=report_mode or pilot_mode, bug_watch=bug_watch,
                milestone_watch=milestone_watch, known=known,
            )
            steps_s = str(round((datetime.now(UTC) - datetime.fromisoformat(run.started_at)).total_seconds(), 2))
            if known is not None:
                run.versions["known_steps"] = str(loop_stats.get("known_steps", 0))
                run.versions["known_surprises"] = str(loop_stats.get("known_surprises", 0))
                run.versions["known_end"] = known.over or "still in use"
            if result.bug_step is not None:
                run.versions["bug_shown_by"] = result.steps[-1].source
                run.versions["bug_shown_at"] = str(result.bug_step)
                run.versions["bug_shown_s"] = str(round(
                    (datetime.now(UTC) - datetime.fromisoformat(run.started_at)).total_seconds()
                    - (bug_watch.held_s if bug_watch is not None else 0), 2))
            if report_route is not None:
                run.versions["guide_decisions"] = str(loop_stats.get("guided", 0) + loop_stats.get("local_used", 0))
                for key in ("guided", "hints_available", "local_available", "local_used", "local_matched"):
                    run.versions["report_" + key] = str(loop_stats.get(key, 0))
                run.versions["guide_chars"] = str(loop_stats.get("guide_chars", 0))
                # What was shown is not what was used: the agent names the hint each step works on.
                run.versions["report_hinted_steps"] = str(loop_stats.get("hinted", 0))
                run.versions["report_hints_used"] = ",".join(map(str, sorted({s.hint for s in result.steps if s.hint})))
            by_memory = sum(1 for step in result.steps if step.source in ("memory", "known_way"))
            by_website = sum(1 for step in result.steps if step.source == "website_memory")
            app.log(f"{tag}  steps: {len(result.steps)}; chosen by the LLM {len(result.steps) - by_memory - by_website}, "
                    f"by website memory {by_website}, by the memory of earlier runs {by_memory}; app restarts to leave a loop {loop_stats.get('restarts', 0)}"
                    + (f"; trail steps that did not hold {loop_stats['trail_failed']}"
                       if loop_stats.get("trail_failed") else ""))
            run.versions["restarts"] = str(loop_stats.get("restarts", 0))
            if loop_stats.get("other_crashes"):
                run.versions["other_crashes"] = str(loop_stats["other_crashes"])  # crashes the report is not about
            if trail is not None:
                # What the run started with and what it taught: the analysis of an experiment tells a warm run from a
                # cold one and counts the cost of the runs that taught a way beside the runs that replayed one.
                run.versions["paths_known"] = str(known_at_start)
                run.versions["paths_total"] = str(len(guide.parts))
                run.versions["paths_learned"] = str(trail.learned)
            run.versions["memory_steps"] = str(by_memory)
            run.status, run.message, run.steps, run.crash = result.status, result.message, result.steps, result.crash
            if run.status != CRASHED:
                crash = driver.crash_report()
                if crash:
                    run.status, run.message, run.crash = CRASHED, "the app under test crashed", crash
        finally:
            _save_app_log(driver, evidence)
            driver.close()
            if (v2 or website_route) and isinstance(driver, AndroidDriver):
                run.versions.update(combined_reads=str(driver.combined_reads),
                                    snapshot_fallbacks=str(driver.snapshot_fallbacks),
                                    scrolled_to=str(driver.brought), words_read=str(driver._words.pictures))
            if (v2 or website_route) and isinstance(driver, AndroidDriver) and driver.agent_note:
                run.versions["device_agent"] = driver.agent_note
            if v2:
                run.versions["idle_snapshots"] = str(getattr(driver, "idle_snapshots", 0))
                run.versions["tooltip_reads"] = str(getattr(driver, "tooltip_reads", 0))
            not_idle = getattr(driver, "not_idle_reads", 0)
            if not_idle:
                app.log(f"{tag}  {not_idle} screen reading(s) did not wait for an idle screen: the app kept changing "
                        "that screen (uiautomator: 'could not get idle state'), so it was read as it was")
            if record_dir is not None:
                for problem in getattr(driver, "recording_problems", []):
                    app.log(f"{tag}  recording: {problem}")
                for video in getattr(driver, "recordings", []):
                    app.log(f"{tag}  recording: {video}")
        limit_s = app.service.limits.bug_wait_s
        if (bug_watch is not None and limit_s > 0 and run.status != CRASHED and run.steps
                and "bug_shown_at" not in run.versions and gate_step(bug_watch.signature, run.steps) is not None):
            # The rule's steps are done but the server may not have the data yet (a sync adapter uploads it later):
            # read it again for a while, the same for both APK runs.
            app.log(f"{tag}  the reported steps are done: reading the stored data for up to {limit_s} s more, for "
                    "the bug to show (the app's data reaches the server later)")
            waited = _wait_for_bug(app, journey, variables, run_tag, bug_watch, run.steps, limit_s)
            # The log again, now with the upload in it: an event that never reached the server could not be explained,
            # because the log ended with the last step (etar-2197, 2026-12-22).
            _save_app_log(driver, evidence)
            if waited is None:
                app.log(f"{tag}  the stored data did not show the reported bug in {limit_s} s")
            else:
                run.versions["bug_shown_at"] = str(run.steps[-1].index)
                # The wait for the upload is the tool's, not the agent's: it was half of the time of etar-2019's runs and
                # differed by a minute between two of them (2026-12-23).
                run.versions["bug_shown_s"] = steps_s
                run.versions["bug_upload_s"] = str(waited)
                app.log(f"{tag}  the stored data showed the reported bug {waited} s after the last step "
                        f"(counted at step {run.steps[-1].index})")
        run.state_after = _settled_state(app, journey, variables, run_tag)
        if evidence is not None:
            evidence.write_json("state_after.json", run.state_after)
        if milestone_watch is not None:
            marks = (milestone_watch.to_dict(run.state_after, run.status, bool(run.crash)) if v2
                     else milestone_watch.to_dict(run.state_after))
            marks["condition"] = pilot_condition
            if evidence is not None:
                evidence.write_json("milestones.json", marks)
            app.log(f"{tag}  pilot check: milestones reached {[m['id'] for m in marks['reached'] if not m['setup']]} "
                    f"of {marks['milestones']}; success on the final data: {marks['success_on_final_state']}; "
                    f"verified completion: {marks['verified']}")
    except AppCrashed as exc:
        run.status, run.message, run.steps, run.crash = CRASHED, str(exc), exc.steps, exc.crash
        app.log(f"{tag}  the app under test crashed after step {len(exc.steps)}")
    except EnvError as exc:
        run.status, run.message = ENV_ERROR, str(exc)
        app.log(f"{tag}  environment problem: {exc}")
    finally:
        try:
            app.run_fixtures(journey, variables, run_tag, "cleanup", f"{tag}  ", own)
        except EnvError as exc:
            warning = f"cleanup failed, remove these by hand: {exc}"
            run.warnings.append(warning)
            app.log(f"{tag}  WARNING  {warning}")
    run.usage = policy.usage()
    if website_route and app.muse_chat.report_sessions is not None:
        if app.muse_chat.report_session:
            run.versions["report_session"] = app.muse_chat.report_session
        elif run.status in (COMPLETED, POLICY_ERROR) or run.usage.get("calls"):
            # What the model's call said is the cause; without it two failed runs could not be explained (2026-12-22).
            cause = f" ({run.message})" if run.status == POLICY_ERROR and run.message else ""
            run.status = ENV_ERROR
            run.message = f"{REPORT_MUSE_ISOLATION_FAILED}: no verified chat for this stage{cause}"
    if pilot_mode and app.muse_chat.url:
        run.versions["pilot_chat_sha"] = pilot_sha(app.muse_chat.url)
        if v2:
            run.versions["pilot_session"] = digest(app.muse_chat.url)
    run.finished_at = _now()
    if phone is not None:
        phone.stop()
    _account_llm(app, run, policy_kind, tag, policy)
    app.log(f"{tag}  journey ended: {run.status}" + (f" ({run.message})" if run.message else ""))
    return run


# ----- learn -----


def _agreed_reference(attempts: list[RunRecord]) -> RunRecord:
    """The reference from one or more website runs of the same journey.

    A reference is only trustworthy if the website itself gives the same stored data every
    time. If any run failed, that run is returned. If the runs disagree, the first is returned
    marked unstable, with the disagreement. Otherwise the run with the fewest steps is the
    reference (the shortest path makes the cleanest guide), marked with how many runs agreed.
    """
    if attempts[-1].status != COMPLETED:
        return attempts[-1]
    first = attempts[0]
    for other in attempts[1:]:
        differences = (diff_states(first.state_before, other.state_before)
                       + diff_states(first.state_after, other.state_after))
        if differences:
            first.status = UNSTABLE
            first.message = (f"{len(attempts)} website runs stored different data, so none can serve as the "
                             "reference: " + "; ".join(d.describe() for d in differences[:4]))
            return first
    best = min(attempts, key=lambda run: len(run.steps))
    best.confirmed_runs = len(attempts)
    return best


def usable_guide(run: RunRecord | None) -> bool:
    if run is None:
        return False
    if task_mode() == "report":
        # A website run that got stuck, or saved where the probes do not read, still found something out.
        return usable_report(run) or report_hints.has_sheet(run)
    if task_mode() == "goal" and os.getenv("PARITY_LONG_GOAL") == "1":
        return usable_report(run, task="goal")
    return run.status == COMPLETED


def _prepare_report_hints(app: App, run: RunRecord, tag: str, evidence: Evidence | None) -> None:
    """The hint sheet for the app, written once from this website run in a chat of its own. Part of the memory's cost."""
    sessions = app.muse_chat.report_sessions
    client = build_client(app.llm_settings(), os.environ,
                          MuseChat(require_fresh=sessions is not None, report_sessions=sessions))
    audit = report_hints.prepare(client, run, evidence.folder if evidence is not None else None)
    run.versions["report_hints_state"] = audit["reason"]
    run.versions["report_hints_seconds"] = str(audit["seconds"])
    run.versions["report_hints_tokens"] = str(sum(int(audit["usage"].get(k, 0) or 0)
                                                  for k in ("input_tokens", "output_tokens")))
    if evidence is not None:
        evidence.write_json("report-hints.json", audit)
    app.log(f"{tag}  hint sheet for the app: {len(audit['hints'])} lines, {audit['dropped']} dropped ({audit['reason']}, "
            f"{audit['seconds']} s)")


def learn(
    app: App, journeys: tuple[Journey, ...], policy_kind: str, phase: str = "learn", confirm: int = 1
) -> list[RunRecord]:
    """Run every journey on the web and store the result as the reference.

    With confirm > 1, each journey runs that many times on the website, and the result is
    accepted as the reference only if every run stored the same data.
    """
    if confirm < 1:
        raise ConfigError("confirm must be at least 1")
    app.preflight(policy_kind)
    app.log(f"== {phase}: {len(journeys)} journeys on the web; each result becomes the reference (memory) ==")
    runs: list[RunRecord] = []
    try:
        for journey in journeys:
            tag = f"[web] {journey.id}"
            attempts: list[RunRecord] = []
            evidence = None
            for number in range(1, confirm + 1):
                if journey.fresh_login:
                    app.log(f"{tag}  this journey ends the website login: signing in again before run {number}")
                    setup(app, "web", app.sign_in_policy or policy_kind)
                evidence = app.new_evidence(phase, journey.id)
                attempt = run_journey(app, journey, "web", policy_kind, None, evidence=evidence)
                if attempt.status == COMPLETED and task_mode() == "report":
                    # No goal, so no expected values (the journey's expect holds the goal's): the website's run is
                    # usable when it stored something the probes read. Otherwise the app has nothing to be compared
                    # with and the memory has no parts.
                    if not website_change(attempt.state_before, attempt.state_after):
                        attempt.expect_failures = [
                            "the website run stored nothing that the journey's probes read (the task was not done, or "
                            "what it made does not hold the run's code)"]
                elif attempt.status == COMPLETED:
                    # The stored state has the run's tag replaced by "{run_tag}", so the expected
                    # values are rendered with that marker in place of a tag.
                    attempt.expect_failures = check_expectations(
                        journey.expect, attempt.state_after, app.variables(journey.params, run_tag=TAG_MARK),
                        journey.id,
                    )
                    if attempt.expect_failures:
                        attempt.status = EXPECT_FAILED
                        attempt.message = "; ".join(attempt.expect_failures)
                if evidence is not None:
                    evidence.write_json("record.json", attempt.to_dict())
                attempts.append(attempt)
                if attempt.status != COMPLETED:
                    break
                if confirm > 1:
                    app.log(f"{tag}  website run {number} of {confirm} completed")
            run = _agreed_reference(attempts)
            if task_mode() == "report" and policy_kind == "llm":
                _prepare_report_hints(app, run, tag, evidence)
            guide = derive_guide(run) if usable_guide(run) else None
            if app.run is not None:
                MemoryStore(app.run.path / "memory").save_reference(run, guide)
            path = app.memory.save_reference(run, guide)
            if run.status == COMPLETED and guide is not None and not run.expect_failures:
                agreed = (f"; {run.confirmed_runs} website runs stored the same data" if run.confirmed_runs > 1
                          else "; one website run, not confirmed by a second")
                app.log(f"{tag}  RESULT  REFERENCE LEARNED  ({len(run.steps)} steps{agreed})")
                app.log(f"{tag}    guide for the app: {guide.summary()}  (read it in {path.with_suffix('.txt')})")
            elif guide is not None:
                app.log(f"{tag}  RESULT  PARTIAL GUIDE  ({run.status}, {len(run.steps)} steps)")
            else:
                app.log(f"{tag}  RESULT  REFERENCE NOT USABLE  ({run.status})")
                reason = "; ".join(run.expect_failures) or (
                    "no verified, transferable website steps" if run.status == COMPLETED else run.message)
                app.log(f"{tag}    why: {reason or 'no reason given'}")
            app.log(f"{tag}    memory: {path}")
            if evidence is not None:
                app.log(f"{tag}    evidence: {evidence.folder}")
            runs.append(run)
    finally:
        app.server.stop()
    learned = sum(usable_guide(run) for run in runs)
    log_llm_total(app, f"[{phase}]", runs)
    if app.run is not None:
        app.run.record_phase(phase, {"journeys": len(runs), "learned": learned,
                                     "failed": {run.journey_id: run.status for run in runs if run.status != COMPLETED}})
    return runs


# ----- test -----


def _difference_keys(verdict: Verdict) -> set[tuple[str, str, str, str]]:
    return {(d.label, d.path, json.dumps(d.reference, sort_keys=True), json.dumps(d.target, sort_keys=True))
            for d in verdict.differences}


def confirm_by_replay(
    app: App, journey: Journey, target: str, reference: RunRecord, run: RunRecord, verdict: Verdict, phase: str
) -> None:
    """Repeat the target run's own steps without the LLM and note whether the same difference appears.

    Sets verdict.reproduced: True (the same differing data was stored again, so the difference
    does not depend on the LLM), False (other data was stored), or None (the replay could not
    be carried out, for example because a screen had changed).
    """
    tag = f"[{target}] {journey.id}"
    if int(run.versions.get("restarts", 0) or 0) > 0:
        # The test restarted the app to leave a loop: a replay of the steps cannot do that, and the screens it meets
        # differ from the run's (2026-12-09: a replay stopped at the step after the restart).
        verdict.reproduced = None
        verdict.notes.append("replay without the LLM was not tried: the run restarted the app to leave a loop, and a "
                             "replay of its steps cannot repeat that")
        app.log(f"{tag}  REPLAY  not tried: the run restarted the app")
        return
    app.log(f"{tag}  REPLAY  repeating this run's own steps without the LLM, to see whether the difference "
            "appears again")
    script = replay_script(run)
    evidence = app.new_evidence(phase, f"{journey.id}-replay")
    again = run_journey(app, journey, target, "scripted", None, evidence=evidence,
                        make_policy=lambda variables: ScriptedPolicy(fill_script(script, variables)),
                        reference=reference)
    if evidence is not None:
        evidence.write_json("record.json", again.to_dict())
    second = compare(journey.id, reference, again)
    # A replay that did not carry out its steps proves nothing, even if it left the same difference behind
    # (an aborted replay writes nothing, so a missing record stays missing).
    if second.kind in (TARGET_ERROR, ENV_MISMATCH, TARGET_CRASHED) or again.status == POLICY_ERROR:
        verdict.reproduced = None
        note = f"replay without the LLM could not be carried out ({again.status}: {again.message})"
    elif _difference_keys(second) == _difference_keys(verdict):
        verdict.reproduced = True
        note = ("replay without the LLM stored the same differing data again: the difference is reproducible "
                "from these steps and does not depend on the LLM")
    else:
        verdict.reproduced = False
        note = (f"replay without the LLM stored other data ({second.kind}: {second.summary}); the difference "
                "was not reproduced, so it may come from the agent's behaviour or from timing")
    verdict.notes.append(note)


def test(
    app: App, journeys: tuple[Journey, ...], target: str, policy_kind: str, phase: str | None = None,
    replay: bool = False, baseline: bool = False,
) -> list[JourneyResult]:
    """Run every journey on the target and compare it with its stored reference.

    With replay, a run that finished but stored different data is repeated once from its own
    recorded steps, without the LLM, to see whether the difference is reproducible.
    """
    phase = phase or f"test-{target}"
    app.preflight(policy_kind)
    if target == "android":
        if not all(journey.blank for journey in journeys) and not app.service.android.sign_in_per_journey:
            app.check_android_setup()
        app.prepare_device()
    app.log(f"== {phase}: {len(journeys)} journeys on {target}, compared with the web references in memory ==")
    app.log(f"Memory given to the agent: level '{app.memory_level}' "
            "(none; local = the run's own memory only; raw = website steps as recorded; plan = the website's memory "
            "only; full = the website's memory and the run's own memory; oracle = full + the stored result, which "
            "is not a fair setting)")
    results: list[JourneyResult] = []
    try:
        for journey in journeys:
            reference = None if baseline else app.memory.load_reference(journey.id)
            guide: Guide | None = None
            if reference is not None:
                guide = app.memory.load_guide(journey.id) or derive_guide(reference)
            run: RunRecord | None = None
            evidence = app.new_evidence(phase, journey.id)
            if evidence is not None and reference is not None:
                evidence.write_json("reference.json", reference.to_dict())
            if baseline or usable_guide(reference):
                run = run_journey(app, journey, target, policy_kind, guide, evidence=evidence, reference=reference)
                if (target == "android" and run.status == ENV_ERROR
                        and not run.message.startswith((SIGN_IN_FAILED, REPORT_MUSE_ISOLATION_FAILED))
                        and os.getenv("PARITY_PILOT_PROTOCOL") != "v2"):
                    # An emulator can exit without a word. Bring the device back and try once more.
                    app.log(f"[{target}] {journey.id}  the device failed; restarting it and trying once more")
                    try:
                        app.prepare_device(force=True)
                    except EnvError as exc:
                        app.log(f"[{target}] {journey.id}  the device could not be restarted: {exc}")
                    else:
                        if evidence is not None:
                            evidence.write_json("record.json", run.to_dict())
                        evidence = app.new_evidence(phase, journey.id)
                        if evidence is not None and reference is not None:
                            evidence.write_json("reference.json", reference.to_dict())
                        run = run_journey(app, journey, target, policy_kind, guide, evidence=evidence,
                                          reference=reference, start=run.state_before)
            else:
                app.log(f"[{target}] {journey.id}  skipped: no usable reference in memory (run learn first)")
            verdict = compare(journey.id, reference, run)
            if baseline:
                verdict.summary = ("journey pilot attempt: scored by the pilot's own check (milestones.json)"
                                   if task_mode() == "pilot" else "APK-only evidence recorded before the website run")
            if replay and verdict.kind == STATE_MISMATCH and run is not None and reference is not None:
                confirm_by_replay(app, journey, target, reference, run, verdict, phase)
            if evidence is not None:
                if run is not None:
                    evidence.write_json("record.json", run.to_dict())
                evidence.write_json("verdict.json", verdict.to_dict())
            app.log_verdict(journey.id, target, verdict, evidence)
            results.append(JourneyResult(journey, reference, run, verdict))
    finally:
        app.server.stop()
    log_llm_total(app, f"[{phase}]", [result.target for result in results if result.target is not None])
    if app.run is not None:
        kinds = [result.verdict.kind for result in results]
        app.run.record_phase(phase, {
            "target": target, "journeys": len(results), "memory": app.memory_level,
            "verdicts": {result.journey.id: result.verdict.kind for result in results},
            "match": kinds.count(PARITY_OK), "candidate_bugs": sum(kind in CANDIDATE_BUGS for kind in kinds),
        })
    return results
