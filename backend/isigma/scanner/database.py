"""Database health and optimization, for WordPress and for other websites.

Three ways to look at a database, from the most to the least complete:

  1. WordPress + iSigma Connector (1.3.0+)   inside view through the signed `db-analyze` route:
     every table with size, rows, engine, reclaimable space and the plugin that owns it, clutter counts
     (revisions, drafts, trash, spam, expired transients, orphaned and duplicate metadata, oEmbed cache,
     old Action Scheduler logs, expired WooCommerce sessions), autoloaded options with their owner, and
     server settings. Every finding has an agent fix that runs through the normal loop:
     preview → restore point (every deleted row is saved first) → change → verify pages → keep or roll back.

  2. Any other site with database access (Joomla, Drupal, Magento, PrestaShop, Laravel, custom PHP…)
     a READ-ONLY MySQL / MariaDB connection (session set to READ ONLY, only SELECT / SHOW statements):
     table sizes, engines, reclaimable space, tables without a primary key, old character sets,
     platform-specific clutter (logs, sessions, caches, queues) and server settings (MySQLTuner-style).
     iSigma never writes to these databases: it gives the exact, platform-native way to clean each item.

  3. Any website from the outside
     compares how fast the server answers a cached page and a page that has to be built fresh
     (cache-busting query). A slow fresh page with a fast cached one points at the database or PHP.
"""
from __future__ import annotations

import asyncio
import re
import secrets
import time

from .findings import finding

# key: (label, why it is safe to remove, selected by default)
ITEMS = {
    "revisions": ("Old post revisions", "Earlier copies of edited pages and posts. The newest copies of every page are kept.", True),
    "auto_drafts": ("Auto-drafts", "Drafts WordPress creates automatically when the editor opens and that were never used (older than 7 days).", True),
    "trashed_posts": ("Posts and pages in the trash", "Items you deleted more than 7 days ago (with their comments and fields).", True),
    "spam_comments": ("Spam comments", "Comments already marked as spam.", True),
    "trashed_comments": ("Trashed comments", "Comments you already deleted.", True),
    "pingbacks": ("Pingbacks and trackbacks", "Automatic link notifications shown as comments. Off by default: some sites show them on purpose.", False),
    "expired_transients": ("Expired temporary data (transients)", "Cached data plugins stored with an expiry date that has passed.", True),
    "orphan_postmeta": ("Orphaned post data", "Custom fields of posts that no longer exist.", True),
    "orphan_commentmeta": ("Orphaned comment data", "Extra data of comments that no longer exist.", True),
    "orphan_termmeta": ("Orphaned category/tag data", "Extra data of categories and tags that no longer exist.", True),
    "orphan_usermeta": ("Orphaned user data", "Profile data of users that no longer exist.", True),
    "orphan_relationships": ("Orphaned category links", "Category and tag links pointing at posts that no longer exist.", True),
    "duplicate_postmeta": ("Duplicate post fields", "The same field with the same value saved twice on one post. Off by default: review first.", False),
    "oembed_cache": ("oEmbed cache", "Cached YouTube/Twitter embed code. WordPress rebuilds it automatically when needed.", True),
    "action_scheduler": ("Old background-task logs (Action Scheduler)", "Completed, failed or cancelled background tasks older than 30 days (WooCommerce and others).", True),
    "wc_sessions": ("Expired WooCommerce sessions", "Shopping-cart sessions of visitors that have already expired.", True),
}

GRADE = ((90, "A"), (80, "B"), (70, "C"), (60, "D"), (0, "F"))


def grade(score: int) -> str:
    return next(g for s, g in GRADE if score >= s)


def _n(x) -> int:
    return int(x or 0)


