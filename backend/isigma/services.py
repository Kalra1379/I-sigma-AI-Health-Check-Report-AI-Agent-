"""Glue between API, scanner, agent and storage."""
from __future__ import annotations

import asyncio
import re
import time

from . import db
from .config import settings
from .agent import brain, fixer, memory, policy
from .connector.client import for_site
from .reports import grading
from .scanner.findings import CATEGORIES, score
from .scanner.engine import run_scan
from .scanner.http import normalize_url, origin

_running: dict[str, asyncio.Task] = {}


def public_site(site: dict) -> dict:
    """Never send connector keys to the browser."""
    s = {k: v for k, v in site.items() if k not in ("connector", "staging", "db_conn", "db_analysis")}
    dc = site.get("db_conn") or {}
    s["db_conn"] = {"configured": bool(dc), "host": dc.get("host"), "database": dc.get("database"), "user": dc.get("user")}
    c = site.get("connector") or {}
    s["connector"] = {"connected": bool(c.get("key")), "writes_allowed": c.get("writes_allowed"),
                      "plugin_version": c.get("plugin_version"), "wp_version": c.get("wp_version"),
                      "last_seen": c.get("last_seen")}
    st = site.get("staging") or {}
    s["staging"] = {"url": st.get("url"), "connected": bool(st.get("key"))}
    return s


def create_site(url: str, name: str | None = None, autonomy: str = "approve", platform: str | None = None,
                check_mode: str = "link", company_id: str | None = None) -> dict:
    url = origin(normalize_url(url))
    for s in db.find("sites", limit=5000):
        if s["url"] == url and s.get("company_id") == company_id:  # each company has its own copy of a site
            return s
    host = url.split("//", 1)[1]
    return db.put("sites", {"id": db.new_id("site_"), "url": url, "name": name or host, "autonomy": autonomy, "company_id": company_id,
                            "key_pages": [], "monitor_minutes": 15, "scan_hours": 24, "connector": {},
                            "staging": {}, "site_id": None, "platform": platform or "auto",
                            "check_mode": check_mode if platform == "wordpress" else "link"})


def _drop_false_positives(scan: dict) -> bool:
    """Checks saved before the scanner learned to tell these apart: remove the findings it no longer reports,
    so old reports are as correct as new ones (Google Tag Manager's hidden frame flagged as malware, requests the
    browser cancelled itself reported as broken files)."""
    from .scanner import experience, malware
    fs = scan.get("findings") or []
    host = (scan.get("url") or "").split("//")[-1].split("/")[0]
    keep = []
    for f in fs:
        ev = f.get("evidence")
        if f["id"].startswith("mal.ext.hidden_iframe") and isinstance(ev, dict) and malware.trusted_frame(ev.get("snippet", "")):
            continue
        if f["id"] == "ui.failed_requests" and isinstance(ev, list) and ev and isinstance(ev[0], dict) \
                and not any(experience._real_failure(x, host) for x in ev):
            continue
        # "WordPress 3.7.1 / 1.13.3": a jQuery or jQuery UI version read as the WordPress version from the outside
        m = re.match(r"WordPress (\d+)\.", f.get("title") or "")
        if f["id"] == "upd.core" and m and int(m.group(1)) < 4 and (scan.get("wp") or {}).get("source") != "connector":
            continue
        if f["id"] == "seo.noindex" and f["severity"] != "info" and re.search(
                r"(^|[.-])(staging|sandbox)|(^|[.-])(stage|dev|test|demo|preview|uat)([.-]|\d)", host.lower()):
            continue  # a staging copy is meant to be hidden from Google
        keep.append(f)
    if len(keep) == len(fs):
        return False
    scan["findings"] = keep
    return True


