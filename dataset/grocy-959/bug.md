# Grocy Android #959: the app closes when a product with no default location is consumed

- Report:         https://github.com/patzly/grocy-android/issues/959
- Kind:           crash
- App:            3.8.3 (apk-before.txt), F-Droid per the report record
- Fixed in:       no fixed stable release after 3.8.3 was found when this was recorded (apk-after.txt)
- Server version: grocy 3.3.2, the grocy-731 server the proof ran against
- The crash:      NullPointerException on StockLocation.getLocationName() in FormDataConsume.getConfirmationText,
                  called from ConsumeFragment.focusNextInvalidView
- Starting state: product 'Proof959' with 2 pieces in stock at 'Fridge'. Its default location was deleted,
                  so the product has no default location. Account tester, locations Fridge and Pantry, unit Piece
- Task:           consume 1 piece of 'Proof959'. The website stores amount 1. The app closes and amount stays 2

## Neutral goal (the task without the symptom)
Sign in to the grocy server {server} as the user '{username}' with the password <<password>> (if the app asks for an API key instead, use <<token>>). Then consume 1 piece of the product 'Proof959', which is in stock at the location 'Fridge'.

## Proof (2026-12-30, by fixed taps on GitHub, without a language model)
- Crash 3 of 3 fresh tries: login, Stock, Consume, product Proof959 picked, consume confirmed, app closed
  with NullPointerException.
- The website task stored right 3 of 3: consume 1 piece, stock amount went from 2 to 1.
- The signature separated app from website 3 of 3: amount stayed 2 after the app, amount 1 after the website.
- Proof round 8, run 52770897676: https://github.com/khanaldd/drytest-parity/actions/runs/52770897676

## Limits
- No fixed APK is recorded, so there is no after version to compare against yet.
- The proof server was grocy 3.3.2 (the grocy-731 server), not a 4.x server. The crash fired there 3 of 3.
