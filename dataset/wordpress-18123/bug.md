# WordPress #18123: Permalinks change when updating page title

- Report:           https://github.com/wordpress-mobile/WordPress-Android/issues/18123 (opened 2023-03-16)
- The fix:          https://github.com/wordpress-mobile/WordPress-Android/pull/22445 ("CMM-1069: Self-hosted sites reset modified page slugs back to original slug", in the code since 2025-12-19; its lines are in the source of 26.5 and not in 26.4)
- APK before fix:   14.5, versionCode 845 (the report was made with 21.8; the cause came in with 14.1 and is in all versions up to 26.4. The versions from 16 on that were tried refuse a site without https and WordPress.com, so the newest one that signs in to a local site was taken)
- APK after fix:    26.5 (see apk-after.txt)
- Server version:   WordPress 6.1.1, the release of the report's month
- Server API check: GET /wp-json/parity/v1/content -> slug (docker/wordpress-18123/probe.php)
- Record from:      our own search of closed GitHub issues, 2026-12-24

## Symptom on the server (one sentence)
A published page whose title is changed in the app gets a new address on the website; the old address is gone.

## Steps in the app (after the sign-in)
1. Open Site Pages.
2. Press "Create a page".
3. Type the title Test Page 1.
4. Press "Publish", then "Publish now".
5. Open the page again.
6. Change the title to Testing Permalinks.
7. Press "Update", then "Update now". This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the administration of the WordPress site {server}/wp-admin as the user '{username}' with the password <<password>>. There is no page yet. Then publish a new page with the title 'Test Page 1', and afterwards change the title of that page to 'Testing Permalinks' and update it.

## Expected difference
Website stores: the page's address test-page-1
App (before fix) stores: the page's address testing-permalinks

## Needs
A WordPress site of its own (not on WordPress.com). Both titles are the report's. The report makes the page in a browser first; made in the
app the same happens (tried on 2026-12-24).
