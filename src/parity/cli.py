"""Command line. Run `./run.sh --help` for the list of commands."""

from __future__ import annotations

import argparse
import importlib
import os
import re
import shutil
import sys
import tomllib
from pathlib import Path
from typing import Any

from . import __version__
from .compare import PARITY_OK
from .config import load_config
from .dotenv import load_env_file
from .evaluation import Row, row_from, summarize, write_csv
from .drivers.android_device import expand_path, list_avds
from .errors import ConfigError, EnvError, ParityError
from .guide import MEMORY_LEVELS, PROGRESS_SOURCES, resolve_memory_level, resolve_progress
from .mailbox import MailboxSettings
from .memory import MemoryStore
from .models import COMPLETED
from .orchestrator import (
    MANUAL,
    POLICY_KINDS,
    SETUP_POLICY_KINDS,
    App,
    JourneyResult,
    app_signed_in,
    bootstrap,
    check_access,
    describe_plan,
    learn,
    setup,
    test,
    usable_guide,
    web_session_works,
)
from .report import counts, write_report
from .runs import follow
from .sites import Site, find_site, host_of, list_sites

EXIT_OK = 0
EXIT_DIFFERENCES = 1  # candidate bugs were found
EXIT_INCONCLUSIVE = 2  # a run could not be judged
EXIT_ERROR = 3  # configuration or environment problem


def _log(message: str) -> None:
    print(message, flush=True)


def _project_root() -> Path:
    return Path(os.environ.get("PARITY_ROOT", Path.cwd())).resolve()


def servers_env_file(root: Path) -> Path:
    """Where servers.sh keeps the Docker test servers' accounts and API keys: <state>/servers.env."""
    state = os.environ.get("PARITY_STATE", "").strip()
    folder = Path(os.path.expanduser(state)) if state else root / ".parity"
    return (folder if folder.is_absolute() else root / folder) / "servers.env"


def _show_browser(args: argparse.Namespace) -> bool:
    """--show-browser, or PARITY_SHOW_BROWSER=on in .env (or the shell)."""
    if getattr(args, "show_browser", False):
        return True
    return os.environ.get("PARITY_SHOW_BROWSER", "").strip().lower() in ("1", "on", "true", "yes")


def _record(args: argparse.Namespace) -> bool:
    """--record, or PARITY_RECORD=on in .env (or the shell): a video of every journey."""
    if getattr(args, "record", False):
        return True
    return os.environ.get("PARITY_RECORD", "").strip().lower() in ("1", "on", "true", "yes")


def _load(args: argparse.Namespace, scripts: str | None = None) -> App:
    root = _project_root()
    # --config, else PARITY_CONFIG in .env, else the Gitea config.
    config_dir = Path(args.config or os.environ.get("PARITY_CONFIG", "").strip() or "config/gitea")
    if not config_dir.is_absolute():
        config_dir = root / config_dir
    scripts_file = scripts if scripts is not None else getattr(args, "scripts", None)
    config = load_config(config_dir, scripts_file)
    return App(root, config, _log, show_browser=_show_browser(args),
               screenshots=not getattr(args, "no_screenshots", False),
               memory_level=resolve_memory_level(getattr(args, "memory", None), os.environ),
               progress=resolve_progress(getattr(args, "progress", None), os.environ),
               record=_record(args))


def _with_run(app: App, args: argparse.Namespace, policy_kind: str | None, body: Any) -> int:
    """Run `body` inside a new numbered run folder; `body` returns (exit code, outcome line)."""
    app.start_run(getattr(args, "argv", []), policy_kind)
    try:
        code, outcome = body()
    except KeyboardInterrupt:
        app.finish_run("interrupted")
        raise
    except ParityError as exc:
        app.log(f"ERROR: {exc}")
        app.finish_run(f"error: {exc}")
        raise
    app.finish_run(outcome)
    return code


def _scripts_for(args: argparse.Namespace) -> str | None:
    """Scripted runs need a scripts file; default to scripts.toml."""
    if getattr(args, "policy", "llm") == "scripted":
        return args.scripts or "scripts.toml"
    return None


def _outcome(phase: str, results: list[JourneyResult]) -> str:
    total = counts(results)
    return (f"{phase}: {total['parity_ok']} match, {total['candidate_bugs']} candidate bugs, "
            f"{total['inconclusive']} inconclusive")


def _print_results(app: App, target: str, results: list[JourneyResult], phase: str) -> int:
    """The summary table in the log, and report.md + report.json in the phase folder."""
    folder = app.run.phase_dir(phase) if app.run is not None else app.results.root / "reports"
    write_report(folder, app.service.name, target, results)
    total = counts(results)
    app.log("")
    app.log(f"== {phase}: summary ==")
    app.log(f"{'Journey':<22} {'Verdict':<20} Reason")
    for result in results:
        app.log(f"{result.journey.id:<22} {result.verdict.kind:<20} {result.verdict.summary}")
        for difference in result.verdict.differences:
            app.log(f"{'':<22} {'':<20}   {difference.describe()}")
    app.log("")
    app.log(f"{total['journeys']} journeys: {total['parity_ok']} match, "
            f"{total['candidate_bugs']} candidate bugs, {total['inconclusive']} inconclusive")
    app.log(f"Report: {folder / 'report.md'}")
    if total["inconclusive"]:
        return EXIT_INCONCLUSIVE
    if total["candidate_bugs"]:
        return EXIT_DIFFERENCES
    return EXIT_OK


