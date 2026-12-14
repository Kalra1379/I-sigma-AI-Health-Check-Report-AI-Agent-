"""Policy engine: deterministic rules decide what the agent may do. Rules always win
over the AI.

Risk tiers per playbook:
  L1  low risk, reversible            → runs automatically on Autopilot sites
  L2  higher risk (major versions,    → always waits for a person to approve
      payment/login plugins, SEO visibility, script order)
  L3  human expert work               → never automated (malware, custom code, PHP upgrades)

Site autonomy (set per site):
  report     the agent only reports and recommends
  approve    every fix waits for approval
  autopilot  L1 fixes run on their own, L2 fixes wait for approval
"""
from __future__ import annotations

AUTONOMY = {
    "report": "Report only — the agent finds and explains, you decide",
    "approve": "Approve every fix — nothing changes without your OK",
    "autopilot": "Safe autopilot — low-risk, reversible fixes run on their own; the rest wait for you",
}

# Settings the Connector can switch on and off. Each is reversible from its restore point.
TOGGLES = {
    "security_headers": ("L1", "Add browser security headers"),
    "disable_xmlrpc": ("L1", "Turn off XML-RPC"),
    "block_user_enumeration": ("L1", "Hide usernames from the public"),
    "hide_versions": ("L1", "Hide software version numbers"),
    "disable_file_editor": ("L1", "Turn off the dashboard code editor"),
    "hide_errors": ("L1", "Hide PHP errors from visitors"),
    "safe_default_role": ("L1", "Set the default new-user role to Subscriber"),
    "force_https_content": ("L1", "Load the site's own files over https"),
    "force_https_redirect": ("L1", "Redirect http:// to https://"),
    "block_directory_listing": ("L1", "Turn off folder browsing"),
    "lazy_load_media": ("L1", "Lazy-load images and iframes below the fold"),
    "browser_cache": ("L1", "Add browser caching for static files"),
    "gzip": ("L1", "Turn on compression"),
    "remove_emoji": ("L1", "Remove the WordPress emoji script"),
    "seo_basics": ("L1", "Add meta descriptions, canonical and social tags"),
    "enable_sitemap": ("L1", "Turn on the XML sitemap"),
    "defer_js": ("L2", "Defer non-critical scripts"),
    "limit_login": ("L1", "Block password guessing (lock an IP after 5 failed logins)"),
    "firewall": ("L2", "Turn on the web application firewall"),
    "block_php_uploads": ("L1", "Stop PHP from running in the uploads folder"),
    "allow_indexing": ("L2", "Let search engines index the site"),
}

PLAYBOOKS = {
    "update_plugin": "Update a plugin",
    "update_theme": "Update a theme",
    "update_core": "Update WordPress",
    "delete_plugin": "Remove an unused plugin",
    "delete_theme": "Remove an unused theme",
    "deactivate_plugin": "Deactivate a plugin",
    "toggle": "Change a site setting",
    "clear_cache": "Clear all caches",
    "cleanup_database": "Clean expired temporary data",
    "delete_file": "Quarantine an exposed file",
    "fill_missing_alt": "Add missing image descriptions",
    "rollback": "Restore a previous version",
    "quarantine_file": "Quarantine a malicious file",
    "repair_core_file": "Replace a modified core file with the official copy",
    "reinstall_plugin": "Reinstall a plugin from the official release",
    "ui_patch": "Apply a reversible design / accessibility patch",
    "db_cleanup": "Clean the database (every removed row is backed up)",
    "db_optimize_tables": "Optimize database tables",
    "db_autoload_off": "Stop large settings from loading on every page",
    "db_archive_tables": "Archive tables left by removed plugins",
    "db_convert_innodb": "Convert MyISAM tables to InnoDB",
    "optimize_images": "Optimize oversized images (originals backed up)",
}
# Database changes that alter table structure: always approved by a person.
DB_STRUCTURE = {"db_archive_tables", "db_convert_innodb"}
# Malware cleanup touches code: always tested and approved by a person (L2), never fully automatic.
CLEANUP = {"quarantine_file", "repair_core_file", "reinstall_plugin"}


