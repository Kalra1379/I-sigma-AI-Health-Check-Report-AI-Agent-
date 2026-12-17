"""What the agent remembers between health checks, so it behaves like a careful engineer and not a script:

  resolutions     issues a person marked as a false positive, an accepted risk or fixed manually. They leave the
                  score and the Fix center but stay listed. A malware file marked safe is flagged again if it
                  changes; an issue marked fixed manually is reopened if the next health check still finds it.
  last attempts   a fix that just failed or was rolled back is not retried by Autopilot for 7 days. The Fix
                  center shows why it failed and what unblocks it (licence, PHP version, file permissions…).
  approval inbox  approvals the latest health check no longer needs, and duplicates of the same change,
                  are closed automatically ("No longer needed") so the inbox only holds real decisions.
"""
from __future__ import annotations

import json
import re
import time

from .. import db

RETRY_AFTER = 7 * 86400
RESOLUTIONS = {"false_positive": "False positive", "accepted": "Accepted risk", "fixed_manually": "Fixed manually"}


def key(fix: dict) -> str:
    """One change = one playbook with the same parameters (several findings can share it)."""
    return json.dumps([fix.get("playbook"), fix.get("params", {})], sort_keys=True)


def fingerprint(finding: dict) -> str | None:
    ev = finding.get("evidence")
    return ev.get("sha256") if isinstance(ev, dict) and ev.get("sha256") else None


def resolution(site: dict | None, finding: dict) -> dict | None:
    r = ((site or {}).get("resolutions") or {}).get(finding["id"])
    if not r:
        return None
    fp = fingerprint(finding)
    if r.get("fingerprint") and fp and r["fingerprint"] != fp:
        return None  # the file changed since it was marked safe: look at it again
    return r


def recheck_manual(site_id: str, scan: dict) -> dict | None:
    """After a health check: an issue a person marked "fixed manually" is confirmed when the check no longer
    finds it, and reopened (with a note in the Fix center) when it is still there. Returns the fresh site."""
    site = db.get("sites", site_id)
    if not site or not scan.get("reachable", True) or not scan.get("findings"):
        return site
    started = scan.get("started") or scan.get("created") or time.time()
    found = {f["id"]: f for f in scan["findings"]}
    res, again = site.get("resolutions") or {}, site.get("manual_rechecks") or {}
    changed = False
    for fid, r in list(res.items()):
        if r.get("status") != "fixed_manually" or r.get("time", 0) >= started:
            continue  # marked while this check was already running: the next check decides
        if fid in found:
            res.pop(fid)
            again[fid] = {"title": r.get("title") or found[fid]["title"], "marked": r.get("time"), "time": time.time()}
            db.log_event(site_id, f"Still found after being marked as fixed manually: {found[fid]['title']}. It is open again.", "warn")
        elif not r.get("confirmed"):
            r["confirmed"] = time.time()
            db.log_event(site_id, f"Manual fix confirmed by the health check: {r.get('title', fid)}", "ok")
        else:
            continue
        changed = True
    for fid in list(again):
        if fid not in found:
            again.pop(fid)  # gone now: nothing left to warn about
            changed = True
    if changed:
        site["resolutions"], site["manual_rechecks"] = res, again
        db.put("sites", site)
    return site


HINTS = [
    (r"package not available|download failed|could not download", "WordPress could not download the update file. For a paid plugin this almost always means its licence is not active on this site: activate the licence in the plugin's settings (or update it from the vendor's website), then press Retry, or update it by hand and press Mark as fixed manually."),
    (r"no update is available for", "WordPress did not offer this update (often the new version needs a newer PHP or WordPress). Update the iSigma Connector to the latest version and press Retry: it then reports the exact reason."),
    (r"unauthori[sz]ed|licen[cs]e|not on wordpress\.org", "The plugin's licence is not active on this site. Activate it in the plugin's settings in WordPress (for example Elementor → License), then press Retry."),
    (r"needs php", "Upgrade PHP in the hosting panel (Hostinger: Advanced → PHP Configuration), then press Retry."),
    (r"needs wordpress", "Update WordPress first, then press Retry."),
    (r"blocks updates|disallow_file_mods", "Something on the site blocks updates for this plugin (an update manager or DISALLOW_FILE_MODS in wp-config.php). Remove the block, then press Retry."),
    (r"already the latest", "Nothing to do: run a health check to refresh the list."),
    (r"cannot write files|filesystem method|no write permission|disk full", "WordPress cannot write files on this server. Ask the host to allow direct file writes (or free disk space), then press Retry."),
    (r"switched off", "Tick “Allow iSigma to apply fixes” in WordPress → Settings → iSigma Connector, then press Retry."),
    (r"older than this feature", "Update the iSigma Connector plugin (Connect WordPress → download the zip → upload with “Replace current with uploaded”)."),
    (r"phone speed", "The page was slower right after the change, often a temporary slowdown of the server. Press Retry at a quiet time."),
    (r"cannot reach|unreachable|timeout", "The site could not be reached during the fix. Check that it is up, then press Retry."),
    (r"layout|javascript errors|broken images|loads|title", "The change made a visible difference on your pages, so it was undone. An expert should look at it before trying again."),
]


