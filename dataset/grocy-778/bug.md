# Grocy Android #778: Decimal places for display used for quantity unit conversion instead of input.

- Report:           https://github.com/patzly/grocy-android/issues/778 (opened 2023-09-11 by Dreytac)
- Closed:           closed 2023-09-30; the maintainer dominiczedler on 2023-09-30: "You are right, there was a wrong line in the code. Thanks!"
- The fix:          https://github.com/patzly/grocy-android/commit/0557ea4139fae843cabbd78ec6904b7c06225525, 2023-09-30, Dominic Zedler: "Fixed: On purchase page, decimal places for displaying prices were used for quantity unit conversion instead of decimal places for input (closes #778)". Changed `app/src/main/java/xyz/zedler/patrick/grocy/form/FormDataPurchase.java` (and `FormDataInventory.java`) plus the changelog.
- Fixed in release: 3.4.1 (versionCode 52): "Fixed: On purchase page, decimal places for displaying prices were used for quantity unit conversion instead of decimal places for input (#778)"
- APK before fix:   3.3.2, versionCode 50, the reporter's version ("App: v3.3.2", F-Droid build, see apk-before.txt)
- APK after fix:    3.4.1, versionCode 52 (see apk-after.txt). 3.4.0 is the first release that contains the fix commit (compare fix...v3.4.0: ahead), but the maintainer wrote in the 3.4.0 notes "This release has multiple bugs which lead to crashes, please use v3.4.1 instead!" and 3.4.1 fixes "Broken input handling on purchase page (#806)" — the purchase page itself was broken in 3.4.0 — so 3.4.1 is the first usable fixed release. 3.4.1 also contains the fix (compare fix...v3.4.1: ahead). 3.4.0 was only ever released as a GitHub asset (a different signer), never on F-Droid.
- Server version:   grocy 4.0.3 | source: reported (the report names "Grocy: v4.0.3")
- Server API check: GET /api/stock -> the product's "amount" and "value" (the stock_current view's "value" is SUM(price * amount) over the product's stock entries, so the correct price 0.0015/ml shows as value 4.50 and the buggy price 0.00 shows as value 0.00); GET /api/stock/products/{productId}/entries -> the entry's "price" for detail

## Symptom on the server (one sentence)
After buying 3 Litres of a product (purchase unit Litre, stock unit Millilitre) at a price of $4.50, the server stores a stock entry price of $0.00 when the app made the purchase, and $0.0015 per Millilitre when the website made it.

## Original report (quote, shortened)
"when purchasing products, if the purchase unit is different to the stock unit, the price is not calculated correctly." "It seems the conversion between units is using the `stock_decimal_places_prices_display` setting instead of the `stock_decimal_places_prices_input` setting." "if I set the input setting to `6` places and the display setting to `2` places, with a conversion between purchase and stock units of `3000` (3ltr purchase to 3000ml stock for instance) and a price of `$4.50`, it means it will be saved as `$0.00` as the conversion is `$0.0015` per stock unit." "Entering the purchase via the website works as intended with the `6` input and `2` display settings." "Grocy: v4.0.3" "App: v3.3.2"

## Steps in the app (each step one action, from the home screen)
Making the product (the task needs a product whose purchase unit differs from its stock unit; the report describes that product and its conversion, so the agent makes it in the app, as in grocy-758), about 13 actions:
1. Open the app's menu.
2. Open Master data.
3. Open Products.
4. Start a new product.
5. Type the name 'Milk {run_tag}'.
6. Open the location field and choose 'Fridge' (2 actions).
7. Open the quantity units and set the stock unit to 'Millilitre', the purchase unit to 'Litre', and the consume and price units to 'Millilitre' and 'Litre' (about 8 actions).
8. Save the product.

