# Validation: grocy-959

## Proof, 2026-12-30, by fixed taps on GitHub, without a language model
- Run: https://github.com/khanaldd/drytest-parity/actions/runs/52770897676 (proof round 8)
- App 3.8.3 against the grocy-731 server (grocy 3.3.2): login, Stock, Consume, product Proof959,
  consume confirmed. The app closed with NullPointerException in 3 of 3 fresh tries.
- The website task stored right in 3 of 3 tries: consume 1 piece, stock amount 2 to 1.
- The signature separated app from website in 3 of 3 tries: amount 2 after the app, amount 1 after
  the website.
- No fixed APK is recorded yet, so no fixed app run exists.
