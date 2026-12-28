# KashCal #292: Changes to the title and note are not carried over after synchronisation when switching calendars

- Report:           https://github.com/KashCal/KashCal/issues/292 (opened 2026-07-08)
- The fix:          commit d2776e3 ("moving an event to another calendar no longer drops title/note edits made in the same save. Closes #292"), in 2026.07.11
- APK before fix:   2026.07.06, versionCode 641
- APK after fix:    2026.07.11, versionCode 648 (see apk-after.txt)
- Server version:   Nextcloud 32.0.10
- Server API check: CalDAV: SUMMARY and DESCRIPTION of the event in the second calendar
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/15-or-below-steps/kashcal-292 (read 2026-12-23)

## Symptom on the server (one sentence)
After an event is moved to another calendar and renamed in the same save, the server has it in the new calendar with the old title and the old note.

## Steps in the app (after connecting)
1. Create the event Room 1 with a note in the first calendar.
2. Save.
3. Open the event and edit it.
4. Choose the second calendar.
5. Change the title to Room 2, and the note.
6. Save. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. The calendars '{calendar1}' (number 1) and '{calendar2}' (number 2) are there already: use them, and never make one of your own. Then create the event 'Room 1' with the note 'Room 1 from 1 July to 10 July' in the calendar '{calendar1}' and save it. Then edit it: move it to the calendar '{calendar2}', change 'Room 1' to 'Room 2' in the title and in the note, and save.

## Expected difference
Website stores: the event in the second calendar with the new title and note
App (before fix) stores: the event in the second calendar with the old title and note

## Needs
A Nextcloud server with the account tester and two empty calendars, one<run tag> and two<run tag>.
