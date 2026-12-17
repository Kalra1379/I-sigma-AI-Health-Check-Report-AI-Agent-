"""A fake WordPress site that speaks the iSigma Connector protocol (same HMAC signing as
the PHP plugin). Used by the tests to run the real fix engine end to end:
restore point → change → verify → keep or roll back.

"bad-plugin" is rigged: updating it makes the home page show a PHP critical error,
so the fix engine must detect the regression and roll it back.
"""
from __future__ import annotations

import copy
import hashlib
import hmac
import json
import time

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from isigma.connector.client import sign_v2

KEY = "k" * 64

INITIAL = {
    "plugins": {
        "good-plugin": {"file": "good-plugin/good-plugin.php", "version": "1.0.0", "update": "1.0.1", "active": True},
        "bad-plugin": {"file": "bad-plugin/bad-plugin.php", "version": "2.0.0", "update": "2.0.1", "active": True},
        "old-unused": {"file": "old-unused/old-unused.php", "version": "0.9", "update": None, "active": False},
    },
    "toggles": {},
    "broken": False,
    "db": {"cleanup": {"revisions": 1800, "auto_drafts": 40, "trashed_posts": 12, "spam_comments": 950, "trashed_comments": 3,
                       "pingbacks": 20, "expired_transients": 400, "orphan_postmeta": 230, "orphan_commentmeta": 0,
                       "orphan_termmeta": 0, "orphan_usermeta": 5, "orphan_relationships": 7, "duplicate_postmeta": 60,
                       "oembed_cache": 15, "action_scheduler": 5200, "wc_sessions": None},
           "autoload": {"total_kb": 1900, "count": 512, "top": [
               {"name": "rewrite_rules", "kb": 120.0, "owner": "WordPress", "status": "core", "safe": False},
               {"name": "old_slider_cache", "kb": 640.0, "owner": "revslider", "status": "leftover", "safe": True},
               {"name": "wpseo_titles", "kb": 14.0, "owner": "wordpress-seo", "status": "plugin", "safe": True}]},
           "autoload_off": [],
           "tables": [
               {"name": "wp_posts", "engine": "InnoDB", "rows": 9000, "data_mb": 40.0, "index_mb": 6.0, "overhead_mb": 9.0, "collation": "utf8mb4_unicode_ci", "owner": "WordPress", "status": "core"},
               {"name": "wp_options", "engine": "InnoDB", "rows": 900, "data_mb": 4.0, "index_mb": 0.5, "overhead_mb": 1.5, "collation": "utf8mb4_unicode_ci", "owner": "WordPress", "status": "core"},
               {"name": "wp_revslider_slides", "engine": "MyISAM", "rows": 300, "data_mb": 3.0, "index_mb": 0.1, "overhead_mb": 0.0, "collation": "utf8mb4_unicode_ci", "owner": "revslider", "status": "leftover"},
               {"name": "wp_wc_orders", "engine": "InnoDB", "rows": 50, "data_mb": 1.0, "index_mb": 0.2, "overhead_mb": 0.0, "collation": "utf8mb4_unicode_ci", "owner": "woocommerce", "status": "plugin"}]},
}