# ====================================================================== WordPress (Connector)
def wp_findings(a: dict) -> list[dict]:
    """Findings (with agent fixes) from the Connector's db-analyze result."""
    out: list[dict] = []
    if not a or not a.get("ok"):
        return out
    clean = {k: v for k, v in (a.get("cleanup") or {}).items() if k in ITEMS and v}
    chosen = [k for k, v in clean.items() if ITEMS[k][2] and v > 0]
    total = sum(clean[k] for k in chosen)
    if total >= 50:
        top = sorted(chosen, key=lambda k: -clean[k])
        parts = [f"{clean[k]:,} {ITEMS[k][0].lower()}" for k in top[:3]]
        sev = "medium" if total >= 5000 else "low"
        out.append(finding(
            "db.cleanup", "performance", f"Database clutter: {', '.join(parts)}" + (" and more" if len(top) > 3 else ""), sev,
            "Leftover rows make every query search through more data: slower pages, slower admin, bigger backups.",
            "Remove the clutter. Every removed row is saved in a restore point first, so the cleanup can be undone.",
            detail="; ".join(f"{ITEMS[k][0]}: {clean[k]:,}" for k in top),
            evidence=[{"item": k, "label": ITEMS[k][0], "count": clean[k]} for k in top],
            playbook="db_cleanup", params={"items": chosen, "keep_revisions": a.get("keep_revisions", 3),
                                           "counts": {k: clean[k] for k in chosen}},
            effort="2 minutes"))

    tables = a.get("tables") or []
    over = [t for t in tables if t.get("overhead_mb", 0) >= 1 and t["overhead_mb"] >= 0.1 * (t["data_mb"] + t["index_mb"])
            and (t["data_mb"] + t["index_mb"]) < 500]
    if sum(t["overhead_mb"] for t in over) >= 5:
        mb = round(sum(t["overhead_mb"] for t in over), 1)
        out.append(finding(
            "db.overhead", "performance", f"{mb} MB of unused space inside {len(over)} database table{'s' if len(over) != 1 else ''}", "low",
            "Deleted data leaves gaps; the tables stay bigger than needed and are slower to read and back up.",
            "Optimize these tables (the data is not changed).", detail=", ".join(t["name"] for t in over[:15]),
            playbook="db_optimize_tables", params={"tables": [t["name"] for t in over], "mb": mb}, effort="1 minute"))

    al = a.get("autoload") or {}
    safe = [o for o in al.get("top") or [] if o.get("safe")]
    pick = [o for o in safe if o.get("status") in ("leftover", "inactive") or o.get("kb", 0) >= 100]
    if al.get("total_kb", 0) >= 800 and pick:
        kb = round(sum(o["kb"] for o in pick))
        out.append(finding(
            "db.autoload", "performance", f"{al['total_kb']:,} KB of settings load on every page view", "medium" if al["total_kb"] >= 1500 else "low",
            "WordPress reads all 'autoloaded' settings before building any page. Above ~800 KB this slows down every request.",
            f"Stop {len(pick)} large setting{'s' if len(pick) != 1 else ''} ({kb:,} KB) from autoloading. They still load when their plugin asks for them.",
            detail=", ".join(f"{o['name']} ({o['kb']} KB, {o.get('owner') or 'unknown owner'}{', ' + o['status'] if o.get('status') in ('leftover', 'inactive') else ''})" for o in pick[:10]),
            evidence=pick, playbook="db_autoload_off", params={"options": [o["name"] for o in pick], "kb": kb}, effort="1 minute"))

    left = [t for t in tables if t.get("status") == "leftover"]
    if left:
        mb = round(sum(t["data_mb"] + t["index_mb"] for t in left), 1)
        out.append(finding(
            "db.leftover_tables", "performance", f"{len(left)} table{'s' if len(left) != 1 else ''} left behind by removed plugins ({mb} MB)", "low",
            "Plugins often leave their tables when they are deleted. They take space and slow down backups.",
            "Archive them: they are renamed (not deleted), so nothing is lost and they can be renamed back.",
            detail=", ".join(f"{t['name']} ({t['owner']})" for t in left[:15]),
            evidence=[{"table": t["name"], "owner": t["owner"], "mb": round(t["data_mb"] + t["index_mb"], 2)} for t in left],
            playbook="db_archive_tables", params={"tables": [t["name"] for t in left], "mb": mb}, effort="2 minutes"))

    myisam = [t for t in tables if t.get("engine") == "MyISAM" and t["data_mb"] < 500]
    if myisam:
        out.append(finding(
            "db.myisam", "performance", f"{len(myisam)} table{'s use' if len(myisam) != 1 else ' uses'} the old MyISAM engine", "low",
            "MyISAM locks the whole table on every write and can be damaged by a crash. InnoDB is the WordPress default.",
            "Convert them to InnoDB (reversible from the restore point).", detail=", ".join(t["name"] for t in myisam[:15]),
            playbook="db_convert_innodb", params={"tables": [t["name"] for t in myisam]}, effort="2 minutes"))

    out += server_findings(a.get("server") or {}, prefix="db")
    return out


