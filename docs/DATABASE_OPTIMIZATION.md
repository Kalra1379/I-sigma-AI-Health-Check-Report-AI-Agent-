# Database optimization

Every page a dynamic website shows is built from database queries. A database full of old revisions,
spam, expired cache rows and leftovers from removed plugins makes every query slower. It also makes
backups bigger and the admin area sluggish. iSigma finds that clutter and explains it. On WordPress
it removes the clutter itself, with the same safety loop as every other fix:

**preview → restore point (every removed row is saved first) → change → verify the pages → keep, or roll back**.

Open a site → **Database**.

---

## 1. What other tools do, and what iSigma adds

The database plugins people use today, from their public feature lists:

| Tool | Known for | Gap |
|---|---|---|
| **WP-Optimize** | Cleans revisions, drafts, spam and transients, optimizes tables, scheduled cleanups, lists tables | Leftover tables must be found and deleted by hand; no autoload management; **no undo** of a cleanup |
| **Advanced Database Cleaner** | Detects which plugin owns each table, option and cron job, finds orphans; autoload filter (premium) | Deleting is permanent: you are told to take a backup yourself |
| **WP-Sweep** | One-click sweeps, including duplicated metadata and the oEmbed cache | Every sweep is irreversible; you cannot pick tables |
| **MySQLTuner** (server admins) | Server checks: buffer pool vs data size, slow-query log, MyISAM | Command line on the server; no website context |

iSigma combines these and adds what none of them have:

- **Every cleanup can be undone.** Before a row is deleted it is saved in a compressed file in the
  Connector's private backup folder. **Undo** on the fix receipt puts every row back exactly as it was.
- **Nothing is deleted structurally.** Leftover tables are *renamed* (`isg_arch_…`), not dropped. A table is
  only offered if its plugin is no longer installed **and** nothing wrote to it for 30 days.
- **Preview first, verified after.** You see the live row counts and exactly what will change. After
  the change, the home page and key pages are loaded again. If anything breaks, the change is rolled
  back automatically.
- **One place for every site.** WordPress (full automatic cleanup), other platforms (read-only analysis
  with platform-specific steps), and an outside measurement for any URL.
- **Policy, not luck.** Low-risk cleanups can run on Autopilot. Changes to table structure always wait
  for a person.

> These are independent implementations of the same kinds of checks, written from public information
> about what such tools do. No code from those products is used.

---

## 2. Three ways iSigma looks at a database

| Mode | For | How | Can fix? |
|---|---|---|---|
| **WordPress + Connector 1.3.0** | WordPress sites | Signed `db-analyze` route of the iSigma Connector plugin | **Yes**: allowlisted playbooks with restore points |
| **Read-only connection** | Joomla, Drupal, Magento, PrestaShop, Laravel, custom PHP/Node apps, or WordPress without the Connector | MySQL / MariaDB user with SELECT rights. The session is set to `READ ONLY` and only `SELECT` and `SHOW` statements run | **No**: exact platform-native instructions instead |
| **Outside** | Any website, nothing installed | Compares the response time of the cached page with a page that must be built fresh (cache-busting query) | No |

The **Database health** grade (A–F) comes from the amount of clutter, autoloaded data, reclaimable
space, leftover and MyISAM tables, and server findings.

---

## 3. WordPress: what the agent checks and fixes

### 3.1 Clean up (playbook `db_cleanup`, low risk, L1)

