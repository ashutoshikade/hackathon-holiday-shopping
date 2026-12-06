"""Cap-aware run orchestrator. Owner: A.

NEED -> WHERE (free get_merchant_verification on every retailer, prune) ->
DEAL (promo get_merchant_codes on top 1-2 finalists only, budget-guarded) ->
PRICE (B's JSON-LD module) -> VERDICT (deterministic) -> unverified panel.
Every failure is surfaced as a banner / unverified item; nothing is filled in.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from typing import Any, Protocol
from urllib.parse import urlparse

import yaml

from app import verdict as V
from app.budget import RunBudget
from app.mcp_client import McpHub, ToolResult
from app.models import (BannerEvent, DealEvent, Fact, MerchantEvent, NeedEvent, PriceEvent, Status,
                        UnverifiedEvent, UnverifiedItem, utc_now_iso)
from app.settings import REPO_ROOT

MAX_FINALISTS = 2
CONSULT_ARGS = {"category": "running-shoes",
                "question": "how many miles before running shoes should be replaced"}
HARD_ERRORS = {"developer_access_required", "invalid_token", "missing_api_key", "access_pending",
               "insufficient_scope"}
_VERDICT_RANK = {"VERIFIED_OK": 0, "UNTESTED": 1, "WITHHELD": 2, "CONFIDENT_NO": 3}


class Emits(Protocol):
    async def emit(self, name: str, payload: Any) -> None: ...


def domain_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def load_retailers(product_url: str | None) -> tuple[str | None, list[dict[str, str]]]:
    """(shoe_model, retailers). hero.yaml is B's; product_url alone gives one retailer."""
    shoe_model, retailers = None, []
    p = REPO_ROOT / "config" / "hero.yaml"
    if p.is_file():
        hero = yaml.safe_load(p.read_text()) or {}
        shoe_model = hero.get("shoe_model")
        retailers = [{"name": r.get("name") or domain_of(r["product_url"]),
                      "domain": r.get("domain") or domain_of(r["product_url"]),
                      "product_url": r["product_url"]} for r in hero.get("retailers", [])]
    if product_url:
        d = domain_of(product_url)
        if not any(r["domain"] == d for r in retailers):
            retailers = [{"name": d, "domain": d, "product_url": product_url}] + retailers
    return shoe_model, retailers


