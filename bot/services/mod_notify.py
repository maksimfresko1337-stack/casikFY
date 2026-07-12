"""Уведомления пользователям и модераторам о санкциях."""

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot import database as db
from bot.config import config
from bot.emoji_registry import e
from bot.services.mod_levels import LEVEL_NAMES, get_mod_level
from bot.utils.timezone import format_msk_datetime


def _chat_link(chat_id: int, username: str | None) -> str | None:
    if username:
        return f"https://t.me/{username.lstrip('@')}"
    if chat_id:
        cid = str(chat_id).replace("-100", "")
        return f"https://t.me/c/{cid}"
    return None


async def _dm(
    bot: Bot,
    user_id: int,
    text: str,
    chat_id: int | None = None,
    chat_username: str | None = None,
) -> None:
    kb = None
    url = _chat_link(chat_id, chat_username) if chat_id else None
    if url:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="Перейти в чат", url=url)]
            ]
        )
    try:
        await bot.send_message(user_id, text, reply_markup=kb, parse_mode="HTML")
    except Exception:
        pass


async def notify_sanction_applied(
    bot: Bot,
    chat_id: int,
    target_id: int,
    action: str,
    reason: str,
    until_ts: float | None,
    moderator_id: int,
) -> None:
    chat = None
    try:
        chat = await bot.get_chat(chat_id)
    except Exception:
        pass
    uname = chat.username if chat else None
    until_s = format_msk_datetime(until_ts) if until_ts else "—"
    titles = {"мут": "мут", "бан": "бан", "варн": "предупреждение"}
    title = titles.get(action, action)
    await _dm(
        bot,
        target_id,
        f"{e('⚠️')} Вам выдан <b>{title}</b> в чате.\n"
        f"<i>Причина:</i> {reason}\n"
        f"<i>До:</i> {until_s}",
        chat_id,
        uname,
    )


async def notify_sanction_lifted(
    bot: Bot,
    chat_id: int,
    target_id: int,
    action: str,
) -> None:
    chat = None
    try:
        chat = await bot.get_chat(chat_id)
    except Exception:
        pass
    uname = chat.username if chat else None
    msgs = {
        "размут": "С вас снят <b>мут</b>. Можете снова писать в чат.",
        "разбан": "С вас снят <b>бан</b>. Можете снова зайти в чат.",
        "разварн": "С вас сняты <b>варны</b>.",
    }
    text = msgs.get(action, "Ограничение снято.")
    await _dm(bot, target_id, f"{e('✅')} {text}", chat_id, uname)


def _duration_human(sec: int) -> str:
    if sec >= 86400:
        d = sec // 86400
        return f"{d} д."
    if sec >= 3600:
        return f"{sec // 3600} ч."
    return f"{max(1, sec // 60)} мин."


async def notify_mod_request(
    bot: Bot,
    chat_id: int,
    requester_id: int,
    target_id: int,
    action: str,
    duration_sec: int,
    reason: str,
    req_id: int,
    *,
    violation_text: str = "",
) -> None:
    from bot.services.mod_levels import min_level_to_approve_request

    req_lvl = await get_mod_level(chat_id, requester_id)
    req_title = LEVEL_NAMES.get(req_lvl, "?")
    try:
        ru = await bot.get_chat_member(chat_id, requester_id)
        req_label = ru.user.full_name or ru.user.first_name or str(requester_id)
    except Exception:
        req_label = str(requester_id)
    try:
        tu = await bot.get_chat_member(chat_id, target_id)
        tgt_label = tu.user.full_name or tu.user.first_name or str(target_id)
        tgt_un = f"@{tu.user.username}" if tu.user.username else str(target_id)
    except Exception:
        tgt_label = str(target_id)
        tgt_un = str(target_id)

    min_lvl = min_level_to_approve_request(action)
    text = (
        f"{e('📨')} <b>Заявка на наказание #{req_id}</b>\n\n"
        f"<b>Админ:</b> {req_label} — ({req_lvl}) {req_title}\n"
        f"<b>Цель:</b> {tgt_label} ({tgt_un})\n"
        f"<b>Действие:</b> {action}\n"
        f"<b>Срок:</b> {_duration_human(duration_sec)}\n"
        f"<b>Причина:</b> {reason}"
    )
    if violation_text:
        text += f"\n\n<b>Текст нарушения:</b>\n{violation_text[:800]}"

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Принять",
                    callback_data=f"mreq:ok:{req_id}",
                ),
                InlineKeyboardButton(
                    text="❌ Отклонить",
                    callback_data=f"mreq:no:{req_id}",
                ),
            ]
        ]
    )

    sent: set[int] = set()
    for m in await db.list_moderators_sorted(chat_id):
        uid = m["user_id"]
        if uid in sent:
            continue
        if (m.get("level") or 1) >= min_lvl:
            try:
                await bot.send_message(uid, text, reply_markup=kb, parse_mode="HTML")
                sent.add(uid)
            except Exception:
                pass
    for uid in config.bot_admin_ids:
        if uid in sent:
            continue
        try:
            await bot.send_message(uid, text, reply_markup=kb, parse_mode="HTML")
            sent.add(uid)
        except Exception:
            pass


async def notify_award_change(
    bot: Bot,
    chat_id: int,
    actor_id: int,
    target_id: int,
    action: str,
    detail: str,
) -> None:
    actor_lvl = await get_mod_level(chat_id, actor_id)
    if actor_lvl != 2:
        return
    text = (
        f"{e('🏆')} <b>Изменение наград</b>\n"
        f"Чат: <code>{chat_id}</code>\n"
        f"Модератор: <code>{actor_id}</code> (ур. 2)\n"
        f"Пользователь: <code>{target_id}</code>\n"
        f"{action}: {detail}"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔕 Не присылать такие уведомления",
                    callback_data="adm:mute_award_notify",
                )
            ]
        ]
    )
    for m in await db.list_moderators_sorted(chat_id):
        if (m.get("level") or 1) >= 5:
            if await db.get_award_notify_muted(m["user_id"]):
                continue
            try:
                await bot.send_message(
                    m["user_id"], text, reply_markup=kb, parse_mode="HTML"
                )
            except Exception:
                pass
    for uid in config.bot_admin_ids:
        if await db.get_award_notify_muted(uid):
            continue
        try:
            await bot.send_message(uid, text, reply_markup=kb, parse_mode="HTML")
        except Exception:
            pass


async def send_dm_start_reminder(bot: Bot, chat_id: int) -> None:
    if chat_id != config.dm_reminder_chat_id:
        return
    text = (
        f"{e('❗')} Зайдите в ЛС бота и нажмите <b>/start</b> {e('❗')}\n"
        "Это необходимо, чтобы бот мог отправлять вам сообщения о размуте/разбане и т.д."
    )
    try:
        await bot.send_message(chat_id, text, parse_mode="HTML")
    except Exception:
        pass
