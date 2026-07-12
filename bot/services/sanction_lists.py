"""Форматирование бан/мут/варн листов."""

from __future__ import annotations

import html

from aiogram import Bot

from bot import database as db
from bot.services.mod_levels import get_mod_level
from bot.utils.user_links import (
    UNKNOWN_MODERATOR_URL,
    format_duration_line,
    moderator_line_plain,
    resolve_user,
    user_line_plain,
)

PER_PAGE = 10

TITLES = {
    "ban": "Список последних забаненных пользователей чата",
    "mute": "Список последних замученных пользователей чата",
    "warn": "Список пользователей с активными варнами",
}

MOD_VERBS = {
    "ban": "Забанил",
    "mute": "Замутил",
    "warn": "Выдал варн",
}


async def build_user_warns_text(
    bot: Bot, chat_id: int, user_id: int
) -> str:
    items = await db.list_user_active_warns(chat_id, user_id)
    cache: dict[int, tuple[str, str | None, str]] = {}
    name, _username, url = await resolve_user(bot, chat_id, user_id, cache)
    level = await get_mod_level(chat_id, user_id)
    header = (
        f"⚠️ Активные варны: {user_line_plain(name, url, level)}\n\n"
    )
    if not items:
        return header + "Нет активных варнов."

    lines: list[str] = []
    for i, row in enumerate(items, 1):
        block = [
            f"{i}. {format_duration_line(row.get('expires_at'), row.get('created_at'))}",
        ]
        reason = (row.get("reason") or "").strip()
        if reason:
            block.append(f"💬 Причина: {html.escape(reason)}")
        mod_id = int(row.get("moderator_id") or 0)
        if mod_id:
            mname, mun, murl = await resolve_user(bot, chat_id, mod_id, cache)
            block.append(
                moderator_line_plain(
                    mod_id, mname, mun, murl, MOD_VERBS["warn"]
                )
            )
        lines.append("\n".join(block))
    return header + "\n\n".join(lines)


async def build_sanction_list_text(
    bot: Bot, chat_id: int, kind: str, page: int = 0
) -> tuple[str, int, int]:
    if kind == "warn":
        items = await db.list_active_warns(chat_id)
    else:
        stype = {"ban": "ban", "mute": "mute"}[kind]
        items = await db.list_sanctions(chat_id, stype, active_only=True)

    total_pages = max(1, (len(items) + PER_PAGE - 1) // PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    chunk = items[page * PER_PAGE : (page + 1) * PER_PAGE]

    header = f"🗓 {TITLES[kind]}: (стр. {page + 1}/{total_pages})\n\n"
    if not chunk:
        return header + "Пусто.", page, total_pages

    cache: dict[int, tuple[str, str | None, str]] = {}
    lines: list[str] = []
    verb = MOD_VERBS[kind]

    for i, row in enumerate(chunk):
        uid = row["user_id"]
        mod_id = int(row.get("moderator_id") or 0)
        level = await get_mod_level(chat_id, uid)
        name, _username, url = await resolve_user(bot, chat_id, uid, cache)
        num = page * PER_PAGE + i + 1
        until = row.get("until_at")
        created = row.get("created_at")
        if kind == "warn":
            until = row.get("expires_at")
            created = row.get("created_at")
        block = [
            f"{num}. {user_line_plain(name, url, level)}",
            format_duration_line(until, created),
        ]
        reason = (row.get("reason") or "").strip()
        if reason:
            block.append(f"💬 Причина: {html.escape(reason)}")
        if kind in ("ban", "mute") or mod_id:
            if mod_id:
                mname, mun, murl = await resolve_user(bot, chat_id, mod_id, cache)
            else:
                mname, mun, murl = "0", None, UNKNOWN_MODERATOR_URL
            block.append(
                moderator_line_plain(
                    mod_id,
                    mname,
                    mun,
                    murl if mod_id else UNKNOWN_MODERATOR_URL,
                    verb,
                )
            )
        lines.append("\n".join(block))

    return header + "\n\n".join(lines), page, total_pages
