"""Native, scoped design fixes; plugin integrations (Wordfence, images); live fix progress."""
from __future__ import annotations

from isigma import db
from isigma.agent import fixer, patches, policy
from isigma.connector.client import Connector
from isigma.scanner import integrations, render
from isigma.scanner import findings as F
from tests.test_agent import KEY, _fast_sleep, make_site, mock_site, run  # noqa: F401  (fixture)


def _contrast_targets():
    d = {"fgColor": "#999999", "bgColor": "#ffffff", "expectedContrastRatio": "4.5:1"}
    return [
        {"sel": ".elementor-element-3f2a1b9 > .elementor-widget-container > h2", "el": "3f2a1b9", "widget": "heading.default",
         "heading": True, "button": False, "inline_color": False, "data": d},
        {"sel": "#footer > p:nth-of-type(2)", "el": None, "widget": None, "data": d},
    ]


def test_contrast_fix_goes_into_elementor_element_and_additional_css():
    p = patches.build("a11y.color-contrast", None, {"targets": _contrast_targets()})
    assert p["apply_to"] == "native"
    (el,) = p["elementor"]
    assert el["id"] == "3f2a1b9" and el["key"] == "title_color" and el["color"].startswith("#")
    # the Elementor element is fixed in Elementor itself, so its CSS is not also written to Additional CSS
    assert "elementor-element-3f2a1b9" not in p["css_rest"] and "#footer" in p["css_rest"]
    # the live preview still shows both
    assert "elementor-element-3f2a1b9" in p["css"] and len(p["targets"]) == 2
    assert any("Elementor" in w for w in patches.where(p)) and any("Additional CSS" in w for w in patches.where(p))


def test_text_with_inline_colour_is_not_changed_in_elementor():
    t = _contrast_targets()[0] | {"widget": "text-editor.default", "heading": False, "inline_color": True}
    p = patches.build("a11y.color-contrast", None, {"targets": [t]})
    assert p["elementor"] == [] and t["sel"] in p["css_rest"]


def test_phone_fixes_never_use_site_wide_rules():
    p = patches.build("ui.mobile_overflow", [{"selector": "#hero > div.wide"}], {})
    assert "input, select, textarea" not in p["css"] and p["targets"] == ["#hero > div.wide"]
    assert patches.build("ui.small_text", None, {}) is None  # no exact elements → no site-wide font change
    st = patches.build("ui.small_text", [{"selector": "footer > p:nth-of-type(1)"}], {})
    assert "body p" not in st["css"] and "footer > p:nth-of-type(1)" in st["css"]


def test_scope_check_blocks_selectors_that_reach_other_elements(monkeypatch):
    site = {"url": "https://example.com", "key_pages": ["/contact"]}

    async def wide(urls, sels):
        return {urls[0]: [1, 1], urls[1]: [1, 4]}

    monkeypatch.setattr(render, "count_matches", wide)
    r = run(patches.scope_check(site, {"targets": ["#a", ".b"]}))
    assert r["ok"] is False and "reaches 4 elements on /contact" in r["result"]

    async def narrow(urls, sels):
        return {u: [1, 0] for u in urls}

    monkeypatch.setattr(render, "count_matches", narrow)
    assert run(patches.scope_check(site, {"targets": ["#a", ".b"]}))["ok"] is True


def test_fix_with_too_wide_scope_is_not_applied(mock_site, monkeypatch):
    url, state = mock_site
    monkeypatch.setattr(fixer.asyncio, "sleep", _fast_sleep)

    async def wide(urls, sels):
        return {u: [3] for u in urls}

    monkeypatch.setattr(render, "count_matches", wide)
    s = make_site(url)
    p = patches.build("ui.mobile_overflow", [{"selector": "div.card"}], {})
    f = F.finding("ui.mobile_overflow", "ui", "Too wide", "medium", "i", "a", playbook="ui_patch", params=p)
    fx = fixer.new_fix(s, f, policy.decide(s, f), "test")
    out = run(fixer.execute(s["id"], fx["id"]))
    assert out["status"] == "blocked" and "patches" not in state["s"]
    assert out["progress"] == 100 and out["stage"] == "done"


def test_progress_is_recorded_while_a_fix_runs(mock_site, monkeypatch):
    url, state = mock_site
    monkeypatch.setattr(fixer.asyncio, "sleep", _fast_sleep)
    seen = []
    real_put = db.put

    def spy(col, doc):
        if col == "fixes" and doc.get("progress") is not None:
            seen.append((doc["progress"], doc.get("stage")))
        return real_put(col, doc)

    monkeypatch.setattr(fixer.db, "put", spy)
    s = make_site(url)
    f = F.finding("upd.plugin.good-plugin", "updates", "Update good-plugin", "low", "i", "a",
                  playbook="update_plugin", params={"slug": "good-plugin", "bump": "patch"})
    fx = fixer.new_fix(s, f, policy.decide(s, f), "test")
    out = run(fixer.execute(s["id"], fx["id"]))
    assert out["status"] == "verified"
    stages = [st for _, st in seen]
    for st in ("start", "baseline", "apply", "restore", "cache", "verify", "done"):
        assert st in stages, stages
    pcts = [p for p, _ in seen]
    assert pcts == sorted(pcts) and pcts[-1] == 100


def test_wordfence_issues_and_oversized_images_from_the_connector(mock_site, monkeypatch):
    url, state = mock_site
    monkeypatch.setattr(fixer.asyncio, "sleep", _fast_sleep)
    info = run(integrations.fetch(Connector(url, KEY)))
    fs = {f["id"]: f for f in integrations.findings(info)}
    wf = fs["sec.wordfence_issues"]
    assert wf["severity"] == "high" and "Modified plugin file" in wf["detail"] and wf["fix"] is None
    img = fs["perf.oversized_images"]
    assert img["fix"]["playbook"] == "optimize_images" and img["fix"]["params"]["ids"] == [10, 11, 12, 13, 14]
    s = make_site(url, "approve")
    d = policy.decide(s, img)
    assert d["decision"] == "approval" and d["tier"] == "L2"
    fx = fixer.new_fix(s, img, d, "test")
    out = run(fixer.execute(s["id"], fx["id"]))
    assert out["status"] == "verified" and state["s"]["images"] == [] and out["restore_point"]


def test_old_connector_without_integrations_is_fine():
    class Old:
        async def call(self, route, payload=None):
            from isigma.connector.client import ConnectorError
            raise ConnectorError("rest_no_route")
    assert run(integrations.fetch(Old())) is None and integrations.findings(None) == []


def test_handshake_checks_the_connection_live(mock_site):
    from fastapi.testclient import TestClient
    from isigma import main
    url, _ = mock_site
    s = make_site(url)
    c = TestClient(main.app)
    h = c.post(f"/api/sites/{s['id']}/handshake").json()
    assert h["connected"] and h["ok"] and h["writes_allowed"] and h["plugin_version"]
    s2 = make_site(url)
    s2["connector"] = {}
    db.put("sites", s2)
    h2 = c.post(f"/api/sites/{s2['id']}/handshake").json()
    assert not h2["ok"] and not h2["connected"]
