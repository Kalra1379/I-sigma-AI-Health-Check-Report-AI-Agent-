"""Professional, self-contained report documents (HTML that prints to A4 PDF).

  health_report(scan, site, branding)    one health check: grade, category grades, checklist,
                                          Core Web Vitals, top issues, every issue by category,
                                          plugins/themes, quick wins, method
  monthly_report(rep, site, branding)    the monthly care report

All CSS is inline and screenshots are embedded, so the HTML file works offline and the
PDF needs nothing else.
"""
from __future__ import annotations

import base64
import re
import time
from datetime import datetime
from html import escape
from urllib.parse import urlparse

from .. import db
from ..config import settings
from ..scanner.findings import CATEGORIES
from . import grading

CAT_ORDER = ["security", "malware", "updates", "ui", "performance", "seo", "accessibility", "email"]
CAT_TEXT = {
    "security": "Known flaws, exposed files, encryption, logins and server settings.",
    "malware": "Injected code, web shells, modified core and plugin files, spam, cloaking and blacklists.",
    "updates": "WordPress core, plugins and themes: outdated, abandoned and unused components (packages).",
    "ui": "What visitors see: broken stylesheets and scripts, JavaScript errors, broken images, phone layout.",
    "performance": "Loading speed on phones and desktops, Core Web Vitals, images, caching.",
    "seo": "How easily Google can find, understand and show the site.",
    "accessibility": "Whether people with disabilities can use the site (WCAG 2.1 AA).",
    "email": "Whether order and contact emails reach the inbox, and the domain's health.",
}
SEV_LABEL = {"P1": "Critical", "P2": "High", "P3": "Medium", "P4": "Low"}
DECISION_TEXT = {"auto": "Fixed automatically by the agent", "approval": "Agent fixes after your approval",
                 "report": "Agent can fix once WordPress is connected", "human": "Expert task", "manual": "Needs you (hosting / DNS)",
                 "resolved": "Resolved by the owner (false positive or accepted risk, not counted in the score)"}


def e(x) -> str:
    return escape(str(x if x is not None else ""))


def _date(t: float | None) -> str:
    return datetime.fromtimestamp(t or time.time()).strftime("%d %B %Y")


def _img(url: str | None) -> str:
    """Embed a /media/screenshots/... image as a data URI."""
    if not url or not url.startswith("/media/screenshots/"):
        return ""
    p = settings.data_dir / "screenshots" / url.rsplit("/", 1)[-1]
    if not p.exists():
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode()


def _gcol(letter: str) -> str:
    return {"A": "#12704e", "B": "#2f7d32", "C": "#b45309", "D": "#c2410c", "F": "#b42318"}.get(letter, "#6b7280")


def _gbg(letter: str) -> str:
    return {"A": "#e3f3ec", "B": "#e9f5e3", "C": "#fdf0e1", "D": "#fde9dc", "F": "#fde8e6"}.get(letter, "#eceef2")


def _badge(letter: str, size: int = 54) -> str:
    return (f'<span class="badge" style="width:{size}px;height:{size}px;font-size:{int(size * .52)}px;'
            f'color:{_gcol(letter)};background:{_gbg(letter)}">{e(letter)}</span>')