def server_findings(srv: dict, prefix: str = "db") -> list[dict]:
    """MySQLTuner-style checks of the database server (needs the hosting company or a developer to change)."""
    out = []
    ver = srv.get("version") or ""
    m = re.match(r"(\d+)\.(\d+)", ver)
    if m:
        major, minor = int(m.group(1)), int(m.group(2))
        old = (major, minor) < (10, 6) if srv.get("type") == "MariaDB" else (major, minor) < (8, 0)
        if old:
            out.append(finding(
                f"{prefix}.server_old", "updates", f"Old database server: {srv.get('type', 'MySQL')} {ver}", "medium",
                "Older database versions are slower and no longer receive security fixes.",
                "Ask your host to move the site to " + ("MariaDB 10.11 or newer." if srv.get("type") == "MariaDB" else "MySQL 8.0 or newer (or MariaDB 10.11+)."),
                effort="hosting panel or support ticket", owner="you"))
    bp, data = srv.get("buffer_pool_mb"), srv.get("innodb_data_mb")
    if bp and data and data > 50 and bp < data * 0.8:
        out.append(finding(
            f"{prefix}.buffer_pool", "performance", f"Database memory ({bp} MB) is smaller than the data ({round(data)} MB)", "low",
            "When the data does not fit in the database's memory (InnoDB buffer pool), queries read from disk and slow down.",
            f"Ask the host (or set on a VPS) innodb_buffer_pool_size to at least {int(data * 1.2)} MB.",
            effort="hosting support", owner="you"))
    return out


