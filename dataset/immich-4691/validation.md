# Validation: immich-4691

## Proof from the crawl repository
- Folder: https://github.com/khanaldd/datasettest-parity, proved_dataset/10-or-above-steps/immich-4691 (verdict and screenshots there).

## Checked here on 2026-12-24
- The app with the bug is the x86_64 build of 1.83.0 from Immich's own release page (version code 4107; checksum in apk-before.txt).
- By hand on the emulator, key by key: "Alpha" typed into the empty description of the pier photo showed "lpha", as in the report.
- The cause, read in the app's source (description_input.dart): the field's text is set back to the stored description each time it is drawn. The first key draws it again (the "x" appears), and so does closing the keyboard. 1.84.0 sets it back only when the stored description changes.
- The tool puts a text in at once and closes the keyboard afterwards, so all of the text is lost, not only its first letter. It is the same fault by the same line of code, and the server holds no description after the details are closed. That 1.84.0 would keep the text on this way was read in its source, not run: the tests use only the APK with the bug.
- The rule asks for a text typed into the description and a tap on the dimmed area that closes the details, because the app saves only then. The Back key saves nothing in either version, so it does not count.
- Android reports the whole sheet of details as one text field. The tool taps the lines drawn in it until one takes the focus.
- The server's look for new versions leads nowhere (compose.yml), so the website shows no notice. The app asks GitHub itself and still shows one.

## Not part of the comparison
- This version of the app loads the photos once, when its home page opens, and does not try again when that fails. In two of four fresh sign-ins watched on 2026-12-24 the timeline stayed empty ("Building the timeline"). Why the load fails is not in the app's log. (Three more tries were cut off by their time limit and tell nothing.)
- An empty timeline cost the run without memory 12 steps (7 to 18, until it chose a backup album), in a report that takes about 13. Which run it hits is chance, so steps and time would say nothing about the memory.
