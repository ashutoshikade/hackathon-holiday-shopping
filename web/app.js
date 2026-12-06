/* MileCheck UI. Owner: B. Consumes the CONTRACT v1 event stream (docs/contract.md).
 *
 * Rules this file follows:
 *  - Nothing is rendered that is not in the stream. Missing value => "not verified".
 *  - Every number is drawn by fact(), which always attaches a status chip (icon + text,
 *    never colour alone) plus its source and as_of.
 *  - Stream text is inserted with textContent only (never innerHTML).
 */
"use strict";

// ---------- tiny DOM helpers ----------
const $ = (id) => document.getElementById(id);
function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined && text !== null) n.textContent = String(text);
  return n;
}
function add(parent, ...kids) { kids.forEach((k) => k && parent.appendChild(k)); return parent; }
function clear(n) { while (n.firstChild) n.removeChild(n.firstChild); return n; }
function skeleton(lines) {
  const w = el("div", "space-y-2");
  w.setAttribute("aria-label", "loading");
  (lines || ["70%", "45%"]).forEach((width) => { const s = el("div", "skel h-6"); s.style.width = width; w.appendChild(s); });
  return w;
}
function idle(text) { return el("p", "text-slate-500", text); }
const NOT_VERIFIED = "not verified";

// ---------- formatting ----------
function fmtTime(iso) {
  const d = new Date(iso);
  if (!iso || isNaN(d)) return iso || "unknown time";
  return d.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short" });
}
function fmtDate(iso) {
  if (!iso) return null;
  const d = new Date(/^\d{4}-\d{2}-\d{2}$/.test(iso) ? iso + "T12:00:00" : iso);
  if (isNaN(d)) return String(iso);
  return d.toLocaleDateString([], { weekday: "short", month: "short", day: "numeric", year: "numeric" });
}
function clock(iso) {
  const d = new Date(iso);
  return isNaN(d) ? "--:--:--" : d.toLocaleTimeString([], { hour12: false });
}
function fmtNumber(v) {
  if (typeof v !== "number") return String(v);
  return Number.isInteger(v) ? v.toLocaleString() : v.toLocaleString(undefined, { maximumFractionDigits: 2 });
}
function fmtMoney(v, currency) {
  if (typeof v !== "number") return String(v);
  try { return v.toLocaleString(undefined, { style: "currency", currency: currency || "USD" }); }
  catch (e) { return v.toFixed(2) + " " + (currency || ""); }
}
function factText(f) {
  if (!f || f.value === null || f.value === undefined || f.value === "") return null;
  const u = f.unit || "";
  if (typeof f.value === "number" && /^[A-Z]{3}$/.test(u)) return fmtMoney(f.value, u);
  if (f.id === "projected_date") return fmtDate(f.value);
  return fmtNumber(f.value) + (u ? " " + u : "");
}

// ---------- status chips (icon + text, never colour alone) ----------
const STATUS = {
  VERIFIED:      { icon: "✔", text: "VERIFIED",      cls: "bg-green-100 text-green-900 border-green-700",   help: "Confirmed by an Axioms / SimplyCodes tool call in this run." },
  GROUNDED:      { icon: "§", text: "GROUNDED",      cls: "bg-blue-100 text-blue-900 border-blue-700",      help: "Sourced from the Axioms truth server (ground / consult)." },
  ATHLETE_DATA:  { icon: "➤", text: "ATHLETE DATA",  cls: "bg-orange-100 text-orange-900 border-orange-700", help: "Your own Strava account. Shown only to you." },
  SELF_REPORTED: { icon: "✎", text: "SELF-REPORTED", cls: "bg-purple-100 text-purple-900 border-purple-700", help: "Typed by you. We did not check it." },
  PAGE_DATA:     { icon: "▤", text: "PAGE DATA",     cls: "bg-teal-100 text-teal-900 border-teal-700",      help: "Read from the store's own product page (JSON-LD)." },
  HEURISTIC:     { icon: "≈", text: "HEURISTIC",     cls: "bg-amber-100 text-amber-900 border-amber-700",   help: "Our own default constant, not a verified fact." },
  UNVERIFIED:    { icon: "?", text: "UNVERIFIED",    cls: "bg-slate-200 text-slate-900 border-slate-700 border-dashed", help: "We could not verify this." },
};
function chip(status, tip) {
  const s = STATUS[status] || STATUS.UNVERIFIED;
  const c = el("span", "chip " + s.cls);
  add(c, el("span", null, s.icon), el("span", null, STATUS[status] ? s.text : String(status || "UNVERIFIED")));
  c.title = s.help + (tip ? "\n" + tip : "");
  return c;
}
/* One fact: big value + chip + (source, as_of, note). opts.size: tailwind text size class. */
function fact(f, opts) {
  opts = opts || {};
  const wrap = el("div", "min-w-0");
  if (opts.label !== false) add(wrap, el("div", "text-sm font-bold text-slate-600 uppercase tracking-wide", opts.label || (f && f.label) || ""));
  const text = factText(f);
  const row = el("div", "flex flex-wrap items-center gap-x-3 gap-y-1");
  if (text === null) {
    add(row, el("span", (opts.size || "text-2xl") + " font-black text-slate-500", NOT_VERIFIED), chip("UNVERIFIED"));
    add(wrap, row);
    return wrap;
  }
  const prov = (f.source || "source not stated") + " · as of " + fmtTime(f.as_of);
  add(row, el("span", (opts.size || "text-2xl") + " font-black", text), chip(f.status, prov));
  add(wrap, row);
  const d = el("details", "text-sm text-slate-600");
  add(d, el("summary", "cursor-pointer select-none", prov));
  if (f.note) add(d, el("div", "mt-1 text-slate-700", f.note));
  if (!f.note) { d.classList.add("pointer-events-none"); d.firstChild.classList.add("list-none"); }
  if (opts.openNote && f.note) d.open = true;
  add(wrap, d);
  return wrap;
}

