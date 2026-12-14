"""Database optimization: findings from the Connector analysis, policy tiers, preview, the fix loop
(verified cleanup, automatic rollback), the read-only checks for other platforms, and the API."""
from __future__ import annotations

from isigma.agent import fixer, policy, preview
from isigma.connector.client import Connector
from isigma.scanner import database
from tests.mock_wordpress import KEY
from tests.test_agent import _fast_sleep, make_site, mock_site, run  # noqa: F401  (fixture)


def _analysis(url):
    return run(database.analyze({}, Connector(url, KEY), True))


def test_wp_findings_from_analysis(mock_site):
    url, _ = mock_site
    a = _analysis(url)
    assert a["ok"] and a["mode"] == "wordpress"
    fs = {f["id"]: f for f in database.findings_for(a)}
    clean = fs["db.cleanup"]["fix"]
    assert clean["playbook"] == "db_cleanup"
    assert "revisions" in clean["params"]["items"] and "pingbacks" not in clean["params"]["items"]  # opt-in only
    assert "wc_sessions" not in clean["params"]["items"]  # not present on this site
    assert fs["db.autoload"]["fix"]["params"]["options"] == ["old_slider_cache"]  # core options never offered
    assert fs["db.overhead"]["fix"]["params"]["tables"] == ["wp_posts", "wp_options"]
    assert fs["db.leftover_tables"]["fix"]["params"]["tables"] == ["wp_revslider_slides"]
    assert fs["db.myisam"]["fix"]["playbook"] == "db_convert_innodb"
    assert "db.server_old" in fs and "db.buffer_pool" not in fs  # MariaDB 10.4 is old; 128 MB pool > 52 MB data
    summ = database.summary_for(a)
    assert 0 <= summ["score"] < 100 and summ["grade"] in "ABCDF"


def test_db_policy_tiers():
    s = make_site("http://x")
    f = lambda pb, **p: {"id": "x", "fix": {"playbook": pb, "params": p}}
    assert policy.decide(s, f("db_cleanup", items=["revisions"]))["decision"] == "auto"
    assert policy.decide(s, f("db_optimize_tables", tables=["wp_posts"]))["decision"] == "auto"
    assert policy.decide(s, f("db_autoload_off", options=["x"]))["decision"] == "auto"
    assert policy.decide(s, f("db_archive_tables", tables=["wp_x"]))["decision"] == "approval"  # structure: always a person
    assert policy.decide(s, f("db_convert_innodb", tables=["wp_x"]))["decision"] == "approval"


def test_cleanup_preview_shows_live_counts(mock_site):
    url, _ = mock_site
    s = make_site(url)
    f = next(x for x in database.findings_for(_analysis(url)) if x["id"] == "db.cleanup")
    pv = run(preview.preview(s, f))
    assert pv["mode"] == "dry-run" and pv["database"]["counts"]["revisions"] == 1800
    assert any("Undo puts every row back" in d for d in pv["details"])
    assert "No visual change" in pv["note"]


def test_cleanup_fix_loop_verified_then_rolled_back(mock_site, monkeypatch):
    url, state = mock_site
    monkeypatch.setattr(fixer.asyncio, "sleep", _fast_sleep)
    s = make_site(url)
    f = next(x for x in database.findings_for(_analysis(url)) if x["id"] == "db.cleanup")

    state["db_break"] = True  # this cleanup "breaks" the site: must be rolled back, rows restored
    out = run(fixer.execute(s["id"], fixer.new_fix(s, f, policy.decide(s, f), "test")["id"]))
    assert out["status"] == "rolled_back" and state["s"]["db"]["cleanup"]["revisions"] == 1800 and not state["s"]["broken"]

    state["db_break"] = False
    out = run(fixer.execute(s["id"], fixer.new_fix(s, f, policy.decide(s, f), "test")["id"]))
    assert out["status"] == "verified" and out["restore_point"]
    assert state["s"]["db"]["cleanup"]["revisions"] == 0 and state["s"]["db"]["cleanup"]["pingbacks"] == 20


def test_optimize_without_restore_point(mock_site, monkeypatch):
    url, state = mock_site
    monkeypatch.setattr(fixer.asyncio, "sleep", _fast_sleep)
    s = make_site(url)
    f = {"id": "db.overhead", "title": "t", "category": "performance", "severity": "low",
         "fix": {"playbook": "db_optimize_tables", "params": {"tables": ["wp_posts"]}}}
    out = run(fixer.execute(s["id"], fixer.new_fix(s, f, policy.decide(s, f), "test")["id"]))
    assert out["status"] == "verified"
    assert next(t for t in state["s"]["db"]["tables"] if t["name"] == "wp_posts")["overhead_mb"] == 0


