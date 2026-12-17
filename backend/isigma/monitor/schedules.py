"""Scheduled health reports: run a full health check daily, weekly or monthly at a chosen time and
email the PDF report to a list of addresses.

A site's schedule is stored on the site as `report_schedule`:
    {"enabled": true, "frequency": "weekly", "weekday": 0, "day": 1, "time": "09:00",
     "timezone": "Asia/Kolkata", "emails": ["owner@shop.com"], "next_run": 1765..., "last": {...}}

The monitor loop calls `tick()` every minute. A due schedule runs in the background (so one slow site never
delays the others): health check → PDF → email. When the email fails it is retried 3 times, 10 minutes apart,
without running the check again. Every delivery is stored in the `deliveries` collection.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime, timedelta

from .. import db, services
from ..config import settings
from ..reports import builder, export

log = logging.getLogger("isigma.schedules")

FREQUENCIES = ("daily", "weekly", "monthly")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
EMAIL = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")
RETRY_SECONDS, MAX_ATTEMPTS = 600, 3
_active: set[str] = set()


def _tz(name: str | None):
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name) if name else None
    except Exception:
        return None  # unknown zone: the server's local time


def normalize(body: dict, current: dict | None = None) -> dict:
    """Validate a schedule sent by the dashboard. Raises ValueError with a plain message."""
    s = {**(current or {})}
    freq = body.get("frequency", s.get("frequency", "weekly"))
    if freq not in FREQUENCIES:
        raise ValueError("Choose daily, weekly or monthly")
    hhmm = str(body.get("time", s.get("time", "09:00"))).strip()
    if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", hhmm):
        raise ValueError("Time must look like 09:00")
    weekday = int(body.get("weekday", s.get("weekday", 0)))
    day = int(body.get("day", s.get("day", 1)))
    if not 0 <= weekday <= 6:
        raise ValueError("Pick a day of the week")
    if not 1 <= day <= 28:
        raise ValueError("Pick a day of the month between 1 and 28 (so it exists in every month)")
    raw = body.get("emails", s.get("emails", []))
    emails = [x.strip().lower() for x in (raw if isinstance(raw, list) else re.split(r"[\s,;]+", str(raw))) if x.strip()]
    bad = [x for x in emails if not EMAIL.match(x)]
    if bad:
        raise ValueError("Not an email address: " + ", ".join(bad[:3]))
    emails = list(dict.fromkeys(emails))[:20]
    enabled = bool(body.get("enabled", s.get("enabled", True)))
    if enabled and not emails:
        raise ValueError("Add at least one email address to send the report to")
    tz = str(body.get("timezone", s.get("timezone", "")) or "")[:64]
    s.update(enabled=enabled, frequency=freq, time=f"{int(hhmm.split(':')[0]):02d}:{hhmm.split(':')[1]}",
             weekday=weekday, day=day, emails=emails, timezone=tz if _tz(tz) else "")
    s["next_run"] = next_run(s, time.time()) if enabled else None
    return s


def next_run(s: dict, after: float) -> float:
    """The first moment after `after` that matches the schedule, in the schedule's time zone."""
    tz = _tz(s.get("timezone"))
    now = datetime.fromtimestamp(after, tz) if tz else datetime.fromtimestamp(after)
    h, m = (int(x) for x in s.get("time", "09:00").split(":"))
    cand = now.replace(hour=h, minute=m, second=0, microsecond=0)
    freq = s.get("frequency", "weekly")
    for _ in range(400):
        ok = (freq == "daily" or (freq == "weekly" and cand.weekday() == int(s.get("weekday", 0)))
              or (freq == "monthly" and cand.day == int(s.get("day", 1))))
        if ok and cand.timestamp() > after:
            return cand.timestamp()
        cand = cand + timedelta(days=1)
        cand = cand.replace(hour=h, minute=m)
    return after + 86400


def describe(s: dict) -> str:
    """'Every Monday at 09:00' / 'Every day at 18:30' / 'On the 1st of every month at 09:00'."""
    if not s or not s.get("frequency"):
        return "Not scheduled"
    t = s.get("time", "09:00")
    if s["frequency"] == "daily":
        txt = f"Every day at {t}"
    elif s["frequency"] == "weekly":
        txt = f"Every {WEEKDAYS[int(s.get('weekday', 0))]} at {t}"
    else:
        d = int(s.get("day", 1))
        suf = "th" if 10 <= d % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(d % 10, "th")
        txt = f"On the {d}{suf} of every month at {t}"
    return txt + (f" ({s['timezone']})" if s.get("timezone") else "")


async def _wait_for_scan(scan_id: str, timeout: float = 900) -> dict | None:
    task = services._running.get(scan_id)
    if task:
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout)
        except asyncio.TimeoutError:
            return None
    return db.get("scans", scan_id)


