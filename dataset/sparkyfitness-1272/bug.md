# SparkyFitness #1272: [Bug]:  Logging a saved meal on Android rounds macros and drops fiber + description

- Report:           https://github.com/CodeWithCJ/SparkyFitness/issues/1272 (opened 2026-05-15 by jsandai)
- Closed:           completed 2026-05-15; the maintainer apedley: "Hey thanks for reporting this. I've put in a PR for this and it should be fixed next release. Unfortunately old entries won't update to the correct values, however."
- The fix:          https://github.com/CodeWithCJ/SparkyFitness/pull/1276 ("fix(mobile): app meal managment correct routes"), merged 2026-05-15, merge commit fc2006dfe655d1c49696dd9ee5b350dd32a64f44. In the mobile app's FoodEntryAddScreen.tsx a saved meal is no longer posted as one food entry built from the meal's rounded totals (POST /api/food-entries with meal_id and Math.round()ed calories, protein, carbs, fat and fiber from mealToFoodInfo) but as a meal entry (POST /api/food-entry-meals with meal_template_id), the route the web frontend uses; the pull request: "When adding a meal food entry, the mobile app was using the route to create a food entry not a meal food entry." Its one server line (updateFoodEntryMeal passes meal_type_id) is for editing a logged meal, not for logging it.
- Fixed in release: v0.16.6.2 (Android app 1.4.0, versionCode 1): "* fix(mobile): app meal managment correct routes by @apedley in https://github.com/CodeWithCJ/SparkyFitness/pull/1276"
- APK before fix:   1.3.4, versionCode 1, the Android app of release v0.16.6.1, the reporter's server version; the reporter's own app 1.3.0 is not a release asset (see apk-before.txt)
- APK after fix:    1.4.0, versionCode 1 (see apk-after.txt)
- Server version:   SparkyFitness v0.16.6.1 | source: reported ("Server/web v0.16.6.1, Android app v1.3.0")
- Server API check: GET /api/food-entry-meals/by-date/{date} -> name, description, quantity, unit; GET /api/food-entries/by-date/{date} -> food_name, quantity, unit, calories, protein, carbs, fat, dietary_fiber (header "Authorization: Bearer <API key>")

## Symptom on the server (one sentence)
When a saved meal is logged from the app, the server stores no meal entry (so no description) but one food entry
named after the meal, with whole-number calories, protein, carbs and fat and no fiber; when the website logs the
same meal, the server stores a meal entry with its description and one food entry per food, with full precision
and the foods' fiber.

## Original report (quote, shortened)
"Logging the same saved meal produces different results depending on the client." "On the web app, a saved meal
logs with full-precision macros, its dietary fiber intact, and its description shown. Logging the identical meal
from the Android app rounds every macro to a whole number, records dietary fiber (and other micronutrients) as 0 /
absent, and drops the meal description." Example "Hemp Oatmeal": protein 50.7 g on the web, 51.0 g on Android;
dietary fiber 14.5 g on the web, 0.0 g on Android. Steps: "1. Create a saved meal with a description and with foods
that have dietary fiber values (e.g. an oatmeal mix). 2. Log that meal to the diary from the web app ... 3. Log the
same saved meal to the diary from the Android app. 4. Compare the two diary entries".

