# Waterfly III #779: Transactions registered in wrong timezone.

- Report:           https://github.com/dreautall/waterfly-iii/issues/779 (opened 2026-05-02)
- The fix:          the maintainer's commit 'fix TZ handling with new database', in 1.2.0
- APK before fix:   1.2.0-beta.4, versionCode 6001 (the version of the report)
- APK after fix:    1.2.0 (see apk-after.txt)
- Server version:   Firefly III 6.6.2
- Server API check: GET /api/v1/transactions -> date and created_at; the adapter's /transactions -> minutes_before_stored
- Record from:      https://github.com/khanaldd/datasettest-parity, case waterfly-779 (read 2026-12-28; its whole record is in proof/)

## Symptom on the server (one sentence)
A transaction saved with the date and time that the form offers is stored one hour (in summer two hours) before the present time: the UTC time, taken as Oslo's.

## Steps in the app
1. Choose HTTP, type the address http://10.0.2.2:16040 and the access token and press Login.
2. Press Add Transaction.
3. Type a title and the amount.
4. Choose the source account Checking and the destination account Grocery Store.
5. Leave the date and the time as the form shows them.
6. Press Save. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the Firefly III server {server} with the email '{email}' and the password <<password>> (if the app asks for an access token instead, use <<token>>). The asset account 'Checking' and the expense account 'Grocery Store' are there already. Then record a withdrawal of 42.50 from 'Checking' to 'Grocery Store', described as 'Groceries {run_tag}', at the present date and time.

## Expected difference
Website stores: the present time
App (before fix) stores: the present time less one hour in winter, less two hours in summer

## Needs
The phone and the server in Oslo's time zone ([android] timezone, TZ in docker/waterfly-779/compose.yml), as with the reporter: he saw that the same app is right with
the zone of Germany. The two accounts, because a transaction needs a source and a destination. The proof also filled in a category, a budget and a note;
the report has none, so they are not made here. The website's browser needs the zone of Oslo as well: its form takes the browser's clock and sends no zone.
