"""Tiny document store on SQLite. Each collection is a table of JSON documents.

Collections: sites, scans, fixes, events, checks, incidents, reports, settings, deliveries.
No server to install; the file lives in data/isigma.db.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from typing import Any

from .config import settings

_DB = settings.data_dir / "isigma.db"
_lock = threading.RLock()
_conn = sqlite3.connect(_DB, check_same_thread=False)
_conn.execute("PRAGMA journal_mode=WAL")
COLLECTIONS = ("sites", "scans", "fixes", "events", "checks", "incidents", "reports", "settings", "deliveries",
               "users", "sessions", "companies", "payments")
for c in COLLECTIONS:
    _conn.execute(
        f"CREATE TABLE IF NOT EXISTS {c} (id TEXT PRIMARY KEY, site_id TEXT, created REAL, data TEXT)"
    )
    _conn.execute(f"CREATE INDEX IF NOT EXISTS idx_{c}_site ON {c}(site_id, created)")
_conn.commit()


def new_id(prefix: str = "") -> str:
    return prefix + uuid.uuid4().hex[:10]


def now() -> float:
    return time.time()


def _check(col: str) -> None:
    if col not in COLLECTIONS:
        raise ValueError(f"unknown collection {col}")


def put(col: str, doc: dict) -> dict:
    _check(col)
    doc.setdefault("id", new_id())
    doc.setdefault("created", now())
    doc["updated"] = now()
    with _lock:
        _conn.execute(
            f"INSERT OR REPLACE INTO {col} (id, site_id, created, data) VALUES (?,?,?,?)",
            (doc["id"], doc.get("site_id"), doc["created"], json.dumps(doc, default=str)),
        )
        _conn.commit()
    return doc


def get(col: str, id: str) -> dict | None:
    _check(col)
    with _lock:
        row = _conn.execute(f"SELECT data FROM {col} WHERE id=?", (id,)).fetchone()
    return json.loads(row[0]) if row else None


def find(col: str, site_id: str | None = None, limit: int = 200, since: float | None = None) -> list[dict]:
    _check(col)
    q, args = f"SELECT data FROM {col} WHERE 1=1", []
    if site_id is not None:
        q += " AND site_id=?"
        args.append(site_id)
    if since is not None:
        q += " AND created>=?"
        args.append(since)
    q += " ORDER BY created DESC LIMIT ?"
    args.append(limit)
    with _lock:
        rows = _conn.execute(q, args).fetchall()
    return [json.loads(r[0]) for r in rows]


def delete(col: str, id: str) -> None:
    _check(col)
    with _lock:
        _conn.execute(f"DELETE FROM {col} WHERE id=?", (id,))
        _conn.commit()


def delete_site_data(site_id: str) -> None:
    with _lock:
        for c in COLLECTIONS:
            col = "id" if c == "sites" else "site_id"
            _conn.execute(f"DELETE FROM {c} WHERE {col}=?", (site_id,))
        _conn.commit()


def update(col: str, id: str, **fields: Any) -> dict | None:
    doc = get(col, id)
    if not doc:
        return None
    doc.update(fields)
    return put(col, doc)


def log_event(site_id: str | None, msg: str, kind: str = "info", **extra: Any) -> dict:
    return put("events", {"id": new_id("ev_"), "site_id": site_id, "msg": msg, "kind": kind, **extra})
