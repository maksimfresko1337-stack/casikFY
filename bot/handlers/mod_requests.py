"""Одобрение/отклонение заявок на наказание."""

from aiogram import F, Router
from aiogram.types import CallbackQuery

from bot import database as db
from bot.services.mod_levels import (
    can_approve_mod_request,
    get_mod_level,
    level_name,
)
from bot.services.moderation import apply_moderation
from bot.utils.helpers import display_name_html, escape_html
from bot.emoji_registry import e

router = Router()


def _format_duration(sec: int) -> str:
    if sec >= 86400:
        return f"{sec // 86400} д."
    if sec >= 3600:
        return f"{sec // 3600} ч."
    return f"{max(1, sec // 60)} мин."


@router.callback_query(F.data.startswith("mreq:ok:"))
async def mod_request_approve(c: CallbackQuery):
    rid = int(c.data.split(":")[2])
    req = await db.get_mod_request(rid)
    if not req or req.get("status") != "pending":
        await c.answer("Заявка уже обработана.", show_alert=True)
        return

    chat_id = req["chat_id"]
    action = req["action"]
    if not await can_approve_mod_request(chat_id, c.from_user.id, action):
        await c.answer("Недостаточно уровня для одобрения.", show_alert=True)
        return

    if not await db.set_mod_request_status(rid, "approved"):
        await c.answer("Уже обработано.", show_alert=True)
        return

    result = await apply_moderation(
        c.bot,
        chat_id,
        req["target_id"],
        action,
        req["duration_sec"],
        req.get("reason") or "—",
        req["requester_id"],
        skip_request=True,
    )

    try:
        target = await c.bot.get_chat_member(chat_id, req["target_id"])
        tname = display_name_html(target.user)
    except Exception:
        tname = str(req["target_id"])

    try:
        requester = await c.bot.get_chat_member(chat_id, req["requester_id"])
        aname = display_name_html(requester.user)
        alvl = await get_mod_level(chat_id, req["requester_id"])
    except Exception:
        aname = str(req["requester_id"])
        alvl = req["requester_id"]

    action_titles = {"мут": "замучен", "бан": "забанен", "варн": "получил варн"}
    done = action_titles.get(action, "наказан")
    chat_msg = (
        f"{e('✅')} <b>Мут одобрен</b>\n\n"
        if action == "мут"
        else f"{e('✅')} <b>Наказание одобрено</b>\n\n"
    )
    if action != "мут":
        chat_msg = f"{e('✅')} <b>Заявка #{rid} одобрена</b>\n\n"
    chat_msg += (
        f"Пользователь {tname} был {done} за нарушение правил: "
        f"{escape_html(req.get('reason') or '—')}.\n"
        f"Администратор {aname} ({alvl}) {escape_html(level_name(alvl))}."
    )
    try:
        await c.bot.send_message(chat_id, chat_msg, parse_mode="HTML")
    except Exception:
        pass

    try:
        base = c.message.text or c.message.caption or ""
        await c.message.edit_text(
            f"{base}\n\n{e('✅')} <b>Одобрено</b> — {display_name_html(c.from_user)}",
            parse_mode="HTML",
        )
    except Exception:
        await c.message.answer(
            f"{e('✅')} Заявка #{rid} одобрена.",
            parse_mode="HTML",
        )
    await c.answer("Одобрено.")


@router.callback_query(F.data.startswith("mreq:no:"))
async def mod_request_reject(c: CallbackQuery):
    rid = int(c.data.split(":")[2])
    req = await db.get_mod_request(rid)
    if not req or req.get("status") != "pending":
        await c.answer("Заявка уже обработана.", show_alert=True)
        return

    chat_id = req["chat_id"]
    if not await can_approve_mod_request(chat_id, c.from_user.id, req["action"]):
        await c.answer("Недостаточно уровня.", show_alert=True)
        return

    if not await db.set_mod_request_status(rid, "rejected"):
        await c.answer("Уже обработано.", show_alert=True)
        return

    try:
        base = c.message.text or c.message.caption or ""
        await c.message.edit_text(
            f"{base}\n\n{e('❌')} <b>Отклонено</b> — {display_name_html(c.from_user)}",
            parse_mode="HTML",
        )
    except Exception:
        pass
    await c.answer("Отклонено.")
