# Validation: wger-1149

Found by our own search, not in the crawl repository.

## Checked here on 2026-12-24, before the first run
- The report was read on GitHub and copied from its API: word for word the same.
- The APK with the bug was downloaded from the app's own release page; its checksum, package and version are in apk-before.txt.
- By hand on the emulator with the tool's own driver, fresh install: signed in, workout started, Barbell Hack Squats added, 10 repetitions with 60 kg saved. The app showed "An Error Occurred!"; the server answered 500, had both units empty, and stored no log.
- On the website the log page of the day has "Swap exercise" and no button for an added one. A set of a swapped exercise was stored with both units.
- wger 2.5, the release after the reporter's 2.5.0a1, asks for app 1.11.0 or newer at the sign-in. wger 2.4 accepts 1.10.2 and refuses the same set for the same reason.
- The list under "Search exercise to add" closes with the keyboard, which the tool closed after typing; that is fixed.
- Most buttons of the workout pages have no name in the app's own description of its screen.
- Not tried: the fixed version (the tests use only the APK with the bug; the fix was read in the source).
