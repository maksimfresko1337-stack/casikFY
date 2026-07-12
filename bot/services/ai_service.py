"""Универсальный клиент LLM (Groq / OpenRouter / OpenAI)."""

from __future__ import annotations

import logging

import aiohttp

from bot.config import config

log = logging.getLogger(__name__)

_MODELS = {
    "groq": "llama-3.1-8b-instant",
    "openrouter": "mistralai/mistral-7b-instruct:free",
    "openai": "gpt-4o-mini",
}

_ENDPOINTS = {
    "groq": "https://api.groq.com/openai/v1/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    "openai": "https://api.openai.com/v1/chat/completions",
}


def _resolve_provider() -> str | None:
    pref = (config.ai_provider or "auto").lower()
    if pref == "auto":
        if config.groq_api_key:
            return "groq"
        if config.openrouter_api_key:
            return "openrouter"
        if config.openai_api_key:
            return "openai"
        return None
    if pref == "groq" and config.groq_api_key:
        return "groq"
    if pref == "openrouter" and config.openrouter_api_key:
        return "openrouter"
    if pref == "openai" and config.openai_api_key:
        return "openai"
    return None


def ai_configured() -> bool:
    return _resolve_provider() is not None


def _api_key(provider: str) -> str:
    if provider == "groq":
        return config.groq_api_key
    if provider == "openrouter":
        return config.openrouter_api_key
    return config.openai_api_key


async def chat_completion(
    prompt: str,
    *,
    max_tokens: int = 64,
    temperature: float = 0.0,
) -> str | None:
    provider = _resolve_provider()
    if not provider:
        return None
    snippet = (prompt or "").strip()
    if not snippet:
        return None

    headers = {
        "Authorization": f"Bearer {_api_key(provider)}",
        "Content-Type": "application/json",
    }
    if provider == "openrouter":
        headers["HTTP-Referer"] = "https://t.me/"
        headers["X-Title"] = "HelperBot"

    payload = {
        "model": _MODELS[provider],
        "messages": [{"role": "user", "content": snippet}],
        "max_tokens": max_tokens,
        "temperature": temperature,
    }

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                _ENDPOINTS[provider],
                headers=headers,
                json=payload,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status != 200:
                    log.debug("ai_service %s HTTP %s", provider, resp.status)
                    return None
                data = await resp.json()
                return (
                    data.get("choices", [{}])[0]
                    .get("message", {})
                    .get("content", "")
                    .strip()
                )
    except Exception as ex:
        log.debug("ai_service %s: %s", provider, ex)
        return None
