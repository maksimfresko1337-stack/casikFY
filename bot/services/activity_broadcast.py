"""Периодические рассылки: подтверждение активности и «Функции бота»."""

from __future__ import annotations

import logging
import time

from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup

from bot import database as db
from bot.emoji_registry import e
from bot.services.chat_approvals import all_approved
from bot.services.panel_links import effective_commands_url
from bot.utils.inline_btn import ibtn

log = logging.getLogger(__name__)

ACTIVITY_INTERVAL_SEC = 30 * 86400
FUNCTIONS_INTERVAL_SEC = 3 * 86400
_BATCH_SIZE = 40


def _activity_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[ibtn("Я активен", "act:confirm", "✅")]]
    )


def _functions_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[ibtn("Функции бота", "func:broadcast", "📋")]]
    )


async def tick_broadcasts(bot: Bot) -> None:
    now = time.time()
    last_act = await db.get_runtime_ts("last_activity_broadcast_run") or 0
    if now - last_act >= ACTIVITY_INTERVAL_SEC:
        await _run_activity_broadcast(bot)
        await db.set_runtime_ts("last_activity_broadcast_run", now)

    last_fn = await db.get_runtime_ts("last_functions_broadcast_run") or 0
    if now - last_fn >= FUNCTIONS_INTERVAL_SEC:
        await _run_functions_broadcast(bot)
        await db.set_runtime_ts("last_functions_broadcast_run", now)


async def _run_activity_broadcast(bot: Bot) -> None:
    users = await db.list_all_user_ids()
    now = time.time()
    sent = 0
    for uid in users:
        prof = await db.get_user_profile(uid)
        if prof.get("is_blocked"):
            continue
        last = float(prof.get("last_broadcast_ts") or 0)
        if last and now - last < ACTIVITY_INTERVAL_SEC:
            continue
        try:
            await bot.send_message(
                uid,
                f"{e('👋')} Привет! Нажми на кнопку ниже, чтобы подтвердить активность.",
                reply_markup=_activity_kb(),
            )
            await db.touch_user_broadcast(uid, now)
            sent += 1
            if sent >= _BATCH_SIZE:
                break
        except Exception:
            await db.set_user_blocked(uid, True)
    if sent:
        prev = int(await db.get_runtime_ts("broadcast_sent_count") or 0)
        await db.set_runtime_ts("broadcast_sent_count", prev + sent)
        log.info("activity_broadcast: sent %s messages", sent)


async def _run_functions_broadcast(bot: Bot) -> None:
    if not effective_commands_url():
        return
    text = (
        f"{e('🤖')} Напоминание: войдите в бота для доступа к функциям.\n\n"
        f"{e('📋')} Узнать функции бота по кнопке ниже!"
    )
    kb = _functions_kb()
    sent = 0
    for chat_id in all_approved():
        try:
            await bot.send_message(chat_id, text, reply_markup=kb)
            sent += 1
        except Exception as ex:
            log.debug("functions_broadcast %s: %s", chat_id, ex)
    if sent:
        prev = int(await db.get_runtime_ts("functions_broadcast_sent_count") or 0)
        await db.set_runtime_ts("functions_broadcast_sent_count", prev + sent)
        log.info("functions_broadcast: sent to %s chats", sent)


async def confirm_activity(user_id: int) -> None:
    now = time.time()
    await db.touch_user_activity_confirm(user_id, now)
    prev = int(await db.get_runtime_ts("broadcast_replied_count") or 0)
    await db.set_runtime_ts("broadcast_replied_count", prev + 1)


async def record_functions_click() -> None:
    prev = int(await db.get_runtime_ts("functions_broadcast_click_count") or 0)
    await db.set_runtime_ts("functions_broadcast_click_count", prev + 1)
