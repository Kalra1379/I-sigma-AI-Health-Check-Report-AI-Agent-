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
        ("Missing pages answer 404 (no soft 404s)", ["plat.soft404"]),
        ("Content readable without JavaScript", ["plat.js_no_ssr"], "js"),
    ],
    "security": [
        ("HTTPS with a valid certificate", ["sec.https", "sec.cert_invalid", "sec.cert_expiry"]),
        ("http:// redirects to https://", ["sec.no_redirect"]),
        ("Modern encryption (TLS 1.2 or newer)", ["sec.tls_old"]),
        ("Browser security headers", ["sec.headers"]),
        ("No sensitive files exposed to the public", ["sec.exposed"]),
        ("No known-vulnerable components", ["vuln."], "vuln_feed"),
        ("Cookies set securely (Secure, HttpOnly)", ["sec.cookie"]),
        ("No secret keys published in the code", ["plat.secrets"]),
        ("No public source code, app files or debug pages", ["plat.sourcemaps", "plat.php_files", "plat.php_debug"]),
        ("Platform version still supported", ["plat.php_eol", "plat.cms_version"]),
        ("Admin login protected", ["plat.cms_admin", "int.admin_username", "int.many_admins"]),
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
        ("Not on the Spamhaus blocklist", ["mal.bl.spamhaus"], "spamhaus"),
        ("Not flagged by Google Safe Browsing", ["mal.bl.google"], "safe_browsing"),
        ("WordPress core files match the official release", ["mal.int.core_modified", "mal.int.core_unknown"], "connector"),
        ("Plugin files match the official releases", ["mal.int.plugin_modified"], "connector"),
        ("No web shells or backdoor signatures", ["mal.int.signature"], "connector"),
        ("No PHP files hidden in uploads", ["mal.int.uploads_php"], "connector"),
        ("No hijacked site address or injected database scripts", ["mal.int.db_"], "connector"),
    ],
    "performance": [
        ("Main content visible within 2.5 s on phones (LCP)", ["perf.lcp"], "browser"),
        ("Layout does not jump while loading (CLS ≤ 0.1)", ["perf.cls"], "browser"),
        ("Server answers quickly", ["perf.ttfb"]),
        ("Compression turned on", ["perf.compression"]),
        ("No render-blocking scripts", ["perf.render_blocking"]),
        ("Images under 300 KB", ["perf.heavy_images"]),
        ("Modern image formats (WebP/AVIF)", ["perf.image_format"]),
        ("Below-the-fold images lazy-loaded", ["perf.lazyload"]),
        ("Images have width and height", ["perf.img_dims"]),
        ("Static files cached by browsers", ["perf.cache_headers"]),
        ("Page weight under 3.5 MB", ["perf.weight"]),
        ("Few third-party services and apps", ["perf.third_party", "plat.apps"]),
        ("Own JavaScript under 1 MB", ["plat.js_bundle"], "js"),
        ("Google PageSpeed score", ["perf.psi"], "pagespeed"),
        ("No duplicate plugins doing the same job", ["dup."], "connector"),
        ("Server builds uncached pages quickly (database + PHP)", ["db.backend_slow"]),
        ("Lean database (autoloaded data)", ["int.autoload", "db.autoload"], "database"),
        ("No database clutter (revisions, spam, orphaned data)", ["int.transients", "db.cleanup", "db.overhead"], "database"),
        ("Database tables in good shape (engine, keys, leftovers)", ["db.leftover_tables", "db.myisam", "db.no_primary_key", "db.charset", "db.big", "dbx."], "database"),
        ("Database server up to date and sized right", ["db.server_old", "db.buffer_pool", "db.slow_log", "dbx.server_old", "dbx.buffer_pool"], "database"),
    ],
    "ui": [
        ("All stylesheets load", ["ui.css_broken"]),
        ("CSS has no syntax errors", ["ui.css_syntax"]),
        ("Page loads in a real browser", ["ui.render_error"], "browser"),
        ("No JavaScript errors", ["ui.js_errors", "ui.console_errors", "plat.js_hydration"], "browser"),
        ("No PHP warnings printed on pages", ["plat.php_warnings"]),
        ("All scripts load", ["ui.broken_js"]),
        ("All images load", ["ui.broken_img", "ui.broken_images"]),
        ("All fonts and CSS backgrounds load", ["ui.broken_font", "ui.broken_css-ref"]),
        ("No files fail while the page renders", ["ui.failed_requests"], "browser"),
        ("Page fits phone screens", ["ui.mobile_overflow"], "browser"),
        ("Buttons and links big enough to tap", ["ui.tap_targets"], "browser"),
        ("Readable text size on phones", ["ui.small_text"], "browser"),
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
        ("Text has enough colour contrast", ["a11y.color-contrast"], "axe"),
        ("Form fields have labels", ["a11y.label"]),
        ("Links and buttons have readable names", ["a11y.link-name", "a11y.button-name"], "axe"),
        ("Page language declared", ["a11y.html-has-lang"]),
        ("Zoom allowed on phones", ["a11y.meta-viewport"]),
        ("Headings in logical order", ["a11y.heading-order"], "axe"),
        ("Embedded frames have titles", ["a11y.frame-title"], "axe"),
    ],
    "email": [
        ("SPF record (who may send your email)", ["mail.spf"], "email"),
        ("DMARC record (spoofing protection, inbox delivery)", ["mail.dmarc"], "email"),
        ("DKIM signature (common mail providers)", ["mail.dkim"], "email"),
        ("Domain not about to expire", ["mail.domain_expiry"], "domain_expiry"),
    ],
}

