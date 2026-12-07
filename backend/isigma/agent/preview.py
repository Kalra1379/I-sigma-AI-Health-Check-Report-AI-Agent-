"""Preview a fix before approving it, so you can see it will not break the site.

  live-preview   settings with a visible effect (lazy loading, SEO tags, script deferring, https
                 content, versions, emoji, security headers, indexing): the Connector applies the
                 change ONLY for requests carrying a private, 30-minute preview token. Visitors see
                 nothing. iSigma loads the key pages with and without the token, takes screenshots
                 on desktop and phone, and runs the same checks used after a real fix.
  staging        updates and code changes when a staging copy is connected: the change runs on
                 staging, is verified, then staging is restored.
  dry-run        everything else: exactly what will change, what is backed up, what is checked,
                 and how to undo it.
"""
from __future__ import annotations

from ..connector.client import ConnectorError, for_site, for_staging
from ..scanner.database import ITEMS as DB_ITEMS
from . import patches, policy, verifier

PREVIEWABLE = {"lazy_load_media", "seo_basics", "defer_js", "force_https_content", "hide_versions", "remove_emoji",
               "security_headers", "allow_indexing", "hide_errors", "enable_sitemap", "block_user_enumeration"}


def plan(playbook: str, params: dict) -> list[str]:
    steps = ["Take a restore point (backup of the files or settings that change)", policy.describe(playbook, params),
             "Clear all caches so visitors get the new version"]
    if playbook.startswith("db_"):
        steps[0] = ("Save every row that will be removed to a compressed backup file (restore point)" if playbook == "db_cleanup"
                    else "Take a restore point (what is needed to reverse the change)")
    if playbook in ("update_plugin", "update_theme", "update_core", "reinstall_plugin", "repair_core_file"):
        steps.append("Check the installed files against the official WordPress.org checksums (blocks tampered packages)")
    steps += ["Load the home page and key pages: status, PHP errors, title, CSS/JS, JavaScript errors, images, phone layout, speed",
              "Keep the change only if every check passes; otherwise roll back automatically and write a diagnosis"]
    return steps


