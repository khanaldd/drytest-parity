# Validation: grocy-585

One uncounted trial by the agent with the APK alone, on an empty server and a fresh install: signed in, made a recipe, added Langkornreis as an ingredient with 100 and the unit Gramme. The app's list showed "Langkornreis 100 Grammes"; the server had stored the amount 100 in kilogrammes with the unit id of the gramme. The bug was in the data at step 25 of 30.