# ----- commands -----


def cmd_bootstrap(args: argparse.Namespace) -> int:
    bootstrap(_load(args))
    return EXIT_OK


def cmd_setup(args: argparse.Namespace) -> int:
    app = _load(args, _scripts_for(args))

    def body() -> tuple[int, str]:
        setup(app, args.platform, args.policy)
        return EXIT_OK, f"setup-{args.platform}: signed in and saved"

    return _with_run(app, args, args.policy, body)


def cmd_learn(args: argparse.Namespace) -> int:
    app = _load(args, _scripts_for(args))

    def body() -> tuple[int, str]:
        runs = learn(app, app.config.select(args.journey), args.policy, confirm=args.confirm)
        failed = [run for run in runs if run.status != COMPLETED]
        app.log("")
        app.log(f"{len(runs) - len(failed)} of {len(runs)} references learned.")
        for run in failed:
            app.log(f"  {run.journey_id}: {run.status}: {run.message}")
        return (EXIT_INCONCLUSIVE if failed else EXIT_OK,
                f"learn: {len(runs) - len(failed)} of {len(runs)} references learned")

    return _with_run(app, args, args.policy, body)


def cmd_test(args: argparse.Namespace) -> int:
    app = _load(args, _scripts_for(args))
    phase = f"test-{args.target}"

    def body() -> tuple[int, str]:
        results = test(app, app.config.select(args.journey), args.target, args.policy, phase, replay=args.replay)
        return _print_results(app, args.target, results, phase), _outcome(phase, results)

    return _with_run(app, args, args.policy, body)


# ----- web.sh and app.sh: one website, start to finish -----


def _site(args: argparse.Namespace) -> Site:
    """The site named on the command line; its config folder becomes this run's config."""
    site = find_site(_project_root() / "config", args.site)
    args.config = str(site.folder)
    return site


def _site_scripts(args: argparse.Namespace) -> str | None:
    """Fixed steps are loaded when the journeys or the sign-in use them."""
    if "scripted" in (args.policy, args.sign_in):
        return args.scripts or "scripts.toml"
    return None


def _sign_in_policy(app: App, args: argparse.Namespace) -> str:
    """Who signs in when no saved sign-in works.

    A real website's account is signed in by a person unless --sign-in says otherwise. A test
    server on this PC (Gitea, or one of the Docker servers of servers.sh) has a throwaway test
    account, so the same policy as the journeys signs in.
    """
    if args.sign_in:
        return str(args.sign_in)
    server = app.service.server
    if server.hosted and host_of(server.url) not in ("127.0.0.1", "localhost"):
        return MANUAL
    return str(args.policy)


def _use_sign_in_policy(app: App, args: argparse.Namespace) -> str:
    """_sign_in_policy, also kept on the app: every sign-in of the command uses it, the first one and the
    ones before each journey (a hosted server's app is signed in again once the journey's data exists)."""
    app.sign_in_policy = _sign_in_policy(app, args)
    return app.sign_in_policy


def _log_plan(app: App, target: str, journeys: tuple[Any, ...], policy_kind: str) -> None:
    lines = describe_plan(app, target, journeys, policy_kind)
    for line in lines:
        app.log(line)
    if app.run is not None:
        (app.run.path / "plan.txt").write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    app.log("")


def cmd_evaluate(args: argparse.Namespace) -> int:
    """Repeat the app test at several memory levels; one table row per journey run (evaluation.csv)."""
    site = _site(args)
    app = _load(args, _scripts_for(args))
    journeys = app.config.select(args.journey)
    levels = [level.strip() for level in args.memory_levels.split(",") if level.strip()]
    if not levels or any(level not in MEMORY_LEVELS for level in levels):
        raise ConfigError(f"--memory-levels takes a comma-separated list of: {', '.join(MEMORY_LEVELS)}")
    if args.repeat < 1:
        raise ConfigError("--repeat must be at least 1")

    def body() -> tuple[int, str]:
        _log_plan(app, "android", journeys, args.policy)
        assert app.run is not None
        rows: list[Row] = []
        table = app.run.path / "evaluation.csv"
        for level in levels:
            app.memory_level = level
            for repetition in range(1, args.repeat + 1):
                phase = f"eval-{level}-r{repetition}"
                app.log(f"== evaluation: memory '{level}', repetition {repetition} of {args.repeat} ==")
                results = test(app, journeys, "android", args.policy, phase, replay=args.replay)
                write_report(app.run.phase_dir(phase), app.service.name, "android", results)
                rows += [row_from(site.name, level, repetition, result) for result in results]
                write_csv(table, rows)  # after every repetition, so a stopped run keeps its rows
        summary = summarize(rows)
        (app.run.path / "evaluation.md").write_bytes(("\n".join(summary) + "\n").encode("utf-8"))
        app.log("")
        for line in summary:
            app.log(line)
        app.log(f"Every journey run, one row each: {table}")
        return EXIT_OK, f"evaluation: {len(rows)} journey runs at memory levels {', '.join(levels)}"

    return _with_run(app, args, args.policy, body)


