"""WordPress detection, component versions, updates, unused and risky components.

Works two ways:
  * Outside only: detect WordPress, core version, plugins and theme from page assets
    and public readme files, then compare against WordPress.org.
  * With the iSigma Connector: exact inventory (including inactive plugins and themes,
    which is how unused components are found) plus internal health.
"""
from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx

from . import vulns
from .findings import finding
from .http import Page, probe

SENSITIVE = {  # payment, checkout and login plugins: updates always need approval
    "woocommerce", "woocommerce-gateway-stripe", "woocommerce-payments", "woocommerce-paypal-payments",
    "paypal-for-woocommerce", "easy-digital-downloads", "memberpress", "wp-simple-pay", "wordfence",
    "two-factor", "wp-2fa", "loginizer", "restrict-content-pro", "paid-memberships-pro",
}
OVERLAP = {  # two active plugins in one group usually slow the site or conflict
    "SEO": {"wordpress-seo", "seo-by-rank-math", "all-in-one-seo-pack", "autodescription", "wp-seopress"},
    "caching": {"litespeed-cache", "w3-total-cache", "wp-super-cache", "wp-fastest-cache", "wp-rocket",
                "cache-enabler", "comet-cache", "breeze", "hummingbird-performance", "sg-cachepress"},
    "security": {"wordfence", "better-wp-security", "all-in-one-wp-security-and-firewall", "sucuri-scanner",
                 "malcare-security", "defender-security"},
    "page builder": {"elementor", "beaver-builder-lite-version", "js_composer", "siteorigin-panels", "brizy",
                     "thrive-visual-editor", "oxygen"},
    "image optimisation": {"wp-smushit", "ewww-image-optimizer", "shortpixel-image-optimiser", "imagify",
                           "optimole-wp", "tiny-compress-images", "webp-converter-for-media"},
    "backups": {"updraftplus", "backwpup", "duplicator", "all-in-one-wp-migration", "wpvivid-backuprestore"},
}

_wporg_cache: dict[str, tuple[float, dict]] = {}


async def wporg(kind: str, slug: str) -> dict:
    key = f"{kind}:{slug}"
    if key in _wporg_cache and time.time() - _wporg_cache[key][0] < 3600:
        return _wporg_cache[key][1]
    url = ("https://api.wordpress.org/plugins/info/1.2/" if kind == "plugin"
           else "https://api.wordpress.org/themes/info/1.2/")
    action = "plugin_information" if kind == "plugin" else "theme_information"
    try:
        async with httpx.AsyncClient(timeout=12) as c:
            r = await c.get(url, params={"action": action, "request[slug]": slug,
                                         "request[fields][sections]": "0"})
        d = r.json() if r.status_code in (200, 404) else {}
    except Exception:
        d = {}
    _wporg_cache[key] = (time.time(), d)
    return d


async def latest_core() -> str | None:
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.get("https://api.wordpress.org/core/version-check/1.7/")
        return r.json()["offers"][0]["current"]
    except Exception:
        return None