| Item | What is removed | Selected by default |
|---|---|---|
| Old post revisions | Revisions beyond the newest **N per post/page** (default 3, set in the tab) | ✓ |
| Auto-drafts | Never-used automatic drafts older than 7 days | ✓ |
| Posts and pages in the trash | Trashed more than 7 days ago, with their fields and comments | ✓ |
| Spam comments / trashed comments | Comments already marked spam or deleted | ✓ |
| Pingbacks and trackbacks | Automatic link notifications | — (some sites show them) |
| Expired transients | Cached plugin data past its expiry date (WordPress' own `delete_expired_transients`) | ✓ |
| Orphaned post / comment / term / user data | Metadata of items that no longer exist | ✓ |
| Orphaned category links | Category and tag links pointing at deleted posts (only taxonomies registered for posts, never link categories) | ✓ |
| Duplicate post fields | Same post, same field, same value saved twice (the oldest is kept) | — (review first) |
| oEmbed cache | Cached embed HTML; WordPress rebuilds it on demand | ✓ |
| Old Action Scheduler logs | Completed, failed or cancelled background tasks older than 30 days (WooCommerce, WP Mail SMTP, Rank Math…) | ✓ |
| Expired WooCommerce sessions | Carts of visitors whose session has expired | ✓ |

**Safety details**

- Rows are saved before deletion: `wp-content/isigma-backups-<random>/db-<date>.json.gz`. This folder
  denies web access (`.htaccess`, `web.config`, `index.php`). The restore point is called `db_rows`.
- If the backup file cannot be written (disk full, permissions), the rows are put back and the
  cleanup stops: *"Nothing was deleted."*
- At most **5,000 rows per item and 30 MB of backup per run**, so shared hosting never times out. Any
  rows left over are removed on the next run, and the receipt says "More remain".
- Expired transients and expired WooCommerce sessions are not backed up, because there is nothing
  meaningful to restore.
- Pages, published posts, users, orders, products and settings are never touched.

### 3.2 Optimize tables (`db_optimize_tables`, L1)

`OPTIMIZE TABLE` on tables with at least 1 MB, and 10%, of reclaimable space. The data does not change,
so no restore point is needed. Tables over 500 MB are skipped: ask the host to rebuild those in a quiet
hour. On InnoDB with a shared tablespace, "free space" belongs to the whole file, and iSigma ignores
it so the numbers are not inflated.

### 3.3 Autoloaded settings (`db_autoload_off`, L1)

WordPress loads every *autoloaded* option before building any page. Above ~800 KB, every request slows
down. The tab lists the 25 largest autoloaded options with their owner (WordPress core, an active
plugin, an **inactive** plugin, or a **leftover** of a removed plugin).

- Switching autoload off changes only the flag. The value stays, and the plugin still reads it when
  it asks for it, so this cannot break a feature. It only saves memory and time on every other page.
- Refused by the Connector: core options (`siteurl`, `active_plugins`, `cron`, `rewrite_rules`,
  `user_roles`…), widgets, theme mods, transients, and anything under 1 KB.
- Options of inactive or removed plugins, or larger than 100 KB, are pre-selected.
- The restore point keeps the previous flags (`yes`/`on`/`auto`). WordPress 6.6+ gets `off`, older
  versions `no`.

### 3.4 Archive leftover tables (`db_archive_tables`, **L2: always approved by a person**)

The owner of every table is detected from its name (WooCommerce `wc_`, Yoast `yoast_`, Elementor `e_`,
Wordfence `wf…`, WPForms, Rank Math, Gravity Forms, Redirection, LiteSpeed, MailPoet, Ninja Forms, Jetpack,
Events Calendar, and more). A table is a **leftover** only if:

1. it is not a WordPress core table,
2. its plugin is **not installed** (inactive plugins are not leftovers),
3. nothing has written to it in the last **30 days**, and
4. it is not shared infrastructure (Action Scheduler tables are never leftovers).

Archiving **renames** the table to `<prefix>isg_arch_<name>`; nothing is deleted. Undo renames it back.
If you reinstall that plugin later, undo the archive first. After a month without problems, you can drop
archived tables yourself (phpMyAdmin).

### 3.5 MyISAM → InnoDB (`db_convert_innodb`, **L2**)

MyISAM locks a whole table on every write and can be corrupted by a crash. InnoDB is the WordPress
default. Tables over 500 MB are skipped. Undo converts them back to MyISAM.

### 3.6 Server checks (you or your host)

- **Old server**: MySQL older than 8.0, or MariaDB older than 10.6.
- **Buffer pool smaller than the data**: InnoDB data does not fit in memory, so queries read from disk.
- **Slow-query log** on or off, and `max_connections`.

These appear as findings for you or your host, with the exact setting to request.

### 3.7 Where it shows up

- **Database tab**: the grade, size, removable rows and uncached build time; the recommendations; the
  cleanup checklist; autoloaded settings; the server; the table list with owners and checkboxes.
- **Health report and Fix center**: database findings are part of **Speed** (the overall grade is
  unchanged in method). The checklist has rows for *"Lean database"*, *"No database clutter"* and
  *"Server builds uncached pages quickly"*.
- **Autopilot**: on Autopilot sites, low-risk cleanups (L1) run after each health check with a restore
  point; archiving and engine changes wait for approval. This works like WP-Optimize's scheduled
  cleanup, but every run is verified and can be undone.

---

## 4. Other platforms: read-only analysis

Add the connection in **Database → Read-only database connection**. It is tested before it is saved.
The password is stored only on the iSigma server, is never sent to the browser, and never appears in
error messages.

Create a dedicated read-only user:

```sql
CREATE USER 'isigma_ro'@'%' IDENTIFIED BY 'a-long-random-password';
GRANT SELECT, SHOW VIEW ON your_database.* TO 'isigma_ro'@'%';
GRANT SELECT ON performance_schema.* TO 'isigma_ro'@'%';   -- optional: slowest queries
```

Many hosts block remote database access. Allow the iSigma server's IP (cPanel → *Remote MySQL*),
restrict the user to that IP instead of `%`, or run iSigma on the same server.

**What it checks:** size, rows, engine and reclaimable space of every table; tables **without a primary
key**; old character sets (latin1/utf8mb3 cannot store emoji); large log, session, cache and queue
tables; the server version; buffer pool vs data size; whether the slow-query log is on; and, with
`performance_schema`, the **5 slowest query patterns**.

**The platform is detected from the table names**, and each finding gives the platform's own way to clean:

| Platform | Typical clutter iSigma looks for | Recommended fix (shown in the finding) |
|---|---|---|
| Joomla | `session`, `action_logs`, `redirect_links`, `finder_logging` | User Actions Log → "Days to delete logs after"; Redirects purge; Smart Search stats off |
| Drupal | `watchdog`, `cache_*`, `sessions`, `queue` | dblog row limit, `drush cr`, Redis/Memcache, `drush queue:run` |
| Magento 2 | `customer_visitor`, `report_event`, `quote`, `cron_schedule`, `search_query` | Log cleaning, quote lifetime, cron history lifetime, disabling unused reports |
| PrestaShop | `connections`, `guest`, `pagenotfound`, `statssearch`, `log` | Disable unused stats modules, erase logs |
| Laravel | `failed_jobs`, `jobs`, `sessions`, `telescope_entries`, `activity_log` | `queue:prune-failed`, `telescope:prune`, `activitylog:clean`, Redis sessions |
| WordPress without the Connector | — | Install the Connector for automatic cleanup |
| Anything else | tables named `*log*`, `*audit*`, `*history*`, `*session*`, `*cache*`, `*queue*` over 100 MB | Set a retention period |

iSigma **never writes** to these databases. Each automatic change on an unknown schema would be a guess.
Instead, each finding contains the exact admin setting, command or SQL to run, after a backup.

PostgreSQL is not supported yet. The same read-only approach (`pg_stat_user_tables`,
`pg_stat_statements`) is the planned next step.

---

## 5. Any website: the outside check

On every health check, iSigma loads the home page normally, then twice with a unique
`?isigma_nc=…` parameter that skips page caches. A fast cached page with a slow fresh page means the
server spends its time **building** the page: database queries or PHP. It also reports any page-cache
header it sees (Cloudflare, LiteSpeed, Varnish, Kinsta, SiteGround, WP Super Cache…).

A fresh build over 1.5 s becomes a finding: *"Pages that are not cached take X s to build."* This
matters because logged-in users, carts, search and the first visitor after every change always get
uncached pages.

---

## 6. Security model

- **No SQL over the wire.** The Connector accepts only the five named playbooks and the read-only
  analysis. Table names are checked against `SHOW TABLES` and the WordPress prefix, ids are cast to
  integers, and options are checked against the core list.
- **Signed requests** (HMAC-SHA256, 5-minute window, nonce replay protection), as for every Connector call.
- **Fixes are off until the site owner ticks** *Allow iSigma to apply fixes* in WordPress.
- **Policy engine**: cleanup, optimize and autoload are L1 (automatic on Autopilot, otherwise approved).
  Archiving and engine conversion are L2 (always a person).
- **Read-only connections** run in a `READ ONLY` session with `SELECT`/`SHOW` statements only. Use
  a user that has no write grants anyway.

---

## 7. API (for integrations)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/sites/{id}/database` | Latest analysis, grade, findings with decisions, outside timing |
| POST | `/api/sites/{id}/database/analyze` | Analyze now `{keep_revisions}` (read-only) |
| POST | `/api/sites/{id}/database/preview` | Preview `{playbook, params}` (live counts for cleanups) |
| POST | `/api/sites/{id}/database/fix` | Apply `{playbook, params}` through the fix loop |
| PUT / DELETE | `/api/sites/{id}/database-connection` | Save (after a test) / remove the read-only connection |

Connector route: `POST /wp-json/isigma/v1/db-analyze` (signed). Playbooks: `db_cleanup`,
`db_optimize_tables`, `db_autoload_off`, `db_archive_tables`, `db_convert_innodb`.
Restore point types: `db_rows`, `db_autoload`, `db_rename`, `db_engine`.

---

## 8. Turn it on

1. **WordPress:** update the Connector to **1.3.0**. Go to Connect WordPress → download the zip →
   WordPress → Plugins → Add New → Upload → **Replace current with uploaded**. Make sure *Allow iSigma
   to apply fixes* is ticked.
2. In iSigma: **Database → Analyze now**. Review the recommendations, then press **Preview & approve**,
   or tick items and press **Preview & clean selected**.
3. **Other platforms:** `pip install -r backend/requirements.txt` (adds PyMySQL), create the read-only
   user, then **Database → Read-only database connection → Test and save**.
4. Try the first cleanup on a staging copy if you have one. If you connect staging, archiving and
   engine changes are tested there first.