// ---------- run state ----------
let es = null;
let state = null;
function freshState() {
  return { mode: null, finished: false, started: false, calls: new Map(), merchants: new Map(), deals: new Map(),
           prices: new Map(), got: {}, banners: new Set(), need: null };
}

const MODE = {
  LIVE:   { icon: "●", text: "LIVE",   cls: "border-green-700 bg-green-100 text-green-900", tip: "Real MCP calls and store pages, right now." },
  REPLAY: { icon: "↻", text: "REPLAY", cls: "border-blue-700 bg-blue-100 text-blue-900",   tip: "Recorded real responses (cassettes). No promo cap spent." },
  MOCK:   { icon: "⚠", text: "MOCK · SYNTHETIC DATA", cls: "border-fuchsia-700 bg-fuchsia-100 text-fuchsia-900", tip: "Made-up data for UI development. Not evidence of anything." },
  IDLE:   { icon: "○", text: "IDLE",   cls: "border-slate-400 bg-white text-slate-600", tip: "No run yet." },
  WAIT:   { icon: "…", text: "CONNECTING", cls: "border-slate-400 bg-white text-slate-600", tip: "Waiting for the server." },
};
function setMode(key) {
  const m = MODE[key] || MODE.IDLE;
  const b = $("modeBadge");
  b.className = "px-5 py-2 rounded-lg border-4 text-2xl font-black tracking-wide whitespace-nowrap " + m.cls;
  b.textContent = m.icon + " " + m.text;
  b.title = m.tip;
  document.body.classList.toggle("ring-8", key === "MOCK");
  document.body.classList.toggle("ring-inset", key === "MOCK");
  document.body.classList.toggle("ring-fuchsia-600", key === "MOCK");
}

// ---------- banners ----------
const BANNER_TITLES = {
  rate_capped: "Promo lookup cap reached",
  rate_limited: "Rate limited",
  developer_access_required: "Developer access required",
  merchant_not_found: "Store not found in SimplyCodes",
  strava_unavailable: "Strava unavailable",
  price_unavailable: "Live price unavailable",
  internal_error: "Something failed on our side",
  connection_lost: "Connection lost",
};
const BANNER_LEVEL = {
  info:  { icon: "ℹ", cls: "bg-blue-50 border-blue-700 text-blue-950" },
  warn:  { icon: "▲", cls: "bg-amber-50 border-amber-600 text-amber-950" },
  error: { icon: "✖", cls: "bg-red-50 border-red-700 text-red-950" },
};
function showBanner(b) {
  const key = b.code + "|" + b.message;
  if (state && state.banners.has(key)) return;
  if (state) state.banners.add(key);
  const lv = BANNER_LEVEL[b.level] || BANNER_LEVEL.warn;
  const box = el("div", "pop rounded-xl border-l-8 border-2 px-4 py-3 flex gap-3 items-start " + lv.cls);
  box.setAttribute("role", b.level === "error" ? "alert" : "status");
  add(box, el("span", "text-2xl font-black leading-7", lv.icon));
  const body = el("div", "min-w-0");
  const title = BANNER_TITLES[b.code] || String(b.code || "notice").replace(/_/g, " ");
  add(body, el("div", "font-black text-xl", title));
  add(body, el("div", null, b.message || ""));
  add(box, body, el("span", "ml-auto mono text-xs opacity-70 whitespace-nowrap", b.code || ""));
  $("banners").appendChild(box);
  if (b.code === "strava_unavailable") revealManual("Strava is unavailable. Type your shoe and miles to continue (shown as SELF-REPORTED).");
}
function revealManual(msg) {
  document.querySelector('input[name=need][value=manual]').checked = true;
  syncNeedFields();
  if (msg) { const e = $("formError"); e.textContent = msg; e.classList.remove("hidden"); }
}