def cmd_check_site(args: argparse.Namespace) -> int:
    """Prove a site's server side works (seed, probes, cleanup) with no LLM, browser or emulator."""
    from .checksite import check_site

    _site(args)
    app = _load(args)
    problems = check_site(app, args.journey, _log)
    return EXIT_OK if problems == 0 else EXIT_INCONCLUSIVE


def cmd_servers(args: argparse.Namespace) -> int:
    """servers.sh: the Docker test servers of the second set of sites."""
    from .dockersites import servers_for

    root = _project_root()
    manager = servers_for(root, servers_env_file(root), _log)
    if args.action == "list":
        manager.list()
        return EXIT_OK
    if not args.site:
        raise ConfigError(f"name a site: ./servers.sh {args.action} <site>   (./servers.sh list shows them)")
    getattr(manager, args.action)(args.site)
    return EXIT_OK


def cmd_apks(args: argparse.Namespace) -> int:
    """List the downloaded APKs, check each is a real APK, and say which dataset apps are missing."""
    folder = expand_path("%LOCALAPPDATA%/parity/apk")
    if not folder.is_dir():
        folder = Path.home() / ".local" / "share" / "parity" / "apk"
    _log(f"APK folder: {folder}")
    files = sorted(folder.glob("*.apk")) if folder.is_dir() else []
    for apk in files:
        try:
            with apk.open("rb") as handle:
                real = handle.read(4) == b"PK"
        except OSError:
            real = False
        _log(f"  [{'ok     ' if real else 'BROKEN '}] {apk.name}  {apk.stat().st_size // 1024} KB")
    present = {apk.name.rsplit("_", 1)[0] for apk in files}
    sites, _ = list_sites(_project_root() / "config")
    for site in sites:
        mark = "ok     " if site.package in present else "missing"
        _log(f"  [{mark}] {site.name}: {site.package}"
             + ("" if site.package in present else "  (see dataset/" + site.name + ".txt)"))
    return EXIT_OK


def cmd_sites(args: argparse.Namespace) -> int:
    sites, problems = list_sites(_project_root() / "config")
    _log("Sites that can be tested. First ./web.sh <site>, then ./app.sh <site>:")
    for site in sites:
        _log(f"  {site.describe()}")
    for problem in problems:
        _log(f"  not usable: {problem}")
    return EXIT_OK


def cmd_web(args: argparse.Namespace) -> int:
    """web.sh: test the website and save everything it learns as memory for the app test."""
    site = _site(args)
    app = _load(args, _site_scripts(args))
    if not args.headless:
        app.show_browser = True
    journeys = app.config.select(args.journey)
    sign_in = _use_sign_in_policy(app, args)

    def body() -> tuple[int, str]:
        _log_plan(app, "web", journeys, args.policy)
        app.log(f"== 1/3 {site.name}: the server ==")
        if app.service.server.hosted:
            check_access(app)
        elif app.server.has_snapshot() and app.secrets_file.is_file():
            app.log("The test server is built (its snapshot exists); every journey starts from that snapshot.")
        else:
            bootstrap(app)
        app.log(f"== 2/3 {site.name}: signed in on the website? ==")
        if all(journey.blank for journey in journeys):
            app.log("[web] every journey starts signed out and signs in as part of its goal: no saved sign-in")
        elif web_session_works(app):
            app.log("[web] signed in: the saved sign-in works")
        else:
            setup(app, "web", sign_in)
        app.log(f"== 3/3 {site.name}: the journeys on the website; each one becomes memory for the app test ==")
        runs = learn(app, journeys, args.policy, confirm=args.confirm)
        learned = [run for run in runs if usable_guide(run)]
        kept = app.run.path / "memory" if app.run is not None else None
        app.log("")
        app.log(f"== web test of {site.name}: {len(learned)} of {len(runs)} journeys learned ==")
        for run in runs:
            if usable_guide(run):
                app.log(f"  {run.journey_id:<15} REFERENCE LEARNED     the app's agent will read "
                        f"{app.memory.path(run.journey_id).with_suffix('.txt')}")
            else:
                reason = "; ".join(run.expect_failures) or (
                    "no transferable website steps" if run.status == COMPLETED else run.message)
                app.log(f"  {run.journey_id:<15} NOT USABLE ({run.status})  {reason}")
        app.log(f"Memory for the app test: {app.results.memory_dir}")
        app.log("  <journey>.txt  what the app's agent will read; <journey>.json  the whole website run")
        if kept is not None:
            app.log(f"  this run's own copy: {kept}")
        if app.run is not None:
            app.log(f"Everything from this run: {app.run.path}")
            app.log("  log.txt  this whole log;  plan.txt  what was tested;  learn/<journey>/  screenshots, the screens "
                    "as the agent read them, LLM prompts and replies, the server's data before and after")
        if learned:
            app.log(f"Next: ./app.sh {site.name}")
        code = EXIT_OK if len(learned) == len(runs) else EXIT_INCONCLUSIVE
        return code, f"web test: {len(learned)} of {len(runs)} journeys learned"

    return _with_run(app, args, args.policy, body)


