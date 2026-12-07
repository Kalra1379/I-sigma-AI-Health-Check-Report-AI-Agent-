"""Before/after verification of key pages. A fix only stays live if nothing regressed.

Checks per key page: HTTP status, PHP fatal-error text, page title, failed CSS/JS,
response time. On the home page, if the browser is available: JavaScript errors,
broken images, phone overflow, DOM size and screenshots for the receipt.
"""
from __future__ import annotations

import asyncio
import re
import time
from urllib.parse import urljoin

from ..scanner import render
from ..scanner.http import assets, client, fetch_page, gather_limited, probe

FATAL = re.compile(r"(There has been a critical error on this website|Fatal error</b>:|Parse error</b>:|"
                   r"Error establishing a database connection|Briefly unavailable for scheduled maintenance)", re.I)


def key_urls(site: dict) -> list[str]:
    base = site["url"].rstrip("/")
    pages = ["/"] + [p for p in site.get("key_pages", []) if p and p != "/"]
    return [urljoin(base + "/", p.lstrip("/")) for p in pages[:6]]


async def snapshot(site: dict, browser: bool = True, tag: str | None = None, query: str = "") -> dict:
    """query: extra URL parameters, e.g. a preview token, added to every page load."""
    bust = f"isigma_nocache={int(time.time())}" + (f"&{query}" if query else "")
    urls = key_urls(site)
    out = {"t": time.time(), "pages": {}, "browser": None}
    async with client(timeout=30) as c:
        pages = await asyncio.gather(*(fetch_page(c, u + ("&" if "?" in u else "?") + bust) for u in urls))
        for u, p in zip(urls, pages):
            a = assets(p)
            css_js = [x["url"] for x in a["css"] + a["js"]][:30]
            res = await gather_limited([probe(c, x, max_bytes=32) for x in css_js], 10)
            failed = sorted(x for x, r in zip(css_js, res) if r["status"] >= 400 or r["status"] == 0)
            out["pages"][u] = {"status": p.status, "ms": p.elapsed_ms, "error": p.error,
                               "fatal": bool(FATAL.search(p.html or "")),
                               "title": (p.soup.title.string or "").strip() if p.soup and p.soup.title else "",
                               "failed_assets": failed, "size": p.size,
                               "keyword_ok": (site["keyword"].lower() in (p.html or "").lower())
                               if site.get("keyword") and u == urls[0] else None}
    if browser and render.available():
        r = await render.run(urls[0] + "?" + bust, tag=tag, axe=False)
        out["browser"] = render.fingerprint(r)
    return out


def compare(before: dict, after: dict) -> list[dict]:
    """Returns the list of checks; any with ok=False means the change must be rolled back."""
    checks = []
    for u, b in before["pages"].items():
        a = after["pages"].get(u) or {}
        path = u.split("/", 3)[-1] or "/"
        name = f"/{path}" if not path.startswith("/") else path
        if b["status"] < 400:
            ok = 0 < a.get("status", 0) < 400
            checks.append({"name": f"{name} loads", "ok": ok, "result": f"HTTP {a.get('status') or a.get('error')}"})
        if a.get("fatal") and not b["fatal"]:
            checks.append({"name": f"{name} has no PHP errors", "ok": False, "result": "critical error message shown"})
        if b["title"] and a.get("title") != b["title"]:
            checks.append({"name": f"{name} title unchanged", "ok": False,
                           "result": f"“{b['title'][:40]}” → “{(a.get('title') or '')[:40]}”"})
        new_failed = set(a.get("failed_assets", [])) - set(b["failed_assets"])
        checks.append({"name": f"{name} styles and scripts load", "ok": not new_failed,
                       "result": "all load" if not new_failed else f"{len(new_failed)} now fail: "
                       + ", ".join(x.split('?')[0][-50:] for x in list(new_failed)[:3])})
    bb, ab = before.get("browser") or {}, after.get("browser") or {}
    if bb and ab:
        checks.append({"name": "No new JavaScript errors", "ok": (ab.get("errors") or 0) <= (bb.get("errors") or 0),
                       "result": f"{bb.get('errors', 0)} → {ab.get('errors', 0)}"})
        checks.append({"name": "No new broken images", "ok": (ab.get("broken_images") or 0) <= (bb.get("broken_images") or 0),
                       "result": f"{bb.get('broken_images', 0)} → {ab.get('broken_images', 0)}"})
        if bb.get("dom") and ab.get("dom"):
            change = abs(ab["dom"] - bb["dom"]) / max(bb["dom"], 1)
            checks.append({"name": "Page layout unchanged (desktop and phone)", "ok": change < 0.35,
                           "result": "no visible change" if change < 0.05 else f"{round(change * 100)}% of elements changed"})
        if not bb.get("mobile_overflow"):
            checks.append({"name": "Fits phone screens", "ok": not ab.get("mobile_overflow"),
                           "result": "fits" if not ab.get("mobile_overflow") else "now wider than the screen"})
        if bb.get("lcp") and ab.get("lcp"):
            checks.append({"name": "Phone speed", "ok": ab["lcp"] < max(bb["lcp"] * 2, bb["lcp"] + 2500),
                           "result": f"{bb['lcp'] / 1000:.1f} s → {ab['lcp'] / 1000:.1f} s"})
    return checks


def passed(checks: list[dict]) -> bool:
    return all(c["ok"] for c in checks)