def wp_summary(a: dict) -> dict:
    """Database health score (0-100) and headline numbers for the Database tab."""
    if not a or not a.get("ok"):
        return {}
    clean = {k: _n(v) for k, v in (a.get("cleanup") or {}).items() if k in ITEMS}
    clutter = sum(v for k, v in clean.items() if ITEMS[k][2])
    al = (a.get("autoload") or {}).get("total_kb", 0)
    tables = a.get("tables") or []
    pen = min(30, clutter // 500) + (15 if al >= 1500 else 8 if al >= 800 else 0) + min(10, int(a.get("overhead_mb", 0) // 10))
    pen += min(10, 3 * sum(1 for t in tables if t.get("status") == "leftover")) + min(10, 2 * sum(1 for t in tables if t.get("engine") == "MyISAM"))
    pen += sum(8 for f in server_findings(a.get("server") or {}))
    sc = max(0, 100 - pen)
    return {"score": sc, "grade": grade(sc), "clutter_rows": clutter, "size_mb": a.get("size_mb"),
            "overhead_mb": a.get("overhead_mb"), "autoload_kb": al, "tables": len(tables)}


# ====================================================================== other platforms (read-only SQL)
PLATFORMS = {
    # platform: (marker tables (suffixes, all must exist), clutter rules)
    "WordPress": (["options", "posts", "postmeta"], [
        ("posts", "Posts table (revisions, drafts, trash)", "Install the iSigma Connector: the agent then cleans revisions, drafts, trash and orphaned data with a restore point."),
    ]),
    "Joomla": (["extensions", "session", "content"], [
        ("session", "Sessions", "System → Global Configuration → System → Session: use the 'Database' handler with a short lifetime; expired rows are removed by the Session GC task (Joomla 4+)."),
        ("action_logs", "User action logs", "Users → User Actions Log → Options: set 'Days to delete logs after' (for example 90)."),
        ("redirect_links", "404 redirect log", "Components → Redirects: purge unpublished links, or turn off 'Collect URLs'."),
        ("finder_logging", "Smart Search logs", "Components → Smart Search → Options: turn off gathering statistics, then Clear Index."),
    ]),
    "Drupal": (["config", "key_value", "router"], [
        ("watchdog", "Recent log messages (dblog)", "Reports → Logging and errors: set 'Database log messages to keep' to 1000, or switch to syslog."),
        ("cache_", "Cache tables", "Run `drush cr` (rebuild caches). Consider Redis or Memcache for cache bins."),
        ("sessions", "Sessions", "Lower session.gc_maxlifetime in services.yml / php.ini so expired sessions are collected."),
        ("queue", "Queue", "Run `drush queue:list` and `drush queue:run <name>` for stuck queues."),
    ]),
    "Magento": (["core_config_data", "catalog_product_entity", "store"], [
        ("customer_visitor", "Visitor log", "Stores → Configuration → Advanced → System → Customer visitor: enable log cleaning (e.g. 30 days)."),
        ("report_event", "Report events", "Disable unused reports (Stores → Configuration → General → Reports) and truncate report_event after a backup."),
        ("report_viewed_product_index", "Viewed-product index", "Same as report events: disable 'Product View' reports if not used."),
        ("quote", "Abandoned carts (quotes)", "Sales → Checkout → Shopping Cart: 'Quote Lifetime (days)' for example 30; Magento cron removes older guest quotes."),
        ("cron_schedule", "Cron history", "Stores → Configuration → Advanced → System → Cron: lower 'History Cleanup Every' and 'Success History Lifetime'."),
        ("search_query", "Search terms", "Marketing → Search Terms: delete old terms with few hits."),
    ]),
    "PrestaShop": (["configuration", "product", "shop"], [
        ("connections", "Visitor connections", "Advanced Parameters → Administration / Statistics: disable unused stats modules; empty old connections after a backup."),
        ("connections_source", "Referrer log", "Same as connections."),
        ("guest", "Guest records", "Remove guests older than 1 year without orders (Customers → Outstanding / a cleanup module)."),
        ("pagenotfound", "404 log", "Modules: disable 'Pages not found' statistics or empty the list."),
        ("statssearch", "Search statistics", "Disable 'Catalog statistics / search' if not used, then empty."),
        ("log", "System log", "Advanced Parameters → Logs: erase all logs and lower the severity that is recorded."),
    ]),
    "Laravel": (["migrations", "failed_jobs"], [
        ("failed_jobs", "Failed queue jobs", "Run `php artisan queue:prune-failed --hours=168` (schedule it daily)."),
        ("jobs", "Queued jobs", "Make sure a queue worker runs (`php artisan queue:work`, Supervisor)."),
        ("sessions", "Sessions", "Lower SESSION_LIFETIME or use Redis for sessions; Laravel's lottery cleans expired ones."),
        ("telescope_entries", "Telescope debug entries", "Schedule `php artisan telescope:prune --hours=48`, or turn Telescope off in production."),
        ("activity_log", "Activity log", "Schedule `php artisan activitylog:clean` (spatie/laravel-activitylog)."),
        ("job_batches", "Job batches", "Schedule `php artisan queue:prune-batches`."),
    ]),
}
GENERIC_BIG = re.compile(r"(^|_)(logs?|audit|history|sessions?|cache|queue|jobs|events|stats|visits|tracking)($|_)")


def detect_platform(names: list[str]) -> tuple[str, str]:
    """(platform, table prefix) from table names."""
    low = [n.lower() for n in names]
    for plat, (markers, _) in PLATFORMS.items():
        for n in low:
            if n.endswith(markers[0]):
                pre = n[: -len(markers[0])]
                if all((pre + m) in low for m in markers[1:]):
                    return plat, pre
    return "Unknown", ""


def _direct_sync(cfg: dict) -> dict:
    import pymysql  # optional dependency (requirements.txt); only needed for read-only database checks

    conn = pymysql.connect(host=cfg["host"], port=int(cfg.get("port") or 3306), user=cfg["user"], password=cfg.get("password") or "",
                           database=cfg["database"], connect_timeout=10, read_timeout=60, charset="utf8mb4",
                           ssl={"ssl": {}} if cfg.get("ssl") else None, cursorclass=pymysql.cursors.DictCursor)
    try:
        with conn.cursor() as cur:
            try:  # belt and braces: the session cannot write even if the user has write rights
                cur.execute("SET SESSION TRANSACTION READ ONLY")
            except Exception:
                pass
            cur.execute("SELECT VERSION() v, @@version_comment c")
            v = cur.fetchone()
            cur.execute("""SELECT TABLE_NAME n, ENGINE e, TABLE_ROWS r, DATA_LENGTH d, INDEX_LENGTH i, DATA_FREE f, TABLE_COLLATION c
                           FROM information_schema.TABLES WHERE TABLE_SCHEMA = %s AND TABLE_TYPE = 'BASE TABLE'""", (cfg["database"],))
            rows = cur.fetchall()
            cur.execute("""SELECT DISTINCT TABLE_NAME n FROM information_schema.TABLE_CONSTRAINTS
                           WHERE TABLE_SCHEMA = %s AND CONSTRAINT_TYPE = 'PRIMARY KEY'""", (cfg["database"],))
            with_pk = {r["n"] for r in cur.fetchall()}
            vars_ = {}
            for name in ("innodb_buffer_pool_size", "slow_query_log", "max_connections", "long_query_time"):
                try:
                    cur.execute("SHOW VARIABLES LIKE %s", (name,))
                    r = cur.fetchone()
                    if r:
                        vars_[name] = list(r.values())[1]
                except Exception:
                    pass
            slow = []
            try:  # top statements by total time (needs performance_schema and SELECT on it)
                cur.execute("""SELECT LEFT(DIGEST_TEXT, 300) q, COUNT_STAR n, ROUND(AVG_TIMER_WAIT/1e9, 1) avg_ms,
                               ROUND(SUM_TIMER_WAIT/1e12, 1) total_s FROM performance_schema.events_statements_summary_by_digest
                               WHERE SCHEMA_NAME = %s AND DIGEST_TEXT IS NOT NULL ORDER BY SUM_TIMER_WAIT DESC LIMIT 5""", (cfg["database"],))
                slow = [{k: (float(x) if k != "q" else x) for k, x in r.items()} for r in cur.fetchall()]
            except Exception:
                pass
    finally:
        conn.close()
    version = str(v["v"])
    tables, innodb = [], 0.0
    for r in rows:
        d, i, f = (_n(r["d"]) / 1048576, _n(r["i"]) / 1048576, _n(r["f"]) / 1048576)
        if (r["e"] or "") == "InnoDB":
            innodb += d + i
            if f >= 4 * (d + i) and f > 64:
                f = 0.0  # shared tablespace: free space is not this table's
        tables.append({"name": r["n"], "engine": r["e"] or "", "rows": _n(r["r"]), "data_mb": round(d, 2), "index_mb": round(i, 2),
                       "overhead_mb": round(f, 2), "collation": r["c"] or "", "pk": r["n"] in with_pk})
    tables.sort(key=lambda t: -(t["data_mb"] + t["index_mb"]))
    platform, prefix = detect_platform([t["name"] for t in tables])
    return {
        "ok": True, "mode": "direct", "platform": platform, "prefix": prefix,
        "size_mb": round(sum(t["data_mb"] + t["index_mb"] for t in tables), 2),
        "overhead_mb": round(sum(t["overhead_mb"] for t in tables), 2), "tables": tables, "slow_queries": slow,
        "server": {"type": "MariaDB" if "mariadb" in (version + str(v["c"])).lower() else "MySQL", "version": version.split("-")[0],
                   "buffer_pool_mb": round(int(vars_["innodb_buffer_pool_size"]) / 1048576) if vars_.get("innodb_buffer_pool_size") else None,
                   "innodb_data_mb": round(innodb, 1), "slow_query_log": str(vars_.get("slow_query_log", "")).upper() in ("ON", "1") if vars_ else None,
                   "max_connections": int(vars_["max_connections"]) if vars_.get("max_connections") else None},
        "time": time.time(),
    }


async def direct(cfg: dict) -> dict:
    try:
        return await asyncio.wait_for(asyncio.to_thread(_direct_sync, cfg), timeout=90)
    except ModuleNotFoundError:
        return {"ok": False, "error": "PyMySQL is not installed: run `pip install -r backend/requirements.txt`."}
    except Exception as e:  # never leak the password: only the error class and the server's message
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}


