# Etar Calendar #2019: Making a recurring event with Etar can cause errors with other caldav clients

- Report:           https://github.com/Etar-Group/Etar-Calendar/issues/2019 (opened 2026-01-01 by bgstack15)
- Closed:           completed 2026-02-18, by the merge of pull request #2024; a second report of the same fault (#1996, "repeating dates are not shown in Google Calendar") was closed with the maintainer's "Hopefully fixed with #2024", and its reporter confirmed it works after the update (2026-04-17, with a screenshot)
- The fix:          https://github.com/Etar-Group/Etar-Calendar/pull/2024 ("Time switchTimezone: Also update timezone attribute, Fixes recurrence end date"), merged 2026-02-18 (commit 52ec9cc5a36505e79a5049e6c11ef50e6cabc2e9). `Time.switchTimezone()` (app/src/main/java/com/android/calendar/calendarcommon2/Time.java) changed only the internal GregorianCalendar's zone and not the `timezone` field, so `RecurrencePickerDialog` (lines 338 to 342 at v1.0.52: `model.endDate.switchTimezone(Time.TIMEZONE_UTC); ... er.until = model.endDate.format2445();`) wrote the end date as a local time without "Z"; the fix also updates the field, so UNTIL is written in UTC.
- Fixed in release: 1.0.53 (versionCode 53): "- Fix CalDAV compatibility for recurring events." (metadata/en-US/changelogs/53.txt and the GitHub release note)
- APK before fix:   1.0.52, versionCode 52, the last release before the fix (see apk-before.txt)
- APK after fix:    1.0.53, versionCode 53 (see apk-after.txt)
- Server version:   Nextcloud 32.0.3 with Calendar 6.1.3 | source: inferred (the report names no server; newest Nextcloud release before the report date: v32.0.3, GitHub release 2025-12-11, Docker image nextcloud:32.0.3 pushed 2026-01-13; newest Calendar release for Nextcloud 32 before the report: v6.1.3, 2025-12-29)
- Server API check: GET /remote.php/dav/calendars/{user}/personal?export&accept=jcal (CalDAV export as jCal JSON, sabre/dav ICS export plugin) -> the VEVENT with the tagged summary: summary, dtstart, rrule (freq, byday, until)

## Symptom on the server (one sentence)
A weekly event that ends on a set date, made in Etar 1.0.52 and synced by DAVx5, is stored with
RRULE UNTIL as a floating local time ("UNTIL=20270427T090000", no "Z") although DTSTART has a time zone; the website
stores UNTIL in UTC ("...Z"), as RFC 5545 3.3.10 requires.

## Original report (quote, shortened)
"Use Etar app to create a recurring event, that is, one with a RRULE with UNTIL attribute.
`RRULE:FREQ=WEEKLY;WKST=SU;UNTIL=20260428T130000;BYDAY=TU`" "The caldav entry on the server will store UNTIL with a
UTC timestamp" ... "The caldav entry on the server does not store the UNTIL in UTC, which breaks at least one other
caldav client which complains about "Invalid UNTIL value: 20260428T130000"". A contributor traced it to
`Time.switchTimezone`, which "only updates the internal timezone of `mCalendar` but not the `String timezone` of
`Time`".

