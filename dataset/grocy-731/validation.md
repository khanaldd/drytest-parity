# Validation: grocy-731

## Proof from the crawl repository
- Run: https://github.com/khanaldd/datasettest-parity/actions/runs/51471783259
- The app with the bug stored the wrong data in 3 of 3 runs and on a second way (the product's name typed before the list was chosen), the fixed app and the website the right data.

| run | before (API) | after (API) |
|---|---|---|
| buggy-1 to buggy-3 | no entry | 2 of the new product on the list "Default" (grocy's first one) |
| fixed-1 to fixed-3 | no entry | 2 of the new product on the list "Weekend" |
| second-route | no entry | 2 of the new product on the list "Default" |
| website | no entry | 2 of the new product on the list "Weekend" |

Evidence: verdict.json and the screenshots in the crawl repository's folder of this case.

## Checked here on 2026-12-23
- The app is GitHub's release file, the one the crawl's proof used.
- By hand on the emulator, about 24 steps with connecting: for a new entry the list Weekend was chosen, then a product that did not exist was made on the way. The form then showed "Shopping list" again, and the server stored the entry with shopping_list_id 1 (Weekend is 2).
- **The website does the same when the list is changed in the form** (website run of 2026-12-23): "Create shopping list item", Weekend chosen, "Add as new product", product saved, and the form is back on "Shopping list". The crawl's website check opened the list Weekend first and added the item there, which stores it rightly. So on the report's own path grocy 3.3.2's website is no reference for the right data; the fixed app 3.3.0 is.
- The reported moment is the form after the product was saved. The stored data shows it only once the entry is saved too: a run that stops at the form has to be judged from its screens.
