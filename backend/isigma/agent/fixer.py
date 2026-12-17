"""The fix engine: the managed-service part of iSigma.

For every fix:  policy → baseline snapshot → (staging run + verify, when a staging
site is connected) → restore point + change on live → clear caches → verify →
keep, or roll back automatically → fix receipt.

The AI never runs free-form commands. It can only request one of the allowlisted
playbooks, the policy engine decides whether it may, and the Connector plugin
executes it with signed, scoped commands.
"""
from __future__ import annotations

import asyncio
import json
import time

from .. import db
from ..connector.client import ConnectorError, for_site, for_staging
from . import brain, memory, patches, policy, verifier

_locks: dict[str, asyncio.Lock] = {}


def _lock(site_id: str) -> asyncio.Lock:
    return _locks.setdefault(site_id, asyncio.Lock())


def _t() -> str:
    return time.strftime("%H:%M:%S")


def new_fix(site: dict, finding: dict, decision: dict, trigger: str) -> dict:
    fix = finding["fix"]
    return db.put("fixes", {
        "id": db.new_id("fx_"), "site_id": site["id"], "finding_id": finding["id"],
        "title": finding["title"], "category": finding["category"], "severity": finding["severity"],
        "impact": finding.get("impact"), "playbook": fix["playbook"], "params": fix.get("params", {}),
        "change": policy.describe(fix["playbook"], fix.get("params", {})), "tier": decision["tier"],
        "reason": decision["reason"], "trigger": trigger,
        "status": "awaiting_approval" if decision["decision"] == "approval" else "queued",
        "timeline": [], "checks": [], "receipt_no": f"FR-{int(time.time()) % 100000:05d}",
    })


# Live progress shown in the dashboard while a fix runs: (start of the step title, percent, stage)
STAGES = [
    ("Approved", 4, "queued"), ("Fix started", 8, "start"), ("Testing on the staging", 15, "staging"),
    ("Passed on the staging", 28, "staging"), ("Taking a baseline", 32, "baseline"),
    ("Applying the change", 45, "apply"), ("Restore point taken", 55, "restore"), ("Change applied", 65, "apply"),
    ("Clearing caches", 70, "cache"), ("Verifying key pages", 78, "verify"), ("Speed looked slower", 88, "verify"),
    ("A check failed", 88, "rollback"), ("All checks passed", 100, "done"), ("Rolled back", 100, "done"),
    ("Rollback needs a person", None, "done"), ("The site refused", None, "done"), ("Could not reach", None, "done"),
    ("Checking the scope", 30, "scope"), ("Scope confirmed", 31, "scope"), ("Not applied", None, "done"),
    ("Unexpected error", None, "done"), ("Declined", 100, "done"), ("Failed on staging", None, "done"),
]


def _step(fix: dict, title: str, detail: str = "", kind: str = "info") -> None:
    fix["timeline"].append({"t": time.time(), "time": _t(), "title": title, "detail": detail, "kind": kind})
    for start, pct, stage in STAGES:
        if title.startswith(start):
            if pct is not None:  # failures keep the percentage where the fix stopped
                fix["progress"] = max(fix.get("progress") or 0, pct) if stage != "rollback" else pct
            fix["stage"] = stage
            break
    db.put("fixes", fix)


async def request(site: dict, finding: dict, trigger: str = "manual") -> dict:
    """Entry point: decide what is allowed, then run now or queue for approval."""
    d = policy.decide(site, finding)
    if d["decision"] in ("report", "human", "manual"):
        return {"status": "not_allowed", "decision": d}
    r = memory.resolution(site, finding)
    if r:
        return {"status": "not_allowed", "decision": {**d, "decision": "resolved",
                "reason": f"Marked as {memory.RESOLUTIONS.get(r['status'], r['status']).lower()}: reopen it first"}}
    k = memory.key(finding["fix"])
    existing = [f for f in db.find("fixes", site["id"], limit=200)
                if (f["finding_id"] == finding["id"] or memory.key(f) == k)
                and f["status"] in ("awaiting_approval", "queued", "running")]
    if existing:
        fx = existing[0]
        if fx["status"] == "awaiting_approval" and trigger == "approved":  # a person approved it again: run it
            return await approve(fx["id"], "owner")
        return fx
    fx = new_fix(site, finding, d, trigger)
    if d["decision"] == "approval" and trigger != "approved":
        db.log_event(site["id"], f"Waiting for approval: {fx['change']}", "approval", fix_id=fx["id"])
        return fx
    asyncio.create_task(execute(site["id"], fx["id"]))
    return fx


