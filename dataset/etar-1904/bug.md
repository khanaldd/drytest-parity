# Etar #1904: Selecting a date for an event is one day off

- Report:           https://github.com/Etar-Group/Etar-Calendar/issues/1904 (opened 2025-07-18)
- The fix:          pull request 1909 'fix datePicker returns incorrect date', in 1.0.50
- APK before fix:   1.0.49, versionCode 49 (the version of the report)
- APK after fix:    1.0.50, versionCode 50 (see apk-after.txt)
- Server version:   Nextcloud 31.0.8 with Calendar 5.5.24
- Server API check: CalDAV: DTSTART of the event (docker/etar-1904/adapter.py)
- Record from:      https://github.com/khanaldd/datasettest-parity (read 2026-12-28); its whole record is in proof/

## Symptom on the server (one sentence)
The event is stored one day before the day that was selected.

## Steps in the app (after connecting)
1. Press + and type a title.
2. Press the start date.
3. Select the day and confirm. This is where the bug acts: the form shows the day before.
4. Save. DAVx5 uploads the event a little later.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. The empty calendar 'Personal' is there already: use it, and never make one of your own. The day to select for the event is {in_5_days}. Then create an event named 'Dentist' in the calendar 'Personal' on {in_5_days} from 10:00 to 11:00, and save it.

## Expected difference
Website stores: the selected day
App (before fix) stores: the day before it

## Needs
A Nextcloud server with the account tester and the empty calendar Personal. The phone is in the zone America/New_York, as in the proof: commenters on the report suspect the time zone, and some could not see the bug. The day is given with the sign-in, five days after the day of the run, because the server stores only the wrong day.
