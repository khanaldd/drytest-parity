# Fossify Calendar #1030: the app closes when a new event is opened

- Report:         https://github.com/FossifyOrg/Calendar/issues/1030 (2026-02-05)
- Kind:           crash
- App:            1.10.1, versionCode 18 (apk-before.txt); its release notes say "This version is crashing"
- Fixed in:       1.10.2, "Fixed crash in event editor when CalDAV sync is disabled (#1024)" (apk-after.txt)
- Server version: Nextcloud 32.0.5 with its Calendar, as in fossify-1019
- The crash:      NoSuchElementException: List is empty
- Starting state: a new installation, in which the app's CalDAV sync is off. One empty calendar for each run on the server
- Task:           create an event. The website stores it

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. Then create an event 'Dentist {run_tag}' in the calendar '{calendar}' for tomorrow from 10:00 to 11:00.

## Limits
- Short: the app closes after two taps, so this bug says little about steps, speed or memory. It shows that a crash is found.
- The app has no account here, so its event could not reach the server even in the fixed version. Only the crash counts as the
  bug, never the missing event.
