# Step-by-step guide

How to run parity on Windows or in Linux (WSL), watch it work, and find every log, result and
memory. Commands are shown for Windows PowerShell (`.\run.ps1`) and Linux (`./run.sh`); they take
the same arguments. If PowerShell refuses to run the script, use
`powershell -ExecutionPolicy Bypass -File .\run.ps1 <command>`.

## The short path: two scripts per website

Run them in Git Bash or in WSL, from this folder (`bash web.sh ...` also works):

```bash
./run.sh sites            # the websites that can be tested (gitea so far; see dataset/)
./web.sh gitea            # 1. the website: watch the Chromium window
./app.sh gitea            # 2. the Android app: watch the emulator window
```

`web.sh <site>` checks the site's server, signs in only if the saved sign-in no longer works
(on a real website you sign in yourself in the window that opens, then press Enter), runs every
journey in a visible browser, and saves each finished journey as memory. At the end it prints
where everything is: `results/<site>/memory/` (what the app test will use; `<journey>.txt` is
exactly what the app's agent reads) and `results/<site>/runs/runN/` (`log.txt`, `plan.txt`,
screenshots, LLM prompts and replies, a copy of the memory).

`app.sh <site>` reads that memory, starts the emulator if needed, and looks for the app on it.
If the app is not installed, its Play Store page opens on the emulator: tap Install, and the
test continues by itself. It signs in only if the app is signed out, runs every journey in the
app, and compares what the app stored on the server with what the website stored
(`PARITY_OK`, or a candidate bug with the difference).

Both scripts first print **WHAT THIS RUN TESTS**: the site, the app, the LLM, the memory level,
and every journey's goal. The same text is saved as `plan.txt` in the run folder. A site is
named by its folder in `config/` or by its address (`./web.sh http://127.0.0.1:3000`).

Git Bash uses the same Windows setup as `run.ps1` (the `.venv`, the saved sign-ins in `.parity`).
WSL has its own (GUIDE part 1), so sign in again when you switch; the memory in `results/` is
shared. A visible browser from WSL needs the Chromium libraries of part 1.

## What is tested

| Role | What |
|---|---|
| The server | A private Gitea server the tool builds, resets before every journey, and stops |
| Reference (the oracle) | Gitea's website, driven in Chromium |
| Under test | GitNex (`org.mian.gitnex`), an Android app for Gitea, on the emulator |

A **journey** is one user task (`create-repo`, `create-issue`, `comment-issue`, `close-issue`,
`star-repo`, in `config/gitea/journeys.toml`). The tool runs it on the website, records what the
server stored, runs it in GitNex, and compares. A difference is a **candidate bug** for a person to
triage.

## 1. Install once

**Windows**

```powershell
.\run.ps1 setup-tools        # Python environment + Chromium; Gitea goes in %LOCALAPPDATA%\Programs\gitea
.\run.ps1 doctor             # every "Tools" line should say ok
```

**Linux or WSL** (from this same folder, for example `/mnt/c/Users/<you>/.../parity/parity`)

```bash
./run.sh setup-tools         # Linux venv, Chromium, and Gitea (downloaded, checksum checked)
./run.sh doctor
```

In WSL, `run.sh` keeps the Linux Python environment and the test server's data in
`~/.local/share/parity` (SQLite needs a Linux disk), uses Windows' `adb.exe` and `emulator.exe`
through WSL interop, and writes results into this folder as usual. With mirrored networking
(already set in `%USERPROFILE%\.wslconfig`), `127.0.0.1` is shared with Windows, so the emulator,
Gitea and a local LLM reach each other.

Chromium in Linux needs two system libraries. If `setup-tools` says so, run once:

```bash
sudo apt-get update && sudo apt-get install -y libnss3 libnspr4 libasound2t64
```

## 2. Choose the LLM (only for `--policy llm`)

Everything is in `.env`. Change only these lines to switch:

