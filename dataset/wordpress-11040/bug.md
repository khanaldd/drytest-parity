# WordPress #11040: Slug isn't being set on self-hosted sites

- Report:           https://github.com/wordpress-mobile/WordPress-Android/issues/11040 (opened 2020-01-06)
- The fix:          https://github.com/wordpress-mobile/WordPress-FluxC-Android/pull/1483 (merged 2020-01-22; the first version of the app with it is 14.1)
- APK before fix:   14.0, versionCode 821 (the last one before the fix)
- APK after fix:    14.1 (see apk-after.txt)
- Server version:   WordPress 5.3.2, the release of the report's month
- Server API check: GET /wp-json/parity/v1/content -> slug (docker/wordpress-11040/probe.php)
- Record from:      our own search of closed GitHub issues, 2026-12-24

## Symptom on the server (one sentence)
A published post whose slug was changed in the app keeps its old slug, although the update reports success.

## Steps in the app (after the sign-in)
1. Open Blog Posts.
2. Open the post Boat Repair Diary.
3. Open More options > Post settings.
4. Press Slug, type hull-repair-2020 and press OK.
5. Press "Update", then "Update now". This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the administration of the WordPress site {server}/wp-admin as the user '{username}' with the password <<password>>. The post 'Boat Repair Diary' is published there already. Then open the published post 'Boat Repair Diary', set its slug to 'hull-repair-2020' and update the post.

## Expected difference
Website stores: the post's slug hull-repair-2020
App (before fix) stores: the post's slug boat-repair-diary

## Needs
A WordPress site of its own with a published post. The report names no values; the post and the slug are ours.
