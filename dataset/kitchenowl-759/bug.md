# KitchenOwl #759: Recipe added to the meal planner lands one day early

- Report:           https://github.com/TomBursch/kitchenowl/issues/759 (opened 2025-06-01 by LunarNL)
- Closed:           closed 2025-06-03; fix PR #762 merged 2025-06-03
- The fix:          PR #762 "Use UTC for planner everywhere", merge commit 222123f714494c2167e8f6d005e4e56e92d41daa, 2025-06-03. 7 files: backend `app/controller/planner/planner_controller.py` (+16/-20) and `app/models/planner.py` (+3/-3), plus the shared Flutter client `lib/cubits/planner_cubit.dart` (+4/-1), `lib/models/planner.dart` (+3/-2), `lib/pages/household_page/planner.dart` (+3/-5), `lib/pages/recipe_page.dart` (+4/-1), and a test conftest change. The client change that matters: the recipe page used to send the picked date as a local-midnight timestamp (it was missing the `toEndOfDay` the planner page had), and now sends `DateTime.utc(year, month, day)` midnight UTC; the server used to read the timestamp with `datetime.fromtimestamp()` in server-local time and now reads it with `timezone.utc` and takes the date; the planner model now normalizes a parsed date to UTC midnight and matches year+month+day instead of the day only.
- Fixed in release: app v0.7.1 (build 115, see apk-after.txt); backend and web v0.7.1 (see app.txt). Containment proven both ways by the GitHub compare API: the merge commit is 10 commits ahead of v0.6.15 (not in it) and v0.7.1 is 36 commits ahead of the merge commit (in it). No v0.7.0 release exists; v0.7.1 is the first release with the fix.
- APK before fix:   v0.6.15, build 113 (see apk-before.txt)
- APK after fix:    v0.7.1, build 115 (see apk-after.txt)
- Server version:   KitchenOwl backend v0.7.1, image tombursch/kitchenowl-backend:v0.7.1 (Docker Hub tag verified 2026-12-09, pushed 2025-06-29) | web frontend v0.7.1, image tombursch/kitchenowl-web:v0.7.1 (Docker Hub tag verified 2026-12-09, pushed 2025-06-29). The backend image also exists as tombursch/kitchenowl:v0.7.1 (Docker Hub tag verified 2026-12-09, pushed 2025-06-29).
- Server API check: the planner endpoints under the backend REST API (see app.txt; the exact planner path and the probe path are UNVERIFIED)

## Symptom on the server (one sentence)
When a recipe is added to the meal planner from the recipe page, the recipe is stored for the day before the picked date instead of the picked date, when the app made the plan, and it is stored for the picked date, when the website made it.

## Original report (quote, shortened)
"When adding a recipe to the mealplan (recipe tab > open recipe > select date > pick date > OK) and then looking at the meal plan, the recipe was added a day earlier to the plan than the one I selected. Same issue is happening in the Android app."

Second reporter (IM-markus1909, 2025-06-01): "I have the exact same problem. How does KitchenOwl determine the timezone? I'm in Europe/Vienna, maybe thats the issue here?" Both reporters were on CEST (UTC+2).

Maintainer-side confirmation (crosspolar, 2025-06-03): "I can reproduce it with the production server but not local in the development and only for plans added from the recipe directly. Plans added from Recent-Recipes are fine. I guess it's from the missing `toEndOfDay` in `recipe_page.dart`?" And: "all recipes are currently added to the last minute of the respective day (23:59:59), but I forgot the `toEndOfDay()` for the recipe_page. As a result, all recipes were added to hour:minute:second 00:00:00. ... Without adding the recipe to the last minute, it switches the day when returning from the server." He confirmed the PR fixed it.

## Steps in the app (each step one action, from the home screen after sign-in)
Sign up, about 4 actions (UNVERIFIED: the exact KitchenOwl sign-up labels were not walked through):
1. Type the server address 'http://10.0.2.2:9304'.
2. Type the username 'tester'.
3. Type the password.
4. Tap Sign up.

Create a household, about 2 actions (UNVERIFIED: the exact household-creation labels were not walked through):
5. Type the household name 'Test household'.
6. Tap Create household.

Create the recipe, about 9 actions (UNVERIFIED: the exact recipe-form labels were not walked through):
7. Open Recipes.
8. Tap New recipe.
9. Type the recipe name 'Pasta {run_tag}'.
10. Type the description 'Weeknight pasta'.
11. Type the ingredient name 'Tomatoes'.
12. Type the amount '400'.
13. Pick the unit 'g'.
14. Set the servings to '4'.
15. Save the recipe.

