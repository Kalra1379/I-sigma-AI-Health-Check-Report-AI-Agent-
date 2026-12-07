"""Alerts (like UptimeRobot / Wordfence notifications): email and webhook.

Webhook payloads carry both "text" (Slack, Google Chat, Mattermost) and "content" (Discord),
so one URL field works for the common chat tools.

Sent when: a site goes down / comes back, a health check finds a NEW critical issue
(malware, blacklist, certificate about to expire…), or a fix is rolled back.
"""
from __future__ import annotations

import asyncio
import logging

import httpx

from .. import db
from ..reports import export

log = logging.getLogger("isigma.alerts")


async def notify(site: dict, subject: str, lines: list[str], level: str = "warn") -> None:
    icon = {"bad": "🔴", "warn": "🟠", "ok": "🟢"}.get(level, "🔵")
    text = f"{icon} {site['name']}: {subject}\n" + "\n".join(f"• {x}" for x in lines) + f"\n{site['url']}"
    sent = []
    hook = (site.get("alert_webhook") or "").strip()
    if hook.startswith("https://"):
        try:
            async with httpx.AsyncClient(timeout=10) as c:
                await c.post(hook, json={"text": text, "content": text[:1900]})
            sent.append("webhook")
        except Exception as e:
            log.warning("webhook alert failed: %s", e)
    to = (site.get("alert_email") or site.get("contact_email") or "").strip()
    if to and export.mail_enabled():
        try:
            b = export.branding()
            await asyncio.to_thread(export.send_mail, to, f"{icon} {site['name']}: {subject}",
                                    export.email_summary_html(subject, lines + [site["url"]], b))
            sent.append("email")
        except Exception as e:
            log.warning("email alert failed: %s", e)
    db.log_event(site["id"], f"Alert: {subject}" + (f" (sent by {', '.join(sent)})" if sent else " (no alert channel set)"),
                 level if level in ("ok", "warn", "bad") else "warn")


async def new_critical_findings(site: dict, scan: dict, previous: dict | None) -> None:
    before = {f["id"] for f in (previous or {}).get("findings", [])}
    new = [f for f in scan.get("findings", []) if f["severity"] == "critical" and f["id"] not in before]
    if new:
        await notify(site, f"{len(new)} new critical issue{'s' if len(new) > 1 else ''} found",
                     [f"{f['title']}: {f['action']}" for f in new[:5]], "bad")
