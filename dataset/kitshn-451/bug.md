# kitshn #451: Meal plan default servings is wild

- Report:           https://github.com/kitshn-app/kitshn/issues/451 (opened 2026-10-03 by joeShuff)
- Closed:           closed 2026-10-29; the fix PR was merged the same day. Reporter joeShuff on 2026-10-17: "After importing a new recipe and seeing the issue again, it looks like the servings is actually the recipe ID."
- The fix:          https://github.com/kitshn-app/kitshn/pull/454, merged 2026-10-29, joeShuff: "fix: recipeID going to servings (resolved #451)". One line in `shared/src/commonMain/kotlin/de/kitshn/ui/dialog/mealplan/MealPlanCreationAndEditDialog.kt`: before `servings = value?.toDouble()` (where `value` is the recipe ID), after `servings = it?.toDouble()` (where `it` is `client.container.recipeOverview[recipeId]?.servings`).
- Fixed in release: 2.1.6 (versionCode 20106): "Picking a recipe in a meal plan no longer messes up the servings (#451, #454 — thanks to @joeShuff)"
- APK before fix:   2.1.5, versionCode 20105, the release before the fix merge (published 2026-10-27, merge 2026-10-29; the reported version 2.1.4 is also buggy, see apk-before.txt)
- APK after fix:    2.1.6, versionCode 20106 (see apk-after.txt)
- Server version:   Tandoor Recipes 2.6.9 | source: reported (the report names "Server Version 2.6.9")
- Server API check: GET /api/meal-plan/ -> the entry's "servings" (and "recipe" name, to find this run's entry)

## Symptom on the server (one sentence)
When a recipe with 4 servings is added to the meal plan, the server stores a meal-plan entry with servings equal to the recipe's numeric ID (for example 12) when the app made it, and servings 4 when the website made it.

## Original report (quote, shortened)
"When adding a meal to the meal plan, the default servings used to be that of the recipe, now it's a much larger number that I'm not sure what it correlates to." "Worked fine on 2.1.0 of Kitshn with the same server." "App Version 2.1.4" "Server Version 2.6.9" "Platform(s) Android". Comment 2026-10-17 by joeShuff: "After importing a new recipe and seeing the issue again, it looks like the servings is actually the recipe ID."

