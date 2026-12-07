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

    @property
    def ok(self) -> bool:
        return self.error is None and 200 <= self.status < 400


async def fetch_page(c: httpx.AsyncClient, url: str) -> Page:
    t0 = time.perf_counter()
    try:
        async with c.stream("GET", url) as r:
            ttfb = int((time.perf_counter() - t0) * 1000)
            body = await r.aread()
        elapsed = int((time.perf_counter() - t0) * 1000)
        ctype = r.headers.get("content-type", "")
        html = body.decode(r.encoding or "utf-8", errors="replace") if "html" in ctype or not ctype else ""
        page = Page(url, str(r.url), r.status_code, {k.lower(): v for k, v in r.headers.items()}, html,
                    elapsed, ttfb, len(body), r.headers.get("content-encoding"),
                    [str(h.url) for h in r.history])
        if html:
            page.soup = BeautifulSoup(html, "html.parser")
        return page
    except Exception as e:  # network errors become a failed page, never a crash
        return Page(url, url, 0, {}, "", int((time.perf_counter() - t0) * 1000), 0, 0, None,
                    error=f"{type(e).__name__}: {e}"[:200])


async def probe(c: httpx.AsyncClient, url: str, method: str = "GET", max_bytes: int = 4096, **kw) -> dict:
    """Light request that returns status, headers and the first bytes only."""
    t0 = time.perf_counter()
    try:
        async with c.stream(method, url, **kw) as r:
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
        return {"url": url, "final_url": url, "status": 0, "headers": {}, "body": "",
                "error": f"{type(e).__name__}"[:80], "ms": int((time.perf_counter() - t0) * 1000)}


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
