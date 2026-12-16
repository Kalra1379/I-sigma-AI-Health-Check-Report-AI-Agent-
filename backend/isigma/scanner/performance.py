"""Speed: server response, page weight, caching, compression, images, render-blocking
files, plus real-browser Core Web Vitals and (optionally) Google PageSpeed Insights."""
from __future__ import annotations

import re

import httpx

from ..config import settings
from .findings import finding
from .http import Page, assets, gather_limited, probe


async def pagespeed(url: str, strategy: str = "mobile") -> dict:
    """Google PageSpeed Insights. Works without a key at low volume; set PAGESPEED_API_KEY for more."""
    from urllib.parse import urlparse
    host = (urlparse(url).hostname or "").lower()
    if host in ("localhost",) or host.startswith(("127.", "10.", "192.168.")) or host.endswith(".local"):
        return {"error": "Google cannot reach a local address"}  # it would only time out
    params = {"url": url, "strategy": strategy, "category": "performance"}
    if settings.psi_key:
        params["key"] = settings.psi_key
    try:
        async with httpx.AsyncClient(timeout=90) as c:
            r = await c.get("https://www.googleapis.com/pagespeedonline/v5/runPagespeed", params=params)
        if r.status_code != 200:
            return {"error": f"PageSpeed API {r.status_code}"}
        d = r.json()
        lh = d["lighthouseResult"]
        audits = lh["audits"]
        field = (d.get("loadingExperience") or {}).get("metrics") or {}
        opps = sorted(
            [{"id": k, "title": a["title"], "savings_ms": int((a.get("details") or {}).get("overallSavingsMs") or 0)}
             for k, a in audits.items() if (a.get("details") or {}).get("type") == "opportunity"
             and ((a.get("details") or {}).get("overallSavingsMs") or 0) > 150],
            key=lambda o: -o["savings_ms"])[:6]
        return {"score": round((lh["categories"]["performance"]["score"] or 0) * 100),
                "lcp_ms": int(audits["largest-contentful-paint"]["numericValue"]),
                "cls": round(audits["cumulative-layout-shift"]["numericValue"], 3),
                "tbt_ms": int(audits["total-blocking-time"]["numericValue"]),
                "field": {k: v.get("percentile") for k, v in field.items()}, "opportunities": opps}
    except Exception as e:
        return {"error": type(e).__name__}


def _fmt_kb(b: int) -> str:
    return f"{b / 1024 / 1024:.1f} MB" if b > 1024 * 1024 else f"{b // 1024} KB"