async def _deliver(site: dict, scan: dict, emails: list[str], label: str) -> None:
    site = db.get("sites", site["id"]) or site
    services.enrich(scan, site)
    b = export.branding()
    meta = builder.report_meta(scan, site) if scan.get("reachable", True) else {"label": "", "report_id": ""}
    from urllib.parse import urlparse
    host = urlparse(scan["url"]).hostname or "site"
    data = await export.pdf(builder.health_report(scan, site, b),
                            f"{host} · Health report {meta['label']} · {meta['report_id']} · iSigma")
    g = (scan.get("grades") or {}).get("grade") or {}
    subject = (f"{site['name']}: health report {meta['label']} · grade {g.get('letter', '–')} ({scan['score']['overall']}/100)"
               if scan.get("reachable", True) and scan.get("score") else f"{site['name']}: we could not check the site")
    dash = f"{settings.public_url}/app#/site/{site['id']}/report" if settings.public_url else ""
    html = export.report_email_html(site["name"], site["url"], scan, b, label, dash)
    fname = f"health-report-{host}-{meta['label'] or 'check'}-{time.strftime('%Y-%m-%d')}.pdf"
    await asyncio.to_thread(export.send_mail, emails, subject, html, [(fname, data, "application/pdf")])


async def run(site_id: str, trigger: str = "schedule", emails: list[str] | None = None, scan_id: str | None = None,
              attempt: int = 1, delivery_id: str | None = None) -> dict:
    """Health check (unless `scan_id` is given) → PDF → email. Returns the delivery record."""
    site = db.get("sites", site_id)
    if not site:
        return {}
    sch = site.get("report_schedule") or {}
    to = emails or sch.get("emails") or []
    rec = db.get("deliveries", delivery_id) if delivery_id else None
    rec = rec or {"id": db.new_id("dl_"), "site_id": site_id, "trigger": trigger, "to": to, "status": "running",
                  "step": "Running the health check", "attempts": 0, "label": describe(sch) if trigger == "schedule" else "Sent now"}
    rec.update(status="running", attempts=attempt, error=None)
    db.put("deliveries", rec)
    _active.add(site_id)
    try:
        if not scan_id:
            scan = await services.start_scan(site, site["url"], deep=True, autopilot=site.get("autonomy") == "autopilot")
            rec.update(scan_id=scan["id"])
            db.put("deliveries", rec)
            done = await _wait_for_scan(scan["id"])
            if not done or done.get("status") != "done":
                raise RuntimeError((done or {}).get("error") or "The health check did not finish")
            scan_id = scan["id"]
        scan = db.get("scans", scan_id)
        rec.update(scan_id=scan_id, step="Creating the PDF and sending the email",
                   score=(scan.get("score") or {}).get("overall") if scan.get("reachable", True) else None)
        db.put("deliveries", rec)
        await _deliver(site, scan, to, rec["label"])
        rec.update(status="sent", step="Sent", sent=time.time())
        db.log_event(site_id, f"Health report emailed to {', '.join(to)}", "ok")
    except Exception as e:
        msg = f"{e}"[:300] or type(e).__name__
        retry = bool(scan_id) and attempt < MAX_ATTEMPTS and "not set up" not in msg
        rec.update(status="retrying" if retry else "failed", error=msg,
                   retry_at=time.time() + RETRY_SECONDS if retry else None, step="Waiting to retry" if retry else "Failed")
        log.warning("scheduled report for %s failed (attempt %s): %s", site.get("url"), attempt, msg)
        db.log_event(site_id, f"Scheduled report not sent: {msg}" + (" (will retry in 10 minutes)" if retry else ""), "warn")
    finally:
        _active.discard(site_id)
        db.put("deliveries", rec)
        s2 = db.get("sites", site_id)
        if s2 and s2.get("report_schedule") and trigger == "schedule":
            s2["report_schedule"]["last"] = {k: rec.get(k) for k in ("id", "status", "error", "sent", "score", "scan_id")} | {"time": time.time()}
            db.put("sites", s2)
    return rec


def _spawn(coro) -> None:
    t = asyncio.create_task(coro)
    t.add_done_callback(lambda x: not x.cancelled() and x.exception() and log.error("schedule task failed: %s", x.exception()))


async def tick(now: float | None = None) -> list[str]:
    """Start every due schedule and every due retry. Returns the site ids started (for tests)."""
    now = now or time.time()
    started = []
    for site in db.find("sites", limit=1000):
        s = site.get("report_schedule") or {}
        if not s.get("enabled") or site["id"] in _active or site.get("paused"):
            continue
        if not s.get("next_run"):
            s["next_run"] = next_run(s, now)
            db.update("sites", site["id"], report_schedule=s)
            continue
        if now >= s["next_run"]:
            s["next_run"] = next_run(s, now)  # set first, so a restart in the middle never sends twice
            db.update("sites", site["id"], report_schedule=s)
            _active.add(site["id"])
            _spawn(run(site["id"]))
            started.append(site["id"])
    for d in db.find("deliveries", limit=100, since=now - 86400):
        if d.get("status") == "retrying" and (d.get("retry_at") or 0) <= now and d["site_id"] not in _active:
            _active.add(d["site_id"])
            _spawn(run(d["site_id"], d.get("trigger", "schedule"), d.get("to"), d.get("scan_id"), d.get("attempts", 1) + 1, d["id"]))
            started.append(d["site_id"])
    return started