def cmd_app(args: argparse.Namespace) -> int:
    """app.sh: test the Android app with the memory of the website test, and compare."""
    site = _site(args)
    app = _load(args, _site_scripts(args))
    app.fixed_apk = args.apk == "after"
    baseline = args.baseline
    if args.reference_run:
        if baseline or not re.fullmatch(r"run[0-9]+", args.reference_run):
            raise ConfigError("--reference-run requires a numbered website run and a guided APK test")
        app.memory = MemoryStore(app.results.runs_dir / args.reference_run / "memory")
    mode = os.environ.get("PARITY_TASK", "").strip().lower()
    long_goal = mode == "goal" and os.getenv("PARITY_LONG_GOAL") == "1"
    if baseline and (app.memory_level != "none" or not (mode in ("report", "pilot") or long_goal)):
        # pilot: every Android condition of the journey pilot runs without the website's memory; its guide, if any, is
        # the pilot's GUIDE block (pilot.py), the same way in each condition.
        raise ConfigError("--baseline requires --memory none and PARITY_TASK=report or pilot")
    journeys = app.config.select(args.journey)
    sign_in = _use_sign_in_policy(app, args)
    phase = "test-android-fixed" if app.fixed_apk else "test-android"

    def body() -> tuple[int, str]:
        _log_plan(app, "android", journeys, args.policy)
        if app.service.android.apk_fixed:
            version = app.android_for_run().version_code
            app.log(f"BUG MODE: the app is the version {'AFTER' if app.fixed_apk else 'BEFORE'} the bug's fix "
                    f"(version code {version}); a candidate bug is expected before the fix and none after it")
        app.log(f"== 1/4 {site.name}: memory from the website test ==")
        ready = list(journeys) if baseline else []
        for journey in (() if baseline else journeys):
            reference = app.memory.load_reference(journey.id)
            if reference is None:
                app.log(f"  {journey.id:<15} no memory yet")
            elif not usable_guide(reference):
                app.log(f"  {journey.id:<15} no usable website guide (status '{reference.status}')")
            else:
                if not args.reference_run:
                    app.memory.refresh_view(journey.id)
                app.log(f"  {journey.id:<15} learned on the website at {reference.started_at} "
                        f"({len(reference.steps)} steps)")
                ready.append(journey)
        if not ready:
            raise EnvError(f"there is no usable memory for '{site.name}' yet: run ./web.sh {site.name} first")
        if len(ready) < len(journeys):
            app.log(f"  {len(journeys) - len(ready)} journeys are skipped; run ./web.sh {site.name} to learn them")
        app.log(f"== 2/4 {site.name}: the emulator and the app {app.service.android.package} ==")
        report = app.prepare_device(store_wait_s=args.wait_install)
        app.log(f"  app found: {app.service.android.package} version {report.app_version} on {report.serial}")
        app.log(f"== 3/4 {site.name}: signed in in the app? ==")
        if all(journey.blank for journey in ready):
            app.log("[android] every journey starts with the app's data wiped and signs in as part of its goal")
        elif app.service.android.sign_in_per_journey:
            app.log("[android] sign-in will run once after preparing each journey's data")
        elif app_signed_in(app):
            app.log("[android] signed in")
        else:
            setup(app, "android", sign_in)
        app.log(f"== 4/4 {site.name}: the journeys in the app, compared with the website ==")
        results = test(app, tuple(ready), "android", args.policy, phase, replay=not args.no_replay and not baseline,
                       baseline=baseline)
        code = _print_results(app, "android", results, phase)
        app.log("Step reports (the website run and every app run of each journey, every step annotated):")
        if not baseline:
            write_journey_reports(app, [journey.id for journey in ready])
        if app.run is not None:
            app.log(f"Everything from this run: {app.run.path}")
            app.log("  log.txt  this whole log;  test-android/report.md  every verdict with its reason;  "
                    "test-android/<journey>/  screenshots, the screens as the agent read them, LLM prompts and "
                    "replies, memory-given.txt (what the agent got from the website test), verdict.json")
        return code, _outcome(phase, results)

    return _with_run(app, args, args.policy, body)


def write_journey_reports(app: App, journey_ids: list[str], only_runs: list[str] | None = None,
                          out_root: Path | None = None) -> list[Path]:
    """The standard report of each journey (journey_report.py): the website run the memory came from and the app
    runs after it, every step annotated. Written to results/<site>/reports/<journey>/ (rewritten each time).
    A report that cannot be written is logged and skipped; it never fails the command that asked for it."""
    from .journey_report import load_run, pick_runs
    from .journey_report import write_report as write_journey_report

    written: list[Path] = []
    for journey_id in journey_ids:
        try:
            reference = app.memory.load_reference(journey_id)
            folders = pick_runs(app.results.runs_dir, journey_id, reference.started_at if reference else None,
                                only_runs)
            if not any((folder / "record.json").is_file() for folder in folders):
                app.log(f"  {journey_id}: no runs to report yet")
                continue
            goal_file = folders[0] / "goal.txt"
            goal = goal_file.read_text(encoding="utf-8").strip() if goal_file.is_file() else journey_id
            out = (out_root or app.results.root / "reports") / journey_id
            write_journey_report([load_run(folder) for folder in folders], out,
                                 f"{app.service.name}: {journey_id}", goal)
            written.append(out / "README.md")
            app.log(f"  {journey_id}: report with every step annotated: {out / 'README.md'}")
        except (OSError, ValueError, KeyError) as exc:
            app.log(f"  {journey_id}: the step report could not be written: {exc}")
    return written


