"""Автоудаление сообщений мини-игры «Р» / «К» через 1 час."""

from __future__ import annotations

import logging
import time

from aiogram import Bot

from bot import database as db

log = logging.getLogger(__name__)

WORK_MSG_TTL_SEC = 3600
PURGE_INTERVAL_SEC = 3600


async def track_work_messages(chat_id: int, *message_ids: int) -> None:
    for mid in message_ids:
        if mid:
            await db.work_log_game_message(chat_id, mid)


track_game_message = track_work_messages


async def purge_stale_work_messages(bot: Bot) -> None:
    cutoff = time.time() - WORK_MSG_TTL_SEC
    from bot.services.chat_approvals import all_chat_ids

    for chat_id in all_chat_ids():
        settings = await db.get_settings(chat_id)
        games = settings.get("games") or {}
        if games.get("work_autodelete") is False:
            continue
        stale = await db.work_get_stale_game_messages(chat_id, cutoff)
        if not stale:
            continue
        deleted = 0
        for mid in stale:
            try:
                await bot.delete_message(chat_id, mid)
                deleted += 1
            except Exception:
                pass
        await db.work_delete_game_message_logs(chat_id, stale)
        if deleted:
            log.info(
                "work autodelete chat=%s removed %s/%s", chat_id, deleted, len(stale)
            )
