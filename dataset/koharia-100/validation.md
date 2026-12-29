# Validation: koharia-100

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51766842887
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app (3 of 3) and the website the right data.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | no progress for volume two | no progress for volume two |
| fixed-1 to fixed-3 | the same | volume two at page 4 or later (5) |
| second-route | the same | no progress for volume two |
| website | the same | volume two at page 4 |

Evidence: proof/verdict.json and proof/evidence.

## Checked here on 2026-12-28 (offline: no server, no app and no website was started)
- The APK with the bug has the size and the checksum that the proof names; aapt2 reads the package and the version from it.
- The rule on data shaped like the adapter's answer: yes for the second volume read to page 4 and without progress; no for the second volume at page 4, for the empty start, inside volume one, at the first two pages of volume two, and without the choice of Long Strip.
- The app's source at 0.5.0 (read on GitHub, in a summary): it loads the shown page and the one after it, so page 4 is sent when page 3 is shown.

## Not checked
- The server's start with this recipe, the probes on a running server, the app's first screen, and the task by hand or by an agent, in the app and on the website.
- The app sends a book's progress at its last page and when the reader is left. Between page 3 of volume two and the moment the reader is left, a correct app may look the same as the one with the bug; the rule can then say yes one or two steps before the reader is left. The tests run the app with the bug only.
- Komga's log of answered requests is switched on by Spring Boot's settings for Tomcat; this was not tried on a running server. If Komga does not write it, the adapter answers with an error and the server's set-up stops with a message.
- At its first start the app leads through a welcome with a folder to choose for its files, and may show a window about a new version.
