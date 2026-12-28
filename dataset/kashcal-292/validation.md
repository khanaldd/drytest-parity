# Validation: kashcal-292

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51435904119 (2026-12-23)
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app the right data in 3 of 3, and the website the right data.

## Checked here on 2026-12-23
- The report was read again on GitHub: word for word the same.
- The APK with the bug was downloaded; its checksum or size is that of the proof, and its package and version are in apk-before.txt.
- By hand on the emulator, before the first run: Room 1 with a note was made in the first calendar, then moved to the second and renamed to Room 2 in one save; the app showed Room 2, and the second calendar still held Room 1 with the old note 12 seconds later.