| Provider | Lines in `.env` |
|---|---|
| Claude | `PARITY_LLM_PROVIDER=claude`, `PARITY_LLM_MODEL=claude-opus-5-5`, `ANTHROPIC_API_KEY=...` |
| OpenAI | `PARITY_LLM_PROVIDER=openai`, `PARITY_LLM_MODEL=<model>`, `OPENAI_API_KEY=...` |
| Ollama | `PARITY_LLM_PROVIDER=ollama`, `PARITY_LLM_MODEL=<name from ollama list>` |
| Muse (muse-harness) | `PARITY_LLM_PROVIDER=compatible`, `PARITY_LLM_BASE_URL=http://127.0.0.1:8787/v1`, `PARITY_LLM_MODEL=muse-spark-1.3`, `PARITY_LLM_API_KEY=not-needed` |
| Any OpenAI-style API | `PARITY_LLM_PROVIDER=compatible`, `PARITY_LLM_BASE_URL=...`, `PARITY_LLM_MODEL=...` |

With muse-harness, `PARITY_LLM_SIDECHAT=on` gives every journey its own Muse side chat (the first
request opens it, the next steps continue in it) and logs the chat's address. Two optional settings
work with every provider: `PARITY_LLM_REQUEST_ID=on` (each reply must repeat a
random id; a stale reply is asked for again and never executed) and `PARITY_LLM_HEADERS=name=value`.
Check the result with `doctor`: it prints the provider, model and address, never a key.

## 3. Run, in this order

```text
bootstrap                          build the test server (once; again only to start clean)
setup --platform web               sign in on the website once
setup --platform android           sign in to GitNex once (starts the emulator if needed)
learn                              run the journeys on the website -> memory
test --target android              run them in GitNex and compare with memory
```

Add `--policy scripted` to use the fixed steps in `config/gitea/scripts.toml` instead of an LLM.
Add `--journey create-repo` (repeatable) to run only some journeys.

`demo` runs a self-check on the website alone (bootstrap, setup, learn, test, and planted faults).
Its last line must be `DEMO PASSED`. It rebuilds the server, so run `setup --platform android`
again afterwards.

## 4. Watch it live

- **The browser.** `PARITY_SHOW_BROWSER=on` in `.env` (or `--show-browser`) opens a visible
  Chromium window. Before each step it outlines the element in pink and captions what it is about
  to do, then waits a moment so you can follow. In WSL the window appears on the Windows desktop.
- **The emulator.** The emulator window shows the app. `show_touches = true` in
  `config/gitea/service.toml` makes Android draw a dot where each tap lands.
- **Recordings.** `--record` (or `PARITY_RECORD=on` in `.env`) saves a video of every journey in its
  evidence folder: `recording.webm` on the website, `recording-01.mp4`, `recording-02.mp4`, ... in the
  app (Android stops a recording after 3 minutes, so a long journey comes in parts). Sign-ins are never
  recorded, because the token or password is on the screen.
- **The log.** Every line is printed with the time, the platform and the journey, for example
  `14:02:11  [android] create-repo  step 5: Make the repository public [click on switch "Private"]`.
  To follow a run from a second window:

  ```powershell
  .\run.ps1 watch              # the newest run, and each new run as it starts
  .\run.ps1 watch --run run3   # one run
  ```

## 5. Where everything is saved

One folder per app, one numbered folder per run. `results` is next to `run.ps1` (change it with
`PARITY_RESULTS`).

```text
results/gitea/
  runs.md                       every run, newest first: when, command, host, LLM, outcome
  memory/<journey>.json         the current references that `test` compares against (guide + record)
  memory/<journey>.txt          the guide as the app agent reads it (part 9)
  device/emulator.log           the emulator's output, when the tool started it
  runs/run1/, run2/, ...
    log.txt                     the full live log of the run, web and app
    run.json                    command, host, LLM, phases, verdicts, outcome
    server.log                  Gitea's own log during the run
    setup-android/, learn/, test-android/, test-web/, ...
      report.md, report.json    test phases: every verdict with its reason and differences
      <journey>/
        goal.txt                the goal the agent received
        steps.jsonl             one line per step: intent, action, target, changed, error, timings
        steps/step-01.png       the screen at that step (web: the chosen element outlined)
        steps/step-01-screen.txt  the screen exactly as the agent read it
        steps/step-01-llm.json  the prompt and the model's replies (LLM runs)
        memory-given.txt        test runs: the memory exactly as the agent received it
        app-log.txt             browser console (web) or the device log, logcat (android)
        state_before.json, state_after.json   what the server stored
        reference.json          test runs: the memory used for the comparison
        verdict.json            test runs: the verdict, reason and differences
        record.json             the whole run record
```

A run that is repeated gets the next number, so `run1` and `run2` can be compared side by side.
The account password and the server token are blanked out of every log and evidence file.

