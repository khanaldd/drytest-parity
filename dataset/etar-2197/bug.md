# Etar #2197: Duplicating an event merges all guest addresses into one invalid address; the copy is saved without guests

- Report:           https://github.com/Etar-Group/Etar-Calendar/issues/2197 (opened 2026-10-23 by PropertyGen)
- Closed:           closed 2026-10-29; Gitsaibot cross-referenced the fix and closed it
- The fix:          https://github.com/Etar-Group/Etar-Calendar/commit/ae365441 (merge of PR #2201), 2026-10-29, Gitsaibot: "Preserve guest addresses when duplicating an event". The fix joins the attendee addresses with a separator when the duplicate is passed to the editor, instead of joining them with no delimiter.
- Fixed in release: 1.0.58 (versionCode 58): "- Preserve guest addresses when duplicating an event"
- APK before fix:   1.0.57, versionCode 57, the reporter's version ("Etar 1.0.57 (F-Droid, versionCode 57), the latest release"), see apk-before.txt
- APK after fix:    1.0.58, versionCode 58 (see apk-after.txt). 1.0.58 is the first release that contains the fix (compare v1.0.58...ae365441: behind).
- Server version:   Nextcloud 35.0.2 | source: inferred (the newest Nextcloud release before the report date 2026-10-23; released 2026-10-15)
- Server API check: GET /events?calendar=cal{run_tag} (through docker/etar-2197/adapter.py) -> the calendar's events, sorted by summary, with "summary" and "attendees" (joined with ", ") for each

## Symptom on the server (one sentence)
After duplicating an event that has two guests, the server stores the copy with no guests at all: the duplicate's guest addresses were merged into one invalid address.

## Original report (quote, shortened)
"\"Duplicate\" passes the guests of the original event to the editor without any separator between the addresses. The Guests field of the copy shows one invalid address `alice@example.combob@example.com`, and the saved copy has no guests at all." "1. Create an event \"Team lunch\" with the guests `alice@example.com` and `bob@example.com` and save it. The event shows both guests." "2. Open the event → ⋮ → **Duplicate**." "3. The Guests field shows a single chip `alice@example.combob@example.com` (marked as invalid)." "4. Tap **Done**. The new \"Team lunch\" event has no guests." "The copy has the same guests as the original (`alice@example.com`, `bob@example.com`)." "Checking the calendar provider afterwards: the original event has both attendees, the copy has none." "`EventInfoFragment.duplicateEvent()` joins the attendee emails with `Collectors.joining()` (no delimiter)" "Version: Etar 1.0.57 (F-Droid, versionCode 57), the latest release"

