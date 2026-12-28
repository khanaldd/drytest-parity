# Validation: paperless-mobile-120

## Proof from the crawl repository
- Case: paperless-mobile-120
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51369677153
- Date (UTC): 2026-12-23T16:11:07.648556+00:00
- Counts: {"buggy_wrong": "3/3", "fixed_right": "3/3", "website_right": true, "second_route_after": {"title": "29"}}

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 | {"title": null} | {"title": "29"} |
| buggy-2 | {"title": null} | {"title": "29"} |
| buggy-3 | {"title": null} | {"title": "29"} |
| fixed-1 | {"title": null} | {"title": "Kassenbon_2023-02-23_05.29"} |
| fixed-2 | {"title": null} | {"title": "Kassenbon_2023-02-23_05.29"} |
| fixed-3 | {"title": null} | {"title": "Kassenbon_2023-02-23_05.29"} |
| second-route | {"title": null} | {"title": "29"} |
| website | {"title": null} | {"title": "Kassenbon_2023-02-23_05.29"} |

Evidence: verdict.json in the crawl repository's folder of this case; full screenshots/UI dumps in the workflow artifact linked from the run.

## Checked here on 2026-12-23
- The APK with the bug was downloaded; its size is the one the proof names, and its package and version are in apk-before.txt.
- The stored results of the proof agree with each other: the app with the bug was wrong in 3 of 3 runs, the fixed app and the website were right.
- By hand on the emulator, before the first run: Kassenbon_2023-02-23_05.29.pdf was uploaded from the phone; the app offered the title 29 and the server stored it under 29.
