"""recs.py <slug> [...]: writes the record files of the bugs whose trial was seen (V[slug] = what the trial showed). Run in the project's folder."""
import json,os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent)); from rec import rec
V=json.loads((Path(__file__).parent/"seen.json").read_text(encoding="utf-8"))
fd="https://f-droid.org/archive/"; gh="https://github.com/"
R={}
R["paperless-316"]=dict(app="Paperless Mobile",issue=gh+"astubenbord/paperless-mobile/issues/316",title="Changes of a document are not saved",opened="2023-12-31",fix="the release 3.1.4",before="3.1.3",after="3.1.4",
 after_note=dict(file="paperless-mobile_3.1.4.apk",url="",size="as published"),server="Paperless-ngx 2.0.1",api_check="GET /api/documents/ shows the old title and date; /parity/refused/ lists the refused edit",
 symptom="An edit of a document is refused by the server (HTTP 400), so nothing of it is stored.",website_stores="the new title and the new date",app_stores="the document as it was",
 steps=["Open the document Seed document.","Press the pencil (Edit).","Change the title.","Change the date.","Press Save. This is where the bug acts: the server refuses the request."],
 web=["Open Documents and the document Seed document.","Change the title and the date.","Press Save."],
 needs="A Paperless-ngx server with the account tester and the document Seed document. A small middleware (docker/paperless-316/parity_refused.py) notes refused edits; it changes no answer.",
 domain="document management",api="REST, /api/documents/",website="Paperless-ngx",source=gh+"astubenbord/paperless-mobile",why="the version of the report; the release after it has the fix")
R["beecount-574"]=dict(app="BeeCount",issue=gh+"TNT-Likely/BeeCount/issues/574",title="Update valuation of an account is not synchronised",opened="2026-10-22",fix="pull request 660",before="3.9.0",after="4.1.0",
 after_note=dict(file="beecount-4.1.0-x86_64.apk",url=gh+"TNT-Likely/BeeCount/releases/tag/4.1.0",size="as published"),server="BeeCount Cloud 1.8.0",api_check="the account's initial balance in the web API",
 symptom="The new value of an account that the app takes with \"Update valuation\" never reaches the server.",website_stores="the account with the new value",app_stores="the account with its old value",
 steps=["Sign in to the cloud server in the app's settings.","Open the assets page and add an account.","Choose the type (a valuation account), type the name and the value 100, and save.","Open the account and press Update valuation.","Type the new value and press OK. This is where the bug acts.","Synchronise."],
 web=["Open the accounts page.","Add an account with the value 100.","Edit it and type the new value."],
 needs="A BeeCount Cloud server with an account and no ledger data. The report is in Chinese; app and website are in English here.",
 domain="bookkeeping",api="REST of BeeCount Cloud",website="BeeCount Cloud's web pages",source=gh+"TNT-Likely/BeeCount",why="a version with the fault (updateAccountValuation records no change, read in its source); the fix came with 4.1.0")
R["invninja-719"]=dict(app="Invoice Ninja (admin portal)",issue=gh+"invoiceninja/admin-portal/issues/719",title="Editing manual timesheets in the mobile app corrupts them",opened="2025-05-25",fix="the release 5.0.183",before="5.0.173",after="5.0.183",
 after_note=dict(file="",url="",size="as published"),server="Invoice Ninja 5.11.79",api_check="the time_log of the task, read every two seconds by docker/invninja-719/adapter.py",
 symptom="A stored time entry of a task is written over when another one is edited in the app.",website_stores="all time entries",app_stores="fewer entries, one of them written over",
 steps=["Open Tasks and press +.","Type the description.","Open the tab Times and add the first entry: date, start and end.","Add the second entry and save.","Edit the task again, open Times and add the third entry with its date and times.","Add the fourth entry in the same way.","Save. The list on the screen is sorted, the stored one is not, so an edit lands on another entry."],
 web=["Open Tasks and New Task.","Type the description and add two time entries.","Save.","Open the task again, add two more entries and save."],
 needs="An Invoice Ninja server with one company and no task. The dates must lie in the future, as in the report.",
 domain="time tracking and invoices",api="REST v1 (/api/v1/tasks)",website="Invoice Ninja's web client",source=gh+"invoiceninja/admin-portal",why="the reported version is 5.0.172; 5.0.173 has the same code (task_edit_times.dart)")
