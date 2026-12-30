# Fossify Calendar #34: the app closes when the time zone of a synced event with guests is opened

- Report:         https://github.com/FossifyOrg/Calendar/issues/34 (2024-01-06)
- Kind:           crash
- App:            1.6.1, versionCode 11 (apk-before.txt); the reporter had 1.0.2
- Fixed in:       1.6.2, "Fixed crash when editing events with attendees (#34)" (apk-after.txt)
- Server version: Nextcloud 31.0.6 with its Calendar, as in fossify-641 (the report names none)
- The crash:      BadParcelableException ... org.fossify.calendar.models.Event, caused by NotSerializableException: ...models.Attendee
- Starting state: a calendar for each run with one event of tomorrow with two guests, synced to the phone by DAVx5
- Task:           change the time zone of that event. The website stores it

## Neutral goal (the task without the symptom)
On the website, sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. In the app no sign-in is needed: the calendar '{calendar}' of that server is already synced to the phone, but the app's own CalDAV sync is off in a new installation: first switch on CalDAV sync in the app's settings and choose that calendar there. Never make a calendar of your own. Then change the time zone of the event 'Lunch {run_tag}' of tomorrow in the calendar '{calendar}' to Europe/London and save the event.

## Limits
- The report has a second way, switching to another app and back while the form is open. Only the time zone was tried.
- Only the time zone is compared, not the hour: an app may keep the clock time or the moment when the zone changes.
