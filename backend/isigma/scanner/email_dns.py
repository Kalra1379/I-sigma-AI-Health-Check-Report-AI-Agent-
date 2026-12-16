"""Domain and email health: SPF, DMARC, DKIM, MX, and domain expiry (RDAP)."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import httpx

from .findings import finding

try:
    import dns.resolver
except ImportError:  # pragma: no cover
    dns = None

DKIM_SELECTORS = ["default", "google", "selector1", "selector2", "k1", "s1", "mail", "dkim", "hostingermail1",
                  "hostingermail2", "zoho", "mxvault"]


def _txt(name: str) -> list[str] | None:
    """TXT records; [] when the name has none, None when DNS could not be asked (timeout, no resolver)."""
    try:
        ans = dns.resolver.resolve(name, "TXT", lifetime=5)
        return [b"".join(r.strings).decode(errors="replace") for r in ans]
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except Exception:
        return None


def _mx(name: str) -> list[str]:
    try:
        return [str(r.exchange).rstrip(".") for r in dns.resolver.resolve(name, "MX", lifetime=5)]
    except Exception:
        return []


def registrable(host: str) -> str:
    parts = host.removeprefix("www.").split(".")
    if len(parts) > 2 and parts[-2] in ("co", "com", "org", "net", "gov", "ac", "edu") and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


async def _rdap(domain: str) -> dict:
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=True) as c:
            r = await c.get(f"https://rdap.org/domain/{domain}")
        if r.status_code != 200:
            return {}
        for e in r.json().get("events", []):
            if e.get("eventAction") == "expiration":
                exp = datetime.fromisoformat(e["eventDate"].replace("Z", "+00:00"))
                return {"expires": exp.date().isoformat(), "days_left": (exp - datetime.now(timezone.utc)).days}
    except Exception:
        pass
    return {}


async def check(host: str) -> tuple[list[dict], dict]:
    out: list[dict] = []
    domain = registrable(host)
    info: dict = {"domain": domain}
    if dns is None:
        info["error"] = "DNS checks unavailable (dnspython not installed)"
        return out, info
    import ipaddress
    try:
        ipaddress.ip_address(host)
        info["error"] = "The address is an IP, not a domain: email checks do not apply"
        return out, info
    except ValueError:
        pass
    spf, dmarc, mx = await asyncio.gather(asyncio.to_thread(_txt, domain), asyncio.to_thread(_txt, f"_dmarc.{domain}"),
                                          asyncio.to_thread(_mx, domain))
    if spf is None or dmarc is None:
        info["error"] = "DNS did not answer in time: SPF / DMARC / DKIM could not be checked"
        info["domain_expiry"] = await _rdap(domain)
        return out, info
    spf = [t for t in spf if t.lower().startswith("v=spf1")]
    dmarc = [t for t in dmarc if t.lower().startswith("v=dmarc1")]
    info.update(mx=mx, spf=spf[0] if spf else None, dmarc=dmarc[0] if dmarc else None)
    dkim = []
    if mx:
        res = await asyncio.gather(*(asyncio.to_thread(_txt, f"{s}._domainkey.{domain}") for s in DKIM_SELECTORS))
        dkim = [s for s, r in zip(DKIM_SELECTORS, res) if any("p=" in t for t in (r or []))]
    info["dkim_selectors"] = dkim
    if not spf:
        out.append(finding("mail.spf", "email", "No SPF record for your domain", "high" if mx else "medium",
                           "Order confirmations, contact-form replies and invoices may go to spam, and anyone can send email pretending to be you.",
                           "Add one DNS TXT record listing the services allowed to send your email, then send test emails.",
                           detail="Suggested: v=spf1 include:<your mail provider> ~all", effort="15 minutes", owner="you"))
    elif len(spf) > 1:
        out.append(finding("mail.spf_multi", "email", "Two SPF records conflict", "medium",
                           "With more than one SPF record, receiving servers treat both as invalid.",
                           "Merge them into one record.", detail=" | ".join(spf), owner="you"))
    elif spf[0].rstrip().endswith("+all"):
        out.append(finding("mail.spf_all", "email", "SPF allows anyone to send as your domain (+all)", "high",
                           "This makes spoofed emails look legitimate.", "Change +all to ~all or -all.", owner="you"))
    if not dmarc:
        out.append(finding("mail.dmarc", "email", "Order and contact emails may land in spam (no DMARC)", "medium",
                           "Gmail and Yahoo now require DMARC for reliable delivery. Customers may not receive order and shipping emails.",
                           "Add one DNS record and send test emails to confirm they reach the inbox.",
                           detail=f"No DMARC record found at _dmarc.{domain}. Record to add: TXT \"v=DMARC1; p=none; rua=mailto:dmarc@{domain}\"",
                           effort="15 minutes", owner="you"))
    if mx and not dkim:
        out.append(finding("mail.dkim", "email", "No DKIM signature found for common mail providers", "low",
                           "DKIM proves your emails were not changed in transit; without it more mail lands in spam.",
                           "Turn on DKIM in your email provider and publish the record they give you.",
                           detail="checked selectors: " + ", ".join(DKIM_SELECTORS[:6]), effort="15 minutes", owner="you"))
    rd = await _rdap(domain)
    info["domain_expiry"] = rd
    if rd.get("days_left") is not None and rd["days_left"] < 30:
        out.append(finding("mail.domain_expiry", "email", f"The domain expires in {rd['days_left']} days",
                           "critical" if rd["days_left"] < 7 else "high",
                           "If it lapses, the website and email stop working, and someone else can register it.",
                           "Renew the domain and turn on auto-renew.", detail=rd["expires"], owner="you"))
    return out, info
