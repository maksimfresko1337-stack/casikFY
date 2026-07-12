"""Ссылки и подписи пользователей для HTML-сообщений."""

from __future__ import annotations

import html
import time

from aiogram import Bot

from bot import database as db
from bot.utils.timezone import PERMANENT_SECONDS, format_msk_datetime, permanent_until_ts

UNKNOWN_MODERATOR_URL = "https://t.me/c//99999999"


def open_link(user_id: int, username: str | None = None) -> str:
    if username:
        return f"https://t.me/{username.lstrip('@')}"
    return f"tg://openmessage?user_id={user_id}"


def is_permanent(until_at: float | None) -> bool:
    if until_at is None or until_at <= 0:
        return True
    return until_at - time.time() > PERMANENT_SECONDS * 0.5


def format_duration_line(until_at: float | None, created_at: float | None = None) -> str:
    if is_permanent(until_at):
        end_ts = permanent_until_ts(created_at)
        return f"⏱ до {format_msk_datetime(end_ts)}"
    if until_at is None or until_at <= 0:
        return "⏱ —"
    left = int(until_at - time.time())
    if left <= 0:
        return "⏱ Истекло"
    return f"⏱ до {format_msk_datetime(until_at)}"


async def resolve_user(
    bot: Bot, chat_id: int, user_id: int, cache: dict[int, tuple[str, str | None, str]]
) -> tuple[str, str | None, str]:
    if user_id in cache:
        return cache[user_id]

    name = str(user_id)
    username: str | None = None
    url = open_link(user_id)

    try:
        chat = await bot.get_chat(user_id)
        name = (chat.full_name or chat.first_name or str(user_id)).strip()
        username = chat.username
        url = open_link(user_id, username)
    except Exception:
        try:
            cm = await bot.get_chat_member(chat_id, user_id)
            u = cm.user
            name = (u.full_name or u.first_name or str(user_id)).strip()
            username = u.username
            url = open_link(user_id, username)
        except Exception:
            row = next(
                (m for m in await db.list_moderators(chat_id) if m["user_id"] == user_id),
                None,
            )
            if row:
                name = (row.get("first_name") or str(user_id)).strip()
                username = row.get("username")

    cache[user_id] = (name, username, url)
    return cache[user_id]


def user_line_plain(name: str, url: str, bracket: int) -> str:
    return f"{html.escape(name)} ({html.escape(url)}) [{bracket}]"


def moderator_line_plain(
    mod_id: int,
    mod_name: str,
    mod_username: str | None,
    mod_url: str,
    verb: str,
) -> str:
    if not mod_id:
        return f"{verb}: 0 ({html.escape(UNKNOWN_MODERATOR_URL)})"
    parts: list[str] = []
    if mod_username:
        parts.append(html.escape(mod_username.lstrip("@").lower()))
    parts.append(html.escape(mod_name))
    label = "  ".join(parts) if parts else html.escape(mod_name)
    return f"{verb}: {label} ({html.escape(mod_url)})"