# Names used in reports for each category's checklist
CHECKLIST_TITLE = {
    "seo": "SEO-friendly", "security": "Secure", "malware": "Malware-free", "performance": "Fast", "ui": "Works and looks right",
    "updates": "Up to date", "accessibility": "Accessible", "email": "Email reaches the inbox",
}


# why a parameter was not checked, shown in the report next to "?"
NOT_CHECKED = {
    "connector": "needs the iSigma Connector", "browser": "the real-browser check could not run",
    "axe": "the accessibility test could not run", "vuln_feed": "needs a vulnerability feed key (WPScan / Wordfence)",
    "safe_browsing": "needs a Google Safe Browsing key", "spamhaus": "the blocklist lookup did not answer",
    "email": "DNS could not be checked", "domain_expiry": "the domain registry did not answer",
    "database": "needs the Connector or a read-only database connection", "pagespeed": "Google PageSpeed did not answer",
}


def ran_checks(scan: dict) -> dict:
    """Which checks ran. Scans made before this was recorded: derived from what the scan contains."""
    if scan.get("checks_ran"):
        return scan["checks_ran"]
    r = scan.get("render") or {}
    bl = (scan.get("malware") or {}).get("blacklists") or {}
    ids = {f["id"] for f in scan.get("findings", [])}
    browser = bool(r.get("available")) and not r.get("error") and "ui.browser_blocked" not in ids and "ui.render_error" not in ids
    return {"browser": browser, "axe": browser, "vuln_feed": bool((scan.get("sources") or {}).get("vulnerability_feed")),
            "safe_browsing": bl.get("safe_browsing") is not None, "spamhaus": bl.get("spamhaus") is not None,
            "email": bool((scan.get("email") or {}).get("mx") is not None or (scan.get("email") or {}).get("spf")) and not (scan.get("email") or {}).get("error"),
            "domain_expiry": bool(((scan.get("email") or {}).get("domain_expiry") or {}).get("expires")),
            "database": bool(((scan.get("database") or {}).get("inside") or {}).get("ok")),
            "pagespeed": bool((scan.get("sources") or {}).get("pagespeed"))}


def checklist(scan: dict) -> dict:
    ids = [f["id"] for f in scan.get("findings", []) if f["severity"] != "info" and not f.get("resolution")]
    is_wp = (scan.get("wp") or {}).get("is_wp")
    connected = (scan.get("sources") or {}).get("connector")
    used = ((scan.get("platform") or {}).get("used"))
    not_wp = used not in (None, "wordpress") and not is_wp  # the Connector only exists for WordPress
    ran = ran_checks(scan)
    out = {}
    for cat, items in CHECKLIST.items():
        rows = []
        covered: set = set()
        for it in items:
            label, prefixes = it[0], it[1]
            need = it[2] if len(it) > 2 else None
            failed = any(i.startswith(p) for i in ids for p in prefixes)
            why = None
            if need == "wp" and not is_wp:
                status = "n/a"
            elif need == "js" and used not in ("javascript",) and not failed:
                status = "n/a"
            elif need == "connector" and not connected:
                status = "n/a" if not_wp else "unknown"
                why = NOT_CHECKED["connector"]
            elif need in NOT_CHECKED and need != "connector" and not ran.get(need) and not failed:
                status, why = ("n/a", None) if (need == "database" and not_wp and not ran.get("database")) else ("unknown", NOT_CHECKED[need])
            else:
                status = "fail" if failed else "pass"
            rows.append({"label": label, "status": status, **({"why": why} if why else {})})
            covered.update(i for i in ids for p in prefixes if i.startswith(p))
        # every issue of this area is reflected in the checklist, even one no parameter names
        rest = [f for f in scan.get("findings", []) if f["category"] == cat and f["severity"] != "info" and not f.get("resolution") and f["id"] not in covered]
        if rest:
            rows.append({"label": "Other checks: " + "; ".join(f["title"] for f in rest[:3]) + (" …" if len(rest) > 3 else ""), "status": "fail"})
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


