# Validation: grocy-596

One uncounted trial by the agent with the APK alone, on an empty server and a fresh install: signed in, made a product with the stock unit Piece and the purchase unit Pack, saved it, then added the unit conversion 1 to 1. Saving it had no effect: the app went on showing "No quantity unit conversions" and the server had none. The bug was in the data at step 37.
