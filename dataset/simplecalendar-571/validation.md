# Validation: simplecalendar-571

## Proof from the proving repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51730293759
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app and the website the right data.

| run | what the server held after it |
|---|---|
| buggy-1 to buggy-3 | Event A in Red |
| fixed-1 to fixed-3 | Event A in Green |
| second-route | Event A in Red |
| website | Event A in Green |

Evidence: proof/ (validation.md, verdict.json, evidence/).

## Checked here on 2026-12-28
- The APK with the bug: size, SHA-256, package and version (aapt2) are those in apk-before.txt.
- The server starts, was reset once and started again; the probes answer with the token and the website's sign-in page opens. The server with the data of this check was deleted afterwards.
- The rule in signature.json, on data written to the server over CalDAV and read by the tool's own probes: with Event A in Green, with A in Green and B in Red (the right end), and with A gone from Green but not yet in Red the rule says no; with both in Red it says yes. On the start it says no. The steps in the app were made up for this check.

## Not checked
- No run on the emulator and no website run was made: nobody has yet seen the bug with this configuration.
- The two calendars are named under `task_lists` in [android.caldav], because `calendar` takes only one. That key was made for task apps; that it also sets up two calendars was read in the code, not tried on the emulator.
- The app targets Android 8.1: whether the emulator shows its notice about an app made for an older version was not looked at.
- The proof used DAVx5 4.4.3.2; here it is 4.5.9, which the other calendar bugs use.
