# Validation: nextcloud-talk-4248

## Proof from the crawl repository
- Folder: https://github.com/khanaldd/datasettest-parity, proved_dataset/10-or-above-steps/nextcloud-talk-4248 (verdict and screenshots there).

## Checked here on 2026-12-24, a Thursday
- The app has the checksum of the file the crawl's proof used (20.0.1, version code 200000190).
- By hand on the emulator: for a message in 'Harbour crew' the reminder's own date was set to Tuesday 2026-12-29 at 12:00 AM. The app then showed "January 1, 12:00 AM", and the server stored 2026-01-01 00:00, a Thursday. The rule found it.
- The report's case is a wrong day in the chosen week. In the last week of December the wrong day also falls into another year, because that week counts as the first one of the next year while the year stays. The weekday, today's, is the same sign as in the report.
- A run that chooses a day on today's weekday (a week later, for instance) stores such a reminder without the bug. The report asks for another weekday; which day was chosen is read in both app runs by hand.
