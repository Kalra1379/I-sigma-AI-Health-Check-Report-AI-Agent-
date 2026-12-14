# How iSigma keeps health reports accurate

A report is only useful if every number in it can be trusted. These rules are enforced in code and checked
by automated tests on every change.

## 1. Every finding is real (tested against sites with known problems)

`backend/tests/accuracy_sites.py` runs two small websites during the tests:

| Site | What it contains | What the test requires |
|---|---|---|
| **bad** | 14 planted problems: no title, no description, no H1, broken link, robots.txt blocking everything, broken stylesheet and script, image without alt, public `.env` with a password, version headers, no security headers, an AWS key in the page, soft 404s, end-of-life PHP | every planted problem is reported |
| **good** | the same kind of site done right | **nothing** is reported except "no HTTPS" (the test server is plain http), also with the real browser and the accessibility test |

## 2. A check that did not run is "not checked", never "passed"

The scan records which checks actually ran (`checks_ran`). In the parameter checklist:

| If this did not run | These parameters show **?** with the reason, instead of ✓ |
|---|---|
| Real browser (blocked by bot protection, failed to load) | phone load time, layout shift, JavaScript errors, failed files, phone fit, tap targets, text size, page loads |
| Accessibility test (axe) | contrast, link and button names, heading order, frame titles |
| Vulnerability feed (no WPScan / Wordfence key) | "No known-vulnerable components" |
| Google Safe Browsing key / Spamhaus lookup | the blocklist parameters |
| DNS / domain registry did not answer | SPF, DMARC, DKIM / domain expiry (a DNS timeout is never reported as "no SPF record") |
| Database not analyzed | database parameters (not applicable on non-WordPress sites without a read-only connection) |

## 3. The report says exactly what the scan found

- The score is computed from the findings only (penalties per severity, weighted by area); a **critical** issue
  caps the overall score at **49 (F)**.
- One wording everywhere: the score label is the grade label (A Excellent, B Good, C Fair, D Poor, F Failing).
- The headline never contradicts the grade ("good shape" only for A and B).
- Every issue appears in the report; each area's checklist fails exactly when that area has issues (issues that
  no named parameter covers are listed as "Other checks").
- Issues the owner resolved (false positive / accepted risk) leave the score, the counts, the checklist, the
  headline and the issue lists together, and are listed under "Resolved by the owner".
- The dashboard and the PDF are built from the same data, so they always show the same numbers.
- Unreachable or bot-blocked sites get a "could not be checked" report with the reason, never a grade.
- Reports never contain cookie values or full secret keys (only names and masked samples).

## 4. Check all existing reports at any time

```
python backend/verify_reports.py
```

Read-only. It rebuilds every report in your data and checks the rules above, then prints
`N reports checked, 0 problems` (or the exact problem and report).

## 5. Following the report fixes the site

`backend/tests/test_followthrough.py` checks the problem site, then checks it again after its owner followed every
fix instruction in the report (`fixed_app` in `tests/accuracy_sites.py`; each change quotes the report). The test
requires that:

- every issue in the report has a meaning for the business and a concrete fix, and the report prints both;
- after following the fixes, **every** reported issue is gone (only "no HTTPS" stays, because the test server is
  plain http), every area that could be fixed scores 100, and the "what changed" comparison lists each issue as
  resolved with nothing new;
- sites that are not WordPress get fix steps for their own code and hosting, never "install a plugin" or
  "connect WordPress".

`verify_reports.py` also checks, for every stored report, that each issue's fix steps are printed in the report.