// ---------- 1. need ----------
function renderNeed(n) {
  const box = clear($("need"));
  const top = el("div", "flex flex-wrap items-baseline gap-x-3");
  add(top, el("span", "text-3xl font-black", n.shoe_name || "your shoe"));
  add(top, el("span", "text-slate-600", n.source === "strava" ? "from your Strava gear" : "typed by you"));
  if (n.source === "strava") add(top, el("span", "ml-auto font-bold text-[#FC5200]", "Powered by Strava"));
  add(box, top);

  const grid = el("div", "mt-3 grid grid-cols-1 md:grid-cols-3 gap-4");
  add(grid, fact(n.miles, { label: "Miles on this shoe", size: "text-4xl" }));
  add(grid, n.miles_per_week ? fact(n.miles_per_week, { label: "Weekly miles (4-week avg)" })
                             : fact(null, { label: "Weekly miles (4-week avg)" }));
  const th = n.threshold;
  if (n.projected_date) {
    add(grid, fact(n.projected_date, { label: th ? "Reaches " + fmtNumber(th.low) + " mi on" : "Projected retirement", openNote: true }));
  } else {
    const w = fact(null, { label: "Projected retirement date" });
    add(w, el("div", "text-sm text-slate-600", "No weekly mileage in this run, so no date is projected."));
    add(grid, w);
  }
  add(box, grid);

  // progress bar toward the replacement range
  const miles = n.miles && typeof n.miles.value === "number" ? n.miles.value : null;
  if (th && typeof th.low === "number" && typeof th.high === "number") {
    const max = Math.max(th.high * 1.15, (miles || 0) * 1.05, 1);
    const pct = (v) => Math.max(0, Math.min(100, (v / max) * 100));
    const barWrap = el("div", "mt-5");
    const bar = el("div", "relative h-9 rounded-lg bg-slate-200 border-2 border-slate-500 overflow-hidden");
    bar.setAttribute("role", "img");
    const zone = el("div", "absolute inset-y-0 bg-amber-300");
    zone.style.left = pct(th.low) + "%"; zone.style.width = (pct(th.high) - pct(th.low)) + "%";
    zone.style.backgroundImage = "repeating-linear-gradient(45deg, rgba(0,0,0,.18) 0 6px, transparent 6px 12px)";
    const over = el("div", "absolute inset-y-0 right-0 bg-red-300");
    over.style.left = pct(th.high) + "%";
    add(bar, zone, over);
    if (miles !== null) {
      const fill = el("div", "absolute inset-y-0 left-0 bg-slate-800/80");
      fill.style.width = pct(miles) + "%";
      const tick = el("div", "absolute inset-y-0 w-1.5 bg-black");
      tick.style.left = "calc(" + pct(miles) + "% - 3px)";
      add(bar, fill, tick);
      bar.setAttribute("aria-label", fmtNumber(miles) + " miles; replacement range " + th.low + " to " + th.high + " miles");
    } else {
      bar.setAttribute("aria-label", "miles not verified; replacement range " + th.low + " to " + th.high + " miles");
    }
    add(barWrap, bar);
    const scale = el("div", "relative h-6 text-sm font-bold text-slate-700 mono");
    [["0", 0], [fmtNumber(th.low), th.low], [fmtNumber(th.high), th.high]].forEach(([t, v]) => {
      const s = el("span", "absolute", t); s.style.left = pct(v) + "%";
      if (v) s.style.transform = "translateX(-50%)";
      scale.appendChild(s);
    });
    add(barWrap, scale);
    const legend = el("div", "mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-slate-700");
    add(legend, el("span", null, "▨ Replacement range " + fmtNumber(th.low) + " to " + fmtNumber(th.high) + " mi"));
    add(legend, chip(th.status, th.status === "GROUNDED" ? "Axioms truth server via axioms_consult" : "Our default constant"));
    if (miles !== null) {
      const where = miles >= th.high ? "past the range" : miles >= th.low ? "inside the range"
        : fmtNumber(Math.round(th.low - miles)) + " mi before the range starts";
      add(legend, el("span", "font-bold", "You are " + where + "."));
    }
    add(barWrap, legend);
    if (th.consult_text) {
      const d = el("details", "mt-1 text-sm text-slate-600");
      add(d, el("summary", "cursor-pointer", "What the Axioms consult said"), el("div", "mt-1 whitespace-pre-wrap", th.consult_text));
      add(barWrap, d);
    }
    add(box, barWrap);
  }
}

