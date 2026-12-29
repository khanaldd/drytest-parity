# OpenTasks #923: Ending Time of Completed Task is Different

- Report:           https://github.com/dmfs/opentasks/issues/923 (opened 2020-02-24)
- The fix:          commit d31a19184a 'Make completion date honor the time zone, fixes #923 (#928)', in 1.3.0
- APK before fix:   1.2.4, versionCode 78500 (the version of the report)
- APK after fix:    1.3.0, versionCode 80100 (see apk-after.txt)
- Server version:   Nextcloud 31.0.8 with Tasks 0.17.0
- Server API check: CalDAV: COMPLETED of the task (docker/opentasks-923/adapter.py)
- Record from:      https://github.com/khanaldd/datasettest-parity (read 2026-12-28); its whole record is in proof/

## Symptom on the server (one sentence)
The time at which a task was completed is stored later than it was entered, by the time zone's distance from UTC: one hour in the German winter, two in summer.

## Steps in the app (after connecting)
1. Press + and type a title.
2. Choose the list Parity.
3. Set the start to today, 13:25.
4. Set Completed to today, 13:30.
5. Save. This is where the bug acts; DAVx5 uploads the task a little later.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. The empty task list 'Parity' is there already: use it, and never make a list of your own. Use the report's own times, 13:25 and 13:30. Then create a task in the list 'Parity' that began at 13:25 and was completed at 13:30, both today, and save it.

## Expected difference
Website stores: completed 5 minutes after the start
App (before fix) stores: completed 65 minutes after the start (125 in summer)

## Needs
A Nextcloud server with the account tester and the empty task list Parity. The list has a colour: in the proof the app stopped when a task of a list without one was opened. The phone is in the reporter's zone, Europe/Berlin. DAVx5 is set up before the clock starts: 4.4.3.2, as in the proof.