class Run:
    def __init__(self, em: Emits, hub: McpHub, params: dict[str, Any]):
        self.em, self.hub, self.p = em, hub, params
        self.live = params["mode"] == "live"
        self.budget = RunBudget(live=self.live)
        self.unverified: list[UnverifiedItem] = []
        self.banners: set[str] = set()
        self.today = datetime.now(timezone.utc).date()
        self.shoe_model: str | None = None
        self.prices: list[tuple[Fact, str]] = []

    async def banner(self, level: str, code: str, message: str) -> None:
        if code in self.banners:
            return
        self.banners.add(code)
        await self.em.emit("banner", BannerEvent(level=level, code=code, message=message))

    def flag(self, claim: str, why: str) -> None:
        self.unverified.append(UnverifiedItem(claim=claim, why=why))

    async def handle_error(self, res: ToolResult) -> None:
        code = res.error_code or ""
        if code == "rate_capped":
            self.budget.mark_capped()
            await self.banner("error", "rate_capped",
                              "SimplyCodes daily promo-lookup cap reached. No more deal lookups today; "
                              "no deals are claimed.")
        elif code == "rate_limited":
            await self.banner("warn", "rate_limited", "SimplyCodes is throttling requests; retried after the "
                                                      "requested wait and gave up.")
        elif code in HARD_ERRORS:
            await self.banner("error", "developer_access_required",
                              f"Axioms refused the call ({code}). Nothing from that tool is shown.")

    # ---- steps -------------------------------------------------------------

    async def step_need(self, shoe_model: str | None) -> tuple[V.NeedAssessment, V.Threshold, str | None]:
        # threshold from axioms_consult (free, truth server)
        consult = await self.hub.call("truth", "axioms_consult", CONSULT_ARGS)
        if not consult.ok:
            await self.handle_error(consult)
            self.flag("Shoe replacement mileage range", f"axioms_consult failed ({consult.error_code}); "
                                                        "using our labeled default 300-500 mi.")
        threshold = V.threshold_from_consult(consult.structured if consult.ok else None)

        source = self.p.get("need") or "manual"
        prof = None
        try:
            from app.need.need import get_need  # B's module
            need_coro = get_need(source, shoe=self.p.get("shoe"), miles=self.p.get("miles"))
            if source == "strava":  # athlete data: logged as a call, never sent anywhere but Strava
                prof = await self.hub.traced("strava", "athlete gear + 4-week activities", {"source": "strava"},
                                             need_coro, lambda r: (bool(r and r.ok), r.error if r and not r.ok else None))
            else:
                prof = await need_coro
            if prof is not None and not getattr(prof, "ok", False):
                if source == "strava":
                    await self.banner("warn", "strava_unavailable",
                                      f"Strava unavailable ({getattr(prof, 'error', None)}); using manual entry.")
                prof = None
        except ImportError:
            if source == "strava":
                await self.banner("warn", "strava_unavailable", "Strava module not ready; using manual entry.")

        if prof is None and source == "strava" and self.p.get("miles") is not None:
            source = "manual"
        if prof is not None:
            src = getattr(prof, "source", source)
            miles = getattr(prof, "miles", None)
            mpw = getattr(prof, "miles_per_week_4w", None)
            shoe_name = getattr(prof, "shoe_name", None) or self.p.get("shoe") or shoe_model or "your shoe"
            as_of = str(getattr(prof, "as_of", None) or utc_now_iso())
        else:
            src = "manual"
            miles = self.p.get("miles")
            mpw = None
            shoe_name = self.p.get("shoe") or shoe_model or "your shoe"
            as_of = utc_now_iso()

        status = Status.ATHLETE_DATA if src == "strava" else Status.SELF_REPORTED
        source_txt = "Strava (your account)" if src == "strava" else "typed by you"
        miles_fact = Fact(id="shoe_miles", label="Miles on shoe", value=miles, unit="mi",
                          status=status if miles is not None else Status.UNVERIFIED,
                          source=source_txt if miles is not None else "not provided", as_of=as_of)
        mpw_fact = (Fact(id="miles_per_week", label="Weekly miles (4-week avg)", value=round(mpw, 1), unit="mi/wk",
                         status=status, source=source_txt, as_of=as_of) if mpw else None)

        projected = None
        if miles is not None:
            try:
                from app.need.need import projected_date as proj
            except ImportError:
                proj = V.local_projected_date
            projected = proj(float(miles), mpw, threshold.low, self.today)
        th_src = "Axioms consult" if threshold.status == Status.GROUNDED else "default"
        proj_fact = None
        if miles is not None and float(miles) >= threshold.low:
            proj_fact = Fact(id="projected_date", label=f"Reached {threshold.low:.0f} mi", value="already past",
                             status=status, source=f"{source_txt} + {th_src} threshold", as_of=as_of,
                             note=f"{float(miles):.0f} mi is inside the {threshold.low:.0f}-{threshold.high:.0f} mi window.")
        elif projected:
            proj_fact = Fact(id="projected_date", label=f"Reaches {threshold.low:.0f} mi", value=projected.isoformat(),
                             status=status, source=f"{source_txt} + {th_src} threshold", as_of=as_of,
                             note="Linear projection at your 4-week average pace.")
        if miles is None:
            self.flag("Shoe mileage", "No Strava data and no miles entered.")

        await self.em.emit("need", NeedEvent(source=src, shoe_name=shoe_name, miles=miles_fact,
                                             miles_per_week=mpw_fact, threshold=threshold,
                                             projected_date=proj_fact))
        return V.assess_need(miles, threshold, projected, self.today, bool(mpw)), threshold, shoe_name

    async def verify_merchant(self, r: dict[str, str]) -> tuple[dict, ToolResult]:
        res = await self.hub.call("deals", "get_merchant_verification", {"merchant": r["domain"]})
        if res.error_code == "merchant_not_found" and r["name"] and r["name"] != r["domain"]:
            res2 = await self.hub.call("deals", "get_merchant_verification", {"merchant": r["name"]})
            if res2.ok:
                r = {**r, "lookup": r["name"]}
                return r, res2
            res = res2
        return {**r, "lookup": r["domain"]}, res

    async def step_where(self, retailers: list[dict[str, str]]) -> list[dict[str, Any]]:
        results = []
        for r in retailers:  # sequential: one merchant per lookup, gentle on bursts
            results.append(await self.verify_merchant(r))
        rows = []
        for r, res in results:
            s = res.structured or {}
            if not res.ok:
                await self.handle_error(res)
                if res.error_code == "merchant_not_found":
                    await self.banner("warn", "merchant_not_found",
                                      f"SimplyCodes has no record for {r['domain']}; dropped, not guessed.")
                reason = f"{res.error_code}: {(res.error_message or '')[:140]}"
                rows.append({**r, "ok": False, "dropped_reason": reason, "s": s})
                self.flag(f"Coupons at {r['name']}", f"No SimplyCodes verification record ({res.error_code}).")
                continue
            rows.append({**r, "ok": True, "s": s,
                         "name": (s.get("merchant") or {}).get("name") or r["name"]})

        def key(row: dict) -> tuple:
            s = row["s"]
            return (0 if row["ok"] else 1, _VERDICT_RANK.get(s.get("verdict"), 9),
                    -(s.get("working_count") or 0), s.get("freshness") == "stale",
                    -_ts(s.get("last_verified_at")))
        rows.sort(key=key)
        for i, row in enumerate(rows, 1):
            row["rank"] = i
            s = row["s"]
            notes, trust = [], None
            if row["ok"]:
                wc, tc = s.get("working_count"), s.get("tested_count")
                trust = Fact(id=f"trust:{row['domain']}", label="SimplyCodes verification",
                             value=f"{s.get('verdict')}: "
                                   + (f"{wc} working codes" if wc is not None else "no working codes on record")
                                   + (f" / {tc} checkout tests" if tc is not None else ""),
                             status=Status.VERIFIED, source="SimplyCodes via get_merchant_verification",
                             as_of=s.get("last_verified_at") or utc_now_iso(), note=s.get("capsule"))
                if s.get("freshness") == "stale":
                    notes.append("SimplyCodes marks this record stale: treat as dated.")
                if row.get("lookup") != row["domain"]:
                    notes.append(f"Matched by brand name \"{row['lookup']}\" after domain lookup failed.")
                row["coupon_worthy"] = s.get("verdict") == "VERIFIED_OK" and (wc or 0) > 0
                if not row["coupon_worthy"]:
                    notes.append("No working codes on record: skipped promo lookup (saves cap).")
            await self.em.emit("merchant", MerchantEvent(
                domain=row["domain"], name=row["name"], rank=i, trust=trust, notes=notes,
                dropped=not row["ok"], dropped_reason=row.get("dropped_reason")))
        return rows

    async def step_deals(self, rows: list[dict], shoe_model: str | None) -> V.DealPick | None:
        finalists = [r for r in rows if r.get("ok") and r.get("coupon_worthy")][:MAX_FINALISTS]
        best: V.DealPick | None = None
        for r in finalists:
            if not self.budget.can_spend():
                self.flag(f"Deals at {r['name']}", f"Not looked up: promo budget ({self.budget.denied_reason}).")
                if self.budget.denied_reason == "rate_capped":
                    await self.banner("error", "rate_capped", "SimplyCodes daily promo cap reached; no deals claimed.")
                continue
            res = await self.hub.call("deals", "get_merchant_codes", {"merchant": r["lookup"], "limit": 5})
            self.budget.spend("get_merchant_codes")  # RunBudget only persists in live mode
            await self.em.emit("budget", self.budget.event())
            if not res.ok:
                await self.handle_error(res)
                self.flag(f"Deals at {r['name']}", f"get_merchant_codes failed ({res.error_code}).")
                continue
            s = res.structured or {}
            offer, applic = V.pick_offer(s.get("offers") or [], shoe_model)
            self.shoe_model = shoe_model
            await self.emit_deal(r, s, offer, applic)
            pick = V.DealPick(r["domain"], offer, applic, s)
            if best is None or (best.applicability not in ("storewide", "names_shoe")
                                and applic in ("storewide", "names_shoe")):
                best = pick
            if best and best.applicability in ("storewide", "names_shoe"):
                break  # good enough: don't spend more cap
        return best

    async def emit_deal(self, r: dict, s: dict, offer: dict | None, applic: str | None) -> None:
        meta = s.get("meta") or {}
        if offer is None:
            await self.em.emit("deal", DealEvent(merchant_domain=r["domain"], rate=None,
                                                 proof_capsule={"capsule": s.get("capsule"), "meta": meta},
                                                 reveal_url=None, verified_on=meta.get("verified_at")))
            self.flag(f"A working code at {r['name']}", "SimplyCodes lists no offer with a recorded checkout success.")
            return
        rate_txt = V.offer_rate_text(offer)
        label = {"storewide": "storewide", "names_shoe": "names your shoe"}.get(applic, "specific items only")
        rate = Fact(id=f"rate:{r['domain']}", label=offer.get("title") or "Verified offer",
                    value=rate_txt or (offer.get("title") or "verified offer"),
                    status=Status.VERIFIED if applic in ("storewide", "names_shoe") else Status.UNVERIFIED,
                    source="SimplyCodes via get_merchant_codes",
                    as_of=offer.get("last_verified_at") or meta.get("verified_at") or utc_now_iso(),
                    note=f"Applies to: {label}. Success rate {offer.get('success_rate')} over "
                         f"{offer.get('attempts')} attempts. {freshness_note(meta)}")
        await self.em.emit("deal", DealEvent(
            merchant_domain=r["domain"], rate=rate,
            proof_capsule={"capsule": s.get("capsule"), "meta": meta, "offer": offer},
            reveal_url=offer.get("reveal_url"),
            verified_on=offer.get("last_verified_at") or meta.get("verified_at")))
        if applic == "specific":
            self.flag(f"\"{offer.get('title')}\" applies to your shoe",
                      "SimplyCodes verified the code, but it is not storewide and doesn't name your shoe.")
        for o in (s.get("offers") or []):
            if o is offer or not V.offer_rate_text(o):
                continue
            if o.get("verified") is not True:
                self.flag(f"\"{o.get('title')}\" at {r['name']}",
                          f"SimplyCodes status {o.get('status')}, no recorded checkout success.")
            elif V.offer_applicability(o, self.shoe_model) == "specific":
                self.flag(f"{V.offer_rate_text(o)} at {r['name']} applies to your shoe",
                          f"SimplyCodes verified \"{o.get('title')}\", but it is limited to that item.")

    async def step_price(self, rows: list[dict], focus_domain: str | None) -> Fact | None:
        targets = [r for r in rows if r.get("ok")] or rows
        focus = None
        try:
            from app.price.jsonld import get_live_price  # B's module
        except ImportError:
            get_live_price = None
        for r in targets:
            pp = None
            if get_live_price is not None:
                ok_fn = lambda x: (bool(x and x.ok and x.price is not None),
                                   ((x.error or "no_price") if x else "exception") if not (x and x.ok and x.price is not None) else None)
                for attempt in range(2):  # one retry: store pages flake occasionally
                    pp = await self.hub.traced("page", "store page JSON-LD price" + (" (retry)" if attempt else ""),
                                               {"url": r["product_url"]}, get_live_price(r["product_url"]), ok_fn)
                    if ok_fn(pp)[0]:
                        break
                    await asyncio.sleep(0.5)
            if pp is None or not getattr(pp, "ok", False) or getattr(pp, "price", None) is None:
                why = getattr(pp, "error", None) if pp else ("price module not ready" if get_live_price is None else "error")
                await self.em.emit("price", PriceEvent(merchant_domain=r["domain"], product_url=r["product_url"]))
                await self.banner("warn", "price_unavailable", "Live store price unavailable for at least one "
                                                               "retailer; no price is shown for it.")
                self.flag(f"Price at {r['name']}", f"Store-page price not read ({why}).")
                continue
            fact = Fact(id=f"price:{r['domain']}", label=f"Price at {r['name']}", value=pp.price,
                        unit=pp.currency, status=Status.PAGE_DATA, source=f"{r['domain']} product page (JSON-LD)",
                        as_of=str(pp.as_of), note=getattr(pp, "note", None))
            await self.em.emit("price", PriceEvent(merchant_domain=r["domain"], product_url=r["product_url"],
                                                   price=fact, currency=pp.currency, availability=pp.availability))
            self.prices.append((fact, r["name"]))
            if r["domain"] == focus_domain:
                focus = fact
        return focus


