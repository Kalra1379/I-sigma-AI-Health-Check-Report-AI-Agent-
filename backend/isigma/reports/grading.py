"""Grades, parameter checklists, Core Web Vitals and quick wins.

Everything here is derived from a finished scan, so it works for old scans too.

Grade scale (overall and per category):
    A  90–100  Excellent      B  80–89  Good      C  70–79  Fair
    D  60–69   Poor           F  0–59   Failing
"""
from __future__ import annotations

from ..scanner.findings import CATEGORIES, SEVERITY_ORDER

GRADES = [(90, "A", "Excellent"), (80, "B", "Good"), (70, "C", "Fair"), (60, "D", "Poor"), (0, "F", "Failing")]


def grade(score: int | None) -> dict:
    if score is None:
        return {"letter": "–", "label": "Not checked", "score": None}
    for floor, letter, label in GRADES:
        if score >= floor:
            return {"letter": letter, "label": label, "score": score}
    return {"letter": "F", "label": "Failing", "score": score}


# Each parameter passes when no finding id starts with any of its prefixes.
# "needs": "wp" → only for WordPress sites; "connector" → only knowable with the Connector.
CHECKLIST: dict[str, list[tuple]] = {
    "seo": [
        ("Search engines are allowed to index the site", ["seo.noindex", "seo.robots_block"]),
        ("Home page has a title of 15–65 characters", ["seo.title"]),
        ("Every page has a meta description", ["seo.description"]),
        ("Each page title is unique", ["seo.dup_titles"]),
        ("One main heading (H1) per page", ["seo.h1"]),
        ("XML sitemap available", ["seo.sitemap"]),
        ("Canonical URL set", ["seo.canonical"]),
        ("Social sharing preview (Open Graph)", ["seo.og"]),
        ("Structured data for rich results", ["seo.schema"]),
        ("Mobile-friendly viewport", ["seo.viewport"]),
        ("No broken internal links", ["seo.broken_links"]),
    ],
    "security": [
        ("HTTPS with a valid certificate", ["sec.https", "sec.cert_invalid", "sec.cert_expiry"]),
        ("http:// redirects to https://", ["sec.no_redirect"]),
        ("Modern encryption (TLS 1.2 or newer)", ["sec.tls_old"]),
        ("Browser security headers", ["sec.headers"]),
        ("No sensitive files exposed to the public", ["sec.exposed"]),
        ("No known-vulnerable components", ["vuln."]),
        ("No plugins removed from WordPress.org", ["upd.closed"], "wp"),
        ("XML-RPC closed", ["sec.xmlrpc"], "wp"),
        ("Admin usernames hidden", ["sec.user_enum"], "wp"),
        ("Software versions hidden", ["sec.version_leak", "sec.readme"]),
        ("Folder browsing disabled", ["sec.dir_listing"]),
        ("PHP version still supported", ["int.php_eol", "int.php_old"], "connector"),
        ("PHP errors hidden from visitors", ["int.debug_display", "int.debug_log"], "connector"),
        ("Dashboard code editor disabled", ["int.file_edit"], "connector"),
        ("Safe default role for new users", ["int.registration_role"], "connector"),
    ],
    "malware": [
        ("No malicious or obfuscated scripts in pages", ["mal.ext.packed_eval", "mal.ext.atob_eval", "mal.ext.charcode_chain",
                                                        "mal.ext.doc_write_unescape", "mal.ext.hex_blob"]),
        ("No crypto-mining scripts", ["mal.ext.miner"]),
        ("No hidden spam links or iframes", ["mal.ext.hidden_spam_links", "mal.ext.hidden_iframe"]),
        ("Same content for Google and visitors (no cloaking)", ["mal.ext.cloaking", "mal.ext.search_redirect"]),
        ("No redirects to other domains", ["mal.ext.offsite_redirect"]),
        ("Not on the Spamhaus blocklist", ["mal.bl.spamhaus"]),
        ("Not flagged by Google Safe Browsing", ["mal.bl.google"]),
        ("WordPress core files match the official release", ["mal.int.core_modified", "mal.int.core_unknown"], "connector"),
        ("Plugin files match the official releases", ["mal.int.plugin_modified"], "connector"),
        ("No web shells or backdoor signatures", ["mal.int.signature"], "connector"),
        ("No PHP files hidden in uploads", ["mal.int.uploads_php"], "connector"),
        ("No hijacked site address or injected database scripts", ["mal.int.db_"], "connector"),
    ],
    "performance": [
        ("Main content visible within 2.5 s on phones (LCP)", ["perf.lcp"]),
        ("Layout does not jump while loading (CLS ≤ 0.1)", ["perf.cls"]),
        ("Server answers quickly", ["perf.ttfb"]),
        ("Compression turned on", ["perf.compression"]),
        ("No render-blocking scripts", ["perf.render_blocking"]),
        ("Images under 300 KB", ["perf.heavy_images"]),
        ("Modern image formats (WebP/AVIF)", ["perf.image_format"]),
        ("Below-the-fold images lazy-loaded", ["perf.lazyload"]),
        ("Images have width and height", ["perf.img_dims"]),
        ("Static files cached by browsers", ["perf.cache_headers"]),
        ("Page weight under 3.5 MB", ["perf.weight"]),
        ("No duplicate plugins doing the same job", ["dup."], "connector"),
        ("Server builds uncached pages quickly (database + PHP)", ["db.backend_slow"]),
        ("Lean database (autoloaded data)", ["int.autoload", "db.autoload"], "connector"),
        ("No database clutter (revisions, spam, orphaned data)", ["int.transients", "db.cleanup", "db.overhead"], "connector"),
    ],
    "ui": [
        ("All stylesheets load", ["ui.css_broken"]),
        ("CSS has no syntax errors", ["ui.css_syntax"]),
        ("No JavaScript errors", ["ui.js_errors", "ui.console_errors"]),
        ("All scripts load", ["ui.broken_js"]),
        ("All images load", ["ui.broken_img", "ui.broken_images"]),
        ("All fonts and CSS backgrounds load", ["ui.broken_font", "ui.broken_css-ref"]),
        ("No files fail while the page renders", ["ui.failed_requests"]),
        ("Page fits phone screens", ["ui.mobile_overflow"]),
        ("Buttons and links big enough to tap", ["ui.tap_targets"]),
        ("Readable text size on phones", ["ui.small_text"]),
        ("No insecure (http) files on secure pages", ["ui.mixed_content"]),
    ],
    "updates": [
        ("WordPress core up to date", ["upd.core", "vuln.core"], "wp"),
        ("Plugins up to date", ["upd.plugin.", "vuln.plugin."], "wp"),
        ("Theme up to date", ["upd.theme.", "vuln.theme."], "wp"),
        ("No abandoned plugins (2+ years without updates)", ["upd.abandoned"], "wp"),
        ("No unused (inactive) plugins installed", ["unused.plugin"], "connector"),
        ("No unused themes installed", ["unused.theme"], "connector"),
        ("Scheduled tasks running on time", ["int.cron"], "connector"),
        ("Enough disk space for updates and backups", ["int.disk"], "connector"),
    ],
    "accessibility": [
        ("Images have text descriptions", ["a11y.image-alt"]),
        ("Text has enough colour contrast", ["a11y.color-contrast"]),
        ("Form fields have labels", ["a11y.label"]),
        ("Links and buttons have readable names", ["a11y.link-name", "a11y.button-name"]),
        ("Page language declared", ["a11y.html-has-lang"]),
        ("Zoom allowed on phones", ["a11y.meta-viewport"]),
        ("Headings in logical order", ["a11y.heading-order"]),
        ("Embedded frames have titles", ["a11y.frame-title"]),
    ],
    "email": [
        ("SPF record (who may send your email)", ["mail.spf"]),
        ("DMARC record (spoofing protection, inbox delivery)", ["mail.dmarc"]),
        ("DKIM signature", ["mail.dkim"]),
        ("Domain not about to expire", ["mail.domain_expiry"]),
    ],
}

