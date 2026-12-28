# ReadYou #398: "Mark Feed/Category as Read" buttons do not correctly update articles as read on remote Fever repositories

- Report:           https://github.com/ReadYouApp/ReadYou/issues/398 (opened 2023-05-14)
- The fix:          in 0.9.8 (2023-05-16): FeverRssRepository.kt sends the time limit in seconds; before, in milliseconds
- APK before fix:   0.9.7, versionCode 18 (the last one before the fix; the report was made with a build of the main branch between the two)
- APK after fix:    0.9.8 (see apk-after.txt)
- Server version:   FreshRSS 1.21.0
- Server API check: GET /entries -> status and age of every article (docker/readyou-398/desk.py, which asks FreshRSS's Fever API)
- Record from:      our own search of closed GitHub issues, 2026-12-24

## Symptom on the server (one sentence)
When the articles older than 7, 3 or 1 days are marked as read in the app, the server marks every article of the feed as read, the newest ones too.

## Steps in the app
1. Open Settings > Accounts > Add accounts > Fever; type the address http://10.0.2.2:12850/api/fever.php, the user and the password and press Add.
2. Go back to the feeds, choose the new account and let it load.
3. Open the feed Harbour News.
4. Press the button "Mark All as Read" and then 7d. This is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the FreshRSS server {server} as the user '{username}' with the password <<password>>. Its feed 'Harbour News' with seven unread articles is there already. Then open the feed 'Harbour News' and mark its articles that are older than seven days as read.

## Expected difference
Website stores: the two articles older than seven days read, the other five unread
App (before fix) stores: all seven articles read

## Needs
The report uses Miniflux. Its website has no choice of an age, so the server here is FreshRSS, which speaks the same Fever API and has the
same choice on its website. FreshRSS goes by the moment it fetched an article; setup.php files each article under the day it came out, as
a server that has read the feed every day holds it. The feed and its articles are ours; the report's example has articles of 8 days, 2 days
and 30 minutes.
