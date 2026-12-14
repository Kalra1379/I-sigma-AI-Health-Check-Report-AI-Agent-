"""Broken CSS, JavaScript, images and fonts, found without a browser.

A stylesheet that returns 404, or returns an HTML error page with status 200,
is the most common reason a WordPress page suddenly "looks broken". We also
look inside each stylesheet for fonts and background images that no longer load,
and for unbalanced braces that make browsers drop the rules after them.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

import httpx

from . import wordpress
from .findings import finding, stable_id
from .http import Page, assets, gather_limited, probe
from .http import get as http_get

CSS_URL = re.compile(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)")


def _component(url: str) -> str:
    slug = wordpress.plugin_slug_from_url(url)
    if slug:
        return f"plugin {slug}"
    m = re.search(r"/wp-content/themes/([^/]+)/", url)
    if m:
        return f"theme {m.group(1)}"
    if "/wp-includes/" in url:
        return "WordPress core"
    return urlparse(url).netloc


async def _get_css(c: httpx.AsyncClient, url: str, referer: str = "") -> dict:
    try:
        r = await http_get(c, url, timeout=15, headers={"Referer": referer} if referer else None)
        return {"url": url, "status": r.status_code, "ctype": r.headers.get("content-type", ""),
                "text": r.text if r.status_code == 200 else "", "size": len(r.content),
                "encoding": r.headers.get("content-encoding"), "cache": r.headers.get("cache-control", "")}
    except Exception as e:
        return {"url": url, "status": 0, "ctype": "", "text": "", "size": 0, "error": type(e).__name__,
                "encoding": None, "cache": ""}


def _brace_problem(css: str) -> str | None:
    s = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    s = re.sub(r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'", "", s)
    depth = 0
    for i, ch in enumerate(s):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return f"unexpected '}}' near: {s[max(0, i - 60):i + 1].strip()[-80:]}"
    if depth > 0:
        return f"{depth} unclosed '{{' block(s); rules after it are ignored by browsers"
    return None


async def check(c: httpx.AsyncClient, page: Page, pages: list[Page]) -> tuple[list[dict], dict]:
    out: list[dict] = []
    a = assets(page)
    stats = {"css": len(a["css"]), "js": len(a["js"]), "img": len(a["img"])}

    # Stylesheets: fetch fully so we can inspect them
    css_res = await gather_limited([_get_css(c, x["url"], page.final_url) for x in a["css"]], 8)
    broken_css, bad_syntax, css_refs = [], [], []
    for r in css_res:
        if r["status"] != 200:
            broken_css.append(r)
            continue
        if "text/html" in r["ctype"] or r["text"].lstrip().lower().startswith(("<!doctype", "<html")):
            broken_css.append({**r, "status": "200 but returns an HTML page"})
            continue
        prob = _brace_problem(r["text"])
        if prob:
            bad_syntax.append({"url": r["url"], "problem": prob})
        for ref in CSS_URL.findall(r["text"])[:40]:
            if not ref.startswith(("data:", "#", "about:")):
                css_refs.append((urljoin(r["url"], ref), r["url"]))
    stats["css_bytes"] = sum(r["size"] for r in css_res)
    stats["css_uncompressed"] = [r["url"] for r in css_res if r["size"] > 20000 and not r["encoding"]]
    for r in broken_css:
        out.append(finding(
            f"ui.css_broken.{stable_id(r['url'])}", "ui",
            f"A stylesheet fails to load ({_component(r['url'])})", "high",
            "Part of the page loses its design: layout, fonts or colours may be wrong for every visitor.",
            "Find what changed (usually an update or a cache plugin combining files), restore the file or roll back.",
            detail=f"{r['url']} → {r['status']}", evidence={"url": r["url"], "status": r["status"]},
            playbook="clear_cache", params={}, effort="15–30 minutes"))
    for b in bad_syntax:
        out.append(finding(
            f"ui.css_syntax.{stable_id(b['url'])}", "ui", f"CSS error in {_component(b['url'])}", "medium",
            "Browsers skip styles after a CSS error, so some parts of the design may not apply.",
            "Fix the stylesheet (usually custom CSS added in the Customizer or a page builder).",
            detail=f"{b['url']}: {b['problem']}", effort="15 minutes", owner="expert"))

    # Scripts, images, fonts and CSS references: status only
    targets = [(x["url"], "js") for x in a["js"]] + [(x["url"], "img") for x in a["img"][:40]] + \
              [(x["url"], "font") for x in a["other"]] + [(u, "css-ref") for u, _ in css_refs[:60]]
    seen, uniq = set(), []
    for u, k in targets:
        if u not in seen:
            seen.add(u)
            uniq.append((u, k))
    # browsers send the page as Referer; some CDNs (e.g. Elementor's) answer 400 without it
    res = await gather_limited([probe(c, u, method="GET", max_bytes=64, headers={"Referer": page.final_url}) for u, _ in uniq], 10)
    broken = [(u, k, r["status"]) for (u, k), r in zip(uniq, res) if r["status"] >= 400 or r["status"] == 0]
    by_kind: dict[str, list] = {}
    for u, k, s in broken:
        by_kind.setdefault(k, []).append({"url": u, "status": s, "component": _component(u)})
    labels = {"js": ("script", "Features that need JavaScript (menus, sliders, forms, cart) may not work.", "high"),
              "img": ("image", "Visitors see empty boxes or broken-image icons.", "medium"),
              "font": ("font", "Text falls back to a default font, so the page looks off-brand.", "low"),
              "css-ref": ("file used by CSS (font or background)", "Backgrounds, icons or fonts are missing.", "low")}
    for k, items in by_kind.items():
        name, why, sev = labels[k]
        out.append(finding(
            f"ui.broken_{k}", "ui", f"{len(items)} {name}{'s' if len(items) > 1 else ''} fail to load", sev, why,
            "Restore the missing files or update the links; clear caches so pages stop pointing to old files.",
            detail="; ".join(f"{i['url'].split('?')[0][-90:]} ({i['status']})" for i in items[:6]),
            evidence=items[:20], playbook="clear_cache", params={}, effort="15–30 minutes"))

    # Mixed content on any crawled page
    if page.final_url.startswith("https"):
        mixed = set()
        for p in pages:
            if not p.soup:
                continue
            for tag, attr in (("img", "src"), ("script", "src"), ("link", "href"), ("iframe", "src"), ("source", "src")):
                for el in p.soup.find_all(tag):
                    v = el.get(attr) or ""
                    if v.startswith("http://") and (tag != "link" or "stylesheet" in " ".join(el.get("rel") or [])):
                        mixed.add(v)
        if mixed:
            own = [m for m in mixed if urlparse(m).netloc.removeprefix("www.") == urlparse(page.final_url).netloc.removeprefix("www.")]
            out.append(finding(
                "ui.mixed_content", "ui", f"{len(mixed)} insecure (http://) files on secure pages", "medium",
                "Browsers block these files, so images or features silently disappear, and the padlock may show a warning.",
                "Rewrite the site's own links to https; external ones need the source changed.",
                detail="; ".join(sorted(mixed)[:6]), evidence=sorted(mixed)[:20],
                playbook="toggle" if own else None, params={"setting": "force_https_content", "value": True},
                effort="10 minutes"))

    stats["broken"] = len(broken) + len(broken_css)
    return out, stats
