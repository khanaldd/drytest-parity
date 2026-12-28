# Fossify Calendar #641: Singular modification of a recurring event are not synchronized

- Report:           https://github.com/FossifyOrg/Calendar/issues/641 (opened 2025-06-12 by Artusamak)
- Closed:           closed 2025-10-09; naveensingh referenced the fix and closed it. On 2026-02-02 the reporter confirmed: "With the latest version of the apps, i no longer have the issue :)"
- The fix:          https://github.com/FossifyOrg/Calendar/commit/7ae68dbd8d510b01cdc9b766c9f0bc622c9929df, 2025-10-09, naveensingh: "fix: sync the correct timestamp in repeating event exceptions (#766)". The fix makes the sync send the exception's new time instead of the original time.
- Fixed in release: 1.6.2 (versionCode 12): "- Fixed synchronization issues when editing events in a recurring series (#641)"
- APK before fix:   1.6.1, versionCode 11, the last release before the fix (see apk-before.txt). The reporter's own version was 1.3.0 ("Affected app version 1.3.0"); 1.6.1 is used because it is the newest release that does not contain the fix (compare 1.6.1...7ae68dbd: ahead).
- APK after fix:    1.6.2, versionCode 12 (see apk-after.txt). 1.6.2 is the first release that contains the fix (compare 1.6.2...7ae68dbd: behind).
- Server version:   Nextcloud 31.0.6 | source: inferred (the newest Nextcloud release before the report date; 31.0.6 was released 2025-06-12 07:30, the report was filed 2025-06-12 14:30 the same day)
- Server API check: GET /events?calendar=cal{run_tag} (through docker/fossify-641/adapter.py) -> the calendar's events, sorted by recurrence_id, with "start_time" (HH:MM of DTSTART) for each

## Symptom on the server (one sentence)
After moving one occurrence of a weekly recurring event to a different time, the server still stores that occurrence at its original time.

## Original report (quote, shortened)
"Open your nextcloud agenda." "Add a weekly recurring event of x minutes on wednesdays." "Sync on phone, confirm that you see the event every week." "Now, change one occurrence to a different time only for a singular entry." "Force sync." "The occurrence modified should be visible in Nextcloud agenda at the correct hour." "Check your nextcloud agenda, the occurence you changed is not impacted and still displays the initial time." "Which sync adapter app do you use for calendar synchronization, if any? DAVx5" "Affected app version 1.3.0"

