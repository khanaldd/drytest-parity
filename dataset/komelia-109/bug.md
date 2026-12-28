# Komelia #109: In continuous reader mode, chapters reset to page 1 instead of being marked as read

- Report:           https://github.com/Snd-R/Komelia/issues/109 (opened 2026-01-23 by HydraulicGoose)
- Closed:           closed 2026-01-23; the fix commit closes it the same day (see The fix)
- The fix:          https://github.com/Snd-R/Komelia/commit/f8e092cfc86b193bf580fd9538b7a849b4134fa5, 2026-01-23: "fix read progress update in continuous reader. closes #109". Changed one file: `komelia-ui/src/commonMain/kotlin/snd/komelia/ui/reader/image/ReaderState.kt`.
- Fixed in release: 0.18.4 (versionCode 18): "- Fixed issue with read progress being reset to first page when loading next book in continuous image reader"
- APK before fix:   0.18.3, versionCode 17, the reporter's version ("Komelia 0.18.2 & 0.18.3", see apk-before.txt)
- APK after fix:    0.18.4, versionCode 18 (see apk-after.txt)
- Server version:   Komga 1.23.6 | source: inferred (the newest Komga release before the report date 2026-01-23; 1.23.6 was released 2025-11-28)
- Server API check: GET /api/v1/books?size=50&read_status=READ -> the finished books; GET /api/v1/books?size=50&read_status=IN_PROGRESS -> the books in progress

## Symptom on the server (one sentence)
After reading a book to its last page in the continuous reader and going on to the next book, the server stores the finished book as in progress on page 1 instead of finished, when the app made it, and stores it as finished when the website made it.

## Original report (quote, shortened)
"When reading in continuous mode, the "Keep Reading" section gets cluttered with previously read chapters that show as being on page 1." "This bug seems to have been added in komelia 0.18.2." "It's likely caused by 0e6639c." "Android 15 & 16, linux .jar" "Komelia 0.18.2 & 0.18.3"

## Steps in the app (each step one action, from the home screen)
The reader must be in continuous mode: the sign-in setup switches it (see Needs). Then, as in komelia-105:
1. Open the library.
2. Open the series 'Seed series'.
3. Open 'Seed volume 1'.
4. Start reading.
5-13. Turn the pages to the last one (the seed books have several pages each; one swipe or tap per page).
14. Go on to the next book.
15. 'Seed volume 2' opens on its first page.
16. Leave the reader. This is where the bug acts: the finished book's read progress is reset to page 1 instead of being marked as read.

About 16 actions, more with longer books.

## Neutral goal (the task without the symptom)
Sign in to the Komga server {server} with the email '{email}' and the password <<password>>. Then read the book 'Seed volume 1' of the series 'Seed series' to its last page, then go on to 'Seed volume 2' and stop there on its first page.

## What was removed from the report to make the goal neutral
- 2026-12-22: the sign-in was put in front of the goal, as in the other entries whose runs start signed out with a newly installed app. The task after 'Then' is unchanged.

The symptom (the finished book showing as page 1 in "Keep Reading") and the reporter's guess at the cause (commit 0e6639c) were removed. The continuous reader mode is part of the setup, not the goal: the sign-in switches the reader to continuous mode (see Needs).

## Expected difference
Website stores: 'Seed volume 1' finished (read_status READ); 'Seed volume 2' in progress (read_status IN_PROGRESS).
App (before fix) stores: 'Seed volume 1' in progress (read_status IN_PROGRESS, page 1); 'Seed volume 2' in progress.
App (after fix) stores: 'Seed volume 1' finished (read_status READ); 'Seed volume 2' in progress (read_status IN_PROGRESS).

## Why the website is right here
Komga's website marks a book finished when it is read to its last page (as komelia-105's website check showed for the same server), and the fix is in the app only (one file in the reader's state handling). The server version is the same for both runs.

## Needs
The starting state, made with the server (not by the agents): the seed library 'Seed library' with the series 'Seed series' and the two short image books 'Seed volume 1' and 'Seed volume 2' (docker/komelia-109/recipe.py, as in komelia-105). Each run starts from "no read progress" ([[prepare]] deletes the read progress of both books, [[cleanup]] deletes it again). The app's image reader must be in continuous mode: the sign-in setup switches it. UNVERIFIED: the exact navigation to that setting was not read from the app's source; the setup goal says "set the image reader to continuous mode" and hand validation must confirm where that setting lives (app settings or the reader's own settings).

## Trigger invariance
The bug is in the continuous reader's progress update (ReaderState.kt): any path that reads a book to its last page in continuous mode and loads the next book hits it. The report's own steps, a different entry point to the same book, and the website-memory path all end at the same reader in the same mode, so the bug appears after all three. To be confirmed by hand (section 6).

## Memory-sensitivity score
Re-scored 2026-12-09 against the P1–P9 wording in crawler-prompt section 3.2 (SELECTION-CRITERIA.md section 2). Total 13, P4 = 2, P9 = 2. This entry has about 16 actions, so under the run's length rule it is labelled 'borderline' (15–19 actions) and occupies borderline slot 2 of 3, even though its score reaches 12. Whether a score-13 16-action entry counts toward the 40 accepted entries is left for the user to decide in the morning (see CRAWL-REPORT.md).
- P1 = 2: the reader is three menu levels down (library, series, book).
- P2 = 1: the task carries the series name and the two book titles — 3 values.
- P3 = 2: strict order — book 1 must be read to its last page before book 2 can be started.
- P4 = 2: the bug acts at the last step (leaving the reader after the last page of book 1).
- P5 = 1: some shared words — the series and book names and 'Keep Reading' appear in both the website and the app. UNVERIFIED field-by-field: estimated; hand validation must confirm it.
- P6 = 1: the finished book shows as page 1 in "Keep Reading" — the wrong value is visible but easy to miss.
- P7 = 1: partly seeded — the library, series and books are seeded by the recipe; the reading is done in the app during the task.
- P8 = 1: about 16 actions, so agent steps are about 16–24 (1.0–1.5x actions), midpoint about 20, band 20–35. Note: this straddles the 20-step boundary, so P8 = 1 is an estimate.
- P9 = 2: the fix is in the shared reader progress update, so every valid path in continuous mode hits the bug (see Trigger invariance).

## Confidence: high
The fix is a single targeted commit in the reader's state handling, made the same day the issue was opened, the release note names the symptom exactly, and the before/after APKs are from the same source with the same signer. The one open point is the exact navigation to the continuous-mode setting (see Needs).

## Checkpoints (draft: not yet checked against a run)
- Opened 'Seed volume 1' | web: did~Seed volume 1 | app: did~Seed volume 1
- Reached 'Seed volume 2' | web: screen~Seed volume 2 | app: screen~Seed volume 2
