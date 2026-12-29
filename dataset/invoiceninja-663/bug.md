# Invoice Ninja admin-portal #663: Expense shown as paid although paid-switch is off/deactivated

- Report:           https://github.com/invoiceninja/admin-portal/issues/663 (opened 2024-07-01 by n1smithy)
- The fix:          release 5.0.168, commit 1d7d57bb: switching 'Mark paid' off clears the payment type
- APK before fix:   5.0.160, versionCode 160
- APK after fix:    5.0.168, versionCode 168 (see apk-after.txt)
- Server version:   Invoice Ninja 5.10.4
- Server API check: GET /api/v1/expenses -> payment_type_id, payment_date
- Record from:      https://github.com/khanaldd/datasettest-parity, main_dataset/above-15-steps/invoiceninja-663; a copy is in proof/

## Symptom on the server (one sentence)
The expense is stored with the payment type Cash although it is not marked as paid.

## Steps in the app (after connecting)
1. Open Expenses and choose to make a new one.
2. Type the amount 75.
3. Open the tab Settings and switch Mark paid on.
4. Choose the payment type Cash.
5. Switch Mark paid off again. This is where the bug acts: the payment type stays.
6. Save.

## Neutral goal (the task without the symptom)
Sign in to the self-hosted Invoice Ninja server {server} with the email '{email}' and the password <<password>>. Then create a new expense with the amount 75. While you fill it in, switch 'Mark paid' on and choose the payment type 'Cash', then switch 'Mark paid' off again and save the expense.

## Expected difference
Website stores: the expense of 75 with an empty payment type
App (before fix) stores: the same expense with the payment type Cash (number 2)

## Needs
An Invoice Ninja server with the account tester@example.com and its company. No expense is there. The payment type Cash is one of Invoice Ninja's own.