CSS = """
@page { size: A4; margin: 14mm 13mm 16mm; }
* { box-sizing: border-box; }
body { margin: 0; font: 10.5pt/1.5 Inter, "Segoe UI", system-ui, -apple-system, sans-serif; color: #111827; background: #fff; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.wrap { max-width: 900px; margin: 0 auto; padding: 28px 24px 40px; }
h1, h2, h3 { font-family: "Space Grotesk", Inter, sans-serif; margin: 0; letter-spacing: -.01em; }
h1 { font-size: 26pt; line-height: 1.15; } h2 { font-size: 15pt; margin: 26px 0 10px; } h3 { font-size: 11.5pt; }
.mut { color: #6b7280; } .small { font-size: 9pt; } .label { font-size: 7.5pt; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: #6b7280; }
.brand { display: flex; align-items: center; gap: 10px; }
.logo { width: 34px; height: 34px; border-radius: 9px; display: grid; place-items: center; color: #fff; font-weight: 700; font-size: 16pt; }
.logo img { max-width: 100%; max-height: 100%; }
.top { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #e4e7ee; padding-bottom: 14px; }
.cover { display: grid; grid-template-columns: 1fr auto; gap: 28px; align-items: center; padding: 26px 0 8px; }
.cover p { font-size: 11.5pt; color: #374151; margin: 10px 0 0; }
.big-grade { text-align: center; } .big-grade .badge { border-radius: 22px; }
.badge { display: inline-grid; place-items: center; border-radius: 12px; font-family: "Space Grotesk", Inter, sans-serif; font-weight: 700; flex-shrink: 0; }
.card { border: 1px solid #e4e7ee; border-radius: 12px; padding: 14px 16px; break-inside: avoid; }
.grid { display: grid; gap: 10px; } .g2 { grid-template-columns: 1fr 1fr; } .g3 { grid-template-columns: repeat(3, 1fr); } .g4 { grid-template-columns: repeat(4, 1fr); }
.cat { display: flex; gap: 12px; align-items: center; }
.bar { height: 6px; background: #eceef2; border-radius: 9px; overflow: hidden; margin-top: 6px; } .bar div { height: 100%; border-radius: 9px; }
table { width: 100%; border-collapse: collapse; font-size: 9.5pt; }
th { text-align: left; font-size: 7.5pt; letter-spacing: .07em; text-transform: uppercase; color: #6b7280; padding: 7px 6px; border-bottom: 1px solid #e4e7ee; }
td { padding: 7px 6px; border-bottom: 1px solid #f0f1f4; vertical-align: top; }
tr { break-inside: avoid; }
.pri { display: inline-block; font-size: 7.5pt; font-weight: 700; padding: 2px 7px; border-radius: 5px; white-space: nowrap; }
.P1 { background: #fde8e6; color: #b42318; } .P2 { background: #fdf0e1; color: #b45309; } .P3 { background: #eceef2; color: #374151; } .P4 { background: #eef2fe; color: #2346d8; }
.pill { display: inline-block; font-size: 8pt; font-weight: 600; padding: 2px 8px; border-radius: 99px; background: #eceef2; color: #374151; }
.good { background: #e3f3ec; color: #12704e; } .ni { background: #fdf0e1; color: #b45309; } .poor { background: #fde8e6; color: #b42318; }
.issue { border: 1px solid #e4e7ee; border-radius: 12px; padding: 14px 16px; margin-bottom: 10px; break-inside: avoid; }
.issue .cols { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; margin-top: 8px; }
.issue p { margin: 3px 0 0; color: #374151; font-size: 9.5pt; } .issue h3 { font-size: 11pt; } .issue .cols { gap: 14px; margin-top: 6px; }
.check { display: flex; gap: 8px; align-items: baseline; font-size: 9.5pt; padding: 2px 0; }
.meta { display: grid; grid-template-columns: repeat(6, 1fr); gap: 0; border: 1px solid #e3e8f0; border-radius: 12px; margin: 12px 0 0; overflow: hidden; }
.meta div { padding: 8px 10px; border-right: 1px solid #e3e8f0; } .meta div:last-child { border-right: 0; }
.meta span { display: block; font-size: 7pt; letter-spacing: .08em; text-transform: uppercase; color: #64748b; font-weight: 700; }
.meta b { display: block; font-size: 8.5pt; margin-top: 2px; word-break: break-word; }
.toc2 { margin-top: 12px; } .toc2 ol { columns: 3; margin: 6px 0 0; padding-left: 18px; font-size: 9pt; color: #334155; } .toc2 li { margin: 2px 0; break-inside: avoid; }
.ok { color: #12704e; font-weight: 700; } .no { color: #b42318; font-weight: 700; } .na { color: #9aa1ad; } .bad { color: #b42318; font-weight: 700; } .mid { color: #b45309; font-weight: 700; }
.shots { display: grid; grid-template-columns: 3fr 1fr; gap: 10px; align-items: start; }
.shots img { width: 100%; height: 220px; object-fit: cover; object-position: top; border: 1px solid #e4e7ee; border-radius: 8px; display: block; }
.shots { break-inside: avoid; }
.detail { font-family: Consolas, monospace; font-size: 8pt; color: #4b5563; word-break: break-all; margin-top: 4px; }
.cta { background: #eef2fe; border: 1px solid #d4defb; border-radius: 12px; padding: 16px 18px; break-inside: avoid; }
.pb { break-before: page; }
.foot { margin-top: 30px; border-top: 1px solid #e4e7ee; padding-top: 10px; font-size: 8.5pt; color: #6b7280; display: flex; justify-content: space-between; }
.band { margin: 16px -24px 0; padding: 26px 30px; background: linear-gradient(135deg, #0b1b33 0%, #12315c 60%, #1f6fb2 100%); color: #fff; border-radius: 0 0 18px 18px; display: grid; grid-template-columns: 1fr auto; gap: 26px; align-items: center; }
.band h1 { color: #fff; } .band p { color: #d6e2f5; font-size: 11pt; margin: 10px 0 0; } .band .label { color: #9fb8dd; }
.band .big-grade { background: #fff; border-radius: 22px; padding: 14px 18px; color: #111827; }
.logo.img { background: #fff !important; border: 1px solid #e4e7ee; padding: 2px; }
.dist { display: grid; grid-template-columns: 90px 1fr 34px; gap: 8px; align-items: center; font-size: 9pt; margin: 5px 0; }
.dist .track { height: 10px; background: #eef0f4; border-radius: 9px; overflow: hidden; } .dist .track div { height: 100%; border-radius: 9px; }
.stackbar { display: flex; height: 14px; border-radius: 9px; overflow: hidden; margin: 8px 0 6px; background: #eef0f4; }
.legend { display: flex; gap: 14px; flex-wrap: wrap; font-size: 8.5pt; color: #4b5563; } .legend i { display: inline-block; width: 9px; height: 9px; border-radius: 3px; margin-right: 5px; }
.toc { columns: 2; font-size: 9.5pt; color: #374151; } .toc div { padding: 2px 0; }
.kpi b { display: block; font: 700 20pt "Space Grotesk", Inter, sans-serif; margin-top: 2px; }
.delta-up { color: #12704e; font-weight: 600; } .delta-down { color: #b42318; font-weight: 600; }
.ihead { display: flex; gap: 12px; align-items: flex-start; } .inum { width: 26px; height: 26px; border-radius: 8px; background: #0b1b33; color: #fff; display: grid; place-items: center; font-weight: 700; font-size: 10pt; flex-shrink: 0; }
.evid { font-family: Consolas, monospace; font-size: 8pt; color: #334155; background: #f6f8fb; border: 1px solid #e4e7ee; border-radius: 8px; padding: 7px 9px; margin-top: 4px; word-break: break-word; }
.plan { margin: 6px 0 0; padding-left: 20px; font-size: 9.5pt; } .plan li { margin: 3px 0; }
"""


def _head(title: str) -> str:
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{e(title)}</title><link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&family=Space+Grotesk:wght@600;700&display=swap" rel="stylesheet">'
            f'<style>{CSS}</style></head><body><div class="wrap">')


def _brandbar(b: dict, subtitle: str, right: str) -> str:
    logo = f'<img src="{e(b["logo_url"])}" alt="iSigma">' if b.get("logo_url") else "Σ"
    return (f'<div class="top"><div class="brand"><span class="logo {"img" if b.get("logo_url") else ""}" style="background:{e(b["accent"])}">{logo}</span>'
            f'<div><b>{e(b["company"])}</b><div class="small mut">{e(subtitle)}</div></div></div>'
            f'<div class="small mut" style="text-align:right">{right}</div></div>')


def _foot(b: dict, note: str) -> str:
    contact = " · ".join(x for x in (b.get("contact_email"), b.get("website")) if x)
    return (f'<div class="foot"><span>{e(b.get("footer_note") or note)}</span><span>{e(contact)}</span></div>'
            "</div></body></html>")


def _rating_cls(r: str | None) -> str:
    return {"good": "good", "needs improvement": "ni", "poor": "poor"}.get(r or "", "")


def _fmt_metric(m: dict) -> str:
    v = m["value"]
    if v is None:
        return "–"
    if m["unit"] == "ms":
        return f"{v / 1000:.1f} s" if v >= 1000 else f"{int(v)} ms"
    return f"{v}"


def _cwv_block(cwv: dict) -> str:
    rows = "".join(
        f'<tr><td><b>{e(m["name"])}</b><div class="small mut">{e(m["what"])}</div></td>'
        f'<td style="white-space:nowrap"><b>{_fmt_metric(m)}</b></td><td style="white-space:nowrap">{e(m["target"])}</td>'
        f'<td><span class="pill {_rating_cls(m["rating"])}">{e(m["rating"] or "not measured")}</span></td></tr>'
        for m in cwv["metrics"])
    verdict = ("<span class='pill good'>Passed</span>" if cwv["passed"] else
               "<span class='pill poor'>Not passed</span>" if cwv["passed"] is False else "<span class='pill'>Not measured</span>")
    return (f'<div class="card"><div style="display:flex;justify-content:space-between;align-items:center">'
            f'<h3>Core Web Vitals {verdict}</h3><span class="small mut">Source: {e(cwv["source"])}</span></div>'
            f'<table style="margin-top:8px"><tr><th>Metric</th><th>Result</th><th>Google target</th><th>Rating</th></tr>{rows}</table>'
            '<p class="small mut" style="margin:8px 0 0">Why it matters: Google uses Core Web Vitals as a ranking signal, and faster, '
            'stable pages keep more visitors. Each extra second on a phone loses a share of shoppers before they reach the cart or form.</p></div>')