def repair_saved_scans() -> int:
    """Once at start-up: correct saved checks (and each site's latest score) that hold since-corrected false positives."""
    fixed = 0
    for s in db.find("scans", None, limit=5000):
        if s.get("status") == "done" and s.get("score") and _drop_false_positives(s):
            s["score"] = score(s["findings"])
            s.pop("score_raw", None)
            db.put("scans", s)
            fixed += 1
            site = db.get("sites", s["site_id"]) if s.get("site_id") else None
            if site and site.get("last_scan_id") == s["id"]:
                db.update("sites", site["id"], last_score=s["score"]["overall"])
    return fixed


def enrich(scan: dict, site: dict | None) -> dict:
    """Attach policy decisions (who fixes what), grades, checklist, Core Web Vitals and the
    comparison with the previous health check."""
    attempts = memory.last_attempts(site["id"]) if site and site.get("id") else {}
    for f in scan.get("findings", []):
        f["decision"] = policy.decide(site or {"autonomy": "report"}, f) if f.get("fix") or f.get("owner") else None
        f.pop("last_attempt", None)
        if f.get("fix"):
            f["change"] = policy.describe(f["fix"]["playbook"], f["fix"].get("params", {}))
            f["last_attempt"] = memory.attempt_info(attempts.get(memory.key(f["fix"])))
        r = memory.resolution(site, f)
        if r:
            f["resolution"] = {**r, "label": memory.RESOLUTIONS.get(r["status"], r["status"])}
            f["decision"] = {"decision": "resolved", "tier": (f.get("decision") or {}).get("tier", ""),
                             "reason": f"Marked as {f['resolution']['label'].lower()} by {r.get('by', 'you')}"}
        else:
            f.pop("resolution", None)
        again = ((site or {}).get("manual_rechecks") or {}).get(f["id"])
        if again and not r:
            f["manual_recheck"] = again
        else:
            f.pop("manual_recheck", None)
    if scan.get("status") == "done" and scan.get("score"):
        if _drop_false_positives(scan) or set(CATEGORIES) - set(scan["score"].get("categories", {})):
            scan["score"] = score(scan["findings"])  # older check with since-corrected findings, or a new category
        # Resolved issues (false positives, accepted risks) do not count against the score; the raw score is kept.
        resolved = any(f.get("resolution") for f in scan["findings"])
        if resolved or scan.get("score_raw"):
            raw = scan.setdefault("score_raw", scan["score"])
            scan["score"] = score([f for f in scan["findings"] if not f.get("resolution")]) if resolved else raw
        scan["grades"] = grading.summary(scan)
        if scan.get("url") and (scan.get("narrative") or {}).get("source", "rules") == "rules" and scan.get("reachable", True):
            from .agent import brain as _brain
            scan["narrative"] = _brain._rule_headline({**scan, "findings": [f for f in scan["findings"] if not f.get("resolution")]})
        from .scanner import database as _db
        dbi = scan.get("database") or {}
        is_wp = bool((scan.get("wp") or {}).get("is_wp"))
        scan["db_report"] = {"bloat": _db.bloat(dbi.get("inside") or {}),
                             "common": _db.common_issues(dbi.get("inside") or {}, dbi.get("outside"), is_wp)}
        if site:
            prev = previous_scan(scan)
            scan["compare"] = grading.compare(scan, prev) if prev else None
    return scan


def previous_scan(scan: dict) -> dict | None:
    t = scan.get("started") or scan.get("created") or 0
    older = [s for s in db.find("scans", scan.get("site_id"), limit=50)
             if s.get("status") == "done" and s.get("reachable", True) and s["id"] != scan["id"]
             and (s.get("started") or s["created"]) < t]
    return older[0] if older else None


