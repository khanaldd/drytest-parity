# Validation: fluffychat-3997

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51794435344
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app (3 of 3) and the website the right data.

| arm | after |
|---|---|
| app with the bug | the forwarded copy with the relation m.thread |
| fixed app, website | the forwarded copy without a relation |

Evidence: proof/verdict.json and proof/validation.md.

## Checked here on 2026-12-28
- The APK with the bug has the size of the proof's file; its checksum, package, version and target SDK are in apk-before.txt.
- The server starts from nothing, is reset and starts again; the room then holds one message and one answer in its thread.
- The rule on the live server: no at the start; no after an own answer in the thread; no after a copy outside the thread; yes after a copy with the thread's relation.
- A script signed in to the website and forwarded the message from the thread to the same room: the copy has no relation, and the rule says no.

## Not checked here
- The app was not started here, and no agent has run on the app or the website.
- The adapter knows a forwarded message by its text: the same words, typed into the thread by hand, would count as a copy too.