def make_app() -> FastAPI:
    app = FastAPI()
    state = {"s": copy.deepcopy(INITIAL), "rps": {}, "nonces": set(), "calls": []}

    @app.get("/", response_class=HTMLResponse)
    def home():
        s = state["s"]
        if s["broken"]:
            return HTMLResponse("<html><body>There has been a critical error on this website.</body></html>", 500)
        css = "".join(p.get("css", "") for p in s.get("patches", {}).values())
        return f"""<html><head><title>Mock Shop</title><meta name="viewport" content="width=device-width"><style>{css}</style>
        <link rel="stylesheet" href="/wp-content/themes/t/style.css"></head>
        <body><h1>Welcome</h1><p>Plugins: {', '.join(k for k, v in s['plugins'].items() if v['active'])}</p></body></html>"""

    @app.get("/wp-content/themes/t/style.css")
    def css():
        return HTMLResponse("body{color:#111}", media_type="text/css")

    def verify(route: str, body: bytes, h) -> bool:
        # same rules as the Connector 1.5: v2 signature (method + route + query + body), digits-only timestamp
        ts, nonce, sig = h.get("x-isigma-timestamp"), h.get("x-isigma-nonce"), h.get("x-isigma-signature-v2")
        if not (ts and nonce and sig) or not ts.isdigit() or abs(time.time() - int(ts)) > 300 or nonce in state["nonces"]:
            return False
        exp = sign_v2(KEY, "POST", route, {}, ts, nonce, body)
        if not hmac.compare_digest(exp, sig):
            return False
        state["nonces"].add(nonce)
        return True

    @app.post("/wp-json/isigma/v1/{route}")
    async def api(route: str, request: Request):
        body = await request.body()
        if not verify(route, body, request.headers):
            return JSONResponse({"code": "isigma_bad_signature", "message": "Invalid signature."}, 401)
        p = json.loads(body or b"{}")
        state["calls"].append((route, p))
        s = state["s"]
        if route == "status":
            return {"ok": True, "version": "1.3.1", "wp_version": "6.9", "writes_allowed": True}
        if route == "inventory":
            return {"core": {"version": "6.9", "update": None},
                    "plugins": [{"slug": k, "name": k, **v} for k, v in s["plugins"].items()],
                    "themes": [{"stylesheet": "t", "name": "T", "version": "1.0", "active": True, "update": None}],
                    "health": {"php_version": "8.3.1", "file_edit_enabled": True, "admin_users": ["owner"],
                               "toggles": dict(s["toggles"])}}
        if route == "malware-scan":
            # two chunks, like the real chunked scan; one web shell in uploads
            state["mscan"] = 0 if p.get("reset") else state.get("mscan", 0) + 1
            if state["mscan"] < 1:
                return {"done": False, "phase": "files", "files_scanned": 120}
            return {"done": True, "phase": "database", "files_scanned": 240, "core_checked": 1000,
                    "plugins_verified": ["good-plugin"], "duration": 3,
                    "results": [{"type": "signature", "path": "wp-content/uploads/2026/11/x.php", "severity": "critical",
                                 "signature": "Known web shell", "snippet": "FilesMan"}]}
        if route == "integrity":
            tampered = state.get("tampered") and p.get("slug") == state["tampered"]
            return {"ok": not tampered, "checked": 12, "mismatched": ["evil.php (added)"] if tampered else []}
        if route == "preview":
            state["preview"] = p
            return {"ok": True, "token": "pv123", "expires_in": 1800}
        if route == "security-stats":
            return {"firewall": False, "limit_login": False, "blocked_24h": 0, "blocked_7d": 0, "recent": []}
        if route == "db-analyze":
            d = s["db"]
            tables = d["tables"]
            return {"ok": True, "prefix": "wp_", "keep_revisions": p.get("keep_revisions", 3),
                    "size_mb": round(sum(t["data_mb"] + t["index_mb"] for t in tables), 2),
                    "overhead_mb": round(sum(t["overhead_mb"] for t in tables), 2), "tables": tables, "cleanup": d["cleanup"],
                    "autoload": d["autoload"], "server": {"type": "MariaDB", "version": "10.4.32", "buffer_pool_mb": 128,
                                                          "innodb_data_mb": 52.0, "slow_query_log": False}}
        if route == "integrations":
            imgs = s.setdefault("images", [{"id": 10 + i, "file": f"big{i}.jpg", "kb": 900, "w": 4000, "h": 3000} for i in range(5)])
            return {"ok": True, "plugins": [{"file": "wordfence/wordfence.php", "kind": "security", "name": "Wordfence",
                                             "version": "8.0.1", "active": True}],
                    "wordfence": {"active": True, "open": 2, "issues": [
                        {"type": "file", "level": "high", "message": "Modified plugin file: x.php", "time": 0},
                        {"type": "wpscan", "level": "medium", "message": "Plugin abandoned", "time": 0}]},
                    "images": {"images": 40, "oversized": len(imgs), "oversized_mb": round(len(imgs) * 0.9, 1), "top": imgs,
                               "webp_supported": True},
                    "native": {"elementor": True, "additional_css": True}}
        if route == "report":
            state["report"] = p
            return {"ok": True}
        if route == "changes":
            return {"changes": []}
        if route == "restore-points":
            return {"restore_points": [{"id": k, "time": int(time.time()), "type": "plugin_files", "label": f"restore point {k}"}
                                       for k in state["rps"]]}
        if route == "rollback":
            rp = state["rps"].get(p.get("restore_point"))
            if not rp:
                return {"ok": False, "message": "Restore point not found"}
            state["s"] = copy.deepcopy(rp)
            return {"ok": True, "message": "Restored"}
        if route == "execute":
            pb, prm = p["playbook"], p.get("params", {})
            if pb == "clear_cache":
                return {"ok": True, "message": "Cleared", "restore_point": None}
            rp_id = f"rp-{len(state['rps']) + 1}"
            state["rps"][rp_id] = copy.deepcopy(s)
            if pb == "update_plugin":
                pl = s["plugins"][prm["slug"]]
                pl["version"], pl["update"] = pl["update"], None
                if prm["slug"] == "bad-plugin":
                    s["broken"] = True
            elif pb == "delete_plugin":
                if s["plugins"][prm["slug"]]["active"]:
                    return {"ok": False, "message": "Refused: active"}
                del s["plugins"][prm["slug"]]
            elif pb == "toggle":
                s["toggles"][prm["setting"]] = prm["value"]
            elif pb == "ui_patch":
                s.setdefault("patches", {})[prm["id"]] = prm
            elif pb == "optimize_images":
                s["images"] = []
            elif pb == "db_cleanup":
                for k in prm.get("items", []):
                    if k in s["db"]["cleanup"] and s["db"]["cleanup"][k] is not None:
                        s["db"]["cleanup"][k] = 0
                if state.get("db_break"):
                    s["broken"] = True
            elif pb == "db_optimize_tables":
                for t in s["db"]["tables"]:
                    if t["name"] in prm.get("tables", []):
                        t["overhead_mb"] = 0.0
                state["rps"].pop(rp_id)  # nothing to restore: the data does not change
                return {"ok": True, "message": "Optimized", "restore_point": None}
            elif pb == "db_autoload_off":
                s["db"]["autoload_off"] += prm.get("options", [])
            elif pb in ("db_archive_tables", "db_convert_innodb"):
                for t in s["db"]["tables"]:
                    if t["name"] in prm.get("tables", []):
                        if pb == "db_convert_innodb":
                            t["engine"] = "InnoDB"
                        else:
                            t["status"], t["name"] = "archived", "wp_isg_arch_" + t["name"][3:]
            else:
                return {"ok": False, "message": "Unknown playbook"}
            return {"ok": True, "message": f"{pb} done", "restore_point": rp_id}
        return JSONResponse({"code": "rest_no_route"}, 404)

    app.state.mock = state
    return app
