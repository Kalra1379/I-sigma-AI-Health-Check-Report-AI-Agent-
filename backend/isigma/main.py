"""iSigma API and dashboard server.

    python -m uvicorn isigma.main:app --app-dir backend --port 8000   →  http://localhost:8000
"""
from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import secrets
import time
import zipfile
from urllib.parse import urlparse
from contextlib import asynccontextmanager

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, accounts, billing, db, services
from .agent import chat, fixer, llm, memory, policy, preview
from .config import ROOT, settings
from .connector.client import LATEST_PLUGIN, Connector, ConnectorError, for_site
from .monitor import scheduler, schedules, status_page
from .reports import builder, export, monthly
from .scanner import database, malware, render, vulns
from .scanner import platform as platform_mod
from .scanner.http import normalize_url, origin

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    stop = asyncio.Event()
    task = asyncio.create_task(scheduler.loop(stop)) if settings.enable_scheduler else None
    accounts.seed_super()
    try:
        services.repair_saved_scans()  # old checks: drop findings the scanner now knows are false positives
    except Exception:
        pass
    # Scans interrupted by a restart are marked as failed, not left "running" forever
    for s in db.find("scans", limit=50):
        if s.get("status") == "running":
            db.put("scans", {**s, "status": "error", "error": "Interrupted by a server restart"})
    yield
    stop.set()
    if task:
        await task


app = FastAPI(title="iSigma", version=__version__, lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.allowed_origins, allow_methods=["*"], allow_headers=["*"])
# The Connector zip is the plugin's public source code (no keys inside: each site makes its own Site Key),
# so it downloads with a plain link, also from a new tab, an email or a fresh browser.
PUBLIC = ("/api/health", "/api/check", "/api/scans/", "/api/auth/", "/api/public/", "/api/download/connector.zip")
# Paths a company admin may use before the plan is paid (to pay, see who is signed in, or sign out)
UNPAID_OK = ("/api/auth/", "/api/public/", "/api/health", "/api/meta", "/api/download/connector.zip")
SUPER_ONLY = ("/api/settings/", "/api/companies")


@app.middleware("http")
async def auth(request: Request, call_next):
    p = request.url.path
    # header for API calls; ?token= for report links opened in a new tab
    tok = request.headers.get("authorization", "").removeprefix("Bearer ").strip() or request.query_params.get("token", "")
    user = None
    if tok and settings.admin_token and secrets.compare_digest(tok, settings.admin_token):
        user = accounts.SUPER  # the API token of the server acts as the super admin (scripts, old bookmarks)
    elif tok and settings.login_required:
        user = accounts.from_token(tok)
    if not settings.login_required and not settings.admin_token:
        user = accounts.SUPER  # accounts switched off (ISIGMA_LOGIN=false): one owner, as before 2.2
    accounts.CURRENT.set(user)
    if p.startswith("/api/") and request.method != "OPTIONS" and not p.startswith(PUBLIC):
        if not user:
            return JSONResponse({"detail": "Sign in required"}, status_code=401)
        if user.get("role") != "super":
            if p.startswith(SUPER_ONLY):
                return JSONResponse({"detail": "Only the super admin can do this"}, status_code=403)
            if not p.startswith(UNPAID_OK) and not accounts.paid(accounts.company(user)):
                return JSONResponse({"detail": "Payment required: choose a plan to start"}, status_code=402)
    return await call_next(request)


def _site(site_id: str) -> dict:
    s = db.get("sites", site_id)
    if not s or not accounts.can_see(s):  # a company admin never sees another company's site
        raise HTTPException(404, "Unknown site")
    return s


def _room_for(n: int) -> None:
    """A company can add sites up to its plan's limit (the super admin has no limit)."""
    scope = accounts.company_scope()
    if scope is None:
        return
    c = accounts.company(scope) or {}
    limit = billing.PLANS.get(c.get("plan"), {}).get("sites")
    if limit is not None and len(accounts.visible_sites()) + n > limit:
        raise HTTPException(402, f"Your {billing.PLANS[c['plan']]['name']} plan includes {limit} websites. Upgrade the plan to add more.")


def _own(doc: dict | None, what: str) -> dict:
    """A fix, report or delivery: only when its site is visible to the signed-in user."""
    if not doc or not accounts.can_see(db.get("sites", doc.get("site_id") or "")):
        raise HTTPException(404, f"Unknown {what}")
    return doc


def _scan_finding(site: dict, finding_id: str) -> dict:
    scan = db.get("scans", site.get("last_scan_id") or "")
    f = next((x for x in (scan or {}).get("findings", []) if x["id"] == finding_id), None)
    if not f:
        raise HTTPException(404, "Finding not found in the latest health check")
    return f


# ------------------------------------------------------------------ meta
@app.get("/api/health")
def health():
    return {"ok": True, "version": __version__,
            "ai": {"enabled": llm.enabled(), "model": settings.anthropic_model if llm.enabled() else None,
                   "engine": "claude" if llm.enabled() else "built-in rules"},
            "browser_checks": render.available(), "vulnerability_feeds": vulns.sources(),
            "auth_required": bool(settings.admin_token), "latest_plugin": LATEST_PLUGIN,
            "mail_enabled": export.mail_enabled()}


@app.get("/api/meta")
def meta():
    return {"autonomy": policy.AUTONOMY, "playbooks": policy.PLAYBOOKS,
            "toggles": {k: {"tier": t, "label": l} for k, (t, l) in policy.TOGGLES.items()},
            "platforms": {k: {"label": l, "examples": x} for k, (l, x) in platform_mod.PLATFORMS.items()}}


# ------------------------------------------------------------------ free health check (no site needed)
_FREE: dict[str, list[float]] = {}


@app.post("/api/check")
async def free_check(request: Request, body: dict = Body(...)):
    if not accounts.CURRENT.get():  # anonymous visitor (landing page)
        ip = request.client.host if request.client else "?"
        hits = [t for t in _FREE.get(ip, []) if time.time() - t < 3600]
        if len(hits) >= 6:
            raise HTTPException(429, "You ran 6 free checks in the last hour. Create an account to check more sites.")
        _FREE[ip] = hits + [time.time()]
    url = normalize_url(str(body.get("url", "")))
    if "." not in url.split("//", 1)[-1]:
        raise HTTPException(400, "Enter a website address, for example example.com")
    plat = str(body.get("platform") or "auto")
    scan = await services.start_scan(None, url, deep=bool(body.get("deep", True)), platform=plat if plat in platform_mod.PLATFORMS else None)
    return {"id": scan["id"], "status": scan["status"]}


@app.post("/api/detect")
async def detect_platform(body: dict = Body(...)):
    """What a website is built with (suggestion shown to the owner before a site is added; the owner confirms)."""
    url = normalize_url(str(body.get("url", "")))
    if "." not in url.split("//", 1)[-1]:
        raise HTTPException(400, "Enter a website address, for example example.com")
    from .scanner.http import client, fetch_page
    async with client(timeout=15) as c:
        home = await fetch_page(c, url)
    if home.blocked:
        return {"url": url, "reachable": True, "blocked": home.blocked, "platform": None, "name": None,
                "message": f"{home.blocked} blocked the quick look; pick the platform yourself."}
    if not home.ok:
        return {"url": url, "reachable": False, "platform": None, "message": home.error or f"HTTP {home.status}"}
    d = platform_mod.detect(home)
    return {"url": home.final_url, "reachable": True, **d, "label": platform_mod.PLATFORMS[d["platform"]][0]}


@app.get("/api/scans/{scan_id}")
def get_scan(scan_id: str):
    s = db.get("scans", scan_id)
    if not s:
        raise HTTPException(404, "Unknown scan")
    if s.get("site_id"):
        services.enrich(s, db.get("sites", s["site_id"]))
    return s


# ------------------------------------------------------------------ sites
@app.get("/api/sites")
def list_sites():
    out = []
    for s in accounts.visible_sites(500):
        fixes = db.find("fixes", s["id"], limit=200)
        month = time.time() - 30 * 86400
        out.append({**services.public_site(s), "approvals": sum(f["status"] == "awaiting_approval" for f in fixes),
                    "fixed": sum(f["status"] == "verified" for f in fixes),
                    "fixed_30d": sum(f["status"] == "verified" and f["created"] >= month for f in fixes),
                    "rolled_back_30d": sum(f["status"] == "rolled_back" and f["created"] >= month for f in fixes),
                    "running": sum(f["status"] in ("running", "queued") for f in fixes),
                    "incidents_open": sum(i.get("status") != "resolved" for i in db.find("incidents", s["id"], limit=50))})
    return out