def details(playbook: str, params: dict) -> list[str]:
    p = params or {}
    if playbook == "update_plugin":
        return [f"Plugin {p.get('slug')}: {p.get('from', '?')} → {p.get('to', 'latest')} ({p.get('bump', '?')} update)",
                f"Changelog: https://wordpress.org/plugins/{p.get('slug')}/#developers",
                "Payment / login plugin: tested and approved by a person" if p.get("sensitive") else "Regular plugin"]
    if playbook == "update_theme":
        return [f"Theme {p.get('slug')}: {p.get('from', '?')} → {p.get('to', 'latest')}"]
    if playbook == "update_core":
        return [f"WordPress → {p.get('version')} ({p.get('bump')} release)",
                "Core updates cannot be undone from a restore point: take a host backup first for major versions"]
    if playbook in ("delete_plugin", "delete_theme"):
        return ["The component is inactive, so visitors see no change", "The whole folder is backed up and can be restored in one click"]
    if playbook == "quarantine_file":
        return [f"File: {p.get('path')}", "The file is moved to a private quarantine folder, not deleted, and can be restored"]
    if playbook == "repair_core_file":
        return [f"File: {p.get('path')}", "Downloaded from WordPress.org and verified against the official checksum before replacing"]
    if playbook == "reinstall_plugin":
        return [f"Plugin {p.get('slug')} {p.get('version', '')}: the same version is reinstalled from WordPress.org",
                "Settings stay in the database; only the code files are replaced"]
    if playbook == "db_cleanup":
        counts = p.get("counts") or {}
        lines = [f"{DB_ITEMS[k][0]}: {counts.get(k, '?'):,} rows. {DB_ITEMS[k][1]}" if isinstance(counts.get(k), int)
                 else f"{DB_ITEMS[k][0]}. {DB_ITEMS[k][1]}" for k in p.get("items") or [] if k in DB_ITEMS]
        if "revisions" in (p.get("items") or []):
            lines.append(f"The newest {p.get('keep_revisions', 3)} revisions of every page and post are kept")
        lines += ["Before deleting, every row is saved to a compressed file in the private backup folder (restore point): "
                  "Undo puts every row back exactly as it was",
                  "At most 5,000 rows per item and 30 MB of backup per run; anything left is cleaned on the next run",
                  "Pages, published posts, users, orders and settings are never touched"]
        return lines
    if playbook == "db_optimize_tables":
        return ["Tables: " + ", ".join(p.get("tables") or []),
                "OPTIMIZE TABLE rebuilds each table without the gaps left by deleted rows; the data does not change",
                "Tables over 500 MB are skipped (ask the host to rebuild them during a quiet hour)"]
    if playbook == "db_autoload_off":
        return ["Settings: " + ", ".join(p.get("options") or []),
                "Only the 'autoload' flag changes: the values stay, and plugins still read them when they need them",
                "Core WordPress settings, widgets and theme settings are refused by the Connector",
                "Restore point keeps the previous autoload flags"]
    if playbook == "db_archive_tables":
        return ["Tables: " + ", ".join(p.get("tables") or []),
                "Only tables of plugins that are no longer installed, and that nothing wrote to in the last 30 days, can be archived",
                "Each table is renamed with the prefix isg_arch_ (nothing is deleted); Undo renames it back",
                "If you reinstall the plugin later, undo this first so it finds its data"]
    if playbook == "db_convert_innodb":
        return ["Tables: " + ", ".join(p.get("tables") or []),
                "ALTER TABLE … ENGINE=InnoDB (row-level locking, crash-safe); tables over 500 MB are skipped",
                "Undo converts them back to MyISAM"]
    if playbook == "optimize_images":
        return [f"Up to {p.get('limit', 20)} of the largest JPEG/PNG originals in the media library",
                f"Scaled down to at most {p.get('max_px', 2048)} px on the long side and recompressed at quality {p.get('quality', 82)} "
                "with WordPress's own image editor (GD or Imagick on your server)",
                "Each original is copied to the private backup folder first; a result that is not at least 5% smaller is discarded",
                "Thumbnails and page links stay the same; Undo puts every original back"]
    if playbook == "ui_patch":
        lines = [p.get("label", "")]
        if p.get("apply_to") == "native":
            lines += ["Where it is written: " + w for w in patches.where(p)]
            for el in p.get("elementor") or []:
                lines.append(f"Elementor element {el['id']} ({el['widget']}): {el['key'].replace('_', ' ')} {el.get('was') or ''} → {el['color']}")
            if p.get("css_rest") if "css_rest" in p else p.get("css"):
                lines.append("CSS: " + (p.get("css_rest") if "css_rest" in p else p["css"]))
            if p.get("targets"):
                lines.append(f"Scope: {len(p['targets'])} exact element selector(s); checked on every key page before applying")
            lines.append("Theme template and plugin files are not edited; Undo removes exactly this change")
        else:
            if p.get("css"):
                lines.append("CSS added after the theme's styles: " + p["css"])
            if p.get("a11y"):
                lines.append("Markup fixes: " + ", ".join(x.replace("_", " ") for x in p["a11y"]))
            lines.append("Theme and page-builder files are not edited; remove it any time from the restore point")
        if p.get("refined_by") == "claude":
            lines.append("Reviewed by Claude: " + p.get("note", ""))
        return lines
    if playbook == "toggle":
        return [policy.TOGGLES.get(p.get("setting"), ("", p.get("setting")))[1] + (" (on)" if p.get("value") else " (off)"),
                "Fully reversible from the restore point"]
    return [policy.describe(playbook, params)]


def _shots(snap: dict) -> dict:
    b = (snap or {}).get("browser") or {}
    return {"desktop": b.get("screenshot_desktop"), "mobile": b.get("screenshot_mobile")}


