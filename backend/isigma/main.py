"""iSigma API and dashboard server.

    python -m uvicorn isigma.main:app --app-dir backend --port 8000   →  http://localhost:8000
"""
from __future__ import annotations

import asyncio
import io
import json
import logging
import secrets
import time
import zipfile
from contextlib import asynccontextmanager

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, db, services
from .agent import chat, fixer, llm, memory, policy, preview
from .config import ROOT, settings
from .connector.client import LATEST_PLUGIN, Connector, ConnectorError, for_site
from .monitor import scheduler, status_page
from .reports import builder, export, monthly
from .scanner import database, malware, render, vulns
from .scanner.http import normalize_url

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    stop = asyncio.Event()
    task = asyncio.create_task(scheduler.loop(stop)) if settings.enable_scheduler else None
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
PUBLIC = ("/api/health", "/api/check", "/api/scans/")


@app.middleware("http")
async def auth(request: Request, call_next):
    p = request.url.path
    if settings.admin_token and p.startswith("/api/") and not p.startswith(PUBLIC) and request.method != "OPTIONS":
        # header for API calls; ?token= for report links opened in a new tab
        tok = request.headers.get("authorization", "").removeprefix("Bearer ").strip() or request.query_params.get("token", "")
        if not secrets.compare_digest(tok, settings.admin_token):
            return JSONResponse({"detail": "Sign in required"}, status_code=401)
    return await call_next(request)


def _site(site_id: str) -> dict:
    s = db.get("sites", site_id)
    if not s:
        raise HTTPException(404, "Unknown site")
    return s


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
            "auth_required": bool(settings.admin_token), "latest_plugin": LATEST_PLUGIN}


@app.get("/api/meta")
def meta():
    return {"autonomy": policy.AUTONOMY, "playbooks": policy.PLAYBOOKS,
            "toggles": {k: {"tier": t, "label": l} for k, (t, l) in policy.TOGGLES.items()}}


# ------------------------------------------------------------------ free health check (no site needed)
@app.post("/api/check")
async def free_check(body: dict = Body(...)):
    url = normalize_url(str(body.get("url", "")))
    if "." not in url.split("//", 1)[-1]:
        raise HTTPException(400, "Enter a website address, for example example.com")
    scan = await services.start_scan(None, url, deep=bool(body.get("deep", True)))
    return {"id": scan["id"], "status": scan["status"]}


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
    for s in db.find("sites", limit=500):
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
    s = services.create_site(url, body.get("name"), body.get("autonomy", "approve"))
    db.update("sites", s["id"], last_scan=time.time())
    s = db.get("sites", s["id"])
    await services.start_scan(s, s["url"])
    return services.public_site(s)


@app.get("/api/sites/{site_id}")
def site_detail(site_id: str):
    s = _site(site_id)
    out = services.site_summary(s)
    if out["scan"]:
        services.enrich(out["scan"], s)
    running = [x for x in db.find("scans", site_id, limit=3) if x.get("status") == "running"]
    out["running_scan"] = running[0] if running else None
    return out


