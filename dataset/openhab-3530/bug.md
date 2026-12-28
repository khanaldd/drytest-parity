# openHAB #3530: Slider rounding issue with values below 1

- Report:           https://github.com/openhab/openhab-android/issues/3530 (opened 2023-11-26)
- The fix:          https://github.com/openhab/openhab-android/pull/3550 (commit 1af4ac83, "Increase precision when using slider with float"), in 3.9.0
- APK before fix:   3.8.0, versionCode 504
- APK after fix:    3.9.0, versionCode 511 (see apk-after.txt)
- Server version:   openHAB 4.1.0
- Server API check: GET /rest/items/Test_Item -> state
- Record from:      https://github.com/khanaldd/datasettest-parity, proved_dataset/openhab-3530 (read 2026-12-23)

## Symptom on the server (one sentence)
Moved to its end, a slider from 0 to 1 with step 0.1 stores 0.90000004 instead of 1.

## Steps in the app (after connecting)
1. Open the sitemap Parity.
2. Move the slider Test Item to its right end. This is where the bug acts.

## Neutral goal (the task without the symptom)
Connect to the openHAB server {server}. It asks for no user name and no password; its sitemap is named 'Parity'. Then move the slider 'Test Item' to its largest value.

## Expected difference
Website stores: Test_Item has the state 1
App (before fix) stores: Test_Item has the state 0.90000004

## Needs
An openHAB server with the item and the sitemap of the report (Number Test_Item, a slider from 0 to 1 with step 0.1), state 0, and its page Basic UI. They are files on the server, so no app and no website can make them.
