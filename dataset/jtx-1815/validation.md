# Validation: jtx-1815

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51463596037
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app and the website the right data.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | in parity-src, CREATED 2020-01-01T00:00:00Z | in parity-dst, CREATED reset to the time of the move |
| fixed-1 to fixed-3 | in parity-src, CREATED 2020-01-01T00:00:00Z | in parity-dst, CREATED 2020-01-01T00:00:00Z |
| second-route | in parity-src, CREATED 2020-01-01T00:00:00Z | in parity-dst, CREATED reset to the time of the move |
| website | in parity-src, CREATED 2020-01-01T00:00:00Z | in parity-dst, CREATED 2020-01-01T00:00:00Z |

Evidence: verdict.json in the crawl repository's folder of this case.

## Checked here on 2026-12-23
- By hand on the emulator: after the move the app shows today as the creation date, and 35 seconds later the server held the task in parity-dst with CREATED 20261224T011837Z in place of 20200101T000000Z.
- The crawl's 15 steps also change the title, the note, the date, the priority and a category. The report asks for none of that; the move itself takes six steps.
- The proof used DAVx5 4.4.3.2; here it is 4.5.9, the version the other calendar apps are tested with. The bug is the same.
