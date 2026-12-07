"""Tests: policy rules, request signing, and the full fix loop against a mock WordPress
site (verified fix, automatic rollback of a breaking update, refusal of active-plugin removal).

Run:  python -m pytest -q backend/tests
"""
from __future__ import annotations

import asyncio
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("ISIGMA_DATA_DIR", tempfile.mkdtemp(prefix="isigma-test-"))
os.environ["ISIGMA_BROWSER_CHECKS"] = "false"  # keep the loop fast; browser checks are tested by scanning

import uvicorn  # noqa: E402

from isigma import db  # noqa: E402
from isigma.agent import fixer, policy  # noqa: E402
from isigma.connector.client import Connector, ConnectorError, sign  # noqa: E402
from isigma.scanner import findings as F  # noqa: E402
from tests.mock_wordpress import KEY, make_app  # noqa: E402


# ------------------------------------------------------------------ policy
def site(mode="autopilot", connected=True):
    return {"id": "s1", "url": "http://x", "autonomy": mode,
            "connector": {"key": KEY, "writes_allowed": True} if connected else {}}


def fnd(playbook, **params):
    return F.finding("t", "updates", "t", "low", "i", "a", playbook=playbook, params=params)


def test_minor_update_runs_on_autopilot():
    assert policy.decide(site(), fnd("update_plugin", bump="minor"))["decision"] == "auto"


def test_major_and_payment_updates_need_approval():
    assert policy.decide(site(), fnd("update_plugin", bump="major"))["decision"] == "approval"
    assert policy.decide(site(), fnd("update_plugin", bump="patch", sensitive=True))["decision"] == "approval"


def test_core_minor_needs_approval_patch_is_auto():
    assert policy.decide(site(), fnd("update_core", bump="minor"))["decision"] == "approval"
    assert policy.decide(site(), fnd("update_core", bump="patch"))["decision"] == "auto"


def test_approve_mode_and_no_connector():
    assert policy.decide(site("approve"), fnd("delete_plugin"))["decision"] == "approval"
    assert policy.decide(site(connected=False), fnd("delete_plugin"))["decision"] == "report"


def test_indexing_toggle_is_never_automatic():
    assert policy.decide(site(), fnd("toggle", setting="allow_indexing", value=True))["decision"] == "approval"


def test_unknown_playbook_is_human_only():
    assert policy.tier("rm_rf", {}) == "L3"


def test_score_caps_on_critical():
    fs = [F.finding("a", "security", "x", "critical", "i", "a")]
    assert F.score(fs)["overall"] <= 49


# ------------------------------------------------------------------ signing (must match the PHP plugin)
def test_signature_format():
    body = b'{"a":1}'
    import hashlib
    import hmac
    expected = hmac.new(b"key", b"100\nabc\ninventory\n" + hashlib.sha256(body).hexdigest().encode(), hashlib.sha256).hexdigest()
    assert sign("key", "100", "abc", "inventory", body) == expected


# ------------------------------------------------------------------ fix loop against the mock site
@pytest.fixture(scope="module")
def mock_site():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    app = make_app()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(50):
        if server.started:
            break
        time.sleep(0.1)
    yield f"http://127.0.0.1:{port}", app.state.mock
    server.should_exit = True


def make_site(url, mode="autopilot"):
    return db.put("sites", {"id": db.new_id("site_"), "url": url, "name": "Mock", "autonomy": mode,
                            "key_pages": [], "connector": {"key": KEY, "writes_allowed": True}, "staging": {}})


def run(coro):
    return asyncio.run(coro)


def test_bad_signature_rejected(mock_site):
    url, _ = mock_site
    with pytest.raises(ConnectorError):
        run(Connector(url, "wrong" * 13).status())


def test_verified_update(mock_site, monkeypatch):
    url, state = mock_site
    monkeypatch.setattr(fixer.asyncio, "sleep", _fast_sleep)
    s = make_site(url)
    f = F.finding("upd.plugin.good-plugin", "updates", "Update good-plugin", "low", "i", "a",
                  playbook="update_plugin", params={"slug": "good-plugin", "bump": "patch"})
    fx = fixer.new_fix(s, f, policy.decide(s, f), "test")
    out = run(fixer.execute(s["id"], fx["id"]))
    assert out["status"] == "verified", out["timeline"]
    assert out["restore_point"]
    assert state["s"]["plugins"]["good-plugin"]["version"] == "1.0.1"
    assert all(c["ok"] for c in out["checks"])


