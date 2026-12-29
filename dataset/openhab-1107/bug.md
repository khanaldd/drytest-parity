# openHAB #1107: Temperature setpoint sends update in incorrect unit

- Report:           https://github.com/openhab/openhab-android/issues/1107 (opened 2018-11-21)
- The fix:          https://github.com/openhab/openhab-android/pull/1146, in 2.6.0 (the first stable version with it)
- APK before fix:   2.4.0, versionCode 91 (the newest version when the report was written; the report names none)
- APK after fix:    2.6.0 (see apk-after.txt)
- Server version:   openHAB 2.4.0
- Server API check: GET /rest/items/Thermostat_Setpoint -> state
- Record from:      https://github.com/khanaldd/datasettest-parity, case openhab-1107 (read 2026-12-28; its whole record is in proof/)

## Symptom on the server (one sentence)
The setpoint is stored as 72.0 °C (161.6 °F) where 72 °F was set.

## Steps in the app
1. Press SKIP on the first pages, then GO TO SETTINGS.
2. Press Local server, then the address; type http://10.0.2.2:17630 and press OK.
3. Go back to the sitemap Parity.
4. Press the arrow of Setpoint; a window with a number opens. It starts at 50, whatever the setpoint is.
5. Set the number to 72.
6. Press SET. This is where the bug acts: the app sends 72 without a unit, and the server takes it as Celsius.

## Neutral goal (the task without the symptom)
Connect to the openHAB server {server}. It asks for no user name and no password; its sitemap is named 'Parity'. Then set the temperature 'Setpoint' to 72 degrees Fahrenheit.

## Expected difference
Website stores: 22.22 °C, which is 72 °F
App (before fix) stores: 72.0 °C, which is 161.6 °F

## Needs
A temperature that the server keeps in Celsius and shows in Fahrenheit, at 70 °F: the proof's item, sitemap and made-up Nest thermostat. The
thermostat is needed: its channel gives the item the unit.
