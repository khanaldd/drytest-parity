# WooCommerce #13399: Add a different shipping address switch control loses its state

- Report:           https://github.com/woocommerce/woocommerce-android/issues/13399 (opened 2025-01-25)
- The fix:          https://github.com/woocommerce/woocommerce-android/pull/16138 ("Fix different shipping address switch losing state while editing", merged 2026-07-13, milestone 25.3)
- APK before fix:   25.1, versionCode 771 (the last one before the fix's release notes; the report was made with 21.4, which has the bug too)
- APK after fix:    25.3 (see apk-after.txt)
- Server version:   WordPress 6.7.1 with WooCommerce 9.6.0, the releases of the report's month
- Server API check: GET /wp-json/wc/v3/orders -> shipping.address_1
- Record from:      our own search of closed GitHub issues, 2026-12-24

## Symptom on the server (one sentence)
An order that was meant to ship to the billing address is stored with the customer's other shipping address.

## Steps in the app (after the sign-in)
1. Open Orders.
2. Start a new order.
3. Press "Add customer".
4. Choose Mara Quill.
5. Press the pencil beside the customer.
6. Scroll down to "Add a different shipping address".
7. Switch it off.
8. Type into any field. This is where the bug acts: the switch is on again.
9. Press "Done".
10. Press "Create".

## Neutral goal (the task without the symptom)
Sign in to the shop's administration {server}/wp-admin as the user '{username}' with the password <<password>>. The customer Mara Quill is there already: her billing address is 10 Mill Road, Dayton, and her shipping address is 77 Harbor Lane, Toledo. Then create a new order for Mara Quill that ships to her billing address instead of her shipping address, and give the billing address the company Quillworks.

## Expected difference
Website stores: shipping address 10 Mill Road, Dayton
App (before fix) stores: shipping address 77 Harbor Lane, Toledo

## Needs
A WooCommerce shop with a customer whose shipping address differs from the billing address. The report names no values; the
customer and the addresses are ours.
