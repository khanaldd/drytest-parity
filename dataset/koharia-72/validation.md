# Validation: koharia-72

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51821772051
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app (3 of 3) and the website the right data.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | read, page 6 | read, page 6 |
| fixed-1 to fixed-3 | read, page 6 | no progress |
| second-route | read, page 6 | read, page 6 |
| website | read, page 6 | no progress |

Evidence: proof/verdict.json and proof/evidence.

## Checked here on 2026-12-28 (offline: no server, no app and no website was started)
- The APK with the bug has the size and the checksum that the proof names; aapt2 reads the package and the version from it.
- The rule on data shaped like Komga's answer, with the tool's own reading of the probe: yes for a book still read after Mark as unread; no for a book without progress, and no before Mark as unread, when the book is read as well.
- The words 'Mark as unread' are in the app's own texts (read with aapt2).

## Not checked
- The server's start with this recipe, the probes on a running server, the app's first screen, and the task by hand or by an agent, in the app and on the website.
- The server holds the same data before the task and after the bug; only the tap on Mark as unread tells them apart. The tool reads once more after 3 seconds; a correct app that sends the change later than that would be taken for the bug. The tests run the app with the bug only.
- At its first start the app leads through a welcome with a folder to choose for its files, and may show a window about a new version (the proof closed one).