// ---------- 2. merchants ----------
function renderMerchants() {
  const box = clear($("merchants"));
  const rows = [...state.merchants.values()].sort((a, b) => (a.rank || 99) - (b.rank || 99));
  rows.forEach((m) => {
    const row = el("div", "pop rounded-lg border-2 px-4 py-3 " + (m.dropped ? "border-slate-300 bg-slate-50" : "border-slate-400"));
    const head = el("div", "flex flex-wrap items-center gap-x-3 gap-y-1");
    add(head, el("span", "w-9 h-9 shrink-0 rounded-full bg-slate-800 text-white font-black flex items-center justify-center", m.dropped ? "✕" : m.rank));
    add(head, el("span", "text-2xl font-black " + (m.dropped ? "line-through text-slate-500" : ""), m.name || m.domain));
    add(head, el("span", "mono text-sm text-slate-600", m.domain));
    if (m.dropped) add(head, el("span", "chip bg-slate-200 text-slate-900 border-slate-700", "✕ DROPPED"));
    add(row, head);
    if (m.trust) {
      const t = fact(m.trust, { label: false, size: "text-lg" });
      t.classList.add("mt-1", "pl-12");
      add(row, t);
    } else {
      const t = el("div", "mt-1 pl-12 flex items-center gap-3");
      add(t, el("span", "text-lg font-bold text-slate-500", "Store trust: " + NOT_VERIFIED), chip("UNVERIFIED"));
      add(row, t);
    }
    if (m.dropped && m.dropped_reason) add(row, el("div", "pl-12 font-bold text-slate-700", "Why dropped: " + m.dropped_reason));
    (m.notes || []).forEach((note) => add(row, el("div", "pl-12 text-slate-700", "• " + note)));
    box.appendChild(row);
  });
}

// ---------- 3. deals ----------
function kv(label, value) {
  if (value === null || value === undefined || value === "") return null;
  const r = el("div", "flex gap-2");
  add(r, el("dt", "w-44 shrink-0 text-slate-600", label), el("dd", "font-bold min-w-0 break-words", value));
  return r;
}
function renderCapsule(pc) {
  const wrap = el("div", "mt-3 rounded-lg bg-slate-50 border-2 border-slate-300 p-3");
  add(wrap, el("div", "text-sm font-black uppercase tracking-wide text-slate-600", "Proof capsule (from SimplyCodes, unmodified)"));
  if (!pc) { add(wrap, el("div", "text-slate-500", "No proof capsule in this run.")); return wrap; }
  if (typeof pc.capsule === "string") add(wrap, el("p", "mt-1", pc.capsule));
  const o = pc.offer || {}, meta = pc.meta || {};
  const dl = el("dl", "mt-2 space-y-0.5 text-base");
  const pct = (x) => (typeof x === "number" ? (x <= 1 ? Math.round(x * 100) + "%" : x + "%") : null);
  add(dl,
    kv("Offer", o.title),
    kv("Type", o.offer_type),
    kv("SimplyCodes status", o.status),
    kv("Success rate", pct(o.success_rate) && o.attempts !== undefined ? pct(o.success_rate) + " over " + o.attempts + " attempts" : pct(o.success_rate)),
    kv("Recent successes", o.recent_success),
    kv("Days since last success", typeof o.days_since_last_success === "number" ? o.days_since_last_success.toFixed(1) : null),
    kv("Offer last verified", o.last_verified_at ? fmtTime(o.last_verified_at) : null),
    kv("Record verified", meta.verified_at ? fmtTime(meta.verified_at) : null),
    kv("Freshness", meta.freshness),
    kv("Source", meta.source));
  if (dl.childNodes.length) add(wrap, dl);
  if (meta.methodology_url && /^https:\/\//.test(meta.methodology_url)) {
    const a = el("a", "text-blue-800 underline text-sm", "How SimplyCodes measures this");
    a.href = meta.methodology_url; a.target = "_blank"; a.rel = "noopener";
    add(wrap, a);
  }
  const raw = el("details", "mt-2 text-sm");
  add(raw, el("summary", "cursor-pointer text-slate-600", "Raw capsule JSON"));
  add(raw, el("pre", "mono text-xs mt-1 p-2 bg-white border border-slate-300 rounded overflow-x-auto max-h-64", JSON.stringify(pc, null, 2)));
  add(wrap, raw);
  return wrap;
}
function renderDeals() {
  const box = clear($("deals"));
  state.deals.forEach((d) => {
    const m = state.merchants.get(d.merchant_domain);
    const card = el("div", "pop rounded-lg border-2 border-slate-400 p-4");
    add(card, el("div", "text-slate-600 font-bold", "At " + ((m && m.name) || d.merchant_domain)));
    if (d.rate) {
      add(card, fact(d.rate, { label: d.rate.label || "Offer", size: "text-4xl", openNote: true }));
    } else {
      const none = el("div", "flex flex-wrap items-center gap-3");
      add(none, el("span", "text-2xl font-black text-slate-600", "No verified working code"), chip("UNVERIFIED"));
      add(card, none, el("div", "text-slate-700", "We are not showing a discount for this store."));
    }
    const attrib = el("div", "mt-2 font-bold");
    attrib.textContent = (d.attribution || "SimplyCodes") + " · " + (d.verified_on ? "verified " + fmtTime(d.verified_on) : "verification date not provided");
    add(card, attrib);
    add(card, renderCapsule(d.proof_capsule));
    if (d.reveal_url && /^https?:\/\//.test(d.reveal_url)) {
      const b = el("a", "mt-3 inline-block rounded-xl bg-slate-900 hover:bg-black text-white text-xl font-black px-5 py-3", "Reveal code at SimplyCodes ↗");
      b.href = d.reveal_url;            // preserved exactly as provided (attribution)
      b.target = "_blank"; b.rel = "noopener";
      add(card, b, el("div", "text-sm text-slate-600 mt-1", "Opens SimplyCodes. We never show a code we didn't get from them."));
    } else {
      add(card, el("div", "mt-3 text-slate-600", "No reveal link in this run."));
    }
    box.appendChild(card);
  });
}