@app.post("/api/sites")
async def add_site(body: dict = Body(...)):
    url = str(body.get("url", "")).strip()
    if not url:
        raise HTTPException(400, "url is required")
    plat = str(body.get("platform") or "auto")
    _room_for(1)
    s = services.create_site(url, body.get("name"), body.get("autonomy", "approve"),
                             plat if plat in platform_mod.PLATFORMS or plat == "auto" else "auto", str(body.get("check_mode") or "link"),
                             company_id=accounts.company_scope())
    db.update("sites", s["id"], last_scan=time.time())
    s = db.get("sites", s["id"])
    await services.start_scan(s, s["url"])
    return services.public_site(s)


@app.post("/api/sites/bulk")
async def add_sites_bulk(body: dict = Body(...)):
    """Add many websites at once (one address per line, or a list). Invalid and duplicate addresses are reported,
    not added. Health checks are queued: at most 3 run at the same time."""
    raw = body.get("urls") or ""
    items = raw if isinstance(raw, list) else re.split(r"[\s,;]+", str(raw))
    autonomy = body.get("autonomy", "approve")
    existing = {s["url"]: s for s in accounts.visible_sites(5000)}
    seen, out = set(), []
    for item in [str(x).strip() for x in items if str(x).strip()][:500]:
        try:
            url = origin(normalize_url(item))
            host = urlparse(url).hostname or ""
            if "." not in host or " " in host or len(host) > 253:
                raise ValueError
        except Exception:
            out.append({"input": item, "status": "invalid", "message": "Not a website address"})
            continue
        if url in seen:
            out.append({"input": item, "url": url, "status": "duplicate", "message": "Listed twice"})
            continue
        seen.add(url)
        if url in existing:
            out.append({"input": item, "url": url, "status": "exists", "site_id": existing[url]["id"], "message": "Already monitored"})
            continue
        try:
            _room_for(1)
        except HTTPException as e:
            out.append({"input": item, "url": url, "status": "invalid", "message": e.detail})
            continue
        s = services.create_site(url, None, autonomy, body.get("platform") if body.get("platform") in platform_mod.PLATFORMS else "auto",
                                 company_id=accounts.company_scope())
        if body.get("scan", True):
            db.update("sites", s["id"], last_scan=time.time())
            await services.start_scan(db.get("sites", s["id"]), s["url"])
        out.append({"input": item, "url": url, "status": "added", "site_id": s["id"], "message": "Health check queued" if body.get("scan", True) else "No health check yet"})
    return {"results": out, "added": sum(r["status"] == "added" for r in out)}


BULK_ACTIONS = ("delete", "scan", "pause", "resume", "autonomy")


@app.post("/api/sites/bulk-action")
async def sites_bulk_action(body: dict = Body(...)):
    """One action on many sites from All sites: delete, run a health check, pause or resume monitoring,
    or set how the agent fixes. Only sites the signed-in account may see are touched; each site gets its own result."""
    action = str(body.get("action", ""))
    if action not in BULK_ACTIONS:
        raise HTTPException(400, "action must be one of " + ", ".join(BULK_ACTIONS))
    ids = list(dict.fromkeys(str(x) for x in (body.get("site_ids") or [])))[:1000]
    if not ids:
        raise HTTPException(400, "Select at least one site")
    value = body.get("value")
    if action == "autonomy" and value not in policy.AUTONOMY:
        raise HTTPException(400, "value must be one of " + ", ".join(policy.AUTONOMY))
    results = []
    for sid in ids:
        s = db.get("sites", sid)
        if not s or not accounts.can_see(s):
            results.append({"site_id": sid, "ok": False, "message": "Unknown site"})
            continue
        try:
            if action == "delete":
                db.delete_site_data(sid)
                msg = "Deleted"
            elif action == "scan":
                if any(x.get("status") == "running" for x in db.find("scans", sid, limit=3)):
                    msg = "A health check is already running"
                else:
                    db.update("sites", sid, last_scan=time.time())
                    await services.start_scan(s, s["url"], autopilot=s.get("autonomy") == "autopilot")
                    msg = "Health check queued"
            elif action in ("pause", "resume"):
                db.update("sites", sid, paused=action == "pause")
                db.log_event(sid, "Monitoring paused" if action == "pause" else "Monitoring resumed", "info")
                msg = "Paused" if action == "pause" else "Resumed"
            else:
                db.update("sites", sid, autonomy=value)
                db.log_event(sid, f"Settings changed: autonomy ({value})", "info")
                msg = "Updated"
            results.append({"site_id": sid, "name": s.get("name"), "ok": True, "message": msg})
        except Exception as e:  # one bad site never stops the others
            results.append({"site_id": sid, "name": s.get("name"), "ok": False, "message": str(e)[:200]})
    return {"action": action, "done": sum(r["ok"] for r in results), "failed": sum(not r["ok"] for r in results),
            "results": results}


@app.get("/api/sites/{site_id}")
def site_detail(site_id: str):
    s = _site(site_id)
    out = services.site_summary(s)
    if out["scan"]:
        services.enrich(out["scan"], s)
    out["fix_stats"] = services.fix_stats(s, out["scan"])
    running =[x for x in db.find("scans", site_id, limit=3) if x.get("status") == "running"]
    out["running_scan"] = running[0] if running else None
    return out


@app.patch("/api/sites/{site_id}")
def update_site(site_id: str, body: dict = Body(...)):
    s = _site(site_id)
    allowed = {"name", "autonomy", "key_pages", "monitor_minutes", "scan_hours", "contact_email",
               "keyword", "alert_email", "alert_webhook", "status_page", "platform", "check_mode", "paused"}
    if "platform" in body and body["platform"] not in platform_mod.PLATFORMS and body["platform"] != "auto":
        raise HTTPException(400, "Unknown platform")
    if "check_mode" in body and body["check_mode"] not in ("link", "connector"):
        raise HTTPException(400, "check_mode must be link or connector")
    upd = {k: v for k, v in body.items() if k in allowed}
    if "autonomy" in upd and upd["autonomy"] not in policy.AUTONOMY:
        raise HTTPException(400, "autonomy must be one of " + ", ".join(policy.AUTONOMY))
    if "paused" in upd:
        upd["paused"] = bool(upd["paused"])
    if "key_pages" in upd:
        upd["key_pages"] = [("/" + p.strip().lstrip("/")) for p in upd["key_pages"] if p.strip()][:6]
    s.update(upd)
    db.put("sites", s)
    db.log_event(site_id, "Settings changed: " + ", ".join(upd), "info")
    return services.public_site(s)


@app.delete("/api/sites/{site_id}")
def delete_site(site_id: str):
    _site(site_id)
    db.delete_site_data(site_id)
    return {"ok": True}


@app.post("/api/sites/{site_id}/connect")
async def connect(site_id: str, body: dict = Body(...)):
    s = _site(site_id)
    key = str(body.get("key", "")).strip()
    if len(key) < 32:
        raise HTTPException(400, "Paste the full Site Key from WP Admin → Settings → iSigma Connector")
    conn = Connector(s["url"], key)
    try:
        st = await conn.status()
    except ConnectorError as e:
        raise HTTPException(400, str(e))
    s["connector"] = {"key": key, "writes_allowed": st.get("writes_allowed"), "plugin_version": st.get("version"),
                      "wp_version": st.get("wp_version"), "last_seen": time.time()}
    if conn.base != s["url"].rstrip("/"):
        s["connector"]["api_base"] = conn.base  # the site redirects (e.g. to https or www): talk to its real address
    if body.get("staging_url") and body.get("staging_key"):
        surl = normalize_url(body["staging_url"]).rstrip("/")
        try:
            await Connector(surl, body["staging_key"]).status()
        except ConnectorError as e:
            raise HTTPException(400, f"Staging: {e}")
        s["staging"] = {"url": surl, "key": body["staging_key"]}
    db.put("sites", s)
    db.log_event(site_id, f"Connector linked (plugin {st.get('version')}, WordPress {st.get('wp_version')}, "
                          f"fixes {'allowed' if st.get('writes_allowed') else 'switched off'})", "ok")
    await services.start_scan(s, s["url"])
    return services.public_site(s)