def direct_findings(a: dict) -> list[dict]:
    """Report-only findings for databases iSigma can read but never writes to."""
    out: list[dict] = []
    if not a or not a.get("ok"):
        return out
    tables, plat, pre = a.get("tables") or [], a.get("platform", "Unknown"), a.get("prefix", "")
    by = {t["name"].lower(): t for t in tables}
    seen = set()
    for suffix, label, how in (PLATFORMS.get(plat, ([], []))[1]):
        hits = [t for n, t in by.items() if n.startswith(pre) and (n[len(pre):] == suffix or (suffix.endswith("_") and n[len(pre):].startswith(suffix)))]
        mb = sum(t["data_mb"] + t["index_mb"] for t in hits)
        rows = sum(t["rows"] for t in hits)
        if hits and (mb >= 20 or rows >= 100000):
            seen.update(t["name"] for t in hits)
            out.append(finding(
                f"db.{plat.lower()}.{suffix.rstrip('_')}", "performance", f"{plat}: {label} take {round(mb, 1)} MB ({rows:,} rows)", "medium" if mb >= 200 else "low",
                "Log, session and cache tables grow forever unless they are cleaned, which slows the database and backups.",
                how, detail=", ".join(t["name"] for t in hits[:10]), owner="you", effort="10 minutes"))
    for t in tables:
        if t["name"] in seen:
            continue
        if GENERIC_BIG.search(t["name"].lower()[len(pre):]) and t["data_mb"] + t["index_mb"] >= 100:
            out.append(finding(
                f"db.big.{t['name']}", "performance", f"Large log/session-type table {t['name']} ({round(t['data_mb'] + t['index_mb'])} MB)", "low",
                "Tables that record events or sessions usually only need recent rows.",
                "Check which part of the application writes to it and set a retention period (for example 90 days).",
                owner="you", effort="30 minutes"))
    nopk = [t for t in tables if not t.get("pk") and t["rows"] > 1000]
    if nopk:
        out.append(finding(
            "db.no_primary_key", "performance", f"{len(nopk)} table{'s have' if len(nopk) != 1 else ' has'} no primary key", "low",
            "Without a primary key, updates and deletes scan the whole table and replication/backups are slower.",
            "A developer should add a primary key (an auto-increment id) to: " + ", ".join(t["name"] for t in nopk[:8]),
            owner="expert", effort="1 hour"))
    myisam = [t for t in tables if t["engine"] == "MyISAM"]
    if myisam:
        out.append(finding(
            "db.myisam", "performance", f"{len(myisam)} table{'s use' if len(myisam) != 1 else ' uses'} the old MyISAM engine", "low",
            "MyISAM locks the whole table on every write and can be damaged by a crash.",
            "After a backup, run for each table: ALTER TABLE `name` ENGINE=InnoDB;  (" + ", ".join(t["name"] for t in myisam[:8]) + ")",
            owner="expert", effort="30 minutes"))
    over = [t for t in tables if t["overhead_mb"] >= 5 and t["overhead_mb"] >= 0.1 * (t["data_mb"] + t["index_mb"])]
    if over:
        out.append(finding(
            "db.overhead", "performance", f"{round(sum(t['overhead_mb'] for t in over), 1)} MB of unused space in {len(over)} tables", "low",
            "Deleted rows leave gaps that keep the tables bigger than needed.",
            "During a quiet hour run: OPTIMIZE TABLE " + ", ".join(f"`{t['name']}`" for t in over[:10]) + ";", owner="you", effort="5 minutes"))
    old_cs = [t for t in tables if t["collation"] and not t["collation"].startswith("utf8mb4")]
    if old_cs:
        out.append(finding(
            "db.charset", "performance", f"{len(old_cs)} tables use an old character set", "low",
            "Old character sets (latin1, utf8mb3) cannot store emoji and some languages; text can be cut or garbled.",
            "A developer should convert them to utf8mb4 after a backup (ALTER TABLE … CONVERT TO CHARACTER SET utf8mb4).",
            detail=", ".join(f"{t['name']} ({t['collation']})" for t in old_cs[:10]), owner="expert", effort="1 hour"))
    if a.get("server", {}).get("slow_query_log") is False:
        out.append(finding(
            "db.slow_log", "performance", "The slow-query log is off", "info",
            "Without it, nobody can see which database queries make pages slow.",
            "Ask the host to enable slow_query_log with long_query_time = 1.", owner="you"))
    if plat == "WordPress":
        out.append(finding(
            "db.wp_connector", "performance", "WordPress database: connect the iSigma Connector for automatic cleanup", "info",
            "With the Connector the agent removes revisions, drafts, spam, orphaned data and leftover tables, with a restore point.",
            "Connect WordPress (Connect tab).", owner="you"))
    out += server_findings(a.get("server") or {}, prefix="db")
    return out


