# Validation: tempus-969

## Proof from the crawl repository
- Case: tempus-969
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51368606682
- Date (UTC): 2026-12-23T16:07:01.734564+00:00
- Counts: {"buggy_wrong": "3/3", "fixed_right": "3/3", "website_right": true, "second_route_after": {"public": false, "tracks": ["Parity Track 1", "Parity Track 2", "Parity Track 3"]}}

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 | {"public": true, "tracks": ["Parity Track 1"]} | {"public": false, "tracks": ["Parity Track 1", "Parity Track 2", "Parity Track 3"]} |
| buggy-2 | {"public": true, "tracks": ["Parity Track 1"]} | {"public": false, "tracks": ["Parity Track 1", "Parity Track 2", "Parity Track 3"]} |
| buggy-3 | {"public": true, "tracks": ["Parity Track 1"]} | {"public": false, "tracks": ["Parity Track 1", "Parity Track 2", "Parity Track 3"]} |
| fixed-1 | {"public": true, "tracks": ["Parity Track 1"]} | {"public": true, "tracks": ["Parity Track 1", "Parity Track 2", "Parity Track 3"]} |
| fixed-2 | {"public": true, "tracks": ["Parity Track 1"]} | {"public": true, "tracks": ["Parity Track 1", "Parity Track 2", "Parity Track 3"]} |
| fixed-3 | {"public": true, "tracks": ["Parity Track 1"]} | {"public": true, "tracks": ["Parity Track 1", "Parity Track 2", "Parity Track 3"]} |
| second-route | {"public": true, "tracks": ["Parity Track 1"]} | {"public": false, "tracks": ["Parity Track 1", "Parity Track 2", "Parity Track 3"]} |
| website | {"public": true, "tracks": ["Parity Track 1"]} | {"public": true, "tracks": ["Parity Track 1", "Parity Track 2", "Parity Track 3"]} |

Evidence: verdict.json in the crawl repository's folder of this case; full screenshots/UI dumps in the workflow artifact linked from the run.

## Checked here on 2026-12-23
- The APK with the bug was downloaded; its size is the one the proof names, and its package and version are in apk-before.txt.
- The stored results of the proof agree with each other: the app with the bug was wrong in 3 of 3 runs, the fixed app and the website were right.
- By hand on the emulator (Android 17) with the test's own tool, 14 steps with connecting: after 'Parity Track 2' was added to the public playlist, the server held two songs and the playlist was private.
