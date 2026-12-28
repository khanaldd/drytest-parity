# parity: reference

Differential GUI journey testing. A user journey is run on a service's **web app**, which is the
reference. The same journey is then run on the service's **Android app**, which is under test. The
tool compares what each run stored on the server and reports every difference as a candidate bug.

No bug report and no hand-written test oracle is needed. The web run is the oracle.

## Status

| Part | State |
|---|---|
| Web half (Playwright, Gitea) | Works on Windows. `demo` passes. In WSL it needs two system libraries for Chromium (see GUIDE.md). |
| Android half (adb, GitNex) | Works on an emulator (Android 17, GitNex 15.1.0), from Windows and from WSL. Fixed steps: 4 of 5 journeys match, `create-repo` differs (18 issue labels). |
| LLM policy | Real models have run: a local Qwen 3.5 4B (Ollama) and Muse (muse-harness). Muse drove all five GitNex journeys with the same verdicts as the fixed steps. Claude and OpenAI are tested through their SDKs against a fake server only. |
| Results | One folder per app, one numbered folder per run, with the live log, reports, screenshots and LLM exchanges (GUIDE.md, part 5). |
| Unit tests | 282 pass on Windows and 283 in WSL (`test-code`), before the 2026-11-14 work below. The new tests (`tests/test_guide_hosted.py`) have not been run yet. |
| Hosted services | Written 2026-11-14, **not run**: the code for real websites with an API (per-run objects created and deleted through the API, hidden password/code markers, mailbox codes). No real site is configured; `tests/data/github` is a test-only example. |
| Memory for the app | Written 2026-11-14, **not run yet**: each memory file holds a guide for the app agent (stored result, values, steps as intents, steps to avoid) and four memory levels (`--memory none/raw/plan/full`) for comparison. GUIDE.md part 9. |

## Test one website and its app (Git Bash or WSL)

```bash
./web.sh gitea      # the website, in a visible browser; saves results/gitea/memory
./app.sh gitea      # the Android app on the emulator, compared with the website
```

GUIDE.md, "The short path", explains what each script does and where everything is saved.

## Quick start (no API key, no Android device)

**[GUIDE.md](../GUIDE.md) is the step-by-step manual**: install, choosing the LLM, the order of
commands, watching a run live, and where every log, result and memory is saved.

```bash
./run.sh setup-tools     # Linux/WSL: Python environment, browser and Gitea; macOS: also brew install gitea
./run.sh demo            # about 5 minutes; the last line must be DEMO PASSED
```

On Windows, use `run.ps1` in PowerShell. It takes the same commands as `run.sh`:

```powershell
powershell -ExecutionPolicy Bypass -File .\run.ps1 setup-tools   # Python 3.11+ must be installed
# Gitea: download gitea-<version>-windows-amd64.exe from https://github.com/go-gitea/gitea/releases
# and save it as %LOCALAPPDATA%\Programs\gitea\gitea.exe
powershell -ExecutionPolicy Bypass -File .\run.ps1 demo
```

`run.ps1` puts that Gitea folder and the Android SDK's `platform-tools` and `emulator` folders on
the path for its own run, and sets `PYTHONUTF8=1`. `run.sh` also runs in WSL2, where it uses
Windows' `adb.exe` and emulator through interop (GUIDE.md, part 1). On
Windows the `.env` and `.parity/secrets.json` files are not restricted to your account the way
`chmod 600` restricts them on macOS and Linux; they inherit the folder's permissions.

`demo` builds a private Gitea server inside this folder, signs in, learns five journeys on the
web, and then uses the web app as a stand-in target twice. First the target repeats the journeys
correctly, and all five must match. Then it follows deliberately wrong scripts, and each planted
fault must be caught with the expected verdict. The last line says `DEMO PASSED` or `DEMO FAILED`.

## How it works

```
bootstrap   build the test server, seed it, save a snapshot of its data
setup       sign in once per platform and keep the session
learn       run each journey on the web      -> reference, saved to memory
test        run each journey on the target   -> compared with the reference
```

Every journey run, on either platform, starts by restoring the same server snapshot. That is what
makes two runs comparable.

Each step of a journey goes through four fixed stages:

1. **Observe.** The driver reads the screen as a numbered list of elements (role, name, value).
   The web driver reads the page structure. The Android driver reads the layout XML. No
   screenshots are used.
2. **Decide.** The policy proposes one step. With `--policy llm`, Claude decides and its reply is
   constrained to a fixed JSON format. With `--policy scripted`, a file supplies the steps.
3. **Check and execute.** Plain code validates the decision (the element exists, is enabled, and
   supports the action) and performs it. An invalid decision is never executed.