def _speed_block(sp: dict | None) -> str:
    """GTmetrix-style speed summary: speed grade, Performance %, Structure %, page details."""
    if not sp:
        return ""
    if not sp.get("available"):
        return f'<div class="card small mut"><b>Speed grade:</b> not calculated. {e(sp.get("why") or "")}</div>'
    p = sp["page"]
    det = [("Fully loaded", f'{p["fully_loaded_ms"] / 1000:.1f} s' if p.get("fully_loaded_ms") else None),
           ("Server response", f'{p["ttfb_ms"]} ms' if p.get("ttfb_ms") else None),
           ("Page size", f'{p["page_bytes"] / 1048576:.2f} MB' if p.get("page_bytes") else None),
           ("Requests", p.get("requests")), ("Outside services", p.get("third_party"))]
    det_html = "".join(f'<td><div class="small mut">{k}</div><b>{e(v)}</b></td>' for k, v in det if v is not None)
    mrows = "".join(f'<tr><td><b>{e(m["name"])}</b><div class="small mut">{e(m["what"])}</div></td>'
                    f'<td><b>{_fmt_metric(m)}</b></td><td>{e(m["target"])}</td><td>{int(m["weight"] * 100)} %</td>'
                    f'<td><span class="pill {_rating_cls(m["rating"])}">{m["score"] if m["score"] is not None else "–"}</span></td></tr>'
                    for m in sp["metrics"])
    fails = sp["structure_checks"]["failed"]
    return (f'<div class="card"><table><tr><td style="width:120px;text-align:center">{_badge(sp["grade"]["letter"], 64)}'
            f'<div class="small mut">Speed grade</div></td>'
            f'<td><div class="small mut">Performance</div><b style="font-size:20pt">{sp["performance"]} %</b><div class="small mut">how fast it loads</div></td>'
            f'<td><div class="small mut">Structure</div><b style="font-size:20pt">{sp["structure"]} %</b><div class="small mut">'
            f'{sp["structure_checks"]["passed"]}/{sp["structure_checks"]["total"]} best practices</div></td></tr></table>'
            f'<p class="small mut" style="margin:6px 0">Speed grade = 70 % Performance + 30 % Structure (the method GTmetrix uses). '
            f'Performance source: {e(sp["source"])}. It does not change the overall health grade.</p>'
            f'<table><tr>{det_html}</tr></table>'
            f'<table style="margin-top:8px"><tr><th>Metric</th><th>Result</th><th>Good</th><th>Weight</th><th>Score</th></tr>{mrows}</table>'
            + (f'<p class="small" style="margin:8px 0 0"><b>Structure to improve:</b> {e("; ".join(fails))}</p>' if fails else "")
            + '</div>')


def _checklist_block(cl: dict) -> str:
    icon = {"pass": ("ok", "✓"), "fail": ("no", "✕"), "n/a": ("na", "–"), "unknown": ("na", "?")}

    def row(i: dict) -> str:
        cls, sym = icon[i["status"]]
        muted = ' class="na"' if i["status"] in ("n/a", "unknown") else ""
        extra = f" (not checked: {i.get('why') or 'needs the Connector'})" if i["status"] == "unknown" else ""
        return f'<div class="check"><span class="{cls}">{sym}</span><span{muted}>{e(i["label"])}{extra}</span></div>'

    cards = []
    for cat in CAT_ORDER:
        c = cl[cat]
        items = "".join(row(i) for i in c["items"])
        cards.append(f'<div class="card"><div style="display:flex;justify-content:space-between"><h3>{e(c["title"])}</h3>'
                     f'<b>{c["passed"]}/{c["total"]}</b></div><div style="margin-top:6px">{items}</div></div>')
    return f'<div class="grid g2">{"".join(cards)}</div>'


_NON_WP = {"v": False}  # set per report: sites that are not WordPress have no Connector, so a developer fixes them


def _who(f: dict) -> str:
    d = (f.get("decision") or {}).get("decision")
    if _NON_WP["v"] and d in ("report", "approval", "auto"):
        return "Your developer (exact fix included)"
    return DECISION_TEXT.get(d, "–")


def _finding_row(f: dict) -> str:
    detail = f'<div class="detail">{e(f["detail"][:300])}</div>' if f.get("detail") else ""
    effort = f'<br><span class="mut">{e(f["effort"])}</span>' if f.get("effort") else ""
    who = _who(f)
    return (f'<tr><td><span class="pri {f["priority"]}">{f["priority"]} · {SEV_LABEL[f["priority"]]}</span></td>'
            f'<td><b>{e(f["title"])}</b><div class="small" style="color:#374151">{e(f["impact"])}</div>'
            f'<div class="small"><b>Fix:</b> {e(f["action"])}</div>{detail}</td>'
            f'<td class="small">{e(who)}{effort}</td></tr>')


def _finding_rows(fs: list[dict]) -> str:
    return "".join(_finding_row(f) for f in fs)


def _components_block(wp: dict) -> str:
    if not wp or not wp.get("is_wp"):
        return ""
    rows = ""
    for p in wp.get("plugins", []):
        latest = p.get("update")
        status = "must-use" if p.get("must_use") else "active" if p.get("active", True) else "inactive (unused)"
        rows += (f'<tr><td><b>{e(p.get("name") or p["slug"])}</b><div class="small mut">{e(p["slug"])}</div></td>'
                 f'<td>{e(p.get("version") or "?")}</td><td>{e(latest or "–")}</td><td>{e(status)}</td></tr>')
    for t in wp.get("themes", []):
        rows += (f'<tr><td><b>Theme: {e(t.get("name") or t["stylesheet"])}</b></td><td>{e(t.get("version") or "?")}</td>'
                 f'<td>{e(t.get("update") or "–")}</td><td>{"active" if t.get("active") else "inactive (unused)"}</td></tr>')
    core = wp.get("core") or {}
    return (f'<h2>WordPress components</h2><p class="small mut">WordPress {e(core.get("version") or "?")}'
            f'{" · PHP " + e(wp["php"]) if wp.get("php") else ""} · '
            f'{"exact list from the iSigma Connector" if wp.get("source") == "connector" else "detected from the outside (inactive plugins are only visible with the Connector)"}</p>'
            f'<table><tr><th>Component</th><th>Installed</th><th>Update available</th><th>Status</th></tr>{rows}</table>')


PRI_COL = {"P1": "#b42318", "P2": "#d97706", "P3": "#6b7280", "P4": "#1f6fb2"}


