# Validation: moememos-399

## Proof from the crawl repository
- Case: moememos-399
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51279531639
- Date (UTC): 2026-12-23T08:11:14.947058+00:00
- Counts: {"buggy_wrong": "3/3", "fixed_right": "3/3", "website_right": true, "second_route_after": {"total": 2, "unlinked": 1}}

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 | {"total": 0, "unlinked": 0} | {"total": 2, "unlinked": 1} |
| buggy-2 | {"total": 0, "unlinked": 0} | {"total": 2, "unlinked": 1} |
| buggy-3 | {"total": 0, "unlinked": 0} | {"total": 2, "unlinked": 1} |
| fixed-1 | {"total": 0, "unlinked": 0} | {"total": 1, "unlinked": 0} |
| fixed-2 | {"total": 0, "unlinked": 0} | {"total": 1, "unlinked": 0} |
| fixed-3 | {"total": 0, "unlinked": 0} | {"total": 1, "unlinked": 0} |
| second-route | {"total": 0, "unlinked": 0} | {"total": 2, "unlinked": 1} |
| website | {"total": 0, "unlinked": 0} | {"total": 1, "unlinked": 0} |

Evidence: verdict.json in the crawl repository's folder of this case; full screenshots/UI dumps in the workflow artifact linked from the run.

## Checked here on 2026-12-23
- The APK with the bug was downloaded; its size is the one the proof names, and its package and version are in apk-before.txt.
- The stored results of the proof agree with each other: the app with the bug was wrong in 3 of 3 runs, the fixed app and the website were right.