def direct_summary(a: dict) -> dict:
    if not a or not a.get("ok"):
        return {}
    fs = direct_findings(a)
    pen = sum({"medium": 10, "low": 4}.get(f["severity"], 0) for f in fs)
    sc = max(0, 100 - pen)
    return {"score": sc, "grade": grade(sc), "size_mb": a.get("size_mb"), "overhead_mb": a.get("overhead_mb"),
            "tables": len(a.get("tables") or []), "platform": a.get("platform")}


# ====================================================================== outside (any website)
CACHE_HEADERS = ("x-cache", "cf-cache-status", "x-litespeed-cache", "x-proxy-cache", "x-varnish", "x-sucuri-cache",
                 "x-wp-super-cache", "x-cache-status", "x-fastcgi-cache", "x-nginx-cache", "x-kinsta-cache", "x-sg-cache")


async def outside(c, home) -> tuple[list[dict], dict]:
    """How long the server needs to build a page that is not cached (database + PHP work)."""
    from .http import fetch_page

    url = home.final_url
    sep = "&" if "?" in url else "?"
    times = []
    for _ in range(2):
        p = await fetch_page(c, f"{url}{sep}isigma_nc={secrets.token_hex(4)}")
        if p.ok:
            times.append(p.ttfb_ms)
    cached = home.ttfb_ms
    fresh = min(times) if times else None
    cache = next((f"{h}: {home.headers.get(h)}" for h in CACHE_HEADERS if home.headers.get(h)), None)
    info = {"ttfb_cached_ms": cached, "ttfb_uncached_ms": fresh, "page_cache": cache}
    out = []
    if fresh and fresh >= 1500:
        out.append(finding(
            "db.backend_slow", "performance", f"Pages that are not cached take {fresh / 1000:.1f} s to build", "high" if fresh >= 3000 else "medium",
            "Logged-in users, shop carts, search and the first visitor after every change get uncached pages. "
            "Slow building is almost always heavy database queries or too little server power.",
            "Clean and optimize the database (Database tab), add an object cache (Redis), and check the slowest queries.",
            detail=f"Cached response {cached} ms, fresh response {fresh} ms" + (f"; cache header {cache}" if cache else "; no page-cache header seen"),
            owner="expert", effort="1–2 hours"))
    return out, info


# ====================================================================== bloat report (charts + common problems)
def bloat(a: dict) -> dict:
    """Numbers for the charts: where the space goes (largest tables) and what the clutter is made of."""
    if not a or not a.get("ok"):
        return {}
    tables = sorted(a.get("tables") or [], key=lambda t: -(t.get("data_mb", 0) + t.get("index_mb", 0)))
    total = sum(t.get("data_mb", 0) + t.get("index_mb", 0) for t in tables) or 0.0
    top = [{"name": t["name"], "mb": round(t.get("data_mb", 0) + t.get("index_mb", 0), 2), "rows": t.get("rows"),
            "owner": t.get("owner") or "", "status": t.get("status") or "", "overhead_mb": t.get("overhead_mb", 0)} for t in tables[:10]]
    rest = round(total - sum(x["mb"] for x in top), 2)
    clutter = sorted(([ITEMS[k][0], int(v)] for k, v in (a.get("cleanup") or {}).items() if k in ITEMS and v), key=lambda x: -x[1])
    owners: dict[str, float] = {}
    for t in tables:
        k = {"core": "WordPress core", "leftover": "Removed plugins (leftover)", "archived": "Archived by iSigma"}.get(t.get("status"), t.get("owner") or "Unknown")
        owners[k] = owners.get(k, 0) + t.get("data_mb", 0) + t.get("index_mb", 0)
    by_owner = sorted(([k, round(v, 2)] for k, v in owners.items()), key=lambda x: -x[1])[:8]
    return {"total_mb": round(total, 2), "top_tables": top, "other_mb": max(0, rest), "clutter": clutter[:12], "by_owner": by_owner,
            "overhead_mb": a.get("overhead_mb"), "autoload_kb": (a.get("autoload") or {}).get("total_kb")}


# (id, problem, why it matters) - the database problems WordPress sites run into most often
COMMON = [
    ("revisions", "Post revision bloat", "Every save keeps a full copy of the page; busy sites collect tens of thousands."),
    ("transients", "Expired transients piling up", "Plugins cache data in wp_options; expired entries are often never removed."),
    ("autoload", "Autoloaded options too large", "Everything marked autoload is read on every page view, before anything else."),
    ("orphans", "Orphaned metadata", "Fields of deleted posts, comments, terms and users stay behind in the meta tables."),
    ("spam", "Spam and trashed comments", "Spam bots fill the comments tables; WordPress keeps them until emptied."),
    ("action_scheduler", "Action Scheduler log bloat", "WooCommerce and other plugins log every background task, often millions of rows."),
    ("wc_sessions", "Expired WooCommerce sessions", "Visitor carts stay in the database after they expire."),
    ("leftover", "Tables left by removed plugins", "Deleting a plugin rarely deletes its tables."),
    ("overhead", "Fragmented tables (overhead)", "Deleted rows leave gaps; tables stay bigger and slower until optimized."),
    ("myisam", "Old MyISAM tables", "MyISAM locks whole tables and can be damaged by a crash; InnoDB is the standard."),
    ("primary_key", "Tables without a primary key", "Slow updates and broken replication / backups on some hosts."),
    ("backend", "Slow uncached pages (database / PHP)", "Logged-in users, carts and search always get uncached pages."),
    ("page_cache", "No page cache in front of the database", "Without it every visit builds the page from the database."),
    ("server", "Database server version and memory", "Old servers are slower and unpatched; too little memory forces disk reads."),
]


