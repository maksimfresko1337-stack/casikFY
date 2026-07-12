"""Market.app API: история NFT-подарков и метаданные."""

from __future__ import annotations

import logging
import time
from typing import Any

import aiohttp

from bot.config import config

log = logging.getLogger(__name__)

_HISTORY_CACHE: dict[str, tuple[list[dict], str | None, float]] = {}
_CACHE_TTL = 120


def _base_url() -> str:
    return (config.nft_api_base_url or "https://api.marketapp.ws").rstrip("/")


def _headers() -> dict[str, str]:
    h = {"Accept": "application/json"}
    if config.nft_api_key:
        h["Authorization"] = f"Bearer {config.nft_api_key}"
    return h


def _nano_to_gram(raw: Any) -> float:
    try:
        return float(raw) / 1_000_000_000
    except (TypeError, ValueError):
        return 0.0


def _parse_gift_item(item: dict) -> dict | None:
    """Только NFT: пропуск sold без market_name и non-NFT."""
    kind = str(item.get("type") or "")
    details = item.get("type_details") or {}
    market_name = details.get("market_name")
    address = (item.get("address") or "").strip()
    name = (item.get("name") or "").strip()
    if not address and not name:
        return None
    if kind == "sold" and not market_name:
        return None
    price_nano = details.get("price_nano") or details.get("price")
    gram = _nano_to_gram(price_nano) if price_nano is not None else 0.0
    return {
        "address": address or name,
        "name": name or address,
        "collection": item.get("collection_address") or details.get("collection") or "",
        "price_gram": gram,
        "type": kind,
        "ts": item.get("ts"),
    }


async def fetch_gifts_history(
    cursor: str | None = None,
    *,
    limit: int = 20,
) -> tuple[list[dict], str | None]:
    """
    GET /v1/gifts/history/
    Возвращает (items, next_cursor).
    """
    cache_key = cursor or "__head__"
    cached = _HISTORY_CACHE.get(cache_key)
    if cached and time.time() < cached[2]:
        return cached[0], cached[1]

    url = f"{_base_url()}/v1/gifts/history/"
    params: dict[str, str | int] = {"limit": limit}
    if cursor:
        params["cursor"] = cursor

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                url,
                headers=_headers(),
                params=params,
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                if resp.status != 200:
                    log.debug("market_api history HTTP %s", resp.status)
                    return [], None
                data = await resp.json()
    except Exception as ex:
        log.debug("market_api history: %s", ex)
        return [], None

    raw_items = data.get("items") or data.get("results") or []
    items: list[dict] = []
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        parsed = _parse_gift_item(raw)
        if parsed:
            items.append(parsed)
    next_cursor = data.get("cursor") or data.get("next_cursor")
    _HISTORY_CACHE[cache_key] = (items, next_cursor, time.time() + _CACHE_TTL)
    return items, next_cursor


async def lookup_nft_gift(slug_or_address: str) -> dict | None:
    """Цена и коллекция NFT по slug/address (nft API + history fallback)."""
    slug = (slug_or_address or "").strip()
    if not slug:
        return None

    from bot.services.nft_market import fetch_nft_price

    gram, status = await fetch_nft_price(slug)
    if gram is not None and gram > 0:
        return {
            "address": slug,
            "name": slug,
            "collection": "",
            "price_gram": gram,
            "status": status,
        }

    items, _ = await fetch_gifts_history(limit=50)
    slug_l = slug.lower()
    for it in items:
        if it["address"].lower() == slug_l or it["name"].lower() == slug_l:
            return it
    return None
