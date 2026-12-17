"""Fix center: the Fix progress scoreboard, "Mark as fixed manually" (single and bulk, confirmed or reopened by
the next health check), and bulk approve / decline of fixes waiting for approval."""
from __future__ import annotations

import time

from fastapi.testclient import TestClient

from isigma import db, main, services
from isigma.agent import fixer, memory, policy
from isigma.scanner.findings import finding, score
from tests.test_agent import _fast_sleep, make_site, mock_site, run  # noqa: F401  (fixture)
from tests.test_reliability import _failed_fix


def _setup(url, sid):
    s = make_site(url, "approve")
    s["id"] = sid
    upd = finding("upd.plugin.aioseo", "updates", "Update All in One SEO", "medium", "i", "a",
                  playbook="update_plugin", params={"slug": "aioseo", "bump": "minor"})
    hdr = finding("sec.headers", "security", "Headers", "medium", "i", "a", playbook="toggle",
                  params={"setting": "security_headers", "value": True})
    dns = finding("dns.spf", "email", "No SPF record", "medium", "i", "Add an SPF record at your DNS host")
    scan = db.put("scans", {"id": f"scan_{sid}", "site_id": sid, "status": "done", "reachable": True,
                            "started": time.time() - 60, "findings": [upd, hdr, dns], "score": score([upd, hdr, dns])})
    s["last_scan_id"] = scan["id"]
    db.put("sites", s)
    return s, upd, hdr, dns, scan


def test_fix_stats_and_manual_fixes(mock_site):
    url, _ = mock_site
    s, upd, hdr, dns, scan = _setup(url, "s_fc_stats")
    # history: one fix made by Autopilot, one approved by a person, one failed update
    auto = fixer.new_fix(s, {**hdr, "id": "old.a", "fix": {"playbook": "toggle", "params": {"setting": "firewall", "value": True}}},
                         policy.decide(s, hdr), "autopilot")
    db.put("fixes", {**auto, "status": "verified"})
    mine = fixer.new_fix(s, {**hdr, "id": "old.b", "fix": {"playbook": "toggle", "params": {"setting": "defer_js", "value": True}}},
                         policy.decide(s, hdr), "autopilot")
    db.put("fixes", {**mine, "status": "verified", "approved_by": "owner"})
    _failed_fix(s, upd, "Update failed and the previous version was restored: Update package not available.")
    c = TestClient(main.app)

    d = c.get(f"/api/sites/{s['id']}").json()
    st = d["fix_stats"]
    assert (st["auto"], st["approved"], st["manual"]) == (1, 1, 0)
    assert (st["agent"], st["needs_manual"], st["open"], st["percent"]) == (1, 2, 3, 40)  # headers / update + DNS
    la = next(f for f in d["scan"]["findings"] if f["id"] == upd["id"])["last_attempt"]
    assert "licence" in la["hint"] and "Mark as fixed manually" in la["hint"]

    # bulk "Mark as fixed manually": unknown ids are skipped with a reason
    bad = c.post(f"/api/sites/{s['id']}/findings/resolve-many", json={"status": "fixed_manually", "finding_ids": []})
    assert bad.status_code == 400
    r = c.post(f"/api/sites/{s['id']}/findings/resolve-many",
               json={"status": "fixed_manually", "finding_ids": [upd["id"], dns["id"], "nope"]}).json()
    assert r["done"] == [upd["id"], dns["id"]] and r["skipped"][0]["finding_id"] == "nope"
    st = c.get(f"/api/sites/{s['id']}").json()["fix_stats"]
    assert (st["manual"], st["needs_manual"], st["fixed"], st["open"], st["percent"]) == (2, 0, 4, 1, 80)
    assert run(fixer.request(db.get("sites", s["id"]), upd, trigger="approved"))["status"] == "not_allowed"

    # next health check: the DNS issue is gone (confirmed), the update is still there (reopened, with a note)
    later = {**scan, "id": "scan_s_fc_stats2", "started": time.time() + 1, "findings": [upd, hdr]}
    site = memory.recheck_manual(s["id"], later)
    assert upd["id"] not in site["resolutions"] and site["resolutions"][dns["id"]]["confirmed"]
    assert upd["id"] in site["manual_rechecks"]
    services.enrich(later, site)
    assert next(f for f in later["findings"] if f["id"] == upd["id"])["manual_recheck"]["title"]
    st = services.fix_stats(site, later)
    assert (st["manual"], st["manual_confirmed"], st["needs_manual"]) == (1, 1, 1)
    # marking it again clears the note
    db.put("scans", later)
    db.update("sites", s["id"], last_scan_id=later["id"])
    c.post(f"/api/sites/{s['id']}/findings/{upd['id']}/resolve", json={"status": "fixed_manually"})
    assert upd["id"] not in db.get("sites", s["id"]).get("manual_rechecks", {})


def test_bulk_approve_and_decline_selected(mock_site, monkeypatch):
    url, _ = mock_site
    monkeypatch.setattr(fixer.asyncio, "sleep", _fast_sleep)
    started = []

    async def no_run(site_id, fix_id):
        started.append(fix_id)
    monkeypatch.setattr(fixer, "execute", no_run)
    s, upd, hdr, dns, scan = _setup(url, "s_fc_wait")
    a = fixer.new_fix(s, hdr, policy.decide(s, hdr), "autopilot")
    b = fixer.new_fix(s, upd, policy.decide(s, upd), "autopilot")
    other = fixer.new_fix({**s, "id": "s_else"}, hdr, policy.decide(s, hdr), "autopilot")
    c = TestClient(main.app)
    assert c.post(f"/api/sites/{s['id']}/approvals/approve-all", json={"fix_ids": []}).status_code == 400
    r = c.post(f"/api/sites/{s['id']}/approvals/approve-all", json={"fix_ids": [a["id"], other["id"]]}).json()
    assert r["approved"] == 1 and r["ids"] == [a["id"]] and db.get("fixes", other["id"])["status"] == "awaiting_approval"
    assert db.get("fixes", a["id"])["approved_by"] == "owner (approve selected)"
    r = c.post(f"/api/sites/{s['id']}/approvals/decline", json={"fix_ids": [b["id"], a["id"]]}).json()
    assert r["declined"] == 1 and db.get("fixes", b["id"])["status"] == "rejected"
