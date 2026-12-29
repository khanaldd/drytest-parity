# Validation: opentasks-923

## Proof from the proving repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51778632396
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app and the website the right data.

| run | what the server held after it |
|---|---|
| buggy-1 to buggy-3 | start 19:00, completed 22:00 for an entered 20:00 (Berlin, July) |
| fixed-1 to fixed-3 | completed 20:00 |
| second-route | completed 22:00 |
| website | completed 20:00 |

Evidence: proof/ (validation.md, verdict.json, evidence/).

## Checked here on 2026-12-28
- The APK with the bug: size, SHA-256, package and version (aapt2) are those in apk-before.txt.
- Offline only: the configuration, the rule and the compose file load. The rule was tried on CalDAV answers written by hand, read by this folder's adapter and the tool's own reading of a probe: with a start of 13:25 and no completion time, and with a completion at 13:30, the rule says no; with 13:30Z (14:30 in Berlin in winter) yes. The steps in the app were made up for this check.

## Not checked
- No run on the emulator and no website run was made: nobody has yet seen the bug with this configuration.
- The server was never tested: the recipe (the add-on, what is made at the start), the sign-in page and the probes on a real server are untried.
- In the proof the app, buggy and fixed, stopped when a saved task was opened again. The list has a colour here because of that; whether it helps was not tried. A stop before the upload ends the run without a verdict.
- The proof used 19:00 and 20:00 in July (two hours off). The report's 13:25 and 13:30 in winter (one hour off) were not tried in the app.
- An agent that sets Due instead of Completed does not see the bug.
- The website's date fields drop typed text (proof): the web agent has to use the clock and calendar pop-ups.