# ---------------------------------------------------------------- page speed (GTmetrix-style)
# GTmetrix grades speed as 70 % Performance (the Lighthouse metric score) + 30 % Structure (best-practice audits).
# Performance uses Lighthouse's own mobile scoring curves: (p10, median, weight). Speed Index (weight 0.10) is not
# measured by iSigma's lab run, so the other weights are re-scaled to 100 %.
LH_CURVES = {
    "fcp": ("First Contentful Paint", "When the first text or image appears.", 1800, 3000, 0.10, "ms"),
    "lcp": ("Largest Contentful Paint", "When the main content has appeared.", 2500, 4000, 0.25, "ms"),
    "tbt": ("Total Blocking Time", "How long the page is frozen by scripts while loading.", 200, 600, 0.30, "ms"),
    "cls": ("Cumulative Layout Shift", "How much the content jumps while loading.", 0.1, 0.25, 0.25, ""),
}
_STRUCTURE_SKIP = ("perf.lcp", "perf.cls", "perf.psi")  # metrics, already in Performance


def lighthouse_score(value: float, p10: float, median: float) -> float:
    """Lighthouse's log-normal metric score (0..1): p10 scores 0.9, the median scores 0.5."""
    import math
    if value is None:
        return 0.0
    if value <= 0:
        return 1.0
    standardized = math.log(value / median) * 0.9061938024368232 / -math.log(p10 / median)
    return max(0.0, min(1.0, math.erfc(standardized) / 2))


def speed(scan: dict, cl: dict | None = None) -> dict:
    """Speed summary in the way GTmetrix presents it: one speed grade, Performance %, Structure %,
    the timing metrics and the page details (fully loaded time, size, requests)."""
    m = scan.get("metrics") or {}
    vals = {"fcp": m.get("fcp_mobile_ms") or m.get("fcp_ms") or None, "lcp": m.get("lcp_mobile_ms") or None,
            "tbt": m.get("tbt_mobile_ms"), "cls": m.get("cls")}
    metrics = []
    for k, (name, what, p10, med, w, unit) in LH_CURVES.items():
        v = vals[k]
        sc = round(lighthouse_score(v, p10, med) * 100) if v is not None else None
        metrics.append({"key": k, "name": name, "what": what, "value": v, "unit": unit, "weight": w, "score": sc,
                        "rating": None if sc is None else "good" if sc >= 90 else "needs improvement" if sc >= 50 else "poor",
                        "target": f"≤ {p10 / 1000:.1f} s" if unit == "ms" and p10 >= 1000 else f"≤ {p10}{' ms' if unit == 'ms' else ''}"})
    measured = [x for x in metrics if x["score"] is not None]
    perf, source = None, None
    if m.get("pagespeed_mobile") is not None:
        perf, source = int(m["pagespeed_mobile"]), "Google Lighthouse (PageSpeed Insights, phone)"
    elif vals["lcp"] is not None and measured:
        perf = round(sum(x["score"] * x["weight"] for x in measured) / sum(x["weight"] for x in measured))
        source = "iSigma real-browser test on a phone, scored with Lighthouse's curves"
    cl = cl if cl is not None else checklist(scan)
    items = [i for i in (cl.get("performance") or {}).get("items", [])
             if i["status"] in ("pass", "fail") and not any(p in i.get("label", "") for p in ("(LCP)", "(CLS", "PageSpeed"))]
    structure = round(100 * sum(1 for i in items if i["status"] == "pass") / len(items)) if items else None
    both = perf is not None and structure is not None
    overall = round(0.7 * perf + 0.3 * structure) if both else None
    page = {"fully_loaded_ms": m.get("load_ms") or None, "ttfb_ms": m.get("ttfb_ms"), "page_bytes": m.get("page_bytes"),
            "requests": m.get("requests"), "third_party": len(m["third_party"]) if isinstance(m.get("third_party"), list) else None}
    return {"available": both, "score": overall, "grade": grade(overall), "performance": perf, "structure": structure,
            "structure_checks": {"passed": sum(1 for i in items if i["status"] == "pass"), "total": len(items),
                                 "failed": [i["label"] for i in items if i["status"] == "fail"]},
            "source": source, "metrics": metrics, "page": page,
            "why": None if both else ("The real-browser speed test did not run on this check (bot protection, or browser checks are off)."
                                      if perf is None else "Not enough speed checks ran.")}


def quick_wins(scan: dict, n: int = 6) -> list[dict]:
    """Biggest impact for the least effort: agent-fixable or small items, most severe first."""
    fs = [f for f in scan.get("findings", []) if f["severity"] not in ("info",) and not f.get("resolution")]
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
    cl = checklist(scan)
    return {
        "grade": grade(sc.get("overall")),
        "categories": cats,
        "checklist": cl,
        "cwv": core_web_vitals(scan),
        "speed": speed(scan, cl),
        "quick_wins": [{"id": f["id"], "title": f["title"], "priority": f["priority"], "category": f["category"],
                        "action": f["action"], "effort": f.get("effort"), "agent": bool(f.get("fix"))}
                       for f in quick_wins(scan)],
        "counts": {p: sum(1 for f in scan.get("findings", []) if f["priority"] == p and f["severity"] != "info" and not f.get("resolution"))
                   for p in ("P1", "P2", "P3", "P4")},
        "labels": CATEGORIES,
    }
