"""LLM-проверка текста для автомодерации (опционально)."""

from __future__ import annotations

import logging

from bot.services.ai_service import ai_configured, chat_completion

log = logging.getLogger(__name__)

_PROMPT = (
    "Does this message contain profanity, spam, or promotional links? "
    "Reply only YES or NO.\n\nMessage:\n"
)


async def is_ai_available() -> bool:
    """Есть ли настроенный провайдер LLM."""
    return ai_configured()


async def check_with_ai(text: str) -> bool | None:
    """
    True — нарушение, False — ок, None — API недоступен / выключен.
    """
    if not await is_ai_available():
        return None
    snippet = (text or "").strip()[:1500]
    if not snippet:
        return False
    answer = await chat_completion(_PROMPT + snippet, max_tokens=3, temperature=0.0)
    if not answer:
        return None
    upper = answer.strip().upper()
    if upper.startswith("YES"):
        return True
    if upper.startswith("NO"):
        return False
    return None
