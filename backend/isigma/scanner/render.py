"""Real-browser checks with headless Chromium (Playwright): what a visitor actually sees.

Finds broken UI parts that HTML inspection cannot: JavaScript errors, requests that
fail while the page loads, images that render empty, elements that overflow the
screen on phones, tap targets that are too small, unreadable text, layout shift,
largest-contentful-paint timing, and accessibility violations (axe-core).
Screenshots for desktop and phone are saved for the report and for fix receipts.

If Playwright or Chromium is not installed, the scan continues without these checks.
"""
from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import sys
import time
from urllib.parse import urlparse

from ..config import settings

AXE_CDN = "https://cdnjs.cloudflare.com/ajax/libs/axe-core/4.10.2/axe.min.js"

# Runs inside the page. Returns layout problems with a CSS selector for each element.
LAYOUT_JS = r"""
() => {
  // A selector that matches THIS element only (id, Elementor element id, or a path with :nth-of-type),
  // so a design fix can never restyle other elements that happen to share a class.
  const uniq = (s) => { try { return document.querySelectorAll(s).length === 1; } catch (e) { return false; } };
  const base = (el) => {
    if (el.id && /^[A-Za-z][\w-]*$/.test(el.id) && uniq('#' + CSS.escape(el.id))) return '#' + CSS.escape(el.id);
    const ee = [...el.classList].find(c => /^elementor-element-[0-9a-f]{5,10}$/.test(c));
    if (ee && uniq('.' + ee)) return '.' + ee;
    let s = el.tagName.toLowerCase();
    const cls = [...el.classList].filter(c => !/^(wp-|e-con|elementor-element$|is-|has-)/.test(c) && /^[A-Za-z][\w-]*$/.test(c)).slice(0, 2);
    if (cls.length) s += '.' + cls.map(c => CSS.escape(c)).join('.');
    return s;
  };
  const sel = (el) => {
    if (!el || el === document.body) return 'body';
    const parts = []; let cur = el;
    while (cur && cur !== document.body && cur !== document.documentElement && parts.length < 8) {
      const b = base(cur);
      if (b[0] === '#' || b.startsWith('.elementor-element-')) { parts.unshift(b); break; }
      const sib = cur.parentElement ? [...cur.parentElement.children].filter(x => x.tagName === cur.tagName) : [];
      parts.unshift(sib.length > 1 ? b + ':nth-of-type(' + (sib.indexOf(cur) + 1) + ')' : b);
      if (uniq(parts.join(' > '))) break;
      cur = cur.parentElement;
    }
    return parts.join(' > ');
  };
  const eid = (el) => { const w = el && el.closest && el.closest('.elementor-element[data-id]'); return w ? w.dataset.id : null; };
  const wtype = (el) => { const w = el && el.closest && el.closest('.elementor-widget[data-widget_type]'); return w ? w.dataset.widget_type : null; };
  const vw = document.documentElement.clientWidth;
  const out = {overflowPage: document.documentElement.scrollWidth > vw + 2,
               scrollWidth: document.documentElement.scrollWidth, viewport: vw,
               overflow: [], brokenImages: [], smallTargets: [], smallText: 0, smallTextEls: [], hiddenText: [],
               emptyLinks: 0, title: document.title, h1: document.querySelectorAll('h1').length,
               domNodes: document.getElementsByTagName('*').length};
  for (const el of document.body.querySelectorAll('*')) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    const cs = getComputedStyle(el);
    if (cs.position === 'fixed' || cs.visibility === 'hidden') continue;
    if (r.right > vw + 4 && r.left < vw && out.overflow.length < 12 && el.children.length < 40) {
      let anc = el.parentElement, clipped = false;
      while (anc && anc !== document.body) {
        const s = getComputedStyle(anc);
        if (/(hidden|auto|scroll|clip)/.test(s.overflowX)) { clipped = true; break; }
        anc = anc.parentElement;
      }
      if (!clipped) out.overflow.push({selector: sel(el), right: Math.round(r.right), width: Math.round(r.width), el: eid(el)});
    }
  }
  for (const img of document.images) {
    if (img.complete && img.naturalWidth === 0 && (img.currentSrc || img.src) && !img.src.startsWith('data:'))
      out.brokenImages.push({selector: sel(img), src: (img.currentSrc || img.src).slice(0, 200)});
  }
  for (const el of document.querySelectorAll('a[href], button, input:not([type=hidden]), select, textarea')) {
    const r = el.getBoundingClientRect();
    if (r.width && r.height && (r.width < 24 || r.height < 24) && out.smallTargets.length < 15 && r.top < 4000)
      out.smallTargets.push({selector: sel(el), el: eid(el), size: Math.round(r.width) + 'x' + Math.round(r.height),
                             text: (el.innerText || el.value || el.getAttribute('aria-label') || '').trim().slice(0, 40)});
    if (el.tagName === 'A' && !(el.innerText || '').trim() && !el.getAttribute('aria-label') && !el.querySelector('img[alt]:not([alt=""]), svg[aria-label], [aria-label]'))
      out.emptyLinks++;
  }
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n, small = 0;
  while ((n = walker.nextNode()) && small < 500) {
    const t = n.textContent.trim(); if (t.length < 3 || !n.parentElement) continue;
    const cs = getComputedStyle(n.parentElement);
    if (parseFloat(cs.fontSize) < 12 && cs.display !== 'none' && n.parentElement.getBoundingClientRect().height) {
      small++;
      const s2 = sel(n.parentElement);
      if (out.smallTextEls.length < 12 && !out.smallTextEls.some(x => x.selector === s2)) out.smallTextEls.push({selector: s2, el: eid(n.parentElement), size: cs.fontSize});
    }
  }
  out.smallText = small;
  return out;
}
"""

