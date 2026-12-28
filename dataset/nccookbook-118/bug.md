# Nextcloud Cookbook (Flutter app) #118: NoSuchMethodError: addAll

- Report:           https://github.com/Teifun2/nextcloud-cookbook-flutter/issues/118 (opened 2022-03-27 by nicofrand)
- Closed:           completed 2022-04-10 by commit 67c20e2 ("Fixes #118"); two users confirmed it ("+1 The same error :(", "Same error with the version from Google Playstore."); the maintainer on 2022-04-09: "I found the issue and creating a fix."
- The fix:          https://github.com/Teifun2/nextcloud-cookbook-flutter/commit/67c20e26a09bdc4b4ac2d74073191b73215492d1 ("Fixes #118", 2022-04-09; the same change as f3bf4208 on the develop branch). `Recipe.toJson()` in lib/src/models/recipe.dart did `(remainingData['nutrition'] as Map).addAll(nutrition)`, which throws when the recipe has no nutrition map, and a new recipe (`Recipe.empty()`, empty remainingData) never has one; the fix sets `remainingData['nutrition'] = nutrition` in that case.
- Fixed in release: 0.7.6 (versionCode 21): "- Bugfixes" (fastlane changelog 21.txt, the same as the GitHub release note "- Bugfixes / - Markdown Support in Description field / - Category Autocomplete")
- APK before fix:   0.7.5, versionCode 20, the last release before the fix and the F-Droid build of the report's date ("I installed the latest version from Fdroid") (see apk-before.txt)
- APK after fix:    0.7.6, versionCode 21 (see apk-after.txt)
- Server version:   Nextcloud 23.0.3 with Cookbook 0.9.10 | source: inferred (newest Nextcloud release before the report date: v23.0.3, GitHub release published 2022-03-24; newest Cookbook release then: v0.9.10, 2022-03-04)
- Server API check: GET /index.php/apps/cookbook/api/recipes -> name, recipe_id; GET /index.php/apps/cookbook/api/recipes/{id} -> name, description, recipeCategory, recipeYield, prepTime, cookTime, totalTime, recipeIngredient, recipeInstructions

## Symptom on the server (one sentence)
A recipe filled in by hand in the app (name, description, category, servings, three times, ingredients and
instructions) is never stored: the app shows an error ("NoSuchMethodError: addAll" in the report's title) and sends
no request, so GET /api/recipes lists no such recipe; the website stores the recipe with every field.

## Original report (quote, shortened)
"I cannot create a recipe manually. I installed the latest version from Fdroid." Steps: "1. Click the + button to
create the recipe 2. Fill the inputs (at least title, duration, ingredients, steps)". "Expected behavior: The recipe
is created." "Actual behavior: An error is thrown and displayed." A second user: "Same error with the version from
Google Playstore."

## Steps in the app (each step one action, from the home screen)
Draft from the app's source at tag 0.7.5 (lib/src/screens/category/category_screen.dart,
lib/src/screens/form/recipe_form.dart, lib/src/widget/input/*.dart, assets/i18n/en.json); not yet run.
Part 0, sign in (blank start): "Server URL", "Username", "Password", "Login" (about 4).
Part 1, open the form: 1. tap the "+" button at the bottom right of the categories screen ("Create Recipe" opens).
Part 2, fill the form: 2. type the name into "Recipe Name:". 3. type the description into "Recipe Description:".
4. type 'Breakfast' into "Category:". 5. replace the 1 in "Servings:" with 4. 6. type 10 into "Minutes" of
"Preparation time:". 7. type 20 into "Minutes" of "Cooking time:". 8. type 30 into "Minutes" of "Total time:".
9. scroll down to "Ingredients:". 10. tap its add button. 11. type '200 g flour'. 12. tap add. 13. type '2 eggs'.
14. tap add. 15. type '300 ml milk'. 16. tap the add button of "Instructions:". 17. type 'Mix the flour and the
eggs'. 18. tap add. 19. type 'Whisk in the milk'. 20. tap add. 21. type 'Fry the batter in a hot pan'. 22. scroll to
the end of the form.
Part 3, save: 23. tap "Create": the bug acts here (Recipe.toJson throws before the request; nothing is stored).
About 23 actions after the sign-in.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. Then, in the Cookbook, create a new recipe named 'Pancakes {run_tag}' with the description 'Fluffy pancakes for breakfast', the category 'Breakfast', 4 servings, a preparation time of 10 minutes, a cooking time of 20 minutes and a total time of 30 minutes, the three ingredients '200 g flour', '2 eggs' and '300 ml milk', and the three instructions 'Mix the flour and the eggs', 'Whisk in the milk' and 'Fry the batter in a hot pan'. Save the recipe.

## What was removed from the report to make the goal neutral
The error ("NoSuchMethodError: addAll", "An error is thrown and displayed") and the expected and actual lines. The
report names no recipe: the name, the description, the category, the servings, the three times, the ingredients and
the instructions are ours, one value for each input the reporter lists ("at least title, duration, ingredients,
steps") plus the description, category and servings the same form asks for. The run's tag is added to the name so
each run makes and removes its own recipe.

## Expected difference
Website stores: a recipe 'Pancakes {run_tag}' with recipeCategory 'Breakfast', recipeYield 4, prepTime 10 minutes,
cookTime 20 minutes, totalTime 30 minutes (ISO 8601 durations such as PT0H10M; the exact form UNVERIFIED), the three
ingredients and the three instructions in order.
App (before fix) stores: nothing (GET /api/recipes has no recipe named 'Pancakes {run_tag}').
App (after fix) stores: the same recipe as the website.

## Why the website is right here
The website is the Cookbook server app's own editor, which posts the recipe to the same API. The fault is in the
Flutter app's model only: its toJson threw before any request was sent, and the fix changes only that line of the app.
The same line also broke saving edits of recipes whose nutrition is an empty list (#110: "This should be fixed with
version 0.7.6").

## Needs
Nextcloud 23.0.3 with the Cookbook app 0.9.10 installed from its release tarball
(https://github.com/nextcloud/cookbook/releases/download/v0.9.10/Cookbook-0.9.10.tar.gz) and enabled, and the test
account (the image's admin). Nothing else: the report starts from an empty form. Optional, not from the report: one
recipe in the category 'Breakfast' made through the API before the test (POST /api/recipes), so the categories
screen is not empty and 0.7.6's new category autocomplete offers 'Breakfast' (whether it is needed is UNVERIFIED).
Per run ([[cleanup]]): delete the recipe named 'Pancakes {run_tag}' (DELETE /api/recipes/{id}).

## Confidence: medium
The fix's diff shows the exception for every recipe without a nutrition map, which includes every new recipe, two
users confirmed the error, and both APKs carry the developer's key; the server versions are inferred, and the app's
labels come from its source, not from a run.

## Checkpoints (draft: not yet checked against a run)
Value-free since 2026-12-10: in report mode each agent chooses its own values and ends every name with the run code.
- Signed in | web: did~^type "<<password>>" | app: did~^type "<<password>>"
- Opened the new-recipe form | web: did~[Cc]reate recipe | app: screen~Create Recipe
- Typed the recipe's name | web: did~^type "[^"]+ [0-9a-f]{8}" | app: did~^type "[^"]+ [0-9a-f]{8}"
- Opened the ingredients | web: did~[Ii]ngredient | app: did~[Ii]ngredient
- Opened the instructions | web: did~[Ii]nstruction | app: did~[Ii]nstruction
- Saved the recipe | web: did~[Ss]ave | app: did~^tap "Create"

