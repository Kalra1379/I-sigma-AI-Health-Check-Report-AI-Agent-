"""What the website is built with, and the checks that matter for that kind of site.

Every site gets the same core health check (security, speed, SEO, accessibility, broken parts, domain and
email). On top of that, the platform decides which extra checks run and how some results are read:

  wordpress   WordPress checks (core, plugins, themes, XML-RPC, usernames…); optional Connector for the inside view
  javascript  React, Next.js, Vue, Nuxt, Angular, Svelte, Gatsby, Remix…: content without JavaScript (SEO),
              public source maps, bundle size, framework version disclosure, hydration errors
  php         custom PHP, Laravel, CodeIgniter, Symfony…: PHP end of life, debug / error pages that leak code,
              public Composer files, PHP warnings printed on pages
  cms         Joomla, Drupal, Magento, PrestaShop…: version files, end-of-life versions, default admin address
  hosted      Shopify, Wix, Squarespace, Webflow…: server-side settings are managed by the platform, so they are
              reported for information and do not lower the grade; apps / third-party scripts are checked instead
  static      plain HTML: most server risks do not apply
  other       anything else: the core check only

For every platform: secrets (API keys, private keys) published in the page or its scripts, and missing pages
that answer "200 OK" instead of 404 (soft 404s).

The owner confirms the platform when adding a site (we suggest what we detected); a free check detects it.
"""
from __future__ import annotations

import json
import re
import secrets as _secrets
from urllib.parse import urljoin, urlparse

from .findings import finding
from .http import Page, fetch_page, gather_limited, probe, same_site

PLATFORMS = {
    "wordpress": ("WordPress", "Checked by its link, plus the iSigma Connector plugin if you install it"),
    "javascript": ("JavaScript app", "React, Next.js, Vue, Nuxt, Angular, Svelte, Gatsby, Remix…"),
    "php": ("PHP site", "Custom PHP, Laravel, CodeIgniter, Symfony, CakePHP…"),
    "cms": ("Other CMS", "Joomla, Drupal, Magento, PrestaShop, OpenCart…"),
    "hosted": ("Hosted website builder", "Shopify, Wix, Squarespace, Webflow, GoDaddy, Weebly…"),
    "static": ("Static HTML site", "Plain HTML/CSS, or a static site generator (Hugo, Jekyll, Eleventy…)"),
    "other": ("Something else", "ASP.NET, Java, Python, Ruby… or not sure"),
}

# (platform, framework name, regex on html, header name -> regex, cookie regex)
SIGNS = [
    ("hosted", "Shopify", r"cdn\.shopify\.com|Shopify\.theme", {"x-shopify-stage": ".", "x-shopid": "."}, None),
    ("hosted", "Wix", r"static\.wixstatic\.com|<meta[^>]+generator[^>]+Wix", {"x-wix-request-id": "."}, None),
    ("hosted", "Squarespace", r"static1\.squarespace\.com|<meta[^>]+generator[^>]+Squarespace", {}, None),
    ("hosted", "Webflow", r"data-wf-site=|<meta[^>]+generator[^>]+Webflow", {}, None),
    ("hosted", "GoDaddy Website Builder", r"img1\.wsimg\.com|<meta[^>]+generator[^>]+Go Daddy", {}, None),
    ("hosted", "Weebly", r"editmysite\.com|weebly\.com/", {}, None),
    ("wordpress", "WordPress", r"/wp-content/|/wp-includes/|<meta[^>]+generator[^>]+WordPress|api\.w\.org", {"link": r"api\.w\.org"}, None),
    ("cms", "Joomla", r"<meta[^>]+generator[^>]+Joomla|/media/jui/|/components/com_", {}, None),
    ("cms", "Drupal", r"<meta[^>]+generator[^>]+Drupal|drupal-settings-json|/sites/default/files/", {"x-generator": "Drupal", "x-drupal-cache": "."}, None),
    ("cms", "Magento", r"Mage\.Cookies|/static/version\d+/|mage/cookies", {"x-magento-cache-debug": ".", "x-magento-tags": "."}, None),
    ("cms", "PrestaShop", r"prestashop|<meta[^>]+generator[^>]+PrestaShop", {}, r"PrestaShop-"),
    ("cms", "OpenCart", r"catalog/view/theme|route=common/home", {}, r"OCSESSID"),
    ("javascript", "Next.js", r"__NEXT_DATA__|/_next/static/", {"x-powered-by": "Next\\.js"}, None),
    ("javascript", "Nuxt", r"__NUXT__|/_nuxt/", {}, None),
    ("javascript", "Gatsby", r"___gatsby|/page-data/", {}, None),
    ("javascript", "SvelteKit", r"__sveltekit|/_app/immutable/", {}, None),
    ("javascript", "Remix", r"__remixContext", {}, None),
    ("javascript", "Angular", r"\sng-version=|<app-root", {}, None),
    ("javascript", "Vue", r"\sdata-v-[0-9a-f]{6,}|<div id=\"app\"></div>", {}, None),
    ("javascript", "React", r"data-reactroot|<div id=\"root\"></div>|react-dom", {}, None),
    ("php", "Laravel", r"<meta name=\"csrf-token\"|livewire", {}, r"laravel_session|XSRF-TOKEN"),
    ("php", "CodeIgniter", r"", {}, r"ci_session"),
    ("php", "Symfony", r"", {"x-debug-token": "."}, r"sf_redirect"),
    ("php", "PHP", r"\.php(\?|\"|')", {"x-powered-by": "PHP"}, r"PHPSESSID"),
    ("other", "ASP.NET", r"__VIEWSTATE", {"x-aspnet-version": ".", "x-powered-by": "ASP\\.NET"}, r"ASP\.NET_SessionId"),
]


