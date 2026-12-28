# Validation: nextcloud-talk-2280

## Proof from the crawl repository
- Folder: https://github.com/khanaldd/datasettest-parity, proved_dataset/10-or-above-steps/nextcloud-talk-2280 (verdict and screenshots there).

## Checked here on 2026-12-24
- The app has the checksum of the file the crawl's proof used (14.1.0, version code 140010090).
- By hand on the emulator: Monday/timetable.png and then Tuesday/timetable.png were sent to 'Timetable'. The server had two messages and one file; its size went from 60443 to 59361 bytes, so the second picture replaced the first. The rule found it.
- The crawl's sign-in inside the app hung there, and the crawl used the Nextcloud app's account. Here it worked inside the app, so the runs sign in that way.
- After the file picker the app stops asking for new messages. A sent picture appears only when the conversation is opened again. That is the app's own behaviour, the same in both app runs, and the rule reads the server.
- A run that sends the same one of the two pictures twice gives the same data. Which ones were chosen is read in both app runs by hand.
