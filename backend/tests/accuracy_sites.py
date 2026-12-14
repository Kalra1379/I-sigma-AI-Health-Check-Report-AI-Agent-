"""Two small websites with KNOWN problems, used to verify that health checks and reports are accurate.

  bad   every problem below is planted on purpose; each must be reported
  good  the same kind of site done right; none of those problems may be reported (no false alarms)
"""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
import base64

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=")  # a real 1x1 image

# finding id prefix -> what was planted on the "bad" site
PLANTED = {
    "seo.title": "no <title>",
    "seo.description": "no meta description",
    "seo.h1": "no <h1>",
    "seo.broken_links": "a link to a page that answers 404",
    "seo.robots_block": "robots.txt blocks everything",
    "ui.css_broken": "a stylesheet that answers 404",
    "ui.broken_js": "a script that answers 404",
    "a11y.image-alt": "an image without alt text",
    "sec.exposed": "a public .env file with a database password",
    "sec.version_leak": "Server and X-Powered-By headers with versions",
    "sec.headers": "no browser security headers",
    "plat.secrets": "an AWS access key in an inline script",
    "plat.soft404": "missing pages answer 200",
    "plat.php_eol": "X-Powered-By: PHP/7.4.3 (end of life)",
}

GOOD_HEADERS = {
    "Strict-Transport-Security": "max-age=31536000", "X-Content-Type-Options": "nosniff", "X-Frame-Options": "SAMEORIGIN",
    "Referrer-Policy": "strict-origin-when-cross-origin", "Permissions-Policy": "camera=(), microphone=()",
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:",
}


def bad_app() -> FastAPI:
    app = FastAPI()
    leak = {"Server": "Apache/2.4.1 (Unix)", "X-Powered-By": "PHP/7.4.3", "Set-Cookie": "PHPSESSID=abc123; path=/"}

    @app.get("/", response_class=HTMLResponse)
    def home():
        return HTMLResponse("""<!doctype html><html><head><meta name="viewport" content="width=device-width">
          <link rel="stylesheet" href="/assets/missing.css"></head><body>
          <p>Welcome to the shop. We sell handmade goods, delivered across the country with care and fast shipping.</p>
          <img src="/assets/photo.png"><a href="/about">About</a> <a href="/gone">Old offer</a> <a href="/contact.php">Contact</a>
          <script>var cfg = {aws: "AKIAABCDEFGHIJKLMNOP"};</script><script src="/assets/missing.js"></script></body></html>""", headers=leak)

    @app.get("/about", response_class=HTMLResponse)
    def about():
        return HTMLResponse("<html><body><p>About us.</p></body></html>", headers=leak)

    @app.get("/assets/photo.png")
    def photo():
        return Response(PNG, media_type="image/png")

    @app.get("/.env")
    def env():
        return PlainTextResponse("APP_KEY=base64:abc\nDB_PASSWORD=secret123\n")

    @app.get("/robots.txt")
    def robots():
        return PlainTextResponse("User-agent: *\nDisallow: /\n")

    @app.get("/gone")
    def gone():
        return Response(status_code=404)

    @app.get("/assets/missing.css")
    def mcss():
        return Response(status_code=404)

    @app.get("/assets/missing.js")
    def mjs():
        return Response(status_code=404)

    @app.get("/{path:path}", response_class=HTMLResponse)
    def anything(path: str):  # soft 404: every unknown address answers 200
        return HTMLResponse("<html><body><p>Welcome!</p></body></html>", headers=leak)
    return app


