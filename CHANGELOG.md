# Changelog

## iSigma 2.2.2 (December 2026)

- **Fix progress in the Fix center.** A scoreboard with a stacked bar: fixed automatically (Autopilot), fixed after
  your approval, fixed manually, against what is still open (ready for the agent, being fixed, needs a manual fix),
  with the percentage resolved. One change shared by several issues counts once. `GET /api/sites/{id}` now returns
  `fix_stats`.
- **"Please fix this manually".** When a fix failed or was rolled back, or the agent never makes that change, the
  Fix center says so in plain words and offers **Mark as fixed manually** (one issue, or the bulk selection; also a
  new choice in Resolve…). The next health check confirms it, or reopens the issue with a "Still found" note.
  New endpoint `POST /api/sites/{id}/findings/resolve-many`. "Update package not available" now explains the
  licence of paid plugins.
- **Bulk selection in approvals.** Fixes waiting for approval are grouped by area with tick boxes, "Select all in
  <area>", **Approve selected** and **Decline selected** (`approve-all` takes `fix_ids`; new `approvals/decline`).
  The Fix center has a **Select all** button and "Select all here" in "Needs you or an expert".
- Fix rows with several buttons wrap them instead of squeezing the issue text.

- **Bulk actions on All sites.** Tick sites (or the header box for the whole page, then "Select all N sites that
  match" for every page of a search or filter) and run one action on all of them: Run health check, How the agent
  fixes (report only / approve every fix / safe autopilot), Pause or Resume monitoring, Export CSV, Delete. Every
  action asks for confirmation and lists the sites; delete removes each site's checks, fixes, receipts, reports and
  schedules. The selection survives search, filters and pages. New endpoint `POST /api/sites/bulk-action`; a company
  admin can never touch another company's sites, and one failing site does not stop the others.
- **Pause monitoring** (bulk, or per site in Settings): a paused site gets no key-page monitoring, automatic health
  checks, monthly report or scheduled email reports until it is resumed; its history is kept. New "Paused" filter.

- **Connector download fixed.** `/api/download/connector.zip` answered `{"detail": "Sign in required"}` because a
  plain download link does not carry the sign-in token. The zip is the plugin's public source code (no keys: each
  WordPress site creates its own Site Key), so it is now served without signing in, before or after payment, with
  `Cache-Control: no-store` so it is always the current version.
- **Connect WordPress no longer opens guessed `/wp-admin/...` links.** Many sites use their own sign-in address or a
  separate admin domain. The panel now explains each step inside WordPress (Plugins → Add New Plugin → Upload Plugin,
  Replace current with uploaded, Settings → iSigma Connector), plus an FTP route when uploads are blocked.
