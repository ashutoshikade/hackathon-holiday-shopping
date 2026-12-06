"""Tests for app/price/jsonld.py. Fixtures are SAVED pages (see tests/fixtures/html/README.md)
plus small inline synthetic snippets. No network."""
from pathlib import Path

import httpx

from app.price.jsonld import get_live_price, merchant_domain, parse_price_html

FIX = Path(__file__).parent / "fixtures" / "html"


def _page(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8", errors="replace")


def _ld(obj: str) -> str:
    return f'<html><head><script type="application/ld+json">{obj}</script></head></html>'


# ---- saved real pages -------------------------------------------------------

def test_zappos_single_offer():
    p = parse_price_html(_page("zappos_ghost18.html"), "https://www.zappos.com/p/x/product/10041249")
    assert p.ok and p.price == 149.95 and p.currency == "USD"
    assert p.availability == "InStock" and p.merchant_domain == "zappos.com"


def test_academy_product_group_variants():
    p = parse_price_html(_page("academy_ghost18.html"), "https://www.academy.com/p/brooks-mens-ghost-18-running-shoes")
    assert p.ok and p.price == 149.99 and p.currency == "USD" and p.availability == "InStock"


def test_fleetfeet_aggregate_offer_reports_low_and_says_so():
    p = parse_price_html(_page("fleetfeet_ghost18.html"), "https://www.fleetfeet.com/products/mens-brooks-ghost-18")
    assert p.ok and p.price == 150.0 and p.currency == "USD"
    assert "150.00-160.00" in (p.note or "")


def test_brooks_product_without_offer_is_not_ok():
    p = parse_price_html(_page("brooks_ghost18_no_offer.html"), "https://www.brooksrunning.com/x.html")
    assert not p.ok and p.price is None and p.error.startswith("no_offer_price")


# ---- synthetic shapes -------------------------------------------------------

def test_graph_wrapper():
    html = _ld('{"@context":"https://schema.org","@graph":[{"@type":"WebPage"},'
               '{"@type":"Product","name":"X","offers":{"@type":"Offer","price":"129.95",'
               '"priceCurrency":"usd","availability":"https://schema.org/InStock"}}]}')
    p = parse_price_html(html, "https://shop.example.com/p/1")
    assert p.ok and p.price == 129.95 and p.currency == "USD" and p.merchant_domain == "shop.example.com"


def test_offer_list_prefers_in_stock_lowest():
    html = _ld('{"@type":"Product","offers":['
               '{"@type":"Offer","price":"99.00","priceCurrency":"USD","availability":"https://schema.org/OutOfStock"},'
               '{"@type":"Offer","price":"139.00","priceCurrency":"USD","availability":"https://schema.org/InStock"},'
               '{"@type":"Offer","price":"149.00","priceCurrency":"USD","availability":"https://schema.org/InStock"}]}')
    p = parse_price_html(html, "https://example.com/p")
    assert p.ok and p.price == 139.0 and "139.00-149.00" in p.note


def test_price_specification_and_thousands():
    html = _ld('{"@type":["Product"],"offers":{"@type":"Offer","priceSpecification":'
               '{"price":"$1,299.50","priceCurrency":"USD"}}}')
    p = parse_price_html(html, "https://example.com/p")
    assert p.ok and p.price == 1299.5 and "not mark" in p.note


def test_missing_or_bad_price_is_never_guessed():
    for body in (
        "<html><body><span class='price'>$149.95</span></body></html>",       # visible text only
        _ld('{"@type":"Product","name":"X"}'),                                # no offers
        _ld('{"@type":"Product","offers":{"@type":"Offer","price":""}}'),     # empty price
        _ld('{"@type":"Product","offers":{"@type":"Offer","price":"0"}}'),    # zero
        _ld('{"@type":"Organization","name":"Shop"}'),                        # no product
        _ld("{not json"),                                                     # broken JSON
        "",
    ):
        p = parse_price_html(body, "https://example.com/p")
        assert not p.ok and p.price is None and p.error


def test_merchant_domain():
    assert merchant_domain("https://www.fleetfeet.com/products/x") == "fleetfeet.com"
    assert merchant_domain("https://shop.example.co.uk/x") == "shop.example.co.uk"


# ---- fetch path (mock transport) -------------------------------------------

async def test_get_live_price_ok_and_blocked():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "blocked.example.com":
            return httpx.Response(403, text="denied")
        assert "Mozilla" in req.headers["user-agent"]
        return httpx.Response(200, text=_page("zappos_ghost18.html"))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        ok = await get_live_price("https://www.zappos.com/p/x", client=c)
        blocked = await get_live_price("https://blocked.example.com/p", client=c)
    assert ok.ok and ok.price == 149.95 and ok.as_of.endswith("Z")
    assert not blocked.ok and blocked.price is None and blocked.error.startswith("http_403")


async def test_get_live_price_timeout_and_bad_url():
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=req)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        t = await get_live_price("https://slow.example.com/p", client=c)
    assert not t.ok and t.error.startswith("timeout")
    bad = await get_live_price("not a url")
    assert not bad.ok and bad.error.startswith("bad_url")
