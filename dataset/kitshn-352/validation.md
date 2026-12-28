# Validation: kitshn-352

## Proof from the crawl repository
- Case: kitshn-352
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51336637711
- Date (UTC): 2026-12-23T13:28:17.718454+00:00
- Counts: {"buggy_wrong": "3/3", "fixed_right": "3/3", "website_right": true, "second_route_after": {"shopping_entries_include": ["salt", "water"]}}

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 | {"shopping_entries": []} | {"shopping_entries_include": ["salt", "water"]} |
| buggy-2 | {"shopping_entries": []} | {"shopping_entries_include": ["salt", "water"]} |
| buggy-3 | {"shopping_entries": []} | {"shopping_entries_include": ["salt", "water"]} |
| fixed-1 | {"shopping_entries": []} | {"shopping_entries_exclude": ["salt", "water"]} |
| fixed-2 | {"shopping_entries": []} | {"shopping_entries_exclude": ["salt", "water"]} |
| fixed-3 | {"shopping_entries": []} | {"shopping_entries_exclude": ["salt", "water"]} |
| second-route | {"shopping_entries": []} | {"shopping_entries_include": ["salt", "water"]} |
| website | {"shopping_entries": []} | {"shopping_entries_exclude": ["salt", "water"]} |

Evidence: verdict.json in the crawl repository's folder of this case; full screenshots/UI dumps in the workflow artifact linked from the run.

## Checked here on 2026-12-23
- The APK with the bug was downloaded; its size is the one the proof names, and its package and version are in apk-before.txt.
- The stored results of the proof agree with each other: the app with the bug was wrong in 3 of 3 runs, the fixed app and the website were right.
