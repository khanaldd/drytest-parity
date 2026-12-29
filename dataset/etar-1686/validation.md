# Validation: etar-1686

## Proof from the proving repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51757114764
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app and the website the right data.

| run | what the server held after it |
|---|---|
| buggy-1 to buggy-3 | the event is in Personal |
| fixed-1 to fixed-3 | no event on the server |
| second-route | the event is in Personal |
| website | the event stays in its calendar |

Evidence: proof/ (validation.md, verdict.json, evidence/).

## Checked here on 2026-12-28
- The APK with the bug: size, SHA-256, package and version (aapt2) are those in apk-before.txt.
- The server starts, was reset once and started again; the probes answer with the token and the website's sign-in page opens. The server with the data of this check was deleted afterwards.
- The rule in signature.json, on data written to the server over CalDAV and read by the tool's own probes: with the yearly event in a second calendar Offline (the right end on the website) and with nothing on the server (the right end in the app) the rule says no, with the event in Personal after the edit yes. On the start it says no. The steps in the app were made up for this check.

## Not checked
- No run on the emulator and no website run was made: nobody has yet seen the bug with this configuration.
- The proof used a weekly event: its script could not choose 'yearly'. The report's yearly event was not proven in the app.
- The offline calendar has to be made in the run, in the app's settings; that was not tried.
- The website has no offline calendars: there a second calendar takes its place.
