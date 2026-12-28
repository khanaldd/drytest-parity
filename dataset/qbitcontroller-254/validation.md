# Validation: qbitcontroller-254

## Proof from the crawl repository
- Case: qbitcontroller-254 (16 actions after the sign-in in the crawl's own goal)
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51415056531
- Date (UTC): 2026-12-23
- Counts: {"buggy_wrong": "3/3", "fixed_right": "3/3", "website_right": true, "second_route_after": {"layout": null, "present": true}}

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 | {"layout": null, "present": false} | {"layout": null, "present": true} |
| buggy-2 | {"layout": null, "present": false} | {"layout": null, "present": true} |
| buggy-3 | {"layout": null, "present": false} | {"layout": null, "present": true} |
| fixed-1 | {"layout": null, "present": false} | {"layout": "NoSubfolder", "present": true} |
| fixed-2 | {"layout": null, "present": false} | {"layout": "NoSubfolder", "present": true} |
| fixed-3 | {"layout": null, "present": false} | {"layout": "NoSubfolder", "present": true} |
| second-route | {"layout": null, "present": false} | {"layout": null, "present": true} |
| website | {"layout": null, "present": false} | {"layout": "NoSubfolder", "present": true} |

Evidence: verdict.json in the crawl repository's folder of this case; full screenshots/UI dumps in the workflow artifact linked from the run.

## Checked here on 2026-12-23
- The APK with the bug was downloaded; its size and SHA-256 are those of the proof, and its package and version are in apk-before.txt.
- The stored results of the proof agree with each other: the app with the bug was wrong in 3 of 3 runs and on a second way, the fixed app and the website were right.