R["contacts-182"]=dict(app="Simple Contacts",issue=gh+"SimpleMobileTools/Simple-Contacts/issues/182",title="Hidden contact fields are discarded after editing",opened="2018-05-30",fix="commit 824a8d1",before="4.0.3",after="4.0.4",
 after_note=dict(file="",url="",size="as published"),server="Nextcloud 31.0.6 with Contacts 7.1.4",api_check="CardDAV: ORG and URL of the contact (docker/contacts-182/adapter.py)",
 symptom="Fields of a contact that the app does not show are deleted on the server when the contact is edited in the app.",website_stores="the contact with its organisation, website and the new number",app_stores="the contact without organisation and website",
 steps=["Open the settings, Manage shown contact fields, and switch on Organization and Websites.","Go back and press + to make a contact.","Choose where it is stored: the synced address book.","Type name, number, organisation and website, and save.","Open the settings again and switch both fields off.","Open the contact, press Edit, change the number and save. This is where the bug acts; DAVx5 uploads the contact a few seconds later."],
 web=["Open the Contacts app and New contact.","Type name, organisation, website and number.","Open the contact again and change the number."],
 needs="A Nextcloud server with the account tester and an empty address book. On the phone DAVx5 is set up before the clock starts.",
 domain="contacts over CardDAV",api="CardDAV; the probes read docker/contacts-182/adapter.py on port 13950",website="Nextcloud Contacts",source=gh+"SimpleMobileTools/Simple-Contacts",why="the version of the report",
 second_app="DAVx5 4.5.9 (at.bitfire.davdroid, versionCode 405090005) joins the phone's contacts with the server")
R["grocy-596"]=dict(app="Grocy Android",issue=gh+"patzly/grocy-android/issues/596",title="New master product: Stock units vs. shopping units",opened="2022-12-15",fix="commit a0536e2",before="3.2.1",after="3.3.0",
 after_note=dict(file="",url="",size="as published"),server="grocy 3.3.2",api_check="GET /api/objects/quantity_unit_conversions has no entry for the product",
 symptom="A unit conversion that is added to a product in the app is refused, so it is not stored and the stock unit cannot be changed.",website_stores="the conversion and the new stock unit",app_stores="the product without the conversion",
 steps=["Open Master data, Products, and press +.","Type the name.","Open Location and choose one.","Open Quantity unit and choose the stock unit Piece and the purchase unit Pack.","Save the product.","Open the product again, Unit conversions, and press +.","Choose the units, type the factor 1 and save. This is where the bug acts."],
 web=["Open Master data, Products, Add.","Fill in the name, the location and the units, and save.","Add a unit conversion to the product.","Change the stock unit."],
 needs="A grocy server with one user. Its units Piece and Pack are there from the start.",
 domain="household stock",api="REST with an API key",website="grocy",source=gh+"patzly/grocy-android",why="the last version before the fix that F-Droid and the releases have")
R["grocy-585"]=dict(app="Grocy Android",issue=gh+"patzly/grocy-android/issues/585",title="Recipe ingredients: the amount is not converted",opened="2022-11",fix="commit cab3872a",before="2.3.0",after="3.0.0",
 after_note=dict(file="",url="",size="as published"),server="grocy 3.3.1",api_check="GET /api/objects/recipes_pos: amount and qu_id",
 symptom="An ingredient of 500 grammes is stored with the amount 500 in the product's stock unit, kilogrammes.",website_stores="the amount 0.5",app_stores="the amount 500",
 steps=["Open Recipes and press +.","Type the name of the recipe.","Open Ingredients and press +.","Choose the product Langkornreis.","Choose the unit Gramme and type 500.","Save the ingredient. This is where the bug acts.","Save the recipe."],
 web=["Open Recipes, Add.","Type the name and save.","Add an ingredient: the product, 500 and the unit Gramme.","Save."],
 needs="A grocy server with one user, the units Kilogramme and Gramme (1000 to 1) and the product Langkornreis that is kept in kilogrammes, as in the report.",
 domain="household stock and recipes",api="REST with an API key",website="grocy",source=gh+"patzly/grocy-android",why="the version of the report")
