"""HTTP fetching and HTML parsing shared by every check."""
from __future__ import annotations

import asyncio
import importlib.util
import re
import time
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse, urldefrag

import httpx
from bs4 import BeautifulSoup

from ..config import settings

# httpx can only decode Brotli responses when the brotli package is installed
_ENC = "gzip, deflate, br" if importlib.util.find_spec("brotli") else "gzip, deflate"
HEADERS = {"User-Agent": settings.user_agent, "Accept-Language": "en", "Accept-Encoding": _ENC,
           "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}


# Some hosts' bot protection (seen on Hostinger) silently drops non-browser clients that claim to be Chrome,
# while others (Cloudflare and similar) block unknown bots. Every request therefore falls back to the other
# identity once when the site refuses the connection or answers 403/406/429/503, and the identity that worked
# is remembered per host for the rest of the run.
BOT_UA = "iSigmaHealthCheck/2.0 (+https://isigmasolutions.com/; website health monitor)"
_UA_FOR_HOST: dict[str, str] = {}
_RETRY_STATUS = {403, 406, 429, 503}
_RETRY_ERRORS = (httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError, httpx.ConnectTimeout, httpx.ReadTimeout)


def _host(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def _identities(url: str) -> list[str]:
    first = _UA_FOR_HOST.get(_host(url), settings.user_agent)
    return [first] + [u for u in (settings.user_agent, BOT_UA) if u != first]


def _ua_headers(c: httpx.AsyncClient, ua: str) -> dict:
    """Only the default identity is swapped; clients made on purpose as Googlebot etc. keep theirs."""
    return {"User-Agent": ua} if c.headers.get("user-agent") == settings.user_agent else {}


def client(timeout: float = 20) -> httpx.AsyncClient:
    return httpx.AsyncClient(headers=HEADERS, timeout=timeout, follow_redirects=True,
                             limits=httpx.Limits(max_connections=12))


def normalize_url(url: str) -> str:
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    p = urlparse(url)
    path = p.path or "/"
    # Accept /wp-admin links people paste: scan the site, not the login screen.
    path = re.sub(r"/wp-(admin|login\.php).*$", "/", path)
    return f"{p.scheme.lower()}://{p.netloc.lower()}{path}"


def origin(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"


def same_site(a: str, b: str) -> bool:
    ha, hb = urlparse(a).netloc.lower(), urlparse(b).netloc.lower()
    return ha.removeprefix("www.") == hb.removeprefix("www.")


@dataclass
class Page:
    url: str
    final_url: str
    status: int
    headers: dict
    html: str
    elapsed_ms: int
    ttfb_ms: int
    size: int
    encoding: str | None
    redirects: list[str] = field(default_factory=list)
    soup: BeautifulSoup | None = None
    error: str | None = None
    retryable: bool = False
    blocked: str | None = None
    cookies: list[str] = field(default_factory=list)  # every Set-Cookie header (a dict keeps only one)

    @property
    def ok(self) -> bool:
        return self.error is None and 200 <= self.status < 400


async def fetch_page(c: httpx.AsyncClient, url: str) -> Page:
    ids = _identities(url)
    page = await _fetch_page(c, url, ids[0])
    page.blocked = challenge_of(page.html, page.final_url) if page.html else None
    if (page.status == 0 and page.retryable) or page.status in _RETRY_STATUS or page.blocked:
        alt = await _fetch_page(c, url, ids[1])
        alt.blocked = challenge_of(alt.html, alt.final_url) if alt.html else None
        if alt.ok and not alt.blocked:
            _UA_FOR_HOST[_host(url)] = ids[1]
            return alt
        if page.blocked or alt.blocked:
            page.blocked = page.blocked or alt.blocked
            page.error = f"{page.blocked} showed a robot challenge instead of the site"
    return page


async def _fetch_page(c: httpx.AsyncClient, url: str, ua: str) -> Page:
    t0 = time.perf_counter()
    try:
        async with c.stream("GET", url, headers=_ua_headers(c, ua)) as r:
            ttfb = int((time.perf_counter() - t0) * 1000)
            body = await r.aread()
        elapsed = int((time.perf_counter() - t0) * 1000)
        ctype = r.headers.get("content-type", "")
        html = body.decode(r.encoding or "utf-8", errors="replace") if "html" in ctype or not ctype else ""
        page = Page(url, str(r.url), r.status_code, {k.lower(): v for k, v in r.headers.items()}, html,
                    elapsed, ttfb, len(body), r.headers.get("content-encoding"),
                    [str(h.url) for h in r.history])
        page.cookies = r.headers.get_list("set-cookie")
        if html:
            page.soup = BeautifulSoup(html, "html.parser")
        return page
    except Exception as e:  # network errors become a failed page, never a crash
        p = Page(url, url, 0, {}, "", int((time.perf_counter() - t0) * 1000), 0, 0, None, error=_explain(e))
        p.retryable = isinstance(e, _RETRY_ERRORS)
        return p


def _explain(e: Exception) -> str:
    """Plain-language reason a page could not be loaded."""
    name, msg = type(e).__name__, str(e)
    if isinstance(e, httpx.ConnectError) and ("getaddrinfo" in msg or "Name or service" in msg or "nodename" in msg):
        return f"The domain name does not resolve (DNS): check the address is spelled right and the domain is active. ({name})"
    if isinstance(e, httpx.ConnectError) and "CERTIFICATE" in msg.upper():
        return f"The SSL certificate is not valid for this address. ({name}: {msg})"[:240]
    if isinstance(e, httpx.RemoteProtocolError):
        return f"The server closed the connection without answering (often hosting bot protection or a firewall). ({name})"
    if isinstance(e, (httpx.ConnectTimeout, httpx.ReadTimeout, httpx.PoolTimeout)):
        return f"The server did not answer within the time limit. ({name})"
    return f"{name}: {msg}"[:200]


async def probe(c: httpx.AsyncClient, url: str, method: str = "GET", max_bytes: int = 4096, **kw) -> dict:
    """Light request that returns status, headers and the first bytes only."""
    ids = _identities(url)
    res = await _probe(c, url, method, max_bytes, ids[0], **kw)
    if (res["status"] == 0 and res.get("retryable")) or res["status"] in _RETRY_STATUS:
        alt = await _probe(c, url, method, max_bytes, ids[1], **kw)
        if 0 < alt["status"] < 400:
            _UA_FOR_HOST[_host(url)] = ids[1]
            return alt
    return res


async def _probe(c: httpx.AsyncClient, url: str, method: str, max_bytes: int, ua: str, **kw) -> dict:
    t0 = time.perf_counter()
    headers = {**_ua_headers(c, ua), **(kw.pop("headers", None) or {})}
    try:
        async with c.stream(method, url, headers=headers, **kw) as r:
            chunk = b""
            async for part in r.aiter_bytes():
                chunk += part
                if len(chunk) >= max_bytes:
                    break
            return {"url": url, "final_url": str(r.url), "status": r.status_code,
                    "headers": {k.lower(): v for k, v in r.headers.items()},
                    "body": chunk[:max_bytes].decode("utf-8", errors="replace"),
                    "ms": int((time.perf_counter() - t0) * 1000)}
    except Exception as e:
        return {"url": url, "final_url": url, "status": 0, "headers": {}, "body": "", "retryable": isinstance(e, _RETRY_ERRORS),
                "error": f"{type(e).__name__}"[:80], "ms": int((time.perf_counter() - t0) * 1000)}


async def get(c: httpx.AsyncClient, url: str, **kw) -> httpx.Response:
    """c.get() with the identity fallback (raises like c.get when every identity fails)."""
    ids = _identities(url)
    last = None
    for i, ua in enumerate(ids[:2]):
        try:
            r = await c.get(url, headers={**_ua_headers(c, ua), **(kw.pop("headers", None) or {})}, **kw)
            if r.status_code in _RETRY_STATUS and i == 0:
                last = r
                continue
            if i:
                _UA_FOR_HOST[_host(url)] = ua
            return r
        except _RETRY_ERRORS as e:
            last = e
    if isinstance(last, httpx.Response):
        return last
    raise last


# Bot-protection pages (SiteGround, Cloudflare, Sucuri, Imunify, Wordfence…) that stand in for the real page.
CHALLENGE = re.compile(r"(/\.well-known/sgcaptcha|Robot Challenge Screen|cf-chl-|Just a moment\.\.\.|Attention Required! \| Cloudflare"
                       r"|Checking your browser|sucuri_cloudproxy_js|Imunify360|captcha-delivery\.com|Access denied by Wordfence)", re.I)


def challenge_of(text: str, url: str = "") -> str | None:
    """Name of the bot protection when this page is a challenge instead of the site, else None."""
    m = CHALLENGE.search((url or "") + " " + (text or "")[:20000])
    if not m:
        return None
    t = m.group(0).lower()
    return ("SiteGround" if "sgcaptcha" in t or "robot challenge" in t else "Cloudflare" if "cf" in t or "cloudflare" in t or "just a moment" in t
            else "Sucuri" if "sucuri" in t else "Imunify360" if "imunify" in t else "Wordfence" if "wordfence" in t else "DataDome" if "captcha-delivery" in t
            else "the host's bot protection")


async def gather_limited(coros, limit: int = 10):
    sem = asyncio.Semaphore(limit)

    async def run(co):
        async with sem:
            return await co
    return await asyncio.gather(*(run(c) for c in coros))


def links(page: Page) -> list[str]:
    if not page.soup:
        return []
    out = []
    for a in page.soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#", "data:")):
            continue
        u = urldefrag(urljoin(page.final_url, href))[0]
        if u.startswith("http"):
            out.append(u)
    return list(dict.fromkeys(out))


def assets(page: Page) -> dict[str, list[dict]]:
    """Stylesheets, scripts, images and fonts referenced by the HTML."""
    res = {"css": [], "js": [], "img": [], "other": []}
    if not page.soup:
        return res
    base = page.final_url
    for l in page.soup.find_all("link", href=True):
        rel = " ".join(l.get("rel") or []).lower()
        if "stylesheet" in rel:
            res["css"].append({"url": urljoin(base, l["href"]), "in_head": l.find_parent("head") is not None,
                               "media": l.get("media", "all"), "id": l.get("id", "")})
        elif "preload" in rel and l.get("as") == "font":
            res["other"].append({"url": urljoin(base, l["href"]), "kind": "font"})
    for s in page.soup.find_all("script", src=True):
        res["js"].append({"url": urljoin(base, s["src"]), "in_head": s.find_parent("head") is not None,
                          "async": s.has_attr("async"), "defer": s.has_attr("defer") or s.get("type") == "module",
                          "id": s.get("id", "")})
    for i in page.soup.find_all("img"):
        src = i.get("src") or i.get("data-src") or ""
        if src.startswith("data:") or not src:
            continue
        res["img"].append({"url": urljoin(base, src), "alt": i.get("alt"), "loading": i.get("loading", ""),
                           "width": i.get("width"), "height": i.get("height"),
                           "srcset": bool(i.get("srcset")), "class": " ".join(i.get("class") or [])})
    return res
