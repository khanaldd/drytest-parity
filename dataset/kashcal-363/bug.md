# KashCal #363: Tags are not applied after duplicating an event

- Report:           https://github.com/KashCal/KashCal/issues/363 (opened 2026-09-03)
- The fix:          "Fixed duplicated events losing their tags, so a duplicate now carries the original's categories, #363", in 2026.09.04
- APK before fix:   2026.08.29, versionCode 736
- APK after fix:    2026.09.04, versionCode 747 (see apk-after.txt)
- Server version:   Nextcloud 32.0.10
- Server API check: CalDAV: the CATEGORIES of both events
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/15-or-below-steps/kashcal-363 (read 2026-12-23)

## Symptom on the server (one sentence)
After an event with a tag is duplicated and the copy is saved, the server has the copy without CATEGORIES; the original keeps it.

## Steps in the app (after connecting)
1. Create an event with a title in the calendar cal<run tag>.
2. Give it a tag.
3. Save.
4. Open the event.
5. Open its menu and tap Duplicate.
6. Save the copy. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. The calendar '{calendar}' is there already: use it, and never make one of your own. Then create an event with the tag 'parity' in the calendar '{calendar}' and duplicate it.

## Expected difference
Website stores: both events with the same tag
App (before fix) stores: the original with its tag, the copy without one

## Needs
A Nextcloud server with the account tester and the empty calendar cal<run tag>. The reporter used Radicale, which has no calendar page; both store the event the app sends.