# Names used in reports for each category's checklist
CHECKLIST_TITLE = {
    "seo": "SEO-friendly", "security": "Secure", "malware": "Malware-free", "performance": "Fast", "ui": "Works and looks right",
    "updates": "Up to date", "accessibility": "Accessible", "email": "Email reaches the inbox",
}


def checklist(scan: dict) -> dict:
    ids = [f["id"] for f in scan.get("findings", []) if f["severity"] != "info"]
    is_wp = (scan.get("wp") or {}).get("is_wp")
    connected = (scan.get("sources") or {}).get("connector")
    out = {}
    for cat, items in CHECKLIST.items():
        rows = []
        for it in items:
            label, prefixes = it[0], it[1]
            need = it[2] if len(it) > 2 else None
            if need == "wp" and not is_wp:
                status = "n/a"
            elif need == "connector" and not connected:
                status = "unknown"
            else:
                status = "fail" if any(i.startswith(p) for i in ids for p in prefixes) else "pass"
            rows.append({"label": label, "status": status})
        checked = [r for r in rows if r["status"] in ("pass", "fail")]
        out[cat] = {"title": CHECKLIST_TITLE[cat], "items": rows,
                    "passed": sum(r["status"] == "pass" for r in checked), "total": len(checked)}
    return out


# Core Web Vitals: Google's thresholds (good / needs improvement / poor)
CWV = {
    "lcp": ("Largest Contentful Paint", "How long until the main content (hero image, headline) is visible.", 2500, 4000, "ms"),
    "inp": ("Interaction to Next Paint", "How fast the page reacts when someone taps or clicks.", 200, 500, "ms"),
    "cls": ("Cumulative Layout Shift", "How much the layout jumps around while loading.", 0.1, 0.25, ""),
    "tbt": ("Total Blocking Time (lab stand-in for INP)", "How long scripts freeze the page during loading.", 200, 600, "ms"),
    "ttfb": ("Time to First Byte", "How long the server takes to start answering.", 800, 1800, "ms"),
}