## 6. Reading a verdict

Each journey ends with a block like this in the log and in `report.md`:

```text
[android] create-repo  RESULT  STATE_MISMATCH  (CANDIDATE BUG: a person must triage it)
[android] create-repo    why: the target reported the journey as done but stored different data
[android] create-repo    - labels: data.length: reference=0 target=18
[android] create-repo    evidence: results\gitea\runs\run7\test-android\create-repo
```

| Verdict | Meaning |
|---|---|
| `PARITY_OK` | Match: the app stored the same data as the website |
| `STATE_MISMATCH` | Candidate bug: the app said done but stored different data |
| `TARGET_INCOMPLETE` | Candidate bug: the journey could not be finished in the app |
| `TARGET_CRASHED` | Candidate bug: the app crashed (from the device's crash log) |
| `REFERENCE_INVALID` | Inconclusive: no usable website reference; run `learn` |
| `ENV_MISMATCH`, `TARGET_ERROR` | Inconclusive: the environment failed (no device, LLM service down, ...) |

`learn` ends each journey with `REFERENCE LEARNED` or `REFERENCE NOT USABLE` and the reason.
Exit codes: `0` all match, `1` candidate bugs, `2` inconclusive, `3` configuration or environment.

### The step report (the standard result of every app test)

After every `app.sh` run the tool writes one folder per journey, `results/<site>/reports/<journey>/`,
with the website run and every app run since it. Make it again at any time, or for chosen runs:

```bash
./run.sh report gitnex-long                                         # every journey, every app run
./run.sh report gitnex-long --journey milestone-issue --runs run6,run7 --out docs/examples
```

```text
reports/<journey>/
  README.md           1. Result: one table, the website and the newest app run of each setting
                      2. What happened: each run's bottleneck, with the facts behind it
                      3. All runs: one line per run
  summary.json        the same numbers for scripts and tables
  <run>/steps.md      the log of one run: every step with its picture, the screen, the agent's own
                      words, what it did, what happened, the LLM's time, and a note
  <run>/step-NN.jpg   the screen of that step with a banner (step, screen, what it did, result, the
                      agent's words) and a pink box around the element it used
```

The banner's colour: green = the screen changed; amber = no effect; red = failed, gave up, or a
step off the path of an app run of the same journey that finished; blue = the agent ends the run.

The **bottleneck** is the one thing that cost a run the most, by fixed rules, in this order: the app
crashed; the app did not react (the same control used twice or more without any change, as when a
merge button does nothing); the agent lost its way (30% or more of its steps are off the path of an app
run that finished: its steps, taken in the same order, are the path); it ran out of steps; it gave up.
A finished run has none. The report then also says where the run got stuck: before which step of the
path, and how many steps it needed there against the finished run's.
Runs made before 2026-12-02 have no element boxes (the place of the element was not recorded then).

## 7. When something goes wrong

| Message | What to do |
|---|---|
| `signed in to an older test server` | `setup --platform android --policy scripted` (after `bootstrap` or `demo`) |
| `the virtual device 'X' does not exist` | Set `avd` in `config/gitea/service.toml` to a name the message lists |
| `not ready within 600s (... offline)` | Close the emulator; the tool cold-boots a new one on the next run |
| `no element named '...'` (scripted) | The app's screen changed: `observe --platform android`, then fix `scripts.toml` |
| `answered 5 times without this request's id` | The LLM service returned stale replies; restart it (Muse: restart muse-harness) |
| `could not connect to http://127.0.0.1:...` | Start the LLM service, or check `PARITY_LLM_BASE_URL` |
| Chromium does not start in Linux | Install the two libraries in step 1 |
| The PC is slow | The emulator, Chromium and a local model share the memory; close other programs |

## 8. Sign-in codes from a mailbox (optional)

A real website may email a code when an account signs in from a new device. The Docker test servers in `dataset/` do not need this. The tool can read it from the
test account's mailbox on your own mail server, over IMAP: fill in `.env` part 7
(`PARITY_MAIL_HOST`, `PARITY_MAIL_USER`, `PARITY_MAIL_PASSWORD`, ...). Which message holds the
code is set per service in `service.toml [mail]` (sender, subject, the code's pattern). Messages
are read without marking them as read, a code is used once, and only messages sent after the
journey started count. `doctor` shows whether the mailbox is set.

## 9. The memory the app agent reads

`learn` stores each website run in `results/<app>/memory/<journey>.json`. Besides the whole run
record, the file holds a **guide** written for the app agent, and `<journey>.txt` shows that
guide exactly as the agent will read it:

```text
REFERENCE FROM THE WEBSITE (the same journey, completed on the website of this service)
Values entered (use them exactly):
- Title: "Login button is misaligned"
- Description: "The button overlaps the footer on small screens."
Steps on the website (this app's screens and labels may differ; find the equivalent here):
1. Open the form for a new issue
2. Enter the issue title
3. Enter the description
4. Submit the new issue
Avoid (these did not help on the website):
- Click the comment box (on the website this step had no visible effect)

NOT GIVEN TO THE AGENT (this is the oracle: what the server stored after the website run; ...):
- issues: a new entry: number=2, title="Login button is misaligned", body="...", state="open", ...
```

How the guide is made from the website run:

- **Stored result**: what changed in the probed data between before and after the run. It is what
  the comparison checks, so the app agent is **not** given it: an agent that reads
  `shared=false` can switch an option until the data matches, which hides the difference being
  looked for. Only memory level `oracle` includes it, to measure that effect.
- **Values**: the last value typed into each field. Values are kept as templates (`{title}`,
  `{run_tag}`), so the next run's own values are filled in.
- **Steps**: the step intents that changed the screen, without the website's button names,
  repeats, scrolls and waits.
- **Avoid**: steps that failed or did nothing, unless the same step later worked.

You can correct the guide by hand in the `.json` file; the next `test` uses your text. Each run's
`memory-given.txt` shows what the agent got. Memory levels (`--memory`, or `PARITY_MEMORY`): `none`,
`raw` (website steps as recorded), `plan` (values + steps), `full` (plan + avoid; the default) and
`oracle` (full + stored result; not a fair setting).

## 10. Results you can report

An LLM agent does not act the same way twice, and a single difference can come from the agent
instead of the app. Four checks address that:

- **Confirmed references.** `./web.sh <site> --confirm 2` runs every journey twice on the website
  and accepts the reference only if both runs stored the same data (`reference_unstable` otherwise).
  The shorter run becomes the guide.
- **Settled data.** After a journey the stored data is read again until two readings agree
  (`[limits] settle_s`, default 6 s), because apps often upload in the background.
- **Replay without the LLM.** When the app run stored different data, `app.sh` repeats that run's
  own recorded steps as fixed steps (`<journey>-replay/` in the run folder). The verdict then says
  `reproduced: true` (the same differing data again: it does not depend on the LLM), `false`, or
  `null` (the replay could not be carried out). `--no-replay` skips it.
- **Repeated runs.** `./run.sh evaluate <site> --repeat 3 --memory-levels none,full` repeats the
  app test and writes one row per journey run to `evaluation.csv` (verdict, reproduced, steps, LLM
  calls, tokens, seconds, differences) and a count table to `evaluation.md`. Run `web.sh` and
  `app.sh` for the site once before it.

## Notes on Android

- The emulator is cold-booted without snapshots (`-no-snapshot`): loading a snapshot froze it on
  this PC. Between journeys the tool restarts GitNex; the server is reset before every journey.
- Android 17 blocks apps from local addresses such as 10.0.2.2 without `ACCESS_LOCAL_NETWORK`. The
  tool grants it, and `POST_NOTIFICATIONS`, before every run (`grant` in `service.toml`).
- Drop-down lists are separate windows; the tool reads every window (`uiautomator dump --windows`).
- Some screens never stop changing (Grocy Android 3.3.0's purchase form sends a change about every
  0.1 s), and `uiautomator dump` refuses them ("could not get idle state"). The tool then reads the
  screen without waiting, with `src/parity/drivers/noidle/NoIdleDump.java` (uiautomator's own classes;
  the built `noidle.dex` is in git, rebuilt by `build.sh` there). The run log says how many readings
  did not wait. Before a dump to a file, the old file on the phone is deleted, so a failed dump can no
  longer return an earlier screen.
- A screen whose scroll area is cut off at the bottom edge counts as scrollable even when Android says
  it is not (a half-open bottom sheet, such as Grocy's "Compatibility issues" warning).
- adb types printable ASCII on one line only; other text is refused, not mistyped.
