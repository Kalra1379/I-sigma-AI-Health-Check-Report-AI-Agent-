"""Report tests: grades, checklist, Core Web Vitals, comparison, HTML/CSV documents, monthly report."""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("ISIGMA_DATA_DIR", tempfile.mkdtemp(prefix="isigma-test-"))

from isigma import db  # noqa: E402
from isigma.reports import builder, export, grading, monthly  # noqa: E402
from isigma.scanner import findings as F  # noqa: E402


def make_scan(ids_sev, lcp=3200, cls=0.02, tbt=150, sid=None, t=None):
    fs = [F.finding(i, cat, f"Issue {i}", sev, "impact", "action", playbook="toggle" if cat == "security" else None,
                    effort="5 minutes") for i, cat, sev in ids_sev]
    return {"id": db.new_id("scan_"), "site_id": sid, "status": "done", "url": "https://example.com/",
            "started": t or time.time(), "findings": fs, "score": F.score(fs),
            "metrics": {"lcp_mobile_ms": lcp, "cls": cls, "tbt_mobile_ms": tbt, "ttfb_ms": 400},
            "wp": {"is_wp": True, "source": "outside", "core": {"version": "6.9"}, "plugins": [{"slug": "x", "version": "1"}], "themes": []},
            "sources": {"connector": False}, "pages": ["https://example.com/"], "duration": 10,
            "narrative": {"headline": "Test", "summary": "Summary"}}


def test_grade_scale():
    assert [grading.grade(s)["letter"] for s in (95, 85, 75, 65, 10)] == ["A", "B", "C", "D", "F"]


def test_checklist_marks_failures_and_connector_unknowns():
    s = make_scan([("seo.sitemap", "seo", "medium"), ("sec.headers", "security", "medium")])
    cl = grading.checklist(s)
    seo = {i["label"]: i["status"] for i in cl["seo"]["items"]}
    assert seo["XML sitemap available"] == "fail"
    assert seo["Canonical URL set"] == "pass"
    upd = {i["label"]: i["status"] for i in cl["updates"]["items"]}
    assert upd["No unused (inactive) plugins installed"] == "unknown"  # needs the Connector


def test_core_web_vitals_rating():
    cwv = grading.core_web_vitals(make_scan([], lcp=3200, cls=0.02, tbt=150))
    rates = {m["key"]: m["rating"] for m in cwv["metrics"]}
    assert rates["lcp"] == "needs improvement" and rates["cls"] == "good" and rates["tbt"] == "good"
    assert cwv["passed"] is False


def test_compare_resolved_and_new():
    old = make_scan([("a", "seo", "low"), ("b", "ui", "high")])
    new = make_scan([("b", "ui", "high"), ("c", "email", "medium")])
    c = grading.compare(new, old)
    assert [r["id"] for r in c["resolved"]] == ["a"] and [r["id"] for r in c["new"]] == ["c"]


def test_health_report_html_and_csv():
    s = make_scan([("ui.mobile_overflow", "ui", "high"), ("upd.plugin.x", "updates", "low")])
    html = builder.health_report(s, None, export.branding())
    assert "Grades by area" in html and "Core Web Vitals" in html and "Parameter checklist" in html
    assert "UI &amp; broken parts" in html and "Updates &amp; plugins" in html
    csv = builder.issues_csv(s)
    assert "Priority" in csv.splitlines()[0] and "ui.mobile_overflow" in csv


def test_reports_carry_the_isigma_logo_and_summary():
    b = export.branding()
    assert b["company"] == "iSigma" and b["logo_url"].startswith("data:image/jpeg;base64,")
    html = builder.health_report(make_scan([("a", "seo", "high"), ("b", "ui", "critical")]), None, b)
    assert b["logo_url"][:60] in html and "Executive summary" in html and "Who fixes what" in html
    assert not hasattr(export, "save_branding")  # white-label settings were removed


def test_monthly_report():
    site = db.put("sites", {"id": db.new_id("site_"), "url": "https://example.com", "name": "Example", "connector": {}})
    month = monthly.current_month()
    start, _ = monthly.month_bounds(month)
    db.put("scans", make_scan([("a", "seo", "high"), ("b", "ui", "high")], sid=site["id"], t=start + 60))
    db.put("scans", make_scan([("b", "ui", "high")], sid=site["id"], t=start + 120))
    db.put("fixes", {"id": db.new_id("fx_"), "site_id": site["id"], "status": "verified", "playbook": "update_plugin",
                     "change": "Update plugin x 1 → 2", "receipt_no": "FR-1"})
    rep = monthly.generate(site, month)
    assert rep["fixes"]["verified"] == 1 and rep["end"]["score"] > rep["start"]["score"]
    html = builder.monthly_report(rep, site, export.branding())
    assert "What we did this month" in html and "Update plugin x" in html


def test_report_versions_and_versioned_pdf_name():
    from isigma import db
    from isigma.reports import builder, export
    from isigma.scanner.findings import score
    site = db.put("sites", {"id": db.new_id("site_"), "url": "https://versions-test.example", "name": "Versions", "connector": {}})
    scans = []
    for i, t in enumerate((1_800_000_000, 1_800_086_400, 1_800_172_800)):
        scans.append(db.put("scans", {"id": db.new_id("scan_"), "site_id": site["id"], "url": "https://versions-test.example/", "status": "done",
                                       "reachable": True, "started": t, "score": score([]), "findings": [],
                                       "platform": {"used": "php", "label": "PHP site", "name": "Laravel", "mode": "link", "checks": []}}))
    m = builder.report_meta(scans[1], site)
    assert m["label"] == "v2" and m["report_id"].endswith("-V2") and m["previous"]["version"] == 1 and len(m["history"]) == 2
    html = builder.health_report(scans[2], site, export.branding())
    assert "Health report v3" in html and "Report history" in html and "Laravel checks" in html
    assert "Agent can fix once WordPress is connected" not in html  # not a WordPress site: a developer fixes it