def hint(message: str) -> str:
    m = (message or "").lower()
    return next((h for pat, h in HINTS if re.search(pat, m)), "Open the receipt to see each step, then press Retry or ask the agent.")


def _why(fx: dict) -> str:
    bad = [s for s in fx.get("timeline", []) if s.get("kind") == "bad"]
    if fx["status"] == "rolled_back":
        failed = [c for c in fx.get("checks", []) if not c.get("ok")]
        if failed:
            return "; ".join(f"{c['name']}: {c['result']}" for c in failed)
    return (bad[0].get("detail") or bad[0].get("title")) if bad else fx["status"]


def last_attempts(site_id: str) -> dict[str, dict]:
    """Newest fix per change key, within the retry window."""
    out: dict[str, dict] = {}
    for fx in db.find("fixes", site_id, limit=400):  # newest first
        k = key(fx)
        if k not in out and time.time() - (fx.get("finished") or fx["created"]) < RETRY_AFTER:
            out[k] = fx
    return out


def attempt_info(fx: dict | None) -> dict | None:
    """Only for attempts that did not work: what happened and what unblocks it."""
    if not fx or fx["status"] not in ("failed", "rolled_back", "blocked"):
        return None
    why = _why(fx)
    return {"status": fx["status"], "fix_id": fx["id"], "time": fx.get("finished") or fx["created"],
            "message": why[:300], "hint": hint(why)}


def supersede_stale(site: dict, scan: dict) -> int:
    """Close approvals that are no longer needed, so approving never runs a change nobody needs."""
    if not scan.get("reachable") or not scan.get("findings"):
        return 0
    if (site.get("connector") or {}).get("key") and not (scan.get("sources") or {}).get("connector"):
        return 0  # the inside view failed this time: we cannot tell what is still needed
    inside_done = ((scan.get("malware") or {}).get("inside") or {}).get("status") == "done"
    db_ok = (((scan.get("database") or {}).get("inside")) or {}).get("ok")
    current, resolved = set(), set()
    for f in scan["findings"]:
        if f.get("fix"):
            (resolved if resolution(site, f) else current).add(key(f["fix"]))
    waiting = [f for f in db.find("fixes", site["id"], limit=500) if f["status"] == "awaiting_approval"]
    waiting.sort(key=lambda f: -f["created"])
    seen, n = set(), 0
    for fx in waiting:
        k = key(fx)
        if fx["playbook"] == "rollback" or fx["finding_id"].startswith(("incident.", "setting.", "dbsel.")):
            continue  # asked for directly by a person or by incident response: keep
        if fx["playbook"] in ("quarantine_file", "repair_core_file", "reinstall_plugin") and not inside_done:
            continue
        if fx["playbook"].startswith("db_") and not db_ok:
            continue
        reason = ("A newer request for the same change is already waiting" if k in seen else
                  "Marked as resolved" if k in resolved else
                  "The latest health check no longer finds this issue" if k not in current else None)
        seen.add(k)
        if reason:
            fx["status"] = "superseded"
            fx["superseded_reason"] = reason
            fx["timeline"].append({"t": time.time(), "time": time.strftime("%H:%M:%S"), "title": "No longer needed",
                                   "detail": reason + ". Nothing was changed.", "kind": "info"})
            db.put("fixes", fx)
            n += 1
    return n
