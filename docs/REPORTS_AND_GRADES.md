# Reports, grades and Core Web Vitals

This guide explains the reporting features, how grades are calculated, why Core Web Vitals
matter, and how everything shows up after you connect a WordPress site.

## 1. What you can download

| Report | Where | Formats | Contents |
|---|---|---|---|
| **Health report** (one check) | Site → **Reports**, or the buttons at the top of **Health report** | PDF, HTML, CSV | Overall grade A–F; grade per area; what changed since the last check; the 3 issues to fix first; quick wins; Core Web Vitals; parameter checklist; **every issue grouped by area** (Security, Updates & plugins, UI & broken parts, Speed, SEO, Accessibility, Domain & email); WordPress plugins and themes with versions and available updates; method |
| **Issue list** | same place | CSV (opens in Excel / Google Sheets) | One row per issue: priority, area, issue, business impact, fix, who fixes it, effort, technical detail |
| **Monthly care report** | Site → **Reports** → Generate | PDF, HTML | Grade at start and end of the month; score change per area; every fix with its receipt number, grouped into updates / removed components / security and speed settings; uptime; incidents; phone-speed trend; Core Web Vitals; next steps and decisions waiting |
| **Free health check** (no site added) | **Free health check** page | PDF, HTML, CSV | Same as the health report; ends with a "Want these fixed?" call to action (your lead magnet) |

- PDFs are rendered by the same headless Chromium the agent uses, so what you see in the browser is
  what the client gets. They are A4 with page numbers.
- **Monthly reports are created automatically** in the first days of each month for the previous
  month. If the site has a client email (Site → Settings) and SMTP is configured in `.env`, the PDF is
  emailed automatically. You can also press **Email** next to any monthly report.
- **White-label:** **Settings → Report branding** sets your company name, logo, accent colour, contact
  email, website and footer note on every report.

API (for automation): `GET /api/scans/{id}/report.pdf|html|csv` (add `?download=1`),
`POST /api/sites/{id}/reports/monthly {"month":"2026-11"}`, `GET /api/reports/{id}.pdf|html|json`,
`POST /api/reports/{id}/email`, `GET|PUT /api/branding`.

## 2. How grades work

Every area starts at 100 and loses points per issue: critical −40, high −18, medium −8, low −3.

| Grade | Score | Meaning |
|---|---|---|
| **A** | 90–100 | Excellent: nothing important to fix |
| **B** | 80–89 | Good: a few improvements |
| **C** | 70–79 | Fair: noticeable problems |
| **D** | 60–69 | Poor: problems that cost visitors or rankings |
| **F** | 0–59 | Failing: urgent problems |

The **overall grade** is a weighted average: Security 22%, Speed 16%, Updates & plugins 14%,
Malware & blacklist 12%, UI & broken parts 12%, SEO 9%, Accessibility 9%, Domain & email 6%. **Any critical issue caps the
overall score at 49 (F)** until it is fixed, because a fast site with an open hole is not healthy.

## 3. The parameter checklist ("is my site SEO-friendly?")

Each area is checked against named parameters. The report shows, for example, **SEO-friendly 7/11**.

| Area (checklist name) | Parameters checked |
|---|---|
| **SEO-friendly** | indexable · title 15–65 chars · meta descriptions · unique titles · one H1 · XML sitemap · canonical · Open Graph · structured data · mobile viewport · no broken internal links |
| **Secure** | HTTPS + valid certificate · http→https redirect · TLS 1.2+ · security headers · no exposed files · no known-vulnerable components · no closed plugins · XML-RPC closed · usernames hidden · versions hidden · no folder browsing · PHP supported* · PHP errors hidden* · file editor off* · safe default role* |
| **Fast** | LCP ≤ 2.5 s · CLS ≤ 0.1 · quick server response · compression · no render-blocking scripts · images < 300 KB · WebP/AVIF · lazy loading · image dimensions · browser caching · page weight < 3.5 MB · no duplicate plugins* · lean database* |
| **Works and looks right** | all stylesheets load · CSS without syntax errors · no JavaScript errors · scripts, images, fonts load · nothing fails while rendering · fits phone screens · tap targets big enough · readable text on phones · no insecure files |
| **Up to date** | core · plugins · theme up to date · no abandoned plugins · no unused plugins* · no unused themes* · cron running* · enough disk space* |
| **Accessible** | image descriptions · colour contrast · form labels · link and button names · page language · zoom allowed · heading order · frame titles |
| **Email reaches the inbox** | SPF · DMARC · DKIM · domain not expiring |
| **Malware-free** | no malicious or obfuscated scripts · no miners · no hidden spam links or iframes · no cloaking · no off-site redirects · not on Spamhaus · not flagged by Google Safe Browsing · core files intact* · plugin files intact* · no web shells* · no PHP in uploads* · no hijacked site address or injected database scripts* |

