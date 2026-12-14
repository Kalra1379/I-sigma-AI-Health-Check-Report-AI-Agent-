"""Check every health report iSigma has made: the report must say exactly what the health check found.

Read-only: nothing in the data is changed. Run it any time (the server may keep running):

    python backend/verify_reports.py

Checks, for every finished health check: the score equals what its findings give; a critical issue caps it at
49 (F); the grade letter and label match the score; the report shows that score, the right issue count and every
issue; each area's checklist fails exactly when the area has issues; the headline never says "good shape" below
80; reports of unreachable sites never show a grade.
"""
import copy
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from isigma import db, services
from isigma.reports import builder, export, grading
from isigma.scanner.findings import score

problems, n = [], 0
for raw in db.find("scans", None, limit=2000):
    if raw.get("status") != "done":
        continue
    s = copy.deepcopy(raw)
    site = db.get("sites", s["site_id"]) if s.get("site_id") else None
    services.enrich(s, site)
    html = builder.health_report(s, site, export.branding())
    text = re.sub(r"<[^>]+>", " ", html)
    n += 1
    tag = f"{s['id']} {s['url'][:40]}"
    if s.get("reachable") is False:
        if "grade" in text.lower() and "No grade" not in text:
            problems.append((tag, "unreachable report shows a grade"))
        continue
    real = [f for f in s["findings"] if f["severity"] != "info" and not f.get("resolution")]
    exp = score([f for f in s["findings"] if not f.get("resolution")])
    if s["score"]["overall"] != exp["overall"]:
        problems.append((tag, f"score {s['score']['overall']} != findings {exp['overall']}"))
    if f'{s["score"]["overall"]}</b><span class="mut">/100' not in html:
        problems.append((tag, "overall score missing from report"))
    if not re.search(r"Issues\s*</span>\s*<b>" + str(len(real)) + "</b>", html):
        problems.append((tag, "issue count differs"))
    for f in real:
        if builder.e(f["title"]) not in html:
            problems.append((tag, "issue missing: " + f["title"][:60]))
        elif not f.get("impact") or not f.get("action"):
            problems.append((tag, "issue without meaning or fix: " + f["title"][:60]))
        elif builder.e(f["action"]) not in html:
            problems.append((tag, "fix steps missing from the report: " + f["title"][:60]))
    g = s["grades"]
    if g["grade"]["letter"] != grading.grade(s["score"]["overall"])["letter"]:
        problems.append((tag, "grade letter mismatch"))
    if any(f["severity"] == "critical" for f in real) and s["score"]["overall"] > 49:
        problems.append((tag, "critical issue but score above 49"))
    for cat, c in g["checklist"].items():
        k = sum(1 for f in real if f["category"] == cat)
        fails = sum(1 for i in c["items"] if i["status"] == "fail")
        if (k == 0) != (fails == 0):
            problems.append((tag, f"checklist {cat}: {k} issues but {fails} failed parameters"))
    head = (s.get("narrative") or {}).get("headline", "")
    if "good shape" in head and s["score"]["overall"] < 80:
        problems.append((tag, f"headline '{head}' but score {s['score']['overall']}"))
print(f"{n} reports checked, {len(problems)} problems")
for p in problems[:40]:
    print("  ", p)
sys.exit(1 if problems else 0)
