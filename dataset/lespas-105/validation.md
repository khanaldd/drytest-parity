# Validation: lespas-105

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51493641388
- The app with the bug stored the wrong names in 3 of 3 runs and on a second way, the fixed app and the website the right ones.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | no picture | five pictures with numbers for names |
| fixed-1 to fixed-3 | no picture | 20230128_120001.jpg to 20230128_120005.jpg |
| second-route | no picture | five pictures with numbers for names |
| website | no picture | 20230128_120001.jpg to 20230128_120005.jpg |

Evidence: verdict.json and the screenshots in the crawl repository's folder of this case.

## Checked here on 2026-12-23
- The app has the size of the crawl's record; the record names no checksum. The server image is pinned by the digest of its tag.
- By hand on the emulator (Android 17) with the test's own tool, 18 steps with connecting: five photos added to a new remote album were stored as 201.jpg to 205.jpg, the numbers of Android's picture list.
- Here the five photos are small drawn pictures with the date their names say; the crawl used grey ones. Android's photo window names them by that date, not by their file names, so the agents are told the date.
- Other pictures of earlier tests are on the phone too, the same ones for both app runs.
