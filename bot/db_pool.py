"""Пул постоянных SQLite-соединений (WAL + busy_timeout) — без database is locked."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import TracebackType

import aiosqlite


class _DbPool:
    def __init__(self) -> None:
        self._conns: dict[str, aiosqlite.Connection] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._meta_lock: asyncio.Lock | None = None

    async def _get_meta_lock(self) -> asyncio.Lock:
        if self._meta_lock is None:
            self._meta_lock = asyncio.Lock()
        return self._meta_lock

    async def get(self, path: Path) -> tuple[aiosqlite.Connection, asyncio.Lock]:
        key = str(path.resolve())
        meta_lock = await self._get_meta_lock()
        async with meta_lock:
            if key not in self._conns:
                conn = await aiosqlite.connect(key, timeout=30.0)
                try:
                    await conn.execute("PRAGMA journal_mode=WAL")
                    await conn.execute("PRAGMA busy_timeout=30000")
                    await conn.execute("PRAGMA synchronous=NORMAL")
                    await conn.execute("PRAGMA foreign_keys=ON")
                except BaseException:
                    try:
                        await conn.close()
                    except BaseException:
                        pass
                    raise
                self._conns[key] = conn
                self._locks[key] = asyncio.Lock()
            return self._conns[key], self._locks[key]


_pool = _DbPool()


class DbSession:
    """Одно соединение на файл + mutex — безопасно при параллельных апдейтах."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._conn: aiosqlite.Connection | None = None
        self._lock: asyncio.Lock | None = None

    async def __aenter__(self) -> aiosqlite.Connection:
        self._conn, self._lock = await _pool.get(self._path)
        await self._lock.acquire()
        return self._conn

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        try:
            if self._conn and exc_type and not isinstance(exc, asyncio.CancelledError):
                try:
                    await self._conn.rollback()
                except Exception:
                    pass
        finally:
            if self._lock:
                self._lock.release()


async def close_all() -> None:
    meta_lock = await _pool._get_meta_lock()
    async with meta_lock:
        for conn in list(_pool._conns.values()):
            try:
                await conn.close()
            except Exception:
                pass
        _pool._conns.clear()
        _pool._locks.clear()
