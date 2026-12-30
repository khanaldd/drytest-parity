# Crash bug candidates for drytest-parity

Date: 2026-12-29

## Dataset structure checked

Read `dataset/README.md`, `ALL-BUGS.md`, and example folders `nccookbook-118`, `etar-1686`, `grocy-731`, `immich-4691`, plus `config/` and `docker/` patterns.

A bug is a public report of a real user. The Android app stores wrong data on the server, or none, while the app website does the same task right.

A ready bug needs:
- `dataset/<bug>/`: `bug-report.txt` word for word, `bug.md`, `app.txt`, `journey.txt`, `validation.md`, `apk-before.txt`, `apk-after.txt`, `signature.json`, `proof/`
- `config/<bug>/`: `service.toml`, `journeys.toml`
- `docker/<bug>/`: server plus its own web UI in Docker, recipe for account and seed data, probe that reads server data
- Proof first: buggy app stores nothing or wrong data 3 of 3, fixed app stores right data 3 of 3, website stores right data. Only then testing.

Hard rules from Dibya, 2026-12-29:
- Crash bug must work with website as well.
- Website must be configurable in dataset setup.
- Bug must be reproduced by hand first, proven, then only give to testing application.

Current dataset: 95 bugs, 1 crash or exception bug (`nccookbook-118`), 94 non-crash data bugs. Strict force close: 0.

Testing emulator is Android 17. Old Android only crashes are weak.

## Verdict

Proven: 0. No hand reproduction was run in this crawl, so none is ready to add to dataset and test today.

Ready for hand proof first, ranked:
1. Fossify Calendar 1030
2. Nextcloud Deck 1953
3. Grocy Android 959
4. Nextcloud News 1147, best before and after APK pair
5. ReadYou 1233
6. Fossify Calendar 34

At least 10 candidates below are likely or ready for hand proof. Blocked ones are listed with reason, do not add them.

## Ranked candidates

### 1. Fossify Calendar, crash on New event. Likely, ready for hand proof
- Issue: https://github.com/FossifyOrg/Calendar/issues/1030
- Symptom: tap event, or plus then New event, app crashes. No editor opens.
- Steps: open app, click event or plus, then New event.
- Version: 1.10.1, F-Droid or IzzyOnDroid, Android 16. Fix in 1.10.2. Crash was in event editor when CalDAV sync is disabled.
- APK: GitHub release 1.10.1, FossifyOrg/Calendar. Confirm exact file and checksum at download.
- Website: Nextcloud Calendar web UI, New event, same title and time, save. Same website as `fossify-1019`.
- Setup: reuse `docker/fossify-1019`, account `tester`, DAVx5 set up before run. Check CalDAV sync setting state on fresh install first, crash needs it disabled.
- Signature: CalDAV probe. App run, no event with task title. Website run, event exists with right title and time.
- Difficulty: low.

### 2. Nextcloud Deck, crash opening any card. Likely, ready for hand proof
- Issue: https://github.com/stefan-niedermann/nextcloud-deck/issues/1953
- Symptom: tapping any card crashes, `NoSuchMethodException: TabLayout.selectTab`.
- Steps: open app, open board, tap card, crash before edit.
- Version: Deck Android 1.28.0. F-Droid flavor also crashes.
- APK: F-Droid `it.niedermann.nextcloud.deck` 1.28.0, plus Nextcloud Files app for sign in.
- Website: Deck web UI in Nextcloud, open same card, edit title.
- Setup: reuse `docker/nextcloud-deck-1887`, Nextcloud plus Deck server, account `tester`, seeded board and card.
- Signature: Deck API card title unchanged after app, new title after website.
- Difficulty: low to medium. No fixed APK after 1.28.0 found yet, so final dataset add waits for fix release.

### 3. Grocy Android, crash consuming product with no default location. Likely, ready for hand proof
- Issue: https://github.com/patzly/grocy-android/issues/959
- Symptom: `NullPointerException` on `StockLocation.getLocationName()` in consume form.
- Steps: delete location of existing product, try to consume it, app crashes.
- Version: Grocy Android 3.8.3, F-Droid.
- APK: GitHub release `v3.8.3`, `Grocy-Android-v3.8.3.apk`.
- Website: Grocy web UI, consume 1 piece, pick location if asked.
- Setup: new Grocy Docker server for 4.x line, seed account, location, unit, product, stock, then delete product location.
- Signature: Grocy API stock amount unchanged after app, reduced by 1 after website.
- Difficulty: medium. No fixed stable APK after 3.8.3 found yet.

### 4. Nextcloud News, crash moving a feed. Likely, ready for hand proof, best APK pair
- Issue: https://github.com/nextcloud/news-android/issues/1147
- Symptom: `UnsupportedOperationException` in `showMoveFeedView` on Move.
- Steps: side navigation, long press feed, tap Move, crash.
- Version: Feb 2023. Fix in 0.9.9.78, bug APK likely 0.9.9.77. Confirm from F-Droid archive.
- APK: F-Droid archive `de.luhmer.owncloudnewsreader`.
- Website: Nextcloud News web UI, move feed into folder.
- Setup: new Docker, Nextcloud plus News server, account `tester`, seeded feed and target folder, local static feed file.
- Signature: News API feed folder id old after app, target after website.
- Difficulty: medium. No News setup in dataset yet.

