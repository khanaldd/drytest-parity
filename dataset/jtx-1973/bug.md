# jtx Board #1973: the app closes when a location contains an apostrophe

- Report:         https://github.com/TechbeeAT/jtxBoard/issues/1973 (2025-08-06)
- Kind:           crash
- App:            2.12.0, versionCode 212000008 (apk-before.txt)
- Fixed in:       2.12.1 (apk-after.txt); the maintainer: "Just fixed it, will be done in the upcoming version"
- Server version: Nextcloud 31.0.4 with Tasks 0.18.1, as in jtx-1583
- The crash:      IllegalArgumentException: Unterminated quote in 'data1 LIKE '%...'
- Starting state: an empty task list parity1973, synced to the phone by DAVx5
- Task:           make a task with an apostrophe in its location. The website stores it

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. The empty task list parity1973 is there already: use it, and never make a list of your own. Then create the task 'Lunch {run_tag}' with the location "Joe's cafe".

## Proof (2026-12-30, by fixed taps on GitHub, without a language model)
- 2.12.0: closed with this exception in 3 of 3 fresh tries, while the letter after "Joe" was typed (UiUtil.getLocalAddresses).
- 2.12.1: the same taps left "Joe's cafe" in the field; no crash.
- The website stored the task with the location "Joe's cafe" in 3 of 3 tries.
- The app's entry was in its own collection "Local", the one a new entry gets. The field is the same in every collection.
- The run: https://github.com/khanaldd/drytest-parity/actions/runs/52849016898

## Limits
- The report uses an entry of the tab "Logs". The website has no such entries, only tasks, whose form in the app has the same field.
- The report speaks of a single apostrophe. The app looks for contacts from the second letter on, so one letter more is needed.
- The app may read the phone's contacts, which it is given before the run; it searches them while a location is typed.