VITALS_JS = r"""
() => new Promise(resolve => {
  let lcp = 0, cls = 0, tbt = 0;
  try {
    new PerformanceObserver(l => { for (const e of l.getEntries()) tbt += Math.max(0, e.duration - 50); })
      .observe({type: 'longtask', buffered: true});
    new PerformanceObserver(l => { for (const e of l.getEntries()) lcp = e.renderTime || e.loadTime || e.startTime; })
      .observe({type: 'largest-contentful-paint', buffered: true});
    new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) cls += e.value; })
      .observe({type: 'layout-shift', buffered: true});
  } catch (e) {}
  setTimeout(() => {
    const nav = performance.getEntriesByType('navigation')[0] || {};
    const res = performance.getEntriesByType('resource');
    const bytes = res.reduce((a, r) => a + (r.transferSize || 0), 0) + (nav.transferSize || 0);
    const byType = {};
    for (const r of res) { const k = r.initiatorType; byType[k] = (byType[k] || 0) + (r.transferSize || 0); }
    const thirdParty = [...new Set(res.map(r => { try { return new URL(r.name).host } catch(e) { return '' } })
      .filter(h => h && h !== location.host))];
    resolve({lcp: Math.round(lcp), tbt: Math.round(tbt), cls: Math.round(cls * 1000) / 1000, ttfb: Math.round(nav.responseStart || 0),
             fcp: Math.round((performance.getEntriesByName('first-contentful-paint')[0] || {}).startTime || 0),
             load: Math.round(nav.loadEventEnd || 0), requests: res.length + 1, bytes, byType, thirdParty,
             heaviest: res.filter(r => r.transferSize > 0).sort((a, b) => b.transferSize - a.transferSize).slice(0, 5)
               .map(r => ({url: r.name.split('?')[0].slice(-120), bytes: r.transferSize, type: r.initiatorType}))});
  }, 1500);
})
"""


def available() -> bool:
    if not settings.enable_browser:
        return False
    return importlib.util.find_spec("playwright") is not None


class _Blocked(Exception):
    pass