async def check(c: httpx.AsyncClient, page: Page, rendered: dict, psi: dict | None) -> tuple[list[dict], dict]:
    out: list[dict] = []
    m = {"ttfb_ms": page.ttfb_ms, "html_kb": page.size // 1024, "compression": page.encoding,
         "cache": page.headers.get("x-litespeed-cache") or page.headers.get("cf-cache-status")
         or page.headers.get("x-cache") or ""}

    if page.ttfb_ms > 1800:
        sev = "high" if page.ttfb_ms > 3000 else "medium"
        out.append(finding("perf.ttfb", "performance", f"The server takes {page.ttfb_ms / 1000:.1f} s to start responding",
                           sev, "Nothing appears on screen until the server answers. Google's target is under 0.8 s.",
                           "Turn on page caching, clean the database, and check for slow plugins.",
                           playbook="clear_cache", params={}, effort="1–2 hours"))
    if not page.encoding and page.size > 10000:
        out.append(finding("perf.compression", "performance", "Pages are sent without compression", "medium",
                           "Uncompressed pages take 3–5x longer to download on phones.",
                           "Enable gzip or Brotli compression on the server.", playbook="toggle",
                           params={"setting": "gzip", "value": True}, effort="10 minutes"))

    a = assets(page)
    blocking = [x for x in a["js"] if x["in_head"] and not x["async"] and not x["defer"]]
    if len(blocking) > 3:
        out.append(finding("perf.render_blocking", "performance", f"{len(blocking)} scripts block the page from showing",
                           "medium", "The browser waits for every one of these files before drawing anything.",
                           "Defer scripts the page does not need straight away (tested on a copy, because some themes rely on order).",
                           detail="; ".join(x["url"].split("?")[0][-70:] for x in blocking[:6]),
                           playbook="toggle", params={"setting": "defer_js", "value": True}, effort="30 minutes"))
    css_head = [x for x in a["css"] if x["in_head"] and x["media"] in ("all", "", "screen")]
    if len(css_head) > 12:
        out.append(finding("perf.css_count", "performance", f"{len(css_head)} separate stylesheets load before the page appears",
                           "low", "Each file is another round trip before the page can be shown.",
                           "Combine and minify CSS with the caching plugin, and remove CSS from unused plugins.",
                           effort="30 minutes", owner="expert"))

    # Images: size and format of the first 25
    imgs = a["img"][:25]
    heads = await gather_limited([probe(c, i["url"], method="HEAD", max_bytes=0) for i in imgs], 10)
    heavy, legacy, total = [], 0, 0
    for i, h in zip(imgs, heads):
        size = int(h["headers"].get("content-length") or 0)
        total += size
        ctype = h["headers"].get("content-type", "")
        if size > 300_000:
            heavy.append((i["url"], size))
        if ctype in ("image/jpeg", "image/png") and size > 60_000:
            legacy += 1
    m["image_kb"] = total // 1024
    if heavy:
        out.append(finding("perf.heavy_images", "performance", f"{len(heavy)} images are larger than 300 KB",
                           "high" if len(heavy) > 3 or max(s for _, s in heavy) > 1_000_000 else "medium",
                           "Big photos are the most common reason product and landing pages are slow on phones.",
                           "Compress and resize images and serve WebP/AVIF.",
                           detail="; ".join(f"{u.split('/')[-1][:50]} ({_fmt_kb(s)})" for u, s in heavy[:6]),
                           evidence=[{"url": u, "bytes": s} for u, s in heavy], effort="1–2 hours", owner="expert"))
    if legacy >= 3:
        out.append(finding("perf.image_format", "performance", f"{legacy} photos use old formats (JPEG/PNG)", "low",
                           "Modern formats (WebP, AVIF) are 25–50% smaller with the same quality.",
                           "Convert images to WebP with an image plugin or the host's CDN.", effort="30 minutes",
                           owner="expert"))
    no_lazy = [i for i in a["img"][3:] if i["loading"] != "lazy" and "lazy" not in i["class"]]
    if len(no_lazy) > 5:
        out.append(finding("perf.lazyload", "performance", f"{len(no_lazy)} below-the-fold images load straight away",
                           "low", "Phones download images the visitor may never scroll to.",
                           "Lazy-load images and iframes below the first screen.", playbook="toggle",
                           params={"setting": "lazy_load_media", "value": True}, effort="5 minutes"))
    no_dims = [i for i in a["img"] if not (i["width"] and i["height"])]
    if len(no_dims) > 3:
        out.append(finding("perf.img_dims", "performance", f"{len(no_dims)} images have no width/height", "low",
                           "Content jumps around while the page loads (layout shift), which Google penalises.",
                           "Add width and height to images in the theme.", effort="30 minutes", owner="expert"))

    # Static asset caching
    static = (a["css"] + a["js"])[:12]
    sh = await gather_limited([probe(c, x["url"], method="HEAD", max_bytes=0) for x in static], 8)
    weak = [x["url"] for x, h in zip(static, sh) if h["status"] == 200 and not re.search(
        r"max-age=(\d{5,})|immutable", h["headers"].get("cache-control", "")) and "expires" not in h["headers"]]
    if len(weak) > 3:
        out.append(finding("perf.cache_headers", "performance", f"{len(weak)} files are not cached by browsers", "low",
                           "Returning visitors download the same files again on every page.",
                           "Add long-lived cache headers for CSS, JS, fonts and images.", playbook="toggle",
                           params={"setting": "browser_cache", "value": True}, effort="10 minutes"))

    # Real browser vitals
    if rendered.get("available"):
        mv = (rendered["mobile"].get("vitals") or {})
        dv = (rendered["desktop"].get("vitals") or {})
        m.update({"lcp_mobile_ms": mv.get("lcp"), "tbt_mobile_ms": mv.get("tbt"), "cls": mv.get("cls"), "requests": dv.get("requests"),
                  "page_bytes": dv.get("bytes"), "third_party": dv.get("thirdParty", [])[:15],
                  "fcp_ms": dv.get("fcp"), "fcp_mobile_ms": mv.get("fcp"), "load_ms": dv.get("load")})
        lcp = mv.get("lcp") or 0
        if lcp > 2500:
            out.append(finding("perf.lcp", "performance", f"The main content appears after {lcp / 1000:.1f} s on phones",
                               "high" if lcp > 4000 else "medium",
                               "Google's target for a good experience is 2.5 s. Slow pages lose shoppers before they reach the cart.",
                               "Compress the main image, delay scripts the page does not need straight away, and turn on page caching.",
                               detail=f"Largest Contentful Paint {lcp} ms (lab, phone)", playbook="toggle",
                               params={"setting": "lazy_load_media", "value": True}, effort="2–4 hours"))
        if (mv.get("cls") or 0) > 0.1:
            out.append(finding("perf.cls", "performance", "Content jumps around while the page loads", "medium",
                               "Visitors tap the wrong thing when buttons move. Google's limit is 0.1.",
                               "Reserve space for images, ads and embeds; preload fonts.",
                               detail=f"Cumulative Layout Shift {mv['cls']}", effort="1 hour", owner="expert"))
        if (dv.get("bytes") or 0) > 3_500_000:
            out.append(finding("perf.weight", "performance", f"The home page downloads {_fmt_kb(dv['bytes'])}", "medium",
                               "Heavy pages are slow and expensive on mobile data.",
                               "Compress the heaviest files listed below (images to WebP, under 200 KB each) and remove unused scripts. "
                               "Target: under 2 MB for the whole page.",
                               detail=("Heaviest files: " + "; ".join(f"{h['url'].rsplit('/', 1)[-1] or h['url']} ({_fmt_kb(h['bytes'])}, {h['type']})"
                                                                    for h in dv.get("heaviest") or [])) if dv.get("heaviest") else None,
                               effort="2 hours", owner="expert"))
        if len(dv.get("thirdParty") or []) > 10:
            out.append(finding("perf.third_party", "performance", f"{len(dv['thirdParty'])} outside services load on every page",
                               "low", "Each tracking or widget service adds delay and a privacy risk.",
                               "Remove services you no longer use and delay the rest until after the page shows.",
                               detail=", ".join(dv["thirdParty"][:10]), effort="1 hour", owner="you"))

    if psi and not psi.get("error"):
        m["pagespeed_mobile"] = psi.get("score")
        m["opportunities"] = psi.get("opportunities")
        m["field"] = psi.get("field") or {}  # real-user Chrome data (LCP, INP, CLS) when the site has enough traffic
        m["psi_tbt_ms"] = psi.get("tbt_ms")
        if psi.get("score", 100) < 50:
            out.append(finding("perf.psi", "performance", f"Google PageSpeed mobile score is {psi['score']}/100", "medium",
                               "Google uses page experience in rankings; a low score also means lost visitors.",
                               "Work through the top opportunities: " + ", ".join(o["title"] for o in psi["opportunities"][:3]),
                               evidence=psi["opportunities"], effort="2–4 hours", owner="expert"))
    return out, m