def freshness_note(meta: dict[str, Any]) -> str:
    """SimplyCodes' own statement of how long this read stays defensible. Never a default."""
    fr, ttl = meta.get("freshness"), meta.get("ttl_seconds")
    if fr == "stale":
        return "SimplyCodes marks this read stale: treat it as dated."
    if fr == "measured" and isinstance(ttl, (int, float)):
        return f"SimplyCodes says this read stays defensible for about {ttl / 3600:.0f} h."
    return "SimplyCodes has no measured freshness for this read (no shelf life claimed)."


def _ts(s: str | None) -> float:
    if not s:
        return 0.0
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


async def run(em: Emits, hub: McpHub, params: dict[str, Any]) -> None:
    r = Run(em, hub, params)
    await em.emit("budget", r.budget.event())
    shoe_model, retailers = load_retailers(params.get("product_url"))
    need, threshold, shoe_name = await r.step_need(shoe_model)
    if (params.get("need") == "strava") and "strava_unavailable" not in r.banners:
        try:
            from app.fit import build_fit
            fit = await hub.traced("strava", "Fit Lab: your shoes + 12-mo runs", {"source": "strava"},
                                   build_fit(hub, None), lambda x: (x is not None, None if x else "no_data"))
            if fit:
                await em.emit("fit", fit)
                top = next((x for x in fit["shoes"] if x["runs"]), None)
                msg = "Fit Lab (your own runs, shown only to you): "
                if top:
                    msg += f"{top['name']}: {top['runs']} runs, {top['miles']} mi, {top['pace']}, cadence {top['cadence_spm']} spm. "
                if fit["guidance"]:
                    msg += f"Axioms ({fit['guidance'][0]['tier']}): {fit['guidance'][0]['text'][:110]} "
                msg += fit["comparison"]["text"]
                await r.banner("info", "fit_lab", msg)
        except Exception as e:  # Fit Lab must never break the buy/wait run
            r.flag("Fit Lab", f"Could not analyse your runs ({type(e).__name__}).")
    if not retailers:
        r.flag("Where to buy", "No product URL given and config/hero.yaml is missing.")
        rows: list[dict] = []
    else:
        rows = await r.step_where(retailers)
    deal = await r.step_deals(rows, shoe_model or shoe_name) if rows else None
    focus_domain = deal.merchant_domain if deal else (rows[0]["domain"] if rows else None)
    price = await r.step_price(rows, focus_domain) if rows else None
    names = {row["domain"]: row["name"] for row in rows}
    merchants_ok = [row["domain"] for row in rows if row.get("ok")]
    v = V.decide(need, merchants_ok, deal, price, names)
    if v.verdict == "WAIT" and need.level == "high" and r.prices:
        low, where = min(r.prices, key=lambda t: t[0].value)
        v.reasons.append(f"Your shoes are due, but no verified code applies today. Lowest live page price: "
                         f"${low.value:.2f} at {where} (store page, read {low.as_of[11:16]} UTC); no saving claimed.")
    await em.emit("verdict", v)
    await em.emit("budget", r.budget.event())
    await em.emit("unverified", UnverifiedEvent(items=r.unverified))
