# Validation: immich-8670

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51751761814
- After typing both coordinates and Update the photo had none in 3 of 3 runs of the app with the bug; the fixed app and the website
  stored 45.4642 and 9.19. (proof/validation.md still says not run; proof/verdict.json has the result.)

Evidence: proof/verdict.json and proof/evidence/.

## Checked here on 2026-12-28, without starting anything
- The APK with the bug: package, version code, target SDK, size and SHA-256 (apk-before.txt); the size is the one of the proof.
- The server image: its digest was read from the registry.
- The tool reads the configuration, the start state's script and the rule; compose.yml is valid.
- Rule, on made-up answers in the shape of the probe's: yes for the wrong data of the proof, no for the right data, the start and half way.
- The source of the app 3.3.6 (location_picker.dart): a typed value is taken over only when its field is finished with Done, and Update sends the
  values taken over. harbour-dusk.jpg has no GPS data in its file.

## Not checked here
- No server, no emulator and no run of the app or the website: only the files were written and checked.
- In the source of 3.3.6 a value is taken over when Done (Enter) is pressed in its field. An agent that sends Enter in both fields gets the
  right location, and then the bug does not show.
- Of the calls of recipe.py only the sign-up and the sign-in were made in the proof. The others (welcome pages, version check, API key,
  search) were compared with the source of 3.3.6, not made.
