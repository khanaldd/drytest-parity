# Validation: kitchenowl-759 (skeleton — repo-only mode, not run)

This file is a skeleton. The eight by-hand steps of section 6.2 were NOT done (no emulator,
no Docker, no adb in repo-only mode). Nothing below is a result. Fill it in during hand validation.

## APKs
- Before: 0.6.15 (build 113, GitHub release) — see apk-before.txt. Result: (empty — did the recipe land a day early in the planner?)
- After: 0.7.1 (build 115, GitHub release) — see apk-after.txt. Result: (empty — did the recipe land on the picked date?)

## Reproduction in the buggy APK
Steps taken by hand, with screenshots in validation/ (PNG, under 300 KB each, at most 12):
Result: (empty — see kitchenowl-759 bug.md Expected difference. Confirm in particular: the recipe was planned for the day before the picked date; the timezone was Europe/Amsterdam on the container and the emulator; the recipe-page add-to-planner path was used, not the Recent-Recipes path.)

## Fixed APK
Same task in the fixed release:
Result: (empty — see bug.md Expected difference)

## Seed check
Starting state made by the recipe (KitchenOwl backend 0.7.1; web 0.7.1; empty database; timezone Europe/Amsterdam):
Result: (empty — did the backend and web start, and did the app accept http://10.0.2.2:9304 as the server address?)

## Website
Same task on the KitchenOwl web UI 0.7.1:
Result: (empty — did the web add-to-planner store the picked date? What are the web UI's exact labels for sign-up, household creation, the recipe form, and add-to-planner?)

## Trigger invariance
| Path | Bug after it? |
|---|---|
| Report's own steps | (empty) |
| A different entry point to the same form | (empty — the planner-page add path used local end-of-day pre-fix and was correct in CEST; the fix changed it to UTC midnight too, so hand validation must check whether it shows the bug in any timezone) |
| The website-memory path | (empty) |

## Result
(empty — accepted / rejected, and why)
