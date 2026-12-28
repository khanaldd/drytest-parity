# Grocy Android #585: Ingredient amount set in the recipe view not correctly passed to the server

- Report:           https://github.com/patzly/grocy-android/issues/585 (opened 2022-10-12)
- The fix:          commit cab3872a, in 3.0.0
- APK before fix:   2.3.0, versionCode 42
- APK after fix:    3.0.0, versionCode 43 (see apk-after.txt)
- Server version:   grocy 3.3.1
- Server API check: GET /api/objects/recipes_pos: amount and qu_id
- Record from:      our own search of the projects' issues (dataset/CANDIDATES.md, 2026-12-24)

## Symptom on the server (one sentence)
An ingredient of 500 grammes is stored with the amount 500 in the product's stock unit, kilogrammes.

## Steps in the app (after connecting)
1. Open Recipes and press +.
2. Type the name of the recipe.
3. Open Ingredients and press +.
4. Choose the product Langkornreis.
5. Choose the unit Gramme and type 500.
6. Save the ingredient. This is where the bug acts.
7. Save the recipe.

## Neutral goal (the task without the symptom)
Sign in to the grocy server {server} as the user '{username}' with the password <<password>> (if the app asks for an API key instead, use <<token>>). The product 'Langkornreis' is there already, with the units Kilogramme and Gramme. Then create the recipe 'Parity rice' and add 500 Grammes of 'Langkornreis' as an ingredient.

## Expected difference
Website stores: the amount 0.5
App (before fix) stores: the amount 500

## Needs
A grocy server with one user, the units Kilogramme and Gramme (1000 to 1) and the product Langkornreis that is kept in kilogrammes, as in the report.
