# Fossify Calendar #1019: "Last used calendar" setting ignored in v1.10, always defaults to "Local calendar"

- Report:           https://github.com/FossifyOrg/Calendar/issues/1019 (opened 2026-02-03 by dktzde)
- Closed:           closed 2026-02-03; naveensingh closed it the same day, and dktzde replied on 2026-02-04: "Thank you a lot!"
- The fix:          https://github.com/FossifyOrg/Calendar/commit/26c8cb6d41d8b73bbf5e4dfe8a0e55dc0662edc7, 2026-02-03, naveensingh: "fix: resolve proper CalDAV calendar ID when saving events" (PR #1023). The fix makes the save path resolve the calendar the last saved event used, instead of falling back to the Local calendar.
- Fixed in release: 1.10.1 (versionCode 18): "Fixed last used default calendar preference for new events (#1019)"
- APK before fix:   1.10.0, versionCode 17, the reporter's version ("Affected app version 1.10"), see apk-before.txt
- APK after fix:    1.10.2, versionCode 19 (see apk-after.txt). 1.10.1 is the first release that contains the fix (compare 1.10.1...26c8cb6d: behind), but its own notes say "This version is crashing. Please download v1.10.2 or above", so 1.10.2 is the first usable fixed release. 1.10.2 also contains the fix (compare 1.10.2...26c8cb6d: behind).
- Server version:   Nextcloud 32.0.5 | source: inferred (the newest Nextcloud release before the report date 2026-02-03; released 2026-01-16)
- Server API check: GET /events?calendar=cal{run_tag} (through docker/fossify-1019/adapter.py) -> the calendar's events, sorted by summary, with "summary" for each

## Symptom on the server (one sentence)
After creating one event in a CalDAV calendar and then creating a second event, the server stores only the first event: the second one is saved in the app's Local calendar instead of the CalDAV calendar.

## Original report (quote, shortened)
"Set \"Default calendar\" to \"Last used calendar\"." "Create a new event, manually switch the calendar to a non-local one (e.g., your primary sync account), and save the event." "Immediately click the \"+\" button to create another event." "Observe that the selected calendar is \"Local calendar\" instead of the one used in the previous step." "The app should remember the calendar ID used in the last saved event and pre-select it when \"Last used calendar\" is enabled." "Which sync adapter app do you use for calendar synchronization, if any? DAVx5" "Previous behavior: Worked perfectly before v1.10" "Affected app version 1.10"

