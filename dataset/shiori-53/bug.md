# Shiori client #53: sharing urls of articles to the app makes the Title of the article the URL

- Report:           https://github.com/DesarrolloAntonio/Shiori-Android-Client/issues/53 (opened 2024-12-28)
- The fix:          in 1.53.01 (the maintainer's comment on the report)
- APK before fix:   1.52.03, versionCode 58 (the last version before the fix; the report is about 1.50.20)
- APK after fix:    1.53.01 (see apk-after.txt)
- Server version:   Shiori 1.8.0
- Server API check: GET /api/bookmarks -> title, and the title in the request that saved it (docker/shiori-53/adapter.py)
- Record from:      https://github.com/khanaldd/datasettest-parity, case shiori-53 (read 2026-12-28; its whole record is in proof/)

## Symptom on the server (one sentence)
The bookmark is stored with its address as title.

## Steps in the app
1. Type the server http://10.0.2.2:17640, the user name and the password and sign in.
2. Open Firefox, type https://example.com/ and open the page.
3. Open Firefox's menu and press Share, then Shiori.
4. Press Add bookmark. This is where the bug acts: Firefox gives the title in another field than the app reads, so the app sends the address as title.

## Neutral goal (the task without the symptom)
Sign in to the Shiori server {server} as the user '{username}' with the password <<password>>. The page to save is https://example.com/. Then save that page as a bookmark; on the phone, share it from Firefox to the app.

## Expected difference
Website stores: the title 'Example Domain'
App (before fix) stores: the title 'https://example.com/'

## Needs
An account without a bookmark, and Firefox on the phone: Chrome gives the title in the field that the app reads (comments on the report).