## Steps in the app (each step one action, from the home screen)
Creating the recurring event (the report's setup, done in the app so both agents do the whole task — see "What was removed"), about 14 actions:
1. Tap "+" to create a new event.
2. Type the title 'Yoga {run_tag}'.
3. Tap the calendar field and choose 'cal{run_tag}' (2 actions).
4. Open the date field and pick next Wednesday (2 actions).
5. Set the start time to 18:00 and the end time to 19:00 (about 4 actions).
6. Open "Repeat" and choose "Weekly" (2 actions).
7. Save the event.

Moving one occurrence (the report's steps 4-5), about 10 actions:
8. Open the event on the second Wednesday.
9. Tap Edit.
10. Choose "Only this event" when asked whether to change this event or the series.
11. Change the start time to 19:00 and the end time to 20:00 (about 4 actions).
12. Save the change.

Syncing (so the probe can read the server), about 4 actions:
13. Open DAVx5.
14. Sync the account.
15. Wait for the sync to finish.

About 28 actions in all. The end time may already default to one hour after the start time (UNVERIFIED), which would make steps 5 and 11 shorter; the counts above are estimates.

## Neutral goal (the task without the symptom)
On the website, sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. In the app no sign-in is needed: the calendar '{calendar}' of that server is already synced to the phone, but the app's own CalDAV sync is off in a new installation: first switch on CalDAV sync in the app's settings and choose that calendar there. Never make a calendar of your own. Use the calendar '{calendar}'. Then create a weekly recurring event 'Yoga {run_tag}' in the calendar 'cal{run_tag}' for next Wednesday from 18:00 to 19:00. Then move only the second occurrence to 19:00 to 20:00. Then sync the calendar, so the server holds the events.

## What was removed from the report to make the goal neutral
- 2026-12-22: both app runs are told where the app's own CalDAV sync is. It is off in a new installation, and without it no event reaches the server (run of 2026-12-22).
- 2026-12-22: the sign-in was put in front of the goal, as in the other entries whose runs start signed out with a newly installed app. The task after 'Then' is unchanged.

The symptom (the occurrence still showing its original time on the server) was removed. Changed from the report: the report creates the recurring event on the website ("Open your nextcloud agenda. Add a weekly recurring event"), but the journey creates it in the app, so that both agents do the whole task alone; the bug is in syncing the exception, which is the same either way. Added because the task needs them: the calendar name 'cal{run_tag}' (the report gives no calendar), the event name 'Yoga' and the times (the report gives no name and only "x minutes"; next Wednesday 18:00-19:00 moved to 19:00-20:00 are ours), and the final sync sentence (The probe reads the server, not the phone: the app's events only reach Nextcloud after a DAVx5 sync, so the goal ends with syncing the calendar. On the website that sentence is vacuous (the website writes straight to the server); in the app it means opening DAVx5 and syncing the account. UNVERIFIED: whether the app itself asks for a sync when it saves an event, and whether the tool's Android driver can move between DAVx5 and the calendar app inside one run (see Needs).)

## Expected difference
Website stores: the master event at 18:00 and the moved occurrence at 19:00.
App (before fix) stores: the master event at 18:00 and the moved occurrence still at 18:00 (the exception is synced with the original timestamp instead of the new one).
App (after fix) stores: the master event at 18:00 and the moved occurrence at 19:00.

## Why the website is right here
The reporter states the expected behaviour ("The occurrence modified should be visible in Nextcloud agenda at the correct hour"), the fix is in the app only (which timestamp the exception sync sends), the server version is the same for both runs, and the reporter confirmed the fix ("With the latest version of the apps, i no longer have the issue :)"). The website run shows the master at 18:00 and the moved occurrence at 19:00.

## Needs
The starting state, made with the server (not by the agents): one calendar per run, 'cal{run_tag}', made by [[prepare]] in config/fossify-641/service.toml through the adapter (MKCALENDAR), and removed by [[cleanup]]; the Nextcloud server with the bundled Calendar app enabled (docker/fossify-641/recipe.py); DAVx5 installed on the emulator and set up with the Nextcloud account (the android-login setup in journeys.toml).
The sync step is the one build risk for this entry. The probe reads the server, so the app's events only count once DAVx5 has synced them, and it is UNVERIFIED whether the app itself asks for a sync when it saves an event, whether DAVx5 accepts a plain-http server address here, and whether the tool's Android driver can move between DAVx5 and the calendar app inside one run. If the driver cannot do the sync, the fallback is a DAVx5 sync interval short enough that the sync happens during the run's settle wait, or a manual sync step in hand validation. The exact stored form of the buggy exception (wrong timestamp, as the fix message says, rather than a missing exception) is also to be confirmed by hand.

## Trigger invariance
The bug is in the exception sync (the fix: "sync the correct timestamp in repeating event exceptions"): any path that edits one occurrence and syncs hits it. The report's own steps, a different entry point to the same editor (e.g. editing the occurrence from a day view instead of the week view), and the website-memory path all end at the same sync, so the bug appears after all three. To be confirmed by hand (section 6).

## Memory-sensitivity score
Re-scored 2026-12-09 against the P1–P9 wording in crawler-prompt section 3.2 (SELECTION-CRITERIA.md section 2). Total 14, P4 = 2, P9 = 2.
- P1 = 1: the editor is reached through the event view — labelled controls, two levels down (open the event, tap Edit).
- P2 = 2: the task carries a title, a calendar, a weekday, a recurrence and four times — 8 values.
- P3 = 2: part 2 (moving one occurrence) uses what part 1 created (the recurring event).
- P4 = 2: the bug acts at the last saving step (saving the moved occurrence, then syncing).
- P5 = 1: some labels are shared (title, repeat); the recurrence editor's wording differs from the website's. UNVERIFIED field-by-field: estimated; hand validation must confirm it.
- P6 = 2: no error: the app shows the moved occurrence at the new time; only the server holds the old time.
- P7 = 1: partly seeded — the calendar is seeded by [[prepare]]; the event is created in the app during the task.
- P8 = 1: about 28 actions, so agent steps are about 28–42 (1.0–1.5x actions), midpoint about 35, band 20–35. Note: this straddles the 35/36 boundary, so P8 = 1 is an estimate.
- P9 = 2: the fix is in the shared exception sync, so every valid path to the exception sync hits the bug (see Trigger invariance).

## Confidence: high
The fix names the cause in its message ("sync the correct timestamp in repeating event exceptions"), the release note names the issue, and the reporter confirmed the fix. The open points are the DAVx5 sync step and the exact stored form of the buggy exception (see Needs).

## Checkpoints (draft: not yet checked against a run)
- Created weekly recurring 'Yoga {run_tag}' for next Wednesday 18:00-19:00 | web: did~Yoga | app: did~Yoga
- Opened the second occurrence | web: did~Yoga | app: did~Yoga
- Chose 'Only this event' | web: did~Only this event | app: did~Only this event
- Moved it to 19:00-20:00 and saved | web: did~19:00 | app: did~19:00
- Synced in DAVx5 | web: did~Sync | app: did~Sync
