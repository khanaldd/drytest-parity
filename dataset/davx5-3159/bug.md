# DAVx5 #3159: America/Costa_Rica events shifted by +1 hour (UTC-5 instead of UTC-6)

- Report:           https://github.com/bitfireAT/davx5-ose/issues/3159 (opened 2026-12-16)
- The fix:          in DAVx5 4.5.23 (a maintainer on the report: 4.5.22 has the bug, 4.5.23 fixes it)
- APK before fix:   DAVx5 4.5.22-ose, versionCode 405220004 (the version of the report)
- APK after fix:    DAVx5 4.5.23-ose, versionCode 405230001 (see apk-after.txt)
- Server version:   Nextcloud 31.0.8 with Calendar 5.5.24
- Server API check: CalDAV: DTSTART and DTEND of the event (docker/davx5-3159/adapter.py)
- Record from:      https://github.com/khanaldd/datasettest-parity (read 2026-12-28); its whole record is in proof/

## Symptom on the server (one sentence)
An event from 18:00 to 19:00 in the zone America/Costa_Rica is stored from 19:00 to 20:00.

## Steps in the app (after connecting)
1. In Etar press + and type a title.
2. Open the start date and choose 2026-12-19.
3. Open the start time and set 18:00.
4. Set the end time to 19:00, if it is not there yet.
5. Save. DAVx5 uploads the event a little later; this is where the bug acts.

## Neutral goal (the task without the symptom)
Sign in to the Nextcloud server {server} as the user '{username}' with the password <<password>>. The empty calendar 'Personal' is there already, and its time zone is America/Costa_Rica: use it, and never make one of your own. Then create an event named 'Etar to Davx5' on 2026-12-19 from 18:00 to 19:00 in the time zone America/Costa_Rica, in the calendar 'Personal'.

## Expected difference
Website stores: start 18:00, end 19:00, zone America/Costa_Rica
App (before fix) stores: start 19:00, end 20:00, zone America/Costa_Rica

## Needs
A Nextcloud server with the account tester, the empty calendar Personal and the time zone America/Costa_Rica in the account's settings. The phone is in the same zone. DAVx5 4.5.22, the app with the bug, is set up before the clock starts; the run is done in Etar 1.0.50, as in the proof.