// ---------- 4. prices ----------
function renderPrices() {
  const box = clear($("prices"));
  state.prices.forEach((p) => {
    const m = state.merchants.get(p.merchant_domain);
    const row = el("div", "pop rounded-lg border-2 border-slate-400 px-4 py-3 flex flex-wrap items-center justify-between gap-x-6 gap-y-2");
    const left = el("div", "min-w-0 flex-1 basis-72");
    add(left, el("div", "text-xl font-black", (m && m.name) || p.merchant_domain));
    if (p.product_url && /^https?:\/\//.test(p.product_url)) {
      const a = el("a", "mono text-sm text-blue-800 underline block truncate", p.product_url);
      a.href = p.product_url; a.target = "_blank"; a.rel = "noopener";
      add(left, a);
    }
    if (p.availability) add(left, el("div", "text-slate-700", "Availability on page: " + p.availability));
    add(row, left);
    if (p.price) {
      const f = Object.assign({}, p.price, { unit: p.price.unit || p.currency });
      add(row, fact(f, { label: false, size: "text-4xl", openNote: true }));
    } else {
      const r = el("div", "text-right");
      const line = el("div", "flex items-center gap-3 justify-end");
      add(line, el("span", "text-2xl font-black text-slate-500", NOT_VERIFIED), chip("UNVERIFIED"));
      add(r, line, el("div", "text-sm text-slate-600", "The store page gave us no machine-readable price."));
      add(row, r);
    }
    box.appendChild(row);
  });
}

// ---------- 5. verdict ----------
const VERDICT = {
  BUY_NOW:    { icon: "✔", text: "BUY NOW",    card: "border-green-700 bg-green-50",  word: "text-green-900",  sub: "You need them and the deal checks out." },
  WAIT:       { icon: "❚❚", text: "WAIT",       card: "border-amber-600 bg-amber-50",  word: "text-amber-900",  sub: "Don't buy yet." },
  UNVERIFIED: { icon: "?", text: "UNVERIFIED", card: "border-slate-700 bg-slate-100 border-dashed", word: "text-slate-900", sub: "We can't stand behind a recommendation." },
};
function renderVerdict(v) {
  const meta = VERDICT[v.verdict] || VERDICT.UNVERIFIED;
  $("verdictCard").className = "pop rounded-xl border-4 p-6 " + meta.card;
  const box = clear($("verdict"));
  const head = el("div", "flex flex-wrap items-center gap-x-5 gap-y-1");
  add(head, el("span", "text-7xl font-black " + meta.word, meta.icon), el("span", "text-7xl font-black tracking-tight " + meta.word, meta.text));
  add(box, head, el("div", "text-2xl font-bold " + meta.word, meta.sub));
  const m = v.merchant_domain ? state.merchants.get(v.merchant_domain) : null;
  if (v.merchant_domain) add(box, el("div", "mt-1 text-xl", "Store: " + ((m && m.name) || v.merchant_domain)));

  const price = el("div", "mt-3");
  if (v.net_effective_price) add(price, fact(v.net_effective_price, { label: v.net_effective_price.label || "Net effective price", size: "text-4xl", openNote: true }));
  else {
    const w = fact(null, { label: "Net effective price" });
    add(w, el("div", "text-sm text-slate-700", "We only show a net price when both the page price and the discount are verified."));
    add(price, w);
  }
  add(box, price);

  const cols = el("div", "mt-4 grid grid-cols-1 md:grid-cols-2 gap-5");
  const why = el("div");
  add(why, el("h3", "text-xl font-black", "Why"));
  const ul = el("ul", "mt-1 space-y-1 text-xl list-disc pl-6");
  (v.reasons || []).forEach((r) => ul.appendChild(el("li", null, r)));
  if (!ul.childNodes.length) ul.appendChild(el("li", "text-slate-600", "No reasons were sent with this verdict."));
  add(why, ul);
  const chg = el("div");
  add(chg, el("h3", "text-xl font-black", "What would change this"));
  const ul2 = el("ul", "mt-1 space-y-1 text-xl list-disc pl-6");
  (v.would_change || []).forEach((r) => ul2.appendChild(el("li", null, r)));
  if (!ul2.childNodes.length) ul2.appendChild(el("li", "text-slate-600", "Nothing listed."));
  add(chg, ul2);
  add(cols, why, chg);
  add(box, cols);
  add(box, el("p", "mt-4 text-sm text-slate-700", "Decided by fixed rules over the facts above. No language model picks the verdict."));
}

