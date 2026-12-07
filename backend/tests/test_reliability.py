"""Reliability of approve / decline / undo / resolve, and the agent's memory:
stable ids, malware false positives, failure memory, approval clean-up, speed re-measure."""
from __future__ import annotations

import hashlib
import time

from fastapi.testclient import TestClient

from isigma import db, main, services
from isigma.agent import fixer, memory, policy, verifier
from isigma.scanner import malware
from isigma.scanner.findings import finding, stable_id
from tests.test_agent import _fast_sleep, make_site, mock_site, run  # noqa: F401  (fixture)


class FakeConn:
    def __init__(self, results):
        self.results = results

    async def call(self, route, payload=None):
        return {"done": True, "results": self.results, "files_scanned": 10}


# ------------------------------------------------------------------ ids and malware false positives
def test_ids_are_stable_across_restarts():
    assert stable_id("wp-content/x.php") == stable_id("wp-content/x.php") == "".join(stable_id("wp-content/x.php"))
    assert len(stable_id("a", 6)) <= 6


def test_own_connector_file_is_not_malware_but_a_modified_copy_is():
    own = next(malware._PLUGIN_DIR.rglob("class-isigma-malware.php"))
    good = hashlib.sha256(own.read_bytes()).hexdigest()
    path = "wp-content/plugins/isigma-connector/includes/class-isigma-malware.php"
    hits = [{"type": "signature", "path": path, "severity": "critical", "signature": "Known web shell", "sha256": good},
            {"type": "signature", "path": path.replace("malware", "api"), "severity": "critical", "signature": "Known web shell", "sha256": "0" * 64},
            {"type": "signature", "path": path, "severity": "critical", "signature": "Known web shell"}]  # old Connector, no hash
    fs, info = run(malware.internal(FakeConn(hits)))
    assert info["own_files_verified"] == 2
    assert len(fs) == 1 and "class-isigma-api.php" in fs[0]["title"] and fs[0]["fix"]["playbook"] == "quarantine_file"


def test_heuristic_signature_is_review_only():
    hit = {"type": "signature", "path": "wp-content/plugins/hostinger-ai-assistant/vendor/league/uri/Uri.php",
           "severity": "high", "signature": "Long hex-encoded payload", "sha256": "ab" * 32}
    (f,), _ = run(malware.internal(FakeConn([hit])))
    assert f["fix"] is None and f["severity"] == "low" and f["owner"] == "expert"
    (f2,), _ = run(malware.internal(FakeConn([{**hit, "path": "wp-content/uploads/x.php"}])))
    assert f2["severity"] == "medium"
    # the id is the same in every scan, so approvals and resolutions stick to it
    (f3,), _ = run(malware.internal(FakeConn([hit])))
    assert f3["id"] == f["id"]


# ------------------------------------------------------------------ failure memory
def _site(url, sid, mode="autopilot"):
    s = make_site(url, mode)
    s["id"] = sid
    db.put("sites", s)
    return s


def _failed_fix(s, f, message):
    fx = fixer.new_fix(s, f, policy.decide(s, f), "autopilot")
    fx["status"] = "failed"
    fx["timeline"].append({"t": time.time(), "time": "", "title": "The site refused the change", "detail": message, "kind": "bad"})
    fx["finished"] = time.time()
    db.put("fixes", fx)
    return fx


def test_failed_update_is_not_retried_by_autopilot_and_explains_why(mock_site):
    url, _ = mock_site
    s = _site(url, "s_mem")
    f = finding("upd.plugin.elementor-pro", "updates", "Update Elementor Pro", "medium", "i", "a",
                playbook="update_plugin", params={"slug": "elementor-pro", "bump": "minor"})
    _failed_fix(s, f, "Update failed and the previous version was restored: Download failed. Unauthorized")
    scan = {"status": "done", "findings": [f], "score": None}
    services.enrich(scan, s)
    la = scan["findings"][0]["last_attempt"]
    assert la["status"] == "failed" and "licence" in la["hint"]
    assert run(fixer.autopilot(s, scan)) == []  # not retried automatically
    assert "Upgrade PHP" in memory.hint("version 6.2 needs PHP 8.1 and this server runs PHP 7.4")


# ------------------------------------------------------------------ approve / decline / undo
def test_approving_an_already_waiting_fix_runs_it(mock_site, monkeypatch):
    url, state = mock_site
    monkeypatch.setattr(fixer.asyncio, "sleep", _fast_sleep)
    s = _site(url, "s_wait", mode="approve")
    f = finding("sec.headers", "security", "Headers", "medium", "i", "a", playbook="toggle",
                params={"setting": "security_headers", "value": True})
    waiting = run(fixer.request(s, f, trigger="autopilot"))
    assert waiting["status"] == "awaiting_approval"
    # the bug: "Preview & approve → Apply" on an item already waiting used to return it unchanged
    r = run(fixer.request(s, f, trigger="approved"))
    assert r["id"] == waiting["id"] and r["status"] in ("queued", "running")

    assert any(st["title"] == "Approved" for st in db.get("fixes", waiting["id"])["timeline"])
    # (each run() has its own event loop, so finish the started fix here; the server's loop does this itself)
    done = run(fixer.execute(s["id"], waiting["id"]))
    assert done["status"] == "verified" and state["s"]["toggles"]["security_headers"] is True


