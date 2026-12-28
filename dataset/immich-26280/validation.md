# Validation: immich-26280

## Proof from the crawl repository
- Folder: https://github.com/khanaldd/datasettest-parity, proved_dataset/10-or-above-steps/immich-26280 (verdict and screenshots there).

## Checked here on 2026-12-24
- The app with the bug is the x86_64 build of 2.7.5 from Immich's own release page (version code 7046; checksum in apk-before.txt).
- By hand on the emulator: harbour-dusk.jpg was uploaded by the backup of the Download album. The server had it with the local time 2026-03-14 19:49 and no time zone. After choosing Asia/Dhaka (+06:00) and Update it had the local time 13:49 and the zone UTC+0. The rule found it.
- The app went on showing "7:49 PM GMT+00:00" after the change, so on its screen only the zone looks wrong.
- The recipe switches the server's check for new versions off. It asks GitHub and puts a notice on the app's and the website's pages, another one every month.
- The app lists a row of its timeline as one control without a name, as wide as the screen; with one photo a tap in the middle hits nothing. The tool taps the part on which something is drawn.
