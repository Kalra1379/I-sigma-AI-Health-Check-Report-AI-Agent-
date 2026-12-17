"""Security checks from the outside: no login and nothing changed on the site.

HTTPS and certificate, security headers, version disclosure, exposed files,
XML-RPC, user enumeration, directory listing, mixed content, cookies.
"""
from __future__ import annotations

import asyncio
import re
import socket
import ssl
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx

from .findings import finding
from .http import Page, probe

HEADERS = [
    ("strict-transport-security", "HSTS", "Tells browsers to always use the encrypted connection."),
    ("x-content-type-options", "X-Content-Type-Options", "Stops browsers guessing file types (blocks some attacks)."),
    ("x-frame-options", "X-Frame-Options", "Stops other sites showing yours in a frame to trick visitors (clickjacking)."),
    ("referrer-policy", "Referrer-Policy", "Controls what page addresses are shared with other sites."),
    ("permissions-policy", "Permissions-Policy", "Blocks camera, microphone and location access the site does not need."),
]
# Same list as ISigma_Playbooks::QUARANTINE in the WordPress plugin
QUARANTINABLE = {"readme.html", "license.txt", "wp-content/debug.log", "wp-config.php.bak", "wp-config.php~",
                 "wp-config.old", "backup.zip", "backup.sql", "database.sql", "phpinfo.php", "info.php", ".env"}

EXPOSED = [
    ("/.env", "Environment file with passwords", "critical", r"(DB_|APP_KEY|PASSWORD|SECRET)"),
    ("/.git/HEAD", "Source-code history (.git folder)", "high", r"ref: refs/"),
    ("/wp-config.php.bak", "Backup of wp-config.php (database password)", "critical", r"DB_PASSWORD"),
    ("/wp-config.php~", "Editor backup of wp-config.php", "critical", r"DB_PASSWORD"),
    ("/wp-config.old", "Old copy of wp-config.php", "critical", r"DB_PASSWORD"),
    ("/wp-content/debug.log", "WordPress debug log", "high", r"(PHP (Warning|Notice|Fatal)|Stack trace)"),
    ("/backup.zip", "Site backup archive", "critical", None),
    ("/backup.sql", "Database dump", "critical", r"(CREATE TABLE|INSERT INTO)"),
    ("/database.sql", "Database dump", "critical", r"(CREATE TABLE|INSERT INTO)"),
    ("/phpinfo.php", "phpinfo() page (server details)", "high", r"PHP Version"),
    ("/info.php", "phpinfo() page (server details)", "high", r"PHP Version"),
]


