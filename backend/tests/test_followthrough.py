"""Following the report fixes the site.

The "bad" test site is checked, then its owner follows every fix instruction in the report (tests/accuracy_sites.py
→ fixed_app, each change quotes the report), and the site is checked again. Every reported issue must be gone,
the grade must go up, and the "what changed" comparison must list each one as resolved.
"""
from __future__ import annotations

import re
import time

import pytest

from isigma import services
from isigma.reports import builder, export, grading
from isigma.scanner.engine import run_scan
from tests.accuracy_sites import bad_app, fixed_app
from tests.test_accuracy import _serve
from tests.test_agent import run

CANNOT_FIX_IN_TEST = {"sec.https"}  # the test servers are plain http


def _check(app, name, platform="php"):
    url, server = _serve(app)
    try:
        res = run(run_scan(url, deep=False, platform=platform))
    finally:
        server.should_exit = True
    res.update(id=f"scan_follow_{name}", status="done", started=time.time())
    return services.enrich(res, None)


@pytest.fixture(scope="module")
def before_after():
    return _check(bad_app(), "before"), _check(fixed_app(), "after")


def test_every_issue_has_a_meaning_and_a_concrete_fix(before_after):
    before, _ = before_after
    html = builder.health_report(before, None, export.branding())
    for f in before["findings"]:
        assert len(f.get("impact") or "") > 20, f["id"]  # what it means for the business
        assert len(f.get("action") or "") > 15, f["id"]  # what to do
        if f["severity"] != "info":
            assert builder.e(f["action"]) in html, f["id"]  # the report prints the fix of every issue


def test_fix_steps_for_a_non_wordpress_site_never_mention_wordpress_plugins(before_after):
    before, _ = before_after
    for f in before["findings"]:
        a = f["action"]
        assert not re.search(r"WordPress|plugin|Connector|the agent", a, re.I), (f["id"], a)


def test_following_the_report_resolves_every_issue(before_after):
    before, after = before_after
    was = {f["id"] for f in before["findings"]}
    left = {f["id"] for f in after["findings"]} - CANNOT_FIX_IN_TEST
    left = {i for i in left if not i.startswith("plat.mismatch")}
    assert not left, f"still reported after following the report: {left}"
    assert len(was - CANNOT_FIX_IN_TEST) >= 18  # the report asked for many changes, all of them worked


def test_grade_goes_up_and_the_comparison_lists_every_fix(before_after):
    before, after = before_after
    from isigma.scanner.findings import score
    assert before["grades"]["grade"]["letter"] == "F"
    # "no HTTPS" is critical and caps the grade at 49 until it is fixed, so the http test server stays at F…
    assert after["score"]["overall"] == 49
    # …but every area that could be fixed is now perfect, and with HTTPS the site would score 100 (A)
    for cat, c in after["score"]["categories"].items():
        if cat != "security":
            assert c["score"] == 100, (cat, c)
        assert c["score"] >= before["score"]["categories"][cat]["score"], cat
    assert after["score"]["categories"]["security"]["score"] > before["score"]["categories"]["security"]["score"]
    no_https = lambda s: score([f for f in s["findings"] if f["id"] not in CANNOT_FIX_IN_TEST])["overall"]
    assert no_https(after) == 100 and no_https(before) < 50
    cmp = grading.compare(after, before)
    resolved = {r["id"] for r in cmp["resolved"]}
    expected = {f["id"] for f in before["findings"] if f["severity"] != "info"} - CANNOT_FIX_IN_TEST
    assert expected <= resolved and not cmp["new"]
    # the new report says so
    after["compare"] = cmp
    assert "sec.https" in {f["id"] for f in after["findings"]}