@app.post("/api/sites/{site_id}/handshake")
async def handshake(site_id: str):
    """Live, signed check of the Connector right before fixes are approved: reachable, fixes allowed,
    version, and where design fixes will be written (Elementor / Additional CSS)."""
    s = _site(site_id)
    c = s.get("connector") or {}
    if not c.get("key"):
        return {"ok": False, "connected": False, "problem": "The iSigma Connector is not connected to this site yet."}
    t0 = time.time()
    try:
        conn = for_site(s)
        st = await conn.status()
        if conn.base != s["url"].rstrip("/"):
            c["api_base"] = conn.base
    except ConnectorError as e:
        return {"ok": False, "connected": True, "problem": f"WordPress did not answer: {e}"}
    ms = int((time.time() - t0) * 1000)
    c.update({"writes_allowed": st.get("writes_allowed"), "plugin_version": st.get("version"),
              "wp_version": st.get("wp_version"), "last_seen": time.time()})
    s["connector"] = c
    db.put("sites", s)
    native = st.get("native") or None
    problem = None if st.get("writes_allowed") else (
        "Fixes are switched off in WordPress (Settings → iSigma Connector → Allow iSigma to apply fixes).")
    return {"ok": problem is None, "connected": True, "problem": problem, "latency_ms": ms,
            "plugin_version": st.get("version"), "wp_version": st.get("wp_version"), "php": st.get("php"),
            "writes_allowed": bool(st.get("writes_allowed")), "native": native,
            "outdated": bool(st.get("version")) and _vkey(st.get("version")) < _vkey(LATEST_PLUGIN)}


def _vkey(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else 0 for x in str(v).split("."))


@app.post("/api/sites/{site_id}/disconnect")
def disconnect(site_id: str):
    s = _site(site_id)
    s["connector"], s["staging"] = {}, {}
    db.put("sites", s)
    db.log_event(site_id, "Connector unlinked", "warn")
    return services.public_site(s)


@app.post("/api/sites/{site_id}/scan")
async def scan_site(site_id: str, body: dict = Body(default={})):
    s = _site(site_id)
    scan = await services.start_scan(s, s["url"], deep=body.get("deep", True),
                                     autopilot=bool(body.get("autopilot", s.get("autonomy") == "autopilot")))
    return {"id": scan["id"], "status": "running"}


@app.get("/api/sites/{site_id}/scans")
def site_scans(site_id: str):
    return [{"id": x["id"], "created": x["created"], "status": x.get("status"),
             "score": (x.get("score") or {}).get("overall")} for x in db.find("scans", site_id, limit=30)]


@app.post("/api/sites/{site_id}/findings/{finding_id}/fix")
async def fix_finding(site_id: str, finding_id: str):
    s = _site(site_id)
    f = _scan_finding(s, finding_id)
    # A person clicking "Fix" in the dashboard is the approval.
    r = await fixer.request(s, f, trigger="approved")
    if r.get("status") == "not_allowed":
        raise HTTPException(403, r["decision"]["reason"])
    return r


# ------------------------------------------------------------------ resolve (false positive / accepted risk)
@app.post("/api/sites/{site_id}/findings/{finding_id}/resolve")
def resolve_finding(site_id: str, finding_id: str, body: dict = Body(...)):
    """Mark an issue as a false positive or an accepted risk. It leaves the score and the Fix center,
    stays listed as resolved, and pending approvals for it are declined. Reopen any time."""
    s = _site(site_id)
    f = _scan_finding(s, finding_id)
    status = str(body.get("status", ""))
    if status not in memory.RESOLUTIONS:
        raise HTTPException(400, "status must be one of " + ", ".join(memory.RESOLUTIONS))
    note = str(body.get("note", "")).strip()[:500]
    if f["severity"] == "critical" and status == "accepted" and not note:
        raise HTTPException(400, "Accepting a critical risk needs a short reason (it appears in the reports).")
    r = _resolve(s, f, status, note, str(body.get("by", "owner"))[:60])
    db.put("sites", s)
    return {"ok": True, "resolution": r}


def _resolve(s: dict, f: dict, status: str, note: str, by: str) -> dict:
    """Record a resolution on the site (the caller saves it) and decline approvals waiting for that issue."""
    s.setdefault("resolutions", {})[f["id"]] = {
        "status": status, "note": note, "by": by, "time": time.time(),
        "title": f["title"], "category": f["category"], "severity": f["severity"], "fingerprint": memory.fingerprint(f)}
    (s.get("manual_rechecks") or {}).pop(f["id"], None)
    for fx in db.find("fixes", s["id"], limit=300):
        if fx["finding_id"] == f["id"] and fx["status"] == "awaiting_approval":
            fixer.reject(fx["id"], f"owner (marked as {memory.RESOLUTIONS[status].lower()})")
    db.log_event(s["id"], f"Marked as {memory.RESOLUTIONS[status].lower()}: {f['title']}" + (f" ({note})" if note else ""), "info")
    return s["resolutions"][f["id"]]


@app.post("/api/sites/{site_id}/findings/resolve-many")
def resolve_many(site_id: str, body: dict = Body(...)):
    """Bulk version of resolve, e.g. "Mark selected as fixed manually". Issues that are not in the latest
    health check, or critical risks accepted without a reason, are skipped with a reason."""
    s = _site(site_id)
    status = str(body.get("status", ""))
    if status not in memory.RESOLUTIONS:
        raise HTTPException(400, "status must be one of " + ", ".join(memory.RESOLUTIONS))
    ids = list(dict.fromkeys(str(x) for x in (body.get("finding_ids") or [])))[:500]
    if not ids:
        raise HTTPException(400, "Select at least one issue")
    note = str(body.get("note", "")).strip()[:500]
    scan = db.get("scans", s.get("last_scan_id") or "") or {}
    found = {f["id"]: f for f in scan.get("findings", [])}
    done, skipped = [], []
    for fid in ids:
        f = found.get(fid)
        if not f:
            skipped.append({"finding_id": fid, "reason": "Not in the latest health check"})
        elif f["severity"] == "critical" and status == "accepted" and not note:
            skipped.append({"finding_id": fid, "reason": "Accepting a critical risk needs a short reason"})
        else:
            _resolve(s, f, status, note, str(body.get("by", "owner"))[:60])
            done.append(fid)
    if done:
        db.put("sites", s)
    return {"done": done, "skipped": skipped}


@app.delete("/api/sites/{site_id}/findings/{finding_id}/resolve")
def reopen_finding(site_id: str, finding_id: str):
    s = _site(site_id)
    r = (s.get("resolutions") or {}).pop(finding_id, None)
    if not r:
        raise HTTPException(404, "This issue is not marked as resolved")
    db.put("sites", s)
    db.log_event(site_id, f"Reopened: {r.get('title', finding_id)}", "info")
    return {"ok": True}


# ------------------------------------------------------------------ fix center
@app.post("/api/sites/{site_id}/findings/{finding_id}/preview")
async def preview_fix(site_id: str, finding_id: str):
    """See what a fix will do (live preview, staging test or dry run) before approving it."""
    s = _site(site_id)
    f = _scan_finding(s, finding_id)
    if not f.get("fix"):
        raise HTTPException(400, "This issue has no automatic fix")
    return await preview.preview(s, f)