@app.patch("/api/sites/{site_id}")
def update_site(site_id: str, body: dict = Body(...)):
    s = _site(site_id)
    allowed = {"name", "autonomy", "key_pages", "monitor_minutes", "scan_hours", "contact_email",
               "keyword", "alert_email", "alert_webhook", "status_page"}
    upd = {k: v for k, v in body.items() if k in allowed}
    if "autonomy" in upd and upd["autonomy"] not in policy.AUTONOMY:
        raise HTTPException(400, "autonomy must be one of " + ", ".join(policy.AUTONOMY))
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
    try:
        st = await Connector(s["url"], key).status()
    except ConnectorError as e:
        raise HTTPException(400, str(e))
    s["connector"] = {"key": key, "writes_allowed": st.get("writes_allowed"), "plugin_version": st.get("version"),
                      "wp_version": st.get("wp_version"), "last_seen": time.time()}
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
        st = await Connector(s["url"], c["key"]).status()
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
    s.setdefault("resolutions", {})[finding_id] = {
        "status": status, "note": note, "by": str(body.get("by", "owner"))[:60], "time": time.time(),
        "title": f["title"], "category": f["category"], "severity": f["severity"], "fingerprint": memory.fingerprint(f)}
    db.put("sites", s)
    for fx in db.find("fixes", site_id, limit=300):
        if fx["finding_id"] == finding_id and fx["status"] == "awaiting_approval":
            fixer.reject(fx["id"], f"owner (marked as {memory.RESOLUTIONS[status].lower()})")
    db.log_event(site_id, f"Marked as {memory.RESOLUTIONS[status].lower()}: {f['title']}" + (f" ({note})" if note else ""), "info")
    return {"ok": True, "resolution": s["resolutions"][finding_id]}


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
async def approve_all(site_id: str):
    _site(site_id)
    pending = [f for f in db.find("fixes", site_id, limit=300) if f["status"] == "awaiting_approval"]
    for f in pending:
        await fixer.approve(f["id"], "owner (approve all)")
    return {"approved": len(pending)}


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
    return {"inside": inside, "summary": database.summary_for(inside or {}), "outside": from_scan.get("outside"),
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


@app.get("/api/fixes/active")
def active_fixes():
    """Fixes running or queued on any site (with live progress), plus ones that finished in the last 2 minutes."""
    now, out = time.time(), []
    for f in db.find("fixes", limit=300):
        if f["status"] in ("running", "queued") or (f.get("finished") and now - f["finished"] < 120 and f.get("started")):
            site = db.get("sites", f["site_id"]) or {}
            out.append({k: f.get(k) for k in ("id", "site_id", "change", "title", "status", "progress", "stage",
                                              "created", "started", "finished")}
                       | {"site_name": site.get("name"), "last_step": (f.get("timeline") or [{}])[-1].get("title")})
    return {"fixes": out[:30]}


@app.get("/api/fixes/{fix_id}")
def get_fix(fix_id: str):
    f = db.get("fixes", fix_id)
    if not f:
        raise HTTPException(404, "Unknown fix")
    site = db.get("sites", f["site_id"]) or {}
    return {**f, "site": {"name": site.get("name"), "url": site.get("url")}}


@app.post("/api/fixes/{fix_id}/approve")
async def approve_fix(fix_id: str, body: dict = Body(default={})):
    try:
        return await fixer.approve(fix_id, body.get("by", "owner"))
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.post("/api/fixes/{fix_id}/reject")
def reject_fix(fix_id: str, body: dict = Body(default={})):
    try:
        return fixer.reject(fix_id, body.get("by", "owner"))
    except ValueError as e:
        raise HTTPException(404 if "Unknown" in str(e) else 409, str(e))


@app.post("/api/fixes/{fix_id}/undo")
async def undo_fix(fix_id: str):
    f = db.get("fixes", fix_id)
    if not f or not f.get("restore_point"):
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


async def _send(html: str, fmt: str, filename: str, inline: bool = False) -> Response:
    if fmt == "pdf":
        try:
            data = await export.pdf(html)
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
    name = f"health-report-{_slug(urlparse(scan['url']).hostname or 'site')}-{time.strftime('%Y-%m-%d', time.localtime(scan.get('started') or time.time()))}"
    if fmt == "csv":
        return Response(builder.issues_csv(scan), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}-issues.csv"'})
    if fmt not in ("pdf", "html"):
        raise HTTPException(404, "Use .pdf, .html or .csv")
    return await _send(builder.health_report(scan, site, export.branding()), fmt, name, inline=not download)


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


# ------------------------------------------------------------------ connector download
@app.get("/api/download/connector.zip")
def download_connector():
    src = ROOT / "wordpress-plugin" / "isigma-connector"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in src.rglob("*"):
            if p.is_file():
                z.write(p, "isigma-connector/" + p.relative_to(src).as_posix())
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/zip",
                             headers={"Content-Disposition": "attachment; filename=isigma-connector.zip"})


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
    if path.startswith("api/"):
        raise HTTPException(404)
    return FileResponse(ROOT / "dashboard" / "index.html")