## Steps in the app (each step one action, from the home screen)
Draft from the report and the 1.0.52 sources (res/layout/edit_event_all.xml, recurrencepicker.xml,
edit_event_custom_actionbar.xml, res/values/strings.xml, RecurrencePickerDialog.java); not yet run; the date picker's
taps are UNVERIFIED.
Part 0, set-up (blank start): DAVx5 is given the CalDAV account (server address, user name, password, the calendar
'Personal' checked): about 8 actions in DAVx5, made before the task.
Part 1, the event:
1. Tap the "+" button (new event).
2. Type 'Team meeting {run_tag}' into the title field.
3. Tap the calendar field and choose 'Personal' (2 actions; one if it is the default).
4. Tap the start date.  5-6. Move the date picker to Tuesday 5 January 2027 and tap it.  7. Tap "OK".
8. Tap the start time.  9-10. Set 09:00.  11. Tap "OK".
12. Tap the end time.  13-14. Set 10:00.  15. Tap "OK".
Part 2, the repetition (the report's "a recurring event ... with UNTIL"):
16. Tap "One-time event" (the repeat field).
17. Turn the repeat switch on and choose "Weekly" in the frequency list (2 actions).
18. Make sure only Tuesday is selected among the week days.
19. Open the end list and choose "Until a date" (2 actions).
20. Tap the end date.  21-22. Move the picker to Tuesday 27 April 2027 and tap it.  23. Tap "OK".
24. Tap "Done" (the picker's save button). This is where the bug acts: the picker writes UNTIL in local time.
Part 3, save: 25. Tap "Save". DAVx5 then uploads the event (the tool waits for the sync or the agent taps sync).
About 25 actions after the set-up, depending on the date picker.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>> wherever a sign-in is asked for (on the phone, the calendar 'Personal' of that server is synced already). Then, in the calendar 'Personal', create a weekly event named 'Team meeting {run_tag}' that takes place every Tuesday from 09:00 to 10:00, starting on Tuesday 5 January 2027 and repeating until Tuesday 27 April 2027 (the last meeting is on that day). Save the event.

## What was removed from the report to make the goal neutral
The symptom (UNTIL without UTC, the other client's error) and the cause. The report names no event, calendar, days
or times: the title, the calendar 'Personal', Tuesday 09:00 to 10:00 and the two dates are ours (the report's own
rule is weekly on Tuesdays with an end date, as here). The run's tag is in the title so each run makes and removes
its own event. The sign-in sentence (2026-12-08) is for the website run, which starts signed out; "is synced already"
is there because Etar has no account screen of its own: the CalDAV account is set up in DAVx5 before the task.

## Expected difference
Website stores: RRULE FREQ=WEEKLY;BYDAY=TU;UNTIL=<27 April 2027, 09:00 local, as UTC with "Z"> (for example 20270427T080000Z in Europe/Berlin).
App (before fix) stores: RRULE ...;UNTIL=20270427T090000 (local time, no "Z"), with DTSTART in the device's time zone.
App (after fix) stores: UNTIL in UTC with "Z", as the website.

## Why the website is right here
Nextcloud Calendar's web editor writes UNTIL in UTC when the start is timezone-aware (src/store/calendarObjectInstance.js
at v6.1.3, changeRecurrenceUntil: "RFC 5545, setion 3.3.10: until must be in UTC if the start time is timezone-aware",
then `DateTimeValue.fromJSDate(until, { zone: 'utc' })`). The fault is in Etar alone: the fix changes Etar's Time
class; DAVx5 4.5.9 copies the RRULE as Etar wrote it (synctools' RecurrenceFieldsHandler.alignUntil at the commit
5b91047b5d used by DAVx5 4.5.9 keeps a DATE-TIME UNTIL as it is when DTSTART is a DATE-TIME; only the later ical4j 4.x
rewrite of 2026-03 converts it to UTC), and sabre/vobject's Recur validation (lib/Property/ICalendar/Recur.php)
does not repair UNTIL, so the server stores what DAVx5 sends. With a later DAVx5 the difference would disappear, so
DAVx5 is pinned to 4.5.9.

## Needs
Nextcloud 32.0.3 with Calendar 6.1.3 and the test account (its calendar 'Personal'). On the phone: DAVx5 4.5.9-ose
installed beside Etar, with the CalDAV account of the test user added and 'Personal' synced, before the task; the
emulator's time zone must not be UTC (else a local time and UTC look the same; UNVERIFIED which zone the emulator
uses). Per run, [[cleanup]] finds the event whose SUMMARY holds the run tag and deletes it (DELETE on its .ics).
The probe reads the jCal export and keeps summary and the rrule's until (and whether it ends in "Z").

## Confidence: medium
The reporter's rule, the contributor's code trace, the one-line fix and the release note agree; the stored value is
a clear field. Risks: Etar needs DAVx5 as a second APK, the result depends on DAVx5's version and on the emulator's
time zone, and the date pickers' labels are UNVERIFIED.

## Checkpoints (draft: not yet checked against a run)
Value-free since 2026-12-10: in report mode each agent chooses its own values and ends every name with the run code.
- Started a new event | web: did~[Nn]ew event | app: did~^tap "\+
- Typed the title | web: did~^type "[^"]+ [0-9a-f]{8}" | app: did~^type "[^"]+ [0-9a-f]{8}"
- Opened the repeat options | web: did~[Rr]epeat | app: did~One-time event|[Rr]epeat
- Chose weekly | web: did~[Ww]eekly | app: did~[Ww]eekly
- Chose an end date | web: did~[Ee]nd repeat|[Uu]ntil | app: did~[Uu]ntil a date
- Saved the event | web: did~^click "Save | app: did~^tap "Save"