def detect(home: Page) -> dict:
    """Best guess of the platform, with the evidence, from the home page HTML, headers and cookies."""
    html = home.html or ""
    h = home.headers or {}
    cookies = " ".join(getattr(home, "cookies", None) or [h.get("set-cookie", "")])
    hits = []
    for plat, name, rx, hdrs, ck in SIGNS:
        ev = []
        if rx and re.search(rx, html, re.I):
            ev.append("page code")
        for k, v in hdrs.items():
            if h.get(k) and re.search(v, h[k], re.I):
                ev.append(f"{k} header")
        if ck and re.search(ck, cookies, re.I):
            ev.append("cookie")
        if ev:
            hits.append((plat, name, ev))
    if not hits:
        n_scripts = len(re.findall(r"<script\b", html, re.I))
        return {"platform": "static" if n_scripts <= 6 and not cookies else "other", "name": "Static HTML" if n_scripts <= 6 and not cookies else "Unknown",
                "confidence": "low", "evidence": ["no framework or CMS signature found"]}
    plat, name, ev = hits[0]
    # a JavaScript framework served by PHP (e.g. Laravel + Vue) counts as PHP; React inside WordPress counts as WordPress
    if plat == "javascript" and any(p == "php" and n != "PHP" for p, n, _ in hits):
        plat, name, ev = next(x for x in hits if x[0] == "php")
    also = [n for p, n, _ in hits[1:] if n != name][:3]
    return {"platform": plat, "name": name, "confidence": "high" if len(ev) > 1 or plat in ("hosted", "wordpress", "cms") else "medium",
            "evidence": ev, "also": also}