def _executive(real: list[dict], g: dict) -> str:
    """Severity distribution and who fixes what: the page an owner or manager reads first."""
    n = max(1, len(real))
    dist = "".join(
        f'<div class="dist"><span><span class="pri {p}">{p}</span> {SEV_LABEL[p]}</span><div class="track">'
        f'<div style="width:{g["counts"][p] / n * 100:.0f}%;background:{PRI_COL[p]}"></div></div><b>{g["counts"][p]}</b></div>'
        for p in ("P1", "P2", "P3", "P4"))
    who = {"agent": 0, "approval": 0, "person": 0}
    for f in real:
        d = (f.get("decision") or {}).get("decision")
        who["agent" if d == "auto" else "approval" if d in ("approval", "report") else "person"] += 1
    cols = {"agent": "#12704e", "approval": "#1f6fb2", "person": "#d97706"}
    label = {"agent": "Agent fixes on its own", "approval": "Agent fixes after approval", "person": "Needs a person (host, DNS, expert)"}
    if _NON_WP["v"]:
        who = {"approval": who["agent"] + who["approval"], "person": who["person"]}
        label = {"approval": "Your developer: code or settings change", "person": "You or your host (DNS, hosting, content)"}
    seg = "".join(f'<div style="width:{who[k] / n * 100:.1f}%;background:{cols[k]}"></div>' for k in who if who[k])
    leg = "".join(f'<span><i style="background:{cols[k]}"></i>{label[k]}: <b>{who[k]}</b></span>' for k in who)
    auto_share = round((who.get("agent", 0) + who["approval"]) / n * 100) if real else 100
    if _NON_WP["v"]:
        return (f'<div class="grid g2" style="margin-top:10px"><div class="card"><h3>Issues by priority</h3>'
                f'<div style="margin-top:8px">{dist}</div></div>'
                f'<div class="card"><h3>Who fixes what</h3><div class="stackbar">{seg}</div><div class="legend">{leg}</div>'
                f'<p class="small" style="margin:10px 0 0">Every issue in this report says what it means for the business and the exact change to make, '
                f'so your developer or host can fix it without further research.</p></div></div>')
    return (f'<div class="grid g2" style="margin-top:10px"><div class="card"><h3>Issues by priority</h3>'
            f'<div style="margin-top:8px">{dist}</div></div>'
            f'<div class="card"><h3>Who fixes what</h3><div class="stackbar">{seg}</div><div class="legend">{leg}</div>'
            f'<p class="small" style="margin:10px 0 0"><b>{auto_share}%</b> of the issues can be fixed by the iSigma agent, each with a restore point, '
            f'a check of your key pages afterwards and automatic rollback.</p></div></div>')


def _agent_work(site: dict | None) -> str:
    """Proof of work: the last changes the agent made on this site, with their receipts."""
    if not site:
        return ""
    fixes = [f for f in db.find("fixes", site["id"], limit=200) if f["status"] in ("verified", "rolled_back", "undone")][:12]
    if not fixes:
        return ""
    pill = {"verified": ("good", "Verified"), "rolled_back": ("ni", "Rolled back safely"), "undone": ("", "Undone")}
    rows = "".join(f'<tr><td style="width:80px">{_date(f.get("finished") or f["created"])[:6]}</td><td>{e(f["change"])}'
                   f'<div class="small mut">{e(f["title"])}</div></td><td style="width:120px"><span class="pill {pill[f["status"]][0]}">'
                   f'{pill[f["status"]][1]}</span></td><td class="small mut" style="width:70px">{e(f.get("receipt_no") or "")}</td></tr>'
                   for f in fixes)
    return (f'<h2>Recent work by the agent</h2><p class="small mut" style="margin-top:-4px">Every change was backed up first and checked on '
            f'your key pages; anything that changed the site unexpectedly was rolled back automatically.</p>'
            f'<table><tr><th>Date</th><th>Change</th><th>Result</th><th>Receipt</th></tr>{rows}</table>')


def _unreachable_report(scan: dict, site: dict | None, b: dict) -> str:
    """A check that could not load the site: say why and what to do; never print grades."""
    f = (scan.get("findings") or [{}])[0]
    host = urlparse(scan["url"]).hostname
    title = ("The site's bot protection blocked the check" if scan.get("blocked") else "The site could not be reached")
    return (_head(f"Website health check · {host}")
            + _brandbar(b, "Website Health Check", _date(scan.get("started") or scan.get("created")))
            + f'<div class="band"><div class="label">Prepared for {e((site or {}).get("name") or host)}</div><h1>{e(title)}</h1>'
            f'<p>{e(scan["url"])}</p></div>'
            f'<div class="card"><h2>Why</h2><p>{e(f.get("detail") or "No answer from the server.")}</p>'
            f'<h2>What it means</h2><p>{e(f.get("impact", ""))}</p><h2>What to do</h2><p>{e(f.get("action", ""))}</p>'
            '<p class="small mut">No grade is given: a site that could not be checked is never scored as healthy or broken.</p></div>'
            + _foot(b, "Website care by iSigma"))


PLAT_TEXT = {
    "wordpress": "WordPress core, plugin and theme versions, known vulnerabilities, abandoned and unused plugins, XML-RPC, public usernames, version leaks, and (with the Connector) the inside view.",
    "javascript": "Whether the content is in the HTML before JavaScript runs, public source maps, the size of the app's own JavaScript, framework version disclosure and hydration errors.",
    "php": "PHP end of life, debug / error pages that leak code and secrets, PHP warnings printed on pages, and public Composer, artisan and log files.",
    "cms": "Public version files, end-of-life CMS versions and the default admin login address.",
    "hosted": "Apps and third-party scripts. Server settings are run by the platform: shown for information, they do not lower the grade.",
    "static": "A static site has no server-side code, so most server risks do not apply.",
    "other": "The core health check, plus secrets in the code and soft 404s.",
}


def _platform_block(scan: dict) -> str:
    p = scan.get("platform")
    if not p:
        return ""
    mark = {True: "<span class='ok'>✓</span>", False: "<span class='bad'>✕</span>", None: "<span class='na'>–</span>"}
    def row(c):
        det = f"<div class='small mut'>{e(c['detail'])}</div>" if c.get("detail") else ""
        return f"<tr><td style='width:30px'>{mark.get(c.get('ok'))}</td><td><b class='small'>{e(c['name'])}</b>{det}</td></tr>"
    rows = "".join(row(c) for c in p.get("checks") or [])
    how = "by its link and through the iSigma Connector plugin" if p.get("mode") == "connector" else "by its link only (nothing installed on the site)"
    return (f'<h2>{e(p.get("name") or p.get("label") or "Platform")} checks</h2>'
            f'<p class="small"><b>{e(p.get("name") or p.get("label"))}</b>, checked {how}; platform '
            f'{"confirmed by the owner" if p.get("declared") not in (None, "auto") else "detected automatically"}. '
            f'On top of the standard health check we looked at: {e(PLAT_TEXT.get(p.get("used"), PLAT_TEXT["other"]))}</p>'
            + (f"<table>{rows}</table>" if rows else ""))


def _norm_host(url: str) -> str:
    return (urlparse(url).hostname or "site").lower().removeprefix("www.")


