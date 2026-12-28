# Validation: shiori-49

## Proof from the crawl repository
- Case: shiori-49
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51343132155
- Date (UTC): 2026-12-23T14:02:40.845437+00:00
- Counts: {"buggy_wrong": "3/3", "fixed_right": "3/3", "website_right": true, "second_route_after": {"hasArchive": false, "present": true}}

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 | {"hasArchive": null, "present": false} | {"hasArchive": false, "present": true} |
| buggy-2 | {"hasArchive": null, "present": false} | {"hasArchive": false, "present": true} |
| buggy-3 | {"hasArchive": null, "present": false} | {"hasArchive": false, "present": true} |
| fixed-1 | {"hasArchive": null, "present": false} | {"hasArchive": true, "present": true} |
| fixed-2 | {"hasArchive": null, "present": false} | {"hasArchive": true, "present": true} |
| fixed-3 | {"hasArchive": null, "present": false} | {"hasArchive": true, "present": true} |
| second-route | {"hasArchive": null, "present": false} | {"hasArchive": false, "present": true} |
| website | {"hasArchive": null, "present": false} | {"hasArchive": true, "present": true} |

Evidence: verdict.json in the crawl repository's folder of this case; full screenshots/UI dumps in the workflow artifact linked from the run.

## Checked here on 2026-12-23
- The APK with the bug was downloaded; its size is the one the proof names, and its package and version are in apk-before.txt.
- The stored results of the proof agree with each other: the app with the bug was wrong in 3 of 3 runs, the fixed app and the website were right.
- By hand on the emulator, before the first run: 'Create archive' was turned on in the app and a page saved; the app asked for an archive and the server had none. Five right saves over the website's own request had theirs after 0.3 to 5.3 seconds, so a missing one counts after 10.
- The maintainer's closing comment (why it happened) is not in bug-report.txt: the agents get what the reporter wrote. It is on the issue's page.
