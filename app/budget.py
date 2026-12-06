"""Promo-call budget guard, persisted to disk. Owner: A.

Promo calls (get_merchant_codes, verify_promo_code, axioms_resolve_checkout) count
toward a daily cap per account per UTC day (resets 4:00 PM PT). get_merchant_verification
and the truth tools do not count.

Rules:
- per run: at most PER_RUN promo calls (default 3).
- dev ceiling: outside demo mode, stop once promo_used_today >= DEV_DAILY_MAX, so
  RESERVE calls stay untouched for the live demo.
- once the server says rate_capped, everything is capped until the UTC day rolls.
Replay calls never spend budget.
"""
from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.models import BudgetEvent, utc_now_iso
from app.settings import REPO_ROOT

STATE_FILE = REPO_ROOT / ".budget" / "state.json"
PER_RUN = int(os.environ.get("MILECHECK_PROMO_PER_RUN", "3"))
RESERVE = int(os.environ.get("MILECHECK_PROMO_RESERVE", "6"))
DEV_DAILY_MAX = int(os.environ.get("MILECHECK_DEV_PROMO_MAX", "12"))
_lock = threading.Lock()


def _utc_day() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def demo_mode() -> bool:
    return os.environ.get("MILECHECK_DEMO") == "1"


def _load() -> dict:
    if STATE_FILE.is_file():
        st = json.loads(STATE_FILE.read_text())
        if st.get("utc_day") == _utc_day():
            return st
    return {"utc_day": _utc_day(), "promo_used_today": 0, "capped": False, "log": []}


def _save(st: dict) -> None:
    STATE_FILE.parent.mkdir(exist_ok=True)
    STATE_FILE.write_text(json.dumps(st, indent=2))


def daily_state() -> dict:
    with _lock:
        return _load()


@dataclass
class RunBudget:
    live: bool
    per_run: int = PER_RUN
    used: int = 0
    denied_reason: str | None = None
    _spent_tools: list[str] = field(default_factory=list)

    def can_spend(self) -> bool:
        if not self.live:
            return self.used < self.per_run  # replay: same shape, no disk spend
        st = daily_state()
        if st["capped"]:
            self.denied_reason = "rate_capped"
            return False
        if self.used >= self.per_run:
            self.denied_reason = "per_run_budget"
            return False
        if not demo_mode() and st["promo_used_today"] >= DEV_DAILY_MAX:
            self.denied_reason = "reserved_for_demo"
            return False
        return True

    def spend(self, tool: str) -> None:
        self.used += 1
        self._spent_tools.append(tool)
        if not self.live:
            return
        with _lock:
            st = _load()
            st["promo_used_today"] += 1
            st["log"].append({"ts": utc_now_iso(), "tool": tool, "demo": demo_mode()})
            _save(st)

    def mark_capped(self) -> None:
        if not self.live:
            return
        with _lock:
            st = _load()
            st["capped"] = True
            _save(st)

    def event(self) -> BudgetEvent:
        capped = self.live and daily_state()["capped"]
        if capped or self.used >= self.per_run:
            state = "capped"
        elif self.per_run - self.used <= 1:
            state = "low"
        else:
            state = "ok"
        return BudgetEvent(promo_used_this_run=self.used, promo_budget_this_run=self.per_run,
                           promo_reserved_for_demo=RESERVE, state=state)
