"""Turn browser rendering results and page markup into UI and accessibility findings."""
from __future__ import annotations

from collections import Counter

from ..agent import patches
from .findings import finding
from .http import Page

AXE_PLAIN = {
    "color-contrast": "Text with too little contrast against its background",
    "image-alt": "Images without a text description",
    "link-name": "Links with no readable text",
    "button-name": "Buttons with no readable label",
    "label": "Form fields without a label",
    "html-has-lang": "Page language is not declared",
    "document-title": "Page has no title",
    "heading-order": "Headings skip levels",
    "landmark-one-main": "No main content region",
    "region": "Content outside page regions",
    "aria-hidden-focus": "Hidden elements can still be focused by keyboard",
    "duplicate-id": "Duplicate element IDs",
    "meta-viewport": "Zooming is disabled on phones",
    "list": "Lists are not marked up correctly",
    "frame-title": "Embedded frames have no title",
}


def attach_patches(findings: list[dict]) -> list[dict]:
    """Give UI and accessibility findings an agent fix (a reversible ui_patch) where one is safe."""
    for f in findings:
        if f.get("fix"):
            continue
        ev = f.get("evidence")
        extra = {"targets": ev} if isinstance(ev, list) and ev and isinstance(ev[0], dict) and "sel" in ev[0] else {}
        if extra:
            ev = [t.get("sel") for t in ev]
        p = patches.build(f["id"], ev, extra)
        if p:
            f["fix"] = {"playbook": "ui_patch", "params": p, "needs_connector": True}
            f["owner"] = "agent"
            f["action"] = p["label"] + " (applied in WordPress itself, scoped to the affected elements only, reversible). " + f["action"]
    return findings


def ui_findings(r: dict) -> list[dict]:
    out: list[dict] = []
    if not r.get("available"):
        return out
    d, m = r["desktop"], r["mobile"]
    if d.get("blocked") or m.get("blocked"):
        who = d.get("blocked") or m.get("blocked")
        out.append(finding("ui.browser_blocked", "ui", f"Browser checks were stopped by {who}", "info",
                           "The host shows automated browsers a robot challenge, so iSigma could not test JavaScript errors, "
                           "phone layout and real loading speed. Real visitors are not affected.",
                           "Allow iSigma in the host's bot protection (SiteGround: Site Tools → Security → Bot protection / "
                           "ask support to allowlist the iSigma server IP; Cloudflare: a WAF skip rule for the iSigma server IP), "
                           "or connect WordPress so the inside checks still run.", detail=f"Blocked by {who}", owner="you"))
        return out
    if d.get("error"):
        out.append(finding("ui.render_error", "ui", "The page did not finish loading in a real browser", "high",
                           "Visitors on slow connections may see a blank or half-built page.",
                           "Check the server and any script that blocks loading.", detail=d["error"], owner="expert"))
        return out
    errs = list(dict.fromkeys(d.get("page_errors", []) + m.get("page_errors", [])))
    console = [e for e in d.get("console_errors", []) if "favicon" not in e.lower()]
    if errs:
        out.append(finding("ui.js_errors", "ui", f"{len(errs)} JavaScript error{'s' if len(errs) > 1 else ''} while the page loads",
                           "high", "A script crash can stop menus, sliders, add-to-cart buttons or forms from working.",
                           "Find which plugin or theme file throws the error; roll back its last update or fix the code.",
                           detail=" | ".join(errs[:4]), evidence=errs[:10], playbook="clear_cache", params={},
                           effort="30–60 minutes"))
    elif len(console) >= 3:
        out.append(finding("ui.console_errors", "ui", f"{len(console)} errors in the browser console", "low",
                           "Usually harmless, but often the first sign of a broken feature or blocked file.",
                           "Review the errors and fix the files or services they point to.",
                           detail=" | ".join(console[:4]), evidence=console[:10], owner="expert"))
    failed = [f for f in d.get("failed_requests", []) if f.get("type") in ("stylesheet", "script", "image", "font", "xhr", "fetch")
              and "google-analytics" not in f["url"] and "doubleclick" not in f["url"]]
    if failed:
        kinds = Counter(f["type"] for f in failed)
        out.append(finding("ui.failed_requests", "ui", f"{len(failed)} files failed while the page loaded in a browser",
                           "high" if kinds.get("stylesheet") or kinds.get("script") else "medium",
                           "Missing styles or scripts are the usual cause of a page that suddenly looks or behaves broken.",
                           "Restore or relink the files; clear caches so pages stop referencing old optimised files.",
                           detail="; ".join(f"{f['type']}: {f['url'].split('?')[0][-80:]} ({f.get('status') or f.get('error')})"
                                            for f in failed[:6]), evidence=failed[:20], playbook="clear_cache", params={},
                           effort="15–30 minutes"))
    for view, res in (("desktop", d), ("phone", m)):
        lay = res.get("layout") or {}
        if lay.get("brokenImages"):
            b = lay["brokenImages"]
            out.append(finding(f"ui.broken_images_{view}", "ui", f"{len(b)} images show as broken on {view}", "medium",
                               "Visitors see empty boxes where products or photos should be.",
                               "Re-upload the missing images or fix their links.",
                               detail="; ".join(f"{x['selector']} → {x['src'].split('/')[-1][:50]}" for x in b[:5]),
                               evidence=b, effort="15 minutes", owner="expert"))
    ml = m.get("layout") or {}
    if ml.get("overflowPage") and ml.get("overflow"):
        out.append(finding("ui.mobile_overflow", "ui",
                           f"The page is wider than a phone screen ({ml['scrollWidth']}px vs {ml['viewport']}px)", "high",
                           "Phone visitors can scroll sideways and parts of the page are cut off, which looks broken.",
                           "Fix the elements that stick out (usually a fixed width, a wide table or an embedded video).",
                           detail="; ".join(f"{o['selector']} ({o['width']}px wide)" for o in ml["overflow"][:5]),
                           evidence=ml["overflow"], effort="30–60 minutes", owner="expert"))
    if len(ml.get("smallTargets") or []) >= 5:
        out.append(finding("ui.tap_targets", "ui", f"{len(ml['smallTargets'])}+ buttons or links are too small to tap on phones",
                           "low", "Visitors miss small links and tap the wrong one, especially in menus and footers.",
                           "Make tap targets at least 24×24 px (44×44 recommended).",
                           detail="; ".join(f"{t['selector']} {t['size']} “{t['text']}”" for t in ml["smallTargets"][:5]),
                           evidence=ml["smallTargets"], effort="30 minutes", owner="expert"))
    if (ml.get("smallText") or 0) > 20:
        out.append(finding("ui.small_text", "ui", f"{ml['smallText']} pieces of text are smaller than 12px on phones", "low",
                           "Small text is hard to read and Google flags it as not mobile-friendly.",
                           "Increase the base font size on mobile to at least 16px.", effort="15 minutes", owner="expert",
                           evidence=ml.get("smallTextEls") or None))
    return out


