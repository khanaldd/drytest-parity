# Validation: findroid-406

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51767652586
- The app with the bug stored the wrong data in 3 of 3 runs, the fixed app (3 of 3) and the website the right data. The second way (the phone in airplane mode) gave no result in this run: the sync never came.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | not watched, no place | watched, and a place to go on from (300 s) |
| fixed-1 to fixed-3 | not watched, no place | watched, no place |
| second-route | not watched, no place | not watched, no place |
| website (marked as played) | not watched, no place | watched, no place |

Evidence: proof/verdict.json and proof/evidence.

## Checked here on 2026-12-28
- The APK with the bug has the size and the checksum that the proof names; aapt2 reads the package and the version from it. No app was run here.
- The server started from nothing once: the account, the library and the film of 60 minutes were there, the probe answered with the token and the web page opened. It was reset afterwards; a second start was not tried. The computer had to be freed, so the server checks go on in GitHub Actions.
- On the server: at the start, and with the film watched and its playback ended (what the fixed app does): the rule says no.
- On made-up data: watched with a place of 300 s, after Offline Mode was turned on and off again: yes. Before it was turned off, or with the film not yet watched: no.
- Not checked: that the server gets this place by itself after the app's sync. The try was broken off after less than three minutes, when the place was still 0. The proof waited 660 s after the sync; the tool waits at most 600 s after the run (bug_wait_s), so a run could end too early.
- Not checked: whether the browser of the website agent can play the film, and the names of the switches in the app (the rule needs a tap on 'Offline Mode', then on 'Go online' or 'Offline Mode').
