# Validation: openhab-3530

## Proof from the crawl repository
- Case: openhab-3530
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51330858503
- Date (UTC): 2026-12-23T12:40:29.769290+00:00
- Counts: {"buggy_wrong": "3/3", "fixed_right": "3/3", "website_right": true, "second_route_after": {"state": 0.90000004}}

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 | {"state": 0.0} | {"state": 0.90000004} |
| buggy-2 | {"state": 0.0} | {"state": 0.90000004} |
| buggy-3 | {"state": 0.0} | {"state": 0.90000004} |
| fixed-1 | {"state": 0.0} | {"state": 1.0} |
| fixed-2 | {"state": 0.0} | {"state": 1.0} |
| fixed-3 | {"state": 0.0} | {"state": 1.0} |
| second-route | {"state": 0.0} | {"state": 0.90000004} |
| website | {"state": 0.0} | {"state": 1.0} |

Evidence: verdict.json in the crawl repository's folder of this case; full screenshots/UI dumps in the workflow artifact linked from the run.

## Checked here on 2026-12-23
- The APK with the bug was downloaded; its size is the one the proof names, and its package and version are in apk-before.txt.
- The stored results of the proof agree with each other: the app with the bug was wrong in 3 of 3 runs, the fixed app and the website were right.