def _rate(v, good, poor):
    if v is None:
        return None
    return "good" if v <= good else "needs improvement" if v <= poor else "poor"


def core_web_vitals(scan: dict) -> dict:
    m = scan.get("metrics") or {}
    field = m.get("field") or {}
    vals = {
        "lcp": (field.get("LARGEST_CONTENTFUL_PAINT_MS"), "field") if field.get("LARGEST_CONTENTFUL_PAINT_MS") else (m.get("lcp_mobile_ms"), "lab"),
        "inp": (field.get("INTERACTION_TO_NEXT_PAINT"), "field") if field.get("INTERACTION_TO_NEXT_PAINT") else (None, None),
        "cls": ((field.get("CUMULATIVE_LAYOUT_SHIFT_SCORE") or 0) / 100, "field") if field.get("CUMULATIVE_LAYOUT_SHIFT_SCORE") is not None else (m.get("cls"), "lab"),
        "tbt": (m.get("tbt_mobile_ms") if m.get("tbt_mobile_ms") is not None else m.get("psi_tbt_ms"), "lab"),
        "ttfb": (m.get("ttfb_ms"), "lab"),
    }
    rows = []
    for k, (name, what, good, poor, unit) in CWV.items():
        v, src = vals[k]
        if k == "inp" and v is None:
            continue  # INP needs real-user data; TBT stands in for it
        if k == "tbt" and vals["inp"][0] is not None:
            continue
        rows.append({"key": k, "name": name, "what": what, "value": v, "unit": unit, "source": src,
                     "rating": _rate(v, good, poor),
                     "target": f"≤ {good / 1000:.1f} s" if unit == "ms" and good >= 1000 else f"≤ {good}{' ms' if unit == 'ms' else ''}"})
    core = [r for r in rows if r["key"] in ("lcp", "cls", "inp", "tbt") and r["rating"]]
    passed = bool(core) and all(r["rating"] == "good" for r in core)
    return {"metrics": rows, "passed": passed if core else None,
            "source": "real-user data (Chrome UX Report)" if field else "lab test on a simulated phone"}


def quick_wins(scan: dict, n: int = 6) -> list[dict]:
    """Biggest impact for the least effort: agent-fixable or small items, most severe first."""
    fs = [f for f in scan.get("findings", []) if f["severity"] not in ("info",)]
    def cost(f):
        e = (f.get("effort") or "").lower()
        quick = any(w in e for w in ("1 minute", "2 minutes", "5 minutes", "10 minutes", "15 minutes"))
        return (SEVERITY_ORDER[f["severity"]], 0 if f.get("fix") else 1, 0 if quick else 1)
    return sorted(fs, key=cost)[:n]


def compare(cur: dict, prev: dict | None) -> dict | None:
    if not prev or not prev.get("score") or not cur.get("score"):
        return None
    ci = {f["id"]: f for f in cur["findings"] if f["severity"] != "info"}
    pi = {f["id"]: f for f in prev["findings"] if f["severity"] != "info"}
    return {
        "previous_id": prev["id"], "previous_date": prev.get("started") or prev.get("created"),
        "score_delta": cur["score"]["overall"] - prev["score"]["overall"],
        "previous_grade": grade(prev["score"]["overall"])["letter"],
        "categories": {c: cur["score"]["categories"][c]["score"] - prev["score"]["categories"].get(c, {}).get("score", 0)
                       for c in cur["score"]["categories"]},
        "resolved": [{"id": i, "title": pi[i]["title"], "category": pi[i]["category"]} for i in pi if i not in ci],
        "new": [{"id": i, "title": ci[i]["title"], "category": ci[i]["category"], "priority": ci[i]["priority"]}
                for i in ci if i not in pi],
    }


def summary(scan: dict) -> dict:
    """Everything a report needs on top of the raw scan."""
    sc = scan.get("score") or {}
    cats = {c: {**v, "grade": grade(v["score"])} for c, v in (sc.get("categories") or {}).items()}
    return {
        "grade": grade(sc.get("overall")),
        "categories": cats,
        "checklist": checklist(scan),
        "cwv": core_web_vitals(scan),
        "quick_wins": [{"id": f["id"], "title": f["title"], "priority": f["priority"], "category": f["category"],
                        "action": f["action"], "effort": f.get("effort"), "agent": bool(f.get("fix"))}
                       for f in quick_wins(scan)],
        "counts": {p: sum(1 for f in scan.get("findings", []) if f["priority"] == p and f["severity"] != "info")
                   for p in ("P1", "P2", "P3", "P4")},
        "labels": CATEGORIES,
    }