def accessibility_findings(r: dict, home: Page) -> list[dict]:
    out: list[dict] = []
    axe = (r.get("desktop") or {}).get("axe") if r.get("available") and not (r.get("desktop") or {}).get("blocked") else None
    if axe:
        for v in sorted(axe, key=lambda v: ["critical", "serious", "moderate", "minor"].index(v.get("impact") or "minor")):
            sev = {"critical": "high", "serious": "medium", "moderate": "low", "minor": "low"}[v.get("impact") or "minor"]
            fixable = v["id"] == "image-alt"
            out.append(finding(f"a11y.{v['id']}", "accessibility",
                               f"{AXE_PLAIN.get(v['id'], v['help'])} ({v['nodes']})", sev,
                               "People using screen readers, keyboards or zoom cannot use this part of the page. "
                               "It also creates legal risk under accessibility laws (ADA, AODA, EAA).",
                               "Generate text descriptions for images from their file names and page context."
                               if fixable else v["help"] + ".",
                               detail="; ".join(v.get("sample") or []), evidence=v.get("targets") or v.get("sample"),
                               playbook="fill_missing_alt" if fixable else None, params={},
                               effort="10 minutes" if fixable else "30–60 minutes",
                               owner="agent" if fixable else "expert"))
        return out
    # Fallback without a browser: markup checks on the home page
    s = home.soup
    if not s:
        return out
    no_alt = [i for i in s.find_all("img") if i.get("alt") is None]
    if no_alt:
        out.append(finding("a11y.image-alt", "accessibility", f"Images without a text description ({len(no_alt)})",
                           "medium" if len(no_alt) > 5 else "low",
                           "Screen readers cannot describe these images, and Google cannot understand them.",
                           "Generate text descriptions for images from their file names and page context.",
                           playbook="fill_missing_alt", params={}, effort="10 minutes"))
    html = s.find("html")
    if html is not None and not html.get("lang"):
        out.append(finding("a11y.html-has-lang", "accessibility", "Page language is not declared", "low",
                           "Screen readers may read the page in the wrong accent.", "Set the lang attribute.", owner="expert"))
    inputs = [i for i in s.find_all(["input", "select", "textarea"]) if i.get("type") not in ("hidden", "submit", "button")]
    labelled = {l.get("for") for l in s.find_all("label")}
    unl = [i for i in inputs if i.get("id") not in labelled and not i.get("aria-label") and not i.get("placeholder")]
    if unl:
        out.append(finding("a11y.label", "accessibility", f"Form fields without a label ({len(unl)})", "medium",
                           "Screen-reader users do not know what to type, so they cannot contact you or buy.",
                           "Add visible labels to every form field.", owner="expert"))
    vp = (s.find("meta", attrs={"name": "viewport"}) or {}).get("content", "")
    if "user-scalable=no" in vp or "maximum-scale=1" in vp:
        out.append(finding("a11y.meta-viewport", "accessibility", "Zooming is disabled on phones", "medium",
                           "People with low vision cannot enlarge the text.", "Allow pinch-zoom in the viewport tag.",
                           owner="expert"))
    return out
