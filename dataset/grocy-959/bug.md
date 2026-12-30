# Grocy Android #959: the app crashes when a product without its location is consumed

- Report:         https://github.com/patzly/grocy-android/issues/959 (2026-01-08; closed 2026-12-19 without a fix: the app is no longer developed)
- Kind:           crash
- App:            3.8.3, versionCode 64, the reporter's and the last version (apk-before.txt). There is no fixed APK.
- Server version: grocy 4.5.0, the newest release before the report
- The crash:      NullPointerException, StockLocation.getLocationName() in FormDataConsume.getConfirmationText (the report's log)
- Cause:          the product's stock is in a deleted location, so the server lists no stock location; the confirmation text of quick
                  mode reads the location's name all the same (source of v3.8.3: ConsumeViewModel.setProduct, FormDataConsume line 533)
- Starting state: for every run a new product 'Oats <tag>', 3 pieces, whose location is then deleted ([[prepare]] in service.toml)
- Task:           consume 1 piece of it. The website takes it from the stock (3 -> 2)

## Neutral goal (the task without the symptom)
Sign in to the grocy server {server} as the user '{username}' with the password <<password>>. Then consume 1 piece of the product 'Oats {run_tag}'. It is in stock, 3 pieces, and the location it was in is deleted already, as in the report: do not delete or set a location.

## What the app's runs are told beyond the report
That the reporter consumes in quick mode, and how it is switched on. The report does not say so in words, its crash log does:
getConfirmationText is only used there. Both app runs, with and without memory, get the same sentence.