### 5. ReadYou, crash creating new group while adding feed. Likely, ready for hand proof
- Issue: https://github.com/ReadYouApp/ReadYou/issues/1233
- Symptom: submit crashes, Google Reader API `subscriptionEdit` `BadRequest`.
- Steps: add feed, paste RSS link, tag with new group being created, submit, crash.
- Version: 0.16.1, Android 16. Issue open, no fix version yet.
- APK: https://github.com/ReadYouApp/ReadYou/releases/download/0.16.1/ReadYou-0.16.1-19d49733-signed.apk
- Website: FreshRSS web UI, add same feed, create same category.
- Setup: reuse `docker/readyou-398`, FreshRSS, account `tester`, local feed. Hand proof must check FreshRSS returns BadRequest for new label like reporter server.
- Signature: no feed and no category after app, both exist after website.
- Difficulty: easy to medium.

### 6. Fossify Calendar, crash editing CalDAV event with attendees. Likely, ready for hand proof
- Issue: https://github.com/FossifyOrg/Calendar/issues/34
- Symptom: edit dialog, tap time zone, crash. `BadParcelableException`, `NotSerializableException` for Attendee.
- Steps: CalDAV sync on, Allow changing event time zones on, open edit for event with attendees, tap time zone.
- Version: 1.0.2, Android 14. Fix listed in 1.6.2.
- APK: F-Droid archive or GitHub release `org.fossify.calendar` 1.0.2.
- Website: Nextcloud Calendar, open same event, change time zone and title, save.
- Setup: reuse Nextcloud plus DAVx5 from `fossify-1019`, seed event with attendee by recipe.
- Signature: CalDAV probe, title and time zone unchanged after app, changed after website.
- Difficulty: medium, attendee seed is main risk.

### 7. Nextcloud Notes, crash creating share link. Likely, ready for hand proof
- Issue: https://github.com/nextcloud/notes-android/issues/3469
- Symptom: `ParseException: Unparseable date` on create share link.
- Steps: share icon next to note, plus next to Share link, crash.
- Version: Notes Android 35.0.0, Notes server 6.1.1, Nextcloud 35.0.3.
- APK: GitHub release 35.0.0, `nextcloud-notes-350000090.apk`, plus Files app.
- Website: Notes web UI or Files sharing UI, create public share link.
- Setup: reuse `docker/nextcloud-notes-1104`, update server versions, account `tester`, seeded note.
- Signature: sharing API, no public link after app, one public link after website.
- Difficulty: medium. Issue open, no fixed APK. Date format trigger must be proven.

### 8. Paperless Mobile, crash uploading large file. Likely
- Issue: https://github.com/astubenbord/paperless-mobile/issues/433
- Symptom: pick large PDF about 80 MB, app freezes, closes after about 30 seconds.
- Version: 3.2.1, Paperless-ngx 2.10.1, Android 12. Issue open.
- APK: https://github.com/astubenbord/paperless-mobile/releases/download/v3.2.1/app-x86_64-release.apk
- Website: Paperless-ngx web UI upload same PDF.
- Setup: reuse Paperless Docker pattern, pin server 2.10.1, seed 80 MB PDF on emulator.
- Signature: document count 0 after app, 1 after website.
- Difficulty: medium. Emulator RAM may stop crash. Find smallest crashing size by hand.

### 9. Invoice Ninja, crash taking picture for expense document. Likely, camera risk
- Issue: https://github.com/invoiceninja/admin-portal/issues/576
- Symptom: camera, take picture, green check, app closes. `IllegalStateException: Reply already submitted`.
- Version: server v5.5.122 Docker, app versionCode 114, F-Droid, Android 13.
- APK: https://f-droid.org/archive/com.invoiceninja.app_114.apk
- Website: Invoice Ninja web UI, create expense, upload document.
- Setup: reuse `docker/invoiceninja-663`, pin older pair, account `tester@example.com`.
- Signature: expense with zero documents after app, one document after website. Hand proof must pin exact state.
- Difficulty: medium. Emulator camera flow may be flaky for testing tool.

### 10. K-9 Mail, crash on rotate while composing, draft lost. Likely but weak
- Issue: https://github.com/thunderbird/thunderbird-android/issues/8606
- Symptom: compose, enter valid To, rotate and back, crash, mail gone, no Drafts trace.
- Version: 8.1 F-Droid, Android 13, versionCode 39012.
- APK: F-Droid archive `com.fsck.k9` 39012.
- Website: Roundcube, compose same mail, save draft or send. Same as `k9-954`.
- Setup: reuse `docker/k9-954`, Dovecot plus Roundcube, `tester@example.test`.
- Signature: IMAP Drafts and Sent, no subject after app, mail exists after website.
- Difficulty: medium. Maintainer could not reproduce. Hand proof must use reporter steps exactly, including address popup pick.