4. **Supervise.** Plain code checks whether the screen changed, whether the app crashed, and
   whether the journey is stalling.

After the journey, **probes** read the server's stored data through its API. Only the fields
listed in each probe are kept, so ids and timestamps never cause a false difference. The agent's
own "done" is not trusted: the stored data decides.

## Verdicts

| Verdict | Meaning | Counts as |
|---|---|---|
| `PARITY_OK` | The target stored the same data as the web reference. | Match |
| `STATE_MISMATCH` | The target reported done but stored different data. | Candidate bug |
| `TARGET_INCOMPLETE` | The journey could not be finished on the target. | Candidate bug |
| `TARGET_CRASHED` | The app crashed (read from the device's crash log). | Candidate bug |
| `REFERENCE_INVALID` | The web run did not complete, so there is nothing to compare with. | Inconclusive |
| `ENV_MISMATCH` | The two runs did not start from the same server data. | Inconclusive |
| `TARGET_ERROR` | The target run failed for an environment reason (no device, for example). | Inconclusive |

A candidate bug is a difference, not a proven bug. A person still decides whether the Android app
is wrong, the web app is wrong, or the difference is intended.

Exit codes: `0` all match, `1` candidate bugs, `2` inconclusive, `3` configuration or environment
error.

## The real workflow

```bash
# put your LLM key in the .env file first (see "Choosing the LLM" below)
./run.sh doctor                       # shows what is still missing
./run.sh bootstrap
./run.sh setup --platform web
./run.sh setup --platform android     # needs a running emulator with GitNex installed
./run.sh learn
./run.sh test --target android
```

Each command that runs journeys gets its own folder, `results/<app>/runs/runN`, with the live log
(`log.txt`), `report.md` and `report.json` per phase, and per-journey evidence. Follow a run from a
second window with `watch`.

Hosted LLM runs are billed to your account with that provider. Before any journey starts, the tool
makes one free call to check the key and the address. Each report lists the calls and tokens used.

## Choosing the LLM

Keys and the LLM choice live in the `.env` file in this folder (`./run.sh setup-tools` creates it
from `.env.example`). It is ignored by git. Open it, set the provider and model, and fill in the
one key your provider needs:

```bash
PARITY_LLM_PROVIDER=openai
PARITY_LLM_MODEL=<a model name from the provider's list>
OPENAI_API_KEY=sk-...
```

| Provider | What it is | Key variable |
|---|---|---|
| `claude` | Anthropic's Claude (the default: `claude-opus-5-5`) | `ANTHROPIC_API_KEY` |
| `openai` | OpenAI | `OPENAI_API_KEY` |
| `ollama` | A model running on this machine; free | none |
| `groq` | Groq | `GROQ_API_KEY` |
| `openrouter` | OpenRouter; its free models carry a `:free` suffix | `OPENROUTER_API_KEY` |
| `gemini` | Google Gemini | `GEMINI_API_KEY` |
| `compatible` | Any other OpenAI-style API; set `PARITY_LLM_BASE_URL` | `PARITY_LLM_API_KEY` (if needed) |

Where settings come from, strongest first: a variable set in your shell, then `.env`, then the
`[llm]` table in `config/gitea/service.toml`. So you can also switch for one run:

```bash
PARITY_LLM_PROVIDER=ollama PARITY_LLM_MODEL=<name from `ollama list`> ./run.sh learn
```

`./run.sh doctor` shows the provider, model and address in use, and whether the key is set. It
never prints a key.

Notes on the non-Claude providers:

- They are reached through the OpenAI-style chat API. Only `compatible` has been run, against a
  local stand-in server. The built-in addresses for `ollama`, `groq`, `openrouter` and `gemini`
  have not been tried against the real services.
- Model names are not built in, because they change. Take the current name from the provider.
- Not every model can be forced to reply in a fixed format. The tool starts with the strictest
  mode and steps down by itself if the service rejects it (`PARITY_LLM_STRUCTURED`). Whatever the
  mode, every reply goes through the same checks before anything is executed, so a weaker model
  costs retries or failed journeys, never an unchecked action.
- Small free models will finish fewer journeys than a strong model. A journey the LLM cannot
  finish on the **web** is reported as `REFERENCE_INVALID`, not as a bug.
- The agent reads the screen as text, so the model does not need to accept images.
- Models that "think" before answering (Qwen3-style) are several times slower per step.
  `PARITY_LLM_REASONING=none` sends `reasoning_effort: "none"`, which Ollama maps to thinking
  off. Ollama's OpenAI-style API cannot set the context size, and its default can be as small as
  4,096 tokens, so make a variant with a larger one:
  `ollama create <name> -f Modelfile` with `FROM <model>` and `PARAMETER num_ctx 8192`.
- Tried on Windows with a local model on the CPU (2026-11-11): `qwen3.5:4b-q4_K_M` with an
  8,192-token context, thinking off, temperature 0, learned `create-repo` on the web in 7 steps
  and 168 s (about 1,300 tokens in and 60 out per step).
- **Muse through muse-harness** (`compatible`, `http://127.0.0.1:8787/v1`, model
  `muse-spark-1.3`). The harness types each request into the muse.ai chat in a Chrome window
  signed in to your Meta account, so every prompt goes to Meta and appears in your Muse history.
  Use it only with test data; sign in on Android with `--policy scripted`, because the LLM
  sign-in goal contains the server's API token. Two settings make it usable:
  - `PARITY_LLM_HEADERS=x-muse-thread=new` starts a fresh Muse thread for every request.
    Without it, Muse keeps one conversation and remembers every earlier step, including the
    website runs while it drives the app.
  - `PARITY_LLM_REQUEST_ID=on` makes each reply repeat a random id. The harness sometimes
    returns the answer to an earlier request (measured on 2026-11-12: 10 of 22 calls during one
    run). Such a reply is asked for again, at most four times, and never executed. If it keeps
    happening, the journey ends as inconclusive (`TARGET_ERROR` or `REFERENCE_INVALID`), never as
    an app difference.

Useful while working:

```bash
./run.sh observe --platform web --path /repo/create   # the screen exactly as the agent sees it
./run.sh learn --journey create-repo                  # one journey only
./run.sh server start | stop | restore                # control the test server by hand
```

### Preparing the Android machine

`scripts/setup_android.sh /path/to/GitNex.apk` installs a JDK, the Android SDK tools and an
emulator on macOS, then installs GitNex. It is untested; read it first. Copy this whole folder to
that machine, or run `./run.sh setup-tools` and `./run.sh bootstrap` there.

## Files

```
config/gitea/service.toml        the service: server, test account, probes, LLM, limits
config/gitea/journeys.toml       the journeys and the one-time sign-in per platform
config/gitea/scripts.toml        scripted web steps, used by the demo and --policy scripted
config/gitea/scripts.faulty.toml deliberately wrong steps, used only by the demo
config/gitea/demo.toml           the verdicts the demo must find
src/parity/                      the tool
tests/                           unit tests
.parity/                         internal state: server data, snapshot, sessions, API token (PARITY_STATE)
results/<app>/                   memory, runs/run1, run2, ... with logs, reports, evidence (PARITY_RESULTS)
GUIDE.md                         step by step on Windows: web runs, logs, memory, LLM check, Android
dataset/<bug>/                   one bug: the report, the app versions, how the bug shows in the stored data
```

`results/gitea/memory/<journey>.json` is the memory: one readable JSON file per learned journey,
holding the web steps and the stored data before and after.

`.env` holds your LLM keys. It is read only by this tool, on this machine.

`.parity/secrets.json` holds the test server's API token. It is created by `bootstrap`, is
readable only by you, and is never sent anywhere except to the local test server and, during the
Android sign-in, to the LLM as part of that journey's goal. Use test accounts only.

## Adding a journey

1. Add a `[[journey]]` to `journeys.toml`: an id, a goal in plain words, and the probes to read.
2. If no existing probe reads the data the journey changes, add a `[probes.<name>]` to
   `service.toml` with the API path and the fields to keep.
3. Optionally add `expect` checks. They guard the reference: a web run that fails them is not used.
4. `./run.sh learn --journey <id>`, then `./run.sh test --journey <id>`.

Config files are checked strictly. An unknown key or a probe with the wrong arguments stops the
run with a message that names the file and the key.

## Known risks and limits

- **The Android half has run only on one emulator setup.** Expect to adjust details for others:
  timing, keyboard handling, and how GitNex labels its controls.
- **GitNex and plain HTTP.** The test server has no TLS. Whether GitNex accepts an `http://`
  server has not been verified. If it does not, the server needs a TLS certificate the emulator
  trusts.
- **Text input on Android** goes through `adb`, which can type printable ASCII on one line only.
  Other text is refused, not mistyped.
- **Only what the screen structure exposes is visible.** Content drawn on a canvas, or inside a
  web page embedded in the app, may be missing from the Android layout XML.
- **Only shared features can be compared.** Android-only features have no web reference.
- **Intended differences look like bugs.** The tool reports them as candidates; triage is manual.
- **One service so far.** Another service needs a bootstrap recipe like `src/parity/services/gitea.py`.
- **The LLM prompt has not been tuned.** Small models wander (extra steps, wrong buttons) and
  runs are not repeatable even at temperature 0. Use a pinned model for measurements.