Buying it (the report's purchase), about 7 actions:
9. Go back to the start screen and open Purchase.
10. Type the product's name and pick it from the list (2 actions).
11. Type the amount 3.
12. Type the price 4.50.
13. Set no due date ("never overdue").
14. Save the purchase. This is where the bug acts: the app converts the price with the display setting (2 places) instead of the input setting (6 places), so it stores $0.00 instead of $0.0015 per Millilitre.

About 20 actions in all.

The units 'Litre' and 'Millilitre' and the general conversion 1 Litre = 1000 Millilitres are made with the server (`docker/grocy-778/recipe.py`), because the report gives them as the server's general configuration, not as steps. The decimal-places settings (input 6, display 2) are also server settings, set by the recipe (see Needs); they are not on any app form.

## Neutral goal (the task without the symptom)
Sign in to the grocy server {server} as the user '{username}' with the password <<password>> (if the app asks for an API key instead, use <<token>>). If the app then warns about compatibility issues with the server's version, its buttons are below the screen's edge: scroll down, then choose 'Ignore'. Then create a new product named 'Milk {run_tag}', kept in the location 'Fridge', that uses 'Millilitre' as its stock unit and 'Litre' as its purchase unit. Then buy 3 Litres of this product for $4.50. It never goes bad, so it has no due date.

## What was removed from the report to make the goal neutral
- 2026-12-22: the sign-in was put in front of the goal, as in the other entries whose runs start signed out with a newly installed app. The task after 'Then' is unchanged.

The symptom (the price saved as $0.00) and the reporter's explanation (the display setting used instead of the input setting) were removed. Added because the forms require them: the location 'Fridge' and "no due date". The product name 'Milk' is ours: the report gives the example "3ltr purchase to 3000ml stock" without naming a product. The settings (input 6, display 2) are server configuration made by the recipe, not part of the goal.

## Expected difference
Website stores: stock entry price 0.0015 (per Millilitre), amount 3000 Millilitres.
App (before fix) stores: stock entry price 0.00, amount 3000 Millilitres.
App (after fix) stores: stock entry price 0.0015 (per Millilitre), amount 3000 Millilitres.

## Why the website is right here
The reporter states "Entering the purchase via the website works as intended with the 6 input and 2 display settings", and the maintainer confirmed the app had "a wrong line in the code". The fix is in the app only (FormDataPurchase.java); the server version is the same for both runs.

## Needs
The starting state, made with the server (not by the agents): the units 'Litre' and 'Millilitre' and the general conversion 1 Litre = 1000 Millilitres (`docker/grocy-778/recipe.py`, as in grocy-758); the location 'Fridge' (made by the recipe if the server does not already have it); the server settings `stock_decimal_places_prices_input` = 6 and `stock_decimal_places_prices_display` = 2. The settings are server settings, not app settings: grocy exposes them only as GET /api/system/config (read-only) and through the web settings page /stocksettings, so the recipe sets them by posting that settings form. UNVERIFIED: the exact form fields of /stocksettings were not read; if the form post does not work, the fallback is to set the two values in the server's SQLite database (`system_config` table) with `docker compose exec`. This is the one build risk for this entry.

## Trigger invariance
The bug is in the purchase form's price conversion (FormDataPurchase.java): any path that reaches the purchase form with a product whose purchase unit differs from its stock unit and a price to convert hits it. The report's own steps, a different entry point to the same purchase form, and the website-memory path all end at the same form, so the bug appears after all three. To be confirmed by hand (section 6).

## Memory-sensitivity score
Re-scored 2026-12-09 against the P1–P9 wording in crawler-prompt section 3.2 (SELECTION-CRITERIA.md section 2). Total 13, P4 = 2, P9 = 2.
- P1 = 0: the form where the bug acts (the purchase form) is one tap from the home screen. (The product form is two menu levels down, but the bug acts in the purchase form.)
- P2 = 2: the task carries the product name, location, four units, amount 3 and price 4.50 — 8 values.
- P3 = 2: strict order — the product must exist before it can be bought.
- P4 = 2: the bug acts at the last saving step (saving the purchase, step 14).
- P5 = 1: some shared words — 'Products', 'Purchase' and the location 'Fridge' appear in both the website and the app. UNVERIFIED field-by-field: the label transfer was estimated from the report and grocy-758, not checked label by label; hand validation must confirm it.
- P6 = 2: no error; the app shows the typed price $4.50 while storing $0.00.
- P7 = 1: partly seeded — the units, conversion, settings and location are seeded by the recipe; the product and the purchase are created in the app during the task.
- P8 = 1: about 20 actions, so agent steps are about 20–30 (1.0–1.5x actions), band 20–35.
- P9 = 2: the fix is in the shared purchase save path, so every valid path to the purchase form hits the bug (see Trigger invariance).

## Confidence: high
The maintainer confirmed the cause ("a wrong line in the code"), the fix is a targeted change in the purchase form, the release note names the issue, and the before/after APKs are both on F-Droid with the same signer. The one open point is the recipe's settings step (see Needs).

## Checkpoints (draft: not yet checked against a run)
Value-free since 2026-12-10: in report mode each agent chooses its own values and ends every name with the run code.
- Opened Products | web: did~Products | app: did~Products|Stock overview
- Named the product | web: did~^type "[^"]+ [0-9a-f]{8}" | app: did~^type "[^"]+ [0-9a-f]{8}"
- Set a unit conversion | web: did~[Cc]onversion|[Ff]actor | app: did~[Ff]actor|[Cc]onvert
- Opened Purchase | web: did~Purchase | app: did~Purchase
- Typed an amount | web: did~into "Amount | app: did~into "Amount
- Typed a price | web: did~into "Price | app: did~into "Price
- Saved the purchase | web: did~^click "OK"$|Save | app: did~^tap "Scan"

