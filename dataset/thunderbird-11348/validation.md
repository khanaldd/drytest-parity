# Validation: thunderbird-11348

One uncounted trial by the agent with the APK alone, on an empty server and a fresh install: set up the mailbox by hand, added a second identity, sent a message from it, opened this message in the sent folder and sent it once more with "Edit as new message". The second message went out from the account's own address. The bug was in the data at step 47.
