# Connect a WordPress site to iSigma, end to end

This guide uses `https://dizi.stagingnexus.com` (Hostinger, LiteSpeed, WordPress 6.9) as the example.
It takes about 10 minutes the first time.

```
 Your computer or server                         Your WordPress site
┌───────────────────────────┐   signed HTTPS   ┌──────────────────────────────┐
│ iSigma (python, port 8000)│ ───────────────▶ │ /wp-json/isigma/v1/*         │
│  scanner · agent · policy │                  │ iSigma Connector plugin      │
│  dashboard · monitor      │ ◀─────────────── │  inventory · playbooks ·     │
└───────────────────────────┘   JSON results   │  restore points · hardening  │
                                               └──────────────────────────────┘
```

iSigma always calls the site; the site never needs to reach iSigma. So you can run iSigma on your
laptop to try it, and later move it to a server for 24/7 monitoring (see [DEPLOYMENT.md](DEPLOYMENT.md)).

---

## Step 1: Start iSigma

Windows (PowerShell), inside the project folder:

```powershell
.\start.ps1
```

macOS / Linux:

```bash
./start.sh
```

The first run creates `.venv`, installs the packages and the headless Chromium used for the
real-browser checks (about 2–3 minutes). Then open **http://localhost:8000**.

Optional: put your keys in `.env` (copied from `.env.example`). Everything works without keys:

| Key | What it adds |
|---|---|
| `ANTHROPIC_API_KEY` | Claude writes the report summaries, diagnoses failed fixes and powers the chat with tools. Without it the built-in rule engine does all of this. |
| `WPSCAN_API_TOKEN` or `WORDFENCE_API_KEY` | Matches every plugin/theme version against known vulnerabilities (CVE). Without it iSigma still flags outdated, abandoned and closed plugins. |
| `PAGESPEED_API_KEY` | Higher Google PageSpeed quota. |
| `ISIGMA_ADMIN_TOKEN` | Password-protects the dashboard and API. **Set this before putting iSigma on the internet.** |

## Step 2: Add the site and run the outside health check

1. Click **+ Add a site** and enter `https://dizi.stagingnexus.com` (pasting the `/wp-admin` link also works; iSigma strips it).
2. Choose the autonomy level:
   - **Report only**: the agent explains and recommends, and you can still press Fix on any item.
   - **Approve every fix**: nothing changes without your OK.
   - **Safe autopilot**: low-risk, reversible fixes run on their own; risky ones wait for you.
3. The first health check runs straight away (20–60 s): security, broken CSS/JS/UI, speed on phones,
   SEO, accessibility, domain/email and WordPress versions. This needs no plugin.

## Step 3: Install the iSigma Connector plugin

1. In iSigma open the site → **Connect WordPress** → **Download isigma-connector.zip**
   (or zip the folder `wordpress-plugin/isigma-connector` yourself).
2. Go to `https://dizi.stagingnexus.com/wp-admin/plugin-install.php?tab=upload`
   → **Choose file** → `isigma-connector.zip` → **Install Now** → **Activate Plugin**.
3. Go to **Settings → iSigma Connector**
   (`https://dizi.stagingnexus.com/wp-admin/options-general.php?page=isigma`).
4. Click **Copy key**.
5. Tick **Allow iSigma to apply fixes** and **Save**. Leave it unticked if you want read-only
   monitoring first. You can switch it off at any time; iSigma then cannot change anything.

## Step 4: Paste the key in iSigma

Back in iSigma → **Connect WordPress** → paste the key → **Connect**.

iSigma calls `/wp-json/isigma/v1/status` with a signed request. If it succeeds you see
**Connected · Fixes allowed**, and a new health check starts. This time it also sees:

- inactive (unused) plugins and themes → **removal** fixes
- exact versions and available updates → **update** fixes
- PHP version, debug display, file editor, admin accounts, default user role, autoloaded data,
  expired transients, overdue cron jobs, disk space

## Step 5: Tell the agent which pages earn money

**Settings → Key pages**: one per line, for example

```
/contact
/packages
```

After every change the agent loads the home page plus these pages and checks: HTTP status,
PHP critical-error text, page title, every CSS/JS file, JavaScript errors, broken images,
phone layout and speed. If anything regressed, the change is rolled back automatically.

## Step 6: Let it fix

- **Health report → Fix** on any item, or **Fix all safe issues now**.
- **Approvals**: major updates, payment/login plugins, script deferring and the
  "allow search engines" switch always wait here.
- **Fixes and receipts**: every change, with a timeline, the checks it passed, before/after
  screenshots and the restore point. **Undo this change** restores it.
- **Ask the agent** (bottom right): "what's wrong?", "why is it slow on phones?",
  "fix all safe issues". Chat fixes go through the same policy engine.

What the agent can do through the Connector (each with a restore point):

