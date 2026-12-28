# Validation: fossify-641 (skeleton — repo-only mode, not run)

This file is a skeleton. The eight by-hand steps of section 6.2 were NOT done (no emulator,
no Docker, no adb in repo-only mode). Nothing below is a result. Fill it in during hand validation.

## APKs
- Before: 1.6.1 (versionCode 11, GitHub release) — see apk-before.txt. Result: (empty — did the server keep the moved occurrence at 18:00?)
- After: 1.6.2 (versionCode 12, GitHub release) — see apk-after.txt. Result: (empty — did the server store the moved occurrence at 19:00?)

## Reproduction in the buggy APK
Steps taken by hand, with screenshots in validation/ (PNG, under 300 KB each, at most 12):
Result: (empty — see fossify-641 bug.md Expected difference)

## Fixed APK
Same task in the fixed release:
Result: (empty — see bug.md Expected difference)

## Seed check
Starting state made by [[prepare]] (one calendar 'cal{run_tag}' per run) and the recipe (Calendar app enabled):
Result: (empty — did MKCALENDAR make the calendar, and did the recipe enable the Calendar app?)

## Website
Same task on Nextcloud 31.0.6's Calendar web UI:
Result: (empty — did the server store the master at 18:00 and the moved occurrence at 19:00?)

## Trigger invariance
| Path | Bug after it? |
|---|---|
| Report's own steps | (empty) |
| A different entry point to the same form | (empty) |
| The website-memory path | (empty) |

## DAVx5 sync
The app's events only reach the server after a DAVx5 sync:
Result: (empty — did the app ask for a sync on save, or did the agent have to sync in DAVx5? Did DAVx5 accept the plain-http server address?)

## Buggy exception, exact stored form
The fix message says the exception is synced with the wrong timestamp; hand validation should record whether the server holds the exception at 18:00 or holds no exception at all:
Result: (empty)

## Result
(empty — accepted / rejected, and why)
