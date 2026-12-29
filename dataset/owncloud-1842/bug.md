# ownCloud #1842: OCS Share API. password parameter not x-www-form-encoded

- Report:           https://github.com/owncloud/android/issues/1842 (opened 2016-11-30)
- The fix:          https://github.com/owncloud/android/pull/1869, in 2.3.0
- APK before fix:   2.1.2, versionCode 20100200 (the version of the report)
- APK after fix:    2.3.0 (see apk-after.txt)
- Server version:   ownCloud 9.1.1
- Server API check: the public link's page takes a password or refuses it (docker/owncloud-1842/adapter.py)
- Record from:      https://github.com/khanaldd/datasettest-parity, case owncloud-1842 (read 2026-12-28; its whole record is in proof/)

## Symptom on the server (one sentence)
The public link is stored with the password 'Hello' where 'Hello&World' was typed: 'Hello' opens it, 'Hello&World' does not.

## Steps in the app
1. Type the address http://10.0.2.2:17620, the user name and the password and press Connect.
2. Press long on parity-share-1842.txt and press Share.
3. Turn Share link on, and close the window 'Send link to' that comes up.
4. Turn Password protect on.
5. Type the password Hello&World.
6. Press OK. This is where the bug acts: the password is sent unencoded, and the server reads it only up to the &.

## Neutral goal (the task without the symptom)
Sign in to the ownCloud server {server} as the user '{username}' with the password <<password>>. The file 'parity-share-1842.txt' is there already: use it for the public link. Then share that file by a public link that is protected with the password 'Hello&World'.

## Expected difference
Website stores: a link that 'Hello&World' opens
App (before fix) stores: a link that 'Hello' opens and 'Hello&World' does not

## Needs
One file to share: parity-share-1842.txt, as in the proof. No link on it. The server is the report's version.
