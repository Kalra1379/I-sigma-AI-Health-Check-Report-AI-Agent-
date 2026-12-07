"""Claude access. Optional: when ANTHROPIC_API_KEY is not set, every caller falls back to
the built-in rule engine, so the product works fully without a key.

Uses the official Anthropic SDK with server-side refusal fallbacks enabled
(beta "server-side-fallback-2026-07-01", fallbacks="default"); if the account or SDK
does not accept that, the request is retried as a plain Messages API call.
"""
from __future__ import annotations

import logging

from ..config import settings

log = logging.getLogger("isigma.llm")
_client = None
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def enabled() -> bool:
    return settings.ai_enabled


def client():
    global _client
    if _client is None and enabled():
        import anthropic
        _client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key, timeout=90.0, max_retries=2)
    return _client


async def create(**kw):
    """messages.create with refusal fallbacks; returns the Message or None on failure."""
    c = client()
    if c is None:
        return None
    import anthropic
    kw.setdefault("model", settings.anthropic_model)
    try:
        try:
            msg = await c.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **kw)
        except (anthropic.BadRequestError, TypeError):
            msg = await c.messages.create(**kw)
    except anthropic.AuthenticationError:
        log.warning("Anthropic API key rejected; using the built-in engine")
        return None
    except anthropic.RateLimitError:
        log.warning("Anthropic rate limit; using the built-in engine for this request")
        return None
    except anthropic.APIStatusError as e:
        log.warning("Anthropic API error %s", e.status_code)
        return None
    except anthropic.APIConnectionError:
        log.warning("Cannot reach the Anthropic API")
        return None
    if getattr(msg, "stop_reason", None) == "refusal":
        return None
    return msg


def text_of(msg) -> str:
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip() if msg else ""


async def ask(system: str, user: str, max_tokens: int = 2000) -> str | None:
    msg = await create(max_tokens=max_tokens, system=system, output_config={"effort": "low"},
                       messages=[{"role": "user", "content": user}])
    t = text_of(msg)
    return t or None
