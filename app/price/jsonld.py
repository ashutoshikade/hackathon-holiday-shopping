"""Live store-page price from JSON-LD (schema.org Product / Offer). Owner: B.

Contract v1: async get_live_price(product_url) -> PagePrice.

Honesty rules:
- The price is read from the page's own JSON-LD, nothing else. No regex over visible
  text, no JS rendering, no guessing.
- If no usable price is found, ok=False with a reason. The caller shows "not verified".
- When a page lists several offers (sizes/colors) we report the LOWEST in-stock one and
  say so in `note`, so the shopper knows it may not be their variant.
"""
from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field

from app.models import utc_now_iso

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
TIMEOUT_S = 10.0

_LD_RE = re.compile(
    r"<script\b[^>]*\btype\s*=\s*[\"']?application/ld\+json[\"']?[^>]*>(.*?)</script\s*>",
    re.S | re.I,
)
_PRODUCT_TYPES = {"product", "productgroup", "individualproduct", "productmodel"}
_IN_STOCK = {"instock", "instoreonly", "onlineonly", "limitedavailability", "preorder", "backorder", "presale"}


class PagePrice(BaseModel):
    merchant_domain: str
    product_url: str
    price: float | None = None
    currency: str | None = None
    availability: str | None = None
    as_of: str = Field(default_factory=utc_now_iso)
    ok: bool = False
    error: str | None = None
    note: str | None = None  # e.g. "lowest of 14 in-stock offers (149.99-159.99)"


