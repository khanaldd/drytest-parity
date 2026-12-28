# Validation: vicu-98

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51456807332
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app and the website the right data.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | {"due_offset_days": null, "due_time": null} | {"due_offset_days": 1, "due_time": null} |
| fixed-1 to fixed-3 | {"due_offset_days": null, "due_time": null} | {"due_offset_days": 1, "due_time": "13:05"} |
| second-route | {"due_offset_days": null, "due_time": null} | {"due_offset_days": 1, "due_time": null} |
| website | {"due_offset_days": null, "due_time": null} | {"due_offset_days": 1, "due_time": "13:05"} |

Evidence: verdict.json in the crawl repository's folder of this case.

## Checked here on 2026-12-23
- The APK with the bug came from the crawl repository; its size and checksum are those GitHub names for the release file.
- By hand on the emulator: a task due tomorrow at 1:00 PM was stored as 18:00Z (1:00 PM in New York). After the time was changed by hand to 1:05 PM the server held 04:59:59Z, the end of that day.
- The app clears the time only for the field's own spelling, a day word with a date and a time ("Tomorrow, Dec 24, 1:05 PM"), which is what someone gets who edits the field. "Dec 24, 1:05 PM" and "tomorrow 1:05 pm" keep the time. An agent that writes the time in such a way does not see the bug.
- The app keeps a finished task of its own on the server ("Vicu preferences"); it has no due date.