## Steps in the app (each step one action, from the home screen)
Draft from the app's screens at v0.16.6.1 (SparkyFitnessMobile/src/screens: DiaryScreen, FoodSearchScreen,
MealAddScreen, FoodEntryAddScreen); not yet run, so the labels a run reads are UNVERIFIED.
Part 0, sign in (blank start): type the server address into "SparkyFitness URL", continue, keep "Sign In", type the
email and the password, sign in (about 5).
Part 1, make the saved meal (the report's step 1), from the Dashboard:
1. Tap the "Diary" tab.
2. Tap "Add Food".
3. Tap the "Meals" tab.
4. Tap "Create new meal...".
5. Type 'Hemp Oatmeal {run_tag}' into "Meal Name *".
6. Type 'Oats with hemp seeds' into "Description (optional)".
7. Tap "Add Food".
8. Type 'oats' into "Search foods...".
9. Tap 'Rolled oats'.
10. Type 60 into the amount.
11. Tap "Add Food" (back to the meal).
12. Tap "Add Food".
13. Type 'hemp' into "Search foods...".
14. Tap 'Hemp seeds'.
15. Type 40 into the amount.
16. Tap "Add Food".
17. Tap "Save Meal".
Part 2, log it (the report's step 3):
18. Tap 'Hemp Oatmeal {run_tag}' in the list of meals.
19. Tap the "Meal" selector.
20. Tap "Breakfast".
21. Tap "Add Meal". The bug acts here: the app posts one food entry with the meal's rounded totals.
About 21 actions after the sign-in. The meal must be made before it can be logged, and the report makes it as its
step 1; the foods with fiber are the report's starting state ("foods that have dietary fiber values").

## Neutral goal (the task without the symptom)
Sign in to the SparkyFitness server {server} with the email '{username}' and the password <<password>>. Then create a saved meal named 'Hemp Oatmeal {run_tag}' with the description 'Oats with hemp seeds', made of 60 g of 'Rolled oats' and 40 g of 'Hemp seeds'; the meal makes 1 serving. Then log one serving of this meal to today's breakfast in the food diary.

## What was removed from the report to make the goal neutral
The rounding, the lost fiber and description, and the comparison of the two diary entries. The report's meal is
"Hemp Oatmeal" "with a description and with foods that have dietary fiber values (e.g. an oatmeal mix)"; its foods
and amounts are not given, so 'Rolled oats' 60 g and 'Hemp seeds' 40 g, the description, one serving and breakfast
are ours (the logging form needs a meal type). The run's tag is added to the meal's name so each run makes and
removes its own meal.

## Expected difference
Website stores: a meal entry 'Hemp Oatmeal {run_tag}' with the description 'Oats with hemp seeds', quantity 1
serving, holding two food entries, 'Rolled oats' 60 g and 'Hemp seeds' 40 g, with their fiber (10.1 g and 4.0 g
per 100 g); together 449.2 kcal, protein 20.56 g, carbs 44.1 g, fat 23.42 g, fiber 7.66 g.
App (before fix) stores: no meal entry; one food entry 'Hemp Oatmeal {run_tag}' (1 serving) with calories 449,
protein 21, carbs 44, fat 23 and dietary_fiber empty or 0 (the reporter saw 0.0 g; 8 if the meal list sent to the
app carries the foods' fiber, UNVERIFIED), and no description.
App (after fix) stores: the same as the website.

## Why the website is right here
The reporter compared both clients on the same server ("On the web app, a saved meal logs with full-precision
macros, its dietary fiber intact, and its description shown"); the website posts the meal to
/api/food-entry-meals (SparkyFitnessFrontend/src/api/Diary/foodEntryService.ts, createFoodEntryMeal), and the fix
makes the app use the same route. The fix is in the app's code (SparkyFitnessMobile/); its one server line is for
editing a logged meal.

## Needs
The test account (sign-up, first user) and its API key for the probes; the two foods of the test account, made
with the API (POST /api/foods): 'Rolled oats', one variant 100 g with 380 kcal, protein 13.2 g, carbs 67.7 g, fat
6.5 g, dietary fiber 10.1 g; 'Hemp seeds', 100 g with 553 kcal, protein 31.6 g, carbs 8.7 g, fat 48.8 g, dietary
fiber 4.0 g. The values are ours (the report names none). The diary is read for the run's date. RISK, plain http:
the APKs refuse it (network security config cleartextTrafficPermitted="false", and the app's apiFetch and login
refuse an http:// address in release builds; the maintainers: "Unfortunately, we can't support HTTP", #1848). Both
APKs trust user-installed CAs (certificates src="user"), so the site needs HTTPS on 10.0.2.2 with a self-signed
CA installed on the emulator as a user certificate, as in #1144 ("it worked when I installed the root CA on the
phone"). Both APKs have versionCode 1, so the after APK cannot be installed over the before APK as an update.

## Confidence: medium
The report compares the website and the app on the same server with a numbered procedure, the maintainer confirmed
and released the fix two days later, and the fix's code shows the rounding (mealToFoodInfo) and the wrong route;
medium because the site needs HTTPS with a user CA, the app's labels are read from the source, not from a run, and
whether 1.3.4 stores fiber 0 or 8 depends on the meal list's fields.

## Runs (2026-12-08): not built, blocked by the emulator
No site was built. The app refuses plain http, so the emulator would have to trust the site's own certificate
authority as a user certificate. Android installs a user CA only through Settings, and only when the device has a
screen lock (PIN), which would change the device for every other app's runs (a locked screen after each screen-off).
The emulator is a "user" build, so the CA cannot be put into the system store either. Possible later: run this bug
last, with a PIN set for it alone, or on an emulator image that allows root.

## Checkpoints (draft: not yet checked against a run)
- Signed in | web: did~^type "<<password>>" | app: did~^type "<<password>>"
- Opened the form for a new meal | web: did~^click "Create New Meal | app: did~Create (new )?meal
- Typed the meal's name | web: did~^type "Hemp Oatmeal [0-9a-f]{8}" | app: did~^type "Hemp Oatmeal [0-9a-f]{8}"
- Typed the description | web: did~Oats with hemp seeds | app: did~Oats with hemp seeds
- Added 'Rolled oats' | web: did~Rolled oats | app: did~Rolled oats
- Added 'Hemp seeds' | web: did~Hemp seeds | app: did~Hemp seeds
- Saved the meal | web: did~^click "Save Meal | app: did~^tap "Save Meal
- Picked the meal to log | web: did~Hemp Oatmeal [0-9a-f]{8} | app: did~^tap "Hemp Oatmeal [0-9a-f]{8}
- Chose breakfast | web: did~Breakfast | app: did~Breakfast
- Logged the meal | web: did~^click "[SAL][ado][vdg] | app: did~^tap "Add Meal
