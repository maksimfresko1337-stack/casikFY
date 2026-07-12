"""Поиск user_id по @username, числовому ID или кастомному тегу в чате."""

from __future__ import annotations

from aiogram import Bot
from aiogram.types import Message, User

from bot import database as db


async def resolve_user_in_chat(
    bot: Bot,
    chat_id: int,
    raw: str,
    *,
    reply_user: User | None = None,
) -> User | None:
    if reply_user and not raw.strip():
        return reply_user
    text = (raw or "").strip().lstrip("@")
    if not text and reply_user:
        return reply_user
    if not text:
        return None
    if text.isdigit():
        try:
            cm = await bot.get_chat_member(chat_id, int(text))
            return cm.user
        except Exception:
            return None
    tag_uid = await db.find_user_by_custom_tag(chat_id, text)
    if tag_uid:
        try:
            cm = await bot.get_chat_member(chat_id, tag_uid)
            return cm.user
        except Exception:
            return None
    uid = await db.find_user_by_username(text)
    if uid:
        try:
            cm = await bot.get_chat_member(chat_id, uid)
            return cm.user
        except Exception:
            return None
    members = await db.list_chat_member_ids(chat_id, 500)
    for m in members:
        if (m.get("display") or "").lower() == text.lower():
            try:
                cm = await bot.get_chat_member(chat_id, m["user_id"])
                return cm.user
            except Exception:
                continue
    return None


async def resolve_user_id(
    bot: Bot,
    chat_id: int,
    raw: str,
    *,
    reply_user: User | None = None,
) -> int | None:
    user = await resolve_user_in_chat(bot, chat_id, raw, reply_user=reply_user)
    return user.id if user else None


resolve_any = resolve_user_in_chat


async def resolve_user_global(
    bot: Bot,
    raw: str,
    *,
    chat_id: int | None = None,
    reply_user: User | None = None,
) -> int | None:
    """ID по @username / тегу / имени; без chat_id — ID, @username или поиск по чатам."""
    if chat_id:
        return await resolve_user_id(
            bot, chat_id, raw, reply_user=reply_user
        )
    if reply_user and not (raw or "").strip():
        return reply_user.id
    text = (raw or "").strip().lstrip("@")
    if not text:
        return None
    if text.isdigit():
        return int(text)
    uid = await db.find_user_by_username(text)
    if uid:
        return uid
    try:
        from bot.config import config
        from bot.services.chat_approvals import all_approved

        chats = list(all_approved()) or list(config.allowed_chat_ids)
        for cid in chats:
            tag_uid = await db.find_user_by_custom_tag(cid, text)
            if tag_uid:
                return tag_uid
        low = text.lower()
        for cid in chats:
            for m in await db.list_chat_member_ids(cid, 500):
                if (m.get("display") or "").lower() == low:
                    return m["user_id"]
    except Exception:
        pass
    return None


USER_NOT_FOUND = (
    "Пользователь не найден. Введите корректный ID, @username или имя."
)


async def resolve_user_from_message(message: Message) -> User | None:
    if message.reply_to_message and message.reply_to_message.from_user:
        return message.reply_to_message.from_user
    parts = (message.text or "").strip().split()
    if len(parts) >= 2:
        return await resolve_user_in_chat(
            message.bot, message.chat.id, parts[-1]
        )
    return None
