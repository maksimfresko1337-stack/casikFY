"""Периодическая синхронизация NFT gifts history (Market.app)."""

from __future__ import annotations

import json
import logging

from aiogram import Bot

from bot import db_admin as dba

log = logging.getLogger(__name__)

_SYNC_INTERVAL_SEC = 900
_last_sync = 0.0


async def _notify_owners(bot: Bot, item: dict) -> None:
    from bot import database as db
    from bot.db_connect import connect_global
    from bot.emoji_registry import e
    from bot.services.gram_rate import get_ton_rub_rate

    address = (item.get("address") or "").strip()
    if not address:
        return
    notified_raw = await dba.get_bot_setting("nft_sync_notified", "[]") or "[]"
    try:
        notified: set[str] = set(json.loads(notified_raw))
    except Exception:
        notified = set()
    if address in notified:
        return

    async with connect_global() as conn:
        cur = await conn.execute(
            """
            SELECT DISTINCT owner_id, from_user_name
            FROM business_gift_history
            WHERE gift_id=? OR owned_gift_id=?
            ORDER BY received_at DESC
            LIMIT 5
            """,
            (address, address),
        )
        rows = await cur.fetchall()

    if not rows:
        return

    gram = float(item.get("price_gram") or 0)
    name = item.get("name") or address
    collection = item.get("collection") or ""
    ton_rub = await get_ton_rub_rate()
    usd_approx = gram * ton_rub / 90 if gram and ton_rub else 0

    for owner_id, from_name in rows:
        notify = (
            f"{e('🎁')} <b>NFT (синхронизация Market.app)</b>\n"
            f"<b>Имя:</b> {name}\n"
        )
        if collection:
            notify += f"<b>Коллекция:</b> {collection}\n"
        notify += f"<b>Цена:</b> {gram:.2f} GRAM"
        if usd_approx:
            notify += f" (${usd_approx:.2f})"
        notify += "\n"
        if from_name:
            notify += f"<b>От кого:</b> {from_name}\n"
        notify += (
            f"<b>Ссылка:</b> "
            f"<a href=\"https://market.app/gift/{address}\">market.app</a>"
        )
        try:
            await bot.send_message(owner_id, notify, parse_mode="HTML")
        except Exception:
            pass
        if gram > 0:
            await db.business_gift_update_prices(owner_id, {address: gram})

    notified.add(address)
    if len(notified) > 500:
        notified = set(list(notified)[-400:])
    await dba.set_bot_setting("nft_sync_notified", json.dumps(list(notified)))


async def tick_nft_gift_sync(bot: Bot | None = None) -> None:
    """Раз в 15 мин — подтянуть cursor истории подарков."""
    global _last_sync
    import time

    from bot.config import config

    if not config.nft_api_key and not config.nft_api_base_url:
        return
    now = time.time()
    if now - _last_sync < _SYNC_INTERVAL_SEC:
        return
    _last_sync = now

    from bot.utils.market_api import fetch_gifts_history

    cursor = await dba.get_bot_setting("nft_gifts_cursor", "") or ""
    try:
        items, next_cursor = await fetch_gifts_history(
            cursor or None,
            limit=30,
        )
        if next_cursor:
            await dba.set_bot_setting("nft_gifts_cursor", next_cursor)
        if items:
            log.debug("nft_sync: fetched %s gifts (cursor=%s)", len(items), next_cursor)
            if bot:
                for item in items:
                    try:
                        await _notify_owners(bot, item)
                    except Exception as ex:
                        log.debug("nft_sync notify: %s", ex)
    except Exception as ex:
        log.debug("nft_sync failed: %s", ex)