def report_meta(scan: dict, site: dict | None) -> dict:
    """Version of this report: the n-th health check of this site (or of this address, for free checks),
    a stable report ID, and the previous version for the comparison and history pages."""
    from .. import __version__
    host = _norm_host(scan["url"])
    if site:
        pool = [x for x in db.find("scans", site["id"], limit=500) if x.get("status") == "done" and x.get("reachable", True)]
    else:
        pool = [x for x in db.find("scans", None, limit=800) if not x.get("site_id") and x.get("status") == "done"
                and x.get("reachable", True) and _norm_host(x.get("url", "")) == host]
    pool.sort(key=lambda x: x.get("started") or x.get("created") or 0)
    ids = [x["id"] for x in pool]
    n = ids.index(scan["id"]) + 1 if scan["id"] in ids else len(ids) + 1
    when = scan.get("started") or scan.get("created") or time.time()
    history = [{"version": i + 1, "id": x["id"], "time": x.get("started") or x.get("created"), "score": (x.get("score") or {}).get("overall"),
                "grade": grading.grade((x.get("score") or {}).get("overall"))["letter"],
                "issues": sum(1 for f in x.get("findings", []) if f.get("severity") != "info")} for i, x in enumerate(pool[:n])]
    p = scan.get("platform") or {}
    return {"version": n, "label": f"v{n}", "report_id": f"ISG-{re.sub(r'[^A-Z0-9]', '', host.split('.')[0].upper())[:10]}-{datetime.fromtimestamp(when).strftime('%Y%m%d')}-V{n}",
            "checked": when, "generated": time.time(), "app_version": __version__, "history": history,
            "previous": history[-2] if len(history) > 1 else None, "platform": p.get("name") or p.get("label") or ("WordPress" if (scan.get("wp") or {}).get("is_wp") else "Website"),
            "mode": "Link + iSigma Connector" if (scan.get("sources") or {}).get("connector") else "Website link only (nothing installed)",
            "wordpress": bool((scan.get("wp") or {}).get("is_wp")) or p.get("used") == "wordpress"}


def _toc(items: list[str]) -> str:
    return ('<div class="card toc2"><b>In this report</b><ol>' + "".join(f"<li>{e(t)}</li>" for t in items) + "</ol></div>")


def _history_block(meta: dict) -> str:
    h = meta.get("history") or []
    if len(h) < 2:
        return ('<h2>Report history</h2><p class="small">This is the first health report for this website (v1). '
                'Every new health check creates the next version, so progress can be compared over time.</p>')
    rows = ""
    for i, x in enumerate(reversed(h[-12:])):
        prev = h[len(h) - 2 - i] if len(h) - 2 - i >= 0 else None
        delta = (x["score"] or 0) - (prev["score"] or 0) if prev and x["score"] is not None and prev["score"] is not None else None
        rows += (f"<tr><td><b>v{x['version']}</b>{' (this report)' if x['version'] == meta['version'] else ''}</td><td class='small'>{_date(x['time'])}</td>"
                 f"<td>{_badge(x['grade'], 22)} {x['score']}</td><td class='small'>{'' if delta is None else ('+' if delta > 0 else '') + str(delta)}</td>"
                 f"<td class='small'>{x['issues']}</td></tr>")
    return ('<h2>Report history</h2><p class="small mut" style="margin-top:-4px">Every health check of this website is a new version of this report.</p>'
            f'<table><tr><th>Version</th><th>Date</th><th>Grade</th><th>Change</th><th>Issues</th></tr>{rows}</table>')


def _server_db_block(scan: dict) -> str:
    """Server, hosting and database page: facts, response times and the common database problems."""
    m = scan.get("metrics") or {}
    tls = (scan.get("security_info") or {}).get("tls") or {}
    dbo = (scan.get("database") or {}).get("outside") or {}
    rep = scan.get("db_report") or {}
    facts = [("Hosting / platform", m.get("host_platform")), ("Web server", m.get("server")), ("Powered by (header)", m.get("powered_by")),
             ("Encryption", f"{tls.get('protocol', '')} · {tls.get('issuer', '')} · {tls.get('days_left')} days left" if tls else None),
             ("Compression", m.get("compression")), ("Page cache", dbo.get("page_cache") or "no page-cache header seen"),
             ("Third-party domains", len(m.get("third_party") or []) if isinstance(m.get("third_party"), list) else m.get("third_party")),
             ("Page weight", f"{round((m.get('page_bytes') or 0) / 1048576, 2)} MB in {m.get('requests')} requests" if m.get("page_bytes") else None)]
    rows = "".join(f"<tr><td class='small mut' style='width:34%'>{e(k)}</td><td class='small'>{e(v)}</td></tr>" for k, v in facts if v not in (None, "", 0))
    c, u = dbo.get("ttfb_cached_ms"), dbo.get("ttfb_uncached_ms")
    mx = max(c or 0, u or 0, 1500)
    bar = lambda lbl, v: (f'<div style="display:grid;grid-template-columns:42% 1fr 70px;gap:8px;align-items:center;margin:4px 0">'
                          f'<span class="small">{e(lbl)}</span><div class="bar" style="margin:0"><div style="width:{(v / mx) * 100:.0f}%;background:#2c86cf"></div></div>'
                          f'<b class="small" style="text-align:right">{v / 1000:.2f} s</b></div>') if v else ""
    times = bar("Cached page", c) + bar("Uncached page (database + PHP)", u)
    bl = rep.get("bloat") or {}
    tables = "".join(bar_mb for bar_mb in (
        f'<div style="display:grid;grid-template-columns:42% 1fr 70px;gap:8px;align-items:center;margin:3px 0"><span class="small mono">{e(t["name"])}</span>'
        f'<div class="bar" style="margin:0"><div style="width:{(t["mb"] / max(x["mb"] for x in bl["top_tables"])) * 100:.0f}%;background:#2c86cf"></div></div>'
        f'<b class="small" style="text-align:right">{t["mb"]} MB</b></div>' for t in (bl.get("top_tables") or [])[:8]))
    icon = {"found": "<span class='bad'>⚠ Problem</span>", "warn": "<span class='mid'>! Watch</span>", "ok": "<span class='ok'>✓ OK</span>", "unknown": "<span class='mut'>? Not checked</span>"}
    common = "".join(f"<tr><td style='width:120px' class='small'>{icon[x['status']]}</td><td><b class='small'>{e(x['title'])}</b>"
                     f"<div class='small mut'>{e(x['why'])}</div></td><td class='small' style='width:34%'>{e(x.get('detail') or '')}</td></tr>"
                     for x in rep.get("common") or [] if not (_NON_WP["v"] and x.get("detail") == "WordPress only"))
    if not (rows or times or common):
        return ""
    return ('<div class="pb"></div><h2>Server, hosting and database</h2>'
            f'<div class="grid g2"><div class="card"><b>Hosting facts</b><table style="margin-top:6px">{rows}</table></div>'
            f'<div class="card"><b>How fast the server builds pages</b><p class="small mut" style="margin:4px 0 8px">A slow uncached page with a fast cached one points at the database or PHP. Target: under 0.8 s.</p>{times or "<p class=small>Not measured.</p>"}'
            + (f'<b style="display:block;margin-top:12px">Largest database tables</b>{tables}' if tables else "") + '</div></div>'
            + (f'<h3 style="margin-top:14px">Common database problems</h3><table><tr><th>Status</th><th>Problem</th><th>What we found</th></tr>{common}</table>' if common else ""))


