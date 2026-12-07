"""Monthly care report: what changed in a calendar month for one site.

Start vs end health (grade and score per category), every fix with proof, updates and
removals, uptime, incidents, speed trend, issues still open, decisions waiting, next steps.
"""
from __future__ import annotations

import calendar
import time
from datetime import datetime

from .. import db
from . import grading


def month_bounds(month: str) -> tuple[float, float]:
    y, m = (int(x) for x in month.split("-"))
    start = datetime(y, m, 1).timestamp()
    end = datetime(y, m, calendar.monthrange(y, m)[1], 23, 59, 59).timestamp()
    return start, end


def previous_month(now: float | None = None) -> str:
    d = datetime.fromtimestamp(now or time.time())
    y, m = (d.year, d.month - 1) if d.month > 1 else (d.year - 1, 12)
    return f"{y:04d}-{m:02d}"


def current_month() -> str:
    return datetime.now().strftime("%Y-%m")


def build(site: dict, month: str) -> dict:
    sid = site["id"]
    start, end = month_bounds(month)
    scans = sorted([s for s in db.find("scans", sid, limit=500) if s.get("status") == "done" and s.get("reachable", True)],
                   key=lambda s: s.get("started") or s["created"])
    in_month = [s for s in scans if start <= (s.get("started") or s["created"]) <= end]
    before = [s for s in scans if (s.get("started") or s["created"]) < start]
    first = before[-1] if before else (in_month[0] if in_month else None)
    last = in_month[-1] if in_month else (before[-1] if before else None)

    fixes = [f for f in db.find("fixes", sid, limit=1000) if start <= f["created"] <= end]
    done = [f for f in fixes if f["status"] == "verified"]
    checks = [c for c in db.find("checks", sid, limit=5000) if start <= c["created"] <= end]
    incidents = [i for i in db.find("incidents", sid, limit=200) if start <= i["created"] <= end]
    approvals = [f for f in db.find("fixes", sid, limit=300) if f["status"] == "awaiting_approval"]

    up = sum(1 for c in checks if c["ok"])
    end_summary = grading.summary(last) if last else None
    compare = grading.compare(last, first) if first and last and first["id"] != last["id"] else None
    speed = [{"t": s.get("started") or s["created"], "lcp": (s.get("metrics") or {}).get("lcp_mobile_ms"),
              "score": s["score"]["overall"]} for s in in_month]
    open_issues = [f for f in (last or {}).get("findings", []) if f["severity"] != "info"]

    def kind(f):
        p = f["playbook"]
        return ("Updates" if p.startswith("update_") else "Removed unused components" if p.startswith("delete_")
                else "Security and speed settings" if p == "toggle" else "Maintenance")
    groups: dict[str, list] = {}
    for f in done:
        groups.setdefault(kind(f), []).append(f)

    hours_saved = round(sum({"update_plugin": .25, "update_theme": .25, "update_core": .5, "delete_plugin": .2,
                             "delete_theme": .2, "toggle": .3, "rollback": 1.0}.get(f["playbook"], .15) for f in done)
                        + sum(1.0 for i in incidents if i.get("fix_id") and i.get("status") == "resolved"), 1)
    next_steps = []
    for a in approvals[:3]:
        next_steps.append({"text": f"Approve or decline: {a['change']}", "who": "You"})
    for f in open_issues[:6]:
        who = "iSigma agent" if f.get("fix") else ("Our experts" if f.get("owner") == "expert" else "You")
        next_steps.append({"text": f"{f['title']}: {f['action']}", "who": who, "priority": f["priority"]})

    return {
        "id": f"rep_{sid}_{month}", "site_id": sid, "kind": "monthly", "month": month,
        "month_label": datetime.strptime(month, "%Y-%m").strftime("%B %Y"),
        "generated": time.time(),
        "start": {"score": first["score"]["overall"], "grade": grading.grade(first["score"]["overall"]),
                  "date": first.get("started") or first["created"]} if first else None,
        "end": {"score": last["score"]["overall"], "grade": grading.grade(last["score"]["overall"]),
                "date": last.get("started") or last["created"], "scan_id": last["id"]} if last else None,
        "summary": end_summary, "compare": compare,
        "scans": len(in_month), "speed": speed,
        "fixes": {"verified": len(done), "rolled_back": sum(f["status"] == "rolled_back" for f in fixes),
                  "blocked": sum(f["status"] == "blocked" for f in fixes), "total": len(fixes),
                  "groups": {k: [{"change": f["change"], "date": f["created"], "id": f["id"],
                                  "receipt": f.get("receipt_no")} for f in v] for k, v in groups.items()},
                  "list": [{"id": f["id"], "change": f["change"], "status": f["status"], "date": f["created"],
                            "receipt": f.get("receipt_no"), "trigger": f.get("trigger")} for f in fixes]},
        "uptime": {"percent": round(up / len(checks) * 100, 2) if checks else None, "checks": len(checks), "passed": up},
        "incidents": [{"date": i["created"], "detail": i.get("detail"), "status": i.get("status"),
                       "diagnosis": i.get("diagnosis"),
                       "minutes": round(((i.get("resolved") or i["created"]) - i["created"]) / 60) if i.get("resolved") else None}
                      for i in incidents],
        "approvals": [{"id": a["id"], "change": a["change"], "reason": a.get("reason")} for a in approvals],
        "open_issues": len(open_issues), "hours_saved": hours_saved, "next_steps": next_steps,
    }


def generate(site: dict, month: str) -> dict:
    rep = build(site, month)
    db.put("reports", rep)
    db.log_event(site["id"], f"Monthly report for {rep['month_label']} generated", "info", report_id=rep["id"])
    return rep
