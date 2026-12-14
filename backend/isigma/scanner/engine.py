"""Runs a full health check and returns one scan document.

Order: fetch home → crawl a few internal pages → run every check in parallel
(WordPress, security, broken assets, real browser, speed, SEO, accessibility,
domain/email) → merge with the Connector's internal view if the site is connected
→ score → AI summary.
"""
from __future__ import annotations

import asyncio
import time
from typing import Awaitable, Callable
from urllib.parse import urlparse

from ..agent import patches
from ..config import settings
from . import assets, database, email_dns, experience, integrations, malware, performance, render, security, seo, vulns, wordpress
from . import platform as plat_mod
from .findings import CATEGORIES, score, sort_findings
from .http import client, fetch_page, gather_limited, links, normalize_url, origin, same_site

Progress = Callable[[str, int], Awaitable[None] | None]
SKIP = ("/wp-admin", "/wp-login", "/cart", "/checkout", "/my-account", "/feed", "/wp-json", "/xmlrpc",
        "?add-to-cart", "/tag/", "/author/", ".pdf", ".jpg", ".png", ".zip", "/page/", "?s=", "#")


async def _noop(msg: str, pct: int) -> None:
    return None


def _pick_pages(home_links: list[str], base: str, limit: int) -> list[str]:
    seen, out = set(), []
    for u in home_links:
        if not same_site(u, base) or any(s in u.lower() for s in SKIP):
            continue
        key = urlparse(u).path.rstrip("/") or "/"
        if key in seen or key == "/":
            continue
        seen.add(key)
        out.append(u)
        if len(out) >= limit:
            break
    return out


