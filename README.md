# parity

Finds bugs in Android apps by using the app's own website as the test oracle.

Many services have a website and an Android app that store data on the same server. parity has an LLM agent
do the same user task (a *journey*) on both, reads what each one stored through the server's API, and compares
the two. The website run is the reference. A difference is a candidate bug for a person to triage. The task is a
user's own bug report; the agents get no hand-written oracle and no fix. The LLM only proposes one step at a time; plain code checks the
step, performs it and records it.

## The dataset

[dataset/ALL-BUGS.md](dataset/ALL-BUGS.md) lists every bug: 103 real bugs to be tested, 28 that wait for a first try ([waiting](waiting/README.md)), and 4 kept aside. Each comes from a user's public report. `dataset/<bug>/` holds the report and the record; `proof/` in it, where it is there, shows that the bug is real. No test results are here yet.

A bug can be run when it has a folder in `config/` and one in `docker/`. The app files are not in git: `apk-before.txt` has the address of each, and the tool downloads it.

All accounts and passwords here are made up for test servers that run only on your own computer. The sign-in passwords are made at random on the first start and stay in `.parity/`, which is not in git.

## Reproducing a reported Android bug

For a paired test of a saved issue, run the long-journey benchmark. This example resets the local Cookbook test server before each stage and clears the Cookbook app's data at the start of each APK journey.

```powershell
.\.venv\Scripts\python.exe scripts/run_long_journeys.py nccookbook-118 --blank
```

1. The buggy APK runs first. Its agent receives the archived issue title and body plus sign-in details. The harness saves Android evidence for later scoring.
2. The website agent receives the same report and its own sign-in details. It attempts the reported workflow once and records what happened. A successful web save is a useful observation for a report about a failed Android save.
3. The same buggy APK runs again. The harness matches the current Android screen to verified website actions. It can execute a supported local action or supply a relevant hint. Sign-in and sensitive fields are excluded from website guidance.

Each run has its own tracking code for locating test data. Both APKs use the same step budget and completion instructions. The report and comparison use the stored issue snapshot, so editing the live GitHub issue does not change an existing dataset entry. The standalone batch writes the prompts and a comparison to `results/long-journeys/<slug>/` by default. Its summary measures steps, elapsed journey time, input plus output tokens, and the first sampled match to a known bug signature when available. Runs without a usable oracle or signature require review.

Run `scripts/run_long_journeys.py --check` with the project Python to validate the selected reports and configurations offline and list issues with automatic bug signatures. The paired detection rate counts issues with a scored outcome on both APKs. The results table also lists cases requiring review.

The separate `scripts/run_experiment.py` runner is for website-first ablations with rotating conditions and optional fixed-APK controls.

## How it works

```
1. server    start the service's server (Docker, the version the bug names) and create the test data
2. website   the agent does the journey in Chromium              -> what the server stored = the REFERENCE
3. memory    the website run is kept as a guide for the app       (values, steps, pages; never the stored result)
4. app       the agent does the same journey in the Android app, on an emulator, with that memory
5. compare   what the server stored after the app run, against the reference        -> a verdict
```

For a bug from the dataset, step 4 runs twice: the app version with the bug, then the version with the fix.
The bug counts as **DETECTED** when the buggy app stores different data than the website, and the fixed app
stores the same.

## Folders

```
config/<app>/          how to test one app
  service.toml           server, API, what to compare (probes), the Android package and APK versions
  journeys.toml          the sign-in goals (website, app) and the journeys
docker/<app>/          the app's server at the bug's version
  compose.yml            the containers
  recipe.py              makes the test account, the API token and the seed data
dataset/<bug>/         one bug: bug-report.txt (the user's report), bug.md, app.txt, the two APK versions, signature.json
src/parity/            the tool
  drivers/               web.py (Playwright), android.py + android_parse.py (adb, uiautomator)
  loop.py                one step at a time: the LLM proposes, the code validates and acts
  orchestrator.py        website runs, app runs, sign-in, test data, verdicts
  compare.py             stored data -> verdict
  guide.py, memory.py    the memory the app agent reads
tests/                 unit tests (a fake adb, a real headless Chromium)
scripts/               run_long_journeys.py: the bug runs
docs/                  REFERENCE.md (every option)
*.sh, run.ps1          the commands below
results/               (not in git) memory, run folders, logs, screenshots
.parity/               (not in git) server data, tokens, saved sign-ins
```

The code is the same for every app. Adding an app means adding its `config/<app>/` and, for a Docker server,
its `docker/<app>/`.

## What you need

Windows with Git Bash (or WSL or Linux), Python 3.12 or newer, Docker Desktop, the Android SDK with an x86_64
emulator (4 GB RAM), and an LLM. The LLM is chosen in `.env`; `./run.sh doctor` shows which one is in use.

## Run

```bash
./run.sh setup-tools              # once: the Python environment and the browser
./run.sh test-code                # the unit tests: no server, no device, no LLM
                                  # (the first run creates .env from .env.example: choose the LLM there)

# one app, step by step
./run.sh sites                    # every app that can be tested
./servers.sh up grocy-758          # start its server
./web.sh grocy-758                 # the website runs: reference and memory
./app.sh grocy-758                 # the app on the emulator, compared with the website

# bugs from the dataset
./run.sh check-site grocy-758  # server, test data and probes, without the LLM
./bug.sh grocy-758             # website, app before the fix, app after it: DETECTED / MISSED / INCONCLUSIVE

```

## Where results go

| Path | What it holds |
|---|---|
| `results/<app>/memory/<journey>.txt` | what the app agent reads from the website run |
| `results/<app>/runs/runN/` | `log.txt`, and per journey: steps, screenshots, the screen as the agent read it, LLM prompts and replies, server data before and after, the verdict |
| `results/bugs/<app>-<time>.txt` | one bug test, start to end |
| `results/bug-summary-<time>.txt` | one row per bug |

## Verdicts

| Verdict | Meaning |
|---|---|
| `PARITY_OK` | the app stored the same data as the website |
| `STATE_MISMATCH` | the app finished, but stored different data: **candidate bug** |
| `TARGET_INCOMPLETE` | the app agent could not finish the journey: **candidate bug**, often a test problem |
| `TARGET_CRASHED` | the app crashed: **candidate bug** |
| `ENV_MISMATCH` | the two runs did not start from the same server data: no result |
| `TARGET_ERROR` | the device or the environment failed: no result |
| `REFERENCE_INVALID` | the website gave no trustworthy reference: no result |

## More

| File | What it covers |
|---|---|
| `GUIDE.md` | step by step: install, run, watch, read a verdict |
| `dataset/` | the bugs, their reports and their apps |
| `docs/REFERENCE.md` | every command and option, the LLM providers, config files, known risks |