R["komelia-105"]=dict(app="Komelia",issue=gh+"Snd-R/Komelia/issues/105",title="The next volume is not marked as in progress",opened="2026",fix="the release 0.18.2",before="0.18.1",after="0.18.2",
 after_note=dict(file="",url="",size="as published"),server="Komga 1.23.6",api_check="GET /api/v1/books with read_status",
 symptom="After the end of a volume the next one is opened in the reader, and no reading progress is stored for it.",website_stores="volume 1 finished, volume 2 in progress",app_stores="volume 1 finished, nothing for volume 2",
 steps=["Open the library and the series Seed series.","Open Seed volume 1 and read it.","Turn every page up to the last one.","Go on to the next book.","Stay on its first page and leave the reader."],
 web=["Open the series and Seed volume 1.","Read it to its last page.","Go on to the next book.","Leave the reader."],
 needs="A Komga server with one library: the series Seed series with two short volumes, nothing read.",
 domain="comics and books",api="REST v1",website="Komga",source=gh+"Snd-R/Komelia",why="the version of the report")
R["deck-644"]=dict(app="Nextcloud Deck",issue=gh+"stefan-niedermann/nextcloud-deck/issues/644",title="Every save adds the labels of a card once more",opened="2020-08-04",fix="the release 1.9.7",before="1.9.3",after="1.9.7",
 after_note=dict(file="",url="",size="as published"),server="Nextcloud 18.0.7 with Deck 1.0.5",api_check="GET stacks: the labels of the card (docker/deck-644/adapter.py)",
 symptom="A label of a card is stored twice after the card was saved twice in the app.",website_stores="the card with its label once",app_stores="the card with the same label two times or more",
 steps=["Choose the account that the Nextcloud app offers.","Open the board Parity and the list To do.","Press + and type the title of the card.","Choose the label To review.","Save.","Open the card, type the description and save again. This is where the bug acts."],
 web=["Open Deck and the board Parity.","Add a card to the list To do.","Open it, choose the label and write the description."],
 needs="A Nextcloud server with the account tester, the board Parity and its empty list To do. The Nextcloud app on the phone is signed in before the clock starts, because Deck takes its account from it.",
 domain="boards",api="Deck's REST API",website="Nextcloud Deck",source=gh+"stefan-niedermann/nextcloud-deck",why="the version of the report",
 second_app="Nextcloud Files 3.12.1 (com.nextcloud.client, versionCode 30120190) gives Deck its account")
R["thunderbird-11348"]=dict(app="Thunderbird",issue=gh+"thunderbird/thunderbird-android/issues/11348",title="Edit as new message uses the default identity",opened="2026-07-31",fix="commit 3ea3728",before="23.1",after="24.0",
 after_note=dict(file="",url="",size="as published"),server="Dovecot 2.3.21.1 with Roundcube 1.6.22",api_check="the From line of the messages in the folder Sent (docker/thunderbird-11348/desk.py)",
 symptom="A message of the second identity that is edited as a new message goes out from the default identity.",website_stores="both messages from the second identity",app_stores="the second message from the default identity",
 steps=["Set up the mailbox by hand: address, password, IMAP server and port, SMTP server and port, no security.","Open the account's settings, Sending mail, Manage identities.","Add the identity Parity Office with its address and save.","Go back and press Compose.","Choose the second identity as the sender.","Type the recipient, the subject and a text, and send.","Open the folder Sent and the message.","Choose Edit as new message in the menu and send it. This is where the bug acts."],
 web=["Open Settings, Identities, and add the second one.","Compose a message, choose it as the sender, and send.","Open the message in the folder Sent.","Choose Edit as new and send it."],
 needs="A mail server with one empty mailbox. The report turns the network off to catch the message before it is sent; here a sent message is taken, which goes through the same code.",
 domain="mail",api="IMAP; the probes read docker/thunderbird-11348/desk.py on port 14010",website="Roundcube",source=gh+"thunderbird/thunderbird-android",why="the last release before the fix")
R["tasks-1672"]=dict(app="Tasks.org",issue=gh+"tasks/tasks/issues/1672",title="Tag rename is not synchronised to the tasks",opened="2021-11-07",fix="commit 22a8f3a8",before="15.7.2",after="15.7.3",
 after_note=dict(file="",url="",size="as published"),server="Nextcloud 31.0.4 with Tasks 0.18.1",api_check="CalDAV: the CATEGORIES of the tasks (docker/tasks-1672/adapter.py)",
 symptom="After a tag was renamed in the app, a task made before still has the old name on the server.",website_stores="both tasks with the new tag",app_stores="the first task with the old tag, the second with the new one",
 steps=["Go through the first pages of the app and choose the list parity1672.","Press + and type the title of the first task.","Open Tags, type the new tag's name and create it.","Save the task.","Open the menu, the tag, and its settings.","Type the new name and save.","Press + and type the title of the second task.","Choose the renamed tag and save. DAVx5 uploads the tasks a few seconds later."],
 web=["Open the Tasks app and the list parity1672.","Add the first task and give it the tag.","Take the tag off and give the new one.","Add the second task with the new tag."],
 needs="A Nextcloud server with the account tester and the empty task list parity1672. On the phone DAVx5 is set up before the clock starts.",
 domain="tasks over CalDAV",api="CalDAV; the probes read docker/tasks-1672/adapter.py on port 13920",website="Nextcloud Tasks",source=gh+"tasks/tasks",why="the last release before the fix; the report names 11.12",
 second_app="DAVx5 4.4.3.2 (at.bitfire.davdroid, versionCode 404030200) joins Tasks.org with the server")
