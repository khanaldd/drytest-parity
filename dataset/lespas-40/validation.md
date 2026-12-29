# Validation: lespas-40

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51771562928
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app (3 of 3) and the website the right data.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | the first picture | the first picture; the second one is gone |
| fixed-1 to fixed-3 | the first picture | both pictures |
| second-route | the first picture | the first picture; the second one is gone |
| website | both pictures | both pictures |

Evidence: proof/verdict.json and proof/evidence.

## Checked here on 2026-12-28 (offline: no server, no app and no website was started)
- The APK with the bug has the size and the checksum that the proof names; aapt2 reads the package and the version from it.
- The adapter's bookkeeping was fed with the stages of the task as lists of stored pictures. The rule: yes when the second picture is gone and the first one lies in its folder; no for both pictures kept, for the empty start, after hiding, with both albums there, for a renamed album and for an album deleted by hand.
- The words Hide and Unhide are in the app's own texts (read with aapt2). The plus button asks Android for files of any kind (source at 2.4.5, read on GitHub in a summary).

## Not checked
- The server's start with this recipe, the probes on a running server, the app's first screen, and the task by hand or by an agent, in the app and on the website.
- In the proof the script put the second album on the server while the app was closed. Here the agent makes it in the app, as the report says. That 2.4.5 lets an album be made with the name of a hidden one was not tried.
- The adapter reads the account every 4 seconds. A picture that was stored and gone within that time would not be noticed.
- The sign-in page has https:// in front of the address; a tap on it changes it to http:// (the proof did this).
