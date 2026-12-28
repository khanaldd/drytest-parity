# kitshn #352: Ignored ingredients for shopping list are preselected instead of disabled

- Report:           https://github.com/kitshn-app/kitshn/issues/352 (opened 2026-03-16)
- The fix:          "fix(shopping): respect ignore_shopping value of foods in RecipeAddToShoppingDialog.kt (resolved #352)", in 2.0.9
- APK before fix:   2.0.8, versionCode 20080
- APK after fix:    2.0.9, versionCode 20090 (see apk-after.txt)
- Server version:   Tandoor Recipes 2.6.4
- Server API check: GET /api/shopping-list-entry/ -> the entries' foods
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/kitshn-352 (read 2026-12-23)

## Symptom on the server (one sentence)
When a recipe is added to the shopping list from the app, the foods marked "ignore for shopping" (salt, water) are stored on it too.

## Steps in the app (after connecting)
1. Open the recipe Parity Stew.
2. Open its menu.
3. Choose to add it to the shopping list.
4. Leave the preselected ingredients as they are.
5. Confirm. This is where the bug acts: salt and water are stored too.

## Neutral goal (the task without the symptom)
Sign in to the Tandoor server {server} as the user '{username}' with the password <<password>>. Then add the ingredients of the recipe 'Parity Stew' to the shopping list, with the selection the dialog offers.

## Expected difference
Website stores: shopping-list entries for flour, tomato and onion
App (before fix) stores: shopping-list entries for flour, tomato, onion, salt and water

## Needs
A Tandoor space with the account tester, the recipe 'Parity Stew' with salt, water, flour, tomato and onion, of which salt and water are marked "ignore for shopping", and an empty shopping list.