// ---------- unverified footer ----------
function renderUnverified(items) {
  const box = clear($("unverified"));
  if (!items) { add(box, idle("Run MileCheck and anything we can't prove is listed here, every time.")); return; }
  if (!items.length) {
    add(box, el("p", "text-xl", "Nothing was flagged in this run. Every figure above still carries its own status chip."));
    return;
  }
  const ul = el("ul", "space-y-2");
  items.forEach((it) => {
    const li = el("li", "pop flex flex-wrap items-start gap-x-3 gap-y-1");
    add(li, chip("UNVERIFIED"));
    const t = el("div", "min-w-0 flex-1");
    add(t, el("span", "text-xl font-black", it.claim || "(unnamed claim)"), el("span", "text-xl text-slate-700", ": " + (it.why || "no reason given")));
    add(li, t);
    ul.appendChild(li);
  });
  add(box, ul);
}

// ---------- budget ----------
const BUDGET = {
  ok:     { icon: "✔", text: "OK",     cls: "bg-green-100 text-green-900 border-green-700", bar: "bg-green-700" },
  low:    { icon: "▲", text: "LOW",    cls: "bg-amber-100 text-amber-900 border-amber-700", bar: "bg-amber-600" },
  capped: { icon: "✖", text: "CAPPED", cls: "bg-red-100 text-red-900 border-red-700",       bar: "bg-red-700" },
};
function renderBudget(b) {
  const box = clear($("budget"));
  if (!b) { add(box, idle("Promo-cap calls used by this run appear here.")); return; }
  const s = BUDGET[b.state] || BUDGET.ok;
  const used = b.promo_used_this_run, total = b.promo_budget_this_run;
  const head = el("div", "flex flex-wrap items-center gap-3");
  add(head, el("span", "text-4xl font-black mono", used + " / " + total));
  add(head, el("span", "text-slate-700", "promo-cap calls this run"));
  const c = el("span", "chip ml-auto " + s.cls, s.icon + " " + s.text);
  c.title = "Budget state reported by the server";
  add(head, c);
  add(box, head);
  const bar = el("div", "mt-2 flex gap-1.5");
  bar.setAttribute("role", "img");
  bar.setAttribute("aria-label", used + " of " + total + " promo-cap calls used");
  for (let i = 0; i < Math.max(total, used, 1) && i < 24; i++) {
    bar.appendChild(el("div", "h-5 flex-1 rounded " + (i < used ? s.bar : "bg-slate-200 border-2 border-slate-400")));
  }
  add(box, bar);
  add(box, el("div", "mt-2 text-slate-700", b.promo_reserved_for_demo + " promo calls held in reserve for the demo. Store checks and consults are free and don't touch the cap."));
}

