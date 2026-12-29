# Simple Calendar #571: Event type incorrectly changed when editing

- Report:           https://github.com/SimpleMobileTools/Simple-Calendar/issues/571 (opened 2018-08-01)
- The fix:          commit 7a618de2 'fix #571, make sure caldav synced events are saved in proper calendar', in 4.2.0
- APK before fix:   4.1.3, versionCode 127 (the report's is 4.1.2; 4.1.3 is the last version without the fix)
- APK after fix:    4.2.0, versionCode 128 (see apk-after.txt)
- Server version:   Nextcloud 31.0.8 with Calendar 5.5.24
- Server API check: CalDAV: which calendar holds the event (docker/simplecalendar-571/adapter.py)
- Record from:      https://github.com/khanaldd/datasettest-parity (read 2026-12-28); its whole record is in proof/

## Symptom on the server (one sentence)
An event of the calendar Green that was opened and saved without a change is stored in the calendar Red, the one that was chosen last.

## Steps in the app (after connecting)
1. Open the settings, switch on CalDAV sync and choose the calendars Green and Red.
2. Press + and type the title Event A.
3. Open the calendar field and choose Green, then save.
4. Press + and type the title Event B.
5. Open the calendar field and choose Red, then save.
6. Open Event A. Its calendar shows Green.
7. Save it without a change. This is where the bug acts; DAVx5 uploads the change a little later.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. The empty calendars 'Green' and 'Red' are there already: they are the two event types of the report. Use them, and never make one of your own. Then create the event 'Event A' in the calendar 'Green' and the event 'Event B' in the calendar 'Red'. After that open 'Event A' for editing, look at its calendar, and save it without a change.

## Expected difference
Website stores: Event A in Green and Event B in Red
App (before fix) stores: Event A and Event B both in Red, nothing in Green

## Needs
A Nextcloud server with the account tester and the empty calendars Green and Red. On the phone DAVx5 is set up before the clock starts and syncs both.
