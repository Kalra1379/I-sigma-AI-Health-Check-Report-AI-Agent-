"""PDF rendering, the fixed iSigma report identity, and optional email delivery."""
from __future__ import annotations

import base64
import importlib.util
from functools import lru_cache
from pathlib import Path

import asyncio
from html import escape
import os
import smtplib
import sys
from email.message import EmailMessage


LOGO = Path(__file__).resolve().parents[3] / "dashboard" / "assets" / "logo.jpg"


@lru_cache(maxsize=1)
def logo_data_uri() -> str:
    """The iSigma logo embedded in reports (PDFs are rendered offline, so no external image links)."""
    try:
        return "data:image/jpeg;base64," + base64.b64encode(LOGO.read_bytes()).decode()
    except OSError:
        return ""


def branding() -> dict:
    """Every report, email and status page carries the iSigma identity (white-label settings were removed)."""
    return {"company": "iSigma", "accent": "#1f6fb2", "logo_url": logo_data_uri(), "contact_email": "",
            "website": "isigmasolutions.com", "footer_note": "Website care by iSigma · every change backed up, verified and reversible"}


async def pdf(html: str, footer: str = "") -> bytes:
    """Render a report to an A4 PDF with headless Chromium (same browser as the UI checks)."""
    if importlib.util.find_spec("playwright") is None:  # independent of the browser-checks switch
        raise RuntimeError("PDF export needs Playwright + Chromium: python -m playwright install chromium")

    async def _run() -> bytes:
        from playwright.async_api import async_playwright
        async with async_playwright() as p:
            b = await p.chromium.launch(args=["--no-sandbox"])
            try:
                page = await b.new_page()
                await page.set_content(html, wait_until="networkidle", timeout=30000)
                return await page.pdf(format="A4", print_background=True, prefer_css_page_size=True,
                                      display_header_footer=True, header_template="<span></span>",
                                      footer_template='<div style="font-size:8px;color:#9aa1ad;width:100%;padding:0 12mm;display:flex;justify-content:space-between">'
                                                      f'<span>{escape(footer)}</span>'
                                                      '<span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span></div>')
            finally:
                await b.close()

    def thread_main() -> bytes:
        loop = asyncio.ProactorEventLoop() if sys.platform == "win32" else asyncio.new_event_loop()
        try:
            return loop.run_until_complete(_run())
        finally:
            loop.close()
    return await asyncio.to_thread(thread_main)


# ---------------------------------------------------------------- email (optional)
# Settings saved in the dashboard (Settings → Email) win over the SMTP_* lines in .env.
MAIL_PRESETS = {
    "gmail": ("Gmail / Google Workspace", "smtp.gmail.com", 587, "Use an App Password (Google Account → Security → App passwords), not your normal password."),
    "outlook": ("Outlook / Microsoft 365", "smtp.office365.com", 587, "Your Microsoft 365 address and password (SMTP AUTH must be allowed for the mailbox)."),
    "zoho": ("Zoho Mail", "smtp.zoho.com", 465, "Your Zoho address and an app-specific password."),
    "brevo": ("Brevo (free 300 emails/day)", "smtp-relay.brevo.com", 587, "Brevo → SMTP & API → your SMTP login and SMTP key."),
    "sendgrid": ("SendGrid", "smtp.sendgrid.net", 587, "User name is literally 'apikey'; the password is your SendGrid API key."),
    "custom": ("Other SMTP server", "", 587, "Your host's SMTP server (cPanel, Hostinger, SiteGround…)."),
}


def mail_config() -> dict:
    from .. import db  # local import: keeps export importable on its own
    saved = db.get("settings", "mail") or {}
    if saved.get("host"):
        return {"host": saved["host"], "port": int(saved.get("port") or 587), "user": saved.get("user", ""),
                "password": saved.get("password", ""), "from": saved.get("from") or saved.get("user", ""),
                "provider": saved.get("provider", "custom"), "source": "dashboard"}
    if os.getenv("SMTP_HOST"):
        return {"host": os.getenv("SMTP_HOST"), "port": int(os.getenv("SMTP_PORT", "587")), "user": os.getenv("SMTP_USER", ""),
                "password": os.getenv("SMTP_PASSWORD", ""), "from": os.getenv("SMTP_FROM") or os.getenv("SMTP_USER", ""),
                "provider": "custom", "source": ".env"}
    return {}


def mail_enabled() -> bool:
    return bool(mail_config().get("host"))