@app.post("/api/sites/{site_id}/fixes/batch")
async def batch_fix(site_id: str, body: dict = Body(...)):
    """Approve several fixes at once. body: {"finding_ids": [...]} or {"all": true} (every fix policy allows).
    They run one after another, each with its own restore point, verification and rollback."""
    s = _site(site_id)
    scan = db.get("scans", s.get("last_scan_id") or "")
    if not scan:
        raise HTTPException(400, "Run a health check first")
    services.enrich(scan, s)  # current resolutions and decisions
    if body.get("all"):
        targets = [f for f in scan["findings"] if f.get("fix") and not f.get("resolution")
                   and policy.decide(s, f)["decision"] in ("auto", "approval")]
    else:
        ids = set(body.get("finding_ids") or [])
        targets = [f for f in scan["findings"] if f["id"] in ids and f.get("fix")]
    started, skipped, seen = [], [], set()
    for f in targets:
        key = json.dumps([f["fix"]["playbook"], f["fix"].get("params", {})], sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        r = await fixer.request(s, f, trigger="approved")
        (skipped if r.get("status") == "not_allowed" else started).append(
            {"finding_id": f["id"], "fix_id": r.get("id"), "change": r.get("change") or f["title"],
             "reason": (r.get("decision") or {}).get("reason")})
    db.log_event(site_id, f"Approved {len(started)} fixes at once", "info")
    return {"started": started, "skipped": skipped}


@app.post("/api/sites/{site_id}/settings-fix")
async def settings_fix(site_id: str, body: dict = Body(...)):
    """Turn a protection on or off (firewall, login protection, headers…) through the normal fix loop."""
    s = _site(site_id)
    setting, value = str(body.get("setting", "")), bool(body.get("value", True))
    if setting not in policy.TOGGLES:
        raise HTTPException(400, "Unknown setting")
    f = {"id": f"setting.{setting}.{int(value)}", "title": policy.TOGGLES[setting][1] + ("" if value else " (turn off)"),
         "category": "security", "severity": "medium", "impact": "Requested from the security center.",
         "fix": {"playbook": "toggle", "params": {"setting": setting, "value": value}, "needs_connector": True}}
    r = await fixer.request(s, f, trigger="approved")
    if r.get("status") == "not_allowed":
        raise HTTPException(403, r["decision"]["reason"])
    return r


@app.post("/api/sites/{site_id}/approvals/approve-all")
async def approve_all(site_id: str, body: dict = Body(default={})):
    """Approve every waiting fix, or only `fix_ids` (bulk selection in the approval list)."""
    _site(site_id)
    pending = [f for f in db.find("fixes", site_id, limit=300) if f["status"] == "awaiting_approval"]
    if body and body.get("fix_ids") is not None:
        want = set(map(str, body.get("fix_ids") or []))
        if not want:
            raise HTTPException(400, "Select at least one fix")
        pending = [f for f in pending if f["id"] in want]
    done, problems, ids = 0, [], []
    for f in pending:
        try:
            await fixer.approve(f["id"], "owner (approve all)" if body.get("fix_ids") is None else "owner (approve selected)")
            done += 1
            ids.append(f["id"])
        except ValueError as e:
            problems.append(str(e))
    if pending and not done and problems:
        raise HTTPException(409, problems[0])
    return {"approved": done, "skipped": len(pending) - done, "ids": ids}


@app.post("/api/sites/{site_id}/approvals/decline")
def decline_selected(site_id: str, body: dict = Body(...)):
    """Decline the selected waiting fixes. Nothing is changed on the site."""
    _site(site_id)
    want = set(map(str, body.get("fix_ids") or []))
    if not want:
        raise HTTPException(400, "Select at least one fix")
    done = 0
    for f in db.find("fixes", site_id, limit=300):
        if f["id"] in want and f["status"] == "awaiting_approval":
            fixer.reject(f["id"], "owner (decline selected)")
            done += 1
    return {"declined": done, "skipped": len(want) - done}


# ------------------------------------------------------------------ security center
@app.get("/api/sites/{site_id}/security")
async def security_center(site_id: str):
    s = _site(site_id)
    scan = db.get("scans", s.get("last_scan_id") or "")
    out = {"malware": (scan or {}).get("malware"), "malware_scan": s.get("malware_scan"),
           "findings": [f for f in (scan or {}).get("findings", []) if f["category"] in ("malware", "security")],
           "stats": None, "restore_points": [], "changes": [], "connected": bool((s.get("connector") or {}).get("key"))}
    conn = for_site(s)
    if conn:
        try:
            out["stats"] = await conn.call("security-stats")
            out["restore_points"] = await conn.restore_points()
            out["changes"] = await conn.changes(since=time.time() - 30 * 86400)
        except ConnectorError as e:
            out["error"] = str(e)
    return out


@app.post("/api/sites/{site_id}/malware-scan")
async def malware_scan_now(site_id: str):
    """Deep malware scan now (outside check + file scan through the Connector), in the background."""
    s = _site(site_id)
    s["malware_scan"] = {"status": "running", "started": time.time()}
    db.put("sites", s)

    async def job():
        from .scanner.http import client, fetch_page, normalize_url, origin
        res: dict = {"status": "done", "started": s["malware_scan"]["started"]}
        try:
            async with client() as c:
                home = await fetch_page(c, normalize_url(s["url"]))
                ext_f, ext_info = await malware.external(c, home, [home], origin(home.final_url))
            fs, info = list(ext_f), {"outside": ext_info}
            conn = for_site(s)
            if conn:
                int_f, int_info = await malware.internal(conn)
                fs += int_f
                info["inside"] = int_info
            res.update(findings=fs, info=info, clean=not [f for f in fs if f["severity"] in ("critical", "high")])
            if not res["clean"]:
                from .monitor import alerts
                await alerts.notify(s, "Malware scan found problems", [f["title"] for f in fs[:5]], "bad")
        except Exception as e:
            res.update(status="error", error=f"{type(e).__name__}: {e}"[:300])
        res["finished"] = time.time()
        site = db.get("sites", site_id)
        site["malware_scan"] = res
        db.put("sites", site)
        db.log_event(site_id, "Malware scan: " + ("clean" if res.get("clean") else f"{len(res.get('findings', []))} findings"
                                                 if res["status"] == "done" else "failed"), "ok" if res.get("clean") else "warn")
    asyncio.create_task(job())
    return {"status": "running"}


# ------------------------------------------------------------------ database optimization
DB_PLAYBOOKS = ("db_cleanup", "db_optimize_tables", "db_autoload_off", "db_archive_tables", "db_convert_innodb")


def _is_db_finding(f: dict) -> bool:
    return f["id"].startswith("db.") or f["id"] in ("int.autoload", "int.transients")


@app.get("/api/sites/{site_id}/database")
def database_center(site_id: str):
    """Everything the Database tab shows: latest analysis (on-demand or from the last health check) and its fixes."""
    s = _site(site_id)
    scan = db.get("scans", s.get("last_scan_id") or "") or {}
    if scan:
        services.enrich(scan, s)
    live = s.get("db_analysis") or {}
    from_scan = scan.get("database") or {}
    use_live = live.get("time", 0) > scan.get("started", 0)
    inside = live.get("inside") if use_live else from_scan.get("inside")
    fs = database.findings_for(inside or {}) if use_live else [f for f in scan.get("findings", []) if _is_db_finding(f)]
    if use_live:
        fs += [f for f in scan.get("findings", []) if f["id"] == "db.backend_slow"]
        for f in fs:
            f["decision"] = policy.decide(s, f)
            if f.get("fix"):
                f["change"] = policy.describe(f["fix"]["playbook"], f["fix"].get("params", {}))
    analyzed = live.get("time") if use_live else scan.get("started")
    point = database.history_point(inside or {})
    hist = s.get("db_history") or []
    if point and analyzed and not any(abs(h["t"] - analyzed) < 1 for h in hist):  # one point per analysis, for the trend chart
        hist = (hist + [{"t": analyzed, **point}])[-120:]
        s["db_history"] = hist
        db.put("sites", s)
    is_wp = (scan.get("wp") or {}).get("is_wp") or bool((s.get("connector") or {}).get("key"))
    return {"bloat": database.bloat(inside or {}), "common": database.common_issues(inside or {}, from_scan.get("outside"), bool(is_wp)),
            "history": hist,
            "inside": inside, "summary": database.summary_for(inside or {}), "outside": from_scan.get("outside"),
            "findings": fs, "analyzed": live.get("time") if use_live else scan.get("started"),
            "is_wp": (scan.get("wp") or {}).get("is_wp"), "items": {k: {"label": v[0], "why": v[1], "default": v[2]}
                                                              for k, v in database.ITEMS.items()},
            "connected": bool((s.get("connector") or {}).get("key")), "db_conn": services.public_site(s)["db_conn"]}


@app.post("/api/sites/{site_id}/database/analyze")
async def database_analyze(site_id: str, body: dict = Body(default={})):
    """Analyze the database now (read-only), without a full health check."""
    s = _site(site_id)
    keep = max(0, min(50, int(body.get("keep_revisions", 3))))
    scan = db.get("scans", s.get("last_scan_id") or "") or {}
    is_wp = bool((scan.get("wp") or {}).get("is_wp")) or bool((s.get("connector") or {}).get("key"))
    a = await database.analyze(s, for_site(s), is_wp, keep)
    if not a.get("ok") and a.get("mode") == "none":
        raise HTTPException(400, "Connect WordPress, or add a read-only database connection, to analyze the database.")
    s["db_analysis"] = {"inside": a, "time": time.time()}
    db.put("sites", s)
    db.log_event(site_id, "Database analyzed" + ("" if a.get("ok") else f": {a.get('error')}"), "info" if a.get("ok") else "warn")
    return database_center(site_id)


def _db_finding(s: dict, body: dict) -> dict:
    """A database fix chosen in the Database tab (custom items / tables), validated before it reaches the policy engine."""
    pb = str(body.get("playbook", ""))
    if pb not in DB_PLAYBOOKS:
        raise HTTPException(400, "Unknown database action")
    p = body.get("params") or {}
    strs = lambda xs: [str(x)[:64] for x in (xs or []) if isinstance(x, str)][:60]
    if pb == "db_cleanup":
        items = [k for k in (p.get("items") or []) if k in database.ITEMS]
        if not items:
            raise HTTPException(400, "Choose at least one item to clean")
        counts = {k: int(v) for k, v in (p.get("counts") or {}).items() if k in items and isinstance(v, int)}
        params = {"items": items, "keep_revisions": max(0, min(50, int(p.get("keep_revisions", 3)))), "counts": counts}
    elif pb == "db_autoload_off":
        params = {"options": [x[:191] for x in (p.get("options") or []) if isinstance(x, str)][:50]}
    else:
        params = {"tables": strs(p.get("tables"))}
    if not any(v for k, v in params.items() if k in ("items", "options", "tables")):
        raise HTTPException(400, "Nothing selected")
    import hashlib
    key = hashlib.sha1(json.dumps([pb, params], sort_keys=True).encode()).hexdigest()[:10]
    return {"id": f"dbsel.{pb}.{key}", "title": policy.describe(pb, params), "category": "performance", "severity": "low",
            "impact": "Requested from the Database tab.", "fix": {"playbook": pb, "params": params, "needs_connector": True}}


@app.post("/api/sites/{site_id}/database/preview")
async def database_preview(site_id: str, body: dict = Body(...)):
    s = _site(site_id)
    return await preview.preview(s, _db_finding(s, body))


@app.post("/api/sites/{site_id}/database/fix")
async def database_fix(site_id: str, body: dict = Body(...)):
    s = _site(site_id)
    r = await fixer.request(s, _db_finding(s, body), trigger="approved")
    if r.get("status") == "not_allowed":
        raise HTTPException(403, r["decision"]["reason"])
    return r


@app.put("/api/sites/{site_id}/database-connection")
async def database_connection(site_id: str, body: dict = Body(...)):
    """Read-only MySQL/MariaDB access for non-WordPress sites. Tested before it is saved; the password never leaves the server."""
    s = _site(site_id)
    cfg = {"engine": "mysql", "host": str(body.get("host", "")).strip(), "port": int(body.get("port") or 3306),
           "user": str(body.get("user", "")).strip(), "password": str(body.get("password", "")),
           "database": str(body.get("database", "")).strip(), "ssl": bool(body.get("ssl"))}
    if not cfg["host"] or not cfg["user"] or not cfg["database"]:
        raise HTTPException(400, "host, user and database are required")
    if not cfg["password"] and (s.get("db_conn") or {}).get("host") == cfg["host"]:
        cfg["password"] = s["db_conn"].get("password", "")  # keep the saved password when the field is left empty
    a = await database.direct(cfg)
    if not a.get("ok"):
        raise HTTPException(400, "Could not read the database: " + a.get("error", "unknown error"))
    s["db_conn"] = cfg
    s["db_analysis"] = {"inside": a, "time": time.time()}
    db.put("sites", s)
    db.log_event(site_id, f"Read-only database connection added ({a.get('platform')})", "ok")
    return database_center(site_id)


@app.delete("/api/sites/{site_id}/database-connection")
def database_disconnect(site_id: str):
    s = _site(site_id)
    s.pop("db_conn", None)
    s.pop("db_analysis", None)
    db.put("sites", s)
    db.log_event(site_id, "Read-only database connection removed", "info")
    return {"ok": True}


@app.post("/api/sites/{site_id}/restore-points/{rp}/restore")
async def restore_point(site_id: str, rp: str):
    s = _site(site_id)
    conn = for_site(s)
    if not conn:
        raise HTTPException(400, "Connector not linked")
    try:
        r = await conn.rollback(rp)
        await conn.execute("clear_cache", {})
    except ConnectorError as e:
        raise HTTPException(400, str(e))
    db.log_event(site_id, f"Restore point {rp} restored by owner: {r.get('message', '')}", "ok" if r.get("ok") else "warn")
    return r


@app.post("/api/sites/{site_id}/autopilot")
async def run_autopilot(site_id: str):
    s = _site(site_id)
    scan = db.get("scans", s.get("last_scan_id") or "")
    if not scan:
        raise HTTPException(400, "Run a health check first")
    started = await fixer.autopilot(s, scan)
    return {"count": len(started), "fixes": started}


@app.get("/api/fixes")
def list_fixes(status: str = "", site_id: str = "", limit: int = 200):
    """Fixes across every site (newest first), for the fleet-wide Fix center and Activity pages."""
    want = {x for x in status.split(",") if x}
    names = {x["id"]: x.get("name") for x in accounts.visible_sites(1000)}
    out = []
    for f in db.find("fixes", site_id or None, limit=2000):
        if want and f["status"] not in want:
            continue
        if f["site_id"] not in names:
            continue  # site was deleted
        out.append({k: f.get(k) for k in ("id", "site_id", "finding_id", "change", "title", "status", "tier", "severity", "impact", "reason",
                                          "created", "started", "finished", "duration", "receipt_no", "trigger", "progress")}
                   | {"site_name": names[f["site_id"]]})
        if len(out) >= min(max(limit, 1), 1000):
            break
    return {"fixes": out}


@app.get("/api/fixes/active")
def active_fixes():
    """Fixes running or queued on any site (with live progress), plus ones that finished in the last 2 minutes."""
    now, out = time.time(), []
    for f in db.find("fixes", limit=300):
        if not accounts.can_see(db.get("sites", f["site_id"])):
            continue
        if f["status"] in ("running", "queued") or (f.get("finished") and now - f["finished"] < 120 and f.get("started")):
            site = db.get("sites", f["site_id"]) or {}
            out.append({k: f.get(k) for k in ("id", "site_id", "change", "title", "status", "progress", "stage",
                                              "created", "started", "finished")}
                       | {"site_name": site.get("name"), "last_step": (f.get("timeline") or [{}])[-1].get("title")})
    return {"fixes": out[:30]}


@app.get("/api/fixes/{fix_id}")
def get_fix(fix_id: str):
    f = _own(db.get("fixes", fix_id), "fix")
    site = db.get("sites", f["site_id"]) or {}
    return {**f, "site": {"name": site.get("name"), "url": site.get("url")}}


@app.post("/api/fixes/{fix_id}/approve")
async def approve_fix(fix_id: str, body: dict = Body(default={})):
    _own(db.get("fixes", fix_id), "fix")
    try:
        return await fixer.approve(fix_id, body.get("by", "owner"))
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.post("/api/fixes/{fix_id}/reject")
def reject_fix(fix_id: str, body: dict = Body(default={})):
    _own(db.get("fixes", fix_id), "fix")
    try:
        return fixer.reject(fix_id, body.get("by", "owner"))
    except ValueError as e:
        raise HTTPException(404 if "Unknown" in str(e) else 409, str(e))


@app.post("/api/fixes/{fix_id}/undo")
async def undo_fix(fix_id: str):
    f = _own(db.get("fixes", fix_id), "fix")
    if not f.get("restore_point"):
        raise HTTPException(400, "This fix has no restore point")
    if f["status"] != "verified":
        raise HTTPException(409, {"undone": "This change was already undone.",
                                  "rolled_back": "This change was already rolled back automatically.",
                                  "running": "This fix is still running: wait for it to finish.",
                                  "queued": "This fix is still running: wait for it to finish."}.get(
                                      f["status"], f"Only a verified fix can be undone (this one is {f['status'].replace('_', ' ')})."))
    s = _site(f["site_id"])
    conn = for_site(s)
    if not conn:
        raise HTTPException(400, "Connector not linked")
    async with fixer._lock(s["id"]):  # never at the same time as another fix on this site
        try:
            r = await conn.rollback(f["restore_point"])
            await conn.execute("clear_cache", {})
        except ConnectorError as e:
            raise HTTPException(400, str(e))
    if not r.get("ok"):
        raise HTTPException(400, "The site could not restore it: " + (r.get("message") or "unknown error"))
    f["status"] = "undone"
    f["timeline"].append({"t": time.time(), "time": time.strftime("%H:%M:%S"), "title": "Undone by owner",
                          "detail": r.get("message", ""), "kind": "warn"})
    db.put("fixes", f)
    db.log_event(s["id"], f"Undone: {f['change']}", "warn", fix_id=fix_id)
    return f


@app.get("/api/sites/{site_id}/restore-points")
async def restore_points(site_id: str):
    conn = for_site(_site(site_id))
    if not conn:
        return []
    try:
        return await conn.restore_points()
    except ConnectorError as e:
        raise HTTPException(400, str(e))


@app.post("/api/sites/{site_id}/check-now")
async def check_now(site_id: str):
    s = _site(site_id)
    ck = await scheduler.check_site(s)
    if ck is None:
        raise HTTPException(503, "This iSigma server has no internet connection right now, so the site was not checked.")
    db.update("sites", site_id, last_check=time.time())
    return ck


@app.post("/api/sites/{site_id}/chat")
async def chat_with_agent(site_id: str, body: dict = Body(...)):
    s = _site(site_id)
    return await chat.ask(s, str(body.get("question", "")), body.get("history") or [])


@app.get("/api/sites/{site_id}/events")
def events(site_id: str):
    return db.find("events", site_id, limit=100)


# ------------------------------------------------------------------ reports
def _slug(text: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in text.lower()).strip("-")[:60] or "site"


def _scan_doc(scan_id: str) -> tuple[dict, dict | None]:
    s = db.get("scans", scan_id)
    if not s or s.get("status") != "done":
        raise HTTPException(404, "No finished health check with this id")
    site = db.get("sites", s["site_id"]) if s.get("site_id") else None
    return services.enrich(s, site), site


async def _send(html: str, fmt: str, filename: str, inline: bool = False, footer: str = "") -> Response:
    if fmt == "pdf":
        try:
            data = await export.pdf(html, footer)
        except RuntimeError as e:
            raise HTTPException(501, str(e))
        disp = "inline" if inline else "attachment"
        return Response(data, media_type="application/pdf",
                        headers={"Content-Disposition": f'{disp}; filename="{filename}.pdf"'})
    if inline:
        return HTMLResponse(html)
    return Response(html, media_type="text/html; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}.html"'})


@app.get("/api/scans/{scan_id}/report.{fmt}")
async def scan_report(scan_id: str, fmt: str, download: int = 0):
    """Health report as pdf / html, or every issue as csv. Add ?download=1 to save instead of view."""
    scan, site = _scan_doc(scan_id)
    from urllib.parse import urlparse
    meta = builder.report_meta(scan, site) if scan.get("reachable", True) else {"label": "v1", "report_id": ""}
    host = urlparse(scan['url']).hostname or 'site'
    name = f"health-report-{_slug(host)}-{meta['label']}-{time.strftime('%Y-%m-%d', time.localtime(scan.get('started') or time.time()))}"
    if fmt == "csv":
        return Response(builder.issues_csv(scan), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}-issues.csv"'})
    if fmt not in ("pdf", "html"):
        raise HTTPException(404, "Use .pdf, .html or .csv")
    return await _send(builder.health_report(scan, site, export.branding()), fmt, name, inline=not download,
                       footer=f"{host} · Health report {meta['label']} · {meta['report_id']} · iSigma")


@app.get("/api/scans/{scan_id}/report-meta")
def scan_report_meta(scan_id: str):
    """Version, report ID and history of the report built from this health check."""
    s = db.get("scans", scan_id)
    if not s or s.get("status") != "done" or not s.get("reachable", True):
        return {"version": None}
    site = db.get("sites", s["site_id"]) if s.get("site_id") else None
    m = builder.report_meta(s, site)
    return {k: m[k] for k in ("version", "label", "report_id", "checked", "app_version", "platform", "mode", "previous")} | {"versions": len(m["history"])}


@app.get("/api/sites/{site_id}/report-versions")
def report_versions(site_id: str):
    """Every health report version of a site (newest first), for the Reports page."""
    s = _site(site_id)
    last = db.get("scans", s.get("last_scan_id") or "")
    if not last or last.get("status") != "done":
        pool = [x for x in db.find("scans", site_id, limit=50) if x.get("status") == "done" and x.get("reachable", True)]
        last = max(pool, key=lambda x: x.get("started") or 0) if pool else None
    if not last or not last.get("reachable", True):
        pool = [x for x in db.find("scans", site_id, limit=50) if x.get("status") == "done" and x.get("reachable", True)]
        last = max(pool, key=lambda x: x.get("started") or 0) if pool else None
    if not last:
        return {"versions": []}
    h = builder.report_meta(last, s)["history"]
    return {"versions": list(reversed(h))}


@app.get("/api/sites/{site_id}/reports")
def list_reports(site_id: str):
    _site(site_id)
    reps = db.find("reports", site_id, limit=36)
    return {"monthly": [{"id": r["id"], "month": r["month"], "month_label": r["month_label"], "generated": r["generated"],
                         "grade": (r.get("end") or {}).get("grade"), "score": (r.get("end") or {}).get("score"),
                         "fixes": r["fixes"]["verified"], "emailed_to": r.get("emailed_to")} for r in reps],
            "current_month": monthly.current_month(), "previous_month": monthly.previous_month(),
            "email_enabled": export.mail_enabled()}


@app.post("/api/sites/{site_id}/reports/monthly")
def make_monthly(site_id: str, body: dict = Body(default={})):
    s = _site(site_id)
    month = str(body.get("month") or monthly.current_month())
    try:
        monthly.month_bounds(month)
    except Exception:
        raise HTTPException(400, "month must look like 2026-11")
    r = monthly.generate(s, month)
    return {"id": r["id"], "month_label": r["month_label"]}


@app.get("/api/reports/{report_id}.{fmt}")
async def get_report(report_id: str, fmt: str, download: int = 0):
    r = db.get("reports", report_id)
    if not r:
        raise HTTPException(404, "Unknown report")
    site = _site(r["site_id"])
    if fmt == "json":
        return r
    if fmt not in ("pdf", "html"):
        raise HTTPException(404, "Use .pdf, .html or .json")
    name = f"monthly-report-{_slug(site['name'])}-{r['month']}"
    return await _send(builder.monthly_report(r, site, export.branding()), fmt, name, inline=not download)


@app.post("/api/reports/{report_id}/email")
async def email_report(report_id: str, body: dict = Body(default={})):
    r = db.get("reports", report_id)
    if not r:
        raise HTTPException(404, "Unknown report")
    site = _site(r["site_id"])
    to = str(body.get("to") or site.get("contact_email") or "").strip()
    if "@" not in to:
        raise HTTPException(400, "Add the client's email in the site settings, or pass an address")
    b = export.branding()
    html = builder.monthly_report(r, site, b)
    try:
        data = await export.pdf(html)
        lines = [f"Grade {(r.get('end') or {}).get('grade', {}).get('letter', '–')} · score {(r.get('end') or {}).get('score', '–')}/100",
                 f"{r['fixes']['verified']} verified fixes", f"Uptime {r['uptime']['percent'] if r['uptime']['percent'] is not None else '–'}%"]
        await asyncio.to_thread(export.send_mail, to, f"{site['name']}: website report for {r['month_label']}",
                                export.email_summary_html(f"{site['name']} · {r['month_label']}", lines, b),
                                [(f"monthly-report-{r['month']}.pdf", data, "application/pdf")])
    except Exception as e:
        raise HTTPException(400, f"Could not send: {e}")
    r["emailed_to"] = to
    db.put("reports", r)
    db.log_event(site["id"], f"Monthly report emailed to {to}", "ok")
    return {"ok": True, "to": to}


# ------------------------------------------------------------------ accounts: sign in, register, pay
def _token(request: Request) -> str:
    return request.headers.get("authorization", "").removeprefix("Bearer ").strip()


def _base(request: Request) -> str:
    return settings.public_url or str(request.base_url).rstrip("/")


@app.post("/api/auth/login")
def auth_login(request: Request, body: dict = Body(...)):
    try:
        tok, u = accounts.login(str(body.get("email", "")), str(body.get("password", "")), request.client.host if request.client else "")
    except PermissionError as e:
        raise HTTPException(429, str(e))
    except ValueError as e:
        raise HTTPException(401, str(e))
    pu = accounts.public_user(u)
    return {"token": tok, "user": pu, "next": "/app" if u["role"] == "super" or (pu.get("company") or {}).get("paid") else "/checkout"}


@app.post("/api/auth/logout")
def auth_logout(request: Request):
    accounts.logout(_token(request))
    return {"ok": True}


@app.get("/api/auth/me")
def auth_me():
    u = accounts.CURRENT.get()
    if not u:
        raise HTTPException(401, "Sign in required")
    if u is accounts.SUPER:
        return {"id": "system", "role": "super", "email": "", "name": "Owner", "login": settings.login_required}
    return accounts.public_user(db.get("users", u["id"]) or u) | {"login": True}


@app.post("/api/auth/password")
def auth_password(body: dict = Body(...)):
    u = accounts.CURRENT.get()
    if not u or u is accounts.SUPER:
        raise HTTPException(401, "Sign in required")
    u = db.get("users", u["id"])
    if not accounts.check_pw(str(body.get("current", "")), u["pw"]):
        raise HTTPException(400, "The current password is wrong")
    new = str(body.get("new", ""))
    if len(new) < 8:
        raise HTTPException(400, "Choose a new password of at least 8 characters")
    u["pw"] = accounts.hash_pw(new)
    db.put("users", u)
    return {"ok": True}


@app.get("/api/public/plans")
def public_plans():
    return billing.public_plans()


@app.post("/api/public/register")
def public_register(body: dict = Body(...)):
    """A company signs up: account first, then the payment page. Nothing is visible until the plan is paid."""
    name = str(body.get("company", "")).strip()[:120]
    plan = str(body.get("plan") or "growth")
    if len(name) < 2:
        raise HTTPException(400, "Enter the company name")
    if plan not in billing.PLANS:
        raise HTTPException(400, "Choose a plan")
    email = str(body.get("email", "")).strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(400, "Enter a valid work email")
    if accounts.find_user(email):
        raise HTTPException(409, "An account with this email already exists. Sign in instead.")
    c = db.put("companies", {"id": db.new_id("co_"), "name": name, "email": email, "phone": str(body.get("phone", "")).strip()[:30],
                             "plan": plan, "status": "pending_payment", "paid_until": None})
    try:
        accounts.create_user(email, str(body.get("password", "")), str(body.get("name", "")), "company", c["id"])
    except ValueError as e:
        db.delete("companies", c["id"])
        raise HTTPException(400, str(e))
    accounts.log(c["id"], f"Company registered ({billing.PLANS[plan]['name']} plan)", "info")
    tok, u = accounts.login(email, str(body.get("password", "")))
    return {"token": tok, "user": accounts.public_user(u), "next": "/checkout"}


def _payer() -> tuple[dict, dict]:
    u = accounts.CURRENT.get()
    if not u or u.get("role") != "company":
        raise HTTPException(401, "Sign in with the company account to pay")
    c = accounts.company(u)
    if not c:
        raise HTTPException(404, "Unknown company")
    return u, c


@app.post("/api/public/checkout")
async def public_checkout(request: Request, body: dict = Body(default={})):
    """Start a payment with the provider the company chose."""
    u, c = _payer()
    if body.get("plan") in billing.PLANS and c["plan"] != body["plan"]:
        c["plan"] = body["plan"]
        db.put("companies", c)
    provider = str(body.get("provider", ""))
    if not billing.providers().get(provider):
        raise HTTPException(400, "This payment option is not available")
    pay = billing.new_payment(c, provider)
    try:
        if provider == "stripe":
            return {"provider": "stripe", "redirect": await billing.stripe_session(c, pay, _base(request), u["email"])}
        if provider == "razorpay":
            return {"provider": "razorpay", "payment_id": pay["id"], "order": await billing.razorpay_order(c, pay),
                    "prefill": {"email": u["email"], "name": u.get("name"), "contact": c.get("phone")}}
    except RuntimeError as e:
        pay.update(status="failed", note=str(e))
        db.put("payments", pay)
        raise HTTPException(502, str(e))
    if provider == "offline":
        pay.update(status="awaiting_confirmation")
        db.put("payments", pay)
        accounts.log(c["id"], "Chose bank transfer / invoice: waiting for the payment to be confirmed", "warn")
        return {"provider": "offline", "payment_id": pay["id"], "bank_details": settings.bank_details}
    c = billing.activate(c["id"], pay, "test mode, no money charged")  # provider == "test"
    return {"provider": "test", "paid": True, "next": "/app"}


@app.get("/api/public/stripe/return", include_in_schema=False)
async def stripe_return(session_id: str = ""):
    pay = await billing.stripe_confirm(session_id) if session_id and settings.stripe_secret else None
    return RedirectResponse("/app?welcome=1" if pay else "/checkout?failed=1", status_code=303)


@app.post("/api/public/razorpay/verify")
def razorpay_verify(body: dict = Body(...)):
    _, c = _payer()
    pay = db.get("payments", str(body.get("payment_id", "")))
    if not pay or pay["company_id"] != c["id"]:
        raise HTTPException(404, "Unknown payment")
    if not billing.razorpay_verify(pay, str(body.get("razorpay_order_id", "")), str(body.get("razorpay_payment_id", "")),
                                   str(body.get("razorpay_signature", ""))):
        raise HTTPException(400, "The payment could not be verified. You were not charged twice; contact us with the payment ID.")
    return {"paid": True, "next": "/app"}


# ------------------------------------------------------------------ super admin: companies
def _company_row(c: dict, now: float) -> dict:
    sites = [s for s in db.find("sites", limit=5000) if s.get("company_id") == c["id"]]
    month = now - 30 * 86400
    scans = fixes = verified = approvals = 0
    for s in sites:
        scans += sum(1 for x in db.find("scans", s["id"], limit=500, since=month))
        fx = db.find("fixes", s["id"], limit=500)
        fixes += sum(1 for f in fx if f["created"] >= month)
        verified += sum(1 for f in fx if f["status"] == "verified" and f["created"] >= month)
        approvals += sum(1 for f in fx if f["status"] == "awaiting_approval")
    admin = next((u for u in db.find("users", limit=100000) if u.get("company_id") == c["id"]), {})
    pays = [p for p in db.find("payments", limit=100000) if p["company_id"] == c["id"]]
    scores = [s["last_score"] for s in sites if s.get("last_score") is not None]
    return accounts.public_company(c) | {
        "admin": {"name": admin.get("name"), "email": admin.get("email"), "last_login": admin.get("last_login")},
        "sites": len(sites), "avg_score": round(sum(scores) / len(scores)) if scores else None,
        "scans_30d": scans, "fixes_30d": fixes, "verified_30d": verified, "approvals": approvals,
        "revenue": sum(p["amount"] for p in pays if p["status"] == "paid" and p["provider"] != "test"),
        "awaiting_payment": any(p["status"] == "awaiting_confirmation" for p in pays)}


@app.get("/api/companies")
def list_companies():
    now = time.time()
    rows = [_company_row(c, now) for c in db.find("companies", limit=10000)]
    pays = db.find("payments", limit=100000)
    days = [time.strftime("%Y-%m-%d", time.localtime(now - i * 86400)) for i in range(29, -1, -1)]
    signups = {d: 0 for d in days}
    for c in rows:
        d = time.strftime("%Y-%m-%d", time.localtime(c["created"]))
        if d in signups:
            signups[d] += 1
    return {"companies": rows, "currency": settings.currency, "symbol": billing.SYMBOL.get(settings.currency, ""),
            "totals": {"companies": len(rows), "active": sum(r["paid"] for r in rows),
                       "pending": sum(not r["paid"] for r in rows), "sites": sum(r["sites"] for r in rows),
                       "own_sites": sum(1 for s in db.find("sites", limit=5000) if not s.get("company_id")),
                       "revenue": sum(p["amount"] for p in pays if p["status"] == "paid" and p["provider"] != "test"),
                       "revenue_30d": sum(p["amount"] for p in pays if p["status"] == "paid" and p["provider"] != "test" and (p.get("paid_at") or 0) >= now - 30 * 86400),
                       "new_30d": sum(1 for r in rows if r["created"] >= now - 30 * 86400)},
            "signups": [{"day": d, "n": signups[d]} for d in days],
            "plans": {k: sum(1 for r in rows if r["plan"] == k) for k in billing.PLANS}}


@app.get("/api/companies/{company_id}")
def company_detail(company_id: str):
    c = db.get("companies", company_id)
    if not c:
        raise HTTPException(404, "Unknown company")
    sites = [services.public_site(s) for s in db.find("sites", limit=5000) if s.get("company_id") == company_id]
    events = [e for e in db.find("events", limit=5000) if e.get("company_id") == company_id or e.get("site_id") in {s["id"] for s in sites}][:80]
    pays = [p for p in db.find("payments", limit=100000) if p["company_id"] == company_id]
    return {"company": _company_row(c, time.time()), "sites": sites, "events": events, "payments": pays}


@app.post("/api/companies")
def add_company(body: dict = Body(...)):
    """The super admin adds a company by hand (for example an enterprise customer billed by invoice)."""
    plan = str(body.get("plan") or "growth")
    if plan not in billing.PLANS or len(str(body.get("company", "")).strip()) < 2:
        raise HTTPException(400, "Enter the company name and a plan")
    c = db.put("companies", {"id": db.new_id("co_"), "name": str(body["company"]).strip()[:120], "email": str(body.get("email", "")).strip().lower(),
                             "phone": str(body.get("phone", "")).strip()[:30], "plan": plan, "status": "pending_payment", "paid_until": None})
    try:
        accounts.create_user(c["email"], str(body.get("password", "")), str(body.get("name", "")), "company", c["id"])
    except ValueError as e:
        db.delete("companies", c["id"])
        raise HTTPException(400, str(e))
    if body.get("active"):
        billing.activate(c["id"], billing.new_payment(c, "manual") | {"amount": 0}, "added by the super admin")
    accounts.log(c["id"], "Company added by the super admin", "info")
    return _company_row(db.get("companies", c["id"]), time.time())


@app.patch("/api/companies/{company_id}")
def update_company(company_id: str, body: dict = Body(...)):
    """Mark a payment as received, extend, suspend or reactivate a company, or change its plan."""
    c = db.get("companies", company_id)
    if not c:
        raise HTTPException(404, "Unknown company")
    act = body.get("action")
    if act == "mark_paid":
        pend = next((p for p in db.find("payments", limit=100000) if p["company_id"] == company_id and p["status"] == "awaiting_confirmation"), None)
        billing.activate(company_id, pend or billing.new_payment(c, "manual"), "payment confirmed by the super admin")
    elif act == "suspend":
        c["status"] = "suspended"
        db.put("companies", c)
        accounts.log(company_id, "Suspended by the super admin", "bad")
    elif act == "reactivate":
        c["status"] = "active"
        db.put("companies", c)
        accounts.log(company_id, "Reactivated by the super admin", "ok")
    elif body.get("plan") in billing.PLANS:
        c["plan"] = body["plan"]
        db.put("companies", c)
        accounts.log(company_id, f"Plan changed to {billing.PLANS[c['plan']]['name']}", "info")
    else:
        raise HTTPException(400, "Unknown action")
    return _company_row(db.get("companies", company_id), time.time())


# ------------------------------------------------------------------ email settings
def _mail_public() -> dict:
    c = export.mail_config()
    return {"configured": bool(c.get("host")), "source": c.get("source"), "provider": c.get("provider", "gmail" if not c else "custom"),
            "host": c.get("host", ""), "port": c.get("port", 587), "user": c.get("user", ""), "from": c.get("from", ""),
            "password_set": bool(c.get("password")),
            "presets": {k: {"label": v[0], "host": v[1], "port": v[2], "help": v[3]} for k, v in export.MAIL_PRESETS.items()}}


@app.get("/api/settings/mail")
def get_mail_settings():
    return _mail_public()


@app.put("/api/settings/mail")
def put_mail_settings(body: dict = Body(...)):
    """Save the SMTP account used for scheduled reports and alerts. The password is never sent back to the browser."""
    host = str(body.get("host") or "").strip()
    if not host:
        db.delete("settings", "mail")
        return _mail_public()
    if not re.fullmatch(r"[A-Za-z0-9.-]{3,253}", host):
        raise HTTPException(400, "The SMTP server must be a host name like smtp.gmail.com")
    try:
        port = int(body.get("port") or 587)
    except ValueError:
        raise HTTPException(400, "The port must be a number (587 or 465)")
    old = db.get("settings", "mail") or {}
    sender = str(body.get("from") or body.get("user") or "").strip()
    if sender and "@" not in sender:
        raise HTTPException(400, "The sender must be an email address")
    db.put("settings", {"id": "mail", "provider": str(body.get("provider") or "custom")[:20], "host": host, "port": port,
                        "user": str(body.get("user") or "").strip(), "from": sender,
                        "password": str(body.get("password") or "") or old.get("password", "")})
    return _mail_public()


@app.post("/api/settings/mail/test")
async def test_mail(body: dict = Body(default={})):
    to = str(body.get("to") or "").strip()
    if not schedules.EMAIL.match(to):
        raise HTTPException(400, "Enter the email address to send the test to")
    b = export.branding()
    try:
        await asyncio.to_thread(export.send_mail, to, "iSigma test email: email delivery works",
                                export.email_summary_html("Email delivery works", [
                                    "Scheduled health reports and alerts from iSigma will arrive like this one.",
                                    "If this landed in spam, mark it as 'Not spam' once."], b).replace("The full report is attached as a PDF.<br>", ""),
                                text="Email delivery from iSigma works.")
    except Exception as e:
        raise HTTPException(400, f"Could not send: {e}")
    return {"ok": True, "to": to}


# ------------------------------------------------------------------ scheduled reports
def _schedule_view(site: dict) -> dict:
    s = site.get("report_schedule") or {}
    return {"schedule": s or None, "text": schedules.describe(s) if s else "Not scheduled",
            "next_run": s.get("next_run") if s.get("enabled") else None, "running": site["id"] in schedules._active}


@app.get("/api/sites/{site_id}/schedule")
def get_schedule(site_id: str):
    s = _site(site_id)
    return _schedule_view(s) | {"deliveries": db.find("deliveries", site_id, limit=20), "mail_enabled": export.mail_enabled(),
                                "suggested_emails": [x for x in (s.get("contact_email"), s.get("alert_email")) if x]}


@app.put("/api/sites/{site_id}/schedule")
def put_schedule(site_id: str, body: dict = Body(...)):
    s = _site(site_id)
    try:
        sch = schedules.normalize(body, s.get("report_schedule"))
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))
    s["report_schedule"] = sch
    db.put("sites", s)
    db.log_event(site_id, f"Report schedule {'saved: ' + schedules.describe(sch) if sch['enabled'] else 'paused'}", "info")
    return _schedule_view(s)