def _cert_info(host: str, port: int = 443) -> dict:
    # Verify against the Mozilla CA bundle (certifi, the same one browsers trust) and the system store:
    # Windows' Python store often lacks roots, which made valid certificates look broken.
    try:
        import certifi
        cafiles = [certifi.where(), None]
    except ImportError:
        cafiles = [None]
    last = None
    for cafile in cafiles:
        ctx = ssl.create_default_context(cafile=cafile) if cafile else ssl.create_default_context()
        try:
            with socket.create_connection((host, port), timeout=8) as sock:
                with ctx.wrap_socket(sock, server_hostname=host) as s:
                    cert = s.getpeercert()
                    proto = s.version()
            break
        except ssl.SSLCertVerificationError as e:
            last = e
    else:
        raise last
    exp = datetime.strptime(cert["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
    issuer = dict(x[0] for x in cert.get("issuer", ()))
    return {"expires": exp.isoformat(), "days_left": (exp - datetime.now(timezone.utc)).days,
            "issuer": issuer.get("organizationName", ""), "protocol": proto}


async def check(c: httpx.AsyncClient, page: Page, base: str, is_wp: bool) -> tuple[list[dict], dict]:
    out: list[dict] = []
    info: dict = {}
    host = urlparse(base).hostname or ""
    h = page.headers

    # HTTPS and certificate
    if not page.final_url.startswith("https://"):
        out.append(finding("sec.https", "security", "The site does not use HTTPS", "critical",
                           "Browsers mark the site “Not secure”, and form data (logins, orders) travels unencrypted.",
                           "Install a free certificate and redirect all traffic to https.", effort="30 minutes",
                           owner="expert"))
    else:
        try:
            info["tls"] = await asyncio.to_thread(_cert_info, host)
            dl = info["tls"]["days_left"]
            if dl < 14:
                out.append(finding("sec.cert_expiry", "security", f"SSL certificate expires in {dl} days",
                                   "critical" if dl < 3 else "high",
                                   "When it expires, browsers block visitors with a full-page security warning.",
                                   "Renew the certificate (or fix auto-renewal in the hosting panel).",
                                   detail=info["tls"]["expires"], effort="15 minutes", owner="you"))
            if info["tls"]["protocol"] in ("TLSv1", "TLSv1.1"):
                out.append(finding("sec.tls_old", "security", f"Outdated encryption ({info['tls']['protocol']})", "medium",
                                   "Old encryption protocols are insecure and blocked by modern browsers.",
                                   "Enable TLS 1.2/1.3 only in the hosting or CDN settings.", owner="you"))
        except ssl.SSLCertVerificationError as e:
            out.append(finding("sec.cert_invalid", "security", "The SSL certificate is not valid", "critical",
                               "Visitors see a security warning and most will leave.",
                               "Reissue a valid certificate for this domain.", detail=str(e)[:160], owner="you"))
        except Exception:
            pass
        http_probe = await probe(c, base.replace("https://", "http://", 1), max_bytes=200)
        if http_probe["status"] and not http_probe["final_url"].startswith("https://"):
            out.append(finding("sec.no_redirect", "security", "http:// does not redirect to https://", "medium",
                               "Visitors who type the address may stay on the unencrypted version.",
                               "Force the https redirect.", playbook="toggle",
                               params={"setting": "force_https_redirect", "value": True}, effort="5 minutes"))

    # Security headers
    csp = h.get("content-security-policy", "")
    # A CSP frame-ancestors rule does the same job as X-Frame-Options (and replaces it), so it is not "missing" then.
    covered = {"x-frame-options"} if "frame-ancestors" in csp.lower() else set()
    missing = [(n, why) for k, n, why in HEADERS if k not in h and k not in covered]
    if missing:
        lines = {"HSTS": "Strict-Transport-Security: max-age=31536000", "X-Content-Type-Options": "X-Content-Type-Options: nosniff",
                 "X-Frame-Options": "X-Frame-Options: SAMEORIGIN", "Referrer-Policy": "Referrer-Policy: strict-origin-when-cross-origin",
                 "Permissions-Policy": "Permissions-Policy: camera=(), microphone=(), geolocation=()"}
        out.append(finding("sec.headers", "security",
                           f"{len(missing)} browser security setting{'s are' if len(missing) != 1 else ' is'} missing ({', '.join(n for n, _ in missing)})",
                           "medium" if len(missing) >= 3 else "low",
                           "These settings tell visitors' browsers to block common attacks, such as another site showing yours "
                           "inside a hidden frame to trick people into clicking (clickjacking). They cost nothing and do not change how the site looks.",
                           "Add these response headers in the web server or CDN settings: "
                           + "; ".join(lines[n] for n, _ in missing) + ". Then check that every page still looks the same.",
                           detail="; ".join(f"{n}: {w}" for n, w in missing), evidence=[n for n, _ in missing],
                           playbook="toggle", params={"setting": "security_headers", "value": True}, effort="5 minutes"))
    if not csp or csp.strip() == "upgrade-insecure-requests":
        out.append(finding("sec.csp", "security", "No Content-Security-Policy limits which scripts can run", "info",
                           "A CSP is the strongest defence against injected scripts, but must be tuned per site.",
                           "Start with a report-only policy and tighten it after a week of reports.", owner="expert"))

    # Version disclosure
    leaks = []
    if re.search(r"\d", h.get("server", "")):
        leaks.append(f"Server: {h['server']}")
    if "x-powered-by" in h:
        leaks.append(f"X-Powered-By: {h['x-powered-by']}")
    gen = page.soup.find("meta", attrs={"name": "generator"}) if page.soup else None
    if gen and re.search(r"\d", gen.get("content", "")):
        leaks.append(f"generator: {gen['content']}")
    if leaks:
        out.append(finding("sec.version_leak", "security", "Software versions are visible to anyone", "low",
                           "Attackers use version numbers to pick which known flaws to try.",
                           "Hide version numbers from page code and response headers.", detail="; ".join(leaks),
                           playbook="toggle" if is_wp else None, params={"setting": "hide_versions", "value": True},
                           effort="2 minutes"))

    # Cookies: every Set-Cookie header separately (dates like "expires=Thu, 10 Dec" contain commas),
    # judged by its attributes only; the report shows cookie names, never their values
    if page.final_url.startswith("https"):
        insecure = []
        for ck in page.cookies or ([page.headers["set-cookie"]] if page.headers.get("set-cookie") else []):
            parts = [p.strip() for p in ck.split(";")]
            name = parts[0].split("=", 1)[0].strip()
            attrs = {p.split("=", 1)[0].strip().lower() for p in parts[1:]}
            if name and "secure" not in attrs:
                insecure.append(name)
        if insecure:
            out.append(finding("sec.cookie", "security", f"{len(insecure)} cookie{'s are' if len(insecure) > 1 else ' is'} sent without the Secure flag", "low",
                               "Cookies without Secure can leak over unencrypted connections.",
                               "Mark cookies Secure (and HttpOnly where scripts do not need them).", detail="Cookies: " + ", ".join(insecure[:8]), owner="expert"))

    # Exposed files
    async def exposed(path, label, sev, pat):
        r = await probe(c, base + path, max_bytes=2048)
        if r["status"] == 200 and r["final_url"].rstrip("/").endswith(path.rstrip("/")):
            body = r["body"]
            if "<html" in body.lower()[:400] and path not in ("/phpinfo.php", "/info.php"):
                return None  # a 200 page that is really the site's 404 template
            if pat and not re.search(pat, body):
                return None
            return finding(f"sec.exposed{path.replace('/', '.')}", "security", f"Public file: {label}", sev,
                           "Anyone on the internet can download this file. It can contain passwords or private data.",
                           "Delete the file from the server and rotate any passwords it contains.", detail=base + path,
                           # only files the Connector is allowed to move to quarantine (not a whole .git folder)
                           playbook="delete_file" if is_wp and path.lstrip("/") in QUARANTINABLE else None,
                           params={"file": path.lstrip("/")},
                           effort="10 minutes")
        return None
    out += [f for f in await asyncio.gather(*(exposed(*e) for e in EXPOSED)) if f]

    if is_wp:
        # XML-RPC
        x = await probe(c, base + "/xmlrpc.php", method="POST", max_bytes=1500,
                        content="<?xml version='1.0'?><methodCall><methodName>system.listMethods</methodName></methodCall>",
                        headers={"Content-Type": "text/xml"})
        if x["status"] == 200 and "methodResponse" in x["body"]:
            out.append(finding("sec.xmlrpc", "security", "XML-RPC is open", "medium",
                               "XML-RPC lets bots try hundreds of passwords in one request and is used for spam pingbacks.",
                               "Turn off XML-RPC (Jetpack and the mobile app use the REST API instead).",
                               detail=f"{base}/xmlrpc.php answered a test request with its list of methods (it accepts logins).",
                               playbook="toggle", params={"setting": "disable_xmlrpc", "value": True}, effort="2 minutes"))
        # User enumeration
        u = await probe(c, base + "/wp-json/wp/v2/users", max_bytes=4000)
        names = re.findall(r'"slug":"([^"]+)"', u.get("body", "")) if u["status"] == 200 else []
        a = await probe(c, base + "/?author=1", max_bytes=200)
        m = re.search(r"/author/([^/]+)/", a.get("final_url", ""))
        if m:
            names.append(m.group(1))
        names = sorted(set(names))
        if names:
            out.append(finding("sec.user_enum", "security", "Admin usernames are visible to the public", "medium",
                               "Knowing the username is half of a password-guessing attack.",
                               "Block the user list in the REST API and the ?author= redirect.",
                               detail="Found: " + ", ".join(names[:6]), evidence=names[:6],
                               playbook="toggle", params={"setting": "block_user_enumeration", "value": True},
                               effort="2 minutes"))
        # Directory listing and readme
        d = await probe(c, base + "/wp-content/uploads/", max_bytes=2000)
        if d["status"] == 200 and "Index of" in d["body"]:
            out.append(finding("sec.dir_listing", "security", "Folder contents can be browsed", "medium",
                               "Anyone can list every uploaded file, including private documents.",
                               "Turn off directory listing.", playbook="toggle",
                               params={"setting": "block_directory_listing", "value": True}, effort="2 minutes"))
        rd = await probe(c, base + "/readme.html", max_bytes=1500)
        if rd["status"] == 200 and "WordPress" in rd["body"]:
            out.append(finding("sec.readme", "security", "The WordPress readme file is public", "low",
                               "It confirms the site runs WordPress and helps attackers fingerprint it.",
                               "Delete readme.html (WordPress re-adds it on updates; the agent removes it again).",
                               playbook="delete_file", params={"file": "readme.html"}, effort="1 minute"))
        lg = await probe(c, base + "/wp-login.php", max_bytes=200)
        info["login_page_public"] = lg["status"] == 200
    return out, info