def merchant_domain(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


# ---- JSON-LD walking --------------------------------------------------------

def _types(node: dict) -> set[str]:
    t = node.get("@type")
    if isinstance(t, str):
        t = [t]
    if not isinstance(t, list):
        return set()
    return {str(x).rsplit("/", 1)[-1].rsplit(":", 1)[-1].lower() for x in t}


def _as_list(v: Any) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _load_blocks(html: str) -> list[Any]:
    out = []
    for m in _LD_RE.finditer(html):
        raw = m.group(1).strip()
        raw = re.sub(r"^\s*<!--|-->\s*$", "", raw).strip()
        raw = re.sub(r"^\s*//\s*<!\[CDATA\[|//\s*\]\]>\s*$|^\s*<!\[CDATA\[|\]\]>\s*$", "", raw).strip()
        if not raw:
            continue
        try:
            out.append(json.loads(raw))
        except ValueError:
            try:  # some sites leave raw newlines/tabs inside strings
                out.append(json.loads(raw, strict=False))
            except ValueError:
                continue
    return out


def _find_products(node: Any, depth: int = 0) -> list[dict]:
    """Top-level product nodes, in document order (not descending into a product)."""
    if depth > 6:
        return []
    if isinstance(node, list):
        return [p for x in node for p in _find_products(x, depth + 1)]
    if not isinstance(node, dict):
        return []
    if _types(node) & _PRODUCT_TYPES:
        return [node]
    found: list[dict] = []
    for key in ("@graph", "mainEntity", "mainEntityOfPage"):
        if key in node:
            found += _find_products(node[key], depth + 1)
    return found


def _to_float(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        f = float(v)
    elif isinstance(v, str):
        s = re.sub(r"[^\d.,]", "", v)
        if not s:
            return None
        if "," in s and "." in s:
            s = s.replace(",", "")
        elif "," in s:  # "1,299" (thousands) vs "149,95" (decimal comma)
            head, _, tail = s.rpartition(",")
            s = head.replace(",", "") + "." + tail if len(tail) == 2 else s.replace(",", "")
        try:
            f = float(s)
        except ValueError:
            return None
    else:
        return None
    return f if f > 0 and f == f and f != float("inf") else None


def _availability(v: Any) -> str | None:
    if isinstance(v, dict):
        v = v.get("@id") or v.get("name")
    if not isinstance(v, str) or not v.strip():
        return None
    return v.strip().rstrip("/").rsplit("/", 1)[-1]


def _offer_rows(offer: Any, depth: int = 0) -> list[dict]:
    """Flatten Offer / AggregateOffer / lists into rows {price, currency, availability, high}."""
    if depth > 4:
        return []
    if isinstance(offer, list):
        return [r for o in offer for r in _offer_rows(o, depth + 1)]
    if not isinstance(offer, dict):
        return []
    rows: list[dict] = []
    currency = offer.get("priceCurrency")
    avail = _availability(offer.get("availability"))
    if "aggregateoffer" in _types(offer):
        nested = _offer_rows(offer.get("offers"), depth + 1)
        for r in nested:
            r["currency"] = r["currency"] or currency
        low = _to_float(offer.get("lowPrice"))
        if low is None:
            low = _to_float(offer.get("price"))
        if low is not None:
            rows.append({"price": low, "currency": currency, "availability": avail,
                         "high": _to_float(offer.get("highPrice")), "aggregate": True})
        elif nested:
            rows += nested
        return rows
    price = _to_float(offer.get("price"))
    if price is None:
        for spec in _as_list(offer.get("priceSpecification")):
            if isinstance(spec, dict):
                price = _to_float(spec.get("price"))
                currency = currency or spec.get("priceCurrency")
                if price is not None:
                    break
    if price is not None:
        rows.append({"price": price, "currency": currency, "availability": avail, "high": None,
                     "aggregate": False})
    rows += _offer_rows(offer.get("offers"), depth + 1)  # Offer wrapping offers (rare)
    return rows


def _product_rows(product: dict, depth: int = 0) -> list[dict]:
    rows = _offer_rows(product.get("offers"))
    if depth < 3:
        for variant in _as_list(product.get("hasVariant")) + _as_list(product.get("model")):
            if isinstance(variant, dict):
                rows += _product_rows(variant, depth + 1)
    return rows


def _money(x: float) -> str:
    return f"{x:.2f}"


def parse_price_html(html: str, product_url: str) -> PagePrice:
    """Pure: HTML text -> PagePrice. Never raises, never invents a price."""
    out = PagePrice(merchant_domain=merchant_domain(product_url), product_url=product_url)
    blocks = _load_blocks(html or "")
    if not blocks:
        out.error = "no_jsonld: page has no parseable JSON-LD"
        return out
    products = [p for b in blocks for p in _find_products(b)]
    if not products:
        out.error = "no_product: JSON-LD has no Product node"
        return out
    rows: list[dict] = []
    for product in products:  # first product node that actually carries a price
        rows = _product_rows(product)
        if rows:
            break
    if not rows:
        out.error = "no_offer_price: Product JSON-LD has no offer price"
        return out

    in_stock = [r for r in rows if (r["availability"] or "").lower() in _IN_STOCK]
    pool = in_stock or rows
    best = min(pool, key=lambda r: r["price"])
    prices = sorted({r["price"] for r in pool})
    high = max([prices[-1]] + [r["high"] for r in pool if r.get("high")])

    out.price = round(best["price"], 2)
    out.currency = (best["currency"] or next((r["currency"] for r in rows if r["currency"]), None))
    if isinstance(out.currency, str):
        out.currency = out.currency.strip().upper() or None
    else:
        out.currency = None
    out.availability = best["availability"]
    out.ok = True

    notes = []
    if best.get("aggregate") or len(pool) > 1 or high > best["price"]:
        if high > best["price"]:
            notes.append(f"lowest listed price; page lists {_money(best['price'])}-{_money(high)} "
                         "across sizes/colors, your variant may cost more")
        elif len(pool) > 1:
            notes.append(f"same price across {len(pool)} listed variants")
    if not in_stock:
        notes.append("page does not mark this offer as in stock")
    out.note = "; ".join(notes) or None
    return out


async def get_live_price(product_url: str, *, client: httpx.AsyncClient | None = None) -> PagePrice:
    """Fetch the product page and read its JSON-LD price. Never raises."""
    domain = merchant_domain(product_url or "")
    if not domain or urlparse(product_url).scheme not in ("http", "https"):
        return PagePrice(merchant_domain=domain, product_url=product_url or "",
                         error="bad_url: not an http(s) product URL")
    owns = client is None
    client = client or httpx.AsyncClient(headers=HEADERS, timeout=TIMEOUT_S, follow_redirects=True)
    try:
        resp = await client.get(product_url, headers=HEADERS)
    except httpx.TimeoutException:
        return PagePrice(merchant_domain=domain, product_url=product_url,
                         error=f"timeout: store page did not answer in {TIMEOUT_S:.0f}s")
    except httpx.HTTPError as e:
        return PagePrice(merchant_domain=domain, product_url=product_url,
                         error=f"fetch_failed: {type(e).__name__}")
    finally:
        if owns:
            await client.aclose()
    if resp.status_code != 200:
        why = "store blocked a non-browser client" if resp.status_code in (401, 403, 406, 429) else "page not served"
        return PagePrice(merchant_domain=domain, product_url=product_url,
                         error=f"http_{resp.status_code}: {why}")
    return parse_price_html(resp.text, product_url)