\* Needs the iSigma Connector (shown as "?" until the site is connected).

## 4. Core Web Vitals: what they are and why they matter

Core Web Vitals are Google's measures of how a page *feels* to a visitor.

| Metric | Measures | Good | Poor | Typical WordPress causes | What iSigma does |
|---|---|---|---|---|---|
| **LCP** Largest Contentful Paint | when the main content (hero image, headline) appears | ≤ 2.5 s | > 4 s | huge hero image, slow server, no page cache, render-blocking CSS/JS | flags heavy images and blocking files, lazy-loads below-the-fold media, purges caches, cleans the database |
| **INP** Interaction to Next Paint | how fast the page reacts to taps and clicks | ≤ 200 ms | > 500 ms | heavy JavaScript (page builders, sliders, chat widgets, trackers) | reports third-party scripts; can defer scripts (with approval) |
| **CLS** Cumulative Layout Shift | how much content jumps while loading | ≤ 0.1 | > 0.25 | images without width/height, late banners, web fonts | flags images without dimensions and layout shift |
| TBT Total Blocking Time (lab) | how long scripts freeze the page; stands in for INP when there is no real-user data | ≤ 200 ms | > 600 ms | same as INP | measured in the real-browser test |
| TTFB Time to First Byte | server response time | ≤ 0.8 s | > 1.8 s | no page cache, slow hosting, database bloat | cache purge, database cleanup |

**Benefits of passing them**
- **Search ranking:** Core Web Vitals are part of Google's page-experience signals. Between two
  similar pages, the faster and more stable one has an edge.
- **More customers:** visitors leave slow pages, especially on phones. Shorter load time means more
  people reach the form, the cart or the phone number.
- **Fewer mis-taps and less frustration:** stable layouts (CLS) stop people tapping the wrong button.
- **Lower bounce and better ad efficiency:** paid traffic lands on a page that loads instead of a blank screen.

**Where the numbers come from:** iSigma measures LCP, CLS, TBT and TTFB itself in a real Chromium
on a simulated phone (lab data). When Google has enough real-visitor data for the site, the
PageSpeed Insights field data (LCP, INP, CLS from the Chrome UX Report) is used instead. Add a
`PAGESPEED_API_KEY` for reliable access.

**Plugins that help on WordPress (pick one per job; two caches or two SEO plugins conflict,
which iSigma flags):**

| Job | Good options | Note for Hostinger sites like dizi.stagingnexus.com |
|---|---|---|
| Page cache + CSS/JS optimisation | LiteSpeed Cache (on LiteSpeed servers), WP Rocket, FlyingPress | Hostinger runs LiteSpeed: use **LiteSpeed Cache**, already serving this site |
| Image compression + WebP/AVIF | LiteSpeed Cache image optimisation, ShortPixel, Imagify, EWWW | LiteSpeed's built-in image optimisation avoids another plugin |
| SEO (titles, descriptions, sitemap, schema) | Yoast SEO, Rank Math, SEOPress | if none is installed, iSigma's "SEO basics" setting adds descriptions, canonical and social tags |
| Security firewall | Wordfence, Solid Security | iSigma adds headers and hardening without a heavy plugin |
| Backups | UpdraftPlus, host backups | iSigma's restore points cover plugin/theme changes, not full-site backups |

## 5. Ideas taken from competitors, and how iSigma covers them

