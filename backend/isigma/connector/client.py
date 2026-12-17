"""Signed client for the iSigma Connector WordPress plugin.

Every request is signed with HMAC-SHA256 over (method, route, query, timestamp, nonce, body hash)
using the per-site key shown in WP Admin → Settings → iSigma Connector. The plugin
rejects unsigned, expired (>5 min) or replayed requests, and refuses to make any
change unless the site owner ticked "Allow iSigma to apply fixes".
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from urllib.parse import quote

import httpx

from ..config import settings


class ConnectorError(Exception):
    pass


LATEST_PLUGIN = "1.5.0"  # keep in sync with wordpress-plugin/isigma-connector/isigma-connector.php


def sign(key: str, ts: str, nonce: str, route: str, body: bytes) -> str:
    """v1 signature, still sent so Connectors older than 1.5 keep working."""
    msg = f"{ts}\n{nonce}\n{route}\n{hashlib.sha256(body).hexdigest()}".encode()
    return hmac.new(key.encode(), msg, hashlib.sha256).hexdigest()


def canonical_query(params: dict | None) -> str:
    """Query parameters except rest_route, sorted, encoded like PHP's rawurlencode, joined with &."""
    items = sorted((str(k), str(v)) for k, v in (params or {}).items() if k != "rest_route")
    return "&".join(f"{quote(k, safe='')}={quote(v, safe='')}" for k, v in items)


def sign_v2(key: str, method: str, route: str, query: dict | None, ts: str, nonce: str, body: bytes) -> str:
    """v2 (Connector 1.5+): also covers the HTTP method and the query string."""
    msg = "\n".join(["v2", method.upper(), route, canonical_query(query), ts, nonce, hashlib.sha256(body).hexdigest()])
    return hmac.new(key.encode(), msg.encode(), hashlib.sha256).hexdigest()


def _base_from_redirect(location: str, route: str) -> str | None:
    """The site's real address when WordPress redirects (http → https, example.com → www.example.com, a subfolder)."""
    loc = location or ""
    for marker in (f"/wp-json/isigma/v1/{route}", "/?rest_route=", "?rest_route="):
        if marker in loc:
            base = loc.split(marker, 1)[0].rstrip("/")
            return base if base.startswith(("http://", "https://")) else None
    return None


class Connector:
    def __init__(self, site_url: str, key: str, timeout: float = 120):
        self.base = site_url.rstrip("/")
        self.key = key
        self.timeout = timeout
        self._mode = None  # "pretty" (/wp-json/...) or "plain" (?rest_route=...)

    def _urls(self, route: str) -> list[str]:
        pretty = f"{self.base}/wp-json/isigma/v1/{route}"
        plain = f"{self.base}/?rest_route=/isigma/v1/{route}"
        if self._mode == "plain":
            return [plain]
        if self._mode == "pretty":
            return [pretty]
        return [pretty, plain]

    async def call(self, route: str, payload: dict | None = None) -> dict:
        body = json.dumps(payload or {}, separators=(",", ":")).encode()
        last, moved = None, 0
        urls = self._urls(route)
        while urls:
            url = urls.pop(0)
            ts, nonce = str(int(time.time())), secrets.token_hex(12)
            headers = {"Content-Type": "application/json", "User-Agent": settings.user_agent,
                       "X-iSigma-Timestamp": ts, "X-iSigma-Nonce": nonce,
                       "X-iSigma-Signature": sign(self.key, ts, nonce, route, body),
                       "X-iSigma-Signature-V2": sign_v2(self.key, "POST", route, {}, ts, nonce, body)}
            try:
                async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=False) as c:
                    r = await c.post(url, content=body, headers=headers)
            except httpx.HTTPError as e:
                last = ConnectorError(f"Cannot reach the site: {type(e).__name__}")
                continue
            if r.status_code == 404 and "rest_no_route" in r.text:
                if route == "status" or self._mode is None and route in ("inventory",):
                    last = ConnectorError("The iSigma Connector plugin is not active on this site.")
                    continue
                raise ConnectorError(f"The iSigma Connector on this site is older than this feature ({route}). "
                                     f"Update it: Connect WordPress → download the new zip → upload it in WordPress "
                                     f"and choose “Replace current with uploaded”.")
            if r.status_code in (301, 302, 303, 307, 308):
                new = _base_from_redirect(r.headers.get("location", ""), route)
                if new and new != self.base and moved < 2:
                    # Same WordPress at its real address: send the signed request there (a redirect would drop the body)
                    moved += 1
                    self.base, self._mode = new, None
                    urls = self._urls(route)
                    continue
                last = ConnectorError(f"The site redirects iSigma to {r.headers.get('location')}. Use the site's final address "
                                      f"(as it shows in the browser) as the site URL in iSigma → Settings.")
                continue
            try:
                data = r.json()
            except ValueError:
                last = ConnectorError(f"Unexpected response ({r.status_code}). A security plugin or firewall may block /wp-json.")
                continue
            if r.status_code >= 400:
                raise ConnectorError(data.get("message") or f"Connector error {r.status_code}")
            self._mode = "plain" if "rest_route" in url else "pretty"
            return data
        raise last or ConnectorError("Connector unreachable")

    # --- read
    async def status(self) -> dict:
        return await self.call("status")

    async def inventory(self, refresh: bool = False) -> dict:
        return await self.call("inventory", {"refresh": refresh})

    async def changes(self, since: float = 0) -> list[dict]:
        return (await self.call("changes", {"since": int(since)})).get("changes", [])

    async def restore_points(self) -> list[dict]:
        return (await self.call("restore-points")).get("restore_points", [])

    # --- write (each returns {"ok", "message", "restore_point", ...})
    async def execute(self, playbook: str, params: dict) -> dict:
        return await self.call("execute", {"playbook": playbook, "params": params})

    async def push_report(self, summary: dict) -> dict:
        """Store the latest grade and top issues for the wp-admin dashboard widget (read-only data)."""
        return await self.call("report", summary)

    async def rollback(self, restore_point: str) -> dict:
        return await self.call("rollback", {"restore_point": restore_point})


def for_site(site: dict) -> Connector | None:
    c = site.get("connector") or {}
    if c.get("key"):
        return Connector(c.get("api_base") or site["url"], c["key"])
    return None


def for_staging(site: dict) -> Connector | None:
    s = site.get("staging") or {}
    if s.get("url") and s.get("key"):
        return Connector(s["url"], s["key"])
    return None
