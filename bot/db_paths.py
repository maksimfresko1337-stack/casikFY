"""Отдельные SQLite-файлы: global + по одному на каждый ALLOWED_CHAT_ID."""

from __future__ import annotations

import logging
from pathlib import Path

import aiosqlite

from bot.config import config

log = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CHATS_DIR = DATA_DIR / "chats"
GLOBAL_DB_PATH = DATA_DIR / "global.db"
ADMIN_DB_PATH = DATA_DIR / "admin.db"
LEGACY_DB_PATH = DATA_DIR / "bot.db"

# Служебные файлы SQLite — не включаются в бэкап (снимок через backup API).
_SQLITE_SIDECAR_SUFFIXES = (".db-wal", ".db-shm", ".db-journal")


def list_sqlite_database_files() -> list[Path]:
    """Все основные .db (без WAL/SHM и .corrupted)."""
    out: list[Path] = []
    for path in (GLOBAL_DB_PATH, ADMIN_DB_PATH, LEGACY_DB_PATH):
        if path.is_file() and not path.name.endswith(".corrupted"):
            out.append(path)
    if CHATS_DIR.is_dir():
        for path in sorted(CHATS_DIR.glob("chat_*.db")):
            if path.is_file() and not path.name.endswith(".corrupted"):
                out.append(path)
    return out


def is_sqlite_sidecar(path: Path) -> bool:
    name = path.name.lower()
    return any(name.endswith(s) for s in _SQLITE_SIDECAR_SUFFIXES)


GLOBAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    subscribed INTEGER DEFAULT 0,
    created_at REAL
);

CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    username TEXT,
    category TEXT,
    subcategory TEXT,
    status TEXT DEFAULT 'open',
    thread_id INTEGER,
    group_msg_id INTEGER,
    created_at REAL,
    last_user_at REAL,
    last_admin_at REAL,
    reminded INTEGER DEFAULT 0,
    closed_at REAL,
    messages_json TEXT DEFAULT '[]',
    pinned INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS ticket_counter (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    value INTEGER DEFAULT 0
);
INSERT OR IGNORE INTO ticket_counter (id, value) VALUES (1, 0);

CREATE TABLE IF NOT EXISTS business_accounts (
    user_id INTEGER PRIMARY KEY,
    business_connection_id TEXT,
    settings_json TEXT DEFAULT '{}',
    connected_at REAL
);

