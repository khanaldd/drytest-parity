# Validation: davx5-3159

## Proof from the proving repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51775893989
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app and the website the right data.

| run | what the server held after it |
|---|---|
| buggy-1 to buggy-3 | 2027-01-19 19:00 to 20:00 |
| fixed-1 to fixed-3 | 2027-01-19 18:00 to 19:00 |
| second-route | 2027-01-19 19:00 to 2027-01-20 08:00 |
| website | 2027-01-19 18:00 to 19:00 |

Evidence: proof/ (validation.md, verdict.json, evidence/).

## Checked here on 2026-12-28
- The APK with the bug: size, SHA-256, package and version (aapt2) are those in apk-before.txt.
- The server starts, was reset once and started again; the probes answer with the token and the website's sign-in page opens. The server with the data of this check was deleted afterwards.
- The rule in signature.json, on data written to the server over CalDAV and read by the tool's own probes: with an event from 18:00 to 19:00 in America/Costa_Rica the rule says no, with the same event from 19:00 to 20:00 yes. On the start it says no. The steps in the app were made up for this check.

## Not checked
- No run on the emulator and no website run was made: nobody has yet seen the bug with this configuration.
- The run is done in Etar and the bug is in the helper app. `--apk after` cannot test the fixed DAVx5: the tool swaps only the app it drives.
- That the phone setup gets through the screens of DAVx5 4.5.22 was not tried; the labels it presses are all in that APK.
- The proof entered 2027-01-19, because the report's day, 2026-12-19, is past; a past day was not tried in the app.
- The rule goes by the report's hours. An event that was really made from 19:00 to 20:00 would look the same, and one made at other hours is not seen.
