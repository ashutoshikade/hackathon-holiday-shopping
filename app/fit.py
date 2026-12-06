"""Fit Lab: the athlete's OWN runs, per shoe, grounded by axioms_ground. Owner: A.

- Reads only the authenticated athlete's shoes + runs (Strava, own account); shown only to them.
- No cross-user data, no training, no LLM. Per-shoe stats are plain arithmetic (ATHLETE_DATA).
- A shoe-vs-shoe comparison is claimed only when each shoe has >= MIN_RUNS runs; otherwise
  we say so (n=...). Observational: route, weather and fitness confound it, and the note says so.
- The runner profile goes to axioms_ground as bucketed words in `context` (never stored).
"""
from __future__ import annotations

import time
from typing import Any

import httpx

from app.mcp_client import McpHub
from app.models import Fact, Status, utc_now_iso

MIN_RUNS = 5
M_PER_MI = 1609.34
SRC = "Strava (your account)"


def _pace(sec_per_mi: float) -> str:
    return f"{int(sec_per_mi // 60)}:{int(sec_per_mi % 60):02d}/mi"


def shoe_stats(runs: list[dict[str, Any]]) -> dict[str, Any]:
    dist = sum(r.get("distance") or 0 for r in runs)
    mov = sum(r.get("moving_time") or 0 for r in runs)
    cad = [r["average_cadence"] * 2 for r in runs if r.get("average_cadence")]  # Strava run cadence is per leg
    hr = [r["average_heartrate"] for r in runs if r.get("average_heartrate")]
    return {"runs": len(runs), "miles": round(dist / M_PER_MI, 1),
            "pace_s_per_mi": (mov / (dist / M_PER_MI)) if dist else None,
            "cadence_spm": round(sum(cad) / len(cad)) if cad else None,
            "avg_hr": round(sum(hr) / len(hr)) if hr else None}


def _bucket(v: float | None, edges: list[tuple[float, str]], unknown: str = "unknown") -> str:
    if v is None:
        return unknown
    for edge, label in edges:
        if v < edge:
            return label
    return edges[-1][1]


async def build_fit(hub: McpHub, emit_call) -> dict[str, Any] | None:
    from app.need.strava import StravaClient  # B's client: token refresh + rate-limit handling
    sc = StravaClient()
    async with httpx.AsyncClient(timeout=15) as http:
        athlete = await sc._get(http, "/athlete")
        acts = await sc._get(http, "/athlete/activities",
                             {"after": int(time.time()) - 365 * 86400, "per_page": 200})
    shoes = {s["id"]: s for s in (athlete or {}).get("shoes", []) if s.get("id")}
    runs = [a for a in (acts or []) if (a.get("sport_type") or a.get("type")) in ("Run", "TrailRun", "VirtualRun")]
    by_shoe: dict[str | None, list] = {}
    for r in runs:
        by_shoe.setdefault(r.get("gear_id"), []).append(r)

    rows = []
    for gid, s in shoes.items():
        st = shoe_stats(by_shoe.get(gid, []))
        rows.append({"name": s.get("name"), **st,
                     "pace": _pace(st["pace_s_per_mi"]) if st["pace_s_per_mi"] else None})
    if by_shoe.get(None):
        st = shoe_stats(by_shoe[None])
        rows.append({"name": "Untagged runs", **st, "pace": _pace(st["pace_s_per_mi"]) if st["pace_s_per_mi"] else None})
    rows.sort(key=lambda r: -r["runs"])

    eligible = [r for r in rows if r["runs"] >= MIN_RUNS and r["name"] != "Untagged runs"]
    if len(eligible) >= 2:
        a, b = eligible[:2]
        comparison = {"claimed": True, "text":
                      f"{a['name']}: {a['pace']}, {a['cadence_spm']} spm, HR {a['avg_hr']} (n={a['runs']}) vs "
                      f"{b['name']}: {b['pace']}, {b['cadence_spm']} spm, HR {b['avg_hr']} (n={b['runs']}). "
                      "Observational: route, weather and fitness also differ."}
    else:
        counts = ", ".join(f"{r['name']} n={r['runs']}" for r in rows if r["name"] != "Untagged runs")
        comparison = {"claimed": False, "text": f"No shoe-vs-shoe fit claimed: needs {MIN_RUNS}+ runs in each of "
                                                f"two shoes ({counts})."}

    total = shoe_stats(runs)
    weekly = round(total["miles"] / 52, 1)
    profile = [
        Fact(id="fit_weekly", label="Avg weekly miles (12 mo)", value=weekly, unit="mi/wk",
             status=Status.ATHLETE_DATA, source=SRC),
        Fact(id="fit_pace", label="Typical pace", value=_pace(total["pace_s_per_mi"]) if total["pace_s_per_mi"] else None,
             status=Status.ATHLETE_DATA if total["pace_s_per_mi"] else Status.UNVERIFIED, source=SRC),
        Fact(id="fit_cadence", label="Avg cadence", value=total["cadence_spm"], unit="spm",
             status=Status.ATHLETE_DATA if total["cadence_spm"] else Status.UNVERIFIED, source=SRC),
        Fact(id="fit_runs", label="Runs analysed (12 mo)", value=total["runs"], status=Status.ATHLETE_DATA, source=SRC),
    ]

    # Bucketed, non-identifying profile -> consult `context` (never stored by Axioms).
    vol = _bucket(weekly, [(10, "low weekly mileage (under 10 mi/week)"), (25, "moderate weekly mileage"),
                           (1e9, "high weekly mileage")])
    pace = _bucket(total["pace_s_per_mi"], [(480, "fast pace"), (600, "moderate pace"), (1e9, "easy, slower pace")])
    cad = _bucket(total["cadence_spm"], [(160, "low cadence"), (175, "average cadence"),
                                         (1e9, "high cadence")])
    context = f"recreational runner, {vol}, {pace}, {cad}; choosing cushioning and a daily trainer"
    res = await hub.call("truth", "axioms_ground", {"category": "running-shoes", "context": context})
    guidance, focus = [], None
    if res.ok:
        pack = (res.structured or {}).get("pack") or {}
        guidance = [{"text": l.get("text"), "tier": l.get("tier")} for l in (pack.get("laws") or [])[:3]]
        focus = (res.structured or {}).get("consultation_focus")
    return {"shoes": rows, "comparison": comparison,
            "profile": [p.model_dump(mode="json") for p in profile],
            "context_sent": context,
            "guidance": guidance, "guidance_status": "GROUNDED" if guidance else "UNVERIFIED",
            "guidance_source": "Axioms ground (running-shoes, context not stored)", "consult_focus": focus,
            "as_of": utc_now_iso()}
