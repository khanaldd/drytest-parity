# Validation: owncloud-4222

## Proof from the crawl repository
- Case: owncloud-4222
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51378911394
- Date (UTC): 2026-12-23T16:47:45.177653+00:00
- Counts: {"buggy_wrong": "3/3", "fixed_right": "3/3", "website_right": true, "second_route_after": {"copy_present": false, "copy_path": "Archive 4222/parity-notes-copy"}}

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 | {"copy_present": false, "copy_path": "Archive 4222/parity-notes-copy"} | {"copy_present": false, "copy_path": "Archive 4222/parity-notes-copy"} |
| buggy-2 | {"copy_present": false, "copy_path": "Archive 4222/parity-notes-copy"} | {"copy_present": false, "copy_path": "Archive 4222/parity-notes-copy"} |
| buggy-3 | {"copy_present": false, "copy_path": "Archive 4222/parity-notes-copy"} | {"copy_present": false, "copy_path": "Archive 4222/parity-notes-copy"} |
| fixed-1 | {"copy_present": false, "copy_path": "Archive 4222/parity-notes-copy"} | {"copy_present": true, "copy_path": "Archive 4222/parity-notes-copy"} |
| fixed-2 | {"copy_present": false, "copy_path": "Archive 4222/parity-notes-copy"} | {"copy_present": true, "copy_path": "Archive 4222/parity-notes-copy"} |
| fixed-3 | {"copy_present": false, "copy_path": "Archive 4222/parity-notes-copy"} | {"copy_present": true, "copy_path": "Archive 4222/parity-notes-copy"} |
| second-route | {"copy_present": false, "copy_path": "Archive 4222/parity-notes-copy"} | {"copy_present": false, "copy_path": "Archive 4222/parity-notes-copy"} |
| website | {"copy_present": false, "copy_path": "Archive 4222/parity-notes-copy"} | {"copy_present": true, "copy_path": "Archive 4222/parity-notes-copy"} |

Evidence: verdict.json in the crawl repository's folder of this case; full screenshots/UI dumps in the workflow artifact linked from the run.

## Checked here on 2026-12-23
- The APK with the bug was downloaded; its size is the one the proof names, and its package and version are in apk-before.txt.
- The stored results of the proof agree with each other: the app with the bug was wrong in 3 of 3 runs, the fixed app and the website were right.
- By hand on the emulator: the file parity-notes was copied into its own folder and 'Keep both' chosen; the server had no second file.
- Its first run did not count: the account of that check by hand was still on the phone, because the tool did not install an app again that keeps an account in Android. A fresh run now removes the account with the app.
