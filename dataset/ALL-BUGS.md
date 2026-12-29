# All bugs

**103 bugs are to be tested**; 58 of them can be run now. 28 more wait for a first try, and 4 are kept aside because their bug shows on one way through the app and not on another. Together 135. Each is one public report of a real user about a real app.

| Group | Bugs |
|---|---|
| To be tested, with a separate proof | 76 |
| To be tested, checked by us with the buggy app and the website | 27 |
| **To be tested** | **103** |
| Waiting for a first try | 28 |
| Kept aside (route-dependent) | 4 |
| **All** | **135** |

A separate proof (`dataset/<bug>/proof/`, copied unchanged from github.com/khanaldd/datasettest-parity) means: the buggy app stored the wrong data 3 of 3 times, the fixed app the right data 3 of 3 times, and the website the right data. One bug of the set, paperless-mobile-303, is route-dependent in that proof. The app files are not here; `apk-before.txt` has the address of each.

## To be tested, with a separate proof: 76

| Bug | What is reported | Steps in the proof | Ready to run |
|---|---|---|---|
| [avocook-129](../dataset/avocook-129) | [Bug] Insertion of newlines breaks editing flow | 15 | setup written, to be checked |
| [capy-983](../dataset/capy-983) | Capy Reader #983: Re-viewed items get marked as unread on refresh | 15 | yes |
| [connectyou-104](../dataset/connectyou-104) | New contacts are added to wrong Acccount | 25 | not yet |
| [davx5-3159](../dataset/davx5-3159) | America/Costa_Rica events shifted by +1 hour (UTC-5 instead of UTC-6) | 31 | setup written, to be checked |
| [dhis2-58142](../dataset/dhis2-58142) | Capture App (v2.9.1) not storing attribute option combination after event completion | 28 | setup written, to be checked |
| [docspell-31](../dataset/docspell-31) | Filename not recognized | 8 | not yet |
| [element-1506](../dataset/element-1506) | Badly formatted mentions in body | 22 | setup written, to be checked |
| [element-1757](../dataset/element-1757) | Element Android #1757: "<" in replies don't get quoted | 11 | yes |
| [etar-1686](../dataset/etar-1686) | Offline calendar changed to online calendar when editing yearly recurring all-day event | 27 | setup written, to be checked |
| [etar-1904](../dataset/etar-1904) | Selecting a date for an event is one day off | 19 floor (23 incl. month nav) | setup written, to be checked |
| [findroid-406](../dataset/findroid-406) | Finish watching something offline doesn't remove the progress of the item. | 20 | setup written, to be checked |
| [fluffychat-3997](../dataset/fluffychat-3997) | Source: https://github.com/krille-chan/fluffychat/issues/3997 opened 2026-11-16 by skillz-xx, closed 2026-12-02, 278 words verbatim captured via GitHub API 2026-12-23 (screening only). | 15 | setup written, to be checked |
| [grocy-731](../dataset/grocy-731) | Grocy Android #731: Adding new item to shopping list reverts to previous shopping list | 21 | yes |
| [immich-26280](../dataset/immich-26280) | Immich #26280: Changing time zone in the mobile app changes the time and stores UTC | 16 | yes |
| [immich-4691](../dataset/immich-4691) | Immich #4691: Asset description ignores first character typing | 26 | yes |
| [immich-8670](../dataset/immich-8670) | Unable to set asset location in iOS app | - | setup written, to be checked |
| [invoiceninja-663](../dataset/invoiceninja-663) | BUG: Expense shown as paid although paid-switch is off/deactivated | 18 | setup written, to be checked |
| [jtx-1583](../dataset/jtx-1583) | jtx Board #1583: [BUG] When duplicating a task that is linked to a parent, the parent link is unset | ~18 (no locked enumeration in folder) | yes |
| [jtx-1815](../dataset/jtx-1815) | jtx Board #1815: task(s) moving between collections don't save creation date | 23 | yes |
| [k9-1250](../dataset/k9-1250) | Reply flag (\Answered) not set when replying | 17-21 floor | not yet |
| [k9-954](../dataset/k9-954) | Attachments not rendered, lost upon saving draft | 31 | setup written, to be checked |
| [kashcal-292](../dataset/kashcal-292) | KashCal #292: Changes to the title and note are not carried over after synchronisation when switching calendars | 19 | yes |
| [kashcal-363](../dataset/kashcal-363) | KashCal #363: Tags are not applied after duplicating an event | 24 | yes |
| [keepit-22](../dataset/keepit-22) | Pasting multiple lines into a list puts all data on a single list. | - | setup written, to be checked |
| [kitshn-352](../dataset/kitshn-352) | kitshn #352: Ignored ingredients for shopping list are preselected instead of disabled | 11 | yes |
| [koharia-100](../dataset/koharia-100) | In "Long Strip" reading mode the progress is not sent to the server if you scroll to a new volume | 10 | setup written, to be checked |
| [koharia-72](../dataset/koharia-72) | Marking a book as unread in Koharia doesn't mark it unread in Komga | 11 | setup written, to be checked |
| [komelia-105](../dataset/komelia-105) | Exiting reader on page 1 of a book results in book not being added to "Keep Reading" | - | setup written, to be checked |
| [lespas-105](../dataset/lespas-105) | Les Pas #105: File names are reset when adding photos to new remote album | 18 | yes |
| [lespas-40](../dataset/lespas-40) | Unhiding Albums Deletes Any Pictures Stored in Any Albums with the Same Name | 12 | setup written, to be checked |
| [linkwarden-1617](../dataset/linkwarden-1617) | Can't add/create a new tag to a link from android app | 24 | setup written, to be checked |
| [linkwarden-1621](../dataset/linkwarden-1621) | Android app share function saves a previously saved link | 27 | not yet |
| [moememos-399](../dataset/moememos-399) | Moe Memos #399: Posting a memo with an image while online uploads the image twice | 11 | yes |
| [nextcloud-16039](../dataset/nextcloud-16039) | Nextcloud Android #16039: Download limit resets when changing anything in a link share | 20 | yes |
| [nextcloud-7925](../dataset/nextcloud-7925) | Nextcloud Android #7925: Shares wrong folder | 21 | yes |
| [nextcloud-deck-1720](../dataset/nextcloud-deck-1720) | Nextcloud Deck #1720: Checkbox state is not persisted to Markup after Update | 20 | yes |
| [nextcloud-deck-1887](../dataset/nextcloud-deck-1887) | Nextcloud Deck #1887: Editing a colored card clears its color with Deck server 1.18.2 | 22 | yes |
| [nextcloud-deck-204](../dataset/nextcloud-deck-204) | Moving cards to another column sets the due time to 0:00 | 24 | not yet |
| [nextcloud-notes-1104](../dataset/nextcloud-notes-1104) | When creating a note named "2021-03-24 - Example title", the separator dash is removed | 12 | setup written, to be checked |
| [nextcloud-talk-2280](../dataset/nextcloud-talk-2280) | Nextcloud Talk #2280: Rename shared file if one with same file name already exists | 19 | yes |
| [nextcloud-talk-4248](../dataset/nextcloud-talk-4248) | Nextcloud Talk #4248: The selection of a personalized date on the calendar reminder for a message doesn't works correctly | 21 | yes |
| [nextcloud-talk-5420](../dataset/nextcloud-talk-5420) | Mention is not kept when removing space | 21 | setup written, to be checked |
| [odk-34460](../dataset/odk-34460) | Triggers not working on Groups on ODK Collect | 25 | setup written, to be checked |
| [openhab-1107](../dataset/openhab-1107) | Temperature setpoint sends update in incorrect unit | 14 | setup written, to be checked |
| [openhab-3530](../dataset/openhab-3530) | openHAB #3530: Slider rounding issue with values below 1 | 7 | yes |
| [opentasks-923](../dataset/opentasks-923) | Completed task time displayed differently in overview vs edit mode | 21-26 | setup written, to be checked |
| [owncloud-1842](../dataset/owncloud-1842) | Share password not encoded | 11 | setup written, to be checked |
| [owncloud-4222](../dataset/owncloud-4222) | ownCloud #4222: Conflict in copy: File without extension | 22 | yes |
| [paperless-mobile-120](../dataset/paperless-mobile-120) | Paperless Mobile #120: Filename truncated when PDF with "." in name is shared to Paperless mobile | 14 | yes |
| [paperless-mobile-303](../dataset/paperless-mobile-303) | Paperless Mobile #303: Marking an inbox document as seen unsets the owner property | 22 | yes |
| [paperless-mobile-596](../dataset/paperless-mobile-596) | [Bug]: Document editing form does not respect device / server date format, timezone | 18 floor | setup written, to be checked |
| [pinkt-335](../dataset/pinkt-335) | Pinkt #335: "Mark as read on open" and "Edit bookmark" options on Linkding 1.36.0 are broken | 16 | yes |
| [piwigo-139](../dataset/piwigo-139) | Problem with adding multiple tags on uploading photos | 19 | setup written, to be checked |
| [piwigo-166](../dataset/piwigo-166) | Photos uploaded from Piwigo NG aren't importing with metadata | 19 | setup written, to be checked |
| [qbitcontroller-108](../dataset/qbitcontroller-108) | qBitController #108: Adding a torrent no longer respect default management mode | 13 | yes |
| [qbitcontroller-254](../dataset/qbitcontroller-254) | qBitController #254: "Torrent Content Layout" dropdown menu is broken | 19 | yes |
| [readyou-398](../dataset/readyou-398) | ReadYou #398: "Mark Feed/Category as Read" buttons do not correctly update articles as read on remote Fever repositories | 12 | yes |
| [seadroid-901](../dataset/seadroid-901) | Cannot see shared link, it creates everytime a new one | 16 | setup written, to be checked |
| [shiori-49](../dataset/shiori-49) | Shiori client #49: Archive not being created | 14 | yes |
| [shiori-53](../dataset/shiori-53) | Sharing to Shiori saves URL as title (issue #53; exact title verify at prove-prep) | 12 | not yet |
| [simplecalendar-571](../dataset/simplecalendar-571) | Event type incorrectly changed when editing | 36 | setup written, to be checked |
| [squeezer-694](../dataset/squeezer-694) | Squeezer #694: Failed setting up new Alarm Clock | 8 | yes |
| [tasks-1407](../dataset/tasks-1407) | Loosing parent relation after copying and moving task | 22 | setup written, to be checked |
| [tempus-800](../dataset/tempus-800) | Tempus #800: Editing the playlist breaks the track list in it | 22 | yes |
| [tempus-969](../dataset/tempus-969) | Tempus #969: Adding a track through the playlist chooser can change the playlist visibility | 16 | yes |
| [transdroid-618](../dataset/transdroid-618) | magnet link space handling | 26 | setup written, to be checked |
| [tremotesf-292](../dataset/tremotesf-292) | Alternate Up/Down Speeds Reversed | 10 | setup written, to be checked |
| [tremotesf-294](../dataset/tremotesf-294) | ▶️/"Start Now" Reversed | 7 | not yet |
| [tremotesf-53](../dataset/tremotesf-53) | Alternative limits don't work properly | 10 | setup written, to be checked |
| [vicu-98](../dataset/vicu-98) | Vicu #98: Date/time field: manual edit clears the time on done | 24 | yes |
| [vikunja-app-29](../dataset/vikunja-app-29) | vikunja-app-29 — Select-all delete keeps list description text | 30 | not yet |
| [waterfly-779](../dataset/waterfly-779) | Transactions registered in wrong timezone. | 22 | setup written, to be checked |
| [wger-1084](../dataset/wger-1084) | Workout log not logging on correct date | 25 | setup written, to be checked |
| [wger-576](../dataset/wger-576) | incorrect timezone handling for ingredient logs, causes consumed items to show up for yesterday instead of today | 20 floor (21 incl. OK dialog) | setup written, to be checked |
| [wger-790](../dataset/wger-790) | Workout Session - start/end time are invalid | 27 | setup written, to be checked |
| [wger-990](../dataset/wger-990) | Copying previous set with no RiR saves RiR=0 instead of null | 11 | setup written, to be checked |

## To be tested, checked by us: 27

| Bug | What is reported | Steps in the proof | Ready to run |
|---|---|---|---|
| [beecount-574](../dataset/beecount-574) | BeeCount #574: [Bug] 更新资产估值后未同步变更，导致云端资产金额不一致 | - | yes |
| [contacts-182](../dataset/contacts-182) | Simple Contacts #182: Editing contacts will delete/clear hidden fields instead of ignoring them | - | yes |
| [element-3938](../dataset/element-3938) | Element Android #3938: Membership setting on creating new room doesn't work | - | yes |
| [etar-2019](../dataset/etar-2019) | Etar Calendar #2019: Making a recurring event with Etar can cause errors with other caldav clients | - | yes |
| [etar-2197](../dataset/etar-2197) | Etar #2197: Duplicating an event merges all guest addresses into one invalid address; the copy is saved without guests | - | yes |
| [fossify-1019](../dataset/fossify-1019) | Fossify Calendar #1019: "Last used calendar" setting ignored in v1.10, always defaults to "Local calendar" | - | yes |
| [fossify-641](../dataset/fossify-641) | Fossify Calendar #641: Singular modification of a recurring event are not synchronized | - | yes |
| [grocy-585](../dataset/grocy-585) | Grocy Android #585: Ingredient amount set in the recipe view not correctly passed to the server | - | yes |
| [grocy-596](../dataset/grocy-596) | Grocy Android #596: New master product: Stock units vs. shopping units | - | yes |
| [grocy-758](../dataset/grocy-758) | Grocy Android #758: Incorrect implicit unit conversion when adding stocks | - | yes |
| [grocy-778](../dataset/grocy-778) | Grocy Android #778: Decimal places for display used for quantity unit conversion instead of input. | - | yes |
| [invninja-719](../dataset/invninja-719) | Invoice Ninja (admin portal) #719: Creating / editing manual time entries in the mobile application corrupts the task's timesheets | - | yes |
| [invoiceninja-234](../dataset/invoiceninja-234) | Invoice Ninja #234: Problem with tasks | - | yes |
| [kitchenowl-759](../dataset/kitchenowl-759) | KitchenOwl #759: Recipe added to the meal planner lands one day early | - | yes |
| [kitshn-451](../dataset/kitshn-451) | kitshn #451: Meal plan default servings is wild | - | yes |
| [komelia-109](../dataset/komelia-109) | Komelia #109: In continuous reader mode, chapters reset to page 1 instead of being marked as read | - | yes |
| [moneybuster-75](../dataset/moneybuster-75) | MoneyBuster #75: New bill - comment lost (v0.1.12) | - | yes |
| [nccookbook-118](../dataset/nccookbook-118) | Nextcloud Cookbook (Flutter app) #118: NoSuchMethodError: addAll | - | yes |
| [thunderbird-11348](../dataset/thunderbird-11348) | Thunderbird #11348: "Edit as new mail" after send fail always sets the identity to default identity? | - | yes |
| [trackhop-96](../dataset/trackhop-96) | Trackhop #96: iTunes Library.xml playlist synced to Navidrome comes back out of order | - | yes |
| [ultrasonic-528](../dataset/ultrasonic-528) | Ultrasonic #528: Saving playlists does not work | - | yes |
| [waterfly-413](../dataset/waterfly-413) | Waterfly III #413: Bill assignment not saved | - | yes |
| [wger-1149](../dataset/wger-1149) | wger #1149: Cannot save exercise when added outside of the routine | - | yes |
| [woocommerce-13399](../dataset/woocommerce-13399) | WooCommerce #13399: Add a different shipping address switch control loses its state | - | yes |
| [wordpress-11040](../dataset/wordpress-11040) | WordPress #11040: Slug isn't being set on self-hosted sites | - | yes |
| [wordpress-18123](../dataset/wordpress-18123) | WordPress #18123: Permalinks change when updating page title | - | yes |
| [wordpress-8347](../dataset/wordpress-8347) | WordPress #8347: Private status not saved correctly | - | yes |

## Waiting for a first try: 28

| Bug | What is reported | Steps in the proof | Ready to run |
|---|---|---|---|
| [actua-743](../waiting/actua-743) | Deleting a transfer leg or changing it to an expense leaves the other leg behind | - | not yet |
| [actua-748](../waiting/actua-748) | Picking "Transfer: <account>" on a split line creates a payee with that name instead of a transfer | - | not yet |
| [actua-857](../waiting/actua-857) | Schedule templates fund non-monthly schedules with a different formula | - | not yet |
| [collect-3033](../waiting/collect-3033) | When repeat with field-list appearance is deleted, the wrong repeat instance is removed | - | not yet |
| [collect-3751](../waiting/collect-3751) | The first answer is removed even if a user tries to remove another answer from the field-list | - | not yet |
| [element-4735](../waiting/element-4735) | Polls: unable to create a poll with more than 10 answers | - | not yet |
| [fossify-1465](../waiting/fossify-1465) | Deleting contact birthdays/anniversaries deletes unrelated CalDAV events | - | not yet |
| [gitnex-1216](../waiting/gitnex-1216) | Unable to apply a label to an issue | - | not yet |
| [grocykmp-21](../waiting/grocykmp-21) | Shopping list workflows broken | - | not yet |
| [invoiceninja-178](../waiting/invoiceninja-178) | No Tax on Invoice | - | not yet |
| [invoiceninja-217](../waiting/invoiceninja-217) | ["Feature Request"] Do not hide the put-at-end-Option for articles/positions | - | not yet |
| [invoiceninja-265](../waiting/invoiceninja-265) | [BUG] Task with 0 hours creates a service-line with 1 hour | - | not yet |
| [invoiceninja-488](../waiting/invoiceninja-488) | Expenses - Currency changes to US Dollar | - | not yet |
| [invoiceninja-672](../waiting/invoiceninja-672) | Duplicating/cloning quotes into quotes turns tasks into products | - | not yet |
| [k9-4219](../waiting/k9-4219) | Opening Draft loses Reply-To header | - | not yet |
| [k9-6895](../waiting/k9-6895) | Wrong identity chosen when replying from sent mail | - | not yet |
| [k9-7111](../waiting/k9-7111) | mail sent from identity without display name gets displayname 'null' for messages saved as draft | - | not yet |
| [kitshn-38](../waiting/kitshn-38) | Unclear at what point deletion actually takes place when deleting steps | - | not yet |
| [librechat-936](../waiting/librechat-936) | [Bug]: Agent editor caps subagents at 10 regardless of the server's limit | - | not yet |
| [meron-277](../waiting/meron-277) | Bug: Reply addresses the original recipient when the sender is another configured account | - | not yet |
| [moodle-4810](../waiting/moodle-4810) | Cannot Set Date Fields Individually in Database Activity Entries | - | not yet |
| [thunderbird-11256](../waiting/thunderbird-11256) | 21.0b2 Empty trash option does not remove any emails. | - | not yet |
| [thunderbird-12178](../waiting/thunderbird-12178) | Original message not flagged `\Answered` (or `\Forwarded`) when a reply is sent from a saved draft | - | not yet |
| [thunderbird-7536](../waiting/thunderbird-7536) | Multiple signatures inserted when editing as new message | - | not yet |
| [untare-56](../waiting/untare-56) | Meal plan api error - could not create meal plan | - | not yet |
| [wger-1100](../waiting/wger-1100) | Unable to change options in new rep entry | - | not yet |
| [woocommerce-12687](../waiting/woocommerce-12687) | Coupons disappearing from an order | - | not yet |
| [woocommerce-6530](../waiting/woocommerce-6530) | [Refunds] Refund amount calculation uses line_items.price number without guarding for precision | - | not yet |

## Kept aside: 4

| Bug | What is reported | Steps in the proof | Ready to run |
|---|---|---|---|
| [lagrange-288](../dataset/lagrange-288) | Multipart audiobook progress stuck at first-track percentage | 15 | not yet |
| [lissen-337](../dataset/lissen-337) | Audiobooks not getting finished on server | 8-10 | not yet |
| [nextcloud-deck-644](../dataset/nextcloud-deck-644) | Labels in cards are added with every save action | - | not yet |
| [nextcloud-notes-935](../dataset/nextcloud-notes-935) | Source: https://github.com/nextcloud/notes-android/issues/935 | - | not yet |
