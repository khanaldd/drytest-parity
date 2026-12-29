# Validation: linkwarden-1621

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51724324443
- The app with the bug stored the wrong data in 3 of 3 runs, the fixed app (3 of 3) and the website the right data. The second way (Android's share sheet) was wrong too.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | A once | A twice, and B once after a second try |
| fixed-1 to fixed-3 | A once | A once, B once |
| second-route | A once | A twice, B once |
| website | A once | A once, B once |

Evidence: proof/verdict.json and proof/evidence.

## Checked here on 2026-12-28
- The APK with the bug has the size and the checksum that the proof names; aapt2 reads the package and the version from it. No app was run here.
- The server was never started here. The computer had to be freed, so the server checks go on in GitHub Actions. The compose file is valid, and config and rule load.
- On made-up data: no link, A once, A and B once each, and B twice: the rule says no. A twice, with or without B: yes.
- Unlike in the proof, nothing is saved before the run and the second link is not organised afterwards: the task is only the two shares.

## Not runnable yet: what the tool lacks for the app
1. `src/parity/drivers/android.py`, `_check_owner`: any app in front other than the tested one ends the run ("APK isolation failed"). It would have to allow com.android.chrome and the share sheet (com.android.intentresolver) for a site that asks for it, as it allows the file picker.
2. The agent has no action to go to the home screen or to open a page in Chrome (`open_link` opens an address only in the tested app, and only at the start). One is needed for each of the two pages.
3. Nothing ends the app in the background and keeps its task. The bug needs that: the proof did Home and `am kill app.linkwarden` between the two shares. `restart_app` uses `am force-stop` and an emptied task, which does not leave the first share behind.
4. `src/parity/prompts.py` tells the agent to stay in this application and not to switch to a browser.
5. Not looked at: whether Chrome on the emulator is there, shows its first-run questions, and reaches example.com.