async def _one(browser, url: str, mobile: bool, tag: str, run_axe: bool) -> dict:
    ctx_args = {"bypass_csp": True, "ignore_https_errors": True, "user_agent": settings.user_agent}
    if mobile:
        ctx_args.update(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True,
                        has_touch=True)
    else:
        ctx_args.update(viewport={"width": 1366, "height": 900})
    ctx = await browser.new_context(**ctx_args)
    page = await ctx.new_page()
    console, failed, pageerrors = [], [], []
    page.on("console", lambda m: console.append(m.text[:300]) if m.type == "error" else None)
    page.on("pageerror", lambda e: pageerrors.append(str(e)[:300]))
    page.on("requestfailed", lambda r: failed.append({"url": r.url[:250], "error": (r.failure or "")[:80],
                                                       "type": r.resource_type}))
    bad_status = []
    page.on("response", lambda r: bad_status.append({"url": r.url[:250], "status": r.status,
                                                     "type": r.request.resource_type})
            if r.status >= 400 else None)
    res: dict = {"url": url, "mobile": mobile}
    t0 = time.perf_counter()
    try:
        resp = await page.goto(url, wait_until="load", timeout=45000)
        res["status"] = resp.status if resp else 0
        await page.wait_for_timeout(600)
        from .http import challenge_of
        try:
            title = await page.title()
        except Exception:
            title = ""
        blocked = challenge_of(title, page.url)
        if blocked:
            res["blocked"] = blocked
            raise _Blocked()
        try:
            await page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            pass
        res["vitals"] = await page.evaluate(VITALS_JS)
        # scroll through the page so lazy images load, then measure layout
        await page.evaluate("async () => { for (let y = 0; y < document.body.scrollHeight && y < 15000; y += 700) "
                            "{ window.scrollTo(0, y); await new Promise(r => setTimeout(r, 120)); } window.scrollTo(0, 0); }")
        await page.wait_for_timeout(800)
        res["layout"] = await page.evaluate(LAYOUT_JS)
        shot = settings.data_dir / "screenshots" / f"{tag}-{'mobile' if mobile else 'desktop'}.jpg"
        await page.screenshot(path=str(shot), type="jpeg", quality=70, full_page=False)
        res["screenshot"] = f"/media/screenshots/{shot.name}"
        if run_axe:
            try:
                await page.add_script_tag(url=AXE_CDN)
                res["axe"] = await page.evaluate(
                    "async () => { const r = await axe.run(document, {runOnly: ['wcag2a','wcag2aa','best-practice'],"
                    " resultTypes: ['violations']}); return r.violations.map(v => ({id: v.id, impact: v.impact, "
                    "help: v.help, nodes: v.nodes.length, sample: v.nodes.slice(0,3).map(n => n.target.join(' ')), page: location.href, "
                    "html: v.nodes.slice(0,5).map(n => (n.html || '').replace(/\\s+/g, ' ').slice(0, 260)), "
                    "why: (v.nodes[0] && v.nodes[0].failureSummary || '').replace(/\\s+/g, ' ').slice(0, 300), "
                    "targets: v.nodes.slice(0,25).map(n => { let node = null; try { node = document.querySelector(n.target[0]); } catch (e) {} "
                    "const w = node && node.closest('.elementor-element[data-id]'), wt = node && node.closest('.elementor-widget[data-widget_type]'); "
                    "let inl = false; for (let x = node; x && x !== wt && x !== document.body; x = x.parentElement) if (x.style && x.style.color) inl = true; "
                    "return {sel: n.target.join(' '), el: w ? w.dataset.id : null, widget: wt ? wt.dataset.widget_type : null, "
                    "heading: !!(node && node.closest('.elementor-heading-title')), button: !!(node && node.closest('.elementor-button')), inline_color: inl, "
                    "data: (n.any[0] && n.any[0].data && typeof n.any[0].data === 'object') ? n.any[0].data : null}; })})) }")
            except Exception as e:
                res["axe_error"] = str(e)[:120]
    except _Blocked:
        pass
    except Exception as e:
        msg = f"{type(e).__name__}: {e}"
        if "ERR_HTTP2_PROTOCOL_ERROR" in msg or "ERR_CONNECTION_RESET" in msg or "ERR_EMPTY_RESPONSE" in msg:
            res["blocked"] = "the host's bot protection (the connection was refused for automated browsers)"
        else:
            res["error"] = msg[:200]
    res["ms"] = int((time.perf_counter() - t0) * 1000)
    res["console_errors"] = list(dict.fromkeys(console))[:15]
    res["page_errors"] = list(dict.fromkeys(pageerrors))[:10]
    res["failed_requests"] = (failed + [b for b in bad_status if b["type"] != "document"])[:25]
    await ctx.close()
    return res


