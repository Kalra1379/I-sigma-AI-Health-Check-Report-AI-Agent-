"""PDF rendering, the fixed iSigma report identity, and optional email delivery."""
from __future__ import annotations

import base64
import importlib.util
from functools import lru_cache
from pathlib import Path

import asyncio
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


async def pdf(html: str) -> bytes:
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
                                      footer_template='<div style="font-size:8px;color:#9aa1ad;width:100%;text-align:center">'
                                                      'Page <span class="pageNumber"></span> of <span class="totalPages"></span></div>')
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
def mail_enabled() -> bool:
    return bool(os.getenv("SMTP_HOST"))


def send_mail(to: str, subject: str, html: str, attachments: list[tuple[str, bytes, str]] = ()) -> None:
    """attachments: (filename, bytes, mime e.g. 'application/pdf')."""
    host = os.getenv("SMTP_HOST")
    if not host:
        raise RuntimeError("Email is not configured (set SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM)")
    msg = EmailMessage()
    msg["From"] = os.getenv("SMTP_FROM") or os.getenv("SMTP_USER", "")
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content("Your website report is attached. Open the PDF to read it.")
    msg.add_alternative(html, subtype="html")
    for name, data, mime in attachments:
        maintype, subtype = mime.split("/", 1)
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    port = int(os.getenv("SMTP_PORT", "587"))
    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=30) as s:
            if os.getenv("SMTP_USER"):
                s.login(os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD", ""))
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=30) as s:
            s.starttls()
            if os.getenv("SMTP_USER"):
                s.login(os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD", ""))
            s.send_message(msg)


def email_summary_html(title: str, lines: list[str], b: dict) -> str:
    items = "".join(f"<li>{line}</li>" for line in lines)
    return (f'<div style="font-family:Segoe UI,Arial,sans-serif;max-width:560px;color:#111827">'
            f'<h2 style="color:{b["accent"]}">{title}</h2><ul>{items}</ul>'
            f'<p style="color:#6b7280;font-size:13px">The full report is attached as a PDF.<br>{b["company"]}</p></div>')
