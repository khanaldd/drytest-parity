# Etar #2273: the app closes when a reminder is added to an event of a CalDAV calendar

- Report:         https://github.com/Etar-Group/Etar-Calendar/issues/2273 (2026-12-16)
- Kind:           crash
- App:            1.0.58, versionCode 58 (apk-before.txt)
- Fixed in:       1.0.59 (apk-after.txt); the maintainer: "Should be fixed already. Please try last version 1.0.59"
- Server version: Nextcloud 35.0.2 with its Calendar, as in etar-2197
- The crash:      NullPointerException: ... AdapterView.getTag() on a null object reference (EventInfoFragment.java:607, as in the report)
- Starting state: a calendar for each run with one event of tomorrow, without a reminder, synced to the phone by DAVx5
- Task:           add a reminder of one's own choice of time to the event. The website stores it

## Neutral goal (the task without the symptom)
On the website, sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. In the app no sign-in is needed: the calendar '{calendar}' of that server is already synced to the phone. Then add a reminder of 45 minutes before to the event 'Dentist {run_tag}' of tomorrow in the calendar '{calendar}'.

## Proof (2026-12-30, by fixed taps on GitHub, without a language model)
- 1.0.58: closed with this exception, at the line the report names, in 3 of 3 fresh tries: Add reminder, Custom, OK.
- 1.0.59: the same taps added the reminder "10 minutes before"; no crash.
- The website stored a reminder in 3 of 3 tries; its list of times holds 45 minutes too.
- The run: https://github.com/khanaldd/drytest-parity/actions/runs/52851450735

## Limits
- The report's words say "add a reminder". Its crash log names the window for a time of one's own ("Custom"), and that is where the app closes.
