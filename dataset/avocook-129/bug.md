# AvoCook #129: [Bug] Insertion of newlines breaks editing flow

- Report:           https://github.com/Logarex/AvoCook/issues/129 (opened 2026-11-08 by shaaati)
- The fix:          in 5.0.1 (the developer promised it for the next version; no commit is named)
- APK before fix:   5.0.0, versionCode 40
- APK after fix:    5.0.1 (the proof names no versionCode) (see apk-after.txt)
- Server version:   Nextcloud 31.0.4 (the proof's) with the Cookbook app 0.11.12 (the newest one for Nextcloud 31 when the report was written; neither the report nor the proof names a version)
- Server API check: GET /index.php/apps/cookbook/api/v1/recipes/{id} -> recipeIngredient, recipeInstructions
- Record from:      https://github.com/khanaldd/datasettest-parity; a copy is in proof/

## Symptom on the server (one sentence)
After the edited recipe was saved, the server holds it without the second ingredient: the changes made before the recipe was loaded anew are lost.

## Steps in the app (after connecting)
1. Add a new recipe 'Onion soup' with the ingredient '2 onions' and the step 'Cut the onions'.
2. Save it.
3. Open the recipe and choose Edit.
4. Add the second ingredient '3 carrots'.
5. Tap the step, insert a new line at its end and type 'Cook for ten minutes'. This is where the bug acts: the recipe is loaded anew and the changes are gone.
6. Save the recipe.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. The Cookbook app is there, without a recipe. For the report's example use a recipe named 'Onion soup' with the ingredient '2 onions' and the step 'Cut the onions'; the second ingredient is '3 carrots', and the text after the new line in the step is 'Cook for ten minutes'. Save the recipe when you have made the changes. Then create this recipe in the Cookbook and save it. After that edit it: add the second ingredient, insert a new line at the end of the step, type the text after it, and save the recipe.

## Expected difference
Website stores: the recipe with '3 carrots' and with 'Cook for ten minutes'
App (before fix) stores: the recipe as it was first saved, with '2 onions' only

## Needs
A Nextcloud server with the Cookbook app and the account tester, without a recipe.