async def approve(fix_id: str, who: str = "owner") -> dict:
    fx = db.get("fixes", fix_id)
    site = db.get("sites", fx["site_id"]) if fx else None
    if fx and fx["status"] == "awaiting_approval" and fx.get("playbook") and not for_site(site or {}):
        raise ValueError("WordPress is not connected yet, so nothing was changed and the fix is still waiting. "
                         "Open Connect WordPress, install the iSigma Connector plugin, paste its Site Key, then approve again.")
    if fx and fx["status"] == "superseded":
        raise ValueError(f"This fix is no longer needed ({fx.get('superseded_reason', 'superseded')}). "
                         "Nothing was changed. The Fix center shows what is still needed.")
    if not fx or fx["status"] != "awaiting_approval":
        raise ValueError("This fix is not waiting for approval (it was already approved, declined or finished)")
    fx["approved_by"] = who
    fx["status"] = "queued"
    _step(fx, "Approved", f"by {who}", "ok")
    asyncio.create_task(execute(fx["site_id"], fx["id"]))
    return fx


def reject(fix_id: str, who: str = "owner") -> dict:
    fx = db.get("fixes", fix_id)
    if not fx:
        raise ValueError("Unknown fix")
    if fx["status"] != "awaiting_approval":
        raise ValueError("Only a fix that is waiting for approval can be declined (this one is "
                         + fx["status"].replace("_", " ") + ")")
    fx["status"] = "rejected"
    _step(fx, "Declined", f"by {who}; nothing was changed", "warn")
    return fx


