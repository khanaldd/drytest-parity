# Validation: etar-1904

## Proof from the proving repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51715324106
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app and the website the right data.

| run | what the server held after it |
|---|---|
| buggy-1 to buggy-3 | 2026-08-19 for the selected 2026-08-20 |
| fixed-1 to fixed-3 | 2026-08-20 |
| second-route | 2026-08-19 |
| website | 2026-08-20 |

Evidence: proof/ (validation.md, verdict.json, evidence/).

## Checked here on 2026-12-28
- The APK with the bug: size, SHA-256, package and version (aapt2) are those in apk-before.txt.
- Offline only: the configuration, the rule and the compose file load. The rule was tried on CalDAV answers written by hand, read by this folder's adapter and the tool's own reading of a probe: with an event on the fifth day after today the rule says no, with one on the fourth day yes. The steps in the app were made up for this check.

## Not checked
- No run on the emulator and no website run was made: nobody has yet seen the bug with this configuration.
- The server was never tested: the recipe (the add-on, what is made at the start), the sign-in page and the probes on a real server are untried.
- The day is given with the sign-in, for both agents: the server stores only the day that was saved, so the rule must know which one was to be selected.
- An agent that sees the wrong day in the form and selects another one to make up for it stores the right day.
- The proof used DAVx5 4.4.3.2; here it is 4.5.9, which the other calendar bugs use.
