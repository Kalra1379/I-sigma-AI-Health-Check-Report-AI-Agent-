"""Super admin, company sign-up, payment and data separation between companies."""
from __future__ import annotations

import hashlib
import hmac

import pytest
from fastapi.testclient import TestClient

from isigma import accounts, billing, db
from isigma.config import settings
from isigma.main import app


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(settings, "login_required", True)
    monkeypatch.setattr(settings, "admin_token", "")
    monkeypatch.setattr(settings, "payments_test", True)
    monkeypatch.setattr(settings, "enable_scheduler", False)
    accounts.seed_super()
    with TestClient(app) as c:
        yield c


def auth(tok):
    return {"Authorization": "Bearer " + tok}


def register(c, email, company, plan="starter"):
    r = c.post("/api/public/register", json={"company": company, "name": "Owner", "email": email, "password": "secret-pass-1", "plan": plan})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def test_super_admin_login_and_wrong_password(client):
    assert client.get("/api/sites").status_code == 401  # nothing without signing in
    assert client.post("/api/auth/login", json={"email": "indu@isigma", "password": "nope"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "INDU@isigma", "password": "137913"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "super" and r.json()["next"] == "/app"
    tok = r.json()["token"]
    assert client.get("/api/sites", headers=auth(tok)).status_code == 200
    assert client.get("/api/companies", headers=auth(tok)).status_code == 200
    me = client.get("/api/auth/me", headers=auth(tok)).json()
    assert me["default_password"] is True  # the dashboard asks to change it
    # the password is stored hashed, never in clear text
    u = accounts.find_user("indu@isigma")
    assert "137913" not in str(u) and u["pw"].startswith("pbkdf2$")
    client.post("/api/auth/logout", headers=auth(tok))
    assert client.get("/api/sites", headers=auth(tok)).status_code == 401


def test_company_signup_pays_then_sees_only_its_own_sites(client):
    tok = register(client, "a@alpha.test", "Alpha Ltd")
    # before payment: only the payment page works
    assert client.get("/api/sites", headers=auth(tok)).status_code == 402
    plans = client.get("/api/public/plans").json()
    assert plans["providers"]["test"] and plans["providers"]["offline"]
    r = client.post("/api/public/checkout", json={"provider": "test"}, headers=auth(tok))
    assert r.json()["paid"] is True
    # fresh start: no sites, not even the super admin's
    db.put("sites", {"id": "site_superown", "url": "https://own.example", "name": "Super's own", "company_id": None})
    assert client.get("/api/sites", headers=auth(tok)).json() == []
    assert client.get("/api/sites/site_superown", headers=auth(tok)).status_code == 404
    # its own site
    sid = "site_alpha1"
    db.put("sites", {"id": sid, "url": "https://alpha.example", "name": "Alpha", "company_id": accounts.find_user("a@alpha.test")["company_id"],
                     "autonomy": "approve", "key_pages": [], "connector": {}, "staging": {}, "monitor_minutes": 15, "scan_hours": 24})
    assert [s["id"] for s in client.get("/api/sites", headers=auth(tok)).json()] == [sid]
    # another company never sees it
    tok_b = register(client, "b@beta.test", "Beta Inc")
    client.post("/api/public/checkout", json={"provider": "test"}, headers=auth(tok_b))
    assert client.get(f"/api/sites/{sid}", headers=auth(tok_b)).status_code == 404
    assert client.get("/api/sites", headers=auth(tok_b)).json() == []
    # company admins cannot open super-admin pages
    assert client.get("/api/companies", headers=auth(tok)).status_code == 403
    assert client.get("/api/settings/mail", headers=auth(tok)).status_code == 403
    # the super admin sees both companies with their activity
    sup = client.post("/api/auth/login", json={"email": "indu@isigma", "password": "137913"}).json()["token"]
    data = client.get("/api/companies", headers=auth(sup)).json()
    names = {c["name"]: c for c in data["companies"]}
    assert names["Alpha Ltd"]["paid"] and names["Alpha Ltd"]["sites"] == 1 and names["Beta Inc"]["sites"] == 0
    assert data["totals"]["active"] >= 2
    assert any(s["id"] == sid for s in client.get("/api/sites", headers=auth(sup)).json())


def test_plan_site_limit_and_offline_payment(client):
    tok = register(client, "c@gamma.test", "Gamma", "starter")
    r = client.post("/api/public/checkout", json={"provider": "offline"}, headers=auth(tok))
    assert r.json()["provider"] == "offline"
    assert client.get("/api/sites", headers=auth(tok)).status_code == 402  # waits for the super admin
    sup = client.post("/api/auth/login", json={"email": "indu@isigma", "password": "137913"}).json()["token"]
    cid = accounts.find_user("c@gamma.test")["company_id"]
    row = client.get("/api/companies", headers=auth(sup)).json()["companies"]
    assert next(x for x in row if x["id"] == cid)["awaiting_payment"]
    assert client.patch(f"/api/companies/{cid}", json={"action": "mark_paid"}, headers=auth(sup)).json()["paid"]
    assert client.get("/api/sites", headers=auth(tok)).status_code == 200
    for i in range(5):
        db.put("sites", {"id": f"site_g{i}", "url": f"https://g{i}.example", "name": "g", "company_id": cid})
    r = client.post("/api/sites/bulk", json={"urls": "https://g9.example", "scan": False}, headers=auth(tok))
    assert r.json()["added"] == 0 and "plan includes 5 websites" in r.json()["results"][0]["message"]
    # suspended companies are locked out
    client.patch(f"/api/companies/{cid}", json={"action": "suspend"}, headers=auth(sup))
    assert client.get("/api/sites", headers=auth(tok)).status_code == 402


def test_razorpay_signature_check(monkeypatch):
    monkeypatch.setattr(settings, "razorpay_secret", "rzp_secret")
    c = db.put("companies", {"id": "co_rzp", "name": "R", "plan": "growth", "status": "pending_payment"})
    pay = db.put("payments", {"id": "pay_rzp", "company_id": c["id"], "plan": "growth", "amount": 4999, "currency": "INR",
                              "provider": "razorpay", "status": "created", "ref": "order_1"})
    assert not billing.razorpay_verify(dict(pay), "order_1", "pay_1", "forged")
    sig = hmac.new(b"rzp_secret", b"order_1|pay_1", hashlib.sha256).hexdigest()
    assert billing.razorpay_verify(dict(pay), "order_1", "pay_1", sig)
    assert accounts.paid(db.get("companies", "co_rzp"))