CREATE TABLE IF NOT EXISTS admin_notify_prefs (
    user_id INTEGER PRIMARY KEY,
    mute_award_changes INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS lin_global (
    user_id INTEGER PRIMARY KEY,
    ml INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS bot_runtime (
    key TEXT PRIMARY KEY,
    value REAL
);

CREATE TABLE IF NOT EXISTS business_dm_stats (
    owner_id INTEGER,
    peer_id INTEGER,
    day_key TEXT,
    inbound_msgs INTEGER DEFAULT 0,
    inbound_words INTEGER DEFAULT 0,
    outbound_words INTEGER DEFAULT 0,
    PRIMARY KEY (owner_id, peer_id, day_key)
);

CREATE TABLE IF NOT EXISTS business_gift_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id INTEGER NOT NULL,
    gift_id TEXT NOT NULL,
    gift_type TEXT DEFAULT 'regular',
    gift_name TEXT,
    from_user_id INTEGER,
    from_user_name TEXT,
    received_at REAL,
    price_gram_at_receive REAL DEFAULT 0,
    current_price_gram REAL DEFAULT 0,
    price_stars INTEGER DEFAULT 0,
    owned_gift_id TEXT,
    transfer_to_user_id INTEGER,
    transfer_to_name TEXT,
    transferred_at REAL
);
"""

CHAT_SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_members (
    chat_id INTEGER,
    user_id INTEGER,
    custom_tag TEXT,
    reputation INTEGER DEFAULT 0,
    rep_plus INTEGER DEFAULT 0,
    rep_minus INTEGER DEFAULT 0,
    first_seen REAL,
    last_active REAL,
    msg_day INTEGER DEFAULT 0,
    msg_week INTEGER DEFAULT 0,
    msg_month INTEGER DEFAULT 0,
    msg_total INTEGER DEFAULT 0,
    awards TEXT DEFAULT '[]',
    PRIMARY KEY (chat_id, user_id)
);

CREATE TABLE IF NOT EXISTS chat_stats (
    chat_id INTEGER PRIMARY KEY,
    rules TEXT,
    archive_topic_id INTEGER,
    settings TEXT DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS bot_moderators (
    chat_id INTEGER,
    user_id INTEGER,
    username TEXT,
    first_name TEXT,
    level INTEGER DEFAULT 1,
    founder INTEGER DEFAULT 0,
    PRIMARY KEY (chat_id, user_id)
);

CREATE TABLE IF NOT EXISTS sanctions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER,
    user_id INTEGER,
    sanction_type TEXT,
    moderator_id INTEGER,
    reason TEXT,
    until_at REAL,
    created_at REAL,
    lifted_at REAL,
    active INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS mod_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER,
    requester_id INTEGER,
    target_id INTEGER,
    action TEXT,
    duration_sec INTEGER,
    reason TEXT,
    status TEXT DEFAULT 'pending',
    created_at REAL
);

CREATE TABLE IF NOT EXISTS chat_reminders (
    chat_id INTEGER PRIMARY KEY,
    last_dm_reminder REAL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS rep_limits (
    from_user_id INTEGER,
    to_user_id INTEGER,
    chat_id INTEGER,
    day_key TEXT,
    count INTEGER DEFAULT 0,
    PRIMARY KEY (from_user_id, to_user_id, chat_id, day_key)
);

CREATE TABLE IF NOT EXISTS award_limits (
    from_user_id INTEGER,
    chat_id INTEGER,
    day_key TEXT,
    count INTEGER DEFAULT 0,
    PRIMARY KEY (from_user_id, chat_id, day_key)
);

CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER,
    reporter_id INTEGER,
    target_id INTEGER,
    message_link TEXT,
    message_text TEXT,
    created_at REAL,
    status TEXT DEFAULT 'open'
);

CREATE TABLE IF NOT EXISTS daily_messages (
    chat_id INTEGER,
    day_key TEXT,
    count INTEGER DEFAULT 0,
    PRIMARY KEY (chat_id, day_key)
);

CREATE TABLE IF NOT EXISTS member_join_leave (
    chat_id INTEGER,
    day_key TEXT,
    joined INTEGER DEFAULT 0,
    left_count INTEGER DEFAULT 0,
    PRIMARY KEY (chat_id, day_key)
);

CREATE TABLE IF NOT EXISTS lin_players (
    chat_id INTEGER,
    user_id INTEGER,
    ml INTEGER DEFAULT 0,
    last_play REAL,
    PRIMARY KEY (chat_id, user_id)
);

CREATE TABLE IF NOT EXISTS work_players (
    chat_id INTEGER,
    user_id INTEGER,
    balance INTEGER DEFAULT 0,
    job_level INTEGER DEFAULT 1,
    last_work REAL,
    business_tier INTEGER,
    business_idx INTEGER,
    usd_cents INTEGER DEFAULT 0,
    rub_spent_on_usd INTEGER DEFAULT 0,
    exp INTEGER DEFAULT 0,
    level INTEGER DEFAULT 1,
    forbes_paid INTEGER DEFAULT 0,
    last_robbery REAL,
    last_earn INTEGER DEFAULT 0,
    casino_wins INTEGER DEFAULT 0,
    casino_streak INTEGER DEFAULT 0,
    casino_loss_streak INTEGER DEFAULT 0,
    casino_games_day INTEGER DEFAULT 0,
    casino_last_game REAL,
    casino_day_key TEXT,
    upgrades_json TEXT DEFAULT '{}',
    business_slots INTEGER DEFAULT 1,
    gram_cents INTEGER DEFAULT 0,
    rub_spent_on_gram INTEGER DEFAULT 0,
    PRIMARY KEY (chat_id, user_id)
);

CREATE TABLE IF NOT EXISTS work_chat_meta (
    chat_id INTEGER PRIMARY KEY,
    exchange_rate REAL DEFAULT 90,
    last_rate_event REAL,
    last_rate_tick REAL,
    casino_owner_id INTEGER,
    treasury INTEGER DEFAULT 1000000,
    rate_trend INTEGER DEFAULT 0,
    rate_volatility REAL DEFAULT 0.5,
    rate_history TEXT,
    rate_frozen_until REAL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS work_casino_stakes (
    chat_id INTEGER,
    user_id INTEGER,
    pct INTEGER DEFAULT 3,
    PRIMARY KEY (chat_id, user_id)
);

CREATE TABLE IF NOT EXISTS work_custom_business (
    chat_id INTEGER,
    owner_id INTEGER,
    name TEXT NOT NULL,
    created_at REAL,
    PRIMARY KEY (chat_id, owner_id)
);

CREATE TABLE IF NOT EXISTS work_business_jobs (
    chat_id INTEGER,
    business_owner_id INTEGER,
    employee_id INTEGER,
    PRIMARY KEY (chat_id, business_owner_id, employee_id)
);

CREATE TABLE IF NOT EXISTS warns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER,
    user_id INTEGER,
    reason TEXT,
    expires_at REAL,
    created_at REAL
);

CREATE TABLE IF NOT EXISTS user_daily_msgs (
    chat_id INTEGER,
    user_id INTEGER,
    day_key TEXT,
    count INTEGER DEFAULT 0,
    PRIMARY KEY (chat_id, user_id, day_key)
);

CREATE TABLE IF NOT EXISTS spam_warns (
    chat_id INTEGER,
    user_id INTEGER,
    count INTEGER DEFAULT 0,
    updated_at REAL,
    PRIMARY KEY (chat_id, user_id)
);

CREATE TABLE IF NOT EXISTS whitelist (
    chat_id INTEGER,
    user_id INTEGER,
    added_at REAL,
    PRIMARY KEY (chat_id, user_id)
);

CREATE TABLE IF NOT EXISTS message_log (
    chat_id INTEGER,
    message_id INTEGER,
    user_id INTEGER,
    created_at REAL,
    PRIMARY KEY (chat_id, message_id)
);

CREATE INDEX IF NOT EXISTS idx_message_log_user
    ON message_log(chat_id, user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS sms_delete_cd (
    chat_id INTEGER,
    user_id INTEGER,
    last_use REAL,
    PRIMARY KEY (chat_id, user_id)
);

CREATE TABLE IF NOT EXISTS auto_mod_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER,
    user_id INTEGER,
    message_text TEXT,
    reason TEXT,
    created_at REAL
);

CREATE TABLE IF NOT EXISTS work_game_messages (
    chat_id INTEGER,
    message_id INTEGER,
    created_at REAL,
    PRIMARY KEY (chat_id, message_id)
);

CREATE INDEX IF NOT EXISTS idx_work_game_messages_created
    ON work_game_messages(chat_id, created_at);

"""


def chat_db_path(chat_id: int) -> Path:
    CHATS_DIR.mkdir(parents=True, exist_ok=True)
    return CHATS_DIR / f"chat_{abs(chat_id)}.db"


from bot.services.chat_approvals import all_approved


def is_managed_chat(chat_id: int) -> bool:
    return chat_id in all_approved()


async def _apply_schema(path: Path, schema: str) -> None:
    if path.exists() and not path.is_file():
        path.unlink()
    try:
        async with aiosqlite.connect(path, timeout=30.0) as db:
            await db.execute("PRAGMA journal_mode=WAL")
            await db.execute("PRAGMA busy_timeout=30000")
            await db.executescript(schema)
            await db.commit()
    except Exception as ex:
        msg = str(ex).lower()
        if "malformed" in msg:
            log.warning("Database %s corrupted, recreating: %s", path, ex)
            import shutil
            backup_path = path.with_suffix(path.suffix + ".corrupted")
            if backup_path.exists():
                if backup_path.is_dir():
                    shutil.rmtree(backup_path)
                else:
                    backup_path.unlink()
            if path.exists():
                path.rename(backup_path)
            async with aiosqlite.connect(path, timeout=30.0) as db:
                await db.execute("PRAGMA journal_mode=WAL")
                await db.execute("PRAGMA busy_timeout=30000")
                await db.executescript(schema)
                await db.commit()
        else:
            raise


async def init_chat_database(chat_id: int) -> None:
    path = chat_db_path(chat_id)
    await _apply_schema(path, CHAT_SCHEMA)
    async with aiosqlite.connect(path) as db:
        for stmt in (
            "ALTER TABLE bot_moderators ADD COLUMN level INTEGER DEFAULT 1",
            "ALTER TABLE bot_moderators ADD COLUMN founder INTEGER DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS message_log (
                chat_id INTEGER,
                message_id INTEGER,
                user_id INTEGER,
                created_at REAL,
                PRIMARY KEY (chat_id, message_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_message_log_user
                ON message_log(chat_id, user_id, created_at DESC)
            """,
            """
            CREATE TABLE IF NOT EXISTS sms_delete_cd (
                chat_id INTEGER,
                user_id INTEGER,
                last_use REAL,
                PRIMARY KEY (chat_id, user_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS auto_mod_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER,
                user_id INTEGER,
                message_text TEXT,
                reason TEXT,
                created_at REAL
            )
            """,
        ):
            try:
                await db.execute(stmt)
            except Exception:
                pass
        work_migrations = [
            "ALTER TABLE work_players ADD COLUMN usd_cents INTEGER DEFAULT 0",
            "ALTER TABLE work_players ADD COLUMN rub_spent_on_usd INTEGER DEFAULT 0",
            "ALTER TABLE work_players ADD COLUMN exp INTEGER DEFAULT 0",
            "ALTER TABLE work_players ADD COLUMN level INTEGER DEFAULT 1",
            "ALTER TABLE work_players ADD COLUMN forbes_paid INTEGER DEFAULT 0",
            "ALTER TABLE work_players ADD COLUMN last_robbery REAL",
            "ALTER TABLE work_players ADD COLUMN last_earn INTEGER DEFAULT 0",
            "ALTER TABLE work_players ADD COLUMN casino_wins INTEGER DEFAULT 0",
            "ALTER TABLE work_players ADD COLUMN casino_streak INTEGER DEFAULT 0",
            "ALTER TABLE work_players ADD COLUMN casino_games_day INTEGER DEFAULT 0",
            "ALTER TABLE work_players ADD COLUMN casino_last_game REAL",
            "ALTER TABLE work_players ADD COLUMN casino_day_key TEXT",
            "ALTER TABLE work_players ADD COLUMN upgrades_json TEXT DEFAULT '{}'",
            "ALTER TABLE work_players ADD COLUMN business_slots INTEGER DEFAULT 1",
            "ALTER TABLE work_players ADD COLUMN gram_cents INTEGER DEFAULT 0",
            "ALTER TABLE work_players ADD COLUMN rub_spent_on_gram INTEGER DEFAULT 0",
            "ALTER TABLE work_chat_meta ADD COLUMN treasury INTEGER DEFAULT 1000000",
            """
            CREATE TABLE IF NOT EXISTS work_chat_meta (
                chat_id INTEGER PRIMARY KEY,
                exchange_rate REAL DEFAULT 90,
                last_rate_event REAL,
                last_rate_tick REAL,
                casino_owner_id INTEGER,
                treasury INTEGER DEFAULT 1000000
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS work_casino_stakes (
                chat_id INTEGER,
                user_id INTEGER,
                pct INTEGER DEFAULT 3,
                PRIMARY KEY (chat_id, user_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS work_custom_business (
                chat_id INTEGER,
                owner_id INTEGER,
                name TEXT NOT NULL,
                created_at REAL,
                PRIMARY KEY (chat_id, owner_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS work_business_jobs (
                chat_id INTEGER,
                business_owner_id INTEGER,
                employee_id INTEGER,
                PRIMARY KEY (chat_id, business_owner_id, employee_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS work_game_messages (
                chat_id INTEGER,
                message_id INTEGER,
                created_at REAL,
                PRIMARY KEY (chat_id, message_id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_work_game_messages_created
                ON work_game_messages(chat_id, created_at)
            """,
            "ALTER TABLE work_players ADD COLUMN casino_loss_streak INTEGER DEFAULT 0",
            "ALTER TABLE work_chat_meta ADD COLUMN rate_history TEXT",
            "ALTER TABLE work_chat_meta ADD COLUMN rate_frozen_until REAL DEFAULT 0",
            """
            CREATE TABLE IF NOT EXISTS work_treasury_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                amount INTEGER NOT NULL,
                created_at REAL NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_work_treasury_ledger
                ON work_treasury_ledger(chat_id, created_at)
            """,
        ]
        for stmt in work_migrations:
            try:
                await db.execute(stmt)
            except Exception:
                pass
        await db.commit()


async def init_global_database() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    await _apply_schema(GLOBAL_DB_PATH, GLOBAL_SCHEMA)
    for stmt in (
        "ALTER TABLE tickets ADD COLUMN pinned INTEGER DEFAULT 0",
        "ALTER TABLE tickets ADD COLUMN auto_close_warned INTEGER DEFAULT 0",
    ):
        async with aiosqlite.connect(GLOBAL_DB_PATH) as db:
            try:
                await db.execute(stmt)
            except Exception:
                pass
            await db.commit()


async def init_all_chat_databases() -> None:
    from bot.services.chat_approvals import all_chat_ids

    seen: set[int] = set()
    for cid in all_chat_ids():
        seen.add(cid)
        await init_chat_database(cid)
    for cid in list_chat_db_ids():
        if cid not in seen:
            await init_chat_database(cid)


def list_chat_db_ids() -> list[int]:
    """ID чатов по файлам data/chats/chat_*.db (в т.ч. до одобрения)."""
    if not CHATS_DIR.exists():
        return []
    ids: list[int] = []
    for path in CHATS_DIR.glob("chat_*.db"):
        stem = path.stem  # chat_123456
        try:
            ids.append(int(stem.removeprefix("chat_")))
        except ValueError:
            continue
    return ids


async def ensure_chat_database(chat_id: int) -> None:
    """Создаёт/дополняет per-chat БД (таблицы в т.ч. bot_moderators)."""
    await init_chat_database(chat_id)


# Таблицы с chat_id → копируем строки в файл чата
_CHAT_TABLES = (
    "chat_members",
    "chat_stats",
    "bot_moderators",
    "sanctions",
    "mod_requests",
    "chat_reminders",
    "rep_limits",
    "award_limits",
    "reports",
    "daily_messages",
    "member_join_leave",
    "lin_players",
    "warns",
    "user_daily_msgs",
    "spam_warns",
    "whitelist",
    "message_log",
)

_GLOBAL_TABLES = (
    "users",
    "tickets",
    "ticket_counter",
    "business_accounts",
    "admin_notify_prefs",
    "lin_global",
)


async def ensure_runtime_schemas() -> None:
    """Гарантия таблиц после частичной миграции (без повторного копирования)."""
    await init_global_database()
    await init_all_chat_databases()


async def migrate_legacy_database() -> None:
    """Разовый перенос из data/bot.db в global + chats/."""
    if not LEGACY_DB_PATH.exists():
        await ensure_runtime_schemas()
        return
    marker = DATA_DIR / ".migrated_split_v1"
    if marker.exists():
        await ensure_runtime_schemas()
        return

    log.info("Migrating legacy %s to split databases…", LEGACY_DB_PATH)
    await init_global_database()
    await init_all_chat_databases()

    async with aiosqlite.connect(LEGACY_DB_PATH) as legacy:
        legacy.row_factory = aiosqlite.Row

        async with aiosqlite.connect(GLOBAL_DB_PATH) as gdb:
            for table in _GLOBAL_TABLES:
                try:
                    cur = await legacy.execute(f"SELECT * FROM {table}")
                    rows = await cur.fetchall()
                except Exception:
                    continue
                if not rows:
                    continue
                cols = rows[0].keys()
                placeholders = ",".join("?" * len(cols))
                col_list = ",".join(cols)
                for row in rows:
                    try:
                        await gdb.execute(
                            f"INSERT OR IGNORE INTO {table} ({col_list}) VALUES ({placeholders})",
                            tuple(row),
                        )
                    except Exception as ex:
                        log.warning("migrate global %s: %s", table, ex)
            await gdb.commit()

        from bot.services.chat_approvals import all_chat_ids
        for chat_id in all_chat_ids():
            path = chat_db_path(chat_id)
            async with aiosqlite.connect(path) as cdb:
                for table in _CHAT_TABLES:
                    try:
                        cur = await legacy.execute(
                            f"SELECT * FROM {table} WHERE chat_id=?",
                            (chat_id,),
                        )
                        rows = await cur.fetchall()
                    except Exception:
                        try:
                            cur = await legacy.execute(f"SELECT * FROM {table}")
                            rows = [
                                r
                                for r in await cur.fetchall()
                                if r["chat_id"] == chat_id
                            ]
                        except Exception:
                            continue
                    if not rows:
                        continue
                    cols = rows[0].keys()
                    placeholders = ",".join("?" * len(cols))
                    col_list = ",".join(cols)
                    for row in rows:
                        try:
                            await cdb.execute(
                                f"INSERT OR IGNORE INTO {table} ({col_list}) VALUES ({placeholders})",
                                tuple(row),
                            )
                        except Exception as ex:
                            log.warning(
                                "migrate chat %s %s: %s", chat_id, table, ex
                            )
                await cdb.commit()

    await _migrate_admin_tables_from_legacy(LEGACY_DB_PATH)
    marker.write_text("ok", encoding="utf-8")
    log.info("Legacy migration complete.")


async def _migrate_admin_tables_from_legacy(legacy_path: Path) -> None:
    """CMS/админ-таблицы из bot.db → admin.db."""
    skip = set(_CHAT_TABLES) | set(_GLOBAL_TABLES) | {
        "sqlite_sequence",
        "android_metadata",
    }
    async with aiosqlite.connect(legacy_path) as legacy:
        legacy.row_factory = aiosqlite.Row
        cur = await legacy.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
        tables = [r[0] for r in await cur.fetchall() if r[0] not in skip]

        async with aiosqlite.connect(ADMIN_DB_PATH) as adb:
            for table in tables:
                try:
                    cur = await legacy.execute(f"SELECT * FROM {table}")
                    rows = await cur.fetchall()
                except Exception:
                    continue
                if not rows:
                    continue
                cols = rows[0].keys()
                placeholders = ",".join("?" * len(cols))
                col_list = ",".join(cols)
                for row in rows:
                    try:
                        await adb.execute(
                            f"INSERT OR IGNORE INTO {table} ({col_list}) VALUES ({placeholders})",
                            tuple(row),
                        )
                    except Exception as ex:
                        log.debug("admin migrate %s: %s", table, ex)
                await adb.commit()
