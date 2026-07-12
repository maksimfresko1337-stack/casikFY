"""Команда «Общий сбор» — цитата с тегами участников чата."""

from __future__ import annotations

import asyncio
import random

from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.methods import SendMessage
from aiogram.types import MessageEntity, ReplyParameters, User

from bot import database as db
from bot.services.premium_text import utf16_len

SLOTS_PER_MESSAGE = 100
_VERIFY_CONCURRENCY = 25

_ACTIVE = frozenset(
    {
        ChatMemberStatus.CREATOR,
        ChatMemberStatus.ADMINISTRATOR,
        ChatMemberStatus.MEMBER,
        ChatMemberStatus.RESTRICTED,
    }
)


def _mention_user(user: User) -> User:
    first = (user.first_name or "User").strip()[:64]
    last = (user.last_name or "").strip()[:64] or None
    return User(id=user.id, is_bot=False, first_name=first, last_name=last)


async def _fetch_member(bot: Bot, chat_id: int, user_id: int) -> User | None:
    try:
        cm = await bot.get_chat_member(chat_id, user_id)
    except Exception:
        return None
    if cm.status not in _ACTIVE or cm.user.is_bot:
        return None
    return cm.user


async def collect_chat_users(
    bot: Bot, chat_id: int, *, exclude_user_id: int | None = None
) -> list[User]:
    """Участники чата: админы из API + все известные боту, проверенные через getChatMember."""
    seen: set[int] = set()
    queue: list[int] = []

    if exclude_user_id:
        seen.add(exclude_user_id)

    for admin in await bot.get_chat_administrators(chat_id):
        uid = admin.user.id
        if uid not in seen and not admin.user.is_bot:
            seen.add(uid)
            queue.append(uid)

    for row in await db.list_chat_member_ids(chat_id, 100_000):
        uid = row["user_id"]
        if uid not in seen:
            seen.add(uid)
            queue.append(uid)

    sem = asyncio.Semaphore(_VERIFY_CONCURRENCY)

    async def _one(uid: int) -> User | None:
        async with sem:
            return await _fetch_member(bot, chat_id, uid)

    verified = await asyncio.gather(*(_one(uid) for uid in queue))
    users = [u for u in verified if u is not None]

    by_id = {u.id: u for u in users}
    return list(by_id.values())


def build_assembly_message(users: list[User]) -> tuple[str, list[MessageEntity]]:
    """Текст «СОЗЫВ» в свёрнутой цитате + пользователи в столбик с text_mention."""
    lines: list[str] = ["СОЗЫВ"]
    entities: list[MessageEntity] = []

    for user in users:
        lines.append("\n")
        name = (user.first_name or "User")[:32]
        lines.append(name)
        offset = utf16_len("".join(lines[:-1]))
        entities.append(
            MessageEntity(
                type="text_mention",
                offset=offset,
                length=utf16_len(name),
                user=_mention_user(user),
            )
        )

    text = "".join(lines)
    # Add collapsed blockquote wrapping all content
    entities.insert(0, MessageEntity(
        type="blockquote",
        offset=0,
        length=utf16_len(text),
        is_collapsed=True,
    ))

    return text, entities


async def send_general_assembly(
    bot: Bot, chat_id: int, *, exclude_user_id: int | None = None, reply_to_message_id: int | None = None
) -> int:
    """
    Отправляет одно или несколько сообщений «СОЗЫВ» как reply (цитата).
    Возвращает число отправленных сообщений; 0 — если некого созывать.
    """
    members = await collect_chat_users(bot, chat_id, exclude_user_id=exclude_user_id)
    if not members:
        return 0

    random.shuffle(members)
    sent = 0
    pos = 0
    while pos < len(members):
        chunk = members[pos : pos + SLOTS_PER_MESSAGE]
        pos += SLOTS_PER_MESSAGE
        text, entities = build_assembly_message(chunk)
        kwargs = {}
        if sent == 0 and reply_to_message_id:
            kwargs["reply_parameters"] = ReplyParameters(message_id=reply_to_message_id)
        await bot(
            SendMessage(
                chat_id=chat_id,
                text=text,
                entities=entities,
                parse_mode=None,
                **kwargs,
            )
        )
        sent += 1
    return sent