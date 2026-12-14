"""Scheduled email reports, email settings and the GTmetrix-style speed grade."""
from __future__ import annotations

import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from isigma import db, services
from isigma.main import app
from isigma.monitor import schedules
from isigma.reports import export, grading
from tests.accuracy_sites import good_app
from tests.test_accuracy import _serve
from tests.test_agent import run

UTC = ZoneInfo("UTC")


def ts(*a):
    return datetime(*a, tzinfo=UTC).timestamp()


# ---------------------------------------------------------------- when reports are sent
def test_next_run_weekly_daily_monthly():
    wed_10 = ts(2026, 12, 9, 10, 0)  # Wednesday
    weekly = {"frequency": "weekly", "weekday": 0, "time": "09:00", "timezone": "UTC"}
    assert schedules.next_run(weekly, wed_10) == ts(2026, 12, 14, 9, 0)  # next Monday
    daily = {"frequency": "daily", "time": "09:00", "timezone": "UTC"}
    assert schedules.next_run(daily, wed_10) == ts(2026, 12, 10, 9, 0)  # 09:00 today has passed → tomorrow
    assert schedules.next_run({**daily, "time": "18:30"}, wed_10) == ts(2026, 12, 9, 18, 30)  # later today
    monthly = {"frequency": "monthly", "day": 1, "time": "09:00", "timezone": "UTC"}
    assert schedules.next_run(monthly, wed_10) == ts(2027, 1, 1, 9, 0)
    # time zones: 09:00 in Kolkata is 03:30 UTC
    assert schedules.next_run({**daily, "timezone": "Asia/Kolkata"}, ts(2026, 12, 9, 1, 0)) == ts(2026, 12, 9, 3, 30)


def test_schedule_validation():
    ok = schedules.normalize({"frequency": "weekly", "weekday": 2, "time": "7:05", "emails": "A@x.com, b@y.org; a@x.com"})
    assert ok["emails"] == ["a@x.com", "b@y.org"] and ok["time"] == "07:05" and ok["next_run"] > time.time()
    assert schedules.describe(ok) == "Every Wednesday at 07:05"
    assert schedules.describe({"frequency": "monthly", "day": 22, "time": "09:00"}) == "On the 22nd of every month at 09:00"
    for bad in ({"emails": "not-an-email"}, {"emails": "a@x.com", "time": "25:00"}, {"emails": "a@x.com", "frequency": "hourly"},
                {"emails": "a@x.com", "frequency": "monthly", "day": 31}, {"emails": ""}):
        with pytest.raises(ValueError):
            schedules.normalize(bad)
    assert schedules.normalize({"enabled": False, "emails": ""})["next_run"] is None  # a paused schedule needs no address


# ---------------------------------------------------------------- the whole flow: check → PDF → email, with retries
@pytest.fixture()
def outbox(monkeypatch):
    sent, fail = [], {"n": 0}

    def fake_send(to, subject, html, attachments=(), text=""):
        if fail["n"]:
            fail["n"] -= 1
            raise OSError("SMTP server not reachable")
        sent.append({"to": to, "subject": subject, "html": html, "files": [a[0] for a in attachments],
                     "pdf": attachments[0][1] if attachments else b""})

    async def fake_pdf(html, footer=""):
        return b"%PDF-1.4 " + footer.encode()

    monkeypatch.setattr(export, "send_mail", fake_send)
    monkeypatch.setattr(export, "pdf", fake_pdf)
    return sent, fail


