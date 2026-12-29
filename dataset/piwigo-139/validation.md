# Validation: piwigo-139

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51789903035
- The app with the bug stored the wrong data in 3 of 3 runs, the fixed app (3 of 3) and the website the right data. The second way (the tags picked in the other order) was wrong too.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | no uploaded photo | one of the three tags |
| fixed-1 to fixed-3 | no uploaded photo | all three tags |
| second-route | no uploaded photo | one of the three tags |
| website | no uploaded photo | all three tags |

Evidence: proof/verdict.json and proof/evidence.

## Checked here on 2026-12-28
- The APK with the bug has the size and the checksum that the proof names; aapt2 reads the package and the version from it. No app was run here.
- The configuration loads, Docker Compose accepts the compose file, and the rule is a valid one. No server was started here.
- At the start and with three tags the rule says no; with one tag yes, but only after two clicks or entries whose name contains 'parity-tag'. Tested through the adapter's own code with made-up answers.
- The proof found that a photo sent with the visibility 'Unchanged' loses all its tags in every version of the app. The task therefore says who may see the photo; without that choice the rule does not count the run.
- Not checked: the task in the app and on the website, by hand or by an agent, and the names of the controls; this version on Android 37: the proof ran on Android 12 (API 31), and the fixed version crashed there on newer ones; the way through nginx in front of Piwigo; the proof used a small proxy of its own; whether the app names the tags so that the two clicks are seen.