def test_breaking_update_is_rolled_back(mock_site, monkeypatch):
    url, state = mock_site
    monkeypatch.setattr(fixer.asyncio, "sleep", _fast_sleep)
    s = make_site(url)
    f = F.finding("upd.plugin.bad-plugin", "updates", "Update bad-plugin", "low", "i", "a",
                  playbook="update_plugin", params={"slug": "bad-plugin", "bump": "patch"})
    fx = fixer.new_fix(s, f, policy.decide(s, f), "test")
    out = run(fixer.execute(s["id"], fx["id"]))
    assert out["status"] == "rolled_back", out["timeline"]
    assert state["s"]["broken"] is False, "live site must be restored"
    assert state["s"]["plugins"]["bad-plugin"]["version"] == "2.0.0"
    assert any(not c["ok"] for c in out["checks"])
    assert out["diagnosis"]["text"]


def test_active_plugin_delete_refused(mock_site, monkeypatch):
    url, state = mock_site
    monkeypatch.setattr(fixer.asyncio, "sleep", _fast_sleep)
    s = make_site(url)
    f = F.finding("unused.plugin.good-plugin", "updates", "x", "low", "i", "a",
                  playbook="delete_plugin", params={"slug": "good-plugin"})
    out = run(fixer.execute(s["id"], fixer.new_fix(s, f, policy.decide(s, f), "test")["id"]))
    assert out["status"] == "failed"
    assert "good-plugin" in state["s"]["plugins"]


def test_unused_plugin_removed(mock_site, monkeypatch):
    url, state = mock_site
    monkeypatch.setattr(fixer.asyncio, "sleep", _fast_sleep)
    s = make_site(url)
    f = F.finding("unused.plugin.old-unused", "updates", "x", "low", "i", "a",
                  playbook="delete_plugin", params={"slug": "old-unused"})
    out = run(fixer.execute(s["id"], fixer.new_fix(s, f, policy.decide(s, f), "test")["id"]))
    assert out["status"] == "verified"
    assert "old-unused" not in state["s"]["plugins"]


def test_connector_inventory_produces_unused_finding(mock_site):
    url, _ = mock_site
    from isigma.scanner import wordpress
    inv = run(Connector(url, KEY).inventory())
    inv.update(source="connector", is_wp=True)
    ids = {f["id"] for f in run(wordpress.findings(inv))}
    assert any(i.startswith("unused.plugin.") for i in ids) or "old-unused" not in str(inv)
    hf = {f["id"] for f in wordpress.health_findings(inv["health"])}
    assert "int.file_edit" in hf


_real_sleep = asyncio.sleep


async def _fast_sleep(s, *a, **k):
    await _real_sleep(0)


# ------------------------------------------------------------------ malware, integrity, preview
def test_internal_malware_scan(mock_site):
    url, _ = mock_site
    from isigma.scanner import malware
    fs, info = run(malware.internal(Connector(url, KEY)))
    assert info["status"] == "done" and info["files_scanned"] == 240
    assert fs[0]["category"] == "malware" and fs[0]["severity"] == "critical"
    assert fs[0]["fix"]["playbook"] == "quarantine_file"
    assert policy.decide(make_site(url), fs[0])["decision"] == "approval"  # cleanup is never fully automatic


def test_tampered_update_is_rolled_back(mock_site, monkeypatch):
    url, state = mock_site
    monkeypatch.setattr(fixer.asyncio, "sleep", _fast_sleep)
    state["s"]["plugins"]["good-plugin"].update(version="1.0.1", update="1.0.2")
    state["tampered"] = "good-plugin"
    s = make_site(url)
    f = F.finding("upd.plugin.good-plugin", "updates", "Update", "low", "i", "a", playbook="update_plugin",
                  params={"slug": "good-plugin", "bump": "patch"})
    out = run(fixer.execute(s["id"], fixer.new_fix(s, f, policy.decide(s, f), "test")["id"]))
    state["tampered"] = None
    assert out["status"] == "rolled_back"
    assert any("official release" in c["name"] and not c["ok"] for c in out["checks"])
    assert state["s"]["plugins"]["good-plugin"]["version"] == "1.0.1"


def test_dry_run_preview_for_update(mock_site):
    url, _ = mock_site
    from isigma.agent import preview
    s = make_site(url)
    f = F.finding("upd.plugin.x", "updates", "Update x", "low", "i", "a", playbook="update_plugin",
                  params={"slug": "x", "from": "1", "to": "2", "bump": "minor"})
    pv = run(preview.preview(s, f))
    assert pv["mode"] == "dry-run" and any("official WordPress.org checksums" in st for st in pv["plan"])


def test_live_preview_for_setting(mock_site):
    url, state = mock_site
    from isigma.agent import preview
    s = make_site(url)
    f = F.finding("perf.lazyload", "performance", "Lazy", "low", "i", "a", playbook="toggle",
                  params={"setting": "lazy_load_media", "value": True})
    pv = run(preview.preview(s, f))
    assert pv["mode"] == "live-preview" and "isigma_preview=pv123" in pv["preview_url"]
    assert state["preview"]["setting"] == "lazy_load_media" and pv["passed"]


def test_page_malware_signatures():
    from bs4 import BeautifulSoup
    from isigma.scanner.http import Page
    from isigma.scanner import malware
    html = ('<html><body><script>eval(atob("ZG9jdW1lbnQ="))</script>'
            '<div style="display:none"><a href="https://x.example/cheap-viagra">cheap viagra</a></div>'
            '<iframe src="https://evil.example/" width="1" height="1"></iframe></body></html>')
    p = Page("https://shop.example/", "https://shop.example/", 200, {}, html, 1, 1, len(html), None,
             soup=BeautifulSoup(html, "html.parser"))
    ids = {h["id"] for h in malware.scan_page(p)}
    assert {"atob_eval", "hidden_spam_links", "hidden_iframe"} <= ids


# ------------------------------------------------------------------ UI / accessibility patches
def test_contrast_patch_meets_wcag():
    from isigma.agent import patches
    new = patches.fix_color("#9aa3b0", "#ffffff", 4.5)
    assert patches.contrast(patches._rgb(new), (255, 255, 255)) >= 4.5
    p = patches.build("a11y.color-contrast", None, {"targets": [
        {"sel": ".btn-text", "data": {"fgColor": "#9aa3b0", "bgColor": "#ffffff", "expectedContrastRatio": "4.5:1"}}]})
    assert p["id"] == "contrast" and ".btn-text" in p["css"] and "!important" in p["css"]


def test_overflow_patch_and_attach():
    from isigma.scanner import experience
    f = F.finding("ui.mobile_overflow", "ui", "Too wide", "high", "i", "a",
                  evidence=[{"selector": "div.row > input.submit", "width": 375}], owner="expert")
    experience.attach_patches([f])
    assert f["fix"]["playbook"] == "ui_patch" and "div.row > input.submit" in f["fix"]["params"]["css"]
    assert "@media (max-width: 767px)" in f["fix"]["params"]["css"]
    assert policy.decide(make_site("http://x"), f)["decision"] == "approval"  # visible change: always approved by a person


def test_unsafe_selector_is_rejected():
    from isigma.agent import patches
    assert patches.build("ui.mobile_overflow", [{"selector": "a{} body{display:none"}]) is None


def test_ui_patch_fix_loop_and_preview(mock_site, monkeypatch):
    url, state = mock_site
    from isigma.agent import preview
    monkeypatch.setattr(fixer.asyncio, "sleep", _fast_sleep)
    s = make_site(url)
    f = F.finding("a11y.label", "accessibility", "Labels", "medium", "i", "a")
    from isigma.scanner import experience
    experience.attach_patches([f])
    pv = run(preview.preview(s, f))
    assert pv["mode"] == "live-preview" and state["preview"]["patch"]["id"] == "input_labels" and pv["explanation"]
    out = run(fixer.execute(s["id"], fixer.new_fix(s, f, policy.decide(s, f), "test")["id"]))
    assert out["status"] == "verified" and out["restore_point"]
    assert "input_labels" in state["s"]["patches"]
