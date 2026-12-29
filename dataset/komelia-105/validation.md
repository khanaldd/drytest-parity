# Validation: komelia-105

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51771310606
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app (3 of 3) and the website the right data.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | no progress for volume two | no progress for volume two |
| fixed-1 to fixed-3 | the same | volume two at page 1, in progress |
| second-route | the same | no progress for volume two |
| website | the same | volume two at page 1, in progress |

Evidence: proof/verdict.json (proof/validation.md is older and still says 'not yet run').

## Checked here on 2026-12-28 (offline: no server, no app and no website was started)
- The APK with the bug has the size and the checksum that the proof names; aapt2 reads the package and the version from it.
- The rule on data shaped like the adapter's answer: yes for volume one read, volume two opened and without progress; no for volume two at page 1, for the empty start, inside volume one, on its last page, and on the page that says the book has ended.
- The app's source at 0.18.1 (read on GitHub, in a summary): it loads pictures of the open book only, one spread before and after, so a page of volume two is not sent before volume two is opened; progress is sent only when the page index changes.

## Not checked
- The server's start with this recipe, the probes on a running server, the app's first screen, and the task by hand or by an agent, in the app and on the website.
- Komga's log of answered requests is switched on by Spring Boot's settings for Tomcat; this was not tried on a running server. If Komga does not write it, the adapter answers with an error and the server's set-up stops with a message.
- An agent that only opens volume one at page 1 and leaves has the report's first sentence before it, but the rule waits for the report's example (volume one read, volume two opened).
- Komelia may show a window about a new version at its first start (the proof closed one).