def send_mail(to: str | list[str], subject: str, html: str, attachments: list[tuple[str, bytes, str]] = (),
              text: str = "Your website report is attached. Open the PDF to read it.") -> None:
    """attachments: (filename, bytes, mime e.g. 'application/pdf'). `to` may list several addresses."""
    cfg = mail_config()
    if not cfg.get("host"):
        raise RuntimeError("Email is not set up yet: open Settings → Email in iSigma (or set SMTP_HOST etc. in .env)")
    rcpt = [x.strip() for x in (to if isinstance(to, list) else str(to).split(",")) if x.strip()]
    msg = EmailMessage()
    msg["From"] = cfg["from"]
    msg["To"] = ", ".join(rcpt)
    msg["Subject"] = subject
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    for name, data, mime in attachments:
        maintype, subtype = mime.split("/", 1)
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    host, port = cfg["host"], cfg["port"]
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=30) as s:
            if cfg["user"]:
                s.login(cfg["user"], cfg["password"])
            s.send_message(msg, to_addrs=rcpt)
    else:
        with smtplib.SMTP(host, port, timeout=30) as s:
            s.starttls()
            if cfg["user"]:
                s.login(cfg["user"], cfg["password"])
            s.send_message(msg, to_addrs=rcpt)


def report_email_html(site_name: str, url: str, scan: dict, b: dict, schedule_label: str = "", dashboard: str = "") -> str:
    """The body of a scheduled report email: grade, score, what changed and the top issues in plain words."""
    g = scan.get("grades") or {}
    letter = (g.get("grade") or {}).get("letter", "–")
    label = (g.get("grade") or {}).get("label", "")
    col = {"A": "#12704e", "B": "#2f7d32", "C": "#b45309", "D": "#c2410c", "F": "#b42318"}.get(letter, "#64748b")
    if scan.get("reachable") is False:
        f = (scan.get("findings") or [{}])[0]
        body = (f'<p style="font-size:15px"><b>We could not check the site this time.</b></p>'
                f'<p>{escape(f.get("detail") or "")}</p><p>{escape(f.get("action") or "")}</p>')
    else:
        real = [f for f in scan.get("findings", []) if f["severity"] != "info" and not f.get("resolution")]
        cmp = scan.get("compare") or {}
        delta = cmp.get("score_delta")
        change = ("" if delta is None else
                  f'<p style="margin:6px 0 0;color:{"#12704e" if delta >= 0 else "#b42318"}">'
                  f'{"▲ +" if delta > 0 else "▼ " if delta < 0 else "= "}{delta} since the last check · '
                  f'{len(cmp.get("resolved", []))} fixed · {len(cmp.get("new", []))} new</p>')
        top = "".join(f'<li style="margin:6px 0"><b>{escape(f["title"])}</b><br><span style="color:#6b7280">{escape(f.get("impact") or "")}</span></li>'
                      for f in real[:3])
        sp = g.get("speed") or {}
        speed = (f'<td style="padding:8px 14px;border-left:1px solid #e5e7eb"><div style="color:#6b7280;font-size:12px">Speed grade</div>'
                 f'<b style="font-size:20px">{sp["grade"]["letter"]}</b> <span style="color:#6b7280">({sp["performance"]} % performance)</span></td>'
                 if sp.get("available") else "")
        body = (f'<table style="border:1px solid #e5e7eb;border-radius:10px;border-collapse:separate"><tr>'
                f'<td style="padding:8px 14px"><div style="color:#6b7280;font-size:12px">Health grade</div>'
                f'<b style="font-size:30px;color:{col}">{letter}</b> <b style="font-size:18px">{scan["score"]["overall"]}/100</b>'
                f' <span style="color:#6b7280">{escape(label)}</span></td>'
                f'<td style="padding:8px 14px;border-left:1px solid #e5e7eb"><div style="color:#6b7280;font-size:12px">Issues</div>'
                f'<b style="font-size:20px">{len(real)}</b></td>{speed}</tr></table>{change}'
                + (f'<h3 style="margin:18px 0 4px">Fix these first</h3><ol style="padding-left:18px;margin:0">{top}</ol>' if top
                   else '<p style="margin-top:14px">No issues found. 🎉</p>'))
    link = f'<p><a href="{escape(dashboard)}" style="color:{b["accent"]}">Open the site in iSigma</a></p>' if dashboard else ""
    return (f'<div style="font-family:Segoe UI,Arial,sans-serif;max-width:600px;color:#111827;line-height:1.45">'
            f'<h2 style="color:{b["accent"]};margin:0 0 2px">{escape(site_name)}: website health report</h2>'
            f'<p style="color:#6b7280;margin:0 0 14px">{escape(url)}{" · " + escape(schedule_label) if schedule_label else ""}</p>'
            f'{body}{link}<p style="color:#6b7280;font-size:13px;margin-top:18px">The full report is attached as a PDF.<br>'
            f'{escape(b["company"])} · {escape(b.get("footer_note", ""))}</p></div>')


def email_summary_html(title: str, lines: list[str], b: dict) -> str:
    items = "".join(f"<li>{line}</li>" for line in lines)
    return (f'<div style="font-family:Segoe UI,Arial,sans-serif;max-width:560px;color:#111827">'
            f'<h2 style="color:{b["accent"]}">{title}</h2><ul>{items}</ul>'
            f'<p style="color:#6b7280;font-size:13px">The full report is attached as a PDF.<br>{b["company"]}</p></div>')
