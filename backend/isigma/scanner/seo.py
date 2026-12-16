"""SEO basics: indexability, titles and descriptions, headings, canonical, social cards,
structured data, sitemap, robots.txt and broken links across the crawled pages."""
from __future__ import annotations

import re
from urllib.parse import urlparse
from collections import Counter

import httpx

from .findings import finding
from .http import Page, gather_limited, probe, same_site


async def check(c: httpx.AsyncClient, home: Page, pages: list[Page], base: str, all_links: list[str],
                has_seo_plugin: bool) -> tuple[list[dict], dict]:
    out: list[dict] = []
    s = home.soup
    info: dict = {"pages_crawled": len(pages)}
    if not s:
        return out, info

    robots_meta = (s.find("meta", attrs={"name": "robots"}) or {}).get("content", "") if s else ""
    xrobots = home.headers.get("x-robots-tag", "")
    if "noindex" in robots_meta.lower() or "noindex" in xrobots.lower():
        proof = (f'<meta name="robots" content="{robots_meta}">' if "noindex" in robots_meta.lower() else f"X-Robots-Tag: {xrobots}")
        host = (urlparse(home.final_url).hostname or "").lower()
        staging = bool(re.search(r"(^|[.-])(staging|sandbox)|(^|[.-])(stage|dev|test|demo|preview|uat)([.-]|\d)", host))
        if staging:
            out.append(finding("seo.noindex", "seo", "Search engines are told not to index this staging site", "info",
                               "This address looks like a staging or test copy, where hiding from Google is correct. "
                               "Make sure the live site does not copy this setting when it is published.",
                               "Nothing to do here. On the live site, check that “Discourage search engines” is off.",
                               detail=f"{home.final_url} · {proof}", owner="you"))
        else:
            out.append(finding("seo.noindex", "seo", "The home page tells Google not to index it", "critical",
                               "The site will disappear from Google search results.",
                               "Untick “Discourage search engines” in Settings → Reading (often left on after launch).",
                               detail=f"{home.final_url} · {proof}",
                               playbook="toggle", params={"setting": "allow_indexing", "value": True}, effort="1 minute"))
    rb = await probe(c, base + "/robots.txt", max_bytes=6000)
    info["robots_txt"] = rb["status"] == 200
    if rb["status"] == 200 and re.search(r"(?im)^user-agent:\s*\*\s*$[\s\S]*?^disallow:\s*/\s*$", rb["body"]):
        out.append(finding("seo.robots_block", "seo", "robots.txt blocks search engines from the whole site", "critical",
                           "Google cannot crawl any page.", "Remove “Disallow: /” from robots.txt.", effort="5 minutes",
                           owner="expert"))
    sitemap = None
    for path in ("/sitemap_index.xml", "/wp-sitemap.xml", "/sitemap.xml"):
        r = await probe(c, base + path, max_bytes=500)
        if r["status"] == 200 and "<" in r["body"] and ("urlset" in r["body"] or "sitemapindex" in r["body"]):
            sitemap = path
            break
    info["sitemap"] = sitemap
    if not sitemap:
        out.append(finding("seo.sitemap", "seo", "No XML sitemap found", "medium",
                           "A sitemap helps Google find and refresh every page and product.",
                           "Enable the sitemap (built into WordPress or the SEO plugin) and submit it in Search Console.",
                           playbook="toggle", params={"setting": "enable_sitemap", "value": True}, effort="10 minutes"))

    title = (s.title.string or "").strip() if s.title else ""
    desc = (s.find("meta", attrs={"name": "description"}) or {}).get("content", "").strip()
    info.update(title=title, description=desc)
    if not title:
        out.append(finding("seo.title", "seo", "The home page has no title", "high",
                           "The title is the blue link in Google results.", "Write a title of 30–60 characters.",
                           effort="5 minutes", owner="you"))
    elif not 15 <= len(title) <= 65:
        out.append(finding("seo.title_len", "seo", f"The home page title is {len(title)} characters", "low",
                           "Google cuts titles over ~60 characters and short titles waste the space.",
                           "Rewrite it to 30–60 characters with your main service and location.", detail=title,
                           effort="5 minutes", owner="you"))
    missing_desc = [p.final_url for p in pages if p.soup and not (p.soup.find("meta", attrs={"name": "description"}) or {}).get("content")]
    if missing_desc:
        out.append(finding("seo.description", "seo", f"{len(missing_desc)} of {len(pages)} pages have no meta description",
                           "medium" if home.final_url in missing_desc else "low",
                           "Google writes its own snippet, which is often less convincing than yours.",
                           "Add descriptions (the agent can generate them from page excerpts).",
                           evidence=missing_desc[:15], playbook=None if has_seo_plugin else "toggle",
                           params={"setting": "seo_basics", "value": True}, effort="30 minutes"))
    titles = Counter((p.soup.title.string or "").strip() for p in pages if p.soup and p.soup.title)
    dups = [t for t, n in titles.items() if n > 1 and t]
    if dups:
        out.append(finding("seo.dup_titles", "seo", f"{len(dups)} page titles are used on more than one page", "low",
                           "Duplicate titles make pages compete with each other in Google.",
                           "Give each page a unique title.", detail="; ".join(dups[:5]), owner="you"))
    h1s = [p for p in pages if p.soup and len(p.soup.find_all("h1")) != 1]
    if h1s:
        out.append(finding("seo.h1", "seo", f"{len(h1s)} pages have no main heading or more than one", "low",
                           "One clear H1 per page tells Google and screen readers what the page is about.",
                           "Use exactly one H1 per page.", evidence=[p.final_url for p in h1s[:10]], owner="expert"))
    if not s.find("link", rel="canonical"):
        out.append(finding("seo.canonical", "seo", "No canonical link on the home page", "low",
                           "Without it, Google may treat versions of the same page (with ? parameters) as duplicates.",
                           "Add a canonical tag.", playbook=None if has_seo_plugin else "toggle",
                           params={"setting": "seo_basics", "value": True}, effort="5 minutes"))
    if not s.find("meta", property="og:title") and not s.find("meta", attrs={"property": "og:image"}):
        out.append(finding("seo.og", "seo", "No social sharing preview (Open Graph)", "low",
                           "Links shared on Facebook, LinkedIn or WhatsApp show no picture or a random one.",
                           "Add Open Graph title, description and image.", playbook=None if has_seo_plugin else "toggle",
                           params={"setting": "seo_basics", "value": True}, effort="10 minutes"))
    if not s.find("script", type="application/ld+json"):
        out.append(finding("seo.schema", "seo", "No structured data for rich results", "info",
                           "Structured data lets Google show ratings, prices and business details.",
                           "Add Organization / LocalBusiness / Product schema.", owner="expert"))
    if not s.find("meta", attrs={"name": "viewport"}):
        out.append(finding("seo.viewport", "seo", "The page is not set up for phones (no viewport tag)", "high",
                           "Google ranks mobile pages first; without this the page renders zoomed out on phones.",
                           "Add the viewport meta tag in the theme.", effort="5 minutes", owner="expert"))

    # Broken internal links
    internal = [u for u in all_links if same_site(u, base)][:60]
    res = await gather_limited([probe(c, u, max_bytes=256) for u in internal], 10)
    broken = [(u, r["status"]) for u, r in zip(internal, res) if r["status"] >= 400]
    info["links_checked"] = len(internal)
    if broken:
        out.append(finding("seo.broken_links", "seo", f"{len(broken)} broken links to pages on your site",
                           "medium" if len(broken) > 3 else "low",
                           "Visitors land on error pages, and Google lowers trust in sites with dead links.",
                           "Fix or redirect each link (redirects keep any search ranking the old page had).",
                           detail="; ".join(f"{u} ({st})" for u, st in broken[:6]), evidence=broken[:30],
                           effort="30 minutes", owner="expert"))
    return out, info