def cmd_report(args: argparse.Namespace) -> int:
    """The standard report of journeys: the website run and the app runs side by side, every step annotated."""
    _site(args)
    app = _load(args)
    journeys = [journey.id for journey in app.config.select(args.journey)]
    only = [name.strip() for name in args.runs.split(",") if name.strip()] if args.runs else None
    app.log(f"Step reports of '{app.service.name}':")
    written = write_journey_reports(app, journeys, only, Path(args.out) if args.out else None)
    return EXIT_OK if written else EXIT_INCONCLUSIVE


def cmd_watch(args: argparse.Namespace) -> int:
    """Follow a run's live log from another window."""
    app = _load(args)
    which = args.run or "the newest run, and each new run as it starts"
    _log(f"Following {which} of '{app.service.name}' in {app.results.runs_dir}. Stop with Ctrl+C.")
    try:
        follow(app.results, args.run, sys.stdout)
    except KeyboardInterrupt:
        return EXIT_OK
    return EXIT_OK


def cmd_device(args: argparse.Namespace) -> int:
    """Get the Android device ready: start the emulator, install the app, switch animations off."""
    app = _load(args)
    report = app.prepare_device()
    _log(f"Device ready: {report.serial}"
         + (" (emulator started)" if report.started_emulator else "")
         + (f"; installed {app.service.android.package}" if report.installed_app else "")
         + (f"; animations switched off: {', '.join(report.changed_animations)}" if report.changed_animations else ""))
    return EXIT_OK


def cmd_observe(args: argparse.Namespace) -> int:
    """Print the current screen exactly as the agent sees it. For debugging and for writing scripts."""
    app = _load(args)
    if args.platform == "android":
        app.prepare_device()
    started_here = False
    if not app.server.healthy():
        app.server.start()
        started_here = True
    try:
        driver = app.make_driver(args.platform, args.path, for_setup=args.signed_out)
        try:
            driver.open()
            _log(driver.observe().render())
        finally:
            driver.close()
    finally:
        if started_here:
            app.server.stop()
    return EXIT_OK


def cmd_server(args: argparse.Namespace) -> int:
    app = _load(args)
    if app.service.server.hosted:
        raise ConfigError(f"'{app.service.name}' is a hosted service ({app.service.server.url}); "
                          "there is no local test server to start, stop or restore")
    if args.action == "start":
        app.server.start()
        _log(f"Server running at {app.service.server.url} (stop it with: ./run.sh server stop)")
    elif args.action == "stop":
        app.server.stop()
        _log("Server stopped.")
    else:
        app.server.restore()
        _log(f"Snapshot restored; server running at {app.service.server.url}")
    return EXIT_OK


