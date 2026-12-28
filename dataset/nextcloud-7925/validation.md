# Validation: nextcloud-7925

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51467504485
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app and the website the right data.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | no share | a share of "/ParityA7925" |
| fixed-1 to fixed-3 | no share | a share of "/ParityA7925/ParityB7925" |
| second-route | no share | a share of "/ParityA7925" |
| website | no share | a share of "/ParityA7925/ParityB7925" |

Evidence: verdict.json and the screenshots in the crawl repository's folder of this case.

## Checked here on 2026-12-23
- The app has the checksum of the file the crawl's proof used.
- By hand on the emulator, 20 steps with connecting: a folder "Beta T1" inside "Alpha T1" was shared with an e-mail address from its own share page; the server stored a share of "/Alpha T1".
- The same share made over the server's API opens "/Alpha T1/Beta T1", which the rule does not take for the bug.
- The rule reads the depth of the shared folder. A run that shares a folder of the first level on purpose would look the same, so the two app runs are read by hand.