| Seen in | Idea | In iSigma |
|---|---|---|
| WP Umbrella, ManageWP | white-label client reports, monthly email | Report branding + automatic monthly PDF + email |
| GTmetrix, Seobility, SEO site checkers | letter grades, named parameter checks | A–F grades per area, parameter checklist |
| PageSpeed Insights | Core Web Vitals pass/fail with field data | CWV block with lab + field data |
| ManageWP Safe Updates, WP Engine Smart Plugin Manager | visual check and rollback after updates | before/after verification on key pages, automatic rollback, receipts |
| Security plugins | security posture by priority | P1–P4 priorities, security checklist |
| SEO tools | CSV export of issues | issues as CSV for Excel |
| care-plan agencies | "what we did this month", hours saved | monthly report with fixes grouped, uptime, hours saved, next steps |

What iSigma adds that they do not combine: one grade across security, broken UI, speed, SEO,
accessibility and email; fixes applied by the agent with proof; and a report written for the
business owner.

## 6. How it looks after you connect a WordPress site

1. **In the iSigma dashboard**: the site card shows its grade; **Health report** has grades per
   area, Core Web Vitals, quick wins and the checklist; **Reports** has the downloads and monthly
   reports.
2. **Inside WordPress (new):** after every health check iSigma sends a summary to the Connector,
   and administrators see:
   - a **"Website health · iSigma"** widget on the wp-admin Dashboard:

     ```
     ┌──────────────────────────────────────────┐
     │ [ B ]  84 / 100 · Good                    │
     │        Checked 2 hours ago · CWV passed   │
     │ Security ............ B 82               │
     │ Updates & plugins ... A 94               │
     │ UI & broken parts ... B 85               │
     │ Speed ............... C 76               │
     │ SEO ................. B 81  ...          │
     │ Fix first:  P2 Product pages slow on…    │
     │ [Open full report] [iSigma dashboard]     │
     └──────────────────────────────────────────┘
     ```
   - a **"Health: B (84)"** badge in the admin bar.
   The buttons link to the live report and dashboard when `ISIGMA_PUBLIC_URL` is set in `.env`
   (the address where iSigma runs, e.g. `https://isigma.youragency.com`).
3. **For the client:** the monthly PDF arrives by email on the 1st, branded with your company.

To get the widget on an existing connection: update the plugin (upload the new
`isigma-connector.zip` from **Connect WordPress**, WordPress offers "Replace current with uploaded"),
then run a health check.

## 7. Ideas to improve the existing website (from its scan)

For dizi.stagingnexus.com the reports point to these, in order:

1. **Before launch:** turn search-engine indexing on (the staging `noindex` would hide the live site from Google).
2. **Phone speed (LCP 8 s → target 2.5 s):** compress and resize the hero background, serve WebP via
   LiteSpeed Cache image optimisation, enable LiteSpeed's CSS/JS optimisation, and lazy-load below-the-fold images.
3. **Phone layout:** the contact form's submit button is 375 px wide inside a 390 px screen with padding,
   making the page 519 px wide. In Elementor set the button width to 100% (or "auto") on mobile.
4. **Accessibility:** add labels to the "Phone Number" fields, raise contrast on the light buttons,
   give the footer icon links accessible names, and give the embedded map a title.
5. **SEO:** add meta descriptions and Open Graph (install Rank Math or Yoast, or let the agent turn on "SEO basics"),
   enable the sitemap, add LocalBusiness schema with the Toronto address.
6. **Email:** add SPF and DMARC records in the domain's DNS so form notifications reach the inbox.
7. **Updates:** Contact Form 7, Elementor, hostinger-reach and the Hello Elementor theme have updates;
   WordPress 7.x is a major update (approve after it passes on staging).

## 8. Settings for reports (`.env`)

```
ISIGMA_PUBLIC_URL=https://isigma.youragency.com   # links in the WordPress widget and emails
SMTP_HOST=smtp.yourmail.com                         # optional: email monthly reports
SMTP_PORT=587
SMTP_USER=reports@youragency.com
SMTP_PASSWORD=...
SMTP_FROM=Your Agency <reports@youragency.com>
PAGESPEED_API_KEY=...                               # optional: reliable field data for INP
```
