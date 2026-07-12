"""Динамический список одобренных чатов (в памяти + global.db)."""

from __future__ import annotations

import time
from typing import Set

from bot.config import config

_approved: Set[int] = set(config.allowed_chat_ids)
_pending: dict[int, dict] = {}


def is_approved(chat_id: int) -> bool:
    return chat_id in _approved


async def load_approved_chats() -> None:
    """Загрузить одобренные чаты из БД после перезапуска."""
    from bot.db_connect import connect_global

    async with connect_global() as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS approved_chats (
                chat_id INTEGER PRIMARY KEY,
                approved_at REAL
            )
            """
        )
        await db.commit()
        cur = await db.execute("SELECT chat_id FROM approved_chats")
        for row in await cur.fetchall():
            _approved.add(int(row[0]))
    for cid in config.allowed_chat_ids:
        _approved.add(cid)


async def approve(chat_id: int) -> None:
    _approved.add(chat_id)
    _pending.pop(chat_id, None)
    from bot.db_connect import connect_global
    from bot.db_paths import init_chat_database

    async with connect_global() as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS approved_chats (
                chat_id INTEGER PRIMARY KEY,
                approved_at REAL
            )
            """
        )
        await db.execute(
            """
            INSERT OR IGNORE INTO approved_chats (chat_id, approved_at)
            VALUES (?, ?)
            """,
            (chat_id, time.time()),
        )
        await db.commit()
    await init_chat_database(chat_id)


def deny(chat_id: int) -> None:
    _approved.discard(chat_id)
    _pending.pop(chat_id, None)


async def persist_deny(chat_id: int) -> None:
    deny(chat_id)
    from bot.db_connect import connect_global

    async with connect_global() as db:
        await db.execute("DELETE FROM approved_chats WHERE chat_id=?", (chat_id,))
        await db.commit()


def all_approved() -> tuple[int, ...]:
    return tuple(_approved)


def pending() -> dict[int, dict]:
    return dict(_pending)


def add_pending(chat_id: int, info: dict) -> None:
    _pending[chat_id] = info


def all_chat_ids() -> tuple[int, ...]:
    return tuple(_approved)