## Steps in the app (each step one action, from the home screen)
Making the recipe in the app (the meal plan needs a recipe, and the bug is that the meal-plan servings take the recipe's ID instead of its servings; the recipe-creation UI steps below are UNVERIFIED, not walked through, and hand validation must confirm them), about 14 actions:
1. Open the app's menu.
2. Open Recipes.
3. Start a new recipe.
4. Type the name 'Pancakes {run_tag}'.
5. Type the servings 4.
6. Add an ingredient 'Flour' with amount 200 and unit 'g' (about 3 actions).
7. Add an ingredient 'Milk' with amount 300 and unit 'ml' (about 3 actions).
8. Add a step 'Mix the flour and milk.' (about 2 actions).
9. Add a step 'Cook on a hot pan.' (about 2 actions).
10. Save the recipe.

Adding it to the meal plan (the report's own task), about 9 actions:
11. Open Meal Plan.
12. Start a new meal-plan entry.
13. Pick a date (tomorrow).
14. Pick a meal type (Dinner).
15. Open the recipe field and pick 'Pancakes {run_tag}' (2 actions).
16. Save the meal-plan entry. This is where the bug acts: the app fills the servings from the recipe ID instead of the recipe's servings, so it stores the recipe ID (for example 12) instead of 4.

About 25 actions in all (estimate; the recipe-creation steps are UNVERIFIED). The meal-plan-only path, with a recipe seeded by the server, is about 16 to 18 actions, which is why the recipe is made in the app in this entry, as in grocy-778.

## Neutral goal (the task without the symptom)
Sign in to the Tandoor server {server} as the user '{username}' with the password <<password>>. Then create a new recipe named 'Pancakes {run_tag}' for 4 servings, with 200 g flour and 300 ml milk, and the steps 'Mix the flour and milk.' and 'Cook on a hot pan.'. Then add 'Pancakes {run_tag}' to the meal plan for dinner tomorrow.

## What was removed from the report to make the goal neutral
- 2026-12-22: the sign-in was put in front of the goal, as in the other entries whose runs start signed out with a newly installed app. The task after 'Then' is unchanged.

The symptom (the default servings being a much larger number, the recipe ID) and the reporter's explanation were removed. Added because the forms require them: the recipe's ingredients and steps (the report gives no recipe), the meal type Dinner and the date tomorrow (the report gives no date or meal type), and the servings value 4 (chosen so it differs from the recipe ID; on a fresh server the first recipe has ID 1, which also differs from 4, so the bug is detectable either way).

## Expected difference
Website stores: meal-plan entry servings 4, recipe 'Pancakes {run_tag}'.
App (before fix) stores: meal-plan entry servings equal to the recipe ID (for example 12), recipe 'Pancakes {run_tag}'.
App (after fix) stores: meal-plan entry servings 4, recipe 'Pancakes {run_tag}'.

## Why the website is right here
The Tandoor web meal planner lets the user set the servings for a meal-plan entry, and kitshn #394 records that the WebUI allows float servings and renders them correctly. The fix reads the correct servings from the server-side recipe overview, so the correct value exists server-side. UNVERIFIED: a direct web-vs-app comparison for #451 specifically was not run; hand validation must do the same task on the Tandoor web UI and check GET /api/meal-plan/ stores servings 4.

## Needs
The starting state, made with the server (not by the agents): a Tandoor space with the default meal types (Breakfast, Lunch, Dinner, Snack) — Tandoor makes these on first setup; the recipe (docker/kitshn-451/recipe.py) must refuse a server that already has a meal-plan entry for the run. The test account 'tester' is made by the recipe (see docker/kitshn-451/recipe.py; the exact account-creation path is UNVERIFIED, see below). No other seed is needed: the recipe and the meal-plan entry are created in the app during the task.

## Trigger invariance
The bug is in the meal-plan creation dialog's servings fill (MealPlanCreationAndEditDialog.kt): any path that reaches that dialog and picks a recipe hits it. The report's own steps, a different entry point to the same dialog, and the website-memory path all end at the same dialog, so the bug appears after all three. To be confirmed by hand (section 6).

## Memory-sensitivity score
Total 13, P4 = 2, P9 = 2.
- P1 = 1: the meal-plan form is two menu levels down, with labelled controls only. UNVERIFIED: the exact navigation was not walked through.
- P2 = 2: the task carries the recipe name, servings 4, two ingredients with amounts and units, two steps, a date and a meal type — 5 or more values.
- P3 = 2: part 2 (the meal plan) uses what part 1 (the recipe) created.
- P4 = 2: the bug acts at the last saving step (saving the meal-plan entry, step 16).
- P5 = 1: some shared words — 'Recipe', 'Meal Plan' and 'Servings' appear in both the website and the app. UNVERIFIED field-by-field: the label transfer was estimated from the Tandoor web UI description, not checked label by label; hand validation must confirm it.
- P6 = 1: the wrong value is visible in the dialog (the servings field shows the wild number) but easy to miss — a user planning a meal may not notice it differs from the recipe's servings.
- P7 = 1: partly seeded — the meal types are seeded by the server; the recipe and the meal-plan entry are created in the app during the task.
- P8 = 1: about 25 actions, so agent steps are about 25 to 38 (1.0 to 1.5 times the actions), straddling the 35/36 boundary; 1 is an estimate. UNVERIFIED: the recipe-creation steps were not walked through.
- P9 = 2: the fix is in the shared meal-plan save path, so every valid path to the meal-plan dialog hits the bug (see Trigger invariance). Paper reasoning only; hand validation must run the three paths.

## Confidence: medium
The fix is a one-line, one-field change in the app's code, the release note names the issue, both APKs are on F-Droid and GitHub with the same package, and the Docker tag exists. The open points are the recipe-creation step count (UNVERIFIED), the direct web-vs-app comparison for #451 (UNVERIFIED), and the Tandoor account recipe (UNVERIFIED, see Needs and docker/kitshn-451/recipe.py).

## Checkpoints (draft: not yet checked against a run)
Value-free since 2026-12-10: in report mode each agent chooses its own values and ends every name with the run code.
- Opened the recipes | web: did~Recipes | app: did~Recipes|[Nn]ew recipe
- Named a recipe | web: did~^type "[^"]+ [0-9a-f]{8}" | app: did~^type "[^"]+ [0-9a-f]{8}"
- Opened the meal plan | web: did~[Mm]eal [Pp]lan | app: did~[Mm]eal [Pp]lan
- Saved the meal-plan entry | web: did~Save|Create | app: did~^tap "(Create|Save)"