def cmd_doctor(args: argparse.Namespace) -> int:
    """Check what is installed and configured, and say what each phase still needs."""
    problems = 0

    def check(label: str, ok: bool, detail: str, needed_for: str) -> None:
        nonlocal problems
        mark = "ok     " if ok else "MISSING"
        _log(f"  [{mark}] {label}: {detail}" + ("" if ok else f"   (needed for: {needed_for})"))
        if not ok:
            problems += 1

    _log("Tools")
    version_ok = sys.version_info >= (3, 11)
    check("Python", version_ok, sys.version.split()[0], "everything")
    try:
        import playwright  # noqa: F401

        check("Playwright", True, "installed", "web runs")
    except ImportError:
        check("Playwright", False, "not installed; run ./run.sh setup-tools", "web runs")
    try:
        app = _load(args)
    except ConfigError as exc:
        _log(f"  [MISSING] configuration: {exc}")
        return EXIT_ERROR

    env_file = _project_root() / ".env"
    _log(f"  [{'ok     ' if env_file.is_file() else 'note   '}] .env file: "
         + (str(env_file) if env_file.is_file() else "none; copy .env.example to .env to set keys"))
    try:
        llm = app.llm_settings()
    except ConfigError as exc:
        check("LLM settings", False, str(exc), "--policy llm")
    else:
        check("LLM", True, llm.describe(), "")
        package = "anthropic" if llm.kind == "claude" else "openai"
        try:
            version = importlib.import_module(package).__version__
            check(f"{package} SDK", True, version, "--policy llm")
        except ImportError:
            check(f"{package} SDK", False, "not installed; run ./run.sh setup-tools", "--policy llm")
        if llm.kind == "claude":
            has_key = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
            check("LLM key", has_key,
                  "ANTHROPIC_API_KEY is set" if has_key
                  else "ANTHROPIC_API_KEY is not set in .env (an `ant auth login` profile also works)",
                  "--policy llm")
        elif llm.key_env:
            present = llm.key_present(os.environ)
            if present or llm.key_required:
                check("LLM key", present, f"{llm.key_env} is set" if present else f"{llm.key_env} is not set in .env",
                      "--policy llm")
            else:
                _log(f"  [note   ] LLM key: {llm.key_env} is not set; fine if the server needs no key")
        else:
            _log("  [ok     ] LLM key: not needed for this provider")
    hosted = app.service.server.hosted
    if hosted:
        token_env = app.service.api.token_env
        check("API token", bool(os.environ.get(token_env, "").strip()),
              f"{token_env} is set" if os.environ.get(token_env, "").strip() else f"{token_env} is not set in .env",
              "every run (bootstrap checks that it works)")
        password_env = app.service.account.password_env
        if password_env:
            present = bool(os.environ.get(password_env, ""))
            if present:
                _log(f"  [ok     ] account password: {password_env} is set")
            else:
                _log(f"  [note   ] account password: {password_env} is not set; needed only when the "
                     "LLM signs in (setup --policy llm), not for setup --policy manual")
        if app.service.mail is not None:
            try:
                settings = MailboxSettings.from_env(os.environ)
            except EnvError as exc:
                _log(f"  [note   ] test mailbox: {exc}; needed only when a sign-in asks for an emailed code")
            else:
                _log(f"  [ok     ] test mailbox: {settings.host}:{settings.port} ({settings.security})")
    else:
        binary = shutil.which(app.service.server.binary)
        check(f"server binary '{app.service.server.binary}'", binary is not None, binary or "not on PATH",
              "bootstrap and every run")
    adb = shutil.which(app.service.android.adb)
    check("adb", adb is not None, adb or "not on PATH; see scripts/setup_android.sh", "--target android")
    android = app.service.android
    if android.avd:
        emulator = shutil.which(android.emulator)
        check("emulator", emulator is not None, emulator or f"'{android.emulator}' not on PATH", "starting the emulator")
        if emulator is not None:
            try:
                avds = list_avds(android.emulator)
            except EnvError as exc:
                check(f"virtual device '{android.avd}'", False, str(exc), "starting the emulator")
            else:
                check(f"virtual device '{android.avd}'", android.avd in avds,
                      "exists" if android.avd in avds else f"not found; available: {', '.join(avds) or 'none'}",
                      "starting the emulator")
    if android.apk:
        apk = expand_path(android.apk)
        check("app APK", apk.is_file(), str(apk) if apk.is_file() else f"missing: {apk}", "installing the app")

    _log("State")
    check("configuration", True, f"{len(app.config.journeys)} journeys in {app.config.directory}", "")
    _log(f"  [ok     ] state folder: {app.state_dir}")
    latest = app.results.latest_run()
    _log(f"  [ok     ] results folder: {app.results.root}"
         + (f" (latest: {latest.name})" if latest else " (no runs yet)"))
    _log(f"  [ok     ] memory level for test runs: {app.memory_level} (set PARITY_MEMORY or --memory)")
    if hosted:
        _log(f"  [ok     ] hosted service: {app.service.server.url}, data read from {app.service.server.api_base}")
    else:
        check("server snapshot", app.server.has_snapshot(),
              str(app.snapshot_dir) if app.server.has_snapshot() else "none; run ./run.sh bootstrap", "every run")
    check("web session", app.web_state.is_file(),
          str(app.web_state) if app.web_state.is_file() else "none; run ./run.sh setup --platform web", "web runs")
    learned = [j.id for j in app.config.journeys if app.memory.load_reference(j.id) is not None]
    check("references in memory", bool(learned),
          ", ".join(learned) if learned else "none; run ./run.sh learn", "test")
    _log("")
    _log("All checks passed." if problems == 0 else f"{problems} item(s) missing; see the notes above.")
    return EXIT_OK if problems == 0 else EXIT_ERROR


def cmd_demo(args: argparse.Namespace) -> int:
    """End-to-end self-check that needs no LLM key and no Android device.

    The web app plays both roles. First the target repeats the reference journeys
    correctly, and every journey must match. Then the target follows deliberately
    wrong scripts, and each planted difference must be caught with the expected verdict.
    """
    app = _load(args, "scripts.toml")
    if app.service.server.hosted:
        raise ConfigError("demo builds and resets its own test server; use it with the gitea config, "
                          "not with a hosted service")
    demo_file = app.config.directory / "demo.toml"
    try:
        with demo_file.open("rb") as handle:
            expected = tomllib.load(handle)["expected"]
    except (OSError, KeyError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"{demo_file} must define an [expected] table: {exc}") from exc
    journeys = app.config.journeys

    def body() -> tuple[int, str]:
        app.log("== 1/5 Bootstrap the test server ==")
        bootstrap(app)
        app.log("== 2/5 Sign in on the web and keep the session ==")
        setup(app, "web", "scripted")
        app.log("== 3/5 Learn the reference journeys on the web ==")
        runs = learn(app, journeys, "scripted")
        if any(run.status != COMPLETED for run in runs):
            app.log("DEMO FAILED: not every reference journey completed.")
            return EXIT_INCONCLUSIVE, "DEMO FAILED: not every reference journey completed"

        app.log("== 4/5 Target repeats the journeys correctly: every journey must match ==")
        good = test(app, journeys, "web", "scripted", "test-web")
        _print_results(app, "web", good, "test-web")
        good_ok = all(result.verdict.kind == PARITY_OK for result in good)

        app.log("== 5/5 Target follows deliberately wrong scripts: each planted fault must be caught ==")
        faulty_app = _load(args, "scripts.faulty.toml")
        assert app.run is not None
        faulty_app.adopt_run(app.run)
        bad = test(faulty_app, journeys, "web", "scripted", "test-web-faulty")
        _print_results(faulty_app, "web", bad, "test-web-faulty")
        mismatches = [
            f"{result.journey.id}: expected {expected.get(result.journey.id, PARITY_OK)}, got {result.verdict.kind}"
            for result in bad
            if result.verdict.kind != expected.get(result.journey.id, PARITY_OK)
        ]

        app.log("")
        if good_ok and not mismatches:
            app.log("DEMO PASSED: matching runs were judged as matching, and every planted fault was caught.")
            return EXIT_OK, "DEMO PASSED"
        if not good_ok:
            app.log("DEMO FAILED: a correct target run was not judged PARITY_OK.")
        for line in mismatches:
            app.log(f"DEMO FAILED: {line}")
        return EXIT_INCONCLUSIVE, "DEMO FAILED"

    return _with_run(app, args, "scripted", body)


