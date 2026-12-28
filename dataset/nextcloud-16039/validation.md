# Validation: nextcloud-16039

## Proof from the crawl repository
- Folder: https://github.com/khanaldd/datasettest-parity, proved_dataset/10-or-above-steps/nextcloud-16039 (verdict and screenshots there).

## Checked here on 2026-12-24
- The app has the checksum of the file the crawl's proof used (3.34.1, version code 30340190).
- By hand on the emulator: the link 'Harbour client copy' showed "3 downloads remaining". Its name was changed to 'Harbour press copy' and saved; the app then showed "5 downloads remaining", and the server had limit 5 and 0 downloads instead of 2. The rule found it.
- This version signs in through Chrome, which a run may not enter. The app is therefore signed in before every app run by its own login link, as for the two Deck reports. Both app runs start like this.
