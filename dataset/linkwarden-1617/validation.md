# Validation: linkwarden-1617

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51731503165
- The app with the bug stored the wrong data in 3 of 3 runs, the fixed app (3 of 3) and the website the right data. The second way (a long press on the link) was wrong too.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | Example Domain, Unorganized, no tags | Parity Linkwarden 1617, Reading Parity, no tags |
| fixed-1 to fixed-3 | the same | Parity Linkwarden 1617, Reading Parity, tag Nature |
| second-route | the same | Parity Linkwarden 1617, Reading Parity, no tags |
| website | no link (the website added it itself) | Parity Linkwarden 1617, Reading Parity, tag Nature |

Evidence: proof/verdict.json and proof/evidence.

## Checked here on 2026-12-28
- The APK with the bug has the size and the checksum that the proof names; aapt2 reads the package and the version from it. No app was run here.
- The server starts from nothing, after a reset too; the probe answers with the token and the sign-in page opens. (After one reset the first start was refused while the computer was busy; the recipe now tries for two minutes, and the start after that worked.)
- At the start the rule says no. The link saved over the API with its new name and without a tag: yes, but only after the clicks on Nature and Save were given to the rule; with the tag Nature: no.
- The rule needs the word Nature typed or tapped, and Save tapped. An agent that gives up on the tag before typing it is not counted by it.
- Not checked: the task on the website by hand or by an agent, and the names of the controls in the app.
