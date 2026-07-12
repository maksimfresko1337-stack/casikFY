"""Курс TON/GRAM (CoinGecko) с кешем для мини-игры «Р»."""

from __future__ import annotations

import logging
import time

import aiohttp

from bot import database as db

log = logging.getLogger(__name__)

CACHE_TTL = 300
FALLBACK_TON_RUB = 500.0
RUNTIME_KEY = "gram_ton_rub_rate"

_cached_rate: float | None = None
_cached_at: float = 0.0


async def get_ton_rub_rate(*, force: bool = False) -> float:
    """Курс 1 TON (GRAM) в рублях."""
    global _cached_rate, _cached_at
    now = time.time()
    if not force and _cached_rate and now - _cached_at < CACHE_TTL:
        return _cached_rate

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                "https://api.coingecko.com/api/v3/simple/price",
                params={"ids": "the-open-network", "vs_currencies": "rub"},
                timeout=aiohttp.ClientTimeout(total=12),
            ) as resp:
                resp.raise_for_status()
                data = await resp.json()
                rate = float(data["the-open-network"]["rub"])
                _cached_rate = rate
                _cached_at = now
                await db.set_runtime_ts(RUNTIME_KEY, rate)
                return rate
    except Exception as ex:
        log.debug("gram_rate fetch: %s", ex)

    stored = await db.get_runtime_ts(RUNTIME_KEY)
    if stored:
        _cached_rate = stored
        _cached_at = now
        return stored
    if _cached_rate:
        return _cached_rate
    return FALLBACK_TON_RUB


async def tick_gram_rate() -> None:
    """Обновление курса (scheduler, ~раз в час)."""
    await get_ton_rub_rate(force=True)


def fmt_gram_rate(rate: float) -> str:
    return f"{rate:.2f} ₽/GRAM"


def fmt_gram(whole_grams: float) -> str:
    if whole_grams == int(whole_grams):
        return f"{int(whole_grams)} GRAM"
    return f"{whole_grams:.4f} GRAM"


def calc_gram_profit(player: dict, rate: float) -> tuple[int, int, int]:
    """Текущая стоимость, средняя покупка, профит в ₽."""
    gram_cents = int(player.get("gram_cents") or 0)
    rub_spent = int(player.get("rub_spent_on_gram") or 0)
    if gram_cents <= 0:
        return 0, 0, 0
    grams = gram_cents / 100
    current_value = int(grams * rate)
    avg_buy = rub_spent / grams if grams else 0
    profit = int(current_value - rub_spent)
    return current_value, int(avg_buy), profit