def fixed_app() -> FastAPI:
    """The "bad" site after its owner followed every fix instruction in its health report, one by one
    (except HTTPS, which a plain-http test server cannot have). Each change below quotes the report."""
    app = FastAPI()
    # "Add the missing headers" + "Start with a report-only policy…" (CSP) + "Hide version numbers from … response headers"
    # + "Move the site to PHP 8.3 or newer" (no X-Powered-By: PHP/7.4 any more)
    headers = {**GOOD_HEADERS, "Set-Cookie": "PHPSESSID=abc123; path=/; secure; httponly; samesite=lax"}

    @app.middleware("http")
    async def add_headers(request: Request, call_next):
        r = await call_next(request)
        for k, v in headers.items():
            r.headers[k] = v
        return r

    def page(request: Request, title: str, desc: str, path: str, body: str) -> HTMLResponse:
        base = str(request.base_url).rstrip("/")
        # "Write a title", "Add descriptions", "Use exactly one H1", "Add a canonical tag", "Add Open Graph…",
        # "Declare the page language", "Add Organization … schema"
        return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
          <title>{title} · Handmade Goods Shop</title><meta name="description" content="{desc}">
          <link rel="canonical" href="{base}{path}"><meta property="og:title" content="{title}"><meta property="og:description" content="{desc}">
          <meta property="og:image" content="{base}/assets/photo.png"><link rel="stylesheet" href="/assets/site.css">
          <script type="application/ld+json">{{"@context":"https://schema.org","@type":"Organization","name":"Handmade Goods Shop"}}</script></head>
          <body><main><h1>{title}</h1>{body}</main><script src="/assets/site.js" defer></script></body></html>""")

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        # broken link: "Fix or redirect each link" → the old offer link now points at a live page;
        # image: "Generate text descriptions for images"; AWS key: "keep it on the server only" (removed from the page)
        return page(request, "Handmade goods, delivered", "Handmade goods from local makers, delivered across the country with care and fast shipping.", "/",
                    """<p>Welcome to the shop. We sell handmade goods, delivered across the country with care and fast shipping.</p>
          <img src="/assets/photo.png" alt="A handmade ceramic mug on a wooden table" width="64" height="64"><a href="/about">About</a>
          <a href="/offers">Current offers</a> <a href="/contact.php">Contact</a>""")

    @app.get("/about", response_class=HTMLResponse)
    def about(request: Request):
        return page(request, "About us", "Who we are: a small team of makers selling handmade goods since 2012.", "/about", "<p>About us.</p>")

    @app.get("/offers", response_class=HTMLResponse)
    def offers(request: Request):
        return page(request, "Current offers", "This month's offers on handmade mugs, bowls and textiles from local makers.", "/offers", "<p>Offers.</p>")

    @app.get("/contact.php", response_class=HTMLResponse)
    def contact(request: Request):
        return page(request, "Contact us", "Write to us or call: we answer every message about orders and custom pieces within a day.", "/contact.php", "<p>Contact.</p>")

    @app.get("/gone")
    def gone():  # "redirects keep any search ranking the old page had"
        return Response(status_code=301, headers={"Location": "/offers"})

    @app.get("/assets/photo.png")
    def photo():
        return Response(PNG, media_type="image/png", headers={"Cache-Control": "max-age=31536000"})

    @app.get("/assets/site.css")  # "restore the file"
    def css():
        return Response("body{font-family:sans-serif}", media_type="text/css", headers={"Cache-Control": "max-age=31536000"})

    @app.get("/assets/site.js")  # "Restore the missing files or update the links"
    def js():
        return Response("document.documentElement.dataset.ok='1';", media_type="application/javascript", headers={"Cache-Control": "max-age=31536000"})

    @app.get("/robots.txt")  # "Remove 'Disallow: /' from robots.txt"
    def robots(request: Request):
        return PlainTextResponse(f"User-agent: *\nAllow: /\nSitemap: {str(request.base_url).rstrip('/')}/sitemap.xml\n")

    @app.get("/sitemap.xml")  # "Publish an XML sitemap at /sitemap.xml"
    def sitemap(request: Request):
        b = str(request.base_url).rstrip("/")
        urls = "".join(f"<url><loc>{b}{p}</loc></url>" for p in ("/", "/about", "/offers", "/contact.php"))
        return Response(f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>', media_type="application/xml")

    # ".env": "Delete the file from the server" and "Return HTTP status 404 for unknown addresses" (soft 404 fixed)
    @app.exception_handler(404)
    async def nf(request, exc):
        return HTMLResponse('<html lang="en"><body><h1>Page not found</h1></body></html>', status_code=404)
    return app


def good_app() -> FastAPI:
    app = FastAPI()

    @app.middleware("http")
    async def headers(request: Request, call_next):
        r = await call_next(request)
        for k, v in GOOD_HEADERS.items():
            r.headers[k] = v
        return r

    page = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
      <title>{title} · Juniper & Oak Pantry</title><meta name="description" content="{desc}">
      <link rel="canonical" href="{url}"><meta property="og:title" content="{title}"><meta property="og:description" content="{desc}">
      <meta property="og:image" content="/assets/photo.png"><link rel="stylesheet" href="/assets/site.css">
      <script type="application/ld+json">{{"@context":"https://schema.org","@type":"Organization","name":"Juniper & Oak Pantry"}}</script></head>
      <body><header><nav><a href="/">Home</a> <a href="/about">About us</a></nav></header><main><h1>{title}</h1>
      <p>Handmade pantry goods from small farms, delivered across the country with care. Order before noon for same-day shipping.</p>
      <img src="/assets/photo.png" alt="Jars of homemade jam on a wooden shelf" width="64" height="64"></main>
      <footer><p>© Juniper & Oak Pantry</p></footer></body></html>"""

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        base = str(request.base_url).rstrip("/")
        return page.format(title="Handmade pantry goods", desc="Small-batch jams, honey and spices from local farms, shipped fresh to your door.", url=base + "/")

    @app.get("/about", response_class=HTMLResponse)
    def about(request: Request):
        base = str(request.base_url).rstrip("/")
        return page.format(title="About our pantry", desc="Who we are: a family business making pantry goods by hand since 2009.", url=base + "/about")

    @app.get("/assets/site.css")
    def css():
        return Response("body{font-family:sans-serif;color:#111}", media_type="text/css", headers={"Cache-Control": "max-age=31536000"})

    @app.get("/assets/photo.png")
    def photo():
        return Response(PNG, media_type="image/png", headers={"Cache-Control": "max-age=31536000"})

    @app.get("/robots.txt")
    def robots(request: Request):
        return PlainTextResponse(f"User-agent: *\nAllow: /\nSitemap: {str(request.base_url).rstrip('/')}/sitemap.xml\n")

    @app.get("/sitemap.xml")
    def sitemap(request: Request):
        b = str(request.base_url).rstrip("/")
        return Response(f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{b}/</loc></url>'
                        f"<url><loc>{b}/about</loc></url></urlset>", media_type="application/xml")

    @app.exception_handler(404)
    async def nf(request, exc):
        return HTMLResponse("<html><body><h1>Page not found</h1></body></html>", status_code=404)
    return app
