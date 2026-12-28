# Validation: paperless-mobile-303

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51481971492
- The app with the bug stored the wrong data in 3 of 3 runs, the fixed app and the website the right data. The way matters: the button "All seen" of the same app keeps the owner; the report names the swipe.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 (swipe) | owner: the account | no owner |
| fixed-1 to fixed-3 (swipe) | owner: the account | owner: the account |
| second-route ("All seen") | owner: the account | owner: the account |
| website | owner: the account | owner: the account |

Evidence: verdict.json in the crawl repository's folder of this case.

## Checked here on 2026-12-23
- By hand on the emulator (Android 17): the document was uploaded in the app; the server stored it with owner 3 (tester) and the inbox tag. After the swipe to the left the app said "Document removed from inbox.", and the server held it without the tag and without an owner.
- The report's five steps take about twelve here, connecting included. The crawl's 16 steps also give the document a correspondent, a type and a tag, which the report does not ask for; there the document is on the server before the run, here the report's first step, the upload, is part of it.
- The app takes the server address only after Enter; "Sign In" stays off until then.
- In Android's file window each file has a small second control that opens a preview in another app. The row itself picks the file.
