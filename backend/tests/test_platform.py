"""Platform detection and platform-specific checks (link-only health checks for any kind of website)."""
from __future__ import annotations

from bs4 import BeautifulSoup

from isigma.scanner import platform as P
from isigma.scanner.http import Page


def page(html: str, headers: dict | None = None) -> Page:
    p = Page("https://x.example/", "https://x.example/", 200, headers or {}, html, 10, 5, len(html), None)
    p.soup = BeautifulSoup(html, "html.parser")
    return p


def test_detects_common_platforms():
    cases = [
        ('<link href="/wp-content/themes/a/style.css">', {}, "wordpress"),
        ('<script id="__NEXT_DATA__" type="application/json">{}</script><script src="/_next/static/a.js"></script>', {}, "javascript"),
        ('<div id="root"></div><script type="module" src="/assets/index.js"></script>', {}, "javascript"),
        ('<meta name="csrf-token" content="x"><div id="app"></div>', {"set-cookie": "laravel_session=abc; path=/"}, "php"),
        ("<p>Hello</p>", {"x-powered-by": "PHP/7.4.3", "set-cookie": "PHPSESSID=1"}, "php"),
        ('<script src="https://cdn.shopify.com/s/x.js"></script>', {}, "hosted"),
        ('<meta name="Generator" content="Drupal 10 (https://www.drupal.org)">', {}, "cms"),
        ("<h1>Plain page</h1><p>text</p>", {}, "static"),
    ]
    for html, h, want in cases:
        d = P.detect(page(html, h))
        assert d["platform"] == want, (html, d)


def test_secret_keys_in_code_are_found():
    found = P._secrets_in([("home page", 'var k = "AKIAABCDEFGHIJKLMNOP"; var s="sk_live_' + "a" * 24 + '";')])
    assert {f["label"] for f in found} == {"AWS access key", "Stripe secret key"}
    assert all("…" in f["sample"] for f in found)  # never the full key in the report


def test_hosted_platform_settings_do_not_lower_the_grade():
    fs = [{"id": "sec.headers", "severity": "medium", "priority": "P3", "action": "Add headers.", "fix": {"playbook": "toggle"}},
          {"id": "seo.title", "severity": "low", "priority": "P4", "action": "x"}]
    P.adjust_for_hosted(fs, "Shopify")
    assert fs[0]["severity"] == "info" and fs[0]["fix"] is None and fs[0]["action"].startswith("Managed by Shopify")
    assert fs[1]["severity"] == "low"


def test_javascript_without_server_rendering_is_flagged():
    import asyncio
    checks = []
    out = asyncio.run(P._javascript(None, page('<div id="root"></div><script src="/a.js"></script>'), [], {}, lambda n, ok, d="": checks.append((n, ok))))
    assert any(f["id"] == "plat.js_no_ssr" for f in out)
    assert ("Content is in the HTML (server-side rendered)", False) in checks