## Steps in the app (each step one action, from the home screen)
Creating the event (the report's step 1), about 14 actions:
1. Tap "+" to create a new event.
2. Type the title 'Team lunch {run_tag}'.
3. Tap the calendar field and choose 'cal{run_tag}' (2 actions).
4. Open the date field and pick tomorrow (2 actions).
5. Set the start time to 12:00 and the end time to 13:00 (about 4 actions).
6. Open the guests field, type alice@example.com and add it, then type bob@example.com and add it (about 4 actions).
7. Save the event.

Duplicating it (the report's steps 2-4), about 6 actions:
8. Open the saved event.
9. Tap the ⋮ menu.
10. Tap "Duplicate".
11. The editor opens with the Guests field showing one merged invalid address (the bug).
12. Tap "Done". The copy is saved with no guests.

Syncing (so the probe can read the server), about 4 actions:
13. Open DAVx5.
14. Sync the account.
15. Wait for the sync to finish.

About 24 actions in all. The end time may already default to one hour after the start time (UNVERIFIED), which would make step 5 shorter; the counts above are estimates.

## Neutral goal (the task without the symptom)
On the website, sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. In the app no sign-in is needed: the calendar '{calendar}' of that server is already synced to the phone. Use the calendar '{calendar}'. Then create an event 'Team lunch {run_tag}' with the guests alice@example.com and bob@example.com for tomorrow from 12:00 to 13:00 in the calendar 'cal{run_tag}'. Then duplicate the event. Then sync the calendar, so the server holds the events.

## What was removed from the report to make the goal neutral
- 2026-12-22: the sign-in was put in front of the goal, as in the other entries whose runs start signed out with a newly installed app. The task after 'Then' is unchanged.

The symptom (the merged invalid guest address, and the copy saved with no guests) and the reporter's explanation (the addresses joined with no delimiter) were removed. Added because the task needs them: the calendar name 'cal{run_tag}' (the report gives no calendar), the date and times (tomorrow 12:00-13:00 are ours; the report gives no date or time), and the final sync sentence (The probe reads the server, not the phone: the app's events only reach Nextcloud after a DAVx5 sync, so the goal ends with syncing the calendar. On the website that sentence is vacuous (the website writes straight to the server); in the app it means opening DAVx5 and syncing the account. UNVERIFIED: whether the app itself asks for a sync when it saves an event, and whether the tool's Android driver can move between DAVx5 and the calendar app inside one run (see Needs).)

## Expected difference
Website stores: two events "Team lunch {run_tag}", each with the attendees alice@example.com and bob@example.com.
App (before fix) stores: the original with both attendees, and the copy with no attendees.
App (after fix) stores: two events "Team lunch {run_tag}", each with the attendees alice@example.com and bob@example.com.

## Why the website is right here
The reporter states the expected behaviour ("The copy has the same guests as the original"), the fix is in the app only (how the duplicate passes guests to the editor), the server version is the same for both runs, and the maintainer merged the fix and closed the report. The website run shows the same two events both stored with both guests.

## Needs
The starting state, made with the server (not by the agents): one calendar per run, 'cal{run_tag}', made by [[prepare]] in config/etar-2197/service.toml through the adapter (MKCALENDAR), and removed by [[cleanup]]; the Nextcloud server with the bundled Calendar app enabled (docker/etar-2197/recipe.py); DAVx5 installed on the emulator and set up with the Nextcloud account (the android-login setup in journeys.toml).
The sync step is the one build risk for this entry. The probe reads the server, so the app's events only count once DAVx5 has synced them, and it is UNVERIFIED whether the app itself asks for a sync when it saves an event, whether DAVx5 accepts a plain-http server address here, and whether the tool's Android driver can move between DAVx5 and the calendar app inside one run. If the driver cannot do the sync, the fallback is a DAVx5 sync interval short enough that the sync happens during the run's settle wait, or a manual sync step in hand validation.

## Trigger invariance
The bug is in the duplicate path (EventInfoFragment.duplicateEvent joins the addresses with no delimiter): any path that duplicates an event with two or more guests hits it. The report's own steps, a different entry point to the same duplicate action (e.g. duplicating from a list view instead of the event view), and the website-memory path all end at the same duplicate call, so the bug appears after all three. To be confirmed by hand (section 6).

## Memory-sensitivity score
Re-scored 2026-12-09 against the P1–P9 wording in crawler-prompt section 3.2 (SELECTION-CRITERIA.md section 2). Total 13, P4 = 2, P9 = 2.
- P1 = 1: the editor is reached through the event view and its ⋮ menu — two menu levels, labelled controls.
- P2 = 2: the task carries a title, two guest addresses, a calendar, a date and two times — 7 values.
- P3 = 2: part 2 (the duplicate) uses what part 1 created (the event with its guests).
- P4 = 2: the bug acts at the last saving step (saving the duplicate).
- P5 = 1: some labels are shared (title, date, time); the website calls them "Attendees" where the app says "Guests". UNVERIFIED field-by-field: the website label "Attendees" was not checked against the website; hand validation must confirm it.
- P6 = 1: the editor shows the merged address as one invalid chip — the wrong value is visible but easy to miss.
- P7 = 1: partly seeded — the calendar is seeded by [[prepare]]; the event is created in the app during the task.
- P8 = 1: about 24 actions, so agent steps are about 24–36 (1.0–1.5x actions), midpoint about 30, band 20–35.
- P9 = 2: the fix is in the shared duplicate path, so every valid path to the duplicate action hits the bug (see Trigger invariance).

## Confidence: high
The reporter names the exact cause in the code (duplicateEvent joining with no delimiter), the fix is a one-line targeted change, the release note names the behaviour, and the maintainer merged it and closed the report. The one open point is the DAVx5 sync step (see Needs).

## Checkpoints (draft: not yet checked against a run)
Value-free since 2026-12-10: in report mode each agent chooses its own values and ends every name with the run code.
- Added guests to an event | web: did~@ | app: did~@
- Saved the event | web: did~Save|Done | app: did~^tap "DONE"|^tap "Done"
- Tapped Duplicate | web: did~Duplicate | app: did~Duplicate
- Saved the duplicate | web: did~Save|Done | app: did~^tap "DONE"|^tap "Done"

