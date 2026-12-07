"""Talk to the agent about a site: "what's wrong?", "fix the safe things", "why is it slow?".

With a key, Claude runs a tool loop over a small set of iSigma tools. Any fix it asks
for still goes through the policy engine, so chat can never bypass approvals.
Without a key, an intent-based assistant answers from the same data.
"""
from __future__ import annotations

import json
import re

from .. import db, services
from ..scanner.findings import CATEGORIES
from . import fixer, llm, policy
from .brain import GUARD

TOOLS = [
    {"name": "get_health", "description": "Current health score, category scores and the top findings for this site.",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "list_findings", "description": "List findings, optionally for one category: " + ", ".join(CATEGORIES),
     "input_schema": {"type": "object", "properties": {"category": {"type": "string"}}, "additionalProperties": False}},
    {"name": "request_fix", "description": "Ask the fix engine to fix one finding by id. The policy engine decides if it "
     "runs now, waits for the owner's approval, or needs a person. Never promise a result before checking the reply.",
     "input_schema": {"type": "object", "properties": {"finding_id": {"type": "string"}}, "required": ["finding_id"],
                      "additionalProperties": False}},
    {"name": "fix_all_safe", "description": "Run every fix that policy allows automatically (low risk, reversible).",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "recent_fixes", "description": "Recent fixes with status (verified, rolled back, awaiting approval).",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
    {"name": "start_scan", "description": "Start a fresh full health check of the site.",
     "input_schema": {"type": "object", "properties": {}, "additionalProperties": False}},
]


def _scan(site: dict) -> dict | None:
    return db.get("scans", site["last_scan_id"]) if site.get("last_scan_id") else None


def _brief(f: dict, site: dict) -> dict:
    d = policy.decide(site, f)
    return {"id": f["id"], "title": f["title"], "severity": f["severity"], "category": f["category"],
            "impact": f["impact"], "action": f["action"], "who_fixes": d["decision"], "why": d["reason"]}


async def run_tool(site: dict, name: str, args: dict) -> dict:
    scan = _scan(site)
    if name == "get_health":
        if not scan:
            return {"error": "No health check yet. Use start_scan."}
        return {"score": scan["score"], "headline": (scan.get("narrative") or {}).get("headline"),
                "top": [_brief(f, site) for f in scan["findings"][:10]], "metrics": scan.get("metrics", {})}
    if name == "list_findings":
        if not scan:
            return {"error": "No health check yet."}
        c = args.get("category")
        return {"findings": [_brief(f, site) for f in scan["findings"] if not c or f["category"] == c][:30]}
    if name == "request_fix":
        f = next((x for x in (scan or {}).get("findings", []) if x["id"] == args.get("finding_id")), None)
        if not f:
            return {"error": "Unknown finding id"}
        r = await fixer.request(site, f, trigger="chat")
        return {"status": r.get("status"), "change": r.get("change"), "reason": (r.get("decision") or {}).get("reason") or r.get("reason")}
    if name == "fix_all_safe":
        if not scan:
            return {"error": "No health check yet."}
        auto = [f for f in scan["findings"] if f.get("fix") and policy.decide(site, f)["decision"] == "auto"]
        started = [await fixer.request(site, f, trigger="chat") for f in auto]
        return {"started": [s.get("change") for s in started if s.get("status") in ("queued", "running")],
                "count": len(started), "note": "Fixes run one at a time with a restore point and automatic rollback."}
    if name == "recent_fixes":
        return {"fixes": [{"change": f["change"], "status": f["status"], "when": f.get("finished") or f["created"]}
                          for f in db.find("fixes", site["id"], limit=15)]}
    if name == "start_scan":
        s = await services.start_scan(site, site["url"], autopilot=False)
        return {"scan_id": s["id"], "status": "started"}
    return {"error": "unknown tool"}


async def ask(site: dict, question: str, history: list[dict] | None = None) -> dict:
    question = question.strip()[:2000]
    if llm.enabled():
        sys = (GUARD + f" You manage the site {site['url']} (autonomy: {site.get('autonomy')}: "
               f"{policy.AUTONOMY.get(site.get('autonomy', 'approve'))}). Use tools to look things up before answering. "
               "Only use request_fix or fix_all_safe when the owner asks you to fix something. "
               "Keep answers under 150 words; use short lists when listing issues.")
        msgs = [{"role": m["role"], "content": m["content"]} for m in (history or [])[-8:]
                if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)]
        msgs.append({"role": "user", "content": question})
        actions = []
        for _ in range(8):
            msg = await llm.create(max_tokens=4000, system=sys, tools=TOOLS, messages=msgs,
                                   output_config={"effort": "low"})
            if msg is None:
                break
            if msg.stop_reason != "tool_use":
                return {"answer": llm.text_of(msg) or "Done.", "source": "claude", "actions": actions}
            msgs.append({"role": "assistant", "content": msg.content})
            results = []
            for b in msg.content:
                if getattr(b, "type", "") == "tool_use":
                    try:
                        out = await run_tool(site, b.name, dict(b.input or {}))
                    except Exception as e:
                        out = {"error": str(e)[:200]}
                    actions.append({"tool": b.name, "input": b.input, "result": out})
                    results.append({"type": "tool_result", "tool_use_id": b.id,
                                    "content": json.dumps(out, default=str)[:20000],
                                    "is_error": "error" in out})
            msgs.append({"role": "user", "content": results})
    return await rules_answer(site, question)


