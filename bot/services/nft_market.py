"""Цены NFT-подарков через GET /v1/nfts/{nft_address}/ (Gram/TON)."""

from __future__ import annotations

import logging
import time

import aiohttp

from bot.config import config

log = logging.getLogger(__name__)

_CACHE: dict[str, tuple[float, str, float]] = {}
_CACHE_TTL = 300


def _cache_get(address: str) -> tuple[float, str] | None:
    entry = _CACHE.get(address)
    if not entry:
        return None
    price, status, expires = entry
    if time.time() > expires:
        _CACHE.pop(address, None)
        return None
    return price, status


def _cache_set(address: str, price: float, status: str) -> None:
    _CACHE[address] = (price, status, time.time() + _CACHE_TTL)


async def fetch_nft_price(nft_address: str) -> tuple[float | None, str | None]:
    """
    Запрос к API: GET {NFT_API_BASE_URL}/v1/nfts/{nft_address}/
    Возвращает (price_gram, status) или (None, None).
    """
    address = (nft_address or "").strip()
    if not address or not config.nft_api_base_url:
        return None, None

    cached = _cache_get(address)
    if cached:
        return cached

    url = f"{config.nft_api_base_url}/v1/nfts/{address}/"
    headers: dict[str, str] = {"Accept": "application/json"}
    if config.nft_api_key:
        headers["Authorization"] = f"Bearer {config.nft_api_key}"

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                url,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=12),
            ) as resp:
                if resp.status != 200:
                    log.debug("nft_market HTTP %s for %s", resp.status, address)
                    return None, None
                data = await resp.json()
    except Exception as ex:
        log.debug("nft_market fetch %s: %s", address, ex)
        return None, None

    status = str(data.get("status") or "")
    details = data.get("status_details") or {}
    price_raw = details.get("price")
    currency = str(details.get("currency") or "GRAM").upper()

    price: float | None = None
    if price_raw is not None:
        try:
            price = float(price_raw)
        except (TypeError, ValueError):
            price = None

    if price is None and status != "for_sale":
        price = 0.0

    if price is not None:
        _cache_set(address, price, status or currency)
    return price, status or None


async def fetch_nft_prices(addresses: list[str]) -> dict[str, float]:
    """Пакетная загрузка цен (с кешем)."""
    out: dict[str, float] = {}
    for addr in addresses:
        if not addr:
            continue
        gram, _ = await fetch_nft_price(addr)
        if gram is not None and gram > 0:
            out[addr] = gram
    return out