def _plain_speed(ms) -> tuple[str, str]:
    if not ms:
        return "Not measured", ""
    return ("Fast", "good") if ms <= 2500 else ("Average", "ni") if ms <= 4000 else ("Slow", "poor")


IMPORTANT = ("P1", "P2", "P3")


def _important(f: dict) -> bool:
    return f["priority"] in IMPORTANT and not f.get("optional")


def _issue_card(i: int, f: dict) -> str:
    """One important issue, explained in full: what, where exactly, why it matters, how to fix, who and effort."""
    where = (f'<div class="label" style="margin-top:10px">Where exactly (what we found)</div>'
             f'<div class="evid">{e(f["detail"][:700])}</div>') if f.get("detail") else ""
    meta = " · ".join(x for x in (f"Who: {_who(f)}", f"Effort: {f['effort']}" if f.get("effort") else "") if x)
    return (f'<div class="issue"><div class="ihead"><span class="inum">{i}</span><div style="flex:1">'
            f'<span class="pri {f["priority"]}">{SEV_LABEL[f["priority"]]} priority</span> '
            f'<span class="small mut">{e(CATEGORIES[f["category"]])}</span>'
            f'<h3 style="margin-top:5px">{e(f["title"])}</h3></div></div>'
            f'<div class="cols"><div><div class="label">Why it matters for your business</div><p>{e(f["impact"])}</p></div>'
            f'<div><div class="label">How to fix it</div><p>{e(f["action"])}</p></div></div>'
            f'{where}<div class="small mut" style="margin-top:8px">{e(meta)}</div></div>')


