# Grocy Android #596: New master product: Stock units vs. shopping units

- Report:           https://github.com/patzly/grocy-android/issues/596 (opened 2022-12-15)
- The fix:          commit a0536e2, in 3.3.0
- APK before fix:   3.2.1, versionCode 47
- APK after fix:    3.3.0, versionCode 48 (see apk-after.txt)
- Server version:   grocy 3.3.2
- Server API check: GET /api/objects/quantity_unit_conversions has no entry for the product
- Record from:      our own search of the projects' issues (dataset/CANDIDATES.md, 2026-12-24)

## Symptom on the server (one sentence)
A unit conversion that is added to a product in the app is refused, so it is not stored and the stock unit cannot be changed.

## Steps in the app (after connecting)
1. Open Master data, Products, and press +.
2. Type the name.
3. Open Location and choose one.
4. Open Quantity unit and choose the stock unit Piece and the purchase unit Pack.
5. Save the product.
6. Open the product again, Unit conversions, and press +.
7. Choose the units, type the factor 1 and save. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the grocy server {server} as the user '{username}' with the password <<password>> (if the app asks for an API key instead, use <<token>>; if it warns about compatibility issues with the server's version, ignore the warning). Then create the product 'Parity juice' with the stock unit 'Piece' and the purchase unit 'Pack', add the unit conversion 1 Pack = 1 Piece to this product, and then change its stock unit to 'Pack'.

## Expected difference
Website stores: the conversion and the new stock unit
App (before fix) stores: the product without the conversion

## Needs
A grocy server with one user. Its units Piece and Pack are there from the start.
