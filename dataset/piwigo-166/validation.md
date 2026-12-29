# Validation: piwigo-166

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51768595633
- The app with the bug stored the wrong data in 3 of 3 runs, the fixed app (3 of 3) and the website the right data. The second way (only a title typed in) was wrong too.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | no date or place | no date or place |
| fixed-1 to fixed-3 | not the same in every run (a photo of the run before) | the date and the place of the file |
| second-route | a photo of the run before | no date or place |
| website | no date or place | the date and the place of the file |

Evidence: proof/verdict.json and proof/evidence.

## Checked here on 2026-12-28
- The APK with the bug has the size and the checksum that the proof names; aapt2 reads the package and the version from it. No app was run here.
- The configuration loads, Docker Compose accepts the compose file, and the rule is a valid one. No server was started here.
- At the start (one photo with a date) and with the date of the file the rule says no; with a photo without a date yes. Tested through the adapter's own code with made-up answers.
- The app has a setting, Strip Private Metadata, which would take the data away on purpose. It was off by default in the proof; an agent that switches it on would be counted by the rule.
- Not checked: the task in the app and on the website, by hand or by an agent, and the names of the controls; whether Piwigo reads the two test photos' data (the recipe stops if it does not read the first one's); the app's way of picking a photo on Android 37.
