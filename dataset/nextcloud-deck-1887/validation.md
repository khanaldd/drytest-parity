# Validation: nextcloud-deck-1887

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51463238580
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app and the website the right data.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | {"color": "FF5733"} | {"color": null} |
| fixed-1 to fixed-3 | {"color": "FF5733"} | {"color": "FF5733"} |
| second-route | {"color": "FF5733"} | {"color": null} |
| website | {"color": "FF5733"} | {"color": "FF5733"} |

Evidence: verdict.json in the crawl repository's folder of this case.

## Checked here on 2026-12-23
- By hand on the emulator: only the title was changed, and the server's colour FF5733 was gone at once.
- The crawl's 12 steps also change the description, a date and a label. The report asks for one field; with choosing the account that takes seven steps.
- Every new account also has Deck's own board 'Welcome to Nextcloud Deck!'; the probes leave it out.
