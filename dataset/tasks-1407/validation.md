# Validation: tasks-1407

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51759910610
- The app with the bug stored the copied subtasks without a parent in 3 of 3 runs and on a second way, the fixed app and the
  website with the copied task as parent. The proof put the task and its subtasks on the server first; here they are made in the task.
- The proof waited until the copy had synced before it moved it: moved at once, the subtasks had no parent with the fixed app either
  (a note in its script).

Evidence: proof/verdict.json and proof/evidence/.

## Checked here on 2026-12-28
- The APK with the bug: package, version code, target SDK, size and checksum are those of the proof.
- Offline: the config loads, the rule parses, and it says yes to two loose subtasks in List 2, no to one and to none.

## Not checked here
- The server was never started: not the account, not the lists, not the adapter, not the website.
- The version of the Tasks web app is ours (0.18.1); the proof did not note its own.
- No run of the app.