Add it to the planner, about 7 actions:
16. Open the recipe 'Pasta {run_tag}'.
17. Tap Add to planner.
18. Pick the date 2 days from today.
19. Tap OK. This is where the bug acts: on the buggy APK the picked date is sent as a local-midnight timestamp, and the server stores the day before it in a UTC+X timezone. On the fixed APK the picked date is sent as UTC midnight and the server stores the picked date.
20. Open the Planner.
21. Read the day the recipe is planned for.
22. Compare it with the picked date.

About 22 actions in the app, plus no setup actions the agents do not do (the account, household, and recipe are all made during the task; see Needs). About 22 actions in all (estimate; the sign-up, household, and recipe-form labels are UNVERIFIED). The bug acts at the last saving step, step 19.

## Neutral goal (the task without the symptom)
Sign in to the KitchenOwl server {server} as the user '{username}' with the password <<password>>. Use the household 'Test household', which is already there (the list can take a moment to load). Then create a recipe named 'Pasta {run_tag}' with the description 'Weeknight pasta' for 4 servings, with the ingredient 'Tomatoes', 400 g. Then add 'Pasta {run_tag}' to the meal planner for the date 2 days from today.

## What was removed from the report to make the goal neutral
- 2026-12-22: every run is told to use the household that is already there. The app shows "No households, start by creating one!" for a moment after signing in, and both app runs of 2026-12-22 made one of their own, which the planner probe does not read.
- 2026-12-22: the sign-in was put in front of the goal, as in the other entries whose runs start signed out with a newly installed app. The task after 'Then' is unchanged.

The symptom (the recipe landing a day early in the planner) was removed. Added because the forms require them: the recipe name 'Pasta {run_tag}', the ingredient 'Tomatoes' 400 g, the servings '4', and the picked date 2 days from today.

## Expected difference
Website stores: the recipe 'Pasta {run_tag}' planned for the picked date (2 days from today).
App (before fix) stores: the recipe 'Pasta {run_tag}' planned for the day before the picked date (1 day early).
App (after fix) stores: the recipe 'Pasta {run_tag}' planned for the picked date.

## Why the website is right here
The website is the KitchenOwl web UI (Flutter Web build v0.7.1, tombursch/kitchenowl-web:v0.7.1) talking to the same backend (tombursch/kitchenowl-backend:v0.7.1). The fix lives in the shared Flutter client code (`kitchenowl/lib/`) compiled into both the web build and the Android APK, and in the backend planner code shared by all clients. The website run uses the fixed web build, so it sends the picked date as UTC midnight and the server stores the picked date; the buggy APK (v0.6.15) sends the picked date as local midnight, and the fixed server reads it as a UTC date, storing the day before. The bug needs a UTC+X timezone to show: both reporters were on CEST (UTC+2), and the second reporter could not reproduce it in local development. The run must set the timezone to Europe/Amsterdam on the container and on the emulator; in UTC or a UTC-X zone the buggy client sends a timestamp the server reads as the right date, so there is no differential. UNVERIFIED: the KitchenOwl web UI's exact add-to-planner flow was not walked through; hand validation must confirm the website offers the same recipe-page add-to-planner path with the same date picker and stores the picked date.

## Needs
The starting state, made with the server (not by the agents): a KitchenOwl backend at v0.7.1 and a KitchenOwl web frontend at v0.7.1, with an empty database, and the timezone set to Europe/Amsterdam on the container and on the emulator. The account 'tester' and the household 'Test household' are made with the server (docker/kitchenowl-759/recipe.py, changed 2026-12-10: the tool needs the account's API key to read the planner, and the app and the website both ask for a household before anything else); no recipe or plan is seeded: the recipe 'Pasta {run_tag}' (description 'Weeknight pasta', 1 ingredient 'Tomatoes' 400 g, 4 servings) is made during the task, then planned. The emulator is in America/New_York: the tool has no timezone setting, so it has to be put in a UTC+X timezone by hand before the buggy APK is tested. The picked date is 2 days from today.

## Score (real rubric, 16 of 18)
- P1 = 2: the form where the bug acts (recipe detail, then the date picker) is three levels down: Recipes tab, open the recipe, add to planner with a date picker.
- P2 = 2: the task carries 8 values (household name, recipe name, description, ingredient name, ingredient amount, ingredient unit, servings, picked date).
- P3 = 2: the recipe must exist before it can be added to the meal planner.
- P4 = 2: the bug acts at the last saving step (the OK that stores the planned date).
- P5 = 2: identical Flutter UI strings on the web build and the app (same Flutter codebase).
- P6 = 2: silent wrong value, no error.
- P7 = 1: partly seeded (fresh server; the account, household, and recipe are created in the journey).
- P8 = 1: about 22 actions.
- P9 = 2: the fix is in the shared planner path (the Flutter client code shared by the web build and the APK, plus the backend planner code shared by all clients), so every valid path that adds a recipe to the planner hits it.
