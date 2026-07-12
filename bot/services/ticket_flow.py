import time

from aiogram import Bot
from aiogram.types import Message

from bot import database as db
from bot.config import config
from bot.keyboards import admin_close_ticket_kb, close_ticket_kb
from bot.services.ticket_labels import format_ticket_category
from bot.emoji_registry import e


async def create_ticket_from_user(
    bot: Bot,
    message: Message,
    category: str,
    subcategory: str | None,
    text: str,
) -> None:
    user = message.from_user
    existing = await db.get_open_ticket(user.id)
    if existing:
        await message.answer(
            "У вас уже есть открытый тикет. Дождитесь ответа или закройте его."
        )
        return

    num = await db.next_ticket_number()
    tag = f"@{user.username}" if user.username else f"id{user.id}"
    topic_name = f"Тикет #{num} | {tag}"

    topic = await bot.create_forum_topic(
        config.ticket_group_id, name=topic_name[:128]
    )
    thread_id = topic.message_thread_id

    cat_label = format_ticket_category(category, subcategory)
    header = (
        f"{e('🎫')} <b>Тикет #{num}</b>\n"
        f"Пользователь: {tag} (<code>{user.id}</code>)\n"
        f"Категория: {cat_label}\n\n{text}"
    )

    sent = await bot.send_message(
        config.ticket_group_id,
        header,
        message_thread_id=thread_id,
        parse_mode="HTML",
        reply_markup=admin_close_ticket_kb(0),
    )

    ticket_id = await db.create_ticket(
        user.id,
        user.username,
        category,
        subcategory,
        thread_id,
        sent.message_id,
    )
    try:
        await bot.edit_message_reply_markup(
            chat_id=config.ticket_group_id,
            message_id=sent.message_id,
            reply_markup=admin_close_ticket_kb(ticket_id),
        )
    except Exception:
        pass
    await db.append_ticket_message(ticket_id, "user", text, time.time())

    await message.answer(
        f"{e('✅')} Тикет #{num} создан! Ожидайте ответа администратора в этом чате. "
        f"Продолжите писать в этот чат чтобы отправлять сообщения администрации!",
        parse_mode="HTML",
    )


async def close_user_ticket(bot: Bot, user_id: int, ticket_id: int) -> bool:
    ticket = await db.get_ticket_by_id(ticket_id)
    if not ticket or ticket["user_id"] != user_id or ticket["status"] != "open":
        return False
    await db.close_ticket(ticket_id)
    await bot.send_message(
        user_id,
        f"Тикет #{ticket_id} закрыт. Спасибо!",
    )
    if ticket.get("thread_id"):
        await bot.send_message(
            config.ticket_group_id,
            f"{e('🔒')} Тикет #{ticket_id} закрыт пользователем.",
            message_thread_id=ticket["thread_id"],
            parse_mode="HTML",
        )
    return True


async def close_staff_ticket(bot: Bot, staff_id: int, ticket_id: int) -> bool:
    if staff_id not in config.bot_admin_ids:
        return False
    ticket = await db.get_ticket_by_id(ticket_id)
    if not ticket or ticket["status"] != "open":
        return False
    await db.close_ticket(ticket_id)
    try:
        await bot.send_message(
            ticket["user_id"],
            f"{e('🔒')} Тикет #{ticket_id} закрыт администратором.",
            parse_mode="HTML",
        )
    except Exception:
        pass
    if ticket.get("thread_id"):
        await bot.send_message(
            config.ticket_group_id,
            f"{e('🔒')} Тикет #{ticket_id} закрыт администратором.",
            message_thread_id=ticket["thread_id"],
            parse_mode="HTML",
        )
    return True


async def auto_close_ticket(bot: Bot, ticket: dict) -> None:
    tid = ticket["id"]
    await db.close_ticket(tid)
    try:
        await bot.send_message(
            ticket["user_id"],
            f"{e('🔒')} Тикет #{tid} закрыт автоматически — нет ответа 12 часов "
            f"после ответа поддержки.",
            parse_mode="HTML",
        )
    except Exception:
        pass
    if ticket.get("thread_id"):
        await bot.send_message(
            config.ticket_group_id,
            f"{e('🔒')} Тикет #{tid} закрыт автоматически (12 ч без ответа).",
            message_thread_id=ticket["thread_id"],
            parse_mode="HTML",
        )