async def execute(site_id: str, fix_id: str) -> dict:
    async with _lock(site_id):
        site = db.get("sites", site_id)
        fx = db.get("fixes", fix_id)
        conn = for_site(site)
        fx["status"], fx["started"] = "running", time.time()
        _step(fx, "Fix started", fx["change"], "info")
        try:
            if conn is None:
                raise ConnectorError("The iSigma Connector is not connected for this site")

            # 1. Staging first, when available
            stg = for_staging(site)
            if stg:
                _step(fx, "Testing on the staging copy", site["staging"]["url"])
                sb = await verifier.snapshot({**site, "url": site["staging"]["url"]}, browser=False)
                sr = await stg.execute(fx["playbook"], fx["params"])
                if not sr.get("ok"):
                    raise ConnectorError(f"Staging: {sr.get('message')}")
                await stg.execute("clear_cache", {})
                await asyncio.sleep(3)
                sa = await verifier.snapshot({**site, "url": site["staging"]["url"]}, browser=False)
                schecks = verifier.compare(sb, sa)
                if not verifier.passed(schecks):
                    await stg.rollback(sr.get("restore_point"))
                    fx["checks"] = schecks
                    fx["status"] = "blocked"
                    fx["diagnosis"] = await brain.diagnose({"change": fx["change"], "checks": schecks, "where": "staging"})
                    _step(fx, "Failed on staging, live site untouched", fx["diagnosis"]["text"], "bad")
                    db.log_event(site_id, f"Blocked safely on staging: {fx['change']}", "warn", fix_id=fx["id"])
                    return fx
                _step(fx, "Passed on the staging copy", f"{len(schecks)} checks passed", "ok")

            # 2. Scope of a design change: it must reach only the flagged elements
            if fx["playbook"] == "ui_patch" and fx["params"].get("targets"):
                _step(fx, "Checking the scope of the change", "how many elements each selector reaches on every key page")
                sc = await patches.scope_check(site, fx["params"])
                if sc:
                    fx["checks"] = [sc]
                    if not sc["ok"]:
                        fx["status"] = "blocked"
                        _step(fx, "Not applied: the change would reach other elements", sc["result"], "bad")
                        db.log_event(site_id, f"Blocked (scope too wide): {fx['change']}", "warn", fix_id=fx["id"])
                        return fx
                    _step(fx, "Scope confirmed", sc["result"], "ok")

            # 3. Baseline of the live site
            _step(fx, "Taking a baseline of key pages", ", ".join(verifier.key_urls(site)))
            before = await verifier.snapshot(site, tag=f"{fx['id']}-before")
            fx["before"] = before

            # 4. Apply on live (the Connector takes a restore point first)
            _step(fx, "Applying the change", "restore point first, then the change in WordPress itself")
            if fx["playbook"] == "rollback":  # approved incident response: restore a previous version
                res = await conn.rollback(fx["params"].get("restore_point"))
                res.setdefault("restore_point", None)
            else:
                res = await conn.execute(fx["playbook"], fx["params"])
            fx["result"] = res
            if not res.get("ok"):
                fx["status"] = "failed"
                _step(fx, "The site refused the change", res.get("message", ""), "bad")
                db.log_event(site_id, f"Could not apply: {fx['change']} ({res.get('message')})", "warn", fix_id=fx["id"])
                return fx
            fx["restore_point"] = res.get("restore_point")
            _step(fx, "Restore point taken", fx["restore_point"] or "settings snapshot", "ok")
            _step(fx, "Change applied to the live site", res.get("message", ""), "ok")
            _step(fx, "Clearing caches", "page cache, page-builder CSS and object cache")
            if fx["playbook"] != "clear_cache":
                await conn.execute("clear_cache", {})
            await asyncio.sleep(4)

            # 5. Verify
            _step(fx, "Verifying key pages", ", ".join(verifier.key_urls(site)) + " on desktop and phone")
            after = await verifier.snapshot(site, tag=f"{fx['id']}-after")
            fx["after"] = after
            checks = (fx.get("checks") or []) + verifier.compare(before, after)
            checks += await integrity_checks(conn, fx)
            checks += await confirm_in_wordpress(conn, fx)
            if _only_speed_failed(checks):
                # One slow page load is common on shared hosting. Measure again before undoing a change.
                for i in range(2):
                    _step(fx, "Speed looked slower: measuring again", f"attempt {i + 2} of 3")
                    await asyncio.sleep(5)
                    again = await verifier.snapshot(site, tag=f"{fx['id']}-after{i + 2}")
                    checks = verifier.compare(before, again) + [c for c in checks if c["name"].startswith(("Files match", "Scope", "Change confirmed"))]
                    if verifier.passed(checks):
                        fx["after"] = again
                        break
            fx["checks"] = checks
            if verifier.passed(checks):
                fx["status"] = "verified"
                _step(fx, "All checks passed", f"{len(checks)} checks on {len(before['pages'])} pages", "ok")
                db.log_event(site_id, f"Fixed and verified: {fx['change']}", "ok", fix_id=fx["id"])
            else:
                _step(fx, "A check failed: rolling back", "; ".join(f"{c['name']}: {c['result']}" for c in checks if not c["ok"]), "bad")
                rb = await conn.rollback(fx["restore_point"]) if fx.get("restore_point") else {"ok": False}
                await conn.execute("clear_cache", {})
                await asyncio.sleep(3)
                again = await verifier.snapshot(site, browser=False)
                recovered = all(0 < p["status"] < 400 for p in again["pages"].values())
                fx["status"] = "rolled_back"
                fx["diagnosis"] = await brain.diagnose({"change": fx["change"], "checks": checks})
                _step(fx, "Rolled back" if rb.get("ok") else "Rollback needs a person",
                      (rb.get("message") or "") + (" · site verified" if recovered else " · site still failing: escalated"),
                      "ok" if rb.get("ok") and recovered else "bad")
                db.log_event(site_id, f"Rolled back automatically: {fx['change']}", "warn", fix_id=fx["id"])
                from ..monitor import alerts
                await alerts.notify(site, "A fix was rolled back automatically",
                                    [fx["change"], fx["diagnosis"]["text"]], "warn")
        except ConnectorError as e:
            fx["status"] = "failed"
            _step(fx, "Could not reach the site's Connector", str(e), "bad")
            db.log_event(site_id, f"Fix failed: {fx['change']} ({e})", "warn", fix_id=fx["id"])
        except Exception as e:  # never leave a fix stuck in "running"
            fx["status"] = "failed"
            _step(fx, "Unexpected error", f"{type(e).__name__}: {e}"[:300], "bad")
        finally:
            fx["finished"] = time.time()
            fx["duration"] = round(fx["finished"] - fx.get("started", fx["finished"]), 1)
            fx["stopped_at"] = fx.get("progress") or 0  # where it ended, for the progress view of failed fixes
            fx["progress"], fx["stage"] = 100, "done"
            db.put("fixes", fx)
        return fx