// ---------- call log ----------
const CALL_STATE = {
  started: { text: "…", cls: "text-slate-300" },
  ok:      { text: "✔ ok", cls: "text-green-400" },
  error:   { text: "✖ err", cls: "text-red-400" },
};
const SERVER_CLS = { truth: "text-sky-300", deals: "text-emerald-300", strava: "text-orange-300", page: "text-teal-200" };
function renderCall(c) {
  const log = $("log");
  let row = state.calls.get(c.call_id);
  if (!row) {
    row = el("div", "grid grid-cols-[4.4rem_3.2rem_1fr_3rem_3.6rem] gap-x-2 border-b border-slate-800");
    state.calls.set(c.call_id, row);
    log.appendChild(row);
  }
  clear(row);
  const st = CALL_STATE[c.state] || CALL_STATE.started;
  add(row, el("span", "text-slate-400", clock(c.ts)));
  add(row, el("span", SERVER_CLS[c.server] || "text-slate-200", c.server));
  const tool = el("span", "flex min-w-0 gap-2");
  add(tool, el("span", "text-white truncate", c.tool));
  if (c.counts_toward_promo_cap) add(tool, el("span", "shrink-0 text-amber-300 font-bold", "● CAP"));
  if (c.state === "error" && c.error_code) add(tool, el("span", "shrink text-red-300 truncate", c.error_code));
  add(row, tool);
  add(row, el("span", "text-right text-slate-200", c.latency_ms === null || c.latency_ms === undefined ? "" : String(c.latency_ms)));
  add(row, el("span", "text-right font-bold " + st.cls, st.text));
  row.title = c.tool + (c.error_code ? " [" + c.error_code + "]" : "") + "\nargs: " + JSON.stringify(c.args_redacted || {});
  row.dataset.state = c.state; row.dataset.cap = c.counts_toward_promo_cap ? "1" : "";
  log.scrollTop = log.scrollHeight;
  const rows = [...state.calls.values()];
  const errs = rows.filter((r) => r.dataset.state === "error").length;
  const cap = rows.filter((r) => r.dataset.cap).length;
  $("logSummary").textContent = rows.length + " calls · " + cap + " cap · " + errs + " err";
}

// ---------- lifecycle ----------
function resetPanels(loading) {
  clear($("banners"));
  clear($("log")); $("logSummary").textContent = "";
  $("verdictCard").className = "rounded-xl border-4 border-slate-300 bg-white p-6";
  const sk = (id, lines, idleText) => { clear($(id)).appendChild(loading ? skeleton(lines) : idle(idleText)); };
  sk("need", ["55%", "85%", "100%"], "Your shoe, its miles and the replacement range appear here.");
  sk("merchants", ["90%", "90%", "90%"], "Stores are checked for free before any promo-cap call is spent.");
  sk("deals", ["60%", "95%", "40%"], "A deal appears only if SimplyCodes has a recorded working code.");
  sk("prices", ["90%", "90%"], "Read from each store's own product page at run time.");
  sk("verdict", ["45%", "80%", "70%"], "BUY NOW, WAIT or UNVERIFIED, with the reasons.");
  if (loading) clear($("budget")).appendChild(skeleton(["50%", "100%"])); else renderBudget(null);
  if (loading) clear($("unverified")).appendChild(skeleton(["80%"])); else renderUnverified(null);
  $("runMeta").textContent = "";
}
function finishRun(reason) {
  if (!state || state.finished) return;
  state.finished = true;
  if (es) { es.close(); es = null; }
  $("runBtn").disabled = false; $("runBtn").textContent = "Run MileCheck again";
  // Anything the stream never sent is stated as absent, not left spinning and not invented.
  const absent = (id, key, text) => { if (!state.got[key]) clear($(id)).appendChild(el("p", "text-slate-600 font-bold", text)); };
  absent("need", "need", "No shoe data arrived in this run: " + NOT_VERIFIED + ".");
  absent("merchants", "merchant", "No store was checked in this run.");
  absent("deals", "deal", "No deal was returned in this run. We are not showing a discount.");
  absent("prices", "price", "No store price was read in this run: " + NOT_VERIFIED + ".");
  absent("verdict", "verdict", "No verdict was produced in this run.");
  if (!state.got.budget) renderBudget(null);
  if (!state.got.unverified) clear($("unverified")).appendChild(el("p", "text-xl font-bold",
      "The run ended before the list of unverified items arrived. Treat anything without a chip as " + NOT_VERIFIED + "."));
  if (reason) showBanner({ level: "error", code: "connection_lost", message: reason });
}

