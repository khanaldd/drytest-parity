# Grocy Android #758: Incorrect implicit unit conversion when adding stocks

- Report:           https://github.com/patzly/grocy-android/issues/758 (opened 2023-08-19 by progval)
- Closed:           completed; the reporter on 2023-08-25: "It's fixed, thanks!" (after 3.3.1)
- The fix:          https://github.com/patzly/grocy-android/pull/747 "Fix QU Conversion on Purchase", merged 2023-08-15, merge commit 61d1de8553b0a74377145c7aea4740eb4d3e2d83. `QuantityUnitConversionUtil.getUnitFactors` now keeps only the conversions that start from the product's stock unit (`conversion.getFromQuId() != product.getQuIdStockInt()`). Before the fix it took, for each unit, the first conversion that ends in it, so for 'Kilogramme' it took 1 Gramme = 0.001 Kilogramme instead of 1 Kilogramme = 1 Kilogramme.
- Fixed in release: 3.3.1 (versionCode 49): "Fixed: Quantity unit conversions were wrong in some cases (thanks @jrandiny) (#744, #745)"
- APK before fix:   3.3.0, versionCode 48, the reporter's version ("xyz.zedler.patrick.grocy 3.3.0 from F-Droid", see apk-before.txt)
- APK after fix:    3.3.1, versionCode 49 (see apk-after.txt)
- Server version:   grocy 4.0.2 | source: reported (GET /api/system/info: "Version": "4.0.2", "ReleaseDate": "2023-08-19")
- Server API check: GET /api/stock -> the product's "amount"; GET /api/objects/products -> its four units

## Symptom on the server (one sentence)
After buying 2 Kilogrammes of a product whose units are all 'Kilogramme', the server stores 2000 Kilogrammes in
stock when the app made the purchase, and 2 when the website made it.

## Original report (quote, shortened)
"I am using Grocy 4.0.2 and xyz.zedler.patrick.grocy 3.3.0 from F-Droid." "I defined a 'Test Product' with the
default unit for everything being 'Kilogramme'." "In my general unit configuration, I have configured (among
others) two units: Kilogramme and Gramme, with the expected 1:1000 conversion." "When I use Grocy-Android to buy
2 kilograms of this item, Grocy adds 2000 kilograms instead" (the app's request: `{"amount":"2000",...}`). "So it
looks like Grocy-Android is implicitly converting it to grams, and sending the quantity to the server in grams
while the server expects it in kilograms."

## Steps in the app (each step one action, from the home screen)
Making the product (the report's "I defined a 'Test Product' with the default unit for everything being
'Kilogramme'"), about 14 actions:
1. Open the app's menu.
2. Open Master data.
3. Open Products.
4. Start a new product.
5. Type the name.
6. Open the location field and choose 'Fridge' (2 actions).
7. Open the quantity units and set the stock, purchase, consume and price units to 'Kilogramme' (about 8 actions).
8. Save the product.

Buying it (the report's "buy 2 kilograms of this item"), about 7 actions:
9. Go back to the start screen and open Purchase.
10. Type the product's name and pick it from the list (2 actions).
11. Type the amount 2.
12. Set no due date ("never overdue").
13. Save the purchase.

About 21 actions in all. Only the purchase shows the bug, but the product must exist first, and the report makes it
as part of the reproduction.

The units 'Gramme' and 'Kilogramme' and the general conversion 1 Kilogramme = 1000 Grammes are made with the server
(`docker/grocy-758/recipe.py`), because the report gives them as the server's general configuration, not as steps.

## Neutral goal (the task without the symptom)
Sign in to the grocy server {server} as the user '{username}' with the password <<password>> (if the app asks for an API key instead, use <<token>>; if it warns about compatibility issues with the server's version, ignore the warning). Then create a new product named 'Test Product {run_tag}', kept in the location 'Fridge', that uses the quantity unit 'Kilogramme' for everything (stock, purchase, consume and price). Then buy 2 Kilogrammes of this product. It never goes bad, so it has no due date.

Since 2026-12-07 the task starts blank (a reset server, a signed-out website, the app's data wiped): the agent signs
in as part of the task. The location 'Fridge' and the unit 'Kilogramme' are part of the server's own data.

## What was removed from the report to make the goal neutral
The wrong amount (2000) and the reporter's explanation (the app converts to grams). The goal only asks for the
product and the purchase. The location 'Fridge' and "no due date" were added because the forms require them and the
report does not name them (the app's request in the report has "best_before_date":"2999-12-31", which is grocy's
"never overdue"). The run's tag is added to the name so each run makes and removes its own product.

## Expected difference
Website stores: stock amount 2 (Kilogrammes).
App (before fix) stores: stock amount 2000 (Kilogrammes).
App (after fix) stores: stock amount 2.

## Why the website is right here
The website sends the amount in the product's stock unit, Kilogramme, which is also the unit the user chose: 2. The
API answer to the same purchase (POST /api/stock/products/{id}/add with amount 2) stores 2; checked on our grocy
4.0.2 on 2026-12-03. The fix is in the app only.

## Needs
The units 'Gramme' and 'Kilogramme' (Gramme made first, so it has the lower id, as in the report: 5 and 12) and the
general conversion 1 Kilogramme = 1000 Grammes; grocy stores the inverse 1 Gramme = 0.001 Kilogramme by itself. With
them, the server lists the product's conversions as Gramme->Kilogramme 0.001, Kilogramme->Gramme 1000,
Kilogramme->Kilogramme 1, in this order (checked on 2026-12-03), and app 3.3.0 takes the first one for 'Kilogramme'.

## Confidence: high
The report names both versions, gives the server's data and the app's request; the fix's pull request explains the
cause with the same kind of example; the server's conversion order was checked on our server.

## Checkpoints
The steps of the task, in order, and how each is recognised in a run (scripts/make_bug_folder.py): `did~` matches
what the agent did in a step, `screen~` the screen that step led to.
Value-free since 2026-12-10: in report mode each agent chooses its own values and ends every name with the run code.
- Opened the products list | web: did~^click "Products"$ | app: did~^tap "Products
- Opened the form to make a product | web: screen~location: /product/new | app: screen~visible text: Create product
- Typed the product's name | web: did~^type "[^"]+ [0-9a-f]{8}" into "Name" | app: did~^type "[^"]+ [0-9a-f]{8}" into "Name"
- Chose the unit Kilogramme | web: did~Kilogramme | app: did~^tap "Kilogramme
- Opened the purchase form | web: screen~location: /purchase | app: screen~textbox "Amount
- Typed the amount | web: did~^type "[0-9.,]+" into "Amount" | app: did~^type "[0-9.,]+"(\s\+ Enter)? into "Amount
- Saved the purchase | web: did~^click "OK"$ | app: did~^tap "Scan"