def health_report(scan: dict, site: dict | None, b: dict) -> str:
    if scan.get("reachable") is False:
        return _unreachable_report(scan, site, b)
    meta = report_meta(scan, site)
    _NON_WP["v"] = not meta["wordpress"]
    g = grading.summary(scan)
    host = urlparse(scan["url"]).hostname
    name = (site or {}).get("name") or host
    when = scan.get("started") or scan.get("created")
    real = [f for f in scan["findings"] if f["severity"] != "info" and not f.get("resolution")]
    resolved = [f for f in scan["findings"] if f.get("resolution")]
    important = [f for f in real if _important(f)]
    optional = [f for f in real if not _important(f)]
    narrative = scan.get("narrative") or {}
    if narrative.get("source") != "claude":  # always the current plain-language wording
        from ..agent import brain
        narrative = brain._rule_headline({**scan, "findings": [f for f in scan["findings"] if not f.get("resolution")]})
    shots = (scan.get("render") or {}).get("screenshots") or {}
    m = scan.get("metrics") or {}
    src = scan.get("sources") or {}

    cmp_html = ""
    if scan.get("compare"):
        c = scan["compare"]
        d = c["score_delta"]
        cmp_html = (f'<div class="card" style="margin-top:10px"><b>Since the previous check ({_date(c["previous_date"])}):</b> '
                    f'score <span class="{"delta-up" if d >= 0 else "delta-down"}">{"+" if d >= 0 else ""}{d}</span> '
                    f'(grade {e(c["previous_grade"])} → {e(g["grade"]["letter"])}), {len(c["resolved"])} issues resolved, {len(c["new"])} new.</div>')

    # ---- page 1: summary
    speed_word, speed_cls = _plain_speed(m.get("lcp_mobile_ms"))
    sec_open = sum(1 for f in important if f["category"] in ("security", "malware"))
    kpis = (f'<div class="grid g4" style="margin-top:14px">'
            f'<div class="card kpi"><span class="label">Issues</span><b>{len(real)}</b><span class="small mut">'
            f'{len(important)} important · {len(optional)} optional</span></div>'
            f'<div class="card kpi"><span class="label">Speed on phones</span><b>{speed_word}</b><span class="small mut">'
            f'{"main content after " + _fmt_metric({"value": m.get("lcp_mobile_ms"), "unit": "ms"}) + " (goal: 2.5 s)" if m.get("lcp_mobile_ms") else "not measured this time"}</span></div>'
            f'<div class="card kpi"><span class="label">Security</span><b>{"Good" if not sec_open else str(sec_open) + " to fix"}</b><span class="small mut">'
            f'{"no important security issue" if not sec_open else "important security item" + ("s" if sec_open != 1 else "")}</span></div>'
            f'<div class="card kpi"><span class="label">Pages checked</span><b>{len(scan.get("pages") or [1])}</b><span class="small mut">in a real browser</span></div></div>')

    if important:
        n = len(important)
        plan = "".join(f'<li><b>{e(f["title"])}</b> <span class="mut">({e(SEV_LABEL[f["priority"]])} priority · {e(_who(f))})</span></li>'
                       for f in important[:6])
        more = f'<li class="mut">and {n - 6} more, all explained on the next pages</li>' if n > 6 else ""
        exec_html = (f'<div class="pb"></div><h2>Executive summary</h2><div class="card"><p style="margin:0">Your website scored <b>{scan["score"]["overall"]}/100</b> '
                     f'(grade {e(g["grade"]["letter"])}, {e(g["grade"]["label"].lower())}). We found <b>{n} important '
                     f'thing{"s" if n != 1 else ""}</b> to fix and {len(optional)} smaller, optional improvement{"s" if len(optional) != 1 else ""}. '
                     f'Fixing the important ones first gives the biggest improvement for visitors, Google and safety.</p>'
                     f'<div class="label" style="margin-top:12px">Recommended order</div><ol class="plan">{plan}{more}</ol></div>')
    else:
        exec_html = (f'<div class="pb"></div><h2>Executive summary</h2><div class="card"><p style="margin:0">Your website scored <b>{scan["score"]["overall"]}/100</b> '
                     f'(grade {e(g["grade"]["letter"])}). Nothing important needs fixing'
                     f'{f"; {len(optional)} optional improvements are listed at the end" if optional else ""}.</p></div>')
    exec_html += _executive(real, g)

    # ---- grades by area
    na = {c for c in CAT_ORDER if g["checklist"][c]["total"] == 0 and g["categories"][c]["count"] == 0}
    cat_cards = "".join(
        f'<div class="card cat" style="opacity:.75">{_badge("–", 44)}<div style="flex:1"><div style="display:flex;justify-content:space-between"><b>{e(CATEGORIES[c])}</b><b class="small mut">Not applicable</b></div>'
        f'<div class="small mut" style="margin-top:4px">No checks of this kind apply to a {e(meta["platform"])} site.</div></div></div>' if c in na else
        f'<div class="card cat">{_badge(g["categories"][c]["grade"]["letter"], 44)}<div style="flex:1">'
        f'<div style="display:flex;justify-content:space-between"><b>{e(CATEGORIES[c])}</b><b>{g["categories"][c]["score"]}</b></div>'
        f'<div class="bar"><div style="width:{g["categories"][c]["score"]}%;background:{_gcol(g["categories"][c]["grade"]["letter"])}"></div></div>'
        f'<div class="small mut" style="margin-top:4px">{e(CAT_TEXT[c])}</div>'
        f'<div class="small" style="margin-top:3px">{g["checklist"][c]["passed"]}/{g["checklist"][c]["total"]} checks passed · '
        f'{g["categories"][c]["count"]} issue{"s" if g["categories"][c]["count"] != 1 else ""}</div></div></div>'
        for c in CAT_ORDER)

    desk, mob = _img(shots.get("desktop")), _img(shots.get("mobile"))
    shots_html = (f'<div class="shots" style="margin-top:12px"><div><img src="{desk}" alt="Desktop"><div class="small mut">Desktop</div></div>'
                  f'<div><img src="{mob}" alt="Phone"><div class="small mut">Phone</div></div></div>') if desk else ""

    # ---- important issues, in full
    issues_html = ("".join(_issue_card(i + 1, f) for i, f in enumerate(important)) if important else
                   '<div class="card"><span class="ok">✓</span> No important issues. The site is in good order.</div>')

    # ---- optional improvements, compact
    opt_html = ""
    if optional:
        rows = "".join(f'<tr><td style="width:110px" class="small">{e(CATEGORIES[f["category"]])}</td><td><b class="small">{e(f["title"])}</b>'
                       f'<div class="small" style="color:#374151">{e(f["impact"])}</div><div class="small"><b>Fix:</b> {e(f["action"])}</div>'
                       + (f'<div class="detail">{e(f["detail"][:300])}</div>' if f.get("detail") else "")
                       + f'</td><td class="small" style="width:120px">{e(_who(f))}</td></tr>' for f in optional)
        opt_html = ('<h2>Smaller improvements (optional)</h2><p class="small mut" style="margin-top:-4px">Low priority. Good to do when '
                    'your developer is already working on the site, but none of these stops visitors from using it.</p>'
                    f'<table><tr><th>Area</th><th>Improvement and fix</th><th>Who</th></tr>{rows}</table>')

    method = ("an outside check plus the site's own inventory through the iSigma Connector" if src.get("connector")
              else "an outside check only: we did not log in or change anything on the site")
    how = (f'<h2>How we checked</h2><p class="small">{e(meta["platform"])} site, checked by {method}. '
           f'Real-browser tests on a desktop and a simulated phone, {len(scan.get("pages") or [1])} pages crawled. '
           f'Results are a snapshot from {_date(when)} and change as the site changes. Every issue in this report was found on the site itself; '
           f'the evidence is listed with each one.'
           f'{"" if src.get("vulnerability_feed") else " Known-vulnerability matching was not enabled for this report."}</p>')

    cta = (f'<div class="cta" style="margin-top:22px"><h3>Want these fixed?</h3><p class="small" style="margin:6px 0 0">'
           f'{e(b["company"])} fixes the safe issues automatically, tests every change on your live pages, rolls back anything that breaks, '
           f'and sends you a monthly report like this one. Contact {e(b.get("contact_email") or b.get("website") or "us")}.</p></div>'
           if not site or not (site.get("connector") or {}).get("key") else "")

    resolved_html = (('<h2>Resolved by the owner</h2><p class="small mut" style="margin-top:-4px">Marked as a false positive or an accepted risk: '
                      'not counted in the grade, listed here for transparency.</p><table><tr><th>Issue</th><th>Decision</th></tr>'
                      + "".join(f"<tr><td class='small'><b>{e(f['title'])}</b></td><td class='small'>{e(f['resolution'].get('label', ''))}"
                                f"{': ' + e(f['resolution'].get('note')) if f['resolution'].get('note') else ''}</td></tr>" for f in resolved)
                      + '</table>') if resolved else "")

    contents = ["Executive summary", "Grades by area", f"What needs attention ({len(important)})", "Speed and loading"]
    if optional:
        contents.append(f"Smaller improvements ({len(optional)})")
    contents.append("Technical appendix for your developer")

    return (_head(f"Website health report · {name}")
            + _brandbar(b, "Website Health Report", f"<b>{e(host)}</b><br>Health report {meta['label']} · {_date(when)}")
            + f'<div class="band"><div><div class="label">Prepared for {e(name)}</div>'
              f'<h1 style="margin-top:6px">{e(narrative.get("headline") or "Website health report")}</h1>'
              f'<p>{e(narrative.get("summary") or "")}</p></div>'
              f'<div class="big-grade">{_badge(g["grade"]["letter"], 110)}<div style="margin-top:8px"><b style="font-size:16pt">{scan["score"]["overall"]}</b>'
              f'<span class="mut">/100</span></div><div class="small mut">{e(g["grade"]["label"])}</div></div></div>'
            + cmp_html + kpis
            + _toc(contents)
            + (f'<h3 style="margin-top:18px">How your home page looks today</h3>{shots_html}' if shots_html else "")
            + exec_html
            + f'<h2>Grades by area</h2><div class="grid g2">{cat_cards}'
              f'<div class="card"><b>How grades work</b><div class="small mut" style="margin-top:4px">A 90–100 excellent · B 80–89 good · '
              f'C 70–79 fair · D 60–69 poor · F below 60. Any critical issue caps the overall grade at F until it is fixed.</div></div></div>'
            + f'<div class="pb"></div><h2 style="font-size:18pt">What needs attention</h2><p class="small mut" style="margin-top:-4px">'
              f'The important issues, most urgent first. Each one says why it matters, the exact fix, and where we found it, '
              f'so it can be fixed without further research.</p>' + issues_html
            + '<div class="pb"></div><h2>Speed and loading</h2><p class="small mut" style="margin-top:-4px">How quickly the site shows its '
              'content and reacts. Slow pages lose visitors before they read, call or buy, and Google ranks faster sites higher.</p>'
            + _speed_block(g.get("speed")) + '<div style="height:10px"></div>' + _cwv_block(g["cwv"])
            + opt_html
            + resolved_html
            + cta
            + '<div class="pb"></div><h2 style="font-size:18pt">Technical appendix</h2><p class="small mut" style="margin-top:-4px">'
              'For your developer: every parameter we checked, platform details, server facts and the history of this report.</p>'
            + '<h2>Parameter checklist</h2><p class="small mut" style="margin-top:-4px">✓ passed · ✕ failed · – not applicable · ? not checked (the reason is given).</p>'
            + _checklist_block(g["checklist"])
            + _platform_block(scan)
            + _components_block(scan.get("wp") or {})
            + _server_db_block(scan)
            + _agent_work(site)
            + _history_block(meta)
            + how
            + _foot(b, f"Report {meta['report_id']} · prepared by {b['company']} on {_date(None)}"))


