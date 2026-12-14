"""Plans and payments for companies.

Providers (each optional, chosen by the company at checkout):
  stripe     Stripe Checkout (cards, wallets)            STRIPE_SECRET_KEY
  razorpay   Razorpay (UPI, cards, net banking, wallets)  RAZORPAY_KEY_ID + RAZORPAY_KEY_SECRET
  offline    bank transfer / invoice: the super admin confirms the payment
  test       no money moves; only when ISIGMA_PAYMENTS_TEST is on (default when no provider key is set)

A successful payment activates the company for 30 days (one billing month); paying again extends it.
"""
from __future__ import annotations

import hashlib
import hmac
import time

import httpx

from . import db
from .accounts import log
from .config import settings

PLANS = {
    "starter": {"name": "Starter", "price": 1999, "sites": 5, "tagline": "For a business with a few websites",
                "features": ["5 websites", "Daily health checks + 24/7 uptime monitoring", "Scheduled PDF reports by email",
                             "One-click fixes for WordPress", "Email support"]},
    "growth": {"name": "Growth", "price": 4999, "sites": 25, "tagline": "For agencies and growing teams", "popular": True,
               "features": ["25 websites", "Everything in Starter", "Autopilot fixes with automatic rollback",
                            "Malware scan, firewall and login protection", "Client-ready monthly care reports", "Priority support"]},
    "enterprise": {"name": "Enterprise", "price": 14999, "sites": None, "tagline": "For large fleets and enterprises",
                   "features": ["Unlimited websites", "Everything in Growth", "Database analysis and clean-up",
                                "Staging-first fixes", "Dedicated success manager", "Custom SLAs"]},
}
PERIOD_DAYS = 30
SYMBOL = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}


def providers() -> dict:
    return {"stripe": bool(settings.stripe_secret), "razorpay": bool(settings.razorpay_key_id and settings.razorpay_secret),
            "offline": True, "test": settings.payments_test}


def public_plans() -> dict:
    return {"currency": settings.currency, "symbol": SYMBOL.get(settings.currency, settings.currency + " "),
            "period": "month", "plans": PLANS, "providers": providers(), "bank_details": settings.bank_details,
            "razorpay_key": settings.razorpay_key_id}


def new_payment(c: dict, provider: str) -> dict:
    plan = PLANS[c["plan"]]
    return db.put("payments", {"id": db.new_id("pay_"), "company_id": c["id"], "plan": c["plan"], "amount": plan["price"],
                               "currency": settings.currency, "provider": provider, "status": "created"})


def activate(c_id: str, pay: dict, note: str) -> dict:
    """Mark a payment as paid and extend the company's paid period."""
    c = db.get("companies", c_id)
    pay.update(status="paid", paid_at=time.time(), note=note)
    db.put("payments", pay)
    start = max(time.time(), c.get("paid_until") or 0)
    c.update(status="active", paid_until=start + PERIOD_DAYS * 86400)
    db.put("companies", c)
    log(c_id, f"Payment received: {SYMBOL.get(pay['currency'], '')}{pay['amount']} ({pay['provider']}, {note}). Active until "
              f"{time.strftime('%d %b %Y', time.localtime(c['paid_until']))}", "ok")
    return c


# ---------------------------------------------------------------- Stripe Checkout (REST, no SDK needed)
async def stripe_session(c: dict, pay: dict, base: str, email: str) -> str:
    plan = PLANS[c["plan"]]
    data = {"mode": "payment", "client_reference_id": pay["id"], "customer_email": email,
            "success_url": f"{base}/api/public/stripe/return?session_id={{CHECKOUT_SESSION_ID}}",
            "cancel_url": f"{base}/checkout?cancelled=1",
            "line_items[0][quantity]": "1", "line_items[0][price_data][currency]": settings.currency.lower(),
            "line_items[0][price_data][unit_amount]": str(plan["price"] * 100),
            "line_items[0][price_data][product_data][name]": f"iSigma {plan['name']} · 1 month"}
    async with httpx.AsyncClient(timeout=20) as cl:
        r = await cl.post("https://api.stripe.com/v1/checkout/sessions", data=data, auth=(settings.stripe_secret, ""))
    if r.status_code >= 300:
        raise RuntimeError("Stripe: " + r.json().get("error", {}).get("message", r.text[:200]))
    s = r.json()
    pay.update(ref=s["id"])
    db.put("payments", pay)
    return s["url"]


async def stripe_confirm(session_id: str) -> dict | None:
    async with httpx.AsyncClient(timeout=20) as cl:
        r = await cl.get(f"https://api.stripe.com/v1/checkout/sessions/{session_id}", auth=(settings.stripe_secret, ""))
    if r.status_code >= 300:
        return None
    s = r.json()
    pay = db.get("payments", s.get("client_reference_id") or "")
    if not pay or pay.get("ref") != session_id or s.get("payment_status") != "paid":
        return None
    if pay["status"] != "paid":
        activate(pay["company_id"], pay, f"Stripe {s.get('payment_intent') or session_id}")
    return pay


# ---------------------------------------------------------------- Razorpay
async def razorpay_order(c: dict, pay: dict) -> dict:
    async with httpx.AsyncClient(timeout=20) as cl:
        r = await cl.post("https://api.razorpay.com/v1/orders", auth=(settings.razorpay_key_id, settings.razorpay_secret),
                          json={"amount": pay["amount"] * 100, "currency": settings.currency, "receipt": pay["id"]})
    if r.status_code >= 300:
        raise RuntimeError("Razorpay: " + r.json().get("error", {}).get("description", r.text[:200]))
    o = r.json()
    pay.update(ref=o["id"])
    db.put("payments", pay)
    return {"key": settings.razorpay_key_id, "order_id": o["id"], "amount": o["amount"], "currency": o["currency"],
            "name": "iSigma", "description": f"{PLANS[c['plan']]['name']} plan · 1 month"}


def razorpay_verify(pay: dict, order_id: str, payment_id: str, signature: str) -> bool:
    if pay.get("ref") != order_id:
        return False
    good = hmac.new(settings.razorpay_secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(good, signature or ""):
        return False
    if pay["status"] != "paid":
        activate(pay["company_id"], pay, f"Razorpay {payment_id}")
    return True