def common_issues(a: dict, out: dict | None, is_wp: bool) -> list[dict]:
    """Status of every common problem: found, ok, or unknown (needs the Connector / a read-only connection)."""
    ok = bool(a and a.get("ok"))
    clean = {k: _n(v) for k, v in ((a or {}).get("cleanup") or {}).items()}
    tables = (a or {}).get("tables") or []
    al = ((a or {}).get("autoload") or {}).get("total_kb")
    srv = (a or {}).get("server") or {}
    out = out or {}
    res = []

    def put(i, status, detail):
        title, why = next((t, w) for k, t, w in COMMON if k == i)
        res.append({"id": i, "title": title, "why": why, "status": status, "detail": detail})

    def count(i, keys, limit, unit):
        if not ok or a.get("mode") != "wordpress":
            return put(i, "unknown", "Needs the iSigma Connector" if is_wp else "WordPress only")
        n = sum(clean.get(k, 0) for k in keys)
        put(i, "found" if n >= limit else "ok", f"{n:,} {unit}")

    count("revisions", ["revisions"], 200, "old revisions")
    count("transients", ["expired_transients"], 100, "expired transients")
    if ok and al is not None:
        put("autoload", "found" if al >= 800 else "ok", f"{al:,} KB autoloaded (budget 800 KB)")
    else:
        put("autoload", "unknown", "Needs the iSigma Connector" if is_wp else "WordPress only")
    count("orphans", ["orphan_postmeta", "orphan_commentmeta", "orphan_termmeta", "orphan_usermeta", "orphan_relationships"], 100, "orphaned rows")
    count("spam", ["spam_comments", "trashed_comments"], 100, "spam / trashed comments")
    count("action_scheduler", ["action_scheduler"], 1000, "old task-log rows")
    count("wc_sessions", ["wc_sessions"], 100, "expired sessions")
    if ok:
        left = [t for t in tables if t.get("status") == "leftover"]
        put("leftover", "found" if left else "ok", f"{len(left)} leftover table{'s' if len(left) != 1 else ''}" + (f" ({round(sum(t['data_mb'] + t['index_mb'] for t in left), 1)} MB)" if left else ""))
        ov = a.get("overhead_mb") or 0
        put("overhead", "found" if ov >= 5 else "ok", f"{ov} MB reclaimable")
        my = [t for t in tables if t.get("engine") == "MyISAM"]
        put("myisam", "found" if my else "ok", f"{len(my)} MyISAM table{'s' if len(my) != 1 else ''}")
        nopk = [t for t in tables if t.get("pk") is False]
        put("primary_key", "found" if nopk else ("ok" if any("pk" in t for t in tables) else "unknown"),
            f"{len(nopk)} table{'s' if len(nopk) != 1 else ''} without a primary key" if any("pk" in t for t in tables) else "Checked with a read-only connection")
        old = bool(server_findings(srv))
        put("server", "found" if old else ("ok" if srv.get("version") else "unknown"),
            f"{srv.get('type', '')} {srv.get('version', '')}".strip() + (f", {srv['buffer_pool_mb']} MB buffer pool" if srv.get("buffer_pool_mb") else "") or "not visible")
    else:
        for i in ("leftover", "overhead", "myisam", "primary_key", "server"):
            put(i, "unknown", "Needs the iSigma Connector" if is_wp else "Needs a read-only database connection")
    fresh, cached = out.get("ttfb_uncached_ms"), out.get("ttfb_cached_ms")
    if fresh:
        put("backend", "found" if fresh >= 1500 else "warn" if fresh >= 800 else "ok", f"uncached page built in {fresh / 1000:.2f} s (cached {(cached or 0) / 1000:.2f} s)")
    else:
        put("backend", "unknown", "Measured during the next health check")
    if out:
        put("page_cache", "ok" if out.get("page_cache") else "warn", out.get("page_cache") or "no page-cache header seen")
    else:
        put("page_cache", "unknown", "Measured during the next health check")
    order = {k: n for n, (k, _, _) in enumerate(COMMON)}
    return sorted(res, key=lambda x: order[x["id"]])


def history_point(a: dict) -> dict | None:
    if not a or not a.get("ok"):
        return None
    s = summary_for(a)
    return {"size_mb": a.get("size_mb"), "clutter": s.get("clutter_rows"), "autoload_kb": (a.get("autoload") or {}).get("total_kb"),
            "overhead_mb": a.get("overhead_mb"), "score": s.get("score")}


# ====================================================================== orchestration
async def analyze(site_or_none: dict | None, connector, is_wp: bool, keep_revisions: int = 3) -> dict:
    """Inside analysis for the Database tab: Connector for WordPress, else a read-only connection if configured."""
    if connector is not None and is_wp:
        try:
            a = await connector.call("db-analyze", {"keep_revisions": keep_revisions})
            a["mode"] = "wordpress"
            a["platform"] = "WordPress"
            return a
        except Exception as e:
            err = str(e)
            if not (site_or_none or {}).get("db_conn"):
                return {"ok": False, "mode": "wordpress", "error": err}
    cfg = (site_or_none or {}).get("db_conn")
    if cfg:
        return await direct(cfg)
    return {"ok": False, "mode": "none"}


def findings_for(a: dict) -> list[dict]:
    if not a or not a.get("ok"):
        return []
    return wp_findings(a) if a.get("mode") == "wordpress" else direct_findings(a)


def summary_for(a: dict) -> dict:
    if not a or not a.get("ok"):
        return {}
    return wp_summary(a) if a.get("mode") == "wordpress" else direct_summary(a)