def test_scheduled_report_runs_a_check_and_emails_the_pdf(outbox):
    sent, fail = outbox
    url, server = _serve(good_app())
    try:
        site = services.create_site(url, "Pantry", platform="static")
        site["report_schedule"] = schedules.normalize({"frequency": "daily", "time": "09:00", "emails": "owner@pantry.test, dev@pantry.test"})
        site["report_schedule"]["next_run"] = time.time() - 5  # due now
        db.put("sites", site)

        async def go():
            started = await schedules.tick()
            assert site["id"] in started
            again = await schedules.tick()  # already running / next run moved on: never sent twice
            assert site["id"] not in again
            while site["id"] in schedules._active:
                await __import__("asyncio").sleep(0.2)
        run(go())
        assert len(sent) == 1
        m = sent[0]
        assert m["to"] == ["owner@pantry.test", "dev@pantry.test"]
        assert "Pantry: health report v1 · grade" in m["subject"]
        assert m["files"][0].startswith("health-report-127.0.0.1-v1-") and m["pdf"].startswith(b"%PDF")
        scan = db.get("scans", db.find("deliveries", site["id"], limit=1)[0]["scan_id"])
        assert f'{scan["score"]["overall"]}/100' in m["html"]  # the email states the same score as the report
        s2 = db.get("sites", site["id"])
        assert s2["report_schedule"]["last"]["status"] == "sent"
        assert s2["report_schedule"]["next_run"] > time.time()  # moved to the next slot

        # the email fails twice: retried 10 minutes later without running the check again, then sent
        fail["n"] = 1
        rec = run(schedules.run(site["id"], "manual", ["owner@pantry.test"]))
        assert rec["status"] == "retrying" and rec["retry_at"] > time.time() and rec["scan_id"]
        n_scans = len(db.find("scans", site["id"]))

        async def retry():
            await schedules.tick(now=time.time() + schedules.RETRY_SECONDS + 1)
            while site["id"] in schedules._active:
                await __import__("asyncio").sleep(0.1)
        run(retry())
        d = db.get("deliveries", rec["id"])
        assert d["status"] == "sent" and d["attempts"] == 2
        assert len(db.find("scans", site["id"])) == n_scans  # no new health check for a retry
    finally:
        server.should_exit = True


def test_email_settings_api_never_returns_the_password(monkeypatch):
    c = TestClient(app)
    r = c.put("/api/settings/mail", json={"provider": "gmail", "host": "smtp.gmail.com", "port": 587,
                                          "user": "reports@shop.test", "password": "app-pass-123"})
    assert r.status_code == 200 and r.json()["configured"] and r.json()["password_set"]
    assert "app-pass-123" not in c.get("/api/settings/mail").text
    # saving again without a password keeps the saved one
    c.put("/api/settings/mail", json={"provider": "gmail", "host": "smtp.gmail.com", "port": 587, "user": "reports@shop.test"})
    assert export.mail_config()["password"] == "app-pass-123"
    assert c.put("/api/settings/mail", json={"host": "bad host!"}).status_code == 400
    site = services.create_site("https://sched-api.example", "API")
    r = c.put(f"/api/sites/{site['id']}/schedule", json={"frequency": "monthly", "day": 3, "time": "08:15", "emails": ["x@shop.test"]})
    assert r.status_code == 200 and r.json()["text"].startswith("On the 3rd of every month at 08:15")
    assert c.put(f"/api/sites/{site['id']}/schedule", json={"emails": "nope"}).status_code == 400
    assert any(x["site_id"] == site["id"] and x["schedule"] for x in c.get("/api/schedules").json()["sites"])
    c.put("/api/settings/mail", json={"host": ""})  # remove again
    assert not export.mail_config().get("source") == "dashboard"


# ---------------------------------------------------------------- GTmetrix-style speed grade
def test_lighthouse_curve_and_speed_grade():
    assert round(grading.lighthouse_score(2500, 2500, 4000), 2) == 0.9  # p10 → 90
    assert round(grading.lighthouse_score(4000, 2500, 4000), 2) == 0.5  # median → 50
    assert grading.lighthouse_score(0, 200, 600) == 1.0
    scan = {"metrics": {"lcp_mobile_ms": 2500, "fcp_mobile_ms": 1800, "tbt_mobile_ms": 200, "cls": 0.1, "load_ms": 3100,
                        "page_bytes": 900000, "requests": 30, "ttfb_ms": 300}, "findings": [], "checks_ran": {"browser": True}}
    sp = grading.speed(scan)
    assert sp["available"] and sp["performance"] == 90 and sp["structure"] == 100
    assert sp["score"] == round(0.7 * 90 + 0.3 * 100) and sp["grade"]["letter"] == "A"
    assert sp["page"]["fully_loaded_ms"] == 3100
    # Google's own Lighthouse score wins when PageSpeed ran
    assert grading.speed({**scan, "metrics": {**scan["metrics"], "pagespeed_mobile": 41}})["performance"] == 41
    # no real-browser test: no speed grade, and it says why
    none = grading.speed({"metrics": {}, "findings": []})
    assert not none["available"] and none["why"]