def _age_days(last_updated: str | None) -> int | None:
    if not last_updated:
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})", last_updated)
    if not m:
        return None
    d = datetime.strptime(m.group(1), "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - d).days


def bump(cur: str, new: str) -> str:
    a, b = vulns.vtuple(cur), vulns.vtuple(new)
    if a[:1] != b[:1]:
        return "major"
    if a[:2] != b[:2]:
        return "minor"
    return "patch"


# ---------------------------------------------------------------- outside detection
def detect(page: Page) -> dict:
    html = page.html or ""
    wp = {"is_wp": False, "core": None, "plugins": {}, "theme": None, "evidence": []}
    if re.search(r"/wp-(content|includes)/", html) or "api.w.org" in page.headers.get("link", ""):
        wp["is_wp"] = True
        wp["evidence"].append("wp-content / REST API link")
    gen = page.soup.find("meta", attrs={"name": "generator"}) if page.soup else None
    if gen and "wordpress" in (gen.get("content") or "").lower():
        wp["is_wp"] = True
        m = re.search(r"WordPress\s+([\d.]+)", gen["content"], re.I)
        if m:
            wp["core"] = m.group(1)
            wp["evidence"].append("generator meta tag")
    if not wp["core"]:
        # Only WordPress's own files carry the core version. Bundled libraries (jQuery 3.7.1, jQuery UI 1.13.3,
        # Underscore, Backbone, MediaElement…) carry their own versions and must never be read as the WordPress version.
        vers = [v for path, v in re.findall(r"(/wp-includes/[^\"'?]+\.(?:css|js))\?ver=(\d+\.\d+(?:\.\d+)?)", html)
                if not re.search(r"/js/(jquery|dist/vendor|mediaelement|imagesloaded|masonry|underscore|backbone|tinymce|"
                                 r"swfobject|plupload|hoverIntent|clipboard|codemirror|thickbox|crop|jcrop|zxcvbn)", path, re.I)
                and 4 <= int(v.split(".")[0]) <= 15]
        if vers:
            wp["core"] = max(set(vers), key=vers.count)
            wp["evidence"].append("wp-includes asset versions")
    for slug, ver in re.findall(r"/wp-content/plugins/([a-z0-9_\-]+)/[^\"'\s>]*?(?:\?ver=([\w.\-]+))?[\"'\s>]", html):
        cur = wp["plugins"].get(slug)
        if not cur or (ver and not cur):
            wp["plugins"][slug] = ver or cur or None
    m = re.search(r"/wp-content/themes/([a-z0-9_\-]+)/", html)
    if m:
        wp["theme"] = m.group(1)
    return wp


async def _readme_version(c: httpx.AsyncClient, base: str, slug: str) -> str | None:
    r = await probe(c, f"{base}/wp-content/plugins/{slug}/readme.txt", max_bytes=3000)
    if r["status"] == 200 and "text/plain" in r["headers"].get("content-type", ""):
        m = re.search(r"Stable tag:\s*([\w.\-]+)", r["body"], re.I)
        if m and m.group(1).lower() != "trunk":
            return m.group(1)
    return None


async def _theme_version(c: httpx.AsyncClient, base: str, slug: str) -> str | None:
    r = await probe(c, f"{base}/wp-content/themes/{slug}/style.css", max_bytes=3000)
    if r["status"] == 200:
        m = re.search(r"Version:\s*([\w.\-]+)", r["body"], re.I)
        return m.group(1) if m else None
    return None


async def external_inventory(c: httpx.AsyncClient, page: Page, base: str) -> dict:
    wp = detect(page)
    if not wp["is_wp"]:
        return wp
    if not wp["core"]:
        r = await probe(c, f"{base}/feed/", max_bytes=3000)
        m = re.search(r"wordpress\.org/\?v=([\d.]+)", r.get("body", ""))
        if m:
            wp["core"] = m.group(1)
            wp["evidence"].append("RSS feed generator")
    slugs = list(wp["plugins"])[:25]
    readmes = await asyncio.gather(*(_readme_version(c, base, s) for s in slugs))
    plugins = []
    for s, rv in zip(slugs, readmes):
        ver = rv or wp["plugins"][s]
        if ver and wp["core"] and ver == wp["core"] and not rv:
            ver = None  # asset ?ver= is the core version, not the plugin's
        plugins.append({"slug": s, "name": s, "version": ver, "active": True, "update": None,
                        "version_source": "readme.txt" if rv else "asset" if ver else None})
    theme = None
    if wp["theme"]:
        theme = {"stylesheet": wp["theme"], "name": wp["theme"],
                 "version": await _theme_version(c, base, wp["theme"]), "active": True, "update": None}
    return {"is_wp": True, "source": "outside", "core": {"version": wp["core"], "update": None},
            "plugins": plugins, "themes": [theme] if theme else [], "evidence": wp["evidence"]}


# ---------------------------------------------------------------- findings
def _vuln_severity(cvss: float) -> str:
    return "critical" if cvss >= 9 else "high" if cvss >= 7 else "medium" if cvss >= 4 else "low"


async def findings(inv: dict) -> list[dict]:
    """Turn an inventory (outside or connector) into update, vulnerability and unused-component findings."""
    out: list[dict] = []
    if not inv or not inv.get("is_wp"):
        return out
    connected = inv.get("source") == "connector"

    # Core
    core = inv.get("core") or {}
    cur = core.get("version")
    latest = (core.get("update") or {}).get("version") if connected else await latest_core()
    if cur and latest and vulns._cmp(cur, latest) < 0:
        kind = bump(cur, latest)
        out.append(finding(
            "upd.core", "updates", f"WordPress {cur} is behind {latest}",
            "medium" if kind != "patch" else "medium",
            "WordPress releases fix security holes that attackers scan for. Staying behind keeps those holes open.",
            "Take a restore point, update WordPress, then check every key page and roll back if anything changed."
            if kind == "patch" else "A major WordPress update is tested first and needs your approval.",
            detail=f"{kind} update {cur} → {latest}", playbook="update_core",
            params={"version": latest, "bump": kind}, effort="10 minutes"))
    for v in await vulns.lookup("core", "wordpress", cur):
        out.append(finding(f"vuln.core.{v['id']}", "security", f"WordPress {cur}: {v['title'][:90]}",
                           _vuln_severity(v["cvss"]),
                           "A publicly known flaw in WordPress itself. Attackers scan for these automatically.",
                           f"Update WordPress to {v['fixed_in'] or 'the latest version'}.",
                           detail=f"{v['id']} · CVSS {v['cvss']} · {v['source']}", playbook="update_core",
                           params={"version": latest, "bump": bump(cur, latest or cur)}, effort="10 minutes"))

    # Plugins
    active_slugs = {p["slug"] for p in inv.get("plugins", []) if p.get("active")}
    infos = await asyncio.gather(*(wporg("plugin", p["slug"]) for p in inv.get("plugins", [])))
    for p, info in zip(inv.get("plugins", []), infos):
        slug, ver, name = p["slug"], p.get("version"), p.get("name") or p["slug"]
        latest = p.get("update") or (info.get("version") if isinstance(info, dict) else None)
        sensitive = slug in SENSITIVE
        if info.get("error") == "closed" or (isinstance(info.get("error"), str) and "closed" in info["error"].lower()):
            out.append(finding(
                f"upd.closed.{slug}", "security", f"Plugin “{name}” was removed from WordPress.org",
                "high", "Closed plugins get no more security fixes. Plugins are often closed because of an unfixed flaw.",
                "Replace it with a maintained alternative. We prepare the swap and ask before changing anything.",
                detail=info.get("description") or "closed", playbook="deactivate_plugin" if connected else None,
                params={"slug": slug, "file": p.get("file")}, effort="1–2 hours", owner="expert"))
        age = _age_days(info.get("last_updated"))
        if age and age > 730:
            out.append(finding(
                f"upd.abandoned.{slug}", "updates", f"Plugin “{name}” has had no update for {age // 365} years",
                "medium", "Abandoned plugins stop getting security fixes and break with new WordPress and PHP versions.",
                "Find a maintained replacement and swap it on a copy first.",
                detail=f"last updated {info.get('last_updated', '')[:10]}", effort="1–2 hours", owner="expert"))
        found = await vulns.lookup("plugin", slug, ver)
        for v in found:
            sev = _vuln_severity(v["cvss"])
            if not p.get("active", True) and sev in ("critical", "high"):
                sev = "medium"  # installed but inactive code is far less exposed
            out.append(finding(
                f"vuln.plugin.{slug}.{v['id']}", "security", f"“{name}” {ver} has a known security flaw",
                sev, "Attackers scan for this automatically. It could expose customer details or let someone take over the site.",
                f"Update to {v['fixed_in'] or latest or 'a fixed version'} after a restore point; if no fix exists, deactivate or replace it.",
                detail=f"{v['id']} · {v['title'][:120]} · CVSS {v['cvss']} · {v['source']}",
                playbook="update_plugin" if (v["fixed_in"] or latest) else "deactivate_plugin",
                params={"slug": slug, "file": p.get("file"), "from": ver, "to": v["fixed_in"] or latest,
                        "bump": bump(ver, v["fixed_in"] or latest or ver), "sensitive": sensitive, "security": True},
                effort="under 1 hour"))
        if ver and latest and vulns._cmp(ver, latest) < 0 and not found:
            kind = bump(ver, latest)
            out.append(finding(
                f"upd.plugin.{slug}", "updates", f"Update available: {name} {ver} → {latest}",
                "medium" if kind == "major" or sensitive else "low",
                "Updates fix bugs and security issues. Payment, login and checkout plugins are tested before going live."
                if sensitive else "Updates fix bugs and security issues before attackers use them.",
                "Restore point, update, check key pages, automatic rollback if anything breaks.",
                detail=f"{kind} update" + (" · payment/login plugin" if sensitive else ""),
                playbook="update_plugin",
                params={"slug": slug, "file": p.get("file"), "from": ver, "to": latest, "bump": kind,
                        "sensitive": sensitive}, effort="5 minutes"))
        if connected and not p.get("active") and not p.get("must_use"):
            out.append(finding(
                f"unused.plugin.{slug}", "updates", f"Unused plugin installed: {name}",
                "low", "Inactive plugins still sit on the server and can be attacked through their files. They also slow down updates and backups.",
                "Back up the plugin folder, then delete it. It can be restored from the receipt.",
                detail=f"inactive · version {ver}", playbook="delete_plugin",
                params={"slug": slug, "file": p.get("file")}, effort="2 minutes"))
    for group, slugs in OVERLAP.items():
        both = sorted(active_slugs & slugs)
        if len(both) > 1:
            out.append(finding(
                f"dup.{group.replace(' ', '_')}", "performance", f"{len(both)} {group} plugins doing the same job",
                "medium", "Overlapping plugins slow pages down and can conflict, for example two caches serving stale pages.",
                f"Keep one ({both[0]}) and deactivate the rest after a test on a copy. Needs your approval.",
                detail=", ".join(both), effort="30 minutes", owner="expert"))

    # Themes
    themes = inv.get("themes", [])
    active_theme = next((t for t in themes if t.get("active")), None)
    for t in themes:
        slug, ver = t["stylesheet"], t.get("version")
        latest = t.get("update")
        if not latest and not connected:
            info = await wporg("theme", slug)
            latest = info.get("version") if isinstance(info, dict) else None
        if ver and latest and vulns._cmp(ver, latest) < 0:
            out.append(finding(
                f"upd.theme.{slug}", "updates", f"Theme update: {t.get('name') or slug} {ver} → {latest}",
                "low" if bump(ver, latest) != "major" else "medium",
                "Theme updates fix layout bugs and security issues.",
                "Restore point, update, visual check of key pages, rollback on any change.",
                playbook="update_theme", params={"slug": slug, "from": ver, "to": latest, "bump": bump(ver, latest)},
                effort="5 minutes"))
        for v in await vulns.lookup("theme", slug, ver):
            out.append(finding(f"vuln.theme.{slug}.{v['id']}", "security", f"Theme “{slug}” {ver} has a known flaw",
                               _vuln_severity(v["cvss"]), "A known weakness in the site's theme.",
                               f"Update to {v['fixed_in'] or 'a fixed version'}.", detail=f"{v['id']} · {v['title'][:120]}",
                               playbook="update_theme", params={"slug": slug, "from": ver, "to": v["fixed_in"],
                                                               "bump": bump(ver, v["fixed_in"] or ver)}))
    if connected and active_theme:
        keep = {active_theme["stylesheet"], active_theme.get("template")}
        defaults = sorted((t for t in themes if t["stylesheet"].startswith("twenty") and not t.get("active")),
                          key=lambda t: t["stylesheet"], reverse=True)
        if defaults:
            keep.add(defaults[0]["stylesheet"])  # one default theme stays as a safe fallback
        for t in themes:
            if t["stylesheet"] not in keep and not t.get("active"):
                out.append(finding(
                    f"unused.theme.{t['stylesheet']}", "updates", f"Unused theme installed: {t.get('name') or t['stylesheet']}",
                    "low", "Unused themes are extra code attackers can target, and they go out of date unnoticed.",
                    "Back it up, then delete it. One default theme is kept as a fallback.",
                    playbook="delete_theme", params={"slug": t["stylesheet"]}, effort="2 minutes"))
    return out


# ---------------------------------------------------------------- internal health from the connector
def health_findings(h: dict) -> list[dict]:
    out: list[dict] = []
    if not h:
        return out
    php = h.get("php_version", "")
    if php and vulns._cmp(php, "8.1") < 0:
        out.append(finding("int.php_eol", "security", f"PHP {php} no longer gets security fixes", "high",
                           "The server language running the site is out of support, so new holes are never patched.",
                           "Upgrade PHP to 8.3 in the hosting panel after a compatibility check on a copy.",
                           effort="1 hour", owner="you"))
    elif php and vulns._cmp(php, "8.2") < 0:
        out.append(finding("int.php_old", "security", f"PHP {php} reaches end of life soon", "medium",
                           "Security support for this PHP version is ending.",
                           "Plan an upgrade to PHP 8.3 in the hosting panel.", effort="1 hour", owner="you"))
    if h.get("debug_display"):
        out.append(finding("int.debug_display", "security", "Error messages are shown to visitors", "high",
                           "PHP errors on screen reveal file paths and plugin details to attackers and look broken to customers.",
                           "Hide on-screen errors (they still go to the log).", playbook="toggle",
                           params={"setting": "hide_errors", "value": True}, effort="1 minute"))
    if h.get("debug_log_public"):
        out.append(finding("int.debug_log", "security", "The debug log can be downloaded by anyone", "high",
                           "wp-content/debug.log often contains paths, emails and database errors.",
                           "Delete the public log file and keep logging private.", playbook="delete_file",
                           params={"file": "wp-content/debug.log"}, effort="1 minute"))
    if h.get("file_edit_enabled"):
        out.append(finding("int.file_edit", "security", "Plugin and theme code can be edited from the dashboard", "medium",
                           "If an admin password leaks, an attacker can inject code straight from wp-admin.",
                           "Turn off the built-in file editor.", playbook="toggle",
                           params={"setting": "disable_file_editor", "value": True}, effort="1 minute"))
    if h.get("users_can_register") and h.get("default_role") in ("administrator", "editor", "shop_manager"):
        out.append(finding("int.registration_role", "security",
                           f"Anyone can register and become {h['default_role']}", "critical",
                           "Open registration with a powerful default role is a common takeover method.",
                           "Set the default role to Subscriber now.", playbook="toggle",
                           params={"setting": "safe_default_role", "value": True}, effort="1 minute"))
    admins = h.get("admin_users") or []
    if any(u.lower() in ("admin", "administrator") for u in admins):
        out.append(finding("int.admin_username", "security", "An administrator uses the username “admin”", "medium",
                           "“admin” is the first username attackers try in password-guessing attacks.",
                           "Create a new admin with a unique name, move content to it, then remove “admin”.",
                           effort="15 minutes", owner="you"))
    if len(admins) > 5:
        out.append(finding("int.many_admins", "security", f"{len(admins)} administrator accounts", "low",
                           "Every admin account is a way in. Old or shared accounts are a common cause of break-ins.",
                           "Review the list and downgrade or remove accounts that are not needed.",
                           detail=", ".join(admins[:10]), effort="15 minutes", owner="you"))
    if (h.get("autoload_kb") or 0) > 1000:
        out.append(finding("int.autoload", "performance", f"{h['autoload_kb']} KB of settings load on every page", "medium",
                           "Every page loads this data before doing anything, which slows the server's first response.",
                           "Clean expired temporary data and leftovers from removed plugins.", playbook="cleanup_database",
                           params={}, effort="5 minutes"))
    if (h.get("expired_transients") or 0) > 50:
        out.append(finding("int.transients", "performance", f"{h['expired_transients']} expired temporary records in the database",
                           "low", "Leftover temporary data makes the database bigger and slower.",
                           "Delete expired temporary records.", playbook="cleanup_database", params={}, effort="2 minutes"))
    if h.get("cron_overdue", 0) > 5:
        out.append(finding("int.cron", "updates", f"{h['cron_overdue']} scheduled tasks are overdue", "medium",
                           "Scheduled posts, backups and update checks may not be running.",
                           "Set up a real server cron for WP-Cron in the hosting panel.", effort="15 minutes", owner="you"))
    if h.get("disk_free_mb") is not None and h["disk_free_mb"] < 500:
        out.append(finding("int.disk", "updates", f"Only {h['disk_free_mb']} MB of disk space left", "high",
                           "Updates, backups and uploads fail when the disk is full.",
                           "Remove old backups or increase the hosting plan.", effort="30 minutes", owner="you"))
    if not h.get("https_home", True):
        out.append(finding("int.http_home", "security", "WordPress address is set to http://", "high",
                           "Pages and logins may load without encryption.", "Switch the site address to https.",
                           effort="15 minutes", owner="expert"))
    return out


def plugin_slug_from_url(url: str) -> str | None:
    m = re.search(r"/wp-content/plugins/([a-z0-9_\-]+)/", urlparse(url).path)
    return m.group(1) if m else None
