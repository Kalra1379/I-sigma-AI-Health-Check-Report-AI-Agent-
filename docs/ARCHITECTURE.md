# Architecture

```
                         ┌──────────────────────── iSigma platform (Python) ────────────────────────┐
 Browser dashboard  ───▶ │ FastAPI (backend/isigma/main.py)                                          │
 (dashboard/)            │   ├─ services.py        scans in the background, site summaries           │
                         │   ├─ scanner/           outside checks (no install needed)                │
                         │   │    engine.py → wordpress · security · assets · render (Chromium) ·    │
                         │   │                performance · seo · experience (UI + a11y) · email_dns  │
                         │   ├─ agent/                                                                │
                         │   │    policy.py   rules decide: auto / approval / human  (rules win)     │
                         │   │    fixer.py    baseline → staging → restore point → change → verify   │
                         │   │                → keep or roll back → receipt                           │
                         │   │    verifier.py before/after checks of key pages                        │
                         │   │    brain.py · chat.py · llm.py   Claude (optional) or rule engine      │
                         │   ├─ connector/client.py   HMAC-signed calls to the plugin                │
                         │   ├─ monitor/scheduler.py  15-min key-page checks, daily scans, incidents │
                         │   └─ db.py  SQLite document store (data/isigma.db)                         │
                         └───────────────────────────────────┬──────────────────────────────────────┘
                                                             │ signed POST /wp-json/isigma/v1/*
                         ┌───────────────────────────────────▼──────────────────────────────────────┐
                         │ WordPress: iSigma Connector plugin (PHP)                                  │
                         │   auth (HMAC, 5-min window, nonce replay block) · inventory + health ·     │
                         │   allowlisted playbooks · restore points · change log of ALL updates ·     │
                         │   hardening toggles · settings page with local Restore buttons             │
                         └───────────────────────────────────────────────────────────────────────────┘
```

## The agent loop

1. **Detect**: scanner (outside) + Connector inventory (inside) → findings, each with category,
   severity, P1–P4 priority, business impact, action, and an optional playbook.
2. **Decide**: `policy.decide(site, finding)` → `auto`, `approval`, `report`, `human` or `manual`.
   The AI never overrides this.
3. **Test**: staging copy first, when connected.
4. **Apply**: the Connector takes a restore point, then runs the playbook.
5. **Verify**: caches purged, key pages compared before/after (status, PHP errors, title, CSS/JS,
   JS errors, broken images, phone layout, LCP).
6. **Keep or roll back** automatically; diagnosis written by Claude or rules.
7. **Receipt**: timeline, checks, screenshots, restore point, policy reason.

## Guardrails

- The model proposes; playbooks execute. No free-form shell, SQL, PHP or file edits.
- The policy engine runs on every action, including actions requested in chat.
- Signed, scoped requests; the plugin refuses anything unsigned, expired or replayed.
- Writes are off in the plugin until the site owner allows them.
- Restore point before every change, including host auto-updates (backed up by the plugin's
  `upgrader_pre_install` hook).
- Site content (HTML, changelogs, logs) is passed to Claude as data inside `<data>` and the system
  prompt forbids following instructions found in it.
- Connector keys never leave the server; the API returns only `connected: true`.
- Only `data/screenshots` is served publicly; the database is not.

## Security layer

- `scanner/malware.py`: outside signatures, cloaking, redirects, Spamhaus / Safe Browsing; inside scan
  driven through the Connector's chunked `malware-scan` route.
- `agent/fixer.py` → `integrity_checks`: after every update or reinstall, the installed files must match
  the official WordPress.org release, otherwise the change is rolled back.
- `agent/preview.py`: live preview through a private token, staging test, or dry run.
- Plugin: `class-isigma-malware.php` (scanner), `class-isigma-firewall.php` (WAF, login limits, security
  events), preview tokens in `class-isigma-hardening.php`.
- `monitor/alerts.py` and `monitor/status_page.py`: alerts and the public status page.

## Scoring

Each category starts at 100 and loses points per finding (critical 40, high 18, medium 8, low 3).
Overall = weighted mean (security 22%, speed 16%, updates 14%, malware 12%, UI 12%, SEO 9%,
accessibility 9%, email 6%). Any critical finding caps the overall score at 49.

## Why it stands out

| Others | iSigma |
|---|---|
| Dashboards alert or bulk-update; you test | Every change is verified on real pages and rolled back automatically |
| Security plugins see security only | One score across security, broken UI/CSS, speed, SEO, accessibility, email |
| Host AI fixers work only on their hosting | Works on any host through a small plugin |
| Reports list technical events | Plain-language report: what it means for the business, what we would do, who fixes it |
| Auto-updates by the host break checkout silently | Every update is backed up first and can be undone in one click, by the agent or in WordPress |
| "AI" that can run anything | AI decides and explains; only allowlisted, reversible playbooks act; rules win |
