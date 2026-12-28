"""Financial coach: one Messages API call per user turn.

Stateless — the client sends the conversation, the backend adds a fresh
snapshot of the user's data as the system prompt. Nothing is stored here.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import anthropic

from app.core.config import settings

logger = logging.getLogger(__name__)

MAX_MESSAGES = 20
MAX_CONTENT_CHARS = 2000
MAX_TOKENS = 16000
TIMEOUT_SECONDS = 120.0


class CoachNotConfigured(Exception):
    """No ANTHROPIC_API_KEY set."""


class CoachUnavailable(Exception):
    """Upstream error (auth, rate limit, network, ...)."""


@dataclass(frozen=True)
class Turn:
    role: str  # "user" | "assistant"
    content: str


def sanitize_turns(turns: list[Turn]) -> list[dict[str, str]]:
    """Trim to the last MAX_MESSAGES, cap length, and make the thread start
    with a user turn (the API requires it)."""
    kept = [
        {"role": t.role, "content": t.content[:MAX_CONTENT_CHARS]}
        for t in turns[-MAX_MESSAGES:]
        if t.role in ("user", "assistant") and t.content.strip()
    ]
    while kept and kept[0]["role"] != "user":
        kept.pop(0)
    return kept


def extract_reply(response) -> str:
    if getattr(response, "stop_reason", None) == "refusal":
        return "No pude responder esa consulta. Prueba reformularla."
    text = "".join(
        b.text for b in response.content if getattr(b, "type", None) == "text"
    ).strip()
    if not text:
        return "No obtuve una respuesta. Prueba de nuevo."
    return text


async def ask_coach(system: str, turns: list[Turn], client=None) -> str:
    if client is None:
        if not settings.anthropic_api_key:
            raise CoachNotConfigured
        client = anthropic.AsyncAnthropic(
            api_key=settings.anthropic_api_key, timeout=TIMEOUT_SECONDS
        )
    messages = sanitize_turns(turns)
    if not messages:
        raise CoachUnavailable("empty_conversation")
    try:
        response = await client.beta.messages.create(
            model=settings.coach_model,
            max_tokens=MAX_TOKENS,
            system=system,
            messages=messages,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.AuthenticationError as exc:
        logger.error("coach: bad Anthropic API key")
        raise CoachUnavailable("auth") from exc
    except anthropic.RateLimitError as exc:
        raise CoachUnavailable("rate_limit") from exc
    except (anthropic.APIConnectionError, anthropic.APIStatusError) as exc:
        logger.warning("coach: upstream error %s", exc)
        raise CoachUnavailable("upstream") from exc
    return extract_reply(response)