async def preview(site: dict, finding: dict) -> dict:
    fix = finding.get("fix") or {}
    pb, params = fix.get("playbook"), fix.get("params", {})
    d = policy.decide(site, finding)
    out = {"finding_id": finding["id"], "title": finding["title"], "change": policy.describe(pb, params),
           "explanation": patches.explain(finding, params) if pb == "ui_patch" else
           f"{finding.get('impact', '')} I will: {policy.describe(pb, params).lower()}. A restore point is taken first, "
           "the result is checked on your key pages, and the change is rolled back automatically if anything breaks.",
           "tier": d["tier"], "decision": d["decision"], "reason": d["reason"], "plan": plan(pb, params),
           "details": details(pb, params), "mode": "dry-run"}
    conn = for_site(site)
    if conn is None:
        out["note"] = "Connect WordPress to see a live preview."
        return out

    if (pb == "toggle" and params.get("setting") in PREVIEWABLE) or pb == "ui_patch":
        try:
            body = {"patch": params} if pb == "ui_patch" else {"setting": params["setting"], "value": params.get("value", True)}
            tok = await conn.call("preview", body)
        except ConnectorError as e:
            out["note"] = f"Live preview unavailable: {e}"
            return out
        tag = f"pv-{finding['id'][:30].replace('.', '-')}"
        before = await verifier.snapshot(site, tag=tag + "-before")
        after = await verifier.snapshot(site, tag=tag + "-after", query=f"isigma_preview={tok['token']}")
        checks = verifier.compare(before, after)
        if pb == "ui_patch":
            sc = await patches.scope_check(site, params)
            if sc:
                checks.insert(0, sc)
        out.update(mode="live-preview", before=_shots(before), after=_shots(after), checks=checks,
                   passed=verifier.passed(checks),
                   preview_url=f"{site['url'].rstrip('/')}/?isigma_preview={tok['token']}",
                   note="Only you can see this preview link; it expires in 30 minutes. Visitors see the site unchanged.")
        return out

    stg = for_staging(site)
    if pb == "db_cleanup":  # fresh numbers straight from the database, not from the last health check
        try:
            a = await conn.call("db-analyze", {"keep_revisions": params.get("keep_revisions", 3)})
            now = {k: v for k, v in (a.get("cleanup") or {}).items() if k in (params.get("items") or [])}
            fresh = {**params, "counts": {k: int(v or 0) for k, v in now.items()}}
            out["details"] = details(pb, fresh)
            out["change"] = policy.describe(pb, fresh)
            out["database"] = {"size_mb": a.get("size_mb"), "counts": fresh["counts"]}
        except ConnectorError as e:
            out["details"].append(f"Live counts unavailable: {e}")
    if stg and pb in ("update_plugin", "update_theme", "reinstall_plugin", "repair_core_file", "quarantine_file", "deactivate_plugin",
                      "db_archive_tables", "db_convert_innodb"):
        ssite = {**site, "url": site["staging"]["url"]}
        before = await verifier.snapshot(ssite, tag=f"pv-stg-{finding['id'][:20]}-before")
        try:
            r = await stg.execute(pb, params)
        except ConnectorError as e:
            out["note"] = f"Staging preview failed: {e}"
            return out
        if not r.get("ok"):
            out.update(mode="staging", passed=False, note=f"Staging refused the change: {r.get('message')}")
            return out
        await stg.execute("clear_cache", {})
        after = await verifier.snapshot(ssite, tag=f"pv-stg-{finding['id'][:20]}-after")
        checks = verifier.compare(before, after)
        if r.get("restore_point"):
            await stg.rollback(r["restore_point"])  # leave staging as it was
        out.update(mode="staging", before=_shots(before), after=_shots(after), checks=checks,
                   passed=verifier.passed(checks), note="Tested on your staging copy, then staging was restored.")
        return out

    out["note"] = ("Images look the same; they load faster." if pb == "optimize_images" else
                   "No visual change for visitors." if pb in ("delete_plugin", "delete_theme", "cleanup_database")
                   or pb.startswith("db_")
                   else "Connect a staging copy (Connect WordPress → staging) to see a visual preview of updates. "
                        "The live change is still verified and rolled back automatically if anything breaks.")
    return out
