"""24/7 monitor running inside the API process.

Every minute it looks for sites that are due:
  * Uptime and key-page check (default every 15 minutes): status, PHP fatal errors,
    broken CSS/JS. Each result is stored, which powers the uptime grid.
  * When a check fails twice in a row → incident. If the Connector reports a recent
    plugin/theme change (by us, the host's auto-updates or a person) and the site is
    on Autopilot, the agent restores the previous version, verifies, and writes a receipt.
  * Full health check (default every 24 hours), followed by Autopilot fixes.
  * Scheduled health reports: daily / weekly / monthly at a set time, emailed as a PDF (schedules.py).
"""
from __future__ import annotations

import asyncio
import logging
import time

from .. import db, services
from ..agent import fixer, verifier
from ..connector.client import for_site
from . import alerts, schedules
from ..reports import builder, export, monthly

log = logging.getLogger("isigma.monitor")


async def internet_ok() -> bool:
    """Can this iSigma machine reach the internet at all? (A sleeping laptop is not a site outage.)"""
    import httpx
    for url in ("https://www.google.com/generate_204", "https://1.1.1.1/", "https://www.cloudflare.com/cdn-cgi/trace"):
        try:
            async with httpx.AsyncClient(timeout=8) as c:
                r = await c.get(url)
            if r.status_code < 500:
                return True
        except Exception:
            continue
    return False


async def check_site(site: dict) -> dict | None:
    """Returns the stored check, or None when the monitor itself is offline (nothing is recorded)."""
    snap = await verifier.snapshot(site, browser=False)
    if any(p["status"] == 0 for p in snap["pages"].values()) and not await internet_ok():
        log.warning("monitor is offline; skipping the check for %s", site.get("url"))
        return None
    bad = []
    for u, p in snap["pages"].items():
        if not (0 < p["status"] < 400):
            bad.append(f"{u} → HTTP {p['status'] or p['error']}")
        elif p["fatal"]:
            bad.append(f"{u} shows a critical error message")
        elif p["failed_assets"]:
            bad.append(f"{u}: {len(p['failed_assets'])} CSS/JS files fail")
        elif p.get("keyword_ok") is False:
            bad.append(f"{u}: the text “{site.get('keyword')}” is missing (page content changed or defaced)")
    ms = max((p["ms"] for p in snap["pages"].values()), default=0)
    return db.put("checks", {"id": db.new_id("ck_"), "site_id": site["id"], "ok": not bad, "ms": ms,
                             "detail": "; ".join(bad)[:400]})


async def handle_incident(site: dict, check: dict) -> None:
    open_inc = [i for i in db.find("incidents", site["id"], limit=5) if i["status"] == "open"]
    if open_inc:
        return
    inc = db.put("incidents", {"id": db.new_id("inc_"), "site_id": site["id"], "status": "open",
                               "detail": check["detail"], "opened": time.time()})
    db.log_event(site["id"], f"Incident: {check['detail']}", "bad", incident_id=inc["id"])
    await alerts.notify(site, "Site is DOWN or broken", [check["detail"]], "bad")
    conn = for_site(site)
    if not conn:
        return
    try:
        changes = await conn.changes(since=time.time() - 6 * 3600)
    except Exception as e:
        db.log_event(site["id"], f"Could not reach the Connector during the incident: {e}", "warn")
        return
    candidates = [c for c in changes if c.get("restore_point")]
    if not candidates:
        inc.update(diagnosis="No recent plugin, theme or core change; likely hosting or an outside service.")
        db.put("incidents", inc)
        return
    last = max(candidates, key=lambda c: c.get("time", 0))
    inc["diagnosis"] = (f"{last.get('label')} changed at {time.strftime('%H:%M', time.localtime(last.get('time', 0)))}, "
                        f"shortly before the failure. Likely cause. Confidence: high.")
    db.put("incidents", inc)
    if site.get("autonomy") == "autopilot":
        fx = await fixer.rollback_change(site, last, f"{check['detail']} after {last.get('label')}")
        inc.update(status="resolved" if fx["status"] == "verified" else "open", fix_id=fx["id"],
                   resolved=time.time() if fx["status"] == "verified" else None)
        db.put("incidents", inc)
    else:
        await fixer.request(site, {"id": f"incident.{last['restore_point']}", "title": f"Restore {last.get('label')}",
                                   "category": "ui", "severity": "critical", "impact": check["detail"],
                                   "fix": {"playbook": "rollback", "params": {"restore_point": last["restore_point"],
                                                                              "label": last.get("label")}}})


async def monthly_reports(site: dict) -> None:
    """In the first days of a month, create last month's report once and email it if configured."""
    if time.localtime().tm_mday > 3:
        return
    month = monthly.previous_month()
    if db.get("reports", f"rep_{site['id']}_{month}"):
        return
    rep = monthly.generate(site, month)
    if site.get("contact_email") and export.mail_enabled():
        try:
            b = export.branding()
            html = builder.monthly_report(rep, site, b)
            data = await export.pdf(html)
            await asyncio.to_thread(export.send_mail, site["contact_email"], f"{site['name']}: website report for {rep['month_label']}",
                                    export.email_summary_html(f"{site['name']} · {rep['month_label']}",
                                                              [f"{rep['fixes']['verified']} verified fixes",
                                                               f"Uptime {rep['uptime']['percent']}%"], b),
                                    [(f"monthly-report-{month}.pdf", data, "application/pdf")])
            rep["emailed_to"] = site["contact_email"]
            db.put("reports", rep)
        except Exception:
            log.exception("could not email the monthly report for %s", site.get("url"))


async def tick() -> None:
    now = time.time()
    try:
        await schedules.tick(now)  # scheduled health reports by email (run in the background)
    except Exception:
        log.exception("report schedules failed")
    for site in db.find("sites", limit=1000):
        if site.get("paused"):
            continue  # paused from All sites: no monitoring, automatic checks or monthly report until resumed
        try:
            await monthly_reports(site)
            if site.get("monitor_minutes") and now - site.get("last_check", 0) >= site["monitor_minutes"] * 60:
                db.update("sites", site["id"], last_check=now)
                ck = await check_site(site)
                if ck is None:
                    continue
                prev = db.find("checks", site["id"], limit=2)
                if not ck["ok"] and len(prev) == 2 and not prev[1]["ok"]:
                    await handle_incident(site, ck)
                elif ck["ok"]:
                    for inc in db.find("incidents", site["id"], limit=5):
                        if inc["status"] == "open":
                            db.update("incidents", inc["id"], status="resolved", resolved=now)
                            await alerts.notify(site, "Site is back UP",
                                                [f"Down for about {round((now - inc['created']) / 60)} minutes"], "ok")
            if site.get("scan_hours") and now - site.get("last_scan", 0) >= site["scan_hours"] * 3600:
                db.update("sites", site["id"], last_scan=now)
                await services.start_scan(site, site["url"], deep=True,
                                          autopilot=site.get("autonomy") == "autopilot")
        except Exception:
            log.exception("monitor error for %s", site.get("url"))


async def loop(stop: asyncio.Event) -> None:
    await asyncio.sleep(5)
    while not stop.is_set():
        await tick()
        try:
            await asyncio.wait_for(stop.wait(), timeout=60)
        except asyncio.TimeoutError:
            pass