async def run(url: str, tag: str | None = None, axe: bool = True) -> dict:
    """Render the page on desktop and phone. Returns {"available": False} if browser checks are unavailable.

    Runs in its own thread and event loop: on Windows, the server's loop may not support
    the subprocess Chromium needs, so we always give the browser a Proactor loop there.
    """
    if not available():
        return {"available": False}
    tag = tag or hashlib.md5(f"{url}{time.time()}".encode()).hexdigest()[:10]

    def thread_main() -> dict:
        loop = asyncio.ProactorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()
        try:
            return loop.run_until_complete(_run(url, tag, axe))
        finally:
            loop.close()
    return await asyncio.to_thread(thread_main)


async def _run(url: str, tag: str, axe: bool) -> dict:
    from playwright.async_api import async_playwright
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(args=["--disable-gpu", "--no-sandbox"])
            try:
                desktop, mobile = await asyncio.gather(_one(browser, url, False, tag, axe),
                                                       _one(browser, url, True, tag, False))
            finally:
                await browser.close()
        return {"available": True, "desktop": desktop, "mobile": mobile, "tag": tag, "host": urlparse(url).hostname}
    except Exception as e:
        return {"available": False, "error": f"{type(e).__name__}: {e}"[:300]}


COUNT_JS = """(sels) => sels.map(s => { try { return document.querySelectorAll(s).length; } catch (e) { return -1; } })"""


async def count_matches(urls: list[str], selectors: list[str]) -> dict:
    """How many elements each selector matches on each page: the blast radius of a CSS change.
    Returns {url: [count per selector]} (-1 = invalid selector), or {} when the browser is unavailable."""
    if not available() or not selectors:
        return {}

    async def _go() -> dict:
        from playwright.async_api import async_playwright
        out = {}
        async with async_playwright() as p:
            b = await p.chromium.launch(args=["--disable-gpu", "--no-sandbox"])
            try:
                page = await b.new_page(viewport={"width": 390, "height": 844})
                for u in urls:
                    try:
                        await page.goto(u, wait_until="domcontentloaded", timeout=30000)
                        await page.wait_for_timeout(1200)
                        out[u] = await page.evaluate(COUNT_JS, selectors)
                    except Exception:
                        continue
            finally:
                await b.close()
        return out

    def thread_main() -> dict:
        loop = asyncio.ProactorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()
        try:
            return loop.run_until_complete(_go())
        finally:
            loop.close()
    return await asyncio.to_thread(thread_main)


def fingerprint(r: dict) -> dict:
    """Compact page signature used before and after a fix to detect regressions."""
    if not r.get("available"):
        return {}
    d, m = r["desktop"], r["mobile"]
    return {"status": d.get("status"), "title": (d.get("layout") or {}).get("title"),
            "dom": (d.get("layout") or {}).get("domNodes"), "errors": len(d.get("page_errors", [])),
            "failed": len(d.get("failed_requests", [])), "broken_images": len((d.get("layout") or {}).get("brokenImages", [])),
            "mobile_overflow": (m.get("layout") or {}).get("overflowPage"),
            "lcp": (m.get("vitals") or {}).get("lcp"), "tbt": (m.get("vitals") or {}).get("tbt"), "screenshot_desktop": d.get("screenshot"),
            "screenshot_mobile": m.get("screenshot")}
