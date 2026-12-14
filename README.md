# iSigma — AI site-reliability agent for WordPress

**Fixed, not flagged.** iSigma checks a website the way a visitor, an attacker and Google would,
explains what matters in plain language, and fixes the safe things itself: every change gets a
restore point, live verification and automatic rollback, and ends with a fix receipt.

| Checks (from outside, no install) | Fixes (with the free WordPress Connector) |
|---|---|
| **Security**: known-vulnerable plugins/themes/core*, exposed files (`.env`, `.git`, backups, debug.log), security headers, SSL expiry, XML-RPC, public usernames, version leaks, directory listing | Updates plugins, themes and core (minor/patch automatically; major and payment/login plugins after approval) |
| **Broken UI and CSS**: stylesheets that 404 or return HTML, CSS syntax errors, failing JS/images/fonts, JavaScript errors in a real browser, broken images, layouts wider than a phone, tiny tap targets, mixed content | Removes unused (inactive) plugins and themes, after backing them up |
| **Updates and unused components**: outdated core/plugins/themes, abandoned or closed plugins, overlapping plugins (two caches, two SEO plugins), inactive plugins and themes | Security hardening: headers, XML-RPC off, hide usernames and versions, file editor off, hide PHP errors, https content and redirect, safe default role, folder listing off |
| **Speed**: phone LCP, CLS, server response time, page weight, heavy images, render-blocking scripts, caching, compression, Google PageSpeed | Speed: lazy loading, browser cache, compression, emoji script off, cache purge, database optimization with row backups |
| **SEO**: noindex, robots.txt, sitemap, titles, descriptions, H1s, canonical, Open Graph, schema, broken internal links | SEO basics: meta descriptions, canonical, Open Graph, sitemap |
| **Accessibility**: WCAG checks with axe-core (contrast, labels, alt text, link names…) | Generates missing image descriptions |
| **Domain and email**: SPF, DMARC, DKIM, domain expiry | Quarantines exposed files |
| **Inside view** (Connector): PHP version, debug display, admin accounts, default role, autoload bloat, cron, disk | **24/7**: key-page monitor; if a page breaks after any update (even the host's auto-update), the agent restores the previous version and verifies |

\* with a WPScan or Wordfence Intelligence key.

**Reports:** downloadable PDF / HTML / CSV health reports with an **A–F grade** overall and per area,
a parameter checklist ("SEO-friendly 7/11"), Core Web Vitals pass/fail, quick wins and every issue
grouped by area; an executive summary and the agent's recent work; an automatic **monthly care report**
(emailed on the 1st if SMTP is set); and a **"Website health" widget inside wp-admin**.
See [docs/REPORTS_AND_GRADES.md](docs/REPORTS_AND_GRADES.md) and how accuracy is guaranteed: [docs/REPORT_ACCURACY.md](docs/REPORT_ACCURACY.md).

**Security and malware (one place for what UptimeRobot, Wordfence, MalCare and Sucuri SiteCheck do):**
outside malware and blacklist check; inside scan of core and plugin files against official checksums,
web shells, PHP in uploads and database injections; cleanup with restore points; every update checked
against the official release files (tampered updates are rolled back); firewall and login protection;
**design and accessibility fixes** (phone layout, contrast, labels, link names) as reversible patches that never edit theme files;
**Fix center** to approve fixes one by one, selected or all, always **previewed first** and applied with a restore point;
uptime monitoring with email/Slack/Discord alerts and a public status page.
See [docs/SECURITY_AND_MALWARE.md](docs/SECURITY_AND_MALWARE.md).

**Database optimization (WordPress and other platforms):** a **Database** tab with its own A–F grade.
On WordPress the agent removes old revisions, auto-drafts, trash, spam, expired transients, orphaned and
duplicate metadata, oEmbed cache, old Action Scheduler logs and expired WooCommerce sessions; optimizes
tables; stops large leftover settings from autoloading; archives tables left by removed plugins (renamed,
never dropped); converts MyISAM to InnoDB. **Every removed row is backed up first, so each cleanup can be
undone.** For Joomla, Drupal, Magento, PrestaShop, Laravel or custom sites it connects **read-only** to
MySQL/MariaDB and gives platform-specific cleanup steps, server tuning advice and the slowest queries; for any
site it measures how fast uncached pages are built. See [docs/DATABASE_OPTIMIZATION.md](docs/DATABASE_OPTIMIZATION.md).

**Native fixes (Connector 1.4).** Design fixes are written into WordPress itself:

- the Elementor element's own setting, for that element only (global colours are never changed);
- otherwise WordPress Additional CSS, in a marked block.

Every selector targets one exact element, and iSigma counts on every key page how many elements a change
would reach before applying it. iSigma reads Wordfence's open issues, detects security, image and cache
plugins, and optimizes oversized images with WordPress's own image editor. Every fix shows live progress.
See [docs/NATIVE_FIXES.md](docs/NATIVE_FIXES.md).

The AI layer is optional. Without `ANTHROPIC_API_KEY` a built-in rule engine writes the reports,
diagnoses failures and answers chat. With a key, Claude (`claude-opus-5-5`) writes the summaries,
diagnoses rollbacks, and runs the chat agent with tools. **Every fix still goes through the
deterministic policy engine, so the AI can never bypass approvals.**

**Version 2.2.0** (Connector 1.5.0): landing page, super admin and company accounts with payments. **2.1.0**: Admin / Developer mode, scheduled email reports, a GTmetrix-style speed grade. **2.0.0**: new sidebar navigation, live-checked approvals, native WordPress fixes,
Connector security hardening. See [CHANGELOG.md](CHANGELOG.md).

## Quick start

Use the command that matches your terminal:

| Terminal | Command |
|---|---|
| **Git Bash** (prompt shows `MINGW64`), macOS, Linux | `./start.sh` |
| **PowerShell** (prompt starts with `PS`) | `.\start.ps1` |

The first run installs everything (2–3 minutes). Stop the server with **Ctrl+C** (or `.\stop.ps1` from any
PowerShell window). If an older iSigma is still running somewhere (for example in a terminal left open), the start
script stops it first, so you always get the version you just started.

Open **http://localhost:8000** → paste a URL for a free health check, or **+ Add a site**.

Command line: `python backend/cli.py https://example.com` (add `--json` for raw output).
Tests: `python -m pytest -q backend/tests` (policy, signing and the full fix/rollback loop against a mock WordPress site).

**Connect a WordPress site:** [docs/WORDPRESS_INTEGRATION.md](docs/WORDPRESS_INTEGRATION.md)
(step by step, using dizi.stagingnexus.com as the example).

## Project structure

Four parts, one folder each: the **backend** (Python agent and API), the **dashboard** (web UI),
the **WordPress plugin** that runs on client sites, and **deploy** files.

```
AI-Agent-For-Vulnerabilities/
│
├── backend/                         Python: the AI agent, scanner and API
│   ├── isigma/
│   │   ├── main.py                  API routes + serves the dashboard
│   │   ├── config.py                settings from .env
│   │   ├── db.py                    SQLite storage (data/isigma.db)
│   │   ├── services.py              runs scans in the background, builds site summaries
│   │   │
│   │   ├── scanner/                 1. FIND problems (from the outside, nothing installed)
│   │   │   ├── engine.py            runs every check, merges and scores
│   │   │   ├── findings.py          finding format, priorities P1–P4, scoring
│   │   │   ├── http.py              page fetching and HTML parsing
│   │   │   ├── wordpress.py         versions, updates, unused / abandoned / duplicate plugins
│   │   │   ├── vulns.py             known vulnerabilities (WPScan / Wordfence)
│   │   │   ├── security.py          HTTPS, headers, exposed files, XML-RPC, usernames
│   │   │   ├── assets.py            broken CSS / JS / images / fonts, mixed content
│   │   │   ├── render.py            real browser: JS errors, layout, speed, screenshots
│   │   │   ├── experience.py        UI and accessibility findings from the browser run
│   │   │   ├── performance.py       speed + Google PageSpeed
│   │   │   ├── seo.py               SEO basics and broken links
│   │   │   ├── email_dns.py         SPF, DMARC, DKIM, domain expiry
│   │   │   ├── malware.py           malware and blacklist checks (outside + inside via the Connector)
│   │   │   └── database.py          database health: WordPress (Connector), read-only MySQL for other platforms, outside timing
│   │   │
│   │   ├── agent/                   2. DECIDE and FIX
│   │   │   ├── policy.py            rules: what runs alone, what needs approval
│   │   │   ├── fixer.py             restore point → change → verify → keep or roll back
│   │   │   ├── verifier.py          before/after checks of key pages
│   │   │   ├── preview.py           preview a fix before approving (live preview / staging / dry run)
│   │   │   ├── brain.py             report headlines and failure diagnosis
│   │   │   ├── chat.py              "Ask the agent" chat with tools
│   │   │   └── llm.py               Claude connection (optional)
│   │   │
│   │   ├── reports/                 5. REPORT
│   │   │   ├── grading.py           A–F grades, parameter checklist, Core Web Vitals, quick wins
│   │   │   ├── builder.py           health report and monthly report documents (HTML → PDF), CSV
│   │   │   ├── monthly.py           monthly care report data
│   │   │   └── export.py            PDF rendering, branding, email
│   │   │
│   │   ├── connector/client.py      3. TALK to WordPress (signed requests to the plugin)
│   │   └── monitor/                 4. WATCH 24/7
│   │       ├── scheduler.py         page checks, daily scans, incidents, monthly reports
│   │       ├── alerts.py            email and Slack/Discord/Google Chat alerts
│   │       └── status_page.py       public status page
│   │
│   ├── tests/                       pytest suite + a mock WordPress site
│   ├── cli.py                       health check from the command line
│   └── requirements.txt
│
├── dashboard/                       Web UI (plain HTML/CSS/JS, no build step)
│   ├── index.html
│   └── assets/  app.css · app.js
│
├── wordpress-plugin/isigma-connector/   PHP plugin installed on each WordPress site
│   ├── isigma-connector.php         plugin entry point
│   ├── includes/                    auth · api · inventory · playbooks · backup · changes · hardening ·
│   │                                malware scanner · firewall · admin page + dashboard widget
│   ├── uninstall.php
│   └── readme.txt
│
├── deploy/                          Docker: Dockerfile · docker-compose.yml
├── docs/                            WORDPRESS_INTEGRATION · SECURITY_AND_MALWARE · DATABASE_OPTIMIZATION · REPORTS_AND_GRADES ·
│                                    ARCHITECTURE · DEPLOYMENT
│
├── start.ps1 · start.sh             one-command start (Windows / macOS-Linux)
├── .env.example                     settings template (copy to .env)
└── README.md
```

Created at runtime and not part of the source (ignored by git): `.venv/` (Python packages),
`data/` (database, screenshots), `.env` (your keys).

## Safety model

- **Rules decide, the AI explains.** `agent/policy.py` decides per site and per fix: automatic,
  approval, or human. Autonomy per site: *Report only*, *Approve every fix*, *Safe autopilot*.
- **Allowlisted playbooks only.** The plugin cannot run arbitrary code, SQL or shell commands.
- **Restore point before every change**, verification on the live site (and staging first when
  connected), automatic rollback on any regression, and a receipt with proof.
- **Signed requests** (HMAC-SHA256, 5-minute window, replay protection). Fixes are off in the
  plugin until the site owner allows them, and can be switched off at any time.

More: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)
