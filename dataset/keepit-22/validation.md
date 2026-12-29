# Validation: keepit-22

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51780895090
- The app with the bug stored the wrong data in 3 of 3 runs, the fixed app (3 of 3) and the website the right data. The second way (the title typed after the paste) was wrong too. The proof's bug.md and validation.md still say 'NOT PROVEN'; its verdict.json, which is newer, says PROVEN.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | no checklist | one item |
| fixed-1 to fixed-3 | no checklist | three items |
| second-route | no checklist | one item |
| website | no checklist | three items |

Evidence: proof/verdict.json and proof/evidence.

## Checked here on 2026-12-28
- The APK with the bug has the size that the proof names (it names no checksum); aapt2 reads the package and the version from it. No app was run here.
- The configuration loads, Docker Compose accepts the compose file, and the rule is a valid one. No server was started here.
- At the start, with three items, with an empty checklist and with the three lines in a plain note the rule says no; with one item that holds the lines with their line breaks yes; with one item typed on one line no. Tested through the adapter's own code with made-up answers.
- The report names the website as well (0.9.2). The server here is 1.0.0, in which the website is fixed.
- Not checked: the task in the app and on the website, by hand or by an agent, and the names of the controls; the way to paste: the tool has no copy and paste. On the phone it writes a text of several lines into a field in one go, which should reach the app like a paste; this was not tried. On the website it cannot paste several lines into a one-line field, so the agent has to add the items one by one; the account's password, which the recipe writes into keepIT's database because keepIT refuses a new password without a symbol.