def tier(playbook: str, params: dict) -> str:
    p = params or {}
    if playbook in ("update_plugin", "update_theme"):
        if p.get("bump") == "major" or p.get("sensitive"):
            return "L2"
        return "L1"
    if playbook == "update_core":
        return "L1" if p.get("bump") == "patch" else "L2"
    if playbook == "toggle":
        return TOGGLES.get(p.get("setting"), ("L2", ""))[0]
    if playbook == "deactivate_plugin" or playbook in CLEANUP or playbook in DB_STRUCTURE or playbook in ("ui_patch", "optimize_images"):
        return "L2"
    if playbook in PLAYBOOKS:
        return "L1"
    return "L3"


def decide(site: dict, finding: dict) -> dict:
    """Returns {"decision": auto|approval|report|human|manual, "tier", "reason"}."""
    fix = finding.get("fix")
    if not fix or not fix.get("playbook"):
        who = finding.get("owner", "you")
        return {"decision": "human" if who == "expert" else "manual", "tier": "L3",
                "reason": "Needs a person: " + ("our expert team" if who == "expert" else "you (e.g. DNS or hosting panel)")}
    t = tier(fix["playbook"], fix.get("params", {}))
    if fix.get("needs_connector", True) and not (site.get("connector") or {}).get("key"):
        return {"decision": "report", "tier": t, "reason": "Install the iSigma Connector so the agent can fix this"}
    mode = site.get("autonomy", "approve")
    if not (site.get("connector") or {}).get("writes_allowed", True):
        return {"decision": "report", "tier": t, "reason": "Fixes are switched off in the plugin settings"}
    if mode == "report":
        return {"decision": "approval", "tier": t, "reason": "Report-only site: you can still approve fixes one by one"}
    if t == "L1" and mode == "autopilot":
        return {"decision": "auto", "tier": t, "reason": "Low risk and reversible: runs automatically with a restore point"}
    if t == "L3":
        return {"decision": "human", "tier": t, "reason": "Expert work, never automated"}
    reason = ("Higher risk (major version, payment/login plugin or visibility change): tested, then waits for you"
              if t == "L2" else "This site is set to approve every fix")
    return {"decision": "approval", "tier": t, "reason": reason}


def describe(playbook: str, params: dict) -> str:
    p = params or {}
    if playbook == "update_plugin":
        return f"Update plugin {p.get('slug')} {p.get('from', '')} → {p.get('to', 'latest')}".strip()
    if playbook == "update_theme":
        return f"Update theme {p.get('slug')} {p.get('from', '')} → {p.get('to', 'latest')}"
    if playbook == "update_core":
        return f"Update WordPress to {p.get('version', 'latest')}"
    if playbook == "delete_plugin":
        return f"Back up and delete unused plugin {p.get('slug')}"
    if playbook == "delete_theme":
        return f"Back up and delete unused theme {p.get('slug')}"
    if playbook == "deactivate_plugin":
        return f"Deactivate plugin {p.get('slug')}"
    if playbook == "toggle":
        return TOGGLES.get(p.get("setting"), ("", p.get("setting")))[1]
    if playbook == "delete_file":
        return f"Move {p.get('file')} to quarantine"
    if playbook == "rollback":
        return f"Restore {p.get('label') or p.get('restore_point')}"
    if playbook == "ui_patch":
        return p.get("label") or "Apply a design / accessibility patch"
    if playbook == "db_cleanup":
        n = sum((p.get("counts") or {}).values())
        return f"Clean the database: remove {n:,} unneeded rows (backed up first)" if n else "Clean the database (backed up first)"
    if playbook == "db_optimize_tables":
        return f"Optimize {len(p.get('tables') or [])} database tables" + (f" (reclaim ~{p['mb']} MB)" if p.get("mb") else "")
    if playbook == "db_autoload_off":
        return f"Stop {len(p.get('options') or [])} large settings from loading on every page"
    if playbook == "db_archive_tables":
        return f"Archive {len(p.get('tables') or [])} tables left by removed plugins (rename, nothing deleted)"
    if playbook == "db_convert_innodb":
        return f"Convert {len(p.get('tables') or [])} tables from MyISAM to InnoDB"
    if playbook == "optimize_images":
        return f"Optimize {p.get('count') or len(p.get('ids') or []) or 'the largest'} oversized images (max {p.get('max_px', 2048)} px, originals backed up)"
    if playbook == "quarantine_file":
        return f"Move {p.get('path')} to quarantine"
    if playbook == "repair_core_file":
        return f"Replace {p.get('path')} with the official WordPress copy"
    if playbook == "reinstall_plugin":
        return f"Reinstall plugin {p.get('slug')} {p.get('version', '')} from WordPress.org"
    return PLAYBOOKS.get(playbook, playbook)