- **Approved fixes are confirmed inside WordPress.** After a setting change, update, delete or deactivate, iSigma reads
  WordPress back through the Connector and keeps the change only when it is really there ("Change confirmed inside
  WordPress" in the receipt); otherwise it rolls back.
- Approving a fix on a site without a connected Connector now explains what to do and leaves the fix waiting, instead
  of starting it and failing. "Approve all" skips such fixes instead of erroring.
- The Connector follows a site that redirects (http → https, example.com → www) and remembers the real address.
- A public `.git` folder is no longer offered as a one-click fix (the Connector cannot remove it); it is a task for
  the developer.

## iSigma 2.2.1 (December 2026)

- **PDF report restructured for business readers.** Clean header (website, report version and date only; the
  report ID moved to the footer, the app version is gone). Plain-language headline and summary with no measurements
  or alarming words. Order: summary and recommended fix order, grades by area, "What needs attention" (each important
  issue with why it matters, how to fix it, where exactly we found it, who and effort), speed, a compact list of
  optional improvements, and a technical appendix for the developer.
- **More exact findings.** Accessibility issues show the exact failing HTML (an untitled iframe names the service,
  e.g. "Google Map"), page weight names the heaviest files, XML-RPC shows the tested address, and the security-header
  fix lists the exact header lines. A CSP `frame-ancestors` rule now counts as clickjacking protection.
- **No false "failed files".** Requests the browser cancelled itself (`net::ERR_ABORTED`) and network errors on
  other companies' servers (trackers, chat widgets) are no longer reported as broken files.
- Structural accessibility best practices (regions, landmarks, heading order) are marked optional.
- **False positives that repeated across many sites, removed:**
  - Google Tag Manager's hidden `<noscript>` frame (and other known services: reCAPTCHA, Facebook pixel, Bing, HubSpot…)
    was reported as "Invisible iframe loading another site" malware on every page. Now ignored; a real hidden frame
    is still found, and reported once with the list of pages instead of once per page.
  - The WordPress version was read from jQuery (3.7.1) or jQuery UI (1.13.3) file versions, giving "WordPress 3.7.1 is
    behind". Only WordPress's own files are used now; unknown is reported as unknown.
  - "Google is told not to index the site" is no longer critical on staging addresses (staging, dev, test…), where it is correct.
  - A browser network time-out is no longer reported as "the page did not finish loading".
  - The DMARC evidence now says the record is missing and shows the record to add.
- **Saved reports are corrected too:** at start-up, older checks drop the findings above and their scores are recalculated.
- Headlines name each site's own main problem (no more identical headlines for different sites).
- Prices are shown in US dollars ($29 / $79 / $249 a month); `ISIGMA_CURRENCY` still changes the currency.

## iSigma 2.2.0 (December 2026)

- **Landing page** at `/`: 3D globe hero (three.js, the page works without it), a live free health check, scroll
  reveals, parallax, 3D tilt cards, the one-stop features, why iSigma, how it works, a live fix timeline, platforms
  orbit, Admin/Developer preview, reports, pricing (from the server) and FAQ. The dashboard moved to `/app`.
- **Accounts.** A super admin (default `indu@isigma`, set with `ISIGMA_SUPERADMIN_EMAIL` / `ISIGMA_SUPERADMIN_PASSWORD`;
  the dashboard asks to change the starting password) sees and runs everything exactly as before. Companies register
  at `/register`, pay at `/checkout`, then get their own dashboard that starts empty and only ever shows their own
  sites (every site, fix, report and schedule is checked against the company). Passwords are PBKDF2 hashes, sessions
  are random tokens stored as SHA-256, and sign-in is rate limited.
- **Payments:** Razorpay (UPI, cards, net banking, wallets), Stripe Checkout (cards) and bank transfer / invoice
  (confirmed by the super admin). A test mode activates accounts without payment on a local install only.
  Plans and prices are in `backend/isigma/billing.py`; the currency is `ISIGMA_CURRENCY` (default USD).
  Paying activates the company for one month; plans limit the number of websites.
- **Companies page** for the super admin: sign-ups over 30 days, active and pending companies, revenue, plans,
  and for every company its websites, health checks, fixes, last sign-in, payments and activity. Add, suspend or
  reactivate companies and confirm bank transfers.
- The free check on the landing page allows 6 checks per hour per visitor.
- Set `ISIGMA_LOGIN=false` to run without accounts, as before.

## iSigma 2.1.0 (December 2026)

- **Admin and Developer mode** (switch at the top of every page, Admin is the default). Admin shows the health
  grade, a GTmetrix-style speed grade, Web Vitals and every problem in plain words (what it means, who fixes it,
  "Fix it for me"), with Summary / Speed / Problems / History tabs. Developer adds fix steps, evidence, policy and
  risk tiers, the parameter checklist, server and database internals and the technical sections.
  The Admin site overview is one calm page: the grade and what it means, four tiles (health, speed, problems,
  online), the grade of each area, what to do next (fixes waiting for your OK and the top problems), quick
  actions (report, PDF, email now, email schedule) and what was fixed recently. The setup checklist is only
  shown in Developer mode.
- **Scheduled email reports.** Each site can run a full health check daily, weekly or monthly at a chosen time
  (in your time zone) and email the PDF to up to 20 addresses. "Send a report now", a delivery history, and 3
  retries 10 minutes apart when the email fails (without re-running the check). Fleet page: *Scheduled reports*.
- **Email set up in the dashboard** (Gmail, Outlook, Zoho, Brevo, SendGrid or any SMTP server) with a test email.
  The password is stored only in the local database and never sent back to the browser. `.env` SMTP still works.
- **Speed grade like GTmetrix:** 70% Performance (Lighthouse's scoring curves on the phone test, or Google's own
  Lighthouse score when PageSpeed ran) + 30% Structure (speed best practices passed), plus fully loaded time,
  page size and requests. Shown in the dashboard, the PDF and the email; the health grade is unchanged.
- New dependency `tzdata` (time zones on Windows).
- **Reports you can follow to the end.** A new test follows every fix instruction of a report on a test site and
  checks the site again: every issue is resolved. Sites that are not WordPress now get fix steps for their own code
  and hosting (sitemap, meta tags, caching, images, scripts) instead of WordPress plugin advice, and Admin mode says
  "Your developer (exact steps in the report)" instead of "connect WordPress" for them.

## iSigma 2.0.0 · Connector 1.5.0 (December 2026)

### Dashboard
- **Layout for any number of sites.** The left sidebar is the same on every page: *Fleet* (Command center,
  All sites, Fix center, Activity & receipts, Needs attention), *Tools* (Free health check, Add a site) and the
  5 most recent sites. **All sites** has search, filters (needs approval, fix running, grade D/F, incidents, not
  connected, Connector update), sorting and pages of 25. **Fix center** and **Activity** work across every site.
- **Inside a site**, a light section menu sits next to the content, grouped as *Act*, *Inspect*, *Share* and
  *Set up*, with badges. A searchable site switcher (type a name, arrows, Enter) keeps you on the same section.
  The horizontal tab strip is gone.
- Each page opens with its name and one line on what it is for. On phones the sidebar is a drawer (☰) and
  sections are a dropdown.
- Command palette (Ctrl+K or /), "What's new" window once per version, styled dialogs for every action,
  notifications with a countdown, animated page entrance, live progress for every fix with a result screen.
- Approving checks WordPress live first (connected, fixes allowed, where the change is written).
- Getting-started checklist per site; floating "Approve selected" bar in the Fix center.

### Report accuracy (see docs/REPORT_ACCURACY.md)
- Tested against two websites with known problems: all 14 planted problems found; the clean site reports nothing
  but "no HTTPS", also with the real browser and the accessibility test.
- Checks that did not run (browser blocked, no vulnerability feed or Safe Browsing key, DNS timeout, database not
  analyzed) are shown as "not checked" with the reason, never as passed. A DNS timeout is no longer "no SPF record".
- Fixed a false alarm: cookies with an expiry date were reported as "without the Secure flag", and only one cookie
  was checked. Every cookie is now checked; reports show cookie names, never values.
- Every issue is reflected in the checklist (new parameters for cookies, secret keys, source maps, PHP/CMS versions,
  soft 404s, third-party scripts, database tables and server; the rest under "Other checks").
- One grade wording everywhere; the headline never contradicts the grade; resolved issues leave score, counts,
  checklist and headline together. `python backend/verify_reports.py` re-checks every stored report (read-only).

### Versioned, presentable reports
- **Every health check is a new report version** (v1, v2, v3…) with a report ID (e.g. ISG-LARAVEL-20261210-V3).
  The cover shows version, ID, check time, platform, how the site was checked and the iSigma version; every PDF page
  has a footer with site, version, report ID and page number; file names include the version.
- **Contents list**, **Report history** (every version with grade, score change and issues) and the agent's work.
- Reports read right for sites that are not WordPress: "Your developer (exact fix included)" instead of Connector
  wording, areas without applicable checks show "Not applicable" instead of a grade, WordPress-only checklist and
  database rows are left out.
- Reports page: **Health report versions** table with PDF / View for every version; the report page shows its version.

### Every kind of website
- **Adding a site asks what it is built with**: iSigma takes a quick look, suggests the platform with the evidence
  (e.g. "Vue, found in the page code") and the owner confirms or picks another: WordPress, JavaScript app, PHP site,
  other CMS, hosted builder, static HTML or something else. Bulk adds detect each site or use one platform for all.
- **WordPress sites choose how they are checked**: website link only (nothing to install) or link + iSigma Connector
  (inside view and fixes, as before). Existing sites and the Connector work exactly as before.
- **Platform checks on top of the standard health check** (see backend/isigma/scanner/platform.py):
  JavaScript apps (content without JavaScript, public source maps, bundle size, framework version, hydration errors),
  PHP (end-of-life PHP, debug pages, PHP warnings, public Composer / artisan / log files), other CMS (version files,
  end-of-life versions, default admin address), hosted builders (apps and third-party scripts; server settings run by
  the platform are shown but do not lower the grade), static sites. Every site: secret keys published in the code,
  soft 404s.
- Reports show the platform, how the site was checked, and a checklist of the platform checks. Sites that are not
  WordPress get a "How it's checked" page instead of "Connect WordPress", and are never flagged as "not connected".

### Database and reports
- **Database bloat report** (Database tab): largest tables, space by owner (core, each plugin, leftovers), what the clutter
  is made of, autoload against the 800 KB budget, and database size over time. Hover any bar or point for details.
- **Common database problems** checklist (14 problems WordPress and PHP sites run into most): problem found, worth a
  look, OK, or not checked yet, with what was found for each.
- Every health report (dashboard, PDF and printable) has a **Server, hosting and database** section: hosting facts,
  cached vs uncached page build time, the largest tables and the common-problems checklist.
- **Add many sites at once**: paste up to 500 addresses or load a .txt / .csv file; invalid, duplicate and already
  monitored addresses are reported, not added. Health checks run 3 at a time, the rest wait in line.

### Fixes
- Design fixes are written into WordPress itself: the Elementor element's own setting, or Additional CSS in a
  marked block. Every rule targets one element and is counted on the key pages before it is applied.
- Image optimization with WordPress's image editor; Wordfence issues and other security / image / cache
  plugins are read.

### Security (Connector 1.5.0)
- Firewall: strict signed check for iSigma's own route, JSON / REST bodies and cookies inspected, triple
  decoding, PHP uploads blocked, runs before other plugins from a must-use loader.
- Login protection: REMOTE_ADDR unless a proxy is chosen; XML-RPC and application passwords counted;
  multicall off; one error for wrong username or password.
- Malware scan: wp-config.php, .htaccess, .user.ini; minified JS; large files (head and tail); new backdoor
  signatures; batched database scan including Elementor / ACF data, hidden and new administrators and wp_cron.
- Signatures v2 (method + query), strict timestamps, optional IP allowlist.
- New setting: stop PHP from running in the uploads folder.

### Reports
- Executive summary, who-fixes-what, the agent's recent work; iSigma logo; report branding settings removed.

### Upgrade
1. Restart iSigma (`./start.sh` or `.\start.ps1`).
2. Upload Connector 1.5.0 on each site (Connect WordPress → Download zip → Plugins → Add New → Upload →
   *Replace current with uploaded*). Restart iSigma **before** uploading the Connector.