@app.delete("/api/sites/{site_id}/schedule")
def delete_schedule(site_id: str):
    s = _site(site_id)
    s.pop("report_schedule", None)
    db.put("sites", s)
    db.log_event(site_id, "Report schedule removed", "info")
    return {"ok": True}


@app.post("/api/sites/{site_id}/schedule/send-now")
async def send_schedule_now(site_id: str, body: dict = Body(default={})):
    """Run a health check now and email the report (to the schedule's addresses, or the ones given)."""
    s = _site(site_id)
    emails = body.get("emails") or (s.get("report_schedule") or {}).get("emails") or []
    try:
        emails = schedules.normalize({"emails": emails, "enabled": True})["emails"]
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not export.mail_enabled():
        raise HTTPException(400, "Set up email first: Settings → Email")
    if site_id in schedules._active:
        raise HTTPException(409, "A report for this site is already being prepared")
    schedules._active.add(site_id)
    schedules._spawn(schedules.run(site_id, "manual", emails))
    return {"ok": True, "to": emails}


@app.get("/api/schedules")
def all_schedules():
    """Every site's report schedule and its last delivery, for the fleet page."""
    out = []
    for s in accounts.visible_sites(1000):
        v = _schedule_view(s)
        last = db.find("deliveries", s["id"], limit=1)
        out.append({"site_id": s["id"], "name": s["name"], "url": s["url"], "last_score": s.get("last_score"),
                    **v, "last_delivery": last[0] if last else None})
    return {"sites": out, "mail_enabled": export.mail_enabled()}