# ----- argument parsing -----


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="parity",
        description="Differential GUI journey testing: the web app is the reference, the Android app is under test.",
    )
    parser.add_argument("--version", action="version", version=f"parity {__version__}")
    parser.add_argument("--config", default=None,
                        help="folder with service.toml and journeys.toml: config/gitea (default) or another site's folder. "
                             "Also PARITY_CONFIG in .env")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_show_browser(p: argparse.ArgumentParser) -> None:
        p.add_argument("--show-browser", action="store_true",
                       help="web: a visible browser window that outlines each element before using it "
                            "(also PARITY_SHOW_BROWSER=on in .env)")

    def add_evidence(p: argparse.ArgumentParser) -> None:
        p.add_argument("--no-screenshots", action="store_true",
                       help="do not save a screenshot per step in the run folder (faster)")
        p.add_argument("--record", action="store_true",
                       help="save a video of every journey in its evidence folder: recording.webm (web), "
                            "recording-01.mp4, ... (android); never of a sign-in (also PARITY_RECORD=on in .env)")

    def add_policy(p: argparse.ArgumentParser, kinds: tuple[str, ...] = POLICY_KINDS) -> None:
        extra = " manual: a person signs in by hand while the tool waits (passwords, 2FA, CAPTCHA)." \
            if "manual" in kinds else ""
        p.add_argument("--policy", choices=kinds, default="llm",
                       help="llm: the LLM in .env decides each step. scripted: fixed steps from a file." + extra)
        p.add_argument("--scripts", default=None, help="scripts file inside the config folder (default scripts.toml)")

    p = sub.add_parser("doctor", help="check tools, credentials and saved state")
    p.set_defaults(func=cmd_doctor)

    def add_confirm(p: argparse.ArgumentParser) -> None:
        p.add_argument("--confirm", type=int, default=1, metavar="K",
                       help="run each journey K times on the website and accept the reference only if every "
                            "run stored the same data (default 1; use 2 or more for results you report)")

    def add_sign_in(p: argparse.ArgumentParser) -> None:
        p.add_argument("--sign-in", choices=SETUP_POLICY_KINDS, default=None,
                       help="who signs in when no saved sign-in works: manual (a person; the default for a real "
                            "website), llm, or scripted (the default for the local test server: same as --policy)")

    p = sub.add_parser("apks", help="list the downloaded APKs and which dataset apps are missing")
    p.set_defaults(func=cmd_apks)

    p = sub.add_parser("evaluate", help="repeat the app test at several memory levels; writes evaluation.csv")
    p.add_argument("site", help="a site name (./run.sh sites); run web.sh and app.sh for it first")
    p.add_argument("--repeat", type=int, default=3, help="runs per journey and memory level (default 3)")
    p.add_argument("--memory-levels", default="none,full",
                   help="comma-separated memory levels to compare (default none,full)")
    p.add_argument("--journey", action="append", help="journey id; repeat for several (default: all)")
    p.add_argument("--replay", action="store_true", help="also replay every differing run without the LLM")
    add_policy(p)
    add_evidence(p)
    p.set_defaults(func=cmd_evaluate)

    p = sub.add_parser("report", help="the step report of each journey: the website run and the app runs side by "
                                      "side, every step annotated (app.sh writes it after every run)")
    p.add_argument("site", help="a site name (./run.sh sites)")
    p.add_argument("--journey", action="append", help="journey id; repeat for several (default: all)")
    p.add_argument("--runs", default=None,
                   help="comma-separated run folders of the app runs to include, e.g. run6,run7 "
                        "(default: every app run since the website run the memory came from)")
    p.add_argument("--out", default=None, help="folder for the reports (default results/<site>/reports)")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("check-site", help="prove a site's server side works: seed, probes, cleanup (no LLM)")
    p.add_argument("site", help="a site name (./run.sh sites)")
    p.add_argument("--journey", action="append", help="journey id; repeat for several (default: all)")
    p.set_defaults(func=cmd_check_site)

    p = sub.add_parser("sites", help="list the websites that can be tested")
    p.set_defaults(func=cmd_sites)

    p = sub.add_parser("servers", help="servers.sh: start, stop or reset a site's test server in Docker Desktop")
    p.add_argument("action", choices=("list", "up", "down", "reset", "logs", "info"))
    p.add_argument("site", nargs="?", help="a site with a Docker test server (./servers.sh list)")
    p.set_defaults(func=cmd_servers)

    p = sub.add_parser("web", help="web.sh: test a website, in a visible browser, and save its memory for the app test")
    p.add_argument("site", help="a site name (gitea, ...) or its address (http://127.0.0.1:3000); ./run.sh sites lists them")
    p.add_argument("--journey", action="append", help="journey id; repeat for several (default: all)")
    p.add_argument("--headless", action="store_true", help="no browser window (faster; nothing to watch)")
    add_confirm(p)
    add_sign_in(p)
    add_policy(p)
    add_evidence(p)
    p.set_defaults(func=cmd_web)

    p = sub.add_parser("app", help="app.sh: test the site's Android app with the website's memory, and compare")
    p.add_argument("--reference-run", help="read the archived guide from this website run (e.g. run3)")
    p.add_argument("--baseline", action="store_true", help="record the report-only APK before any website run")
    p.add_argument("site", help="a site name (gitea, ...) or its address (http://127.0.0.1:3000); ./run.sh sites lists them")
    p.add_argument("--journey", action="append", help="journey id; repeat for several (default: all)")
    p.add_argument("--progress", choices=PROGRESS_SOURCES, default=None,
                   help="where the memory's DONE/NOW marks come from: actions (the agent's own steps; default) or "
                        "server (reads of the stored data: feedback from the oracle). Also PARITY_PROGRESS in .env")
    p.add_argument("--memory", choices=MEMORY_LEVELS, default=None,
                   help="memory the agent is given: none, local (the run's own), raw, plan (the website's), "
                        "full (the website's and the run's own; default), oracle. Also PARITY_MEMORY")
    p.add_argument("--wait-install", type=int, default=900,
                   help="seconds to wait for you to install the app from the Play Store (default 900)")
    p.add_argument("--apk", choices=("before", "after"), default="before",
                   help="bug mode: the app version before the bug's fix (default) or after it")
    p.add_argument("--no-replay", action="store_true",
                   help="do not repeat a differing run from its own steps without the LLM (the reproducibility check)")
    add_sign_in(p)
    add_policy(p)
    add_evidence(p)
    p.set_defaults(func=cmd_app)

    p = sub.add_parser("bootstrap", help="build the test server from nothing and snapshot it")
    p.set_defaults(func=cmd_bootstrap)

    p = sub.add_parser("setup", help="sign in once on a platform and keep the session")
    p.add_argument("--platform", choices=("web", "android"), required=True)
    add_policy(p, SETUP_POLICY_KINDS)
    add_show_browser(p)
    add_evidence(p)
    p.set_defaults(func=cmd_setup)

    p = sub.add_parser("learn", help="run the journeys on the web and store them as references")
    p.add_argument("--journey", action="append", help="journey id; repeat for several (default: all)")
    add_confirm(p)
    add_policy(p)
    add_show_browser(p)
    add_evidence(p)
    p.set_defaults(func=cmd_learn)

    p = sub.add_parser("test", help="run the journeys on the target and compare with the references")
    p.add_argument("--target", choices=("android", "web"), default="android")
    p.add_argument("--journey", action="append", help="journey id; repeat for several (default: all)")
    p.add_argument("--progress", choices=PROGRESS_SOURCES, default=None,
                   help="where the memory's DONE/NOW marks come from: actions (the agent's own steps; default) or "
                        "server (reads of the stored data: feedback from the oracle). Also PARITY_PROGRESS in .env")
    p.add_argument("--memory", choices=MEMORY_LEVELS, default=None,
                   help="memory the agent is given: none, local (the run's own memory only), raw (website steps "
                        "as recorded), plan (the website's memory only), full (the website's memory and the run's "
                        "own; default), oracle (full + the stored result; not a fair setting, only to measure its "
                        "effect). Also PARITY_MEMORY in .env")
    p.add_argument("--replay", action="store_true",
                   help="repeat a run that stored different data from its own steps, without the LLM, to see "
                        "whether the difference is reproducible")
    add_policy(p)
    add_show_browser(p)
    add_evidence(p)
    p.set_defaults(func=cmd_test)

    p = sub.add_parser("device", help="android: start the emulator if needed, install the app, animations off")
    p.set_defaults(func=cmd_device)

    p = sub.add_parser("observe", help="print the current screen as the agent sees it")
    p.add_argument("--platform", choices=("web", "android"), default="web")
    p.add_argument("--path", default="/", help="web path to open (ignored on android)")
    p.add_argument("--signed-out", action="store_true", help="web: do not use the saved session")
    add_show_browser(p)
    p.set_defaults(func=cmd_observe)

    p = sub.add_parser("server", help="start, stop or restore the test server by hand")
    p.add_argument("action", choices=("start", "stop", "restore"))
    p.set_defaults(func=cmd_server)

    p = sub.add_parser("demo", help="end-to-end self-check; needs no LLM key and no Android device")
    add_show_browser(p)
    add_evidence(p)
    p.set_defaults(func=cmd_demo)

    p = sub.add_parser("watch", help="follow the live log of the newest run (or --run runN) from another window")
    p.add_argument("--run", default=None, help="a run folder name such as run3 (default: the newest)")
    p.set_defaults(func=cmd_watch)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    args.argv = list(argv) if argv is not None else sys.argv[1:]
    try:
        # Keys and LLM settings live in <project>/.env. Real environment variables win over the file.
        load_env_file(_project_root() / ".env")
        # Accounts and API keys of the test servers that servers.sh started in Docker. .env wins.
        load_env_file(servers_env_file(_project_root()))
        return int(args.func(args))
    except (ConfigError, EnvError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except ParityError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
