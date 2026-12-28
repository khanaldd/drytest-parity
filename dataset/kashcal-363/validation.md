# Validation: kashcal-363

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51435929805 (2026-12-23)
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way, the fixed app the right data in 3 of 3, and the website the right data.

## Checked here on 2026-12-23
- The report was read again on GitHub: word for word the same.
- The APK with the bug was downloaded; its checksum or size is that of the proof, and its package and version are in apk-before.txt.
- By hand on the emulator, before the first run: an event with the tag Work was duplicated in the app; the server had the original with Work and the copy without a tag.
