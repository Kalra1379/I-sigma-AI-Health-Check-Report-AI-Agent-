"""The plugins the site already uses, as part of iSigma's picture (Connector 1.4+).

  Wordfence      its open scan issues are read (read-only) and shown in the report and the Fix
                 center next to iSigma's own malware findings: one place for everything.
  Security       Sucuri, Solid Security, All-In-One Security, MalCare, Jetpack Protect are detected,
                 so the report says which layer protects the site.
  Images         Smush, ShortPixel, EWWW, Imagify, Optimole, Converter for Media, LiteSpeed are
                 detected. Oversized originals in the media library get an agent fix that uses
                 WordPress's own image editor (originals backed up, results that are not smaller discarded).
"""
from __future__ import annotations

from ..connector.client import ConnectorError
from .findings import finding


async def fetch(connector) -> dict | None:
    if connector is None:
        return None
    try:
        r = await connector.call("integrations", {})
    except ConnectorError:
        return None  # Connector older than 1.4
    return r if r.get("ok") else None


def findings(info: dict | None) -> list[dict]:
    if not info:
        return []
    out = []
    wf = info.get("wordfence") or {}
    issues = wf.get("issues") or []
    if wf.get("open"):
        crit = [i for i in issues if i["level"] == "critical"]
        out.append(finding(
            "sec.wordfence_issues", "malware" if crit else "security",
            f"Wordfence reports {wf['open']} open issue{'s' if wf['open'] != 1 else ''}",
            "critical" if crit else "high" if any(i["level"] == "high" for i in issues) else "medium",
            "Wordfence's own scan found problems on this site that nobody has reviewed yet.",
            "Review them in WP Admin → Wordfence → Scan. iSigma's inside malware scan checks the same files: "
            "anything it can clean safely appears in the Fix center with a restore point.",
            detail="; ".join(i["message"] for i in issues[:5]), evidence=issues[:25], owner="expert"))
    im = info.get("images") or {}
    plugins = info.get("plugins") or []
    img_plugins = [p["name"] for p in plugins if p["kind"] == "images" and p["active"]]
    if (im.get("oversized") or 0) >= 3:
        top = im.get("top") or []
        out.append(finding(
            "perf.oversized_images", "performance",
            f"{im['oversized']} images in the media library are over 400 KB ({im.get('oversized_mb', 0)} MB in total)",
            "medium" if im["oversized"] >= 10 else "low",
            "Large originals slow down every page that shows them, mostly on phones and mobile data.",
            "Scale them down to 2048 px and recompress (quality 82) with WordPress's own image editor"
            + (f"; {', '.join(img_plugins)} keeps optimizing new uploads" if img_plugins else
               "; install an image plugin (e.g. Converter for Media for WebP) to optimize new uploads automatically") + ".",
            detail="; ".join(f"{t['file']} {t['kb']} KB {t['w']}×{t['h']}" for t in top[:5]),
            evidence=top, playbook="optimize_images",
            params={"ids": [t["id"] for t in top[:20]], "limit": 20, "max_px": 2048, "quality": 82, "count": min(20, len(top))},
            effort="2 minutes (agent)"))
    return out
