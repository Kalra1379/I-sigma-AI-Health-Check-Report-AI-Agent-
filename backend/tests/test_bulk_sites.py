"""All sites bulk actions: select many sites and delete, check, pause/resume or change autonomy at once,
never touching another company's sites."""
from __future__ import annotations

from isigma import accounts, db, services
from isigma.monitor import scheduler, schedules
from tests.test_accounts import auth, client, register  # noqa: F401  (fixture)


def _site(sid, cid, **kw):
    return db.put("sites", {"id": sid, "url": f"https://{sid}.example", "name": sid, "company_id": cid, "autonomy": "approve",
                            "key_pages": [], "connector": {}, "staging": {}, "monitor_minutes": 15, "scan_hours": 24, **kw})


def test_bulk_actions(client, monkeypatch):
    tok = register(client, "bulk@delta.test", "Delta")
    client.post("/api/public/checkout", json={"provider": "test"}, headers=auth(tok))
    cid = accounts.find_user("bulk@delta.test")["company_id"]
    for i in range(3):
        _site(f"site_d{i}", cid)
    other = _site("site_other", "someone-else")
    db.put("fixes", {"id": "fx_d0", "site_id": "site_d0", "status": "verified", "timeline": []})
    started = []

    async def fake_scan(site, url, **kw):
        started.append(site["id"])
        return {"id": "scan_x"}
    monkeypatch.setattr(services, "start_scan", fake_scan)
    post = lambda body: client.post("/api/sites/bulk-action", json=body, headers=auth(tok))  # noqa: E731

    assert post({"action": "format-disk", "site_ids": ["site_d0"]}).status_code == 400
    assert post({"action": "delete", "site_ids": []}).status_code == 400
    assert post({"action": "autonomy", "site_ids": ["site_d0"], "value": "yolo"}).status_code == 400

    r = post({"action": "scan", "site_ids": ["site_d0", "site_d1"]}).json()
    assert r["done"] == 2 and started == ["site_d0", "site_d1"]

    r = post({"action": "pause", "site_ids": ["site_d0", "site_d1", "site_d2"]}).json()
    assert r["done"] == 3 and all(db.get("sites", f"site_d{i}")["paused"] for i in range(3))
    assert {s["id"]: s.get("paused") for s in client.get("/api/sites", headers=auth(tok)).json()}["site_d1"] is True
    post({"action": "resume", "site_ids": ["site_d2"]})
    assert db.get("sites", "site_d2")["paused"] is False

    r = post({"action": "autonomy", "site_ids": ["site_d0", "site_d2"], "value": "autopilot"}).json()
    assert r["done"] == 2 and db.get("sites", "site_d2")["autonomy"] == "autopilot"

    # another company's site is never touched, even when its id is sent
    r = post({"action": "delete", "site_ids": ["site_d0", "site_d1", "site_other"]}).json()
    assert r["done"] == 2 and r["failed"] == 1 and db.get("sites", "site_other") == other
    assert db.get("sites", "site_d0") is None and db.get("fixes", "fx_d0") is None  # its data goes with it
    assert [s["id"] for s in client.get("/api/sites", headers=auth(tok)).json()] == ["site_d2"]


def test_paused_site_is_not_monitored(monkeypatch):
    import asyncio
    others = [x for x in db.find("sites", limit=1000) if not x.get("paused")]
    for x in others:
        db.update("sites", x["id"], paused=True)  # only the paused test site is left to (not) check
    db.put("sites", {"id": "site_p", "url": "https://p.example", "name": "p", "paused": True, "monitor_minutes": 5, "scan_hours": 1,
                     "report_schedule": {"enabled": True, "next_run": 1}})
    calls = []

    async def no_call(*a, **k):
        calls.append(a)
    monkeypatch.setattr(scheduler, "check_site", no_call)
    monkeypatch.setattr(scheduler.services, "start_scan", no_call)
    monkeypatch.setattr(scheduler, "monthly_reports", no_call)
    try:
        asyncio.run(scheduler.tick())
        assert calls == [] and "site_p" not in asyncio.run(schedules.tick())
    finally:
        for x in others:
            db.update("sites", x["id"], paused=False)
        db.delete_site_data("site_p")