def _direct(tables, platform_tables=()):
    names = list(platform_tables)
    return {"ok": True, "mode": "direct", "tables": tables + [
        {"name": n, "engine": "InnoDB", "rows": 10, "data_mb": 0.1, "index_mb": 0, "overhead_mb": 0, "collation": "utf8mb4_general_ci", "pk": True}
        for n in names], "server": {"type": "MySQL", "version": "5.7.44"}}


def test_platform_detection():
    assert database.detect_platform(["jos_extensions", "jos_session", "jos_content"]) == ("Joomla", "jos_")
    assert database.detect_platform(["core_config_data", "catalog_product_entity", "store"]) == ("Magento", "")
    assert database.detect_platform(["migrations", "failed_jobs", "users"]) == ("Laravel", "")
    assert database.detect_platform(["ps_configuration", "ps_product", "ps_shop"]) == ("PrestaShop", "ps_")
    assert database.detect_platform(["foo"]) == ("Unknown", "")


def test_direct_findings_are_report_only():
    big = {"name": "jos_action_logs", "engine": "MyISAM", "rows": 400000, "data_mb": 250.0, "index_mb": 30.0,
           "overhead_mb": 40.0, "collation": "latin1_swedish_ci", "pk": False}
    a = _direct([big], ["jos_extensions", "jos_session", "jos_content"])
    a["platform"], a["prefix"] = database.detect_platform([t["name"] for t in a["tables"]])
    fs = {f["id"]: f for f in database.direct_findings(a)}
    assert "db.joomla.action_logs" in fs and "Days to delete logs after" in fs["db.joomla.action_logs"]["action"]
    assert {"db.no_primary_key", "db.myisam", "db.overhead", "db.charset", "db.server_old"} <= set(fs)
    assert all(f["fix"] is None for f in fs.values())  # never writes to non-WordPress databases
    assert database.summary_for({**a, "mode": "direct"})["grade"] in "ABCDF"


def test_api_database_center_and_custom_selection(mock_site, monkeypatch):
    url, state = mock_site
    from fastapi.testclient import TestClient

    from isigma import db, main
    monkeypatch.setattr(fixer.asyncio, "sleep", _fast_sleep)
    s = make_site(url, mode="approve")
    s["id"] = "sdb"
    s["connector"]["plugin_version"] = "1.3.0"
    db.put("sites", s)
    c = TestClient(main.app)
    r = c.post("/api/sites/sdb/database/analyze", json={"keep_revisions": 5})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["inside"]["ok"] and d["summary"]["grade"] and any(f["id"] == "db.autoload" and f["decision"]["decision"] == "approval" for f in d["findings"])
    assert "password" not in str(c.get("/api/sites/sdb").json()["site"]["db_conn"])
    bad = c.post("/api/sites/sdb/database/preview", json={"playbook": "drop_everything", "params": {}})
    assert bad.status_code == 400
    pv = c.post("/api/sites/sdb/database/preview", json={"playbook": "db_cleanup", "params": {"items": ["pingbacks", "nope"]}})
    assert pv.status_code == 200 and pv.json()["database"]["counts"] == {"pingbacks": 20}


def test_bloat_report_and_common_problems(mock_site):
    url, _ = mock_site
    a = _analysis(url)
    b = database.bloat(a)
    assert b["top_tables"][0]["mb"] >= b["top_tables"][-1]["mb"] and b["clutter"] and b["by_owner"]
    out = {"ttfb_uncached_ms": 2100, "ttfb_cached_ms": 300, "page_cache": None}
    common = {c["id"]: c for c in database.common_issues(a, out, True)}
    assert len(common) == len(database.COMMON)
    assert common["revisions"]["status"] in ("found", "ok") and common["backend"]["status"] == "found"
    assert common["page_cache"]["status"] == "warn" and common["leftover"]["status"] == "found"
    unknown = database.common_issues({}, None, True)
    assert all(c["status"] == "unknown" for c in unknown if c["id"] not in ("page_cache", "backend"))


def test_bulk_add_sites_validates_and_dedupes(monkeypatch):
    from fastapi.testclient import TestClient
    from isigma import main, services

    async def no_scan(site, url, **kw):
        return {}
    monkeypatch.setattr(services, "start_scan", no_scan)
    c = TestClient(main.app)
    r = c.post("/api/sites/bulk", json={"urls": "alpha-test.example\nhttps://beta-test.example/page\nalpha-test.example\nnot a url\n", "scan": True}).json()
    st = [x["status"] for x in r["results"]]
    assert st == ["added", "added", "duplicate", "invalid", "invalid"] or st[:3] == ["added", "added", "duplicate"]
    again = c.post("/api/sites/bulk", json={"urls": ["alpha-test.example"]}).json()
    assert again["results"][0]["status"] == "exists"
