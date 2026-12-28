# WordPress #8347: Private status not saved correctly

- Report:           https://github.com/wordpress-mobile/WordPress-Android/issues/8347 (opened 2018-09-19)
- The fix:          https://github.com/wordpress-mobile/WordPress-Android/pull/8352 ("Private & Pending review pages", merged 2018-09-25, milestone 11.0)
- APK before fix:   10.9, versionCode 620 (the last one before the fix's milestone)
- APK after fix:    11.0 (see apk-after.txt)
- Server version:   WordPress 4.9.8, the release of the report's month
- Server API check: GET /wp-json/parity/v1/content -> status (docker/wordpress-8347/probe.php)
- Record from:      our own search of closed GitHub issues, 2026-12-24

## Symptom on the server (one sentence)
A new post that was given the status Private and left with the Back button is stored as a draft.

## Steps in the app (after the sign-in)
1. Open Blog Posts.
2. Start a new post.
3. Type a title and a text.
4. Open More options > Post settings.
5. Press Status, choose Private and press OK.
6. Go back to the editor.
7. Press Back. This is where the bug acts: the post is uploaded as a draft.

## Neutral goal (the task without the symptom)
Sign in to the administration of the WordPress site {server}/wp-admin as the user '{username}' with the password <<password>>. The post 'Boat Repair Diary' is published there already. Then write a new post with the title 'Night Watch' and the text 'Two lamps are out.', set its status to Private and store it.

## Expected difference
Website stores: the post with the status private
App (before fix) stores: the post with the status draft

## Needs
A WordPress site of its own. The report names no title; title and text are ours. With "Save" in place of Back the app stores the post
as private; the report names the Back button.