R["k9-4872"]=dict(app="K-9 Mail",issue=gh+"thunderbird/thunderbird-android/issues/4872",title="Web addresses in drafts are expanded every time the draft is opened",opened="2020-07-08",fix="the release 5.722",before="5.717",after="5.722",
 after_note=dict(file="k9-5.722.apk",url=gh+"thunderbird/thunderbird-android/releases/tag/5.722",size="as published"),server="Dovecot 2.3.21.1 with Roundcube 1.6.22",api_check="the text of the draft in the folder Drafts (docker/k9-4872/desk.py)",
 symptom="A web address in a draft is stored twice, the second time in angle brackets, after the draft was opened and saved again.",website_stores="the text as typed",app_stores="the address, the address again in angle brackets, and the rest",
 steps=["Set up the mailbox by hand: address, password, IMAP server and port, SMTP server and port, no security.","Press Compose.","Type the recipient, the subject and a text with a web address.","Go back and choose Save draft.","Open the folder Drafts and the draft.","Add a word and save the draft again. This is where the bug acts."],
 web=["Compose a message with the address in its text.","Save it as a draft.","Open the draft, add a word and save it again."],
 needs="A mail server with one empty mailbox.",
 domain="mail",api="IMAP; the probes read docker/k9-4872/desk.py on port 13890",website="Roundcube",source=gh+"thunderbird/thunderbird-android",why="the version of the report")
R["simplecal-2103"]=dict(app="Simple Calendar Pro",issue=gh+"SimpleMobileTools/Simple-Calendar/issues/2103",title="Editing a recurring event restores changed and deleted occurrences",opened="2023-06-06",fix="pull request 2093",before="6.21.9",after="6.22.0",
 after_note=dict(file="",url=gh+"SimpleMobileTools/Simple-Calendar/releases",size="as published"),server="Nextcloud 31.0.6 with Calendar",api_check="CalDAV: EXDATE and the exceptions of the series (docker/simplecal-2103/adapter.py)",
 symptom="A day of a series that was deleted in the app is there again after the series was edited.",website_stores="the edited series without the deleted day",app_stores="the edited series with the deleted day",
 steps=["Open the settings, switch on CalDAV sync and choose the calendar.","Go back and press + to make an event.","Type the title, the times and the repetition, and choose the calendar.","Save.","Open one occurrence and delete only that one.","Open another occurrence, change its times and save it for all occurrences. This is where the bug acts (a change of the title alone keeps the deleted day away: trial of 2026-12-24)."],
 web=["Open the Calendar app and New event.","Type the title, the times and the repetition, and save.","Open one occurrence and delete only that one.","Open another one, change it and save it for the series."],
 needs="A Nextcloud server with the account tester and an empty calendar. On the phone DAVx5 is set up before the clock starts.",
 domain="calendar over CalDAV",api="CalDAV; the probes read docker/simplecal-2103/adapter.py on port 13910",website="Nextcloud Calendar",source=gh+"SimpleMobileTools/Simple-Calendar",why="the version of the report",
 second_app="DAVx5 4.5.9 (at.bitfire.davdroid, versionCode 405090005) joins the phone's calendar with the server")
import re,tomllib
for s in sys.argv[1:]:
    d=dict(R[s]); t=Path("dataset")/s/"bug-report.txt"; b=t.read_text(encoding="utf-8")
    d["title"]=re.search(r'^"(.+)"$',b,re.M)[1]; d["opened"]=re.search(r"Opened:\s+(\S+)",b)[1]  # as the tracker has them
    c=tomllib.loads((Path("config")/s/"service.toml").read_text(encoding="utf-8"))["android"]
    rec(s,validation=V[s],**d); print(s,"written:",sorted(p.name for p in (Path("dataset")/s).iterdir()))