async def run_scan(url: str, *, connector=None, deep: bool = True, progress: Progress | None = None,
                   tag: str | None = None, db_conn: dict | None = None, platform: str | None = None) -> dict:
    """platform: what the owner said the site is built with (see scanner/platform.py); None or "auto" = detect."""
    progress = progress or _noop

    async def step(msg: str, pct: int):
        r = progress(msg, pct)
        if asyncio.iscoroutine(r):
            await r

    t0 = time.time()
    url = normalize_url(url)
    base = origin(url)
    findings: list[dict] = []
    errors: list[str] = []
    async with client() as c:
        await step("Loading the home page", 5)
        home = await fetch_page(c, url)
        if not home.ok:  # one retry: a single timeout (or a sleeping laptop) is not an outage
            await asyncio.sleep(5)
            home = await fetch_page(c, url)
        if home.blocked:
            f = {"id": "up.blocked", "category": "ui", "title": f"The health check was blocked by {home.blocked}", "severity": "info",
                 "priority": "P4", "impact": "The site is online, but its bot protection showed iSigma a robot challenge instead of the page, "
                 "so it could not be checked. Real visitors are not affected.",
                 "action": "Allowlist the iSigma server IP in the host's bot protection (SiteGround: ask support or Site Tools → Security; "
                 "Cloudflare: a WAF skip rule), or connect WordPress so the inside checks run.",
                 "detail": home.error, "evidence": None, "fix": None, "effort": "5 minutes", "owner": "you"}
            return {"url": url, "status": "done", "reachable": False, "blocked": home.blocked, "score": score([f]), "findings": [f],
                    "duration": round(time.time() - t0, 1), "metrics": {}, "wp": {}, "errors": [home.error]}
        if not home.ok:
            f = {"id": "up.down", "category": "ui", "title": "The site did not respond", "severity": "critical",
                 "priority": "P1", "impact": "Visitors cannot reach the site.",
                 "action": "Check hosting status, DNS and the SSL certificate.", "detail": home.error or f"HTTP {home.status}",
                 "evidence": None, "fix": None, "effort": "", "owner": "expert"}
            return {"url": url, "status": "done", "reachable": False, "score": score([f]), "findings": [f],
                    "duration": round(time.time() - t0, 1), "metrics": {}, "wp": {}, "errors": [home.error]}
        base = origin(home.final_url)

        detected = plat_mod.detect(home)
        used = platform if platform and platform != "auto" and platform in plat_mod.PLATFORMS else detected["platform"]
        await step("Crawling key pages", 12)
        page_urls = _pick_pages(links(home), base, settings.max_crawl_pages)
        pages = [home] + [p for p in await gather_limited([fetch_page(c, u) for u in page_urls], 6) if p.ok]
        all_links = list(dict.fromkeys(l for p in pages for l in links(p)))

        await step("Reading WordPress, plugins and themes", 20)
        inv = None
        internal_health: dict = {}
        if connector is not None:
            try:
                inv = await connector.inventory(refresh=True)
                inv["source"] = "connector"
                inv["is_wp"] = True
                internal_health = inv.get("health") or {}
            except Exception as e:
                errors.append(f"Connector: {e}")
        if inv is None:
            inv = await wordpress.external_inventory(c, home, base)
        is_wp = bool(inv.get("is_wp"))

        await step("Running security, asset, browser and speed checks", 30)
        tasks = {
            "wp": wordpress.findings(inv),
            "security": security.check(c, home, base, is_wp),
            "assets": assets.check(c, home, pages),
            "render": render.run(home.final_url, tag=tag) if deep else asyncio.sleep(0, {"available": False}),
            "psi": performance.pagespeed(home.final_url) if deep else asyncio.sleep(0, None),
            "email": email_dns.check(urlparse(base).hostname or ""),
            "malware_ext": malware.external(c, home, pages, base),
            "db_outside": database.outside(c, home),
            "db_inside": database.analyze({"db_conn": db_conn}, connector, is_wp),
            "platform": plat_mod.check(c, home, pages, used, base, detected),
        }
        if connector is not None and is_wp and deep:
            tasks["malware_int"] = asyncio.wait_for(malware.internal(connector), timeout=600)
            tasks["integrations"] = integrations.fetch(connector)
        names = list(tasks)
        results = await asyncio.gather(*tasks.values(), return_exceptions=True)
        R = {}
        for n, r in zip(names, results):
            if isinstance(r, Exception):
                errors.append(f"{n}: {type(r).__name__}: {r}"[:200])
                R[n] = None
            else:
                R[n] = r
        await step("Checking speed, SEO and accessibility", 75)
        rendered = R["render"] or {"available": False}
        findings += R["wp"] or []
        sec_f, sec_info = R["security"] or ([], {})
        asset_f, asset_stats = R["assets"] or ([], {})
        mail_f, mail_info = R["email"] or ([], {})
        findings += sec_f + asset_f + mail_f
        mal_f, mal_info = R.get("malware_ext") or ([], {})
        findings += mal_f
        if "malware_int" in R:
            mi_f, mi_info = R["malware_int"] or ([], {"status": "error"})
            findings += mi_f
            mal_info = {**mal_info, "inside": mi_info}
        findings += experience.attach_patches(experience.ui_findings(rendered))
        findings += experience.attach_patches(experience.accessibility_findings(rendered, home))
        perf_f, metrics = await performance.check(c, home, rendered, R["psi"])
        findings += perf_f
        seo_plugin = any(p.get("active", True) and p["slug"] in wordpress.OVERLAP["SEO"] for p in inv.get("plugins", []))
        seo_f, seo_info = await seo.check(c, home, pages, base, all_links, seo_plugin)
        findings += seo_f
        db_f, db_out = R.get("db_outside") or ([], {})
        db_in = R.get("db_inside") or {"ok": False, "mode": "none"}
        inside_f = database.findings_for(db_in)
        health_f = wordpress.health_findings(internal_health)
        if db_in.get("ok") and db_in.get("mode") == "wordpress":  # the detailed database checks replace the basic ones
            health_f = [f for f in health_f if f["id"] not in ("int.autoload", "int.transients")]
        findings += health_f + db_f + inside_f
        integ = R.get("integrations")
        findings += integrations.findings(integ)
        db_info = {"outside": db_out, "inside": db_in, "summary": database.summary_for(db_in)}
        plat_f, plat_info = R.get("platform") or ([], {})
        findings += plat_f + plat_mod.render_findings(rendered, used)
        if used == "hosted":
            plat_mod.adjust_for_hosted(findings, detected.get("name") if detected["platform"] == "hosted" else "the platform")
        plat_sum = plat_mod.summary(platform, detected, used, connector is not None and inv.get("source") == "connector", plat_info)
        if plat_sum["mismatch"]:
            findings.append({"id": "info.platform", "category": "updates", "severity": "info", "priority": "P4",
                             "title": f"You chose {plat_mod.PLATFORMS[platform][0]}, but the site looks like {detected['name']}",
                             "impact": "The checks for the platform you chose were used. If the detection is right, change the platform in Settings for better checks.",
                             "action": "Open Settings and pick the platform that matches.", "detail": "Detected from: " + ", ".join(detected.get("evidence", [])),
                             "evidence": detected, "fix": None, "effort": "1 minute", "owner": "you"})

    # Merge duplicates (same id from two checks), keep the more severe
    merged: dict[str, dict] = {}
    for f in findings:
        if f["id"] not in merged:
            merged[f["id"]] = f
    findings = sort_findings(list(merged.values()))
    await patches.refine_all(findings)  # Claude reviews UI patches when ANTHROPIC_API_KEY is set
    if not is_wp and used != "wordpress":
        plat_mod.neutralize(findings)  # fix steps for the site's own code and hosting, not WordPress plugins
    if connector is None and is_wp:
        findings.append({"id": "info.connect", "category": "updates", "severity": "info", "priority": "P4",
                         "title": "Connect the iSigma Connector for the full picture",
                         "impact": "From the outside we cannot see inactive plugins, PHP settings or admin accounts, and we cannot fix anything.",
                         "action": "Install the iSigma Connector plugin (2 minutes) to unlock automatic fixes.",
                         "detail": "", "evidence": None, "fix": None, "effort": "2 minutes", "owner": "you"})
    sc = score(findings)
    await step("Writing the report", 92)
    shots = {}
    if rendered.get("available"):
        shots = {"desktop": rendered["desktop"].get("screenshot"), "mobile": rendered["mobile"].get("screenshot")}
    return {
        "url": home.final_url,
        "status": "done",
        "reachable": True,
        "duration": round(time.time() - t0, 1),
        "score": sc,
        "findings": findings,
        "counts": {c: sum(1 for f in findings if f["category"] == c and f["severity"] != "info") for c in CATEGORIES},
        "wp": {"is_wp": is_wp, "source": inv.get("source", "outside"), "core": inv.get("core"),
               "plugins": inv.get("plugins", []), "themes": inv.get("themes", []),
               "php": internal_health.get("php_version"), "evidence": inv.get("evidence", [])},
        "metrics": {**metrics, "assets": asset_stats, "server": home.headers.get("server"),
                    "powered_by": home.headers.get("x-powered-by"), "host_platform": home.headers.get("platform")},
        "platform": plat_sum,
        "security_info": sec_info, "email": mail_info, "database": db_info, "integrations": integ, "seo": seo_info, "malware": mal_info,
        "render": {"available": rendered.get("available", False), "screenshots": shots,
                   "fingerprint": render.fingerprint(rendered), "error": rendered.get("error")},
        "pages": [p.final_url for p in pages],
        "checks_ran": {  # a check that did not run is "not checked" in the report, never "passed"
            "browser": bool(rendered.get("available")) and not (rendered.get("desktop") or {}).get("blocked")
                       and not (rendered.get("desktop") or {}).get("error"),
            "axe": isinstance((rendered.get("desktop") or {}).get("axe"), list),
            "vuln_feed": bool(vulns.sources()),
            "safe_browsing": ((mal_info or {}).get("blacklists") or {}).get("safe_browsing") is not None,
            "spamhaus": ((mal_info or {}).get("blacklists") or {}).get("spamhaus") is not None,
            "email": not (mail_info or {}).get("error"),
            "domain_expiry": bool(((mail_info or {}).get("domain_expiry") or {}).get("expires")),
            "database": bool(db_in.get("ok")),
            "pagespeed": bool(R["psi"] and not (R["psi"] or {}).get("error")),
        },
        "sources": {"vulnerability_feed": vulns.sources() or None, "browser": rendered.get("available", False),
                    "pagespeed": bool(R["psi"] and not (R["psi"] or {}).get("error")),
                    "connector": connector is not None and inv.get("source") == "connector"},
        "errors": errors,
    }
