"""Config loading. Owner: A. Never logs values.

Looks for config.env in the repo root, then its parent folder. Accepts either
dotenv (KEY=VALUE) or a JSON object. Process environment always wins.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import dotenv_values

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TRUTH_URL = "https://mcp.axioms.ai/mcp"
DEFAULT_DEALS_URL = "https://mcp.axioms.ai/mcp/deals"

# Alternate names seen in local config files -> canonical names
_ALIASES = {
    "AXIOMS_MCP_URL": "AXIOMS_TRUTH_URL",
    "SIMPLY_CODE_DEALS_MCP_URL": "AXIOMS_DEALS_URL",
}


def _read_file(path: Path) -> dict[str, str]:
    text = path.read_text()
    if text.lstrip().startswith("{"):
        data = json.loads(text)
        return {str(k): str(v) for k, v in data.items() if v is not None}
    return {k: v for k, v in dotenv_values(path).items() if v is not None}


def _load() -> dict[str, str]:
    merged: dict[str, str] = {}
    candidates = [Path(os.environ["MILECHECK_CONFIG"])] if os.environ.get("MILECHECK_CONFIG") else []
    candidates += [REPO_ROOT / "config.env", REPO_ROOT.parent / "config.env"]
    for p in candidates:
        if p.is_file():
            merged = _read_file(p)
            break
    for alt, canon in _ALIASES.items():
        if alt in merged and canon not in merged:
            merged[canon] = merged[alt]
    for k in list(merged) + list(_ALIASES.values()) + ["AXIOMS_API_KEY"]:
        if os.environ.get(k):
            merged[k] = os.environ[k]
    return merged


_CFG = _load()


def get(name: str, default: str | None = None) -> str | None:
    return _CFG.get(name) or default


AXIOMS_API_KEY = get("AXIOMS_API_KEY")
TRUTH_URL = get("AXIOMS_TRUTH_URL", DEFAULT_TRUTH_URL)
DEALS_URL = get("AXIOMS_DEALS_URL", DEFAULT_DEALS_URL)


def config_names() -> list[str]:
    """Names only, for diagnostics. Never values."""
    return sorted(_CFG)