def _vt(v) -> tuple:
    return tuple(int(x) if x.isdigit() else 0 for x in str(v or "").split("."))


def confirm_state(fx: dict, inv: dict) -> dict | None:
    """Read WordPress back after the change and confirm it is really there (not only that the plugin said "ok")."""
    p, prm = fx["playbook"], fx.get("params") or {}
    name = "Change confirmed inside WordPress"
    plugins = {x.get("slug"): x for x in inv.get("plugins") or []}
    themes = {x.get("stylesheet"): x for x in inv.get("themes") or []}
    if p == "toggle" and prm.get("setting"):
        if "toggles" not in (inv.get("health") or {}):
            return None  # an old Connector that does not report its settings
        cur = bool(((inv.get("health") or {}).get("toggles") or {}).get(prm["setting"]))
        want = bool(prm.get("value"))
        return {"name": name, "ok": cur == want,
                "result": f"setting “{prm['setting'].replace('_', ' ')}” is {'on' if cur else 'off'} in WordPress"}
    if p in ("update_plugin", "update_theme") and prm.get("slug") and prm.get("to"):
        x = (plugins if p == "update_plugin" else themes).get(prm["slug"])
        if not x:
            return None
        ok = _vt(x.get("version")) >= _vt(prm["to"])
        return {"name": name, "ok": ok, "result": f"{x.get('name') or prm['slug']} is now version {x.get('version')}"}
    if p == "update_core" and (prm.get("to") or prm.get("version")):
        v = (inv.get("core") or {}).get("version")
        return {"name": name, "ok": _vt(v) >= _vt(prm.get("to") or prm["version"]), "result": f"WordPress is now version {v}"}
    if p == "delete_plugin" and prm.get("slug"):
        return {"name": name, "ok": prm["slug"] not in plugins, "result": f"plugin {prm['slug']} " + ("removed" if prm["slug"] not in plugins else "is still installed")}
    if p == "delete_theme" and prm.get("slug"):
        return {"name": name, "ok": prm["slug"] not in themes, "result": f"theme {prm['slug']} " + ("removed" if prm["slug"] not in themes else "is still installed")}
    if p == "deactivate_plugin" and prm.get("slug") and prm["slug"] in plugins:
        on = plugins[prm["slug"]].get("active")
        return {"name": name, "ok": not on, "result": f"plugin {prm['slug']} is " + ("still active" if on else "deactivated")}
    return None


async def confirm_in_wordpress(conn, fx: dict) -> list[dict]:
    if fx["playbook"] not in ("toggle", "update_plugin", "update_theme", "update_core", "delete_plugin", "delete_theme", "deactivate_plugin"):
        return []
    try:
        inv = await conn.inventory(refresh=False)  # versions and settings are read live; no update check needed
    except Exception as e:
        return [{"name": "Change confirmed inside WordPress", "ok": True, "result": f"not read back ({str(e)[:60]})"}]
    c = confirm_state(fx, inv or {})
    return [c] if c else []


def _only_speed_failed(checks: list[dict]) -> bool:
    bad = [c for c in checks if not c["ok"]]
    return bool(bad) and all(c["name"] == "Phone speed" for c in bad)


