# Validation: woocommerce-13399

Found by our own search, not in the crawl repository.

## Checked here on 2026-12-24, before the first run
- The report was read on GitHub and copied from its API: word for word the same.
- The APK with the bug was downloaded from the app's own release page; its checksum, package and version are in apk-before.txt.
- By hand on the emulator with the tool's own driver, fresh install: opened at the shop's sign-in, password typed, new order for Mara Quill, the different shipping address switched off, a company typed. The switch was on again. The order was stored with the new company in the billing address and with 77 Harbor Lane as the shipping address.
- The app cannot be given an address without https by hand, so the tool opens it with the app's own sign-in link for the test server (start_link in service.toml. The same for both app runs.
- Not tried: the fixed version (the tests use only the APK with the bug; the fix was read in the source), and the way on the website, which the website run shows.
