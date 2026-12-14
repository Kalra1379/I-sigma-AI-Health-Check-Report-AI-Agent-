"""Runtime configuration, read from environment variables (or a .env file)."""
from __future__ import annotations

import os
from pathlib import Path

# backend/isigma/config.py → project root is three levels up
ROOT = Path(__file__).resolve().parent.parent.parent


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "on")


class Settings:
    # AI. Without a key the agent uses its built-in rule engine, so everything still works.
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    anthropic_model: str = os.getenv("ANTHROPIC_MODEL", "claude-opus-5-5")

    # Optional data sources
    wpscan_token: str = os.getenv("WPSCAN_API_TOKEN", "")
    wordfence_key: str = os.getenv("WORDFENCE_API_KEY", "")
    psi_key: str = os.getenv("PAGESPEED_API_KEY", "")

    # Platform
    data_dir: Path = Path(os.getenv("ISIGMA_DATA_DIR", str(ROOT / "data")))
    admin_token: str = os.getenv("ISIGMA_ADMIN_TOKEN", "")
    allowed_origins: list[str] = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "*").split(",") if o.strip()]
    enable_scheduler: bool = _bool("ISIGMA_SCHEDULER", True)
    enable_browser: bool = _bool("ISIGMA_BROWSER_CHECKS", True)
    user_agent: str = os.getenv(
        "ISIGMA_USER_AGENT",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0 Safari/537.36 iSigmaHealthCheck/1.0",
    )
    max_crawl_pages: int = int(os.getenv("ISIGMA_MAX_CRAWL_PAGES", "12"))
    # Public address of this iSigma server, used for links in reports and the WordPress widget
    public_url: str = os.getenv("ISIGMA_PUBLIC_URL", "").rstrip("/")

    # Accounts: a super admin (sees and runs everything) and company admins (their own sites only, after payment).
    login_required: bool = _bool("ISIGMA_LOGIN", True)
    superadmin_email: str = os.getenv("ISIGMA_SUPERADMIN_EMAIL", "indu@isigma").strip().lower()
    superadmin_password: str = os.getenv("ISIGMA_SUPERADMIN_PASSWORD", "137913")
    # Payments (all optional). Without Stripe or Razorpay keys, a clearly labelled test mode activates accounts.
    currency: str = os.getenv("ISIGMA_CURRENCY", "INR").upper()
    stripe_secret: str = os.getenv("STRIPE_SECRET_KEY", "")
    razorpay_key_id: str = os.getenv("RAZORPAY_KEY_ID", "")
    razorpay_secret: str = os.getenv("RAZORPAY_KEY_SECRET", "")
    payments_test: bool = _bool("ISIGMA_PAYMENTS_TEST", not (os.getenv("STRIPE_SECRET_KEY") or os.getenv("RAZORPAY_KEY_ID"))
                                and os.getenv("ISIGMA_REQUIRE_TOKEN", "").lower() != "true")
    bank_details: str = os.getenv("ISIGMA_BANK_DETAILS", "")

    @property
    def ai_enabled(self) -> bool:
        return bool(self.anthropic_api_key)


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
(settings.data_dir / "screenshots").mkdir(exist_ok=True)

# On a public server (deploy/docker-compose.hostinger.yml sets ISIGMA_REQUIRE_TOKEN=true) the dashboard can
# approve changes on real websites, so never start without a strong admin token.
if os.getenv("ISIGMA_REQUIRE_TOKEN", "").lower() == "true" and len(settings.admin_token) < 24:
    raise SystemExit("ISIGMA_ADMIN_TOKEN must be set (at least 24 random characters) on a public server. "
                     "Generate one with:  openssl rand -hex 24  and put it in .env")