# ------------------------------------------------------------------ connector download
@app.get("/api/download/connector.zip")
def download_connector():
    src = ROOT / "wordpress-plugin" / "isigma-connector"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(src.rglob("*")):
            if p.is_file() and not any(part.startswith(".") for part in p.relative_to(src).parts):
                z.write(p, "isigma-connector/" + p.relative_to(src).as_posix())
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": "attachment; filename=isigma-connector.zip",
                                      "Cache-Control": "no-store"})  # always the current plugin version


# ------------------------------------------------------------------ dashboard
# Only screenshots are public; the data folder also holds the database with connector keys.
app.mount("/media/screenshots", StaticFiles(directory=settings.data_dir / "screenshots"), name="media")
app.mount("/assets", StaticFiles(directory=ROOT / "dashboard" / "assets"), name="assets")


@app.get("/status/{site_id}", include_in_schema=False)
def public_status(site_id: str):
    s = db.get("sites", site_id)
    if not s or not s.get("status_page"):
        raise HTTPException(404, "No public status page for this site")
    return HTMLResponse(status_page.render(s))


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    """/ is the public landing page, /app the dashboard, /login /register /checkout the account pages."""
    if path.startswith("api/"):
        raise HTTPException(404)
    page = path.strip("/").split("/")[0]
    if page in ("app", "index.html"):
        return FileResponse(ROOT / "dashboard" / "index.html")
    if page in ("login", "register", "checkout"):
        return FileResponse(ROOT / "dashboard" / "account.html")
    if page == "" or not settings.login_required:
        return FileResponse(ROOT / "dashboard" / ("landing.html" if page == "" else "index.html"))
    return FileResponse(ROOT / "dashboard" / "landing.html")
