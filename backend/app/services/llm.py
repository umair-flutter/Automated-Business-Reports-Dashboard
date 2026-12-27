"""Thin wrapper around the Claude API (Anthropic Python SDK).

Returns None when AI is not configured so callers can fall back to
deterministic templates — the product keeps working without a key.
"""
from __future__ import annotations

import logging

from app.config import get_settings

log = logging.getLogger(__name__)


def ai_enabled() -> bool:
    return bool(get_settings().anthropic_api_key)


def complete(system: str, prompt: str, max_tokens: int = 4000, effort: str = "low") -> str | None:
    """Single-turn completion. Returns the text, or None if AI is unavailable / refused."""
    s = get_settings()
    if not s.anthropic_api_key:
        return None
    import anthropic

    client = anthropic.Anthropic(api_key=s.anthropic_api_key, timeout=120.0, max_retries=3)
    try:
        response = client.beta.messages.create(
            model=s.ai_model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": effort},
            # On a safety decline the API re-runs the request on a fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.AuthenticationError:
        log.error("Claude API key rejected — check ANTHROPIC_API_KEY")
        return None
    except anthropic.RateLimitError:
        log.warning("Claude rate limited after retries")
        return None
    except anthropic.APIStatusError as exc:
        log.error("Claude API error %s: %s", exc.status_code, exc.message)
        return None
    except anthropic.APIConnectionError:
        log.error("Could not reach the Claude API")
        return None

    if response.stop_reason == "refusal":
        log.warning("Claude declined the request")
        return None
    return "".join(b.text for b in response.content if b.type == "text").strip() or None
