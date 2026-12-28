# BeeCount #574: [Bug] 更新资产估值后未同步变更，导致云端资产金额不一致

- Report:           https://github.com/TNT-Likely/BeeCount/issues/574 (opened 2026-10-22)
- The fix:          pull request 660, in 4.1.0
- APK before fix:   3.9.0, versionCode 225
- APK after fix:    4.1.0 (see apk-after.txt)
- Server version:   BeeCount Cloud 1.8.0
- Server API check: the account's initial balance in the web API
- Record from:      our own search of the projects' issues (dataset/CANDIDATES.md, 2026-12-24)

## Symptom on the server (one sentence)
The new value of an account that the app takes with "Update valuation" never reaches the server.

## Steps in the app (after connecting)
1. Sign in to the cloud server in the app's settings.
2. Open the assets page and add an account.
3. Choose the type (a valuation account), type the name and the value 100, and save.
4. Open the account and press Update valuation.
5. Type the new value and press OK. This is where the bug acts.
6. Synchronise.

## Neutral goal (the task without the symptom)
Sign in to the BeeCount Cloud server {server} with the email '{email}' and the password <<password>>. Then create an account of a valuation type (such as real estate) named 'Parity flat' with the valuation 100, and then update its valuation to 200.

## Expected difference
Website stores: the account with the new value
App (before fix) stores: the account with its old value

## Needs
A BeeCount Cloud server with an account and no ledger data. The report is in Chinese; app and website are in English here.
