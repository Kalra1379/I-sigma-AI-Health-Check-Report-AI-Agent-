"""Reports must only show real problems: common, harmless patterns are never flagged, and one problem is one issue."""
from bs4 import BeautifulSoup

from isigma.scanner import experience, malware
from isigma.scanner.http import Page

GTM = ('<noscript><iframe src="https://www.googletagmanager.com/ns.html?id=GTM-ABC123" height="0" width="0" '
       'style="display:none;visibility:hidden"></iframe></noscript>')
EVIL = '<iframe src="https://evil-traffic.example/x.php" width="0" height="0" style="display:none"></iframe>'


def page(url: str, body: str) -> Page:
    html = f"<html><body>{body}</body></html>"
    return Page(url=url, final_url=url, status=200, headers={}, html=html, elapsed_ms=1, ttfb_ms=1, size=len(html),
                encoding="utf-8", soup=BeautifulSoup(html, "html.parser"))


def test_google_tag_manager_frame_is_not_malware():
    assert malware.scan_page(page("https://shop.example/", GTM)) == []


def test_a_real_hidden_frame_is_still_found():
    hits = malware.scan_page(page("https://shop.example/", EVIL))
    assert [h["id"] for h in hits] == ["hidden_iframe"]


def test_failed_request_filter():
    host = "www.shop.example"
    assert not experience._real_failure({"url": "https://fonts.googleapis.com/css", "error": "net::ERR_ABORTED"}, host)
    assert not experience._real_failure({"url": "https://tracker.example/t.js", "error": "net::ERR_FAILED"}, host)
    assert experience._real_failure({"url": "https://shop.example/app.js", "error": "net::ERR_FAILED"}, host)
    assert experience._real_failure({"url": "https://cdn.other.example/lib.js", "status": 404}, host)


def test_render_timeout_is_not_reported_as_a_broken_site():
    r = {"available": True, "desktop": {"error": "Error: Page.goto: net::ERR_CONNECTION_TIMED_OUT at https://x.example/"}, "mobile": {}}
    fs = experience.ui_findings(r)
    assert [(f["id"], f["severity"]) for f in fs] == [("ui.render_error", "info")]


def test_untitled_frame_names_the_service():
    v = {"id": "frame-title", "page": "https://x.example/",
         "html": ['<iframe src="https://www.google.com/maps/embed?pb=!1m14!1m8!1m3!1d11877.873335184662!2d-87.62983' + "1" * 300]}
    assert "Google Map: <iframe" in experience._element_text(v)


def test_jquery_version_is_never_read_as_the_wordpress_version():
    from isigma.scanner import wordpress
    jq = ('<script src="/wp-includes/js/jquery/jquery.min.js?ver=3.7.1"></script>'
          '<script src="/wp-includes/js/jquery/ui/core.min.js?ver=1.13.3"></script>')
    assert wordpress.detect(page("https://wp.example/", jq))["core"] is None
    css = '<link href="/wp-includes/css/dist/block-library/style.min.css?ver=6.8.1" rel="stylesheet">'
    assert wordpress.detect(page("https://wp.example/", jq + css))["core"] == "6.8.1"


def test_old_saved_checks_are_corrected():
    from isigma import services
    from isigma.scanner.findings import finding, score
    fs = [finding("mal.ext.hidden_iframe.abc", "malware", "Invisible iframe loading another site", "high", "x" * 30, "y" * 20,
                  evidence={"snippet": GTM}),
          finding("upd.core", "updates", "WordPress 3.7.1 is behind 7.2", "medium", "x" * 30, "y" * 20),
          finding("seo.noindex", "seo", "The home page tells Google not to index it", "critical", "x" * 30, "y" * 20),
          finding("seo.description", "seo", "1 of 3 pages have no meta description", "low", "x" * 30, "y" * 20)]
    s = {"url": "https://dizi.stagingnexus.com/", "status": "done", "findings": fs, "score": score(fs), "wp": {"source": "outside"}}
    services.enrich(s, None)
    assert [f["id"] for f in s["findings"]] == ["seo.description"] and s["score"]["overall"] > 49
