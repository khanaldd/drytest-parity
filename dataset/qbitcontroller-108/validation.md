# Validation: qbitcontroller-108

## Proof from the crawl repository
- Case: qbitcontroller-108
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51340119715
- Date (UTC): 2026-12-23T13:33:34.022274+00:00
- Counts: {"buggy_wrong": "3/3", "fixed_right": "3/3", "website_right": true, "second_route_after": {"auto_tmm": false, "save_path": "/downloads"}}

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 | {"auto_tmm": null, "save_path": null} | {"auto_tmm": false, "save_path": "/downloads"} |
| buggy-2 | {"auto_tmm": null, "save_path": null} | {"auto_tmm": false, "save_path": "/downloads"} |
| buggy-3 | {"auto_tmm": null, "save_path": null} | {"auto_tmm": false, "save_path": "/downloads"} |
| fixed-1 | {"auto_tmm": null, "save_path": null} | {"auto_tmm": true, "save_path": "/downloads/parity-cat"} |
| fixed-2 | {"auto_tmm": null, "save_path": null} | {"auto_tmm": true, "save_path": "/downloads/parity-cat"} |
| fixed-3 | {"auto_tmm": null, "save_path": null} | {"auto_tmm": true, "save_path": "/downloads/parity-cat"} |
| second-route | {"auto_tmm": null, "save_path": null} | {"auto_tmm": false, "save_path": "/downloads"} |
| website | {"auto_tmm": null, "save_path": null} | {"auto_tmm": true, "save_path": "/downloads/parity-cat"} |

Evidence: verdict.json in the crawl repository's folder of this case; full screenshots/UI dumps in the workflow artifact linked from the run.

## Checked here on 2026-12-23
- The APK with the bug was downloaded; its size is the one the proof names, and its package and version are in apk-before.txt.
- The stored results of the proof agree with each other: the app with the bug was wrong in 3 of 3 runs, the fixed app and the website were right.