### 11. WordPress Android, editor crash on post with custom font size. Likely but weak
- Issue: https://github.com/wordpress-mobile/gutenberg-mobile/issues/2991
- Symptom: post made on web with paragraph font size crashes app editor on open.
- Version: 16.3 named, also 16.4 rc3 and 15.9.1.
- APK: GitHub release universal APK pattern, confirm 16.3 file.
- Website: wp-admin block editor, open same post, edit, save.
- Setup: reuse WordPress plus MariaDB from `wordpress-11040`, account `tester`. Server version pairing must be checked.
- Signature: post content unchanged after app, new text after website.
- Difficulty: medium. Crash is on open, not save, task must be edit and save.

### 12. Nextcloud Deck, crash adding multiple attachments. Likely, harder proof
- Issue: https://github.com/stefan-niedermann/nextcloud-deck/issues/1786
- Symptom: `IllegalStateException: Two different ViewHolders have the same stable ID`.
- Steps: card, Attachments, upload, gallery, select multiple pictures, validate, crash.
- Version: Deck Android 1.24.5 F-Droid, Deck server 1.15.2, Nextcloud 31.0.7.
- Website: Deck web UI upload same two images.
- Setup: Deck Docker pattern older versions, seeded board and card, two images in emulator gallery.
- Signature: attachment list missing or duplicated after app, both names once after website.
- Difficulty: medium to high. Gallery selection fragile. Issue open.

### 13. Grocy Android, crash with missing quantity unit. Likely, seed must be proven
- Issue: https://github.com/patzly/grocy-android/issues/833
- Symptom: `NullPointerException` on `QuantityUnit.getName()` opening product.
- Version: Jan 2024, Grocy 3.5.0 line, fix may be 3.5.2.
- Website: Grocy web UI edit product unit or consume stock.
- Setup: Grocy Docker 4.0 line, seeded product and stock. Missing unit may need database seed.
- Signature: unit id and stock unchanged after app, stored after website.
- Difficulty: medium to high. Invalid seed repeatability is risk.

### 14. Firefly III mobile, crash adding transaction. Likely, low confidence
- Issue: https://github.com/emansih/FireflyMobile/issues/218
- Symptom: add transaction crash, `NullPointerException` on error response.
- Version: server 5.7.5, app 2.0.7, Android 12. Issue open.
- APK: https://github.com/emansih/FireflyMobile/releases/download/v2.0.7/v2.0.7-firefly.apk
- Website: Firefly III web UI create same transaction.
- Setup: Firefly Docker exists for Waterfly, different app, redo account and token recipe.
- Signature: transaction absent after app, present after website.
- Difficulty: medium to hard. Crash followed server upgrade, fresh server may not crash.

### 15. Nextcloud Cookbook Android, crash on start 0.25.0. Likely crash, weak fit
- Issue: https://github.com/lneugebauer/nextcloud-cookbook/issues/154
- Symptom: `ClassNotFoundException`, app never shows GUI.
- Version: 0.25.0 F-Droid, later 0.25.1 and 0.25.2 exist.
- Website: Cookbook web UI create recipe.
- Setup: reuse `docker/nccookbook-118`, update versions.
- Signature: recipe absent after app, present after website.
- Difficulty: low to medium. Weak because task fails before sign in.

## Blocked, do not add on current evidence

- Bitwarden 6515, duplicate custom field crash. Clean crash, blocked on local Docker sign in, HTTPS certificate, vault probe decryption.
- Capy Reader 1053, Mark all as read crash. Android 11 plus 1000 articles condition, emulator is Android 17.
- Wallabag 1125, search quote crash. Search stores nothing, no server signature.
- Immich 10139, large shared album crash. Viewing stores nothing, heavy seed.
- Etar 1516, month view recurring crash. Bad recurrence seed may not be creatable by website UI.
- Element 4110, failed message room crash. Contributor report, flight mode and restart in run.
- Tasks.org 4065 and jtx Board single quote crash. No verified reporter steps.
- Grocy 835, purchase crash. Exact null field unknown.
- KitchenOwl, Linkwarden, Cospend, Nextcloud Passwords: no clean save crash with server signature found.
- Joplin: no web UI for notes, fails website rule.

## Next step, hand proof order

1. Fossify Calendar 1030, lowest setup cost.
2. Nextcloud Deck 1953, fast proof, fixed APK pending.
3. Grocy 959, clear consume task, fixed APK pending.
4. Nextcloud News 1147, best full dataset candidate if APK pair confirms.
5. ReadYou 1233, check FreshRSS BadRequest trigger.
6. Fossify Calendar 34, check attendee seed.

Each hand proof must show: Docker server plus web UI up, account and seed by recipe, buggy APK crashes 3 of 3, server data shows nothing or wrong data, website does same task right 3 of 3, signature separates app and website, fixed APK stores right data when available.

No dataset files added. No workflow dispatched. Nothing pushed.
