"""Счётчики кнопок, ответы бота по кнопкам, капча заявок, приз розыгрыша."""

import time

from aiogram import F, Router
from aiogram.enums import ChatMemberStatus
from aiogram.types import CallbackQuery

from bot import database as db
from bot import db_admin as dba
from bot.config import config
from bot.emoji_registry import e
from bot.services.formatted_send import send_formatted_message

router = Router()


@router.callback_query(F.data.startswith("cnt:"))
async def button_counter_click(c: CallbackQuery):
    token = c.data.split(":", 1)[1]
    uid = c.from_user.id
    added = await dba.record_button_click(token, uid)
    cnt = await dba.get_button_count(token)
    if not added:
        await c.answer("Вы уже нажимали", show_alert=True)
        return
    await c.answer(f"✅ Учтено ({cnt})", show_alert=False)
    if c.message and c.message.reply_markup:
        try:
            from bot.services.post_publish import parse_counter_token, refresh_counter_keyboard

            post_id = parse_counter_token(token)
            if post_id:
                new_kb = await refresh_counter_keyboard(post_id, token, cnt)
                if new_kb:
                    await c.message.edit_reply_markup(reply_markup=new_kb)
        except Exception:
            pass


@router.callback_query(F.data.startswith("cmsbtn:"))
async def cms_bot_button(c: CallbackQuery):
    token = c.data.split(":", 1)[1]
    resp = await dba.get_bot_response(token)
    if not resp:
        await c.answer("Ответ не найден", show_alert=True)
        return
    try:
        await send_formatted_message(
            c.bot,
            c.from_user.id,
            resp.get("text") or "—",
            resp.get("entities"),
        )
        await c.answer()
    except Exception as ex:
        await c.answer(f"Не удалось отправить: {ex}", show_alert=True)


@router.callback_query(F.data.startswith("cap:ok:"))
async def captcha_approve_join(c: CallbackQuery):
    parts = c.data.split(":")
    if len(parts) < 3:
        await c.answer()
        return
    channel_id = int(parts[2])
    uid = c.from_user.id
    pending = await dba.get_pending_join(channel_id, uid)
    if not pending:
        await c.answer("Заявка не найдена или уже обработана.", show_alert=True)
        return
    try:
        await c.bot.approve_chat_join_request(channel_id, uid)
        await dba.remove_pending_join(channel_id, uid)
        await dba.record_join_event(channel_id, uid, "approved")
        await c.answer("✅ Вы приняты в канал!", show_alert=True)
        try:
            await c.message.edit_text(
                f"{e('✅')} Заявка одобрена. Добро пожаловать!",
                parse_mode="HTML",
            )
        except Exception:
            pass
    except Exception as ex:
        await c.answer(f"Ошибка: {ex}", show_alert=True)


@router.callback_query(F.data.startswith("gw_claim:"))
async def giveaway_claim_prize(c: CallbackQuery):
    gid = int(c.data.split(":")[2])
    uid = c.from_user.id
    row = await dba.get_giveaway_winner(gid, uid)
    if not row:
        await c.answer("Вы не в списке победителей.", show_alert=True)
        return
    if row.get("claimed"):
        await c.answer("Приз уже получен.", show_alert=True)
        return
    prize = row.get("prize_text") or "—"
    await dba.mark_winner_claimed(gid, uid)
    await c.bot.send_message(
        uid,
        f"{e('🎁')} <b>Ваш приз:</b>\n\n{prize}",
        parse_mode="HTML",
    )
    await c.answer("Приз отправлен в ЛС!", show_alert=True)