## Steps in the app (each step one action, from the home screen)
The setting (the report's steps 1-2), about 6 actions:
1. Open the navigation drawer.
2. Open Settings.
3. Open "New events".
4. Open "Default calendar".
5. Choose "Last used calendar".
6. Go back to the calendar view.

The first event (the report's step 3), about 12 actions:
7. Tap "+" to create a new event.
8. Type the title 'Alpha {run_tag}'.
9. Tap the calendar field and choose 'cal{run_tag}' (2 actions).
10. Open the date field and pick tomorrow (2 actions).
11. Set the start time to 10:00 and the end time to 11:00 (about 4 actions).
12. Save the event.

The second event (the report's steps 4-5), about 10 actions:
13. Tap "+" to create another event.
14. Type the title 'Beta {run_tag}'.
15. Open the date field and pick the day after tomorrow (2 actions).
16. Set the start time to 10:00 and the end time to 11:00 (about 4 actions).
17. Save the event. This is where the bug acts: the calendar field shows "Local calendar" instead of 'cal{run_tag}', so the event is stored in the Local calendar and never reaches the server.

Syncing (so the probe can read the server), about 4 actions:
18. Open DAVx5.
19. Sync the account.
20. Wait for the sync to finish.

About 32 actions in all. The end time may already default to one hour after the start time (UNVERIFIED), which would make steps 11 and 16 shorter; the counts above are estimates.

## Neutral goal (the task without the symptom)
On the website, sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. In the app no sign-in is needed: the calendar '{calendar}' of that server is already synced to the phone, but the app's own CalDAV sync is off in a new installation: first switch on CalDAV sync in the app's settings and choose that calendar there. Never make a calendar of your own. Use the calendar '{calendar}'. Then set new events to use the last used calendar. Then create an event 'Alpha {run_tag}' in the calendar 'cal{run_tag}' for tomorrow from 10:00 to 11:00. Then create a second event 'Beta {run_tag}' for the day after tomorrow from 10:00 to 11:00, in the same calendar as the first one. Then sync the calendar, so the server holds the events.

## What was removed from the report to make the goal neutral
- 2026-12-22: both app runs are told where the app's own CalDAV sync is. It is off in a new installation, and without it no event reaches the server (run of 2026-12-22).
- 2026-12-22: the sign-in was put in front of the goal, as in the other entries whose runs start signed out with a newly installed app. The task after 'Then' is unchanged.

The symptom (the second event going to the Local calendar) and the reporter's explanation (the app should remember the last used calendar ID) were removed. Added because the task needs them: the calendar name 'cal{run_tag}' (the report says only "a non-local one"), the dates and times (the report gives no event details; tomorrow 10:00-11:00 and the day after tomorrow 10:00-11:00 are ours, chosen so the two events differ only in day), and the final sync sentence (The probe reads the server, not the phone: the app's events only reach Nextcloud after a DAVx5 sync, so the goal ends with syncing the calendar. On the website that sentence is vacuous (the website writes straight to the server); in the app it means opening DAVx5 and syncing the account. UNVERIFIED: whether the app itself asks for a sync when it saves an event, and whether the tool's Android driver can move between DAVx5 and the calendar app inside one run (see Needs).)

## Expected difference
Website stores: two events in the calendar 'cal{run_tag}', "Alpha {run_tag}" and "Beta {run_tag}".
App (before fix) stores: one event in 'cal{run_tag}' ("Alpha {run_tag}"); "Beta {run_tag}" is in the app's Local calendar, so the server never sees it.
App (after fix) stores: two events in 'cal{run_tag}', "Alpha {run_tag}" and "Beta {run_tag}".

## Why the website is right here
The reporter states the expected behaviour ("The app should remember the calendar ID used in the last saved event"), the fix is in the app only (the save path resolving the calendar ID), the server version is the same for both runs, and the reporter confirmed the fix ("Thank you a lot!"). The website run shows the same two events both stored in 'cal{run_tag}'.

## Needs
The starting state, made with the server (not by the agents): one calendar per run, 'cal{run_tag}', made by [[prepare]] in config/fossify-1019/service.toml through the adapter (MKCALENDAR), and removed by [[cleanup]]; the Nextcloud server with the bundled Calendar app enabled (docker/fossify-1019/recipe.py); DAVx5 installed on the emulator and set up with the Nextcloud account (the android-login setup in journeys.toml).
The sync step is the one build risk for this entry. The probe reads the server, so the app's events only count once DAVx5 has synced them, and it is UNVERIFIED whether the app itself asks for a sync when it saves an event, whether DAVx5 accepts a plain-http server address here, and whether the tool's Android driver can move between DAVx5 and the calendar app inside one run. If the driver cannot do the sync, the fallback is a DAVx5 sync interval short enough that the sync happens during the run's settle wait, or a manual sync step in hand validation.

## Trigger invariance
The bug is in the event save path (the fix: "resolve proper CalDAV calendar ID when saving events"): any path that saves a second event while "Last used calendar" is set hits it. The report's own steps, a different entry point to the same editor (e.g. creating the second event from a day view instead of the "+" button), and the website-memory path all end at the same save path, so the bug appears after all three. To be confirmed by hand (section 6).

## Memory-sensitivity score
Re-scored 2026-12-09 against the P1–P9 wording in crawler-prompt section 3.2 (SELECTION-CRITERIA.md section 2). Total 14, P4 = 2, P9 = 2.
- P1 = 0: the form where the bug acts (the event editor) is one tap away (the "+" button). (The "Last used calendar" setting is three menu levels down, but the bug acts in the editor's save path.)
- P2 = 2: the task carries the setting choice, two titles, a calendar, two dates and four times — 10 values.
- P3 = 2: part 2 (the second event) uses what part 1 created (the first event's calendar).
- P4 = 2: the bug acts at the last saving step (saving the second event).
- P5 = 2: the website's field labels (title, calendar, date, time) reappear in the app's editor. UNVERIFIED field-by-field: estimated from the report's description of the editor; hand validation must confirm it.
- P6 = 1: the editor shows the calendar field as "Local calendar" — the wrong value is visible but easy to miss.
- P7 = 1: partly seeded — the calendar is seeded by [[prepare]]; the events are created in the app during the task.
- P8 = 2: about 32 actions, so agent steps are about 32–48 (1.0–1.5x actions), midpoint about 40, band 36–80.
- P9 = 2: the fix is in the shared event save path, so every valid path to the editor's save hits the bug (see Trigger invariance).

## Confidence: high
The maintainer fixed it the same day the report was filed, the fix is a targeted change in the event save path, the release note names the issue, and the reporter confirmed it. The one open point is the DAVx5 sync step (see Needs).

## Checkpoints (draft: not yet checked against a run)
- Opened 'Settings' > 'New events' | web: did~Settings | app: did~Settings
- Set 'Default calendar' to 'Last used calendar' | web: did~Last used calendar | app: did~Last used calendar
- Created 'Alpha {run_tag}' in 'cal{run_tag}' | web: did~Alpha | app: did~Alpha
- Created 'Beta {run_tag}' | web: did~Beta | app: did~Beta
- Saved the second event | web: did~Save | app: did~Save
- Synced in DAVx5 | web: did~Sync | app: did~Sync
