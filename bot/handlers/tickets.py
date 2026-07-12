import time

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from bot import database as db
from bot.database import reset_ticket_reminded
from bot.config import config
from bot.handlers.start import TicketStates
from bot.keyboards import admin_close_ticket_kb, close_ticket_kb
from bot.services.ticket_flow import close_staff_ticket, create_ticket_from_user
from bot.emoji_registry import e

try:
    from aiogram.dispatcher.event.bases import SkipHandler
except ImportError:
    SkipHandler = None  # type: ignore

router = Router()


def _is_staff(user_id: int, ticket_user_id: int) -> bool:
    if user_id in config.bot_admin_ids:
        return True
    return user_id != ticket_user_id


@router.message(TicketStates.waiting_text, F.chat.type == "private")
async def ticket_text_private(message: Message, state: FSMContext):
    data = await state.get_data()
    cat = data.get("category", "other")
    sub = data.get("subcategory")
    await create_ticket_from_user(message.bot, message, cat, sub, message.text or "")
    await state.clear()


@router.message(F.chat.id == config.ticket_group_id, F.message_thread_id)
async def ticket_group_reply(message: Message):
    if not message.message_thread_id or not message.from_user:
        return
    ticket = await db.get_ticket_by_thread(message.message_thread_id)
    if not ticket or ticket["status"] != "open":
        return

    uid = message.from_user.id
    if uid == ticket["user_id"]:
        text = message.text or message.caption or "[медиа]"
        await db.append_ticket_message(ticket["id"], "user", text, time.time())
        return

    if not _is_staff(uid, ticket["user_id"]):
        return

    text = message.text or message.caption or "[медиа]"
    await db.append_ticket_message(ticket["id"], "admin", text, time.time())
    await reset_ticket_reminded(ticket["id"])

    user_chat = ticket["user_id"]
    header = f"{e('💬')} Ответ по тикету #{ticket['id']}:"
    try:
        await message.bot.send_message(
            user_chat,
            header,
            reply_markup=close_ticket_kb(ticket["id"]),
            parse_mode="HTML",
        )
        await message.bot.copy_message(
            user_chat,
            message.chat.id,
            message.message_id,
        )
    except Exception:
        try:
            await message.bot.send_message(
                user_chat,
                f"{header}\n\n{text}",
                reply_markup=close_ticket_kb(ticket["id"]),
                parse_mode="HTML",
            )
        except Exception:
            pass

    try:
        await message.bot.send_message(
            config.ticket_group_id,
            f"{e('ℹ️')} Ответ отправлен пользователю.",
            message_thread_id=ticket["thread_id"],
            reply_markup=admin_close_ticket_kb(ticket["id"]),
            parse_mode="HTML",
        )
    except Exception:
        pass


@router.message(F.chat.type == "private")
async def ticket_followup_private(message: Message, state: FSMContext):
    if await state.get_state():
        if SkipHandler:
            raise SkipHandler()
        return
    ticket = await db.get_open_ticket(message.from_user.id)
    if not ticket or not ticket.get("thread_id"):
        if SkipHandler:
            raise SkipHandler()
        return
    text = message.text or message.caption or "[медиа]"
    await db.append_ticket_message(ticket["id"], "user", text, time.time())
    await reset_ticket_reminded(ticket["id"])
    try:
        await message.bot.copy_message(
            config.ticket_group_id,
            message.chat.id,
            message.message_id,
            message_thread_id=ticket["thread_id"],
        )
    except Exception:
        await message.bot.send_message(
            config.ticket_group_id,
            text,
            message_thread_id=ticket["thread_id"],
        )
