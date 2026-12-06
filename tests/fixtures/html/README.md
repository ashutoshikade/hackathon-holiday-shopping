# HTML fixtures (saved store pages, NOT live data)

Raw product pages fetched with a plain HTTP client on 2026-12-06 (~14:05 PT) for the
hero shoe (Brooks Ghost 18, men's). Used only by tests/test_price_jsonld.py.
Prices inside are a snapshot; the app always reads the live page.

| file | source URL | JSON-LD shape |
|---|---|---|
| zappos_ghost18.html | https://www.zappos.com/p/brooks-ghost-18-black-grey-white/product/10041249/color/4564 | Product -> Offer |
| academy_ghost18.html | https://www.academy.com/p/brooks-mens-ghost-18-running-shoes | ProductGroup -> hasVariant[] -> Offer |
| fleetfeet_ghost18.html | https://www.fleetfeet.com/products/mens-brooks-ghost-18 | Product -> AggregateOffer (lowPrice/highPrice) |
| brooks_ghost18_no_offer.html | https://www.brooksrunning.com/en_us/mens/shoes/road-running-shoes/ghost-18/110493.html | Product with NO offers (must yield ok=False) |
