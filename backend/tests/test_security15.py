"""Connector 1.5 security: v2 request signatures (method + query), new malware result types."""
from __future__ import annotations

import hashlib
import hmac

from isigma.connector.client import canonical_query, sign_v2
from isigma.scanner import malware
from tests.test_agent import run


def test_v2_signature_covers_method_and_query():
    body = b'{"a":1}'
    base = sign_v2("k" * 64, "POST", "status", {}, "1700000000", "ab" * 8, body)
    assert base != sign_v2("k" * 64, "GET", "status", {}, "1700000000", "ab" * 8, body)
    assert base != sign_v2("k" * 64, "POST", "status", {"x": "1"}, "1700000000", "ab" * 8, body)
    assert base != sign_v2("k" * 64, "POST", "execute", {}, "1700000000", "ab" * 8, body)
    # same message layout as the PHP plugin (ISigma_Auth::check_signature)
    msg = "\n".join(["v2", "POST", "status", "", "1700000000", "ab" * 8, hashlib.sha256(body).hexdigest()])
    assert base == hmac.new(b"k" * 64, msg.encode(), hashlib.sha256).hexdigest()


def test_canonical_query_matches_php_rawurlencode():
    assert canonical_query({"rest_route": "/isigma/v1/x"}) == ""
    assert canonical_query({"b": "2 3", "a": "x/y~"}) == "a=x%2Fy~&b=2%203"


class FakeConn:
    def __init__(self, results):
        self.results = results

    async def call(self, route, payload=None):
        return {"done": True, "results": self.results, "files_scanned": 10, "large_files": 1, "db_rows_checked": 40}


def test_new_inside_malware_results_become_findings():
    res = [
        {"type": "db_admin_hidden", "where": "user 9 “wpsupport”", "severity": "critical", "detail": "hidden"},
        {"type": "db_admin_new", "where": "user 12 “maria”", "severity": "high", "detail": "new"},
        {"type": "db_cron", "where": "scheduled task a8f3k2", "severity": "high", "detail": "carries code"},
        {"type": "db_postmeta", "where": "post 5 · _elementor_data", "severity": "high", "detail": "Elementor"},
        {"type": "signature", "path": "wp-config.php", "severity": "critical", "signature": "Includes a file whose name is hidden in octal / hex escapes (@include backdoor)", "sha256": "x"},
        {"type": "uploads_php", "path": "wp-content/uploads/2026/01/x.php", "severity": "high"},
        {"type": "scan_warning", "where": "wp-content", "severity": "low", "detail": "permissions"},
    ]
    out, info = run(malware.internal(FakeConn(res)))
    by = {f["evidence"]["type"] if isinstance(f.get("evidence"), dict) else f["id"]: f for f in out}
    assert by["db_admin_hidden"]["severity"] == "critical" and by["db_admin_hidden"]["fix"] is None
    assert "Elementor" in by["db_postmeta"]["title"] or "page-builder" in by["db_postmeta"]["title"]
    assert by["signature"]["fix"] is None  # wp-config.php is never quarantined automatically
    assert by["uploads_php"]["fix"]["playbook"] == "quarantine_file"
    lock = by["sec.block_php_uploads"]
    assert lock["fix"]["playbook"] == "toggle" and lock["fix"]["params"]["setting"] == "block_php_uploads"
    assert info["large_files"] == 1 and info["db_rows_checked"] == 40