async def rules_answer(site: dict, q: str) -> dict:
    ql = q.lower()
    scan = _scan(site)
    if re.search(r"\b(scan|check again|re-?check|audit)\b", ql):
        r = await run_tool(site, "start_scan", {})
        return {"answer": "Started a fresh health check. It takes about a minute; the dashboard updates when it finishes.",
                "source": "rules", "actions": [{"tool": "start_scan", "result": r}]}
    if not scan:
        return {"answer": "I haven't checked this site yet. Ask me to “scan the site” or press Run health check.",
                "source": "rules", "actions": []}
    if re.search(r"\b(fix|repair|clean|update|remove)\b", ql) and re.search(r"\b(all|safe|everything|low)\b", ql):
        if not (site.get("connector") or {}).get("key"):
            n = sum(1 for f in scan["findings"] if f.get("fix"))
            return {"answer": f"I can fix {n} of these issues as soon as WordPress is connected. Open “Connect WordPress”, "
                              "install the iSigma Connector plugin and paste its Site Key (about 2 minutes).",
                    "source": "rules", "actions": []}
        r = await run_tool(site, "fix_all_safe", {})
        if not r.get("count"):
            return {"answer": "Nothing can be fixed automatically right now. Items that need approval are in Approvals; "
                              "items marked “you” or “expert” need a person.", "source": "rules", "actions": []}
        return {"answer": f"Started {r['count']} low-risk fixes: " + "; ".join(r["started"][:8]) +
                ". Each one gets a restore point and is rolled back automatically if any check fails.",
                "source": "rules", "actions": [{"tool": "fix_all_safe", "result": r}]}
    cat = next((c for c, words in {
        "security": "secur hack vuln attack safe malware ssl https", "performance": "slow speed fast load perform",
        "seo": "seo google rank search index", "ui": "broken css ui layout design display look mobile phone",
        "accessibility": "access a11y screen reader wcag ada", "updates": "update plugin theme version unused outdated",
        "email": "email spam dmarc spf dns domain"}.items() if any(w in ql for w in words.split())), None)
    fs = [f for f in scan["findings"] if f["severity"] != "info" and (not cat or f["category"] == cat)]
    if not fs:
        return {"answer": f"No open {CATEGORIES.get(cat, '').lower() or ''} issues in the last check "
                          f"({scan['score']['overall']}/100).", "source": "rules", "actions": []}
    lines = []
    for f in fs[:6]:
        d = policy.decide(site, f)
        who = {"auto": "I fix it automatically", "approval": "I fix it after you approve", "report": "connect the plugin and I can fix it",
               "human": "needs our expert", "manual": "needs you"}[d["decision"]]
        lines.append(f"• {f['title']} ({f['severity']}): {f['action']} → {who}.")
    head = (f"{CATEGORIES[cat]} score {scan['score']['categories'][cat]['score']}/100. " if cat
            else f"Health {scan['score']['overall']}/100. ")
    return {"answer": head + f"Top {min(6, len(fs))} of {len(fs)}:\n" + "\n".join(lines) +
            "\n\nSay “fix all safe issues” and I'll start the low-risk ones.", "source": "rules", "actions": []}