# ---------------------------------------------------------------- checks for every platform
SECRET_PATTERNS = [
    ("AWS access key", r"\bAKIA[0-9A-Z]{16}\b", "critical"),
    ("Stripe secret key", r"\bsk_live_[0-9a-zA-Z]{20,}", "critical"),
    ("Private key", r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----", "critical"),
    ("Slack token", r"\bxox[baprs]-[0-9A-Za-z-]{10,}", "high"),
    ("GitHub token", r"\bgh[pousr]_[A-Za-z0-9]{36,}", "critical"),
    ("SendGrid API key", r"\bSG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}\b", "high"),
    ("Mailgun API key", r"\bkey-[0-9a-f]{32}\b", "medium"),
    ("Twilio API key", r"\bSK[0-9a-f]{32}\b", "medium"),
]


def _same_site_scripts(home: Page, base: str, limit: int = 6) -> list[str]:
    if not home.soup:
        return []
    out = []
    for s in home.soup.find_all("script", src=True):
        u = urljoin(home.final_url, s["src"])
        if same_site(u, base) and u not in out:
            out.append(u)
    return out[:limit]


async def _fetch_scripts(c, urls: list[str]) -> list[tuple[str, str, int]]:
    async def one(u):
        r = await probe(c, u, max_bytes=1_500_000)
        return u, r.get("body") or "", int(r.get("headers", {}).get("content-length") or len((r.get("body") or "").encode()))
    return await gather_limited([one(u) for u in urls], 6)


def _secrets_in(texts: list[tuple[str, str]]) -> list[dict]:
    found = []
    for where, text in texts:
        for label, rx, sev in SECRET_PATTERNS:
            m = re.search(rx, text or "")
            if m:
                v = m.group(0)
                found.append({"label": label, "where": where, "severity": sev, "sample": v[:6] + "…" + v[-3:] if len(v) > 12 else v[:4] + "…"})
    return found


async def check(c, home: Page, pages: list[Page], platform: str, base: str, detected: dict) -> tuple[list[dict], dict]:
    """Platform checks. Returns (findings, info) where info["checks"] is the checklist shown in the report."""
    out: list[dict] = []
    checks: list[dict] = []

    def chk(name, ok, detail=""):
        checks.append({"name": name, "ok": ok, "detail": detail})

    scripts = _same_site_scripts(home, base)
    bodies = await _fetch_scripts(c, scripts) if scripts else []

    # secrets published in the page or its own scripts (any platform)
    sec = _secrets_in([("home page", home.html)] + [(u, b) for u, b, _ in bodies])
    chk("No secret keys in the page or its scripts", not sec, ", ".join(f"{s['label']} in {s['where']}" for s in sec[:3]))
    if sec:
        worst = "critical" if any(s["severity"] == "critical" for s in sec) else "high"
        out.append(finding("plat.secrets", "security", f"Secret key published in the website code ({sec[0]['label']})", worst,
                           "Anyone can copy a key from the page source and use it: send email, charge cards or read data in your name.",
                           "Revoke the key at the provider now, create a new one, and keep it on the server only (environment variable), never in browser code.",
                           detail="; ".join(f"{s['label']} in {s['where']} ({s['sample']})" for s in sec[:5]), evidence=sec, owner="expert", effort="30 minutes"))

    # soft 404: a page that does not exist must answer 404 (search engines index the error pages otherwise)
    miss = await fetch_page(c, base.rstrip("/") + f"/isigma-missing-page-{_secrets.token_hex(4)}")
    soft = miss.status == 200 and not re.search(r"404|not found|page (?:does not|doesn't) exist|nicht gefunden|introuvable", miss.html or "", re.I)
    chk("Missing pages answer 404", not soft if miss.status else None, f"HTTP {miss.status}" if miss.status else (miss.error or ""))
    if soft:
        out.append(finding("plat.soft404", "seo", "Pages that do not exist answer “200 OK” (soft 404)", "low",
                           "Search engines can index endless empty pages and waste their crawl budget on them; broken links stay hidden.",
                           "Return HTTP status 404 for unknown addresses (in single-page apps: from the server or the hosting rewrite rules).",
                           detail=miss.final_url, effort="30 minutes", owner="expert"))

    if platform == "javascript":
        out += await _javascript(c, home, bodies, detected, chk)
    elif platform == "php":
        out += await _php(c, home, base, chk)
    elif platform == "cms":
        out += await _cms(c, home, base, detected, chk)
    elif platform == "hosted":
        tp = sorted({urlparse(urljoin(home.final_url, s["src"])).netloc for s in (home.soup.find_all("script", src=True) if home.soup else [])
                     if not same_site(urljoin(home.final_url, s["src"]), base)})
        chk("Apps and third-party scripts kept small", len(tp) <= 15, f"{len(tp)} outside script domains")
        if len(tp) > 15:
            out.append(finding("plat.apps", "performance", f"{len(tp)} apps and outside services load scripts on every page", "medium",
                               "Every app adds scripts that slow the page and can break it. Uninstalled apps often leave their code in the theme.",
                               "Remove apps you no longer use, and check the theme code for leftovers of removed apps.",
                               detail=", ".join(tp[:20]), effort="1 hour", owner="you"))
    elif platform == "static":
        chk("No server-side code to attack", True, "static site: most server risks do not apply")
    return out, {"checks": checks, "scripts_checked": len(bodies)}


async def _javascript(c, home: Page, bodies, detected: dict, chk) -> list[dict]:
    out = []
    # content without JavaScript: what search engines, link previews and slow phones see first
    text = ""
    if home.soup:
        body = home.soup.body
        if body:
            text = re.sub(r"\s+", " ", " ".join(t for t in body.find_all(string=True) if t.parent and t.parent.name not in ("script", "style", "noscript", "template"))).strip()
    ssr = len(text) >= 250
    chk("Content is in the HTML (server-side rendered)", ssr, f"{len(text)} characters of text before JavaScript runs")
    if not ssr:
        out.append(finding("plat.js_no_ssr", "seo", "The page is empty until JavaScript runs", "high",
                           "Google renders JavaScript late and other search engines, AI crawlers and social previews often not at all, "
                           "so they may see an empty page. Phones also show nothing until the scripts finish.",
                           "Render the main content on the server (Next.js / Nuxt / SvelteKit server rendering or static generation, or prerendering for a plain React / Vue app).",
                           detail=f"Only {len(text)} characters of text in the HTML", effort="1–3 days", owner="expert"))
    # public source maps reveal the original source code
    maps = []
    for u, b, _ in bodies:
        m = re.search(r"//# sourceMappingURL=([^\s'\"]+)", b[-500:])
        if m and not m.group(1).startswith("data:"):
            maps.append(urljoin(u, m.group(1)))
    exposed = []
    for mu in maps[:4]:
        r = await probe(c, mu, max_bytes=400)
        if r["status"] == 200 and '"mappings"' in (r.get("body") or ""):
            exposed.append(mu)
    chk("Source maps are not public", not exposed, ", ".join(exposed[:2]))
    if exposed:
        out.append(finding("plat.sourcemaps", "security", "The app's original source code is public (source maps)", "medium",
                           "Source maps rebuild the readable source code: comments, internal API addresses and logic become easy to study for attackers.",
                           "Do not upload .map files to production (e.g. productionBrowserSourceMaps: false in Next.js, build.sourcemap: false in Vite), or block them on the server.",
                           detail=", ".join(exposed[:3]), effort="30 minutes", owner="expert"))
    # bundle size
    kb = round(sum(n for _, _, n in bodies) / 1024)
    chk("JavaScript on the home page under 1 MB", kb < 1024 if bodies else None, f"{kb} KB in {len(bodies)} files")
    if kb >= 1024:
        out.append(finding("plat.js_bundle", "performance", f"{kb:,} KB of the site's own JavaScript on the home page", "medium" if kb < 2048 else "high",
                           "Phones must download, parse and run all of it before the page reacts to taps.",
                           "Split the code per page (dynamic imports), remove unused libraries and check the bundle with a bundle analyzer.",
                           effort="1–2 days", owner="expert"))
    # framework version shown to everyone
    pb = (home.headers or {}).get("x-powered-by", "")
    ngv = re.search(r'ng-version="([\d.]+)"', home.html or "")
    leak = pb if re.search(r"next\.js|nuxt|express", pb, re.I) else (f"Angular {ngv.group(1)}" if ngv else "")
    chk("Framework version not announced", not leak, leak)
    if leak:
        out.append(finding("plat.js_version", "security", f"The site announces its framework: {leak}", "low",
                           "Attackers look up known flaws for the exact version.",
                           "Hide it (Next.js: poweredByHeader: false; Express: app.disable('x-powered-by')).", effort="10 minutes", owner="expert"))
    return out


PHP_EOL = {(5,): "2018", (7, 0): "2019", (7, 1): "2019", (7, 2): "2020", (7, 3): "2021", (7, 4): "2022", (8, 0): "2023", (8, 1): "2025"}


async def _php(c, home: Page, base: str, chk) -> list[dict]:
    out = []
    pb = (home.headers or {}).get("x-powered-by", "")
    m = re.search(r"PHP/(\d+)\.(\d+)", pb)
    if m:
        ver = (int(m.group(1)), int(m.group(2)))
        eol = PHP_EOL.get(ver) or PHP_EOL.get(ver[:1]) if ver < (8, 2) else None
        chk("PHP version still gets security fixes", not eol, f"PHP {ver[0]}.{ver[1]}" + (f" (no fixes since {eol})" if eol else ""))
        if eol:
            out.append(finding("plat.php_eol", "security", f"PHP {ver[0]}.{ver[1]} no longer gets security fixes (since {eol})", "high",
                               "New PHP flaws are never patched on this version, and many libraries no longer support it.",
                               "Move the site to PHP 8.3 or newer (hosting panel → PHP version), after testing on a copy.", effort="1–4 hours", owner="you"))
        chk("PHP version not announced", False, pb)
    else:
        chk("PHP version not announced", True, "")
    # debug / error pages that print code, paths or secrets
    r = await fetch_page(c, base.rstrip("/") + f"/isigma-debug-check-{_secrets.token_hex(3)}?id[]=1&page=%27")
    dbg = re.search(r"Whoops[,!]|Ignition|Symfony\\Component\\ErrorHandler|Stack trace:|Fatal error</b>|APP_DEBUG|in <b>/[^<]+\.php</b> on line", r.html or "")
    chk("Error pages do not show code (debug off)", not dbg, dbg.group(0) if dbg else "")
    if dbg:
        out.append(finding("plat.php_debug", "security", "Error pages show code and server details (debug mode is on)", "high",
                           "Debug pages reveal file paths, code and sometimes passwords and keys (Laravel's debug page shows the environment).",
                           "Turn debug off in production (Laravel: APP_DEBUG=false; plain PHP: display_errors=Off) and log errors instead.",
                           detail=dbg.group(0), effort="10 minutes", owner="expert"))
    warn = re.search(r"<b>(Warning|Notice|Deprecated|Parse error)</b>:", home.html or "")
    chk("No PHP warnings printed on pages", not warn, warn.group(0) if warn else "")
    if warn:
        out.append(finding("plat.php_warnings", "ui", "PHP warnings are printed on the page", "medium",
                           "Visitors see technical messages, and the messages reveal server paths.",
                           "Fix the warning, and set display_errors=Off in production.", detail=warn.group(0), effort="30 minutes", owner="expert"))
    pub = []
    for path in ("/composer.json", "/composer.lock", "/vendor/composer/installed.json", "/artisan", "/storage/logs/laravel.log"):
        x = await probe(c, base.rstrip("/") + path, max_bytes=300)
        b = x.get("body") or ""
        if x["status"] == 200 and ("{" in b[:5] or "laravel" in b.lower() or "#!/usr/bin/env php" in b or "local.ERROR" in b):
            pub.append(path)
    chk("Composer and app files are not public", not pub, ", ".join(pub))
    if pub:
        out.append(finding("plat.php_files", "security", f"Internal application files can be downloaded ({', '.join(pub[:3])})", "high" if any("log" in p for p in pub) else "medium",
                           "They list every library and version (easy to match with known flaws); logs can contain personal data and keys.",
                           "Point the web server at the public/ folder only (Laravel), or block these paths.", detail=", ".join(pub), effort="30 minutes", owner="expert"))
    return out


async def _cms(c, home: Page, base: str, detected: dict, chk) -> list[dict]:
    out = []
    name = detected.get("name") or ""
    files = {"Joomla": [("/administrator/manifests/files/joomla.xml", r"<version>([\d.]+)</version>")],
             "Drupal": [("/CHANGELOG.txt", r"Drupal (\d+\.\d+)"), ("/core/CHANGELOG.txt", r"Drupal (\d+\.\d+)")],
             "Magento": [("/magento_version", r"Magento/([\d.]+)")]}.get(name, [])
    ver = None
    for path, rx in files:
        x = await probe(c, base.rstrip("/") + path, max_bytes=3000)
        m = re.search(rx, x.get("body") or "") if x["status"] == 200 else None
        if m:
            ver = m.group(1)
            break
    chk(f"{name or 'CMS'} version not public", ver is None if files else None, ver or "")
    eol = (name == "Joomla" and ver and ver.startswith(("1.", "2.", "3."))) or (name == "Drupal" and ver and ver.split(".")[0] in ("6", "7", "8", "9"))
    if ver:
        out.append(finding("plat.cms_version", "updates" if eol else "security",
                           f"{name} {ver}" + (" is past its end of life" if eol else " version is public"), "high" if eol else "low",
                           "End-of-life versions get no security fixes." if eol else "Attackers look up known flaws for the exact version.",
                           f"Upgrade to a supported {name} version." if eol else "Block access to the version file on the server.",
                           effort="1–3 days" if eol else "10 minutes", owner="expert"))
    admin = {"Joomla": "/administrator/", "Drupal": "/user/login", "Magento": "/admin", "PrestaShop": "/admin", "OpenCart": "/admin/"}.get(name)
    if admin:
        x = await probe(c, base.rstrip("/") + admin, max_bytes=2000)
        open_ = x["status"] == 200 and re.search(r"password|login", x.get("body") or "", re.I)
        chk("Admin login not at the default address", not open_, admin if open_ else "")
        if open_:
            out.append(finding("plat.cms_admin", "security", f"The {name} admin login is at the default address ({admin})", "low",
                               "Bots try passwords on default admin addresses all day.",
                               "Turn on two-factor login and rate limiting for the admin, or restrict it to your IP addresses.", effort="30 minutes", owner="expert"))
    return out


# ---------------------------------------------------------------- after the browser run, and for hosted platforms
def render_findings(rendered: dict, platform: str) -> list[dict]:
    if platform != "javascript" or not rendered.get("available"):
        return []
    msgs = [m for side in ("desktop", "mobile") for m in (rendered.get(side) or {}).get("console_errors", []) + (rendered.get(side) or {}).get("page_errors", [])]
    hyd = [m for m in msgs if re.search(r"hydrat|Minified React error #(418|423|425)|did not match", m, re.I)]
    if not hyd:
        return []
    return [finding("plat.js_hydration", "ui", "The page is rebuilt in the browser because server and browser disagree (hydration errors)", "medium",
                    "The visible page flickers or resets, buttons can stop working, and the page loads slower.",
                    "Make server and browser render the same content (dates, random values and browser-only code are the usual causes).",
                    detail=hyd[0][:200], effort="2–4 hours", owner="expert")]


MANAGED = {"sec.headers", "sec.csp", "sec.version_leak", "sec.tls_old", "sec.no_redirect", "perf.compression", "perf.cache_headers", "perf.ttfb", "sec.dir_listing"}


def adjust_for_hosted(findings: list[dict], name: str) -> None:
    """On hosted builders the server is run by the platform: report those results without lowering the grade."""
    for f in findings:
        if f["id"] in MANAGED:
            f["severity"], f["priority"], f["owner"] = "info", "P4", "you"
            f["action"] = f"Managed by {name}: you cannot change this setting yourself. " + f.get("action", "")
            f["fix"] = None


# Fix instructions written for any website (no WordPress plugins, no Connector), used when the site is not WordPress.
NEUTRAL_ACTIONS = {
    "seo.sitemap": "Publish an XML sitemap at /sitemap.xml that lists your pages (most frameworks, CMSs and site builders have a "
                   "sitemap setting or package), add a 'Sitemap:' line to robots.txt and submit it in Google Search Console.",
    "seo.description": "Add a unique <meta name=\"description\"> of 120–160 characters to the <head> of each page listed.",
    "seo.canonical": "Add <link rel=\"canonical\" href=\"…\"> with the page's own full address to the <head> of every page.",
    "seo.og": "Add og:title, og:description and og:image meta tags to the <head> of every page.",
    "perf.ttfb": "Turn on page caching (on the server or a CDN), then look for slow database queries and slow server code.",
    "perf.css_count": "Bundle and minify the CSS files in the build step, and remove CSS the page does not use.",
    "perf.image_format": "Convert images to WebP or AVIF in the build step, or turn on the host's / CDN's image optimization.",
    "perf.render_blocking": "Add defer (or async) to scripts in the <head> that the first view does not need.",
    "ui.js_errors": "Open the page with the browser console, find the script that throws the error (see the details) and fix it "
                    "or roll back its last change.",
    "ui.css_broken": "Find what changed (a deploy, a renamed or deleted file, a build step), restore the file or fix the link, then clear the CDN cache.",
    "ui.broken_js": "Restore the missing script files or fix the links to them, then clear the CDN cache.",
}


def neutralize(findings: list[dict]) -> None:
    """The site is not WordPress: make every fix instruction about the site's own code and hosting, never about plugins or the Connector."""
    for f in findings:
        base = next((k for k in NEUTRAL_ACTIONS if f["id"] == k or f["id"].startswith(k + ".")), None)
        a = f.get("action") or ""
        if base:
            a = NEUTRAL_ACTIONS[base]
        a = a.replace(" (applied in WordPress itself, scoped to the affected elements only, reversible). ", ": ")
        a = a.replace(", or connect WordPress so the inside checks still run.", ".").replace(", or connect WordPress so the inside checks run.", ".")
        f["action"] = a


def summary(declared: str | None, detected: dict, used: str, connector: bool, info: dict) -> dict:
    lab = PLATFORMS.get(used, PLATFORMS["other"])[0]
    return {"declared": declared, "detected": detected, "used": used, "label": lab,
            "name": detected.get("name") if detected.get("platform") == used else lab,
            "mode": "connector" if connector else "link",
            "mismatch": bool(declared and declared not in ("auto", detected.get("platform")) and detected.get("confidence") in ("high", "medium")),
            "checks": info.get("checks", [])}
