"""Vulnerability intelligence for WordPress components.

Sources (all optional, configured through environment variables):
  * WPScan API (WPSCAN_API_TOKEN), per-slug lookups.
  * Wordfence Intelligence v3 feed (WORDFENCE_API_KEY), cached on disk for 24 h.
Without either, iSigma still flags closed and abandoned plugins from WordPress.org data,
and the report says the vulnerability feed is not configured.
"""
from __future__ import annotations

import json
import re
import time

import httpx

from ..config import settings

_WF_CACHE = settings.data_dir / "wordfence_feed.json"
_wf_index: dict | None = None


def vtuple(v: str | None) -> tuple:
    nums = re.findall(r"\d+", v or "")
    return tuple(int(n) for n in nums[:4]) or (0,)


def _cmp(a: str, b: str) -> int:
    ta, tb = vtuple(a), vtuple(b)
    n = max(len(ta), len(tb))
    ta, tb = ta + (0,) * (n - len(ta)), tb + (0,) * (n - len(tb))
    return (ta > tb) - (ta < tb)


def sources() -> list[str]:
    s = []
    if settings.wpscan_token:
        s.append("WPScan")
    if settings.wordfence_key:
        s.append("Wordfence Intelligence")
    return s


async def _wordfence_index() -> dict:
    global _wf_index
    if _wf_index is not None:
        return _wf_index
    data = None
    if _WF_CACHE.exists() and time.time() - _WF_CACHE.stat().st_mtime < 86400:
        data = json.loads(_WF_CACHE.read_text(encoding="utf-8"))
    else:
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.get("https://www.wordfence.com/api/intelligence/v3/vulnerabilities/production",
                            headers={"Authorization": f"Bearer {settings.wordfence_key}"})
            r.raise_for_status()
            data = r.json()
        _WF_CACHE.write_text(json.dumps(data), encoding="utf-8")
    idx: dict = {}
    for v in data.values():
        for sw in v.get("software", []):
            idx.setdefault((sw.get("type"), sw.get("slug")), []).append((v, sw))
    _wf_index = idx
    return idx


def _in_range(ver: str, rng: dict) -> bool:
    lo, hi = rng.get("from_version", "*"), rng.get("to_version", "*")
    if lo not in ("*", "") and (_cmp(ver, lo) < 0 or (_cmp(ver, lo) == 0 and not rng.get("from_inclusive", True))):
        return False
    if hi not in ("*", "") and (_cmp(ver, hi) > 0 or (_cmp(ver, hi) == 0 and not rng.get("to_inclusive", True))):
        return False
    return True


async def lookup(kind: str, slug: str, version: str | None) -> list[dict]:
    """kind: plugin | theme | core. Returns vulnerabilities affecting this version."""
    if not version:
        return []
    out: list[dict] = []
    try:
        if settings.wordfence_key:
            idx = await _wordfence_index()
            for v, sw in idx.get((kind, slug), []):
                if any(_in_range(version, r) for r in (sw.get("affected_versions") or {}).values()):
                    fixed = (sw.get("patched_versions") or [None])[0]
                    out.append({"id": v.get("cve") or v.get("id"), "title": v.get("title", ""),
                                "cvss": (v.get("cvss") or {}).get("score") or 0, "fixed_in": fixed,
                                "source": "Wordfence"})
        elif settings.wpscan_token and kind in ("plugin", "theme"):
            async with httpx.AsyncClient(timeout=20) as c:
                r = await c.get(f"https://wpscan.com/api/v3/{kind}s/{slug}",
                                headers={"Authorization": f"Token token={settings.wpscan_token}"})
            if r.status_code == 200:
                for v in (r.json().get(slug) or {}).get("vulnerabilities", []):
                    fixed = v.get("fixed_in")
                    if fixed is None or _cmp(version, fixed) < 0:
                        out.append({"id": ((v.get("references") or {}).get("cve") or [None])[0] or v.get("id"),
                                    "title": v.get("title", ""), "cvss": (v.get("cvss") or {}).get("score") or 0,
                                    "fixed_in": fixed, "source": "WPScan"})
    except Exception:
        return out
    return out
