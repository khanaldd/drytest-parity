# Validation: kitshn-451 (skeleton — repo-only mode, not run)

This file is a skeleton. The eight by-hand steps of section 6.2 were NOT done (no emulator,
no Docker, no adb in repo-only mode). Nothing below is a result. Fill it in during hand validation.

## APKs
- Before: 2.1.5 (versionCode 20105, F-Droid / GitHub release) — see apk-before.txt. Result: (empty — was the meal-plan entry's servings the recipe ID?)
- After: 2.1.6 (versionCode 20106, F-Droid / GitHub release) — see apk-after.txt. Result: (empty — was the meal-plan entry's servings 4?)

## Reproduction in the buggy APK
Steps taken by hand, with screenshots in validation/ (PNG, under 300 KB each, at most 12):
Result: (empty — see kitshn-451 bug.md Expected difference)

## Fixed APK
Same task in the fixed release:
Result: (empty — see bug.md Expected difference)

## Seed check
Starting state made by the recipe (default meal types; test account 'tester'):
Result: (empty — did the recipe make the account and did the server have the default meal types? Was the Tandoor account-creation path in recipe.py correct?)

## Website
Same task on Tandoor 2.6.9's web UI:
Result: (empty — did the web meal-plan entry store servings 4? What are the web UI's exact labels for recipe creation and meal-plan entry?)

## Trigger invariance
| Path | Bug after it? |
|---|---|
| Report's own steps | (empty) |
| A different entry point to the same form | (empty) |
| The website-memory path | (empty) |

## Result
(empty — accepted / rejected, and why)
