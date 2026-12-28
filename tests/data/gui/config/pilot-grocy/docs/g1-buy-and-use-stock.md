Documentation excerpts for task G1 (Buy and use stock), the source of its documentation plan (docplan in
config/pilot-grocy/pilot.toml). Collected 2026-12-10, before any website run of the pilot. Paraphrased; the pages are
linked for the full text.

From the Grocy website, feature overview (https://grocy.info/):
- Track your purchases: record what you buy and always know what you currently have at home.
- Add new products on the fly while recording a purchase.
- Products are kept in stock with quantity units; minimum stock amounts can be defined per product.
- Everything is also available through a REST API (Swagger UI on /api).

From the Grocy Android FAQ (https://github.com/patzly/grocy-android/blob/master/FAQ.md):
- The app has purchase, consume, transfer and inventory pages; the product field of those pages takes the product.
- Long pressing a clickable element without a label shows what it does.

From the Grocy stock model (the API's entities, /api on any Grocy server; Grocy changelog https://grocy.info/changelog):
- A product has a default location and a quantity unit for stock (and units for purchase and consumption).
- A purchase adds an amount of a product to stock at a location; consuming removes an amount from stock.
- The stock overview lists each product with the amount in stock and where it is.