| Playbook | Examples | Automatic on Autopilot? |
|---|---|---|
| `update_plugin`, `update_theme` | Contact Form 7 6.1.4 → 6.2.6, Elementor 4.4.1 → 4.4.2 | Yes for minor/patch; major or payment/login plugins need approval |
| `update_core` | WordPress 6.9.12 → 6.9.13 | Patch releases yes; 6.9 → 7.x needs approval |
| `delete_plugin`, `delete_theme` | Remove inactive plugins and unused themes (one default theme kept) | Yes. Active plugins are refused |
| `toggle` | Security headers, XML-RPC off, hide usernames, hide versions, file editor off, hide PHP errors, https content/redirect, lazy loading, browser cache, gzip, emoji script off, SEO basics, sitemap | Yes, except `defer_js` and `allow_indexing` |
| `clear_cache` | Object cache, LiteSpeed, WP Rocket, W3TC, Super Cache, SiteGround, Elementor CSS | Yes |
| `cleanup_database` | Expired transients | Yes |
| `delete_file` | Moves readme.html, debug.log, exposed backups to a private quarantine | Yes |
| `fill_missing_alt` | Image descriptions from titles/file names | Yes |

Things the agent never does: run arbitrary PHP/SQL/shell, edit theme code, delete active
plugins, change DNS or hosting. Those become tasks for you or an expert, shown in the report.

## Step 7 (recommended): Staging first

Hostinger: **hPanel → Websites → WordPress → Staging → Create staging**. Install and connect the
Connector on the staging copy too (it has its own key), then in iSigma **Connect WordPress →
Optional: staging copy** paste the staging URL and key. Every fix now runs on staging, is verified
there, and only then goes to the live site.

## Step 7a: Security, malware and the Fix center

- **Security & malware**: scan for malware now, blacklist status, firewall and login protection, security events, restore points.
- **Fix center**: approve fixes one by one, tick several and **Approve selected**, or **Approve all**; press **Preview** to see the effect first.
- **Monitoring**: interval, keyword check, alert email / Slack / Discord webhook, public status page.

If the site still runs Connector 1.0.0 the dashboard shows "Update the iSigma Connector": download the zip
again and upload it in WordPress with **Replace current with uploaded**.
Full guide: [SECURITY_AND_MALWARE.md](SECURITY_AND_MALWARE.md).

## Step 7b: Reports and the wp-admin widget

- **Site → Reports**: download the health report (PDF, HTML, CSV), generate monthly reports.
- **Settings → Report branding**: your company name, logo and colour on every report.
- **Site → Settings → Client email**: monthly PDF emailed on the 1st (needs SMTP in `.env`).
- In **WordPress → Dashboard**, administrators now see a **Website health · iSigma** widget (grade,
  area grades, top issues) and a **Health: B (84)** badge in the admin bar, updated after every check.
  Set `ISIGMA_PUBLIC_URL` in `.env` so its buttons link to the report.

Full explanation of grades, the checklist and Core Web Vitals: [REPORTS_AND_GRADES.md](REPORTS_AND_GRADES.md).

## Step 8: 24/7 protection

While iSigma runs, it checks key pages every 15 minutes and runs a full health check every 24 hours
(both configurable). If pages fail twice in a row, an incident opens. The Connector records every
plugin/theme change, **including your host's automatic updates and updates done by a person in
wp-admin, with a backup of the old version**. On Autopilot the agent restores the version from just
before the failure, verifies the site and writes a receipt. Otherwise it puts the restore in
Approvals.

To make this truly 24/7, run iSigma on a server instead of a laptop: see [DEPLOYMENT.md](DEPLOYMENT.md).

---

## Notes for this specific site (from its first scan)

- `<meta name='robots' content='noindex, nofollow'>` is set. Normal for a **staging** site.
  If this becomes the live site, approve **Let search engines index the site** (or untick
  Settings → Reading → "Discourage search engines").
- LiteSpeed Cache is active (`x-litespeed-cache: hit`). The agent purges it after every change,
  so verification sees the new page.
- The contact form's submit button makes the page 519 px wide on a 390 px phone screen.
  That is a CSS fix in Elementor (expert task), not something the agent changes on its own.
- Email for `stagingnexus.com` has no SPF or DMARC record. Those are DNS records you add in the
  domain's DNS panel (the report shows the exact record).

## Troubleshooting

| Message | Fix |
|---|---|
| *The iSigma Connector plugin is not active on this site* | Activate the plugin; check that `https://yoursite/wp-json/` opens. |
| *Invalid signature* | The key was regenerated or mistyped. Copy it again from Settings → iSigma Connector. |
| *Request expired* | The server clock of the WordPress host or of the iSigma machine is wrong by more than 5 minutes. |
| *Unexpected response … firewall* | A security plugin or Cloudflare rule blocks `/wp-json/isigma/v1/`. Allow that path. |
| *Fixes are switched off* | Tick "Allow iSigma to apply fixes" in WordPress. |
| *WordPress cannot write files directly* | Add `define('FS_METHOD', 'direct');` to `wp-config.php` or ask the host to fix file permissions. |
| *No update is available* for a premium plugin | Activate its licence so WordPress can see the update. |

Uninstalling the plugin removes its settings, restore points and quarantine folder.