def test_decline_only_waiting_and_undo_only_once(mock_site, monkeypatch):
    url, state = mock_site
    monkeypatch.setattr(fixer.asyncio, "sleep", _fast_sleep)
    s = _site(url, "s_undo")
    f = finding("seo.basics", "seo", "SEO", "low", "i", "a", playbook="toggle", params={"setting": "seo_basics", "value": True})
    fx = run(fixer.execute(s["id"], fixer.new_fix(s, f, policy.decide(s, f), "test")["id"]))
    assert fx["status"] == "verified"
    c = TestClient(main.app)
    assert c.post(f"/api/fixes/{fx['id']}/reject", json={}).status_code == 409  # cannot decline a finished fix
    assert c.post(f"/api/fixes/{fx['id']}/undo").status_code == 200
    assert state["s"]["toggles"].get("seo_basics") is None
    again = c.post(f"/api/fixes/{fx['id']}/undo")
    assert again.status_code == 409 and "already undone" in again.json()["detail"]


# ------------------------------------------------------------------ approval inbox clean-up
def test_stale_and_duplicate_approvals_are_closed(mock_site):
    url, _ = mock_site
    s = _site(url, "s_stale", mode="approve")
    a = finding("x.one", "security", "One", "high", "i", "a", playbook="toggle", params={"setting": "firewall", "value": True})
    b = finding("x.two", "security", "Two", "high", "i", "a", playbook="toggle", params={"setting": "defer_js", "value": True})
    fa = run(fixer.request(s, a, trigger="autopilot"))
    fb = run(fixer.request(s, b, trigger="autopilot"))
    dup = fixer.new_fix(s, a, policy.decide(s, a), "autopilot")  # an old duplicate of the same change
    dup["created"] -= 100
    db.put("fixes", dup)
    scan = {"reachable": True, "findings": [a], "sources": {"connector": True}}
    assert memory.supersede_stale(s, scan) == 2
    assert db.get("fixes", fa["id"])["status"] == "awaiting_approval"
    assert db.get("fixes", fb["id"])["status"] == "superseded"
    r = TestClient(main.app).post(f"/api/fixes/{fb['id']}/approve", json={})
    assert r.status_code == 409 and "no longer needed" in r.json()["detail"]
    # a scan without the inside view never closes anything
    assert memory.supersede_stale(s, {"reachable": True, "findings": [b], "sources": {"connector": False}}) == 0


# ------------------------------------------------------------------ resolve / reopen
def test_resolve_excludes_from_score_and_blocks_fix(mock_site):
    url, _ = mock_site
    s = _site(url, "s_res", mode="approve")
    f = finding("mal.int.signature.1", "malware", "Suspicious encoded code", "high", "i", "a",
                evidence={"path": "x.php", "sha256": "aa"})
    g = finding("sec.headers", "security", "Headers", "medium", "i", "a", playbook="toggle", params={"setting": "security_headers", "value": True})
    from isigma.scanner.findings import score
    scan = db.put("scans", {"id": "scan_res", "site_id": s["id"], "status": "done", "reachable": True, "started": time.time(),
                            "findings": [f, g], "score": score([f, g])})
    s["last_scan_id"] = scan["id"]
    db.put("sites", s)
    c = TestClient(main.app)
    assert c.post(f"/api/sites/{s['id']}/findings/sec.headers/resolve", json={"status": "nope"}).status_code == 400
    assert c.post(f"/api/sites/{s['id']}/findings/mal.int.signature.1/resolve", json={"status": "false_positive", "note": "library constant"}).status_code == 200
    d = c.get(f"/api/sites/{s['id']}").json()["scan"]
    fr = next(x for x in d["findings"] if x["id"] == "mal.int.signature.1")
    assert fr["resolution"]["label"] == "False positive" and fr["decision"]["decision"] == "resolved"
    assert d["score"]["categories"]["malware"]["score"] == 100 and d["score_raw"]["categories"]["malware"]["score"] < 100
    # the file changed: it is flagged again
    changed = {**f, "evidence": {"path": "x.php", "sha256": "bb"}}
    assert memory.resolution(db.get("sites", s["id"]), changed) is None
    # a resolved issue cannot be fixed until reopened
    c.post(f"/api/sites/{s['id']}/findings/sec.headers/resolve", json={"status": "accepted", "note": "CDN sets them"})
    assert c.post(f"/api/sites/{s['id']}/findings/sec.headers/fix", json={}).status_code == 403
    assert c.delete(f"/api/sites/{s['id']}/findings/sec.headers/resolve").status_code == 200
    d = c.get(f"/api/sites/{s['id']}").json()["scan"]
    assert next(x for x in d["findings"] if x["id"] == "sec.headers")["decision"]["decision"] == "approval"


# ------------------------------------------------------------------ flaky speed
def test_one_slow_measurement_does_not_roll_back(mock_site, monkeypatch):
    url, state = mock_site
    monkeypatch.setattr(fixer.asyncio, "sleep", _fast_sleep)
    calls = {"n": 0}
    real = verifier.compare

    def flaky(before, after):
        calls["n"] += 1
        out = real(before, after)
        if calls["n"] == 1:
            out.append({"name": "Phone speed", "ok": False, "result": "1.2 s → 5.9 s"})
        return out
    monkeypatch.setattr(verifier, "compare", flaky)
    s = _site(url, "s_speed")
    f = finding("sec.v", "security", "Versions", "low", "i", "a", playbook="toggle", params={"setting": "hide_versions", "value": True})
    fx = run(fixer.execute(s["id"], fixer.new_fix(s, f, policy.decide(s, f), "test")["id"]))
    assert fx["status"] == "verified" and calls["n"] == 2
    assert any("measuring again" in st["title"] for st in fx["timeline"])
