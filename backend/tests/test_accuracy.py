"""Accuracy of the health check and of the report built from it.

1. Every problem planted on a test site is found (no misses).
2. None of those problems is reported on a clean test site (no false alarms).
3. The report says exactly what the scan found: same score, grade, issue count, areas and checklist,
   and checks that could not run are "not checked", never "passed".
"""
from __future__ import annotations

import re
import socket
import threading
import time

import pytest
import uvicorn

from isigma.reports import builder, export, grading
from isigma.scanner.engine import run_scan
from isigma.scanner.findings import score
from isigma import services
from tests.accuracy_sites import PLANTED, bad_app, good_app
from tests.test_agent import run


def _serve(app):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(50):
        if server.started:
            break
        time.sleep(0.1)
    return f"http://127.0.0.1:{port}", server


@pytest.fixture(scope="module")
def scans():
    out = {}
    for name, app in (("bad", bad_app()), ("good", good_app())):
        url, server = _serve(app)
        res = run(run_scan(url, deep=False, platform="php" if name == "bad" else "static"))
        res.update(id=f"scan_acc_{name}", status="done", started=time.time())
        out[name] = services.enrich(res, None)
        server.should_exit = True
    return out


def ids(scan):
    return [f["id"] for f in scan["findings"] if f["severity"] != "info"]


def test_every_planted_problem_is_found(scans):
    found = ids(scans["bad"])
    missing = {k: v for k, v in PLANTED.items() if not any(i.startswith(k) for i in found)}
    assert not missing, f"planted but not reported: {missing}"


def test_no_false_alarms_on_the_clean_site(scans):
    found = ids(scans["good"])
    # the test servers run on plain http, so "no HTTPS" is the one true problem of the clean site
    assert found == ["sec.https"], f"reported on the clean site: {found}"


def test_grades_follow_the_rules(scans):
    bad, good = scans["bad"], scans["good"]
    # a critical problem (public .env, published secret key) caps the grade at F
    assert any(f["severity"] == "critical" for f in bad["findings"])
    assert bad["score"]["overall"] <= 49 and bad["grades"]["grade"]["letter"] == "F"
    for c in ("seo", "ui", "accessibility"):
        assert good["score"]["categories"][c]["score"] > bad["score"]["categories"][c]["score"], c
    assert good["score"]["categories"]["seo"]["score"] == 100 and good["score"]["categories"]["ui"]["score"] == 100
    for s in (bad, good):
        assert s["score"] == score(s["findings"])  # the stored score is exactly what the findings give
        assert s["score"]["label"] == s["grades"]["grade"]["label"]  # one wording for the grade everywhere
        for c, v in s["score"]["categories"].items():
            assert s["grades"]["categories"][c]["grade"]["letter"] == grading.grade(v["score"])["letter"]


def test_checklist_reflects_every_issue_and_never_passes_unchecked_items(scans):
    for s in scans.values():
        cl = s["grades"]["checklist"]
        for cat, c in cl.items():
            n_issues = sum(1 for f in s["findings"] if f["category"] == cat and f["severity"] != "info")
            failed = sum(1 for i in c["items"] if i["status"] == "fail")
            assert (n_issues == 0) == (failed == 0), (cat, n_issues, failed)
        # no browser ran (deep=False): browser-based parameters must not be marked as passed
        lcp = next(i for i in cl["performance"]["items"] if i["label"].startswith("Main content visible"))
        assert lcp["status"] == "unknown" and lcp.get("why")
        contrast = next(i for i in cl["accessibility"]["items"] if i["label"].startswith("Text has enough colour contrast"))
        assert contrast["status"] == "unknown"
        vuln = next(i for i in cl["security"]["items"] if i["label"].startswith("No known-vulnerable"))
        assert vuln["status"] in ("unknown", "fail")


def test_report_says_exactly_what_the_scan_found(scans):
    for s in scans.values():
        html = builder.health_report(s, None, export.branding())
        text = re.sub(r"<[^>]+>", " ", html)
        real = [f for f in s["findings"] if f["severity"] != "info" and not f.get("resolution")]
        g = s["grades"]
        assert f'{s["score"]["overall"]}</b><span class="mut">/100' in html
        assert g["grade"]["label"] in text
        assert re.search(r"Issues\s*</span>\s*<b>" + str(len(real)) + "</b>", html)
        for f in real:  # every issue is in the report
            assert builder.e(f["title"]) in html, f["title"]
        for cat, c in g["checklist"].items():
            if c["total"]:
                assert f'<b>{c["passed"]}/{c["total"]}</b>' in html
        assert "Health report v1" in html and "Report history" in html
        # the dashboard and the PDF read the same numbers
        assert s["narrative"]["headline"] in text or builder.e(s["narrative"]["headline"]) in html


def test_resolving_an_issue_updates_score_counts_checklist_and_summary_together(scans):
    import copy
    s = copy.deepcopy(scans["bad"])
    target = next(f for f in s["findings"] if f["id"].startswith("seo.h1"))
    target["resolution"] = {"status": "accepted", "label": "Accepted risk", "time": time.time()}
    # what enrich does with stored resolutions
    s["score"] = score([f for f in s["findings"] if not f.get("resolution")])
    s["grades"] = grading.summary(s)
    html = builder.health_report(s, None, export.branding())
    real = [f for f in s["findings"] if f["severity"] != "info" and not f.get("resolution")]
    assert re.search(r"Issues\s*</span>\s*<b>" + str(len(real)) + "</b>", html)
    assert "Resolved by the owner" in html
    h1 = next(i for i in s["grades"]["checklist"]["seo"]["items"] if i["label"].startswith("One main heading"))
    assert h1["status"] == "pass"


def test_real_browser_finds_no_false_alarms_on_the_clean_site(monkeypatch):
    """Same clean site with the real-browser and accessibility (axe) checks: still only the plain-http problem."""
    from isigma.config import settings
    from isigma.scanner import render
    monkeypatch.setattr(settings, "enable_browser", True)
    if not render.available():
        pytest.skip("browser checks unavailable")
    url, server = _serve(good_app())
    try:
        res = run(run_scan(url, deep=True, platform="static"))
    finally:
        server.should_exit = True
    if not res["checks_ran"]["browser"]:
        pytest.skip("the browser could not start here")
    assert ids(res) == ["sec.https"], ids(res)


def test_cookie_check_reads_every_cookie_and_never_shows_values():
    from isigma.scanner import security
    from isigma.scanner.http import Page

    class C:  # security.check probes other URLs too: answer them all with 404
        headers = {"user-agent": ""}
    page = Page("https://x.example/", "https://x.example/", 200, {"set-cookie": "b=2"}, "<html></html>", 1, 1, 10, None)
    page.cookies = ["XSRF-TOKEN=secretvalue; expires=Thu, 10 Dec 2026 18:11:42 GMT; path=/; secure; samesite=lax",
                    "session=abc; path=/; secure; httponly", "tracker=zzz; path=/"]

    async def go():
        import httpx
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(404))) as c:
            return await security.check(c, page, "https://x.example", False)
    out, _ = run(go())
    ck = [f for f in out if f["id"] == "sec.cookie"]
    assert len(ck) == 1 and ck[0]["detail"] == "Cookies: tracker"  # the dated, secure cookie is not flagged
    assert "secretvalue" not in str(ck) and "zzz" not in str(ck)