def widget_summary(scan: dict, site: dict) -> dict:
    """Compact summary sent to the WordPress dashboard widget."""
    g = scan.get("grades") or grading.summary(scan)
    return {"grade": g["grade"]["letter"], "label": g["grade"]["label"], "score": scan["score"]["overall"],
            "scanned_at": int(scan.get("started") or time.time()),
            "categories": [{"name": v["label"], "grade": v["grade"]["letter"], "score": v["score"]}
                           for v in g["categories"].values()],
            "top": [{"title": f["title"], "priority": f["priority"]} for f in scan["findings"]
                    if f["severity"] != "info"][:5],
            "counts": g["counts"], "cwv_passed": g["cwv"]["passed"],
            "report_url": f"{settings.public_url}/api/scans/{scan['id']}/report.html" if settings.public_url else "",
            "dashboard_url": f"{settings.public_url}/app#/site/{site['id']}" if settings.public_url else ""}


_SLOTS = asyncio.Semaphore(3)  # health checks running at the same time (each one starts a real browser)


async def start_scan(site: dict | None, url: str, deep: bool = True, autopilot: bool = False, platform: str | None = None) -> dict:
    sid = site["id"] if site else None
    scan = db.put("scans", {"id": db.new_id("scan_"), "site_id": sid, "url": url, "status": "running",
                            "progress": 0, "step": "Starting", "started": time.time()})

    async def progress(msg, pct):
        scan.update(step=msg, progress=pct)
        db.put("scans", scan)

    async def job():
        try:
            conn = for_site(site) if site else None
            if _SLOTS.locked():  # many sites added at once: wait for a free slot instead of starting 50 browsers
                await progress("Queued: waiting for a free slot (3 health checks run at a time)", 1)
            async with _SLOTS:
                res = await run_scan(url, connector=conn, deep=deep, progress=progress, tag=scan["id"],
                                     db_conn=(site or {}).get("db_conn"), platform=(site or {}).get("platform") or platform)
            res.update(id=scan["id"], site_id=sid, started=scan["started"], progress=100, step="Done")
            res["narrative"] = await brain.headline(res)
            fresh = (memory.recheck_manual(sid, res) or site) if site else None  # confirm or reopen issues fixed by hand
            enrich(res, fresh)
            cur = db.get("sites", sid) if site else None
            last = (db.get("scans", cur["last_scan_id"]) if cur and cur.get("last_scan_id") else None) or {}
            newer = last.get("id") != scan["id"] and last.get("started", 0) > scan["started"]
            if site and res.get("score") and not newer:  # a slower, older check never replaces a newer result
                if res.get("reachable", True):
                    db.update("sites", sid, last_score=res["score"]["overall"], last_scan=time.time(),
                              last_scan_id=scan["id"], first_score=site.get("first_score") or res["score"]["overall"])
                else:  # the site could not be checked: keep the last real score, show this check's reason
                    db.update("sites", sid, last_scan=time.time(), last_scan_id=scan["id"])
            db.put("scans", res)
            if site and res.get("reachable"):
                closed = memory.supersede_stale(db.get("sites", sid), res)
                if closed:
                    db.log_event(sid, f"{closed} approvals closed: no longer needed", "info")
            if site and res.get("score"):
                from .monitor import alerts
                await alerts.new_critical_findings(site, res, previous_scan(res))
            if site and conn is not None:
                try:
                    st = await conn.status()
                    s2 = db.get("sites", sid)
                    s2["connector"].update(plugin_version=st.get("version"), writes_allowed=st.get("writes_allowed"),
                                           wp_version=st.get("wp_version"), last_seen=time.time())
                    db.put("sites", s2)
                except Exception:
                    pass
            if site and conn is not None and res.get("score"):
                try:  # show the grade inside WordPress (Dashboard → "Website health" widget)
                    await conn.push_report(widget_summary(res, site))
                except Exception:
                    pass
            if site:
                db.log_event(sid, f"Health check finished: {res['score']['overall']}/100, "
                                  f"{len([f for f in res['findings'] if f['severity'] != 'info'])} findings", "scan")
                if autopilot and res.get("reachable"):
                    started = await fixer.autopilot(db.get("sites", sid), res)
                    if started:
                        db.log_event(sid, f"Autopilot: {len(started)} fixes started or queued", "info")
        except Exception as e:
            scan.update(status="error", error=f"{type(e).__name__}: {e}"[:300])
            db.put("scans", scan)
        finally:
            _running.pop(scan["id"], None)

    _running[scan["id"]] = asyncio.create_task(job())
    return scan