const handlers = {
  run_started(d) { state.started = true; state.mode = d.mode; setMode(d.mode);
                   $("runMeta").textContent = "run " + d.run_id + " · started " + fmtTime(d.started_at); },
  call(d) { renderCall(d); },
  budget(d) { state.got.budget = true; renderBudget(d); },
  need(d) { state.got.need = true; state.need = d; renderNeed(d); },
  merchant(d) { state.got.merchant = true; state.merchants.set(d.domain, d); renderMerchants();
                if (state.got.deal) renderDeals(); if (state.got.price) renderPrices(); },
  deal(d) { state.got.deal = true; state.deals.set(d.merchant_domain, d); renderDeals(); },
  price(d) { state.got.price = true; state.prices.set(d.merchant_domain, d); renderPrices(); },
  verdict(d) { state.got.verdict = true; renderVerdict(d);
               $("verdictCard").scrollIntoView({ behavior: "smooth", block: "center" }); },
  unverified(d) { state.got.unverified = true; renderUnverified(d.items || []); },
  banner(d) { showBanner(d); },
  run_finished(d) { $("runMeta").textContent += " · finished in " + (d.duration_ms / 1000).toFixed(1) + " s"; finishRun(); },
};

function startRun(ev) {
  if (ev) ev.preventDefault();
  const err = $("formError"); err.classList.add("hidden"); err.textContent = "";
  const need = document.querySelector("input[name=need]:checked").value;
  const shoe = $("shoe").value.trim(), miles = $("miles").value.trim();
  if (need === "manual" && (!shoe || miles === "" || !(Number(miles) >= 0))) {
    err.textContent = "Type your current shoe and its miles (0 or more), or switch to Strava.";
    err.classList.remove("hidden"); return;
  }
  const q = new URLSearchParams();
  const url = $("productUrl").value.trim();
  if (url) q.set("product_url", url);
  q.set("need", need);
  if (need === "manual") { q.set("shoe", shoe); q.set("miles", miles); }
  const mode = $("modePick").value;
  if (mode === "mock") q.set("mock", "1"); else if (mode) q.set("mode", mode);
  const page = new URLSearchParams(location.search);   // dev-only passthroughs for the mock server
  ["scenario", "speed"].forEach((k) => { if (page.get(k)) q.set(k, page.get(k)); });

  if (es) es.close();
  state = freshState();
  resetPanels(true);
  setMode("WAIT");
  $("runBtn").disabled = true; $("runBtn").textContent = "Running…";

  es = new EventSource("/api/run?" + q.toString());
  Object.keys(handlers).forEach((name) => {
    es.addEventListener(name, (e) => {
      let data;
      try { data = JSON.parse(e.data); } catch (x) { return; }
      try { handlers[name](data); } catch (x) { console.error(name, x); }
    });
  });
  es.onerror = () => {
    if (!state || state.finished) return;
    if (!state.started) setMode("IDLE");
    finishRun(state.started ? "The stream stopped before the run finished. Nothing after this point is claimed."
                            : "Could not reach the MileCheck server. No data is shown.");
  };
}

// ---------- form wiring ----------
function syncNeedFields() {
  const manual = document.querySelector("input[name=need]:checked").value === "manual";
  $("manualFields").classList.toggle("hidden", !manual);
  $("stravaHint").classList.toggle("hidden", manual);
}
async function getJson(path) {
  try { const r = await fetch(path, { cache: "no-store" }); return r.ok ? await r.json() : null; } catch (e) { return null; }
}
async function init() {
  setMode("IDLE");
  resetPanels(false);
  document.querySelectorAll("input[name=need]").forEach((r) => r.addEventListener("change", syncNeedFields));
  syncNeedFields();
  $("runForm").addEventListener("submit", startRun);

  const hero = (await getJson("/api/hero")) || (await getJson("hero.json"));
  const pick = clear($("heroPick"));
  if (hero && Array.isArray(hero.retailers) && hero.retailers.length) {
    hero.retailers.forEach((r) => { const o = el("option", null, r.name + " (" + r.domain + ")"); o.value = r.product_url; pick.appendChild(o); });
    const o = el("option", null, "Custom URL"); o.value = ""; pick.appendChild(o);
    $("productUrl").value = hero.retailers[0].product_url;
    pick.addEventListener("change", () => { if (pick.value) $("productUrl").value = pick.value; });
    $("productUrl").addEventListener("input", () => { pick.value = hero.retailers.some((r) => r.product_url === $("productUrl").value) ? $("productUrl").value : ""; });
    if (hero.shoe_model) pick.title = "Hero shoe: " + hero.shoe_model;
  } else {
    pick.appendChild(el("option", null, "none configured"));
  }

  const h = await getJson("/api/health");
  if (h && h.mock) {
    const o = el("option", null, "Mock (synthetic)"); o.value = "mock";
    clear($("modePick")).appendChild(o);
    $("health").textContent = "Mock server: synthetic data only";
  } else if (h) {
    $("health").textContent = "Server default: " + (h.default_mode || "?") + " · Axioms key " + (h.key_configured ? "configured" : "missing");
  } else {
    $("health").textContent = "Server not reachable";
  }
  if (new URLSearchParams(location.search).get("autorun")) startRun();
}
init();
