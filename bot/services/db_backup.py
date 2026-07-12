"""Плановый zip-бэкап SQLite (консистентные снимки через backup API, каждый час)."""

from __future__ import annotations

import io
import json
import logging
import os
import tempfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite
from aiogram import Bot
from aiogram.types import BufferedInputFile

from bot import database as db
from bot.config import config
from bot.db_paths import DATA_DIR, list_sqlite_database_files
from bot.db_pool import _pool
from bot.emoji_registry import e

log = logging.getLogger(__name__)

BACKUP_INTERVAL_SEC = 1 * 3600
BACKUP_KEY = "last_backup_ts"
_MANIFEST_NAME = "data/backup_manifest.json"


def _arcname_for(path: Path) -> str:
    return path.relative_to(DATA_DIR.parent).as_posix()


async def _checkpoint_and_backup(path: Path, dest_path: str) -> None:
    """WAL checkpoint + SQLite backup API в отдельный файл."""
    key = str(path.resolve())
    meta_lock = await _pool._get_meta_lock()

    async def _do_backup(source: aiosqlite.Connection) -> None:
        await source.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        async with aiosqlite.connect(dest_path, timeout=60.0) as dest:
            await dest.execute("PRAGMA busy_timeout=60000")
            await source.backup(dest)
            await dest.commit()

    async with meta_lock:
        if key in _pool._conns:
            conn = _pool._conns[key]
            lock = _pool._locks[key]
            async with lock:
                await _do_backup(conn)
            return

    async with aiosqlite.connect(path, timeout=60.0) as source:
        await source.execute("PRAGMA busy_timeout=60000")
        await _do_backup(source)


async def _snapshot_database(path: Path) -> tuple[bytes, int] | None:
    """Консистентная копия одной БД в память."""
    fd, tmp_name = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    try:
        await _checkpoint_and_backup(path, tmp_name)
        data = Path(tmp_name).read_bytes()
        if not data:
            log.warning("backup: empty snapshot for %s", path)
            return None
        return data, len(data)
    except Exception as ex:
        log.warning("backup: snapshot failed for %s: %s", path, ex)
        return None
    finally:
        Path(tmp_name).unlink(missing_ok=True)


async def build_backup_archive() -> tuple[bytes, dict] | None:
    """
    Собирает zip только из .db через backup API.
    WAL/SHM не включаются — размер стабильный и снимок согласованный.
    """
    if not DATA_DIR.is_dir():
        log.warning("backup: data dir missing %s", DATA_DIR)
        return None

    db_files = list_sqlite_database_files()
    if not db_files:
        log.warning("backup: no database files found")
        return None

    manifest: dict = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "method": "sqlite3_backup_api",
        "databases": [],
    }
    buf = io.BytesIO()

    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        total_raw = 0
        ok_count = 0
        for src in db_files:
            snap = await _snapshot_database(src)
            if not snap:
                manifest["databases"].append(
                    {"path": _arcname_for(src), "status": "failed"}
                )
                continue
            payload, raw_size = snap
            arcname = _arcname_for(src)
            zf.writestr(arcname, payload)
            total_raw += raw_size
            ok_count += 1
            manifest["databases"].append(
                {
                    "path": arcname,
                    "status": "ok",
                    "bytes": raw_size,
                }
            )

        if ok_count == 0:
            return None

        manifest["summary"] = {
            "database_count": ok_count,
            "total_raw_bytes": total_raw,
        }
        zf.writestr(
            _MANIFEST_NAME,
            json.dumps(manifest, ensure_ascii=False, indent=2),
        )

    return buf.getvalue(), manifest


async def maybe_run_backup(bot: Bot) -> None:
    now = time.time()
    last = await db.get_runtime_ts(BACKUP_KEY)
    if last is None:
        await db.set_runtime_ts(BACKUP_KEY, now)
        return
    if now - last < BACKUP_INTERVAL_SEC:
        return
    try:
        await run_backup(bot)
        await db.set_runtime_ts(BACKUP_KEY, now)
    except Exception:
        log.exception("db backup failed")


async def run_backup(bot: Bot) -> None:
    built = await build_backup_archive()
    if not built:
        log.warning("backup: nothing to send")
        return

    payload, manifest = built
    summary = manifest.get("summary") or {}
    db_count = summary.get("database_count", 0)
    raw_kb = int(summary.get("total_raw_bytes", 0) // 1024)
    zip_kb = len(payload) // 1024

    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M")
    filename = f"backup_{stamp}.zip"
    caption = (
        f"{e('📦')} <b>Бэкап БД</b>\n\n"
        f"· Архив: <b>{zip_kb} KB</b> (данные: {raw_kb} KB)\n"
        f"· Баз SQLite: <b>{db_count}</b>\n"
        f"· Метод: консистентный snapshot (без WAL/SHM)\n\n"
        f"<i>Внутри: <code>backup_manifest.json</code></i>"
    )

    for admin_id in config.bot_admin_ids:
        try:
            doc = BufferedInputFile(payload, filename=filename)
            await bot.send_document(admin_id, doc, caption=caption, parse_mode="HTML")
        except Exception as ex:
            log.warning("backup send to %s: %s", admin_id, ex)

    log.info(
        "backup sent %s zip=%s bytes raw=%s KB dbs=%s",
        filename,
        len(payload),
        raw_kb,
        db_count,
    )
