# Grocy Android #731: Adding new item to shopping list reverts to previous shopping list

- Report:           https://github.com/patzly/grocy-android/issues/731 (opened 2023-06-25 by jeffse)
- The fix:          in 3.3.0; its release notes name the report ("Fixed: Adding new item to shopping list reverts to previous shopping list (#731)")
- APK before fix:   3.2.1, versionCode 47
- APK after fix:    3.3.0, versionCode 48 (see apk-after.txt)
- Server version:   grocy 3.3.2
- Server API check: GET /api/objects/shopping_list -> shopping_list_id
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/above-15-steps/grocy-731 (read 2026-12-23)

## Symptom on the server (one sentence)
The entry for a product that was made on the way is on grocy's first shopping list and not on the one that was chosen.

## Steps in the app (after connecting)
1. On the start screen press New entry beside the shopping list.
2. Open the choice of the shopping list and pick Weekend.
3. Type the name of a product that does not exist yet and press the cloud button.
4. Choose Create new product and use input as name, and go on.
5. Give the product its location and its unit, and press the cloud button. This is where the bug acts: the entry is back on the first list.
6. Set the amount to 2 and press the cloud button.

## Neutral goal (the task without the symptom)
Sign in to the grocy server {server} as the user '{username}' with the password <<password>> (if the app asks for an API key instead, use <<token>>). Then add an entry to the shopping list 'Weekend': 2 pieces of 'Oats {run_tag}', a product that does not exist yet and is made on the way, kept in the location 'Pantry' and counted in the unit 'Piece'.

## Expected difference
Website stores: the entry with the number of the list Weekend (2)
App (before fix) stores: the entry with the number of the first list (1)

## Needs
A grocy server with the account tester and two empty shopping lists, 'Shopping list' and 'Weekend'; the locations Fridge and Pantry, the units Piece and Pack, no product.
