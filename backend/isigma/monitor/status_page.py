"""Public status page (like UptimeRobot status pages): /status/<site id>.

Shows current status, uptime for 24 h / 7 d / 30 d / 90 d, a 90-day bar per day,
average response time and recent incidents. Only enabled when the site's
"Public status page" setting is on. No internal details are exposed.
"""
from __future__ import annotations

import time
from datetime import datetime
from html import escape

from .. import db
from ..reports import export


def _pct(checks: list[dict]) -> float | None:
    return round(sum(c["ok"] for c in checks) / len(checks) * 100, 2) if checks else None


def render(site: dict) -> str:
    b = export.branding()
    now = time.time()
    checks = db.find("checks", site["id"], limit=24 * 60 * 90)
    last = checks[0] if checks else None
    windows = {"24 hours": 1, "7 days": 7, "30 days": 30, "90 days": 90}
    up = {k: _pct([c for c in checks if c["created"] >= now - d * 86400]) for k, d in windows.items()}
    days = []
    for i in range(89, -1, -1):
        start = datetime.fromtimestamp(now - i * 86400).replace(hour=0, minute=0, second=0).timestamp()
        day = [c for c in checks if start <= c["created"] < start + 86400]
        p = _pct(day)
        color = "#e4e7ee" if p is None else "#12704e" if p >= 99.5 else "#e9a25b" if p >= 95 else "#d9480f"
        days.append(f'<i title="{datetime.fromtimestamp(start).strftime("%d %b")}: {"no data" if p is None else str(p) + "%"}" style="background:{color}"></i>')
    rt = [c["ms"] for c in checks[:96] if c.get("ms") and c["ok"]]
    avg = round(sum(rt) / len(rt)) if rt else None
    incidents = db.find("incidents", site["id"], limit=10)
    status_ok = bool(last and last["ok"])
    inc_rows = "".join(
        f'<tr><td>{datetime.fromtimestamp(i["created"]).strftime("%d %b %Y %H:%M")}</td>'
        f'<td>{"Resolved" if i.get("status") == "resolved" else "Ongoing"}</td>'
        f'<td>{round(((i.get("resolved") or now) - i["created"]) / 60)} min</td></tr>' for i in incidents) \
        or '<tr><td colspan="3" style="color:#6b7280">No incidents.</td></tr>'
    cards = "".join(f'<div class="c"><span>{k}</span><b>{"–" if v is None else str(v) + "%"}</b></div>' for k, v in up.items())
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="60"><title>{escape(site['name'])} status</title>
<style>body{{margin:0;font:15px/1.5 Inter,Segoe UI,system-ui,sans-serif;background:#f4f5f8;color:#111827}}
.w{{max-width:860px;margin:0 auto;padding:36px 20px}} .card{{background:#fff;border:1px solid #e4e7ee;border-radius:14px;padding:22px;margin-top:16px}}
.st{{display:flex;align-items:center;gap:12px;font-size:22px;font-weight:700}} .dot{{width:14px;height:14px;border-radius:50%}}
.g{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}} .c{{background:#fff;border:1px solid #e4e7ee;border-radius:12px;padding:14px}}
.c span{{color:#6b7280;font-size:13px}} .c b{{display:block;font-size:22px}}
.bars{{display:flex;gap:2px;height:38px;margin-top:12px}} .bars i{{flex:1;border-radius:3px}}
table{{width:100%;border-collapse:collapse}} td{{padding:8px 4px;border-bottom:1px solid #eef0f4;font-size:14px}}
.top{{display:flex;justify-content:space-between;align-items:center}} small{{color:#6b7280}}
@media(max-width:600px){{.g{{grid-template-columns:repeat(2,1fr)}}}}</style></head><body><div class="w">
<div class="top"><b>{escape(b['company'])} · Status</b><small>Updated {datetime.fromtimestamp(last['created']).strftime('%d %b %H:%M') if last else 'never'}</small></div>
<div class="card"><div class="st"><span class="dot" style="background:{'#16a34a' if status_ok else '#dc2626'}"></span>
{escape(site['name'])} is {'up' if status_ok else 'having problems' if last else 'not monitored yet'}</div>
<small>{escape(site['url'])} · checked every {site.get('monitor_minutes', 15)} min{f' · average response {avg} ms' if avg else ''}</small></div>
<div class="g" style="margin-top:16px">{cards}</div>
<div class="card"><div class="top"><b>Last 90 days</b><small>green = up · orange = partial · red = down · grey = no data</small></div><div class="bars">{''.join(days)}</div></div>
<div class="card"><b>Recent incidents</b><table>{inc_rows}</table></div>
<p style="text-align:center"><small>Monitored by {escape(b['company'])}</small></p></div></body></html>"""