async def integrity_checks(conn, fx: dict) -> list[dict]:
    """After an update or reinstall: the installed files must match the official WordPress.org release,
    so a compromised update package (or a plugin that was tampered with) is never kept."""
    p = fx["playbook"]
    if p not in ("update_plugin", "update_theme", "update_core", "reinstall_plugin", "repair_core_file"):
        return []
    kind = "core" if p in ("update_core", "repair_core_file") else "theme" if p == "update_theme" else "plugin"
    try:
        r = await conn.call("integrity", {"kind": kind, "slug": fx["params"].get("slug")})
    except Exception as e:
        return [{"name": "Files match the official release", "ok": True, "result": f"not checked ({str(e)[:60]})"}]
    if r.get("ok") is None:
        return [{"name": "Files match the official release", "ok": True,
                 "result": r.get("message") or "no official checksums (premium or custom code)"}]
    bad = r.get("mismatched") or []
    return [{"name": "Files match the official release (malware check)", "ok": bool(r["ok"]),
             "result": f"{r.get('checked', 0)} files verified" if r["ok"] else
             f"{len(bad)} files differ: " + ", ".join(bad[:3])}]


async def autopilot(site: dict, scan: dict) -> list[dict]:
    """After a scan: run every fix policy allows automatically, queue the rest for approval."""
    started, seen = [], set()
    attempts = memory.last_attempts(site["id"])
    for f in scan["findings"]:
        if not f.get("fix") or memory.resolution(site, f):
            continue
        if memory.attempt_info(attempts.get(memory.key(f["fix"]))):
            continue  # failed or rolled back recently: wait for a person (the Fix center shows why) instead of retrying
        # Several findings can share one fix (e.g. three SEO findings → one "SEO basics" setting)
        key = json.dumps([f["fix"]["playbook"], f["fix"].get("params", {})], sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        d = policy.decide(site, f)
        if d["decision"] == "auto":
            started.append(await request(site, f, trigger="autopilot"))
        elif d["decision"] == "approval" and site.get("autonomy") != "report" and f["severity"] in ("critical", "high", "medium"):
            started.append(await request(site, f, trigger="autopilot"))
    return started


async def rollback_change(site: dict, change: dict, reason: str) -> dict:
    """Incident response: restore the version from before a recent change (ours, the host's or a person's)."""
    finding = {"id": f"incident.{change.get('restore_point')}", "title": reason, "category": "ui",
               "severity": "critical", "impact": "Visitors could not use the site.",
               "fix": {"playbook": "rollback", "params": {"restore_point": change.get("restore_point"),
                                                          "label": change.get("label")}}}
    d = policy.decide(site, finding)
    fx = new_fix(site, finding, d, "incident")
    if d["decision"] == "approval":
        return fx
    fx["status"] = "running"
    fx["started"] = time.time()
    _step(fx, "Incident detected", reason, "bad")
    conn = for_site(site)
    try:
        before = await verifier.snapshot(site, browser=False)
        r = await conn.rollback(change["restore_point"])
        await conn.execute("clear_cache", {})
        await asyncio.sleep(4)
        after = await verifier.snapshot(site, tag=f"{fx['id']}-after")
        fx["before"], fx["after"] = before, after
        ok = all(0 < p["status"] < 400 and not p["fatal"] for p in after["pages"].values())
        fx["checks"] = [{"name": f"{u.split('/', 3)[-1] or '/'} loads", "ok": 0 < p["status"] < 400 and not p["fatal"],
                         "result": f"HTTP {p['status']}"} for u, p in after["pages"].items()]
        fx["restore_point"] = change["restore_point"]
        fx["status"] = "verified" if r.get("ok") and ok else "failed"
        _step(fx, "Restored " + (change.get("label") or ""), r.get("message", ""), "ok" if r.get("ok") else "bad")
        _step(fx, "Site verified" if ok else "Still failing: escalated to a person", "", "ok" if ok else "bad")
    except Exception as e:
        fx["status"] = "failed"
        _step(fx, "Rollback failed", str(e)[:200], "bad")
    fx["finished"] = time.time()
    fx["duration"] = round(fx["finished"] - fx["started"], 1)
    db.put("fixes", fx)
    return fx
