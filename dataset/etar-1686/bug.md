# Etar #1686: Offline calendar changed to online calendar when editing yearly recurring all-day event

- Report:           https://github.com/Etar-Group/Etar-Calendar/issues/1686 (opened 2024-06-22)
- The fix:          pull request 1689 'include current calendar in selection when moving recurrence', in 1.0.47
- APK before fix:   1.0.46, versionCode 46 (the version of the report)
- APK after fix:    1.0.47, versionCode 47 (see apk-after.txt)
- Server version:   Nextcloud 31.0.8 with Calendar 5.5.24
- Server API check: CalDAV: the events of the calendar Personal (docker/etar-1686/adapter.py)
- Record from:      https://github.com/khanaldd/datasettest-parity (read 2026-12-28); its whole record is in proof/

## Symptom on the server (one sentence)
A repeating event that was made in the phone's offline calendar is on the server, in the online calendar, after it was edited.

## Steps in the app (after connecting)
1. Open the calendar settings and add an offline calendar.
2. Press + and type a title.
3. Choose the offline calendar.
4. Switch on All day and set the event to repeat every year.
5. Save.
6. Open the event and press Edit.
7. Choose Change all events in the series. The online calendar is shown.
8. Save. This is where the bug acts; DAVx5 uploads the event a little later.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. The empty calendar 'Personal' is there already: it is the report's online calendar. Only a phone has offline calendars: on the website make a second calendar named 'Offline' and use it as the report's offline calendar. Then create an all-day event named 'Birthday' that repeats every year in the calendar 'Offline'. After that open the event for editing, choose all events of the series, and save it.

## Expected difference
Website stores: nothing in Personal (the event is in Offline, which on a phone never reaches the server)
App (before fix) stores: the repeating event in Personal

## Needs
A Nextcloud server with the account tester and the empty calendar Personal. On the phone DAVx5 is set up before the clock starts and syncs it. The offline calendar is made in the run: only the app can make one.
