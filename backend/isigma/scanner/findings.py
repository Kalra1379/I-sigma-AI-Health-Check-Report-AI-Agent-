"""The single shape every check produces, so the policy engine, the agent and the
report all speak the same language."""
from __future__ import annotations

import hashlib
from typing import Any

CATEGORIES = {
    "security": "Security",
    "malware": "Malware & blacklist",
    "updates": "Updates & plugins",
    "performance": "Speed",
    "ui": "UI & broken parts",
    "seo": "SEO",
    "accessibility": "Accessibility",
    "email": "Domain & email",
}
# Weight of each category in the overall health score.
WEIGHTS = {"security": 0.22, "malware": 0.12, "updates": 0.14, "performance": 0.16, "ui": 0.12,
           "seo": 0.09, "accessibility": 0.09, "email": 0.06}
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
PENALTY = {"critical": 40, "high": 18, "medium": 8, "low": 3, "info": 0}
PRIORITY = {"critical": "P1", "high": "P2", "medium": "P3", "low": "P4", "info": "P4"}


def stable_id(text: str, digits: int = 8) -> str:
    """Same id for the same item in every scan and after every restart (Python's hash() changes per process)."""
    return str(int(hashlib.sha1((text or "").encode()).hexdigest(), 16) % 10 ** digits)


def finding(
    id: str,
    category: str,
    title: str,
    severity: str,
    impact: str,
    action: str,
    detail: str = "",
    evidence: Any = None,
    playbook: str | None = None,
    params: dict | None = None,
    effort: str = "",
    needs_connector: bool = True,
    owner: str = "agent",
) -> dict:
    """owner: 'agent' (iSigma can fix it), 'you' (needs the site owner, e.g. DNS), 'expert' (human work)."""
    assert category in CATEGORIES, category
    assert severity in SEVERITY_ORDER, severity
    return {
        "id": id,
        "category": category,
        "title": title,
        "severity": severity,
        "priority": PRIORITY[severity],
        "impact": impact,
        "action": action,
        "detail": detail,
        "evidence": evidence,
        "fix": {"playbook": playbook, "params": params or {}, "needs_connector": needs_connector}
        if playbook else None,
        "effort": effort,
        "owner": owner if playbook or owner != "agent" else "you",
    }


def score(findings: list[dict]) -> dict:
    cats = {}
    for c in CATEGORIES:
        fs = [f for f in findings if f["category"] == c]
        pen = sum(PENALTY[f["severity"]] for f in fs)
        cats[c] = {
            "label": CATEGORIES[c],
            "score": max(0, 100 - pen),
            "count": len([f for f in fs if f["severity"] != "info"]),
            "worst": min((f["severity"] for f in fs), key=lambda s: SEVERITY_ORDER[s], default=None),
        }
    overall = round(sum(cats[c]["score"] * w for c, w in WEIGHTS.items()))
    # A critical finding caps the overall score: a fast site with an open hole is not healthy.
    if any(f["severity"] == "critical" for f in findings):
        overall = min(overall, 49)
    # same words as the A–F grade, so the dashboard, PDF and emails never disagree
    label = ("Excellent" if overall >= 90 else "Good" if overall >= 80 else "Fair" if overall >= 70
             else "Poor" if overall >= 60 else "Failing")
    return {"overall": overall, "label": label, "categories": cats}


def sort_findings(findings: list[dict]) -> list[dict]:
    cat_rank = {c: i for i, c in enumerate(WEIGHTS)}
    return sorted(findings, key=lambda f: (SEVERITY_ORDER[f["severity"]], cat_rank.get(f["category"], 9)))
