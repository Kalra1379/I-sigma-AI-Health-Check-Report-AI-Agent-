"""Accounts: the super admin, companies and their admins, sessions.

  super    sees and runs everything (every site, every company), exactly like iSigma without accounts
  company  a company admin: starts empty, sees only the company's own sites, and only while the plan is paid

Passwords are stored as PBKDF2-SHA256 hashes. A login creates a random session token; only its SHA-256 is stored.
"""
from __future__ import annotations

import contextvars
import hashlib
import hmac
import re
import secrets
import time

from . import db
from .config import settings

SESSION_DAYS = 14
CURRENT: contextvars.ContextVar[dict | None] = contextvars.ContextVar("isigma_user", default=None)
SUPER = {"id": "system", "role": "super", "email": "system", "name": "System"}  # login switched off / admin token / scheduler
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+$")
_fails: dict[str, list[float]] = {}


# ---------------------------------------------------------------- passwords
def hash_pw(pw: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 240_000)
    return f"pbkdf2${salt.hex()}${h.hex()}"


def check_pw(pw: str, stored: str) -> bool:
    try:
        _, salt, h = stored.split("$")
        return hmac.compare_digest(hash_pw(pw, bytes.fromhex(salt)).split("$")[2], h)
    except Exception:
        return False


# ---------------------------------------------------------------- users
def find_user(email: str) -> dict | None:
    email = email.strip().lower()
    return next((u for u in db.find("users", limit=100000) if u["email"] == email), None)


def create_user(email: str, password: str, name: str, role: str, company_id: str | None = None) -> dict:
    email = email.strip().lower()
    if not EMAIL.match(email):
        raise ValueError("Enter a valid email address")
    if len(password) < 6:
        raise ValueError("The password needs at least 6 characters")
    if find_user(email):
        raise ValueError("An account with this email already exists. Sign in instead.")
    return db.put("users", {"id": db.new_id("usr_"), "email": email, "name": name.strip()[:80] or email, "role": role,
                            "company_id": company_id, "pw": hash_pw(password)})


def seed_super() -> None:
    """Create the super admin on first start (email and password from ISIGMA_SUPERADMIN_EMAIL / _PASSWORD)."""
    if any(u["role"] == "super" for u in db.find("users", limit=100000)):
        return
    db.put("users", {"id": db.new_id("usr_"), "email": settings.superadmin_email, "name": "Super admin", "role": "super",
                     "company_id": None, "pw": hash_pw(settings.superadmin_password)})


def public_user(u: dict) -> dict:
    out = {k: u.get(k) for k in ("id", "email", "name", "role", "company_id", "last_login")}
    if u.get("role") == "super":
        out["default_password"] = check_pw("137913", u.get("pw", ""))
    c = company(u) if u.get("company_id") else None
    if c:
        out["company"] = public_company(c)
    return out


# ---------------------------------------------------------------- sessions
def _sha(tok: str) -> str:
    return hashlib.sha256(tok.encode()).hexdigest()


def login(email: str, password: str, ip: str = "") -> tuple[str, dict]:
    key = f"{email.strip().lower()}|{ip}"
    now = time.time()
    recent = [t for t in _fails.get(key, []) if now - t < 900]
    if len(recent) >= 8:
        raise PermissionError("Too many attempts. Wait 15 minutes and try again.")
    u = find_user(email)
    if not u or not check_pw(password, u.get("pw", "")):
        _fails[key] = recent + [now]
        raise ValueError("Wrong email or password")
    _fails.pop(key, None)
    tok = secrets.token_urlsafe(32)
    db.put("sessions", {"id": _sha(tok), "user_id": u["id"], "expires": now + SESSION_DAYS * 86400})
    db.update("users", u["id"], last_login=now)
    if u.get("company_id"):
        log(u["company_id"], f"{u['email']} signed in")
    return tok, u


def from_token(tok: str) -> dict | None:
    if not tok:
        return None
    s = db.get("sessions", _sha(tok))
    if not s or s["expires"] < time.time():
        return None
    return db.get("users", s["user_id"])


def logout(tok: str) -> None:
    db.delete("sessions", _sha(tok))


# ---------------------------------------------------------------- companies
def company(u_or_id) -> dict | None:
    cid = u_or_id.get("company_id") if isinstance(u_or_id, dict) else u_or_id
    return db.get("companies", cid) if cid else None


def paid(c: dict | None) -> bool:
    return bool(c and c.get("status") == "active" and (c.get("paid_until") or 0) > time.time())


def public_company(c: dict) -> dict:
    from . import billing
    p = billing.PLANS.get(c.get("plan"), {})
    return {k: c.get(k) for k in ("id", "name", "email", "phone", "plan", "status", "paid_until", "created")} | {
        "plan_name": p.get("name"), "site_limit": p.get("sites"), "paid": paid(c),
        "status_text": "Active" if paid(c) else "Payment due" if c.get("status") in ("pending_payment", "expired", "active") else c.get("status", "").replace("_", " ").capitalize()}


def log(company_id: str, msg: str, kind: str = "info") -> None:
    db.put("events", {"id": db.new_id("ev_"), "site_id": None, "company_id": company_id, "msg": msg, "kind": kind})


# ---------------------------------------------------------------- the signed-in user, per request
def user() -> dict:
    return CURRENT.get() or SUPER


def is_super() -> bool:
    return user().get("role") == "super"


def company_scope() -> str | None:
    """None: everything (super admin). Otherwise: the company whose sites may be seen."""
    u = user()
    return None if u.get("role") == "super" else (u.get("company_id") or "-")


def can_see(site: dict | None) -> bool:
    scope = company_scope()
    return bool(site) and (scope is None or site.get("company_id") == scope)


def visible_sites(limit: int = 5000) -> list[dict]:
    return [s for s in db.find("sites", limit=limit) if can_see(s)]
