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
.issue p { margin: 3px 0 0; color: #374151; }
.check { display: flex; gap: 8px; align-items: baseline; font-size: 9.5pt; padding: 2px 0; }
.ok { color: #12704e; font-weight: 700; } .no { color: #b42318; font-weight: 700; } .na { color: #9aa1ad; }
.shots { display: grid; grid-template-columns: 3fr 1fr; gap: 10px; align-items: start; }
.shots img { width: 100%; border: 1px solid #e4e7ee; border-radius: 8px; display: block; }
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


def _checklist_block(cl: dict) -> str:
    icon = {"pass": ("ok", "✓"), "fail": ("no", "✕"), "n/a": ("na", "–"), "unknown": ("na", "?")}

    def row(i: dict) -> str:
        cls, sym = icon[i["status"]]
        muted = ' class="na"' if i["status"] in ("n/a", "unknown") else ""
        extra = " (needs Connector)" if i["status"] == "unknown" else ""
        return f'<div class="check"><span class="{cls}">{sym}</span><span{muted}>{e(i["label"])}{extra}</span></div>'

    cards = []
    for cat in CAT_ORDER:
        c = cl[cat]
        items = "".join(row(i) for i in c["items"])
        cards.append(f'<div class="card"><div style="display:flex;justify-content:space-between"><h3>{e(c["title"])}</h3>'
                     f'<b>{c["passed"]}/{c["total"]}</b></div><div style="margin-top:6px">{items}</div></div>')
    return f'<div class="grid g2">{"".join(cards)}</div>'


def _finding_row(f: dict) -> str:
    detail = f'<div class="detail">{e(f["detail"][:300])}</div>' if f.get("detail") else ""
    effort = f'<br><span class="mut">{e(f["effort"])}</span>' if f.get("effort") else ""
    who = DECISION_TEXT.get((f.get("decision") or {}).get("decision"), "–")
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
    seg = "".join(f'<div style="width:{who[k] / n * 100:.1f}%;background:{cols[k]}"></div>' for k in who if who[k])
    leg = "".join(f'<span><i style="background:{cols[k]}"></i>{label[k]}: <b>{who[k]}</b></span>' for k in who)
    auto_share = round((who["agent"] + who["approval"]) / n * 100) if real else 100
    return (f'<h2>Executive summary</h2><div class="grid g2"><div class="card"><h3>Issues by priority</h3>'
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


def health_report(scan: dict, site: dict | None, b: dict) -> str:
    g = grading.summary(scan)
    host = urlparse(scan["url"]).hostname
    name = (site or {}).get("name") or host
    narrative = scan.get("narrative") or {}
    when = scan.get("started") or scan.get("created")
    real = [f for f in scan["findings"] if f["severity"] != "info"]
    shots = (scan.get("render") or {}).get("screenshots") or {}
    m = scan.get("metrics") or {}
    cmp_html = ""
    if scan.get("compare"):
        c = scan["compare"]
        d = c["score_delta"]
        cmp_html = (f'<div class="card" style="margin-top:10px"><b>Since the previous check ({_date(c["previous_date"])}):</b> '
                    f'score <span class="{"delta-up" if d >= 0 else "delta-down"}">{"+" if d >= 0 else ""}{d}</span> '
                    f'(grade {e(c["previous_grade"])} → {e(g["grade"]["letter"])}), {len(c["resolved"])} issues resolved, {len(c["new"])} new.</div>')

    cat_cards = "".join(
        f'<div class="card cat">{_badge(g["categories"][c]["grade"]["letter"], 44)}<div style="flex:1">'
        f'<div style="display:flex;justify-content:space-between"><b>{e(CATEGORIES[c])}</b><b>{g["categories"][c]["score"]}</b></div>'
        f'<div class="bar"><div style="width:{g["categories"][c]["score"]}%;background:{_gcol(g["categories"][c]["grade"]["letter"])}"></div></div>'
        f'<div class="small mut" style="margin-top:4px">{g["checklist"][c]["passed"]}/{g["checklist"][c]["total"]} checks passed · '
        f'{g["categories"][c]["count"]} issue{"s" if g["categories"][c]["count"] != 1 else ""}</div></div></div>'
        for c in CAT_ORDER)

    top = real[:3]
    top_html = "".join(
        f'<div class="issue"><span class="pri {f["priority"]}">{f["priority"]} · {SEV_LABEL[f["priority"]]}</span> '
        f'<span class="small mut">{e(CATEGORIES[f["category"]])}</span><h3 style="margin-top:6px">{e(f["title"])}</h3>'
        f'<div class="cols"><div><div class="label">What it means for your business</div><p>{e(f["impact"])}</p></div>'
        f'<div><div class="label">What we would do</div><p>{e(f["action"])}</p></div></div>'
        f'<div class="small mut" style="margin-top:8px">{"Effort: " + e(f["effort"]) + " · " if f.get("effort") else ""}'
        f'{e(DECISION_TEXT.get((f.get("decision") or {}).get("decision"), ""))}</div></div>' for f in top)

    qw = "".join(f'<tr><td><span class="pri {q["priority"]}">{q["priority"]}</span></td><td><b>{e(q["title"])}</b>'
                 f'<div class="small">{e(q["action"])}</div></td><td class="small">{e(q["effort"] or "–")}</td>'
                 f'<td class="small">{"Agent" if q["agent"] else "Person"}</td></tr>' for q in g["quick_wins"])

    by_cat = ""
    for c in CAT_ORDER:
        fs = [f for f in real if f["category"] == c]
        gl = g["categories"][c]["grade"]["letter"]
        by_cat += (f'<div style="break-inside:avoid-page"><h2 style="display:flex;align-items:center;gap:10px">{_badge(gl, 30)} {e(CATEGORIES[c])}'
                   f' <span class="small mut" style="font-weight:400;font-family:Inter">{len(fs)} issue{"s" if len(fs) != 1 else ""} · score {g["categories"][c]["score"]}</span></h2>'
                   f'<p class="small mut" style="margin:-4px 0 8px">{e(CAT_TEXT[c])}</p>')
        by_cat += (f'<table><tr><th style="width:90px">Priority</th><th>Issue, impact and fix</th><th style="width:150px">Who fixes it</th></tr>{_finding_rows(fs)}</table></div>'
                   if fs else '<p class="small"><span class="ok">✓</span> No issues found in this area.</p></div>')

    desk, mob = _img(shots.get("desktop")), _img(shots.get("mobile"))
    shots_html = (f'<div class="shots" style="margin-top:12px"><div><img src="{desk}" alt="Desktop"><div class="small mut">Desktop</div></div>'
                  f'<div><img src="{mob}" alt="Phone"><div class="small mut">Phone</div></div></div>') if desk else ""

    kpis = (f'<div class="grid g4" style="margin-top:12px">'
            f'<div class="card kpi"><span class="label">Issues</span><b>{len(real)}</b><span class="small mut">{g["counts"]["P1"]} critical · {g["counts"]["P2"]} high</span></div>'
            f'<div class="card kpi"><span class="label">Phone load (LCP)</span><b>{_fmt_metric({"value": m.get("lcp_mobile_ms"), "unit": "ms"})}</b><span class="small mut">target 2.5 s</span></div>'
            f'<div class="card kpi"><span class="label">Server response</span><b>{_fmt_metric({"value": m.get("ttfb_ms"), "unit": "ms"})}</b><span class="small mut">target 0.8 s</span></div>'
            f'<div class="card kpi"><span class="label">Pages checked</span><b>{len(scan.get("pages") or [1])}</b><span class="small mut">{scan.get("duration")} s scan</span></div></div>')

    src = scan.get("sources") or {}
    method = ("an outside scan plus the site's own inventory through the iSigma Connector" if src.get("connector")
              else "an outside scan only: we did not log in or change anything")
    return (_head(f"Website health report · {name}")
            + _brandbar(b, "Website Health Report", f"{e(host)}<br>{_date(when)}")
            + f'<div class="band"><div><div class="label">Prepared for {e(name)}</div>'
              f'<h1 style="margin-top:6px">{e(narrative.get("headline") or "Website health report")}</h1>'
              f'<p>{e(narrative.get("summary") or "")}</p></div>'
              f'<div class="big-grade">{_badge(g["grade"]["letter"], 110)}<div style="margin-top:8px"><b style="font-size:16pt">{scan["score"]["overall"]}</b>'
              f'<span class="mut">/100</span></div><div class="small mut">{e(g["grade"]["label"])}</div></div></div>'
            + cmp_html + kpis + _executive(real, g)
            + f'<h2>Grades by area</h2><div class="grid g2">{cat_cards}'
              f'<div class="card"><b>How grades work</b><div class="small mut" style="margin-top:4px">A 90–100 excellent · B 80–89 good · '
              f'C 70–79 fair · D 60–69 poor · F below 60. Any critical issue caps the overall grade at F until it is fixed.</div></div></div>'
            + shots_html
            + (f'<h2>The {len(top)} issues to fix first</h2>{top_html}' if top else "<h2>No issues found</h2>")
            + (f'<h2>Quick wins</h2><p class="small mut" style="margin-top:-4px">Biggest improvement for the least effort.</p>'
               f'<table><tr><th>Priority</th><th>Action</th><th>Effort</th><th>By</th></tr>{qw}</table>' if qw else "")
            + '<div class="pb"></div><h2>Core Web Vitals and speed</h2>' + _cwv_block(g["cwv"])
            + '<h2>Parameter checklist</h2><p class="small mut" style="margin-top:-4px">Each area is checked against concrete parameters. ✓ passed · ✕ failed · – not applicable · ? needs the Connector.</p>'
            + _checklist_block(g["checklist"])
            + '<div class="pb"></div><h2 style="font-size:18pt">All issues by area</h2>' + by_cat
            + _components_block(scan.get("wp") or {})
            + _agent_work(site)
            + (f'<div class="cta" style="margin-top:22px"><h3>Want these fixed?</h3><p class="small" style="margin:6px 0 0">'
               f'{e(b["company"])} fixes the safe issues automatically, tests every change on your live pages, rolls back anything that breaks, '
               f'and sends you a monthly report like this one. Contact {e(b.get("contact_email") or b.get("website") or "us")}.</p></div>' if not site or not (site.get("connector") or {}).get("key") else "")
            + f'<p class="small mut" style="margin-top:18px"><b>How we checked:</b> {method}. Real-browser tests on a desktop and a simulated phone, '
              f'{len(scan.get("pages") or [1])} pages crawled. Results are a snapshot from {_date(when)} and change as the site changes.'
              f'{"" if src.get("vulnerability_feed") else " Known-vulnerability matching was not enabled for this report."}</p>'
            + _foot(b, f"Report generated by {b['company']} on {_date(None)}"))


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