def monthly_report(r: dict, site: dict, b: dict) -> str:
    s, en = r.get("start"), r.get("end")
    summ = r.get("summary")
    host = urlparse(site["url"]).hostname
    delta = (en["score"] - s["score"]) if s and en else 0
    g_end = en["grade"]["letter"] if en else "–"
    head_line = (f"{site['name']} improved from grade {s['grade']['letter']} to {g_end} in {r['month_label']}"
                 if s and en and delta > 0 else f"{site['name']}: grade {g_end} in {r['month_label']}")
    f = r["fixes"]
    kpis = (f'<div class="grid g4" style="margin-top:14px">'
            f'<div class="card kpi"><span class="label">Health score</span><b>{en["score"] if en else "–"}</b>'
            f'<span class="small {"delta-up" if delta >= 0 else "delta-down"}">{("+" if delta >= 0 else "") + str(delta) + " this month" if s and en else ""}</span></div>'
            f'<div class="card kpi"><span class="label">Fixes verified</span><b>{f["verified"]}</b><span class="small mut">{f["rolled_back"]} rolled back safely</span></div>'
            f'<div class="card kpi"><span class="label">Uptime</span><b>{str(r["uptime"]["percent"]) + "%" if r["uptime"]["percent"] is not None else "–"}</b>'
            f'<span class="small mut">{r["uptime"]["passed"]} of {r["uptime"]["checks"]} checks</span></div>'
            f'<div class="card kpi"><span class="label">Time saved</span><b>{r["hours_saved"]} h</b><span class="small mut">technician hours (estimate)</span></div></div>')
    cats = ""
    if summ:
        for c in CAT_ORDER:
            cg = summ["categories"][c]
            d = (r.get("compare") or {}).get("categories", {}).get(c)
            cats += (f'<tr><td>{_badge(cg["grade"]["letter"], 26)} <b style="margin-left:6px">{e(CATEGORIES[c])}</b></td><td>{cg["score"]}</td>'
                     f'<td>{"" if d is None else ("<span class=delta-up>+" + str(d) + "</span>" if d > 0 else "<span class=delta-down>" + str(d) + "</span>" if d < 0 else "–")}</td>'
                     f'<td>{summ["checklist"][c]["passed"]}/{summ["checklist"][c]["total"]}</td><td>{cg["count"]}</td></tr>')
    groups = "".join(f'<h3 style="margin-top:12px">{e(k)} ({len(v)})</h3><table>' + "".join(
        f'<tr><td style="width:90px">{_date(x["date"])[:6]}</td><td>{e(x["change"])}</td><td style="width:90px" class="small mut">{e(x["receipt"] or "")}</td></tr>' for x in v) + "</table>"
        for k, v in f["groups"].items()) or '<p class="small mut">No changes were needed this month.</p>'
    inc = "".join(f'<tr><td>{_date(i["date"])}</td><td>{e(i["detail"])}<div class="small mut">{e(i.get("diagnosis") or "")}</div></td>'
                  f'<td>{e(i["status"])}{" · " + str(i["minutes"]) + " min" if i.get("minutes") is not None else ""}</td></tr>' for i in r["incidents"])
    speed = r["speed"]
    mx = max([x["lcp"] or 0 for x in speed] + [5000])
    bars = "".join(f'<div style="flex:1;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;gap:3px">'
                   f'<span class="small">{(x["lcp"] or 0) / 1000:.1f}</span><div style="width:70%;height:{max(4, (x["lcp"] or 0) / mx * 100)}px;'
                   f'background:{"#12704e" if (x["lcp"] or 99999) <= 2500 else "#e9a25b"};border-radius:4px 4px 2px 2px"></div>'
                   f'<span class="small mut">{datetime.fromtimestamp(x["t"]).strftime("%d %b")}</span></div>' for x in speed[-10:] if x["lcp"])
    def step(n: dict) -> str:
        pri = f'<span class="pri {n["priority"]}">{n["priority"]}</span>' if n.get("priority") else ""
        return f'<tr><td>{pri}</td><td>{e(n["text"])}</td><td class="small">{e(n["who"])}</td></tr>'
    steps = "".join(step(n) for n in r["next_steps"])
    return (_head(f"Monthly report {r['month_label']} · {site['name']}")
            + _brandbar(b, "Monthly Care Report", f"{e(host)}<br>{e(r['month_label'])}")
            + f'<div class="band"><div><div class="label">Monthly report · {e(r["month_label"])}</div><h1 style="margin-top:6px">{e(head_line)}</h1>'
              f'<p>{f["verified"]} verified fixes, {len(r["incidents"])} incident{"s" if len(r["incidents"]) != 1 else ""}, '
              f'{r["open_issues"]} issues still open{", " + str(len(r["approvals"])) + " waiting for your decision" if r["approvals"] else ""}.</p></div>'
              f'<div class="big-grade">{_badge(g_end, 110)}<div class="small mut" style="margin-top:6px">'
              f'{"from " + s["grade"]["letter"] + " at the start of the month" if s else ""}</div></div></div>'
            + kpis
            + (f'<h2>Grades by area</h2><table><tr><th>Area</th><th>Score</th><th>Change</th><th>Checks passed</th><th>Open issues</th></tr>{cats}</table>' if cats else "")
            + (f'<h2>Speed on phones</h2><p class="small mut" style="margin-top:-4px">Seconds until the main content shows (LCP) at each health check. Target 2.5 s.</p>'
               f'<div class="card" style="display:flex;gap:6px;align-items:flex-end;height:160px">{bars}</div>' if bars else "")
            + (('<h2>Core Web Vitals</h2>' + _cwv_block(summ["cwv"])) if summ else "")
            + f'<h2>What we did this month</h2>{groups}'
            + (f'<h2>Incidents</h2><table><tr><th>Date</th><th>What happened</th><th>Result</th></tr>{inc}</table>' if inc else '<h2>Incidents</h2><p class="small">None. The site stayed healthy all month.</p>')
            + (f'<h2>Next steps</h2><table><tr><th></th><th>Action</th><th>Who</th></tr>{steps}</table>' if steps else "")
            + _foot(b, f"Report generated by {b['company']} on {_date(r.get('generated'))}"))


def issues_csv(scan: dict) -> str:
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Priority", "Severity", "Category", "Issue", "What it means", "What to do", "Who fixes it", "Effort", "Detail", "ID"])
    for f in scan["findings"]:
        w.writerow([f["priority"], f["severity"], CATEGORIES[f["category"]], f["title"], f["impact"], f["action"],
                    DECISION_TEXT.get((f.get("decision") or {}).get("decision"), ""), f.get("effort", ""),
                    (f.get("detail") or "")[:500], f["id"]])
    return "﻿" + buf.getvalue()  # BOM so Excel opens it as UTF-8
