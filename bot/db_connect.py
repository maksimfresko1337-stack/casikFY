"""Выбор файла БД: global / чат / admin через пул соединений."""

from __future__ import annotations

from contextvars import ContextVar
from pathlib import Path

from bot.config import config
from bot.db_paths import ADMIN_DB_PATH, GLOBAL_DB_PATH, chat_db_path, is_managed_chat
from bot.db_pool import DbSession

_current_chat_id: ContextVar[int | None] = ContextVar("current_chat_id", default=None)


def set_request_chat_id(chat_id: int | None) -> None:
    _current_chat_id.set(chat_id)


def resolve_db_path(chat_id: int | None = None) -> Path:
    cid = chat_id
    if cid is None:
        cid = _current_chat_id.get()
    if cid is not None and is_managed_chat(cid):
        return chat_db_path(cid)
    return GLOBAL_DB_PATH


def connect(chat_id: int | None = None) -> DbSession:
    return DbSession(resolve_db_path(chat_id))


def connect_global() -> DbSession:
    return DbSession(GLOBAL_DB_PATH)


def connect_admin() -> DbSession:
    return DbSession(ADMIN_DB_PATH)


def connect_chat(chat_id: int) -> DbSession:
    """Всегда использует per-chat БД (нужно до одобрения чата, напр. при добавлении бота)."""
    return DbSession(chat_db_path(chat_id))