def fix_stats(site: dict, scan: dict | None) -> dict:
    """The Fix center scoreboard. Fixed: changes the agent made and verified (on its own on Autopilot, or after
    a person approved them) and issues people fixed by hand. Still open (latest health check): issues the agent
    can fix, and issues that need a manual fix (the agent tried and could not, or never makes that change).
    `scan` must already be enriched. One change shared by several issues counts once."""
    fixes = db.find("fixes", site["id"], limit=3000)
    auto = approved = 0
    seen: set[str] = set()
    for fx in fixes:  # newest first
        if (fx.get("status") != "verified" or not fx.get("playbook") or fx["playbook"] == "rollback"
                or str(fx.get("finding_id", "")).startswith("incident.")):
            continue
        k = memory.key(fx)
        if k in seen:
            continue
        seen.add(k)
        if fx.get("trigger") == "autopilot" and not fx.get("approved_by"):
            auto += 1
        else:
            approved += 1
    res = (site.get("resolutions") or {}).values()
    manual = [r for r in res if r.get("status") == "fixed_manually"]
    live = {memory.key(fx) for fx in fixes if fx.get("status") in ("running", "queued")}
    agent = needs_manual = running = 0
    seen = set()
    for f in (scan or {}).get("findings", []):
        if f.get("resolution"):
            continue
        if f.get("fix"):
            k = memory.key(f["fix"])
            if k in seen:
                continue
            seen.add(k)
            dec = (f.get("decision") or {}).get("decision")
            if k in live:
                running += 1
            elif f.get("last_attempt") or dec in ("human", "manual"):
                needs_manual += 1
            else:
                agent += 1
        elif f["severity"] != "info":
            needs_manual += 1
    fixed = auto + approved + len(manual)
    left = agent + needs_manual + running
    return {"auto": auto, "approved": approved, "manual": len(manual),
            "manual_confirmed": sum(1 for r in manual if r.get("confirmed")),
            "dismissed": sum(1 for r in res if r.get("status") in ("false_positive", "accepted")),
            "agent": agent, "needs_manual": needs_manual, "running": running,
            "fixed": fixed, "open": left, "percent": round(fixed / (fixed + left) * 100) if fixed + left else None}


def site_summary(site: dict) -> dict:
    sid = site["id"]
    scan = db.get("scans", site["last_scan_id"]) if site.get("last_scan_id") else None
    fixes = db.find("fixes", sid, limit=300)
    checks = db.find("checks", sid, limit=24 * 4 * 30)
    month = time.time() - 30 * 86400
    recent = [c for c in checks if c["created"] >= month]
    up = sum(1 for c in recent if c["ok"])
    return {
        "site": public_site(site),
        "scan": scan,
        "approvals": [f for f in fixes if f["status"] == "awaiting_approval"],
        "fixes": [f for f in fixes if f["status"] in ("verified", "rolled_back", "blocked", "failed", "running", "queued")],
        "uptime": round(up / len(recent) * 100, 2) if recent else None,
        "checks_passed": up, "checks_total": len(recent),
        "checks_24h": [{"t": c["created"], "ok": c["ok"], "ms": c.get("ms"), "detail": c.get("detail")}
                       for c in checks if c["created"] >= time.time() - 86400][::-1],
        "history": [{"t": s["created"], "score": (s.get("score") or {}).get("overall"),
                     "lcp": (s.get("metrics") or {}).get("lcp_mobile_ms")}
                    for s in db.find("scans", sid, limit=12) if s.get("status") == "done"][::-1],
        "events": db.find("events", sid, limit=40),
        "incidents": db.find("incidents", sid, limit=20),
    }
