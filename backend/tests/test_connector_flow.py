"""Connect WordPress and approved fixes: the plugin downloads without signing in, fixes only run with a
connected Connector, a redirecting site is followed, and every change is read back from WordPress."""
import io
import zipfile

import pytest

from isigma import db
from isigma.agent import fixer
from isigma.connector import client


def test_connector_zip_downloads_without_signing_in(monkeypatch):
    from fastapi.testclient import TestClient

    from isigma import main
    monkeypatch.setattr(main.settings, "login_required", True)
    monkeypatch.setattr(main.settings, "admin_token", "secret-token-for-test")
    with TestClient(main.app) as c:
        assert c.get("/api/sites").status_code == 401  # the rest of the API still needs sign-in
        r = c.get("/api/download/connector.zip")
    assert r.status_code == 200
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert "isigma-connector/isigma-connector.php" in names


def test_redirect_base():
    assert client._base_from_redirect("https://www.shop.example/wp-json/isigma/v1/status", "status") == "https://www.shop.example"
    assert client._base_from_redirect("https://shop.example/blog/?rest_route=/isigma/v1/status", "status") == "https://shop.example/blog"
    assert client._base_from_redirect("https://shop.example/login/", "status") is None


def test_approve_needs_a_connected_site():
    import asyncio
    asyncio.run(_approve_needs_a_connected_site())


async def _approve_needs_a_connected_site():
    site = db.put("sites", {"id": db.new_id("s_"), "name": "x", "url": "https://nc.example", "connector": {}})
    fx = db.put("fixes", {"id": db.new_id("fx_"), "site_id": site["id"], "finding_id": "sec.xmlrpc", "playbook": "toggle",
                          "params": {"setting": "disable_xmlrpc", "value": True}, "status": "awaiting_approval",
                          "timeline": [], "checks": [], "change": "Turn off XML-RPC"})
    with pytest.raises(ValueError, match="not connected"):
        await fixer.approve(fx["id"])
    assert db.get("fixes", fx["id"])["status"] == "awaiting_approval"  # nothing changed, still waiting


def test_change_is_read_back_from_wordpress():
    inv = {"core": {"version": "6.8.1"},
           "plugins": [{"slug": "forms", "name": "Forms", "version": "2.1.0", "active": True}],
           "themes": [], "health": {"toggles": {"disable_xmlrpc": True}}}
    ok = fixer.confirm_state({"playbook": "toggle", "params": {"setting": "disable_xmlrpc", "value": True}}, inv)
    assert ok["ok"]
    assert not fixer.confirm_state({"playbook": "toggle", "params": {"setting": "security_headers", "value": True}}, inv)["ok"]
    assert fixer.confirm_state({"playbook": "update_plugin", "params": {"slug": "forms", "to": "2.1.0"}}, inv)["ok"]
    assert not fixer.confirm_state({"playbook": "update_plugin", "params": {"slug": "forms", "to": "2.2"}}, inv)["ok"]
    assert not fixer.confirm_state({"playbook": "delete_plugin", "params": {"slug": "forms"}}, inv)["ok"]
    assert fixer.confirm_state({"playbook": "update_core", "params": {"version": "6.8"}}, inv)["ok"]
