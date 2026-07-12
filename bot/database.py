import json
import time
from pathlib import Path
from typing import Any

import aiosqlite

from bot.db_connect import connect, connect_chat, connect_global
from bot.db_paths import (
    GLOBAL_DB_PATH,
    init_all_chat_databases,
    init_global_database,
    migrate_legacy_database,
)

DB_PATH = GLOBAL_DB_PATH


async def init_db() -> None:
    from bot import db_admin
    from bot.config import config
    from bot.services.chat_approvals import load_approved_chats

    await migrate_legacy_database()
    await db_admin.init_admin_tables()
    await load_approved_chats()
    await _migrate_mod_schema()
    await _migrate_work_schema()
    await _ensure_bot_runtime_table()
    await _ensure_user_profiles_table()
    await _ensure_channel_joins_table()
    await _ensure_managed_channels_table()
    await _ensure_casino_stats_table()
    await _ensure_mod_actions_table()
    await _ensure_casino_shares_table()
    await _ensure_promo_codes_table()
    await _ensure_work_players_index()


async def _ensure_bot_runtime_table() -> None:
    async with connect_global() as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS bot_runtime (
                key TEXT PRIMARY KEY,
                value REAL
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS business_dm_stats (
                owner_id INTEGER,
                peer_id INTEGER,
                day_key TEXT,
                inbound_msgs INTEGER DEFAULT 0,
                inbound_words INTEGER DEFAULT 0,
                outbound_words INTEGER DEFAULT 0,
                PRIMARY KEY (owner_id, peer_id, day_key)
            )
            """
        )
        await db.execute(
            """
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
            )
            """
        )
        await db.commit()


async def _ensure_user_profiles_table() -> None:
    async with connect_global() as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS user_profiles (
                user_id INTEGER PRIMARY KEY,
                first_name TEXT,
                username TEXT,
                first_seen REAL,
                last_seen REAL,
                is_blocked INTEGER DEFAULT 0,
                last_activity_confirm_ts REAL DEFAULT 0,
                last_broadcast_ts REAL DEFAULT 0,
                last_functions_broadcast_ts REAL DEFAULT 0,
                last_wealth_tax_ts REAL DEFAULT 0,
                last_poor_bonus_ts REAL DEFAULT 0,
                last_robbed_at REAL DEFAULT 0,
                exp INTEGER DEFAULT 0,
                level INTEGER DEFAULT 1
            )
            """
        )
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_user_profiles_user_id ON user_profiles(user_id)"
        )
        await db.commit()


async def _ensure_channel_joins_table() -> None:
    async with connect_global() as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS channel_joins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                channel_id INTEGER NOT NULL,
                link_id TEXT,
                user_id INTEGER NOT NULL,
                join_ts REAL
            )
            """
        )
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_channel_joins_channel ON channel_joins(channel_id)"
        )
        await db.commit()


async def _ensure_managed_channels_table() -> None:
    async with connect_global() as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS managed_channels (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_id INTEGER NOT NULL UNIQUE,
                channel_username TEXT,
                channel_title TEXT,
                owner_user_id INTEGER,
                owner_chat_id INTEGER,
                linked_at REAL,
                settings_json TEXT DEFAULT '{}'
            )
            """
        )
        await db.commit()


async def _ensure_casino_stats_table() -> None:
    from bot.db_paths import chat_db_path, ensure_chat_database
    from bot.services.chat_approvals import all_approved

    for cid in all_approved():
        path = chat_db_path(cid)
        if not path.exists():
            await ensure_chat_database(cid)
        async with connect_chat(cid) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS casino_stats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    total_won INTEGER DEFAULT 0,
                    total_lost INTEGER DEFAULT 0,
                    biggest_win INTEGER DEFAULT 0,
                    biggest_loss INTEGER DEFAULT 0,
                    games_played INTEGER DEFAULT 0,
                    last_game_ts REAL
                )
                """
            )
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_casino_stats_chat_user ON casino_stats(chat_id, user_id)"
            )
            await db.commit()


async def _ensure_mod_actions_table() -> None:
    from bot.db_paths import chat_db_path, ensure_chat_database
    from bot.services.chat_approvals import all_approved

    for cid in all_approved():
        path = chat_db_path(cid)
        if not path.exists():
            await ensure_chat_database(cid)
        async with connect_chat(cid) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS mod_actions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER NOT NULL,
                    actor_user_id INTEGER NOT NULL,
                    target_user_id INTEGER NOT NULL,
                    action_type TEXT NOT NULL,
                    details TEXT,
                    ts REAL
                )
                """
            )
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_mod_actions_chat_ts ON mod_actions(chat_id, ts)"
            )
            await db.commit()


async def _ensure_casino_shares_table() -> None:
    from bot.db_paths import chat_db_path, ensure_chat_database
    from bot.services.chat_approvals import all_approved

    for cid in all_approved():
        path = chat_db_path(cid)
        if not path.exists():
            await ensure_chat_database(cid)
        async with connect_chat(cid) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS casino_shares (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER NOT NULL,
                    owner_user_id INTEGER NOT NULL,
                    shareholder_user_id INTEGER NOT NULL,
                    share_pct INTEGER NOT NULL,
                    created_ts REAL
                )
                """
            )
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_casino_shares_chat_owner ON casino_shares(chat_id, owner_user_id)"
            )
            await db.commit()


async def _ensure_promo_codes_table() -> None:
    from bot.db_paths import chat_db_path, ensure_chat_database
    from bot.services.chat_approvals import all_approved

    for cid in all_approved():
        path = chat_db_path(cid)
        if not path.exists():
            await ensure_chat_database(cid)
        async with connect_chat(cid) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS promo_codes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chat_id INTEGER NOT NULL,
                    code TEXT NOT NULL,
                    max_activations INTEGER DEFAULT 0,
                    used_count INTEGER DEFAULT 0,
                    created_by INTEGER,
                    created_ts REAL,
                    expires_ts REAL,
                    active INTEGER DEFAULT 1
                )
                """
            )
            await db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_promo_codes_chat_code ON promo_codes(chat_id, code)"
            )
            await db.commit()


async def _ensure_work_players_index() -> None:
    from bot.db_paths import chat_db_path, ensure_chat_database
    from bot.services.chat_approvals import all_approved

    for cid in all_approved():
        path = chat_db_path(cid)
        if not path.exists():
            await ensure_chat_database(cid)
        async with connect_chat(cid) as db:
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_work_players_chat_id ON work_players(chat_id)"
            )
            await db.commit()


async def get_runtime_ts(key: str) -> float | None:
    async with connect_global() as db:
        cur = await db.execute(
            "SELECT value FROM bot_runtime WHERE key=?",
            (key,),
        )
        row = await cur.fetchone()
        return float(row[0]) if row else None


async def set_runtime_ts(key: str, value: float) -> None:
    async with connect_global() as db:
        await db.execute(
            "INSERT OR REPLACE INTO bot_runtime (key, value) VALUES (?, ?)",
            (key, value),
        )
        await db.commit()


_BOT_MODERATORS_DDL = """
CREATE TABLE IF NOT EXISTS bot_moderators (
    chat_id INTEGER,
    user_id INTEGER,
    username TEXT,
    first_name TEXT,
    level INTEGER DEFAULT 1,
    founder INTEGER DEFAULT 0,
    PRIMARY KEY (chat_id, user_id)
)
"""


async def _migrate_mod_schema() -> None:
    from bot.db_paths import chat_db_path, ensure_chat_database, list_chat_db_ids
    from bot.services.chat_approvals import all_approved

    alters = [
        "ALTER TABLE bot_moderators ADD COLUMN level INTEGER DEFAULT 1",
        "ALTER TABLE bot_moderators ADD COLUMN founder INTEGER DEFAULT 0",
    ]
    chat_ids = sorted(set(all_approved()) | set(list_chat_db_ids()))
    for cid in chat_ids:
        path = chat_db_path(cid)
        if not path.exists():
            await ensure_chat_database(cid)
        async with connect_chat(cid) as db:
            await db.execute(_BOT_MODERATORS_DDL)
            try:
                cur = db.execute("PRAGMA table_info(bot_moderators)")
                existing = {r[1] for r in cur.fetchall()}
            except Exception:
                existing = set()
            for sql in alters:
                col = sql.split("ADD COLUMN ")[1].split(" ")[0]
                if col not in existing:
                    try:
                        await db.execute(sql)
                    except Exception:
                        pass
            await db.commit()


async def _migrate_work_schema() -> None:
    from bot.db_paths import chat_db_path, init_chat_database
    from bot.services.chat_approvals import all_approved

    work_alters = [
        ("work_players", "usd_cents", "ALTER TABLE work_players ADD COLUMN usd_cents INTEGER DEFAULT 0"),
        ("work_players", "rub_spent_on_usd", "ALTER TABLE work_players ADD COLUMN rub_spent_on_usd INTEGER DEFAULT 0"),
        ("work_players", "exp", "ALTER TABLE work_players ADD COLUMN exp INTEGER DEFAULT 0"),
        ("work_players", "level", "ALTER TABLE work_players ADD COLUMN level INTEGER DEFAULT 1"),
        ("work_players", "forbes_paid", "ALTER TABLE work_players ADD COLUMN forbes_paid INTEGER DEFAULT 0"),
        ("work_players", "last_robbery", "ALTER TABLE work_players ADD COLUMN last_robbery REAL"),
        ("work_players", "last_earn", "ALTER TABLE work_players ADD COLUMN last_earn INTEGER DEFAULT 0"),
        ("work_players", "casino_wins", "ALTER TABLE work_players ADD COLUMN casino_wins INTEGER DEFAULT 0"),
        ("work_players", "casino_streak", "ALTER TABLE work_players ADD COLUMN casino_streak INTEGER DEFAULT 0"),
        ("work_players", "casino_games_day", "ALTER TABLE work_players ADD COLUMN casino_games_day INTEGER DEFAULT 0"),
        ("work_players", "casino_last_game", "ALTER TABLE work_players ADD COLUMN casino_last_game REAL"),
        ("work_players", "casino_day_key", "ALTER TABLE work_players ADD COLUMN casino_day_key TEXT"),
        ("work_players", "upgrades_json", "ALTER TABLE work_players ADD COLUMN upgrades_json TEXT DEFAULT '{}'"),
        ("work_players", "business_slots", "ALTER TABLE work_players ADD COLUMN business_slots INTEGER DEFAULT 1"),
        ("work_players", "gram_cents", "ALTER TABLE work_players ADD COLUMN gram_cents INTEGER DEFAULT 0"),
        ("work_players", "rub_spent_on_gram", "ALTER TABLE work_players ADD COLUMN rub_spent_on_gram INTEGER DEFAULT 0"),
        ("work_players", "mining_json", "ALTER TABLE work_players ADD COLUMN mining_json TEXT DEFAULT '{}'"),
        ("work_chat_meta", "treasury", "ALTER TABLE work_chat_meta ADD COLUMN treasury INTEGER DEFAULT 1000000"),
        ("work_chat_meta", "rate_trend", "ALTER TABLE work_chat_meta ADD COLUMN rate_trend INTEGER DEFAULT 0"),
        ("work_chat_meta", "rate_volatility", "ALTER TABLE work_chat_meta ADD COLUMN rate_volatility REAL DEFAULT 0.5"),
        ("work_chat_meta", "rate_history", "ALTER TABLE work_chat_meta ADD COLUMN rate_history TEXT"),
        ("work_chat_meta", "rate_frozen_until", "ALTER TABLE work_chat_meta ADD COLUMN rate_frozen_until REAL DEFAULT 0"),
        ("work_players", "casino_loss_streak", "ALTER TABLE work_players ADD COLUMN casino_loss_streak INTEGER DEFAULT 0"),
        ("work_players", "casino_total_won", "ALTER TABLE work_players ADD COLUMN casino_total_won INTEGER DEFAULT 0"),
        ("work_players", "casino_total_lost", "ALTER TABLE work_players ADD COLUMN casino_total_lost INTEGER DEFAULT 0"),
        ("work_players", "casino_max_bet", "ALTER TABLE work_players ADD COLUMN casino_max_bet INTEGER DEFAULT 0"),
        ("work_players", "casino_min_bet", "ALTER TABLE work_players ADD COLUMN casino_min_bet INTEGER DEFAULT 0"),
        ("work_players", "casino_last_bet", "ALTER TABLE work_players ADD COLUMN casino_last_bet INTEGER DEFAULT 0"),
        ("work_players", "casino_losses", "ALTER TABLE work_players ADD COLUMN casino_losses INTEGER DEFAULT 0"),
        ("work_players", "last_robbery_pvp", "ALTER TABLE work_players ADD COLUMN last_robbery_pvp REAL"),
        ("work_players", "last_robbed_at", "ALTER TABLE work_players ADD COLUMN last_robbed_at REAL"),
        ("work_players", "wealth_tax_at", "ALTER TABLE work_players ADD COLUMN wealth_tax_at REAL"),
        ("work_players", "poor_bonus_at", "ALTER TABLE work_players ADD COLUMN poor_bonus_at REAL"),
        ("work_chat_meta", "casino_total_won", "ALTER TABLE work_chat_meta ADD COLUMN casino_total_won INTEGER DEFAULT 0"),
        ("work_chat_meta", "casino_total_lost", "ALTER TABLE work_chat_meta ADD COLUMN casino_total_lost INTEGER DEFAULT 0"),
        ("work_chat_meta", "casino_balance", "ALTER TABLE work_chat_meta ADD COLUMN casino_balance INTEGER DEFAULT 0"),
        ("work_chat_meta", "casino_withdrawal_pending", "ALTER TABLE work_chat_meta ADD COLUMN casino_withdrawal_pending INTEGER DEFAULT 0"),
        ("work_chat_meta", "casino_withdrawal_pending_since", "ALTER TABLE work_chat_meta ADD COLUMN casino_withdrawal_pending_since REAL"),
        ("work_players", "casino_share_earnings", "ALTER TABLE work_players ADD COLUMN casino_share_earnings INTEGER DEFAULT 0"),
    ]
    work_tables = [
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
        """
        CREATE TABLE IF NOT EXISTS work_debts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER NOT NULL,
            lender_id INTEGER NOT NULL,
            borrower_id INTEGER NOT NULL,
            amount INTEGER NOT NULL,
            days INTEGER NOT NULL,
            created_at REAL NOT NULL,
            due_at REAL NOT NULL,
            repaid INTEGER DEFAULT 0
        )
        """,
        """
        CREATE INDEX IF NOT EXISTS idx_work_debts_due
            ON work_debts(due_at)
        """,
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
    _alter_cache: dict[str, set[str]] = {}

    def _cols(db, table: str) -> set[str]:
        key = str(db)
        if key not in _alter_cache:
            try:
                cur = db.execute(f"PRAGMA table_info({table})")
                _alter_cache[key] = {r[1] for r in cur.fetchall()}
            except Exception:
                _alter_cache[key] = set()
        return _alter_cache[key]

    for cid in all_approved():
        path = chat_db_path(cid)
        if not path.exists():
            await init_chat_database(cid)
        async with connect_chat(cid) as db:
            for sql in work_tables:
                try:
                    await db.execute(sql)
                except Exception:
                    pass
            for table, col, sql in work_alters:
                if col not in _cols(db, table):
                    try:
                        await db.execute(sql)
                    except Exception:
                        pass
            await db.commit()


def _day_key(ts: float | None = None) -> str:
    from bot.utils.timezone import day_key_msk

    return day_key_msk(ts)


async def ensure_user(user_id: int, username: str | None, first_name: str | None) -> None:
    async with connect_global() as db:
        await db.execute(
            """
            INSERT INTO users (user_id, username, first_name, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username=excluded.username,
                first_name=excluded.first_name
            """,
            (user_id, username, first_name, time.time()),
        )
        now = time.time()
        await db.execute(
            """
            INSERT INTO user_profiles (user_id, first_name, username, first_seen, last_seen)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username=COALESCE(excluded.username, user_profiles.username),
                first_name=COALESCE(excluded.first_name, user_profiles.first_name),
                last_seen=excluded.last_seen
            """,
            (user_id, first_name, username, now, now),
        )
        await db.commit()


async def get_user_profile(user_id: int) -> dict:
    async with connect_global() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM user_profiles WHERE user_id=?", (user_id,)
        )
        row = await cur.fetchone()
        if row:
            return dict(row)
    return {"user_id": user_id}


async def touch_user_broadcast(user_id: int, ts: float | None = None) -> None:
    ts = ts or time.time()
    async with connect_global() as db:
        await db.execute(
            """
            INSERT INTO user_profiles (user_id, last_broadcast_ts, last_seen)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET last_broadcast_ts=excluded.last_broadcast_ts
            """,
            (user_id, ts, ts),
        )
        await db.commit()


async def touch_user_activity_confirm(user_id: int, ts: float | None = None) -> None:
    ts = ts or time.time()
    async with connect_global() as db:
        await db.execute(
            """
            INSERT INTO user_profiles (user_id, last_activity_confirm_ts, last_seen)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                last_activity_confirm_ts=excluded.last_activity_confirm_ts,
                last_seen=excluded.last_seen
            """,
            (user_id, ts, ts),
        )
        await db.commit()


async def set_user_blocked(user_id: int, blocked: bool = True) -> None:
    async with connect_global() as db:
        await db.execute(
            """
            INSERT INTO user_profiles (user_id, is_blocked)
            VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET is_blocked=excluded.is_blocked
            """,
            (user_id, 1 if blocked else 0),
        )
        await db.commit()


async def record_channel_join(
    chat_id: int,
    channel_id: int,
    user_id: int,
    *,
    link_id: str | None = None,
) -> None:
    async with connect_global() as db:
        await db.execute(
            """
            INSERT INTO channel_joins (chat_id, channel_id, link_id, user_id, join_ts)
            VALUES (?, ?, ?, ?, ?)
            """,
            (chat_id, channel_id, link_id or "", user_id, time.time()),
        )
        await db.commit()


async def channel_referral_stats(channel_id: int, days: int = 7) -> list[dict]:
    since = time.time() - days * 86400
    async with connect_global() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT COALESCE(link_id, '') AS link_id, COUNT(*) AS cnt
            FROM channel_joins
            WHERE channel_id=? AND join_ts >= ?
            GROUP BY link_id
            ORDER BY cnt DESC
            LIMIT 15
            """,
            (channel_id, since),
        )
        return [dict(r) for r in await cur.fetchall()]


async def set_subscribed(user_id: int, value: bool) -> None:
    async with connect_global() as db:
        await db.execute(
            "UPDATE users SET subscribed=? WHERE user_id=?",
            (1 if value else 0, user_id),
        )
        await db.commit()


async def is_subscribed_db(user_id: int) -> bool:
    async with connect_global() as db:
        cur = await db.execute(
            "SELECT subscribed FROM users WHERE user_id=?", (user_id,)
        )
        row = await cur.fetchone()
        return bool(row and row[0])


async def next_ticket_number() -> int:
    async with connect_global() as db:
        await db.execute("UPDATE ticket_counter SET value = value + 1 WHERE id=1")
        cur = await db.execute("SELECT value FROM ticket_counter WHERE id=1")
        row = await cur.fetchone()
        await db.commit()
        return row[0] if row else 1


async def create_ticket(
    user_id: int,
    username: str | None,
    category: str,
    subcategory: str | None,
    thread_id: int,
    group_msg_id: int,
) -> int:
    now = time.time()
    async with connect_global() as db:
        cur = await db.execute(
            """
            INSERT INTO tickets
            (user_id, username, category, subcategory, thread_id, group_msg_id,
             created_at, last_user_at, messages_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, '[]')
            """,
            (
                user_id,
                username,
                category,
                subcategory,
                thread_id,
                group_msg_id,
                now,
                now,
            ),
        )
        await db.commit()
        return cur.lastrowid or 0


async def get_open_ticket(user_id: int) -> dict[str, Any] | None:
    async with connect_global() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM tickets WHERE user_id=? AND status='open' ORDER BY id DESC LIMIT 1",
            (user_id,),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def get_ticket_by_thread(thread_id: int) -> dict[str, Any] | None:
    async with connect_global() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM tickets WHERE thread_id=? AND status='open'",
            (thread_id,),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def get_ticket_by_id(ticket_id: int) -> dict[str, Any] | None:
    async with connect_global() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM tickets WHERE id=?", (ticket_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def append_ticket_message(ticket_id: int, role: str, text: str, ts: float) -> None:
    async with connect_global() as db:
        cur = await db.execute(
            "SELECT messages_json FROM tickets WHERE id=?", (ticket_id,)
        )
        row = await cur.fetchone()
        msgs = json.loads(row[0] if row else "[]")
        msgs.append({"role": role, "text": text, "ts": ts})
        field = "last_user_at" if role == "user" else "last_admin_at"
        await db.execute(
            f"UPDATE tickets SET messages_json=?, {field}=? WHERE id=?",
            (json.dumps(msgs, ensure_ascii=False), ts, ticket_id),
        )
        await db.commit()


async def close_ticket(ticket_id: int) -> dict[str, Any] | None:
    now = time.time()
    async with connect_global() as db:
        db.row_factory = aiosqlite.Row
        await db.execute(
            "UPDATE tickets SET status='closed', closed_at=? WHERE id=?",
            (now, ticket_id),
        )
        cur = await db.execute("SELECT * FROM tickets WHERE id=?", (ticket_id,))
        row = await cur.fetchone()
        await db.commit()
        return dict(row) if row else None


async def touch_member(
    chat_id: int,
    user_id: int,
    username: str | None,
    first_name: str | None,
    *,
    count_message: bool = True,
) -> None:
    now = time.time()
    dk = _day_key(now)
    async with connect_chat(chat_id) as db:
        if count_message:
            await db.execute(
                """
                INSERT INTO chat_members
                (chat_id, user_id, first_seen, last_active, msg_day, msg_week, msg_month, msg_total)
                VALUES (?, ?, ?, ?, 1, 1, 1, 1)
                ON CONFLICT(chat_id, user_id) DO UPDATE SET
                    last_active=excluded.last_active,
                    msg_day=msg_day+1,
                    msg_week=msg_week+1,
                    msg_month=msg_month+1,
                    msg_total=msg_total+1
                """,
                (chat_id, user_id, now, now),
            )
            await db.execute(
                """
                INSERT INTO daily_messages (chat_id, day_key, count)
                VALUES (?, ?, 1)
                ON CONFLICT(chat_id, day_key) DO UPDATE SET count=count+1
                """,
                (chat_id, dk),
            )
            await db.execute(
                """
                INSERT INTO user_daily_msgs (chat_id, user_id, day_key, count)
                VALUES (?, ?, ?, 1)
                ON CONFLICT(chat_id, user_id, day_key) DO UPDATE SET count=count+1
                """,
                (chat_id, user_id, dk),
            )
        else:
            await db.execute(
                """
                INSERT INTO chat_members (chat_id, user_id, first_seen, last_active)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(chat_id, user_id) DO UPDATE SET last_active=excluded.last_active
                """,
                (chat_id, user_id, now, now),
            )
        await db.commit()
    await ensure_user(user_id, username, first_name)


async def set_member_first_seen(
    chat_id: int, user_id: int, first_seen_ts: float
) -> None:
    """Задать дату первого появления (перенос с Iris и т.п.)."""
    now = time.time()
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT 1 FROM chat_members WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        if await cur.fetchone():
            await db.execute(
                """
                UPDATE chat_members SET first_seen=?
                WHERE chat_id=? AND user_id=?
                """,
                (first_seen_ts, chat_id, user_id),
            )
        else:
            await db.execute(
                """
                INSERT INTO chat_members
                (chat_id, user_id, first_seen, last_active,
                 msg_day, msg_week, msg_month, msg_total)
                VALUES (?, ?, ?, ?, 0, 0, 0, 0)
                """,
                (chat_id, user_id, first_seen_ts, now),
            )
        await db.commit()


async def get_member(chat_id: int, user_id: int) -> dict[str, Any] | None:
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM chat_members WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def set_custom_tag(chat_id: int, user_id: int, tag: str | None) -> None:
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            INSERT INTO chat_members (chat_id, user_id, custom_tag)
            VALUES (?, ?, ?)
            ON CONFLICT(chat_id, user_id) DO UPDATE SET custom_tag=excluded.custom_tag
            """,
            (chat_id, user_id, tag),
        )
        await db.commit()


async def change_reputation(chat_id: int, user_id: int, delta: int) -> None:
    async with connect_chat(chat_id) as db:
        col = "rep_plus" if delta > 0 else "rep_minus"
        await db.execute(
            f"""
            INSERT INTO chat_members (chat_id, user_id, reputation, {col})
            VALUES (?, ?, ?, 1)
            ON CONFLICT(chat_id, user_id) DO UPDATE SET
                reputation=reputation+?,
                {col}={col}+1
            """,
            (chat_id, user_id, delta, delta),
        )
        await db.commit()


async def rep_limit_check(
    from_id: int, to_id: int, chat_id: int, limit: int = 3
) -> bool:
    dk = _day_key()
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            """
            SELECT count FROM rep_limits
            WHERE from_user_id=? AND to_user_id=? AND chat_id=? AND day_key=?
            """,
            (from_id, to_id, chat_id, dk),
        )
        row = await cur.fetchone()
        if row and row[0] >= limit:
            return False
        await db.execute(
            """
            INSERT INTO rep_limits (from_user_id, to_user_id, chat_id, day_key, count)
            VALUES (?, ?, ?, ?, 1)
            ON CONFLICT(from_user_id, to_user_id, chat_id, day_key)
            DO UPDATE SET count=count+1
            """,
            (from_id, to_id, chat_id, dk),
        )
        await db.commit()
        return True


async def add_award(
    chat_id: int, user_id: int, award: str, from_id: int, limit: int = 1
) -> bool:
    dk = _day_key()
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT count FROM award_limits WHERE from_user_id=? AND chat_id=? AND day_key=?",
            (from_id, chat_id, dk),
        )
        row = await cur.fetchone()
        if row and row[0] >= limit:
            return False
        cur = await db.execute(
            "SELECT awards FROM chat_members WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        m = await cur.fetchone()
        awards = json.loads(m[0]) if m and m[0] else []
        awards.append(award)
        await db.execute(
            """
            INSERT INTO chat_members (chat_id, user_id, awards)
            VALUES (?, ?, ?)
            ON CONFLICT(chat_id, user_id) DO UPDATE SET awards=excluded.awards
            """,
            (chat_id, user_id, json.dumps(awards, ensure_ascii=False)),
        )
        await db.execute(
            """
            INSERT INTO award_limits (from_user_id, chat_id, day_key, count)
            VALUES (?, ?, ?, 1)
            ON CONFLICT(from_user_id, chat_id, day_key) DO UPDATE SET count=count+1
            """,
            (from_id, chat_id, dk),
        )
        await db.commit()
        return True


async def get_chat_rules(chat_id: int) -> str | None:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT rules FROM chat_stats WHERE chat_id=?", (chat_id,)
        )
        row = await cur.fetchone()
        return row[0] if row and row[0] else None


async def set_chat_rules(chat_id: int, rules: str | None) -> None:
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            INSERT INTO chat_stats (chat_id, rules) VALUES (?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET rules=excluded.rules
            """,
            (chat_id, rules),
        )
        await db.commit()


async def get_archive_topic(chat_id: int) -> int | None:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT archive_topic_id FROM chat_stats WHERE chat_id=?",
            (chat_id,),
        )
        row = await cur.fetchone()
        return row[0] if row and row[0] else None


async def set_archive_topic(chat_id: int, topic_id: int) -> None:
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            INSERT INTO chat_stats (chat_id, archive_topic_id) VALUES (?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET archive_topic_id=excluded.archive_topic_id
            """,
            (chat_id, topic_id),
        )
        await db.commit()


async def get_settings(chat_id: int) -> dict:
    from bot.services.settings_defaults import merge_settings

    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT settings FROM chat_stats WHERE chat_id=?", (chat_id,)
        )
        row = await cur.fetchone()
        if row and row[0]:
            return merge_settings(json.loads(row[0]))
        return merge_settings({})


async def save_settings(chat_id: int, settings: dict) -> None:
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            INSERT INTO chat_stats (chat_id, settings) VALUES (?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET settings=excluded.settings
            """,
            (chat_id, json.dumps(settings, ensure_ascii=False)),
        )
        await db.commit()


async def add_moderator(
    chat_id: int,
    user_id: int,
    username: str | None,
    first_name: str | None,
    level: int = 1,
    founder: bool = False,
) -> None:
    from bot.db_paths import ensure_chat_database

    await ensure_chat_database(chat_id)
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            INSERT INTO bot_moderators
            (chat_id, user_id, username, first_name, level, founder)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(chat_id, user_id) DO UPDATE SET
                username=excluded.username,
                first_name=excluded.first_name,
                level=CASE
                    WHEN bot_moderators.founder=1 THEN bot_moderators.level
                    ELSE excluded.level
                END,
                founder=CASE
                    WHEN bot_moderators.founder=1 THEN 1
                    ELSE excluded.founder
                END
            """,
            (chat_id, user_id, username, first_name, level, 1 if founder else 0),
        )
        await db.commit()


async def set_moderator_level(
    chat_id: int, user_id: int, level: int, username: str | None = None, first_name: str | None = None
) -> None:
    level = max(1, min(6, level))
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT founder FROM bot_moderators WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        if row and row[0]:
            level = 6
        await db.execute(
            """
            INSERT INTO bot_moderators (chat_id, user_id, username, first_name, level, founder)
            VALUES (?, ?, ?, ?, ?, COALESCE((SELECT founder FROM bot_moderators WHERE chat_id=? AND user_id=?), 0))
            ON CONFLICT(chat_id, user_id) DO UPDATE SET
                level=CASE
                    WHEN bot_moderators.founder=1 THEN bot_moderators.level
                    ELSE excluded.level
                END,
                username=COALESCE(excluded.username, username),
                first_name=COALESCE(excluded.first_name, first_name)
            """,
            (chat_id, user_id, username or "", first_name or "", level, chat_id, user_id),
        )
        await db.commit()


async def get_moderator_level(chat_id: int, user_id: int) -> int:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT level FROM bot_moderators WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        return row[0] if row else 0


async def is_founder(chat_id: int, user_id: int) -> bool:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT founder FROM bot_moderators WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        return bool(row and row[0])


async def list_moderators_sorted(chat_id: int) -> list[dict]:
    mods = await list_moderators(chat_id)
    for m in mods:
        m["level"] = m.get("level") or 1
    return sorted(mods, key=lambda x: -x["level"])


async def remove_moderator(chat_id: int, user_id: int) -> bool:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT founder FROM bot_moderators WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        if row and row[0]:
            return False
        await db.execute(
            "DELETE FROM bot_moderators WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        await db.commit()
        return True


async def list_moderators(chat_id: int) -> list[dict]:
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM bot_moderators WHERE chat_id=?", (chat_id,)
        )
        return [dict(r) for r in await cur.fetchall()]


async def is_bot_moderator(chat_id: int, user_id: int) -> bool:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT 1 FROM bot_moderators WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        return (await cur.fetchone()) is not None


async def add_report(
    chat_id: int,
    reporter_id: int,
    target_id: int,
    link: str,
    text: str,
) -> int:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            """
            INSERT INTO reports
            (chat_id, reporter_id, target_id, message_link, message_text, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (chat_id, reporter_id, target_id, link, text, time.time()),
        )
        await db.commit()
        return cur.lastrowid or 0


async def list_open_reports(chat_id: int) -> list[dict]:
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM reports WHERE chat_id=? AND status='open' ORDER BY id DESC",
            (chat_id,),
        )
        return [dict(r) for r in await cur.fetchall()]


async def close_report(report_id: int, chat_id: int | None = None) -> None:
    from bot.services.chat_approvals import all_chat_ids

    chats = [chat_id] if chat_id else list(all_chat_ids())
    for cid in chats:
        if cid is None:
            continue
        async with connect_chat(cid) as db:
            cur = await db.execute(
                "UPDATE reports SET status='closed' WHERE id=? AND chat_id=?",
                (report_id, cid),
            )
            await db.commit()
            if cur.rowcount:
                return


async def get_daily_counts(chat_id: int, days: int = 7) -> list[tuple[str, int]]:
    import datetime

    result = []
    async with connect_chat(chat_id) as db:
        for i in range(days - 1, -1, -1):
            d = datetime.date.today() - datetime.timedelta(days=i)
            dk = d.strftime("%Y-%m-%d")
            cur = await db.execute(
                "SELECT count FROM daily_messages WHERE chat_id=? AND day_key=?",
                (chat_id, dk),
            )
            row = await cur.fetchone()
            result.append((dk, row[0] if row else 0))
    return result


async def record_join_leave(chat_id: int, joined: bool) -> None:
    dk = _day_key()
    col = "joined" if joined else "left_count"
    async with connect_chat(chat_id) as db:
        await db.execute(
            f"""
            INSERT INTO member_join_leave (chat_id, day_key, {col})
            VALUES (?, ?, 1)
            ON CONFLICT(chat_id, day_key) DO UPDATE SET {col}={col}+1
            """,
            (chat_id, dk),
        )
        await db.commit()


async def get_join_leave(chat_id: int, day_key: str) -> tuple[int, int]:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT joined, left_count FROM member_join_leave WHERE chat_id=? AND day_key=?",
            (chat_id, day_key),
        )
        row = await cur.fetchone()
        return (row[0], row[1]) if row else (0, 0)


async def get_stale_open_tickets(max_age_no_admin: float) -> list[dict]:
    """Tickets with no admin reply for max_age seconds."""
    now = time.time()
    async with connect_global() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM tickets WHERE status='open'",
        )
        rows = [dict(r) for r in await cur.fetchall()]
    result = []
    for t in rows:
        last_admin = t.get("last_admin_at")
        created = t["created_at"]
        ref = last_admin or created
        if now - ref >= max_age_no_admin:
            result.append(t)
    return result


async def get_tickets_for_reminder(after_admin_hours: float) -> list[dict]:
    now = time.time()
    async with connect_global() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM tickets WHERE status='open' AND reminded=0",
        )
        rows = [dict(r) for r in await cur.fetchall()]
    out = []
    for t in rows:
        la = t.get("last_admin_at")
        lu = t.get("last_user_at") or t["created_at"]
        if la and la > lu and now - la >= after_admin_hours:
            out.append(t)
    return out


async def mark_ticket_reminded(ticket_id: int) -> None:
    async with connect_global() as db:
        await db.execute(
            "UPDATE tickets SET reminded=1 WHERE id=?", (ticket_id,)
        )
        await db.commit()


async def reset_ticket_reminded(ticket_id: int) -> None:
    async with connect_global() as db:
        await db.execute(
            "UPDATE tickets SET reminded=0, auto_close_warned=0 WHERE id=?",
            (ticket_id,),
        )
        await db.commit()


async def get_closed_tickets_for_cleanup(after_seconds: float) -> list[dict]:
    now = time.time()
    async with connect_global() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM tickets WHERE status='closed' AND closed_at IS NOT NULL",
        )
        return [
            dict(r)
            for r in await cur.fetchall()
            if r["closed_at"] and now - r["closed_at"] >= after_seconds
        ]


async def delete_ticket_record(ticket_id: int) -> None:
    async with connect_global() as db:
        await db.execute("DELETE FROM tickets WHERE id=?", (ticket_id,))
        await db.commit()


# --- Lin ---
async def get_lin(chat_id: int, user_id: int) -> dict:
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM lin_players WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        if row:
            return dict(row)
        return {"ml": 0, "last_play": 0}


async def set_lin(chat_id: int, user_id: int, ml: int, last_play: float) -> None:
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            INSERT INTO lin_players (chat_id, user_id, ml, last_play)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(chat_id, user_id) DO UPDATE SET ml=excluded.ml, last_play=excluded.last_play
            """,
            (chat_id, user_id, ml, last_play),
        )
        await db.commit()
    async with connect_global() as db:
        await db.execute(
            """
            INSERT INTO lin_global (user_id, ml) VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET ml=excluded.ml
            """,
            (user_id, ml),
        )
        await db.commit()


async def lin_chat_rank(chat_id: int, user_id: int) -> int:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT user_id FROM lin_players WHERE chat_id=? ORDER BY ml DESC",
            (chat_id,),
        )
        ids = [r[0] for r in await cur.fetchall()]
        return ids.index(user_id) + 1 if user_id in ids else len(ids) + 1


async def add_warn(
    chat_id: int, user_id: int, reason: str, expires_at: float
) -> None:
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            INSERT INTO warns (chat_id, user_id, reason, expires_at, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (chat_id, user_id, reason, expires_at, time.time()),
        )
        await db.commit()


async def lin_global_rank(user_id: int) -> int:
    async with connect_global() as db:
        cur = await db.execute("SELECT user_id FROM lin_global ORDER BY ml DESC")
        ids = [r[0] for r in await cur.fetchall()]
        return ids.index(user_id) + 1 if user_id in ids else len(ids) + 1


async def lin_clear_cooldown(chat_id: int, user_id: int | None = None) -> int:
    async with connect_chat(chat_id) as db:
        if user_id is not None:
            cur = await db.execute(
                "UPDATE lin_players SET last_play=0 WHERE chat_id=? AND user_id=?",
                (chat_id, user_id),
            )
        else:
            cur = await db.execute(
                "UPDATE lin_players SET last_play=0 WHERE chat_id=?",
                (chat_id,),
            )
        await db.commit()
        return cur.rowcount


async def get_user_daily_counts(
    chat_id: int, user_id: int, days: int = 7
) -> list[tuple[str, int]]:
    import datetime

    result = []
    async with connect_chat(chat_id) as db:
        for i in range(days - 1, -1, -1):
            d = datetime.date.today() - datetime.timedelta(days=i)
            dk = d.strftime("%Y-%m-%d")
            cur = await db.execute(
                """
                SELECT count FROM user_daily_msgs
                WHERE chat_id=? AND user_id=? AND day_key=?
                """,
                (chat_id, user_id, dk),
            )
            row = await cur.fetchone()
            result.append((dk, row[0] if row else 0))
    return result


async def mark_ticket_pinned(ticket_id: int) -> None:
    async with connect_global() as db:
        await db.execute(
            "UPDATE tickets SET pinned=1 WHERE id=?", (ticket_id,)
        )
        await db.commit()


async def get_stale_unpinned_tickets(max_age: float) -> list[dict]:
    now = time.time()
    async with connect_global() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM tickets WHERE status='open' AND (pinned IS NULL OR pinned=0)",
        )
        rows = [dict(r) for r in await cur.fetchall()]
    out = []
    for t in rows:
        ref = t.get("last_admin_at") or t["created_at"]
        if now - ref >= max_age:
            out.append(t)
    return out


async def get_awards(chat_id: int, user_id: int) -> list[str]:
    m = await get_member(chat_id, user_id)
    if not m:
        return []
    return json.loads(m.get("awards") or "[]")


async def set_awards(chat_id: int, user_id: int, awards: list[str]) -> None:
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            INSERT INTO chat_members (chat_id, user_id, awards)
            VALUES (?, ?, ?)
            ON CONFLICT(chat_id, user_id) DO UPDATE SET awards=excluded.awards
            """,
            (chat_id, user_id, json.dumps(awards, ensure_ascii=False)),
        )
        await db.commit()


async def remove_award_at(chat_id: int, user_id: int, index: int) -> bool:
    awards = await get_awards(chat_id, user_id)
    if 0 <= index < len(awards):
        awards.pop(index)
        await set_awards(chat_id, user_id, awards)
        return True
    return False


async def edit_award_at(chat_id: int, user_id: int, index: int, text: str) -> bool:
    awards = await get_awards(chat_id, user_id)
    if 0 <= index < len(awards):
        awards[index] = text
        await set_awards(chat_id, user_id, awards)
        return True
    return False


async def get_users_info(user_ids: list[int]) -> dict[int, dict]:
    """Имена из global.db (users)."""
    if not user_ids:
        return {}
    async with connect_global() as db:
        db.row_factory = aiosqlite.Row
        ph = ",".join("?" * len(user_ids))
        cur = await db.execute(
            f"SELECT user_id, username, first_name FROM users WHERE user_id IN ({ph})",
            user_ids,
        )
        return {r["user_id"]: dict(r) for r in await cur.fetchall()}


def _label_from_user_info(uid: int, info: dict | None) -> str:
    if not info:
        return str(uid)
    if info.get("first_name"):
        return info["first_name"]
    if info.get("username"):
        return f"@{info['username']}"
    return str(uid)


async def get_top_members(
    chat_id: int, *, today: bool = False, limit: int = 15
) -> list[dict]:
    """Топ по сообщениям: today — за сегодня, иначе за всё время."""
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        if today:
            dk = _day_key()
            cur = await db.execute(
                """
                SELECT user_id, count AS score
                FROM user_daily_msgs
                WHERE chat_id=? AND day_key=? AND count > 0
                ORDER BY count DESC
                LIMIT ?
                """,
                (chat_id, dk, limit),
            )
        else:
            cur = await db.execute(
                """
                SELECT user_id, msg_total AS score
                FROM chat_members
                WHERE chat_id=? AND msg_total > 0
                ORDER BY msg_total DESC
                LIMIT ?
                """,
                (chat_id, limit),
            )
        rows = [dict(r) for r in await cur.fetchall()]
    infos = await get_users_info([r["user_id"] for r in rows])
    for r in rows:
        r["display"] = _label_from_user_info(r["user_id"], infos.get(r["user_id"]))
    return rows


# --- Work mini-game ---
async def get_work_player(chat_id: int, user_id: int) -> dict | None:
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM work_players WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def ensure_work_player(chat_id: int, user_id: int) -> dict:
    from bot.services.work_game import business_tier_for_user

    existing = await get_work_player(chat_id, user_id)
    if existing:
        if existing.get("business_tier") is None:
            tier = business_tier_for_user(user_id)
            async with connect_chat(chat_id) as db:
                await db.execute(
                    """
                    UPDATE work_players SET business_tier=? WHERE chat_id=? AND user_id=?
                    """,
                    (tier, chat_id, user_id),
                )
                await db.commit()
            existing["business_tier"] = tier
        return existing
    tier = business_tier_for_user(user_id)
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            INSERT INTO work_players
            (chat_id, user_id, balance, job_level, last_work, business_tier, business_idx)
            VALUES (?, ?, 0, 1, NULL, ?, NULL)
            """,
            (chat_id, user_id, tier),
        )
        await db.commit()
    return {
        "chat_id": chat_id,
        "user_id": user_id,
        "balance": 0,
        "job_level": 1,
        "last_work": None,
        "business_tier": tier,
        "business_idx": None,
    }


async def work_collect(chat_id: int, user_id: int, amount: int) -> None:
    now = time.time()
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            UPDATE work_players
            SET balance=balance+?, last_work=?, last_earn=?
            WHERE chat_id=? AND user_id=?
            """,
            (amount, now, amount, chat_id, user_id),
        )
        await db.commit()


async def work_adjust_balance(chat_id: int, user_id: int, delta: int, allow_negative: bool = False) -> bool:
    async with connect_chat(chat_id) as db:
        if delta < 0 and not allow_negative:
            cur = await db.execute(
                "SELECT balance FROM work_players WHERE chat_id=? AND user_id=?",
                (chat_id, user_id),
            )
            row = await cur.fetchone()
            if not row or row[0] + delta < 0:
                return False
        await db.execute(
            "UPDATE work_players SET balance=balance+? WHERE chat_id=? AND user_id=?",
            (delta, chat_id, user_id),
        )
        await db.commit()
        return True


async def work_update_player_fields(
    chat_id: int, user_id: int, **fields: Any
) -> None:
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    vals = list(fields.values()) + [chat_id, user_id]
    async with connect_chat(chat_id) as db:
        await db.execute(
            f"UPDATE work_players SET {cols} WHERE chat_id=? AND user_id=?",
            vals,
        )
        await db.commit()


async def get_work_chat_meta(chat_id: int) -> dict:
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM work_chat_meta WHERE chat_id=?", (chat_id,)
        )
        row = await cur.fetchone()
        if row:
            return dict(row)
        await db.execute(
            """
            INSERT INTO work_chat_meta (chat_id, exchange_rate, last_rate_tick, treasury)
            VALUES (?, 90, ?, 1000000)
            """,
            (chat_id, time.time()),
        )
        await db.commit()
        return {
            "chat_id": chat_id,
            "exchange_rate": 90.0,
            "last_rate_event": None,
            "last_rate_tick": time.time(),
            "casino_owner_id": None,
            "treasury": 1_000_000,
        }


async def get_work_treasury(chat_id: int) -> int:
    meta = await get_work_chat_meta(chat_id)
    return int(meta.get("treasury") if meta.get("treasury") is not None else 1_000_000)


async def work_rob_from_treasury(chat_id: int, user_id: int, amount: int) -> bool:
    if amount <= 0:
        return False
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT treasury FROM work_chat_meta WHERE chat_id=?", (chat_id,)
        )
        row = await cur.fetchone()
        if not row:
            return False
        treasury = int(row[0] if row[0] is not None else 1_000_000)
        if treasury < amount:
            return False
        cur = await db.execute(
            """
            UPDATE work_players SET balance=balance+?
            WHERE chat_id=? AND user_id=?
            """,
            (amount, chat_id, user_id),
        )
        if cur.rowcount == 0:
            return False
        await db.execute(
            "UPDATE work_chat_meta SET treasury=treasury-? WHERE chat_id=?",
            (amount, chat_id),
        )
        await _log_treasury_movement(db, chat_id, -amount)
        await db.commit()
        return True


async def _log_treasury_movement(db, chat_id: int, amount: int) -> None:
    """Записать движение казны в леджер (для статистики за 24ч)."""
    if not amount:
        return
    try:
        await db.execute(
            "INSERT INTO work_treasury_ledger (chat_id, amount, created_at) VALUES (?, ?, ?)",
            (chat_id, int(amount), time.time()),
        )
    except Exception:
        pass


async def work_treasury_stats_24h(chat_id: int) -> tuple[int, int]:
    """Сумма пополнений и снятий казны за последние 24 часа: (пополнено, снято)."""
    since = time.time() - 86400
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN amount > 0 THEN amount ELSE 0 END), 0),
                COALESCE(SUM(CASE WHEN amount < 0 THEN -amount ELSE 0 END), 0)
            FROM work_treasury_ledger
            WHERE chat_id=? AND created_at >= ?
            """,
            (chat_id, since),
        )
        row = await cur.fetchone()
        if not row:
            return 0, 0
        return int(row[0] or 0), int(row[1] or 0)


async def work_clear_robbery_cd(chat_id: int, user_id: int | None = None) -> int:
    async with connect_chat(chat_id) as db:
        if user_id is not None:
            cur = await db.execute(
                "UPDATE work_players SET last_robbery=0 WHERE chat_id=? AND user_id=?",
                (chat_id, user_id),
            )
        else:
            cur = await db.execute(
                "UPDATE work_players SET last_robbery=0 WHERE chat_id=?",
                (chat_id,),
            )
        await db.commit()
        return cur.rowcount


async def work_add_treasury(chat_id: int, amount: int) -> int:
    if amount == 0:
        meta = await get_work_chat_meta(chat_id)
        return int(meta.get("treasury") or 0)
    async with connect_chat(chat_id) as db:
        if amount < 0:
            cur = await db.execute(
                "SELECT treasury FROM work_chat_meta WHERE chat_id=?",
                (chat_id,),
            )
            row = await cur.fetchone()
            treasury = int(row[0] if row and row[0] is not None else 1_000_000)
            if treasury + amount < 0:
                return treasury
            await db.execute(
                "UPDATE work_chat_meta SET treasury=treasury+? WHERE chat_id=?",
                (amount, chat_id),
            )
        else:
            await db.execute(
                """
                INSERT INTO work_chat_meta (chat_id, exchange_rate, last_rate_tick, treasury)
                VALUES (?, 90, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET treasury=treasury+excluded.treasury
                """,
                (chat_id, time.time(), amount),
            )
        await _log_treasury_movement(db, chat_id, amount)
        await db.commit()
        cur = await db.execute(
            "SELECT treasury FROM work_chat_meta WHERE chat_id=?", (chat_id,)
        )
        row = await cur.fetchone()
        return int(row[0]) if row else amount


async def set_work_exchange_rate(
    chat_id: int,
    rate: float,
    *,
    event: bool = False,
    trend: int | None = None,
    volatility: float | None = None,
    history: str | None = None,
    frozen_until: float | None = None,
) -> None:
    now = time.time()
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            INSERT INTO work_chat_meta (chat_id, exchange_rate, last_rate_event, last_rate_tick, rate_trend, rate_volatility, rate_history, rate_frozen_until)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                exchange_rate=excluded.exchange_rate,
                last_rate_event=excluded.last_rate_event,
                last_rate_tick=excluded.last_rate_tick,
                rate_trend=COALESCE(excluded.rate_trend, work_chat_meta.rate_trend),
                rate_volatility=COALESCE(excluded.rate_volatility, work_chat_meta.rate_volatility),
                rate_history=COALESCE(excluded.rate_history, work_chat_meta.rate_history),
                rate_frozen_until=COALESCE(excluded.rate_frozen_until, work_chat_meta.rate_frozen_until)
            """,
            (chat_id, rate, now if event else None, now, trend, volatility, history, frozen_until),
        )
        await db.commit()


async def work_forbes_top(chat_id: int, limit: int = 10) -> list[dict]:
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT user_id, balance, usd_cents, gram_cents FROM work_players
            WHERE chat_id=? AND forbes_paid=1
            ORDER BY balance DESC LIMIT ?
            """,
            (chat_id, limit),
        )
        return [dict(r) for r in await cur.fetchall()]


async def work_forbes_pay(chat_id: int, user_id: int, cost: int = 25_000) -> bool:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT balance, forbes_paid FROM work_players WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        if not row:
            return False
        balance = int(row[0] or 0)
        if balance < cost or int(row[1] or 0):
            return False
        cur = await db.execute(
            """
            UPDATE work_players SET balance=balance-?, forbes_paid=1
            WHERE chat_id=? AND user_id=? AND forbes_paid=0 AND balance>=?
            """,
            (cost, chat_id, user_id, cost),
        )
        if cur.rowcount == 0:
            return False
        await db.commit()
    await work_add_treasury(chat_id, cost)
    return True


async def work_exchange_rub_to_usd(
    chat_id: int, user_id: int, rub: int, rate: float
) -> bool:
    usd_cents = int((rub / rate) * 100)
    if usd_cents <= 0:
        return False
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT balance FROM work_players WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        if not row or row[0] < rub:
            return False
        await db.execute(
            """
            UPDATE work_players
            SET balance=balance-?, usd_cents=usd_cents+?, rub_spent_on_usd=rub_spent_on_usd+?
            WHERE chat_id=? AND user_id=?
            """,
            (rub, usd_cents, rub, chat_id, user_id),
        )
        await db.commit()
        return True


async def work_exchange_rub_to_gram(
    chat_id: int, user_id: int, rub: int, rate: float
) -> bool:
    gram_cents = int((rub / rate) * 100)
    if gram_cents <= 0:
        return False
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT balance FROM work_players WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        if not row or row[0] < rub:
            return False
        await db.execute(
            """
            UPDATE work_players
            SET balance=balance-?, gram_cents=gram_cents+?, rub_spent_on_gram=rub_spent_on_gram+?
            WHERE chat_id=? AND user_id=?
            """,
            (rub, gram_cents, rub, chat_id, user_id),
        )
        await db.commit()
        return True


async def work_exchange_gram_to_rub(
    chat_id: int, user_id: int, gram_whole: float, rate: float
) -> bool:
    gram_cents = int(gram_whole * 100)
    rub = int(gram_whole * rate)
    if gram_cents <= 0 or rub <= 0:
        return False
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT gram_cents, rub_spent_on_gram FROM work_players WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        if not row or row[0] < gram_cents:
            return False
        old_cents = row[0]
        old_spent = row[1] or 0
        if old_cents <= gram_cents:
            new_spent = 0
        else:
            sold_ratio = gram_cents / old_cents
            new_spent = int(old_spent * (1 - sold_ratio))
        await db.execute(
            """
            UPDATE work_players
            SET balance=balance+?, gram_cents=gram_cents-?, rub_spent_on_gram=?
            WHERE chat_id=? AND user_id=?
            """,
            (rub, gram_cents, new_spent, chat_id, user_id),
        )
        await db.commit()
        return True


async def work_exchange_usd_to_rub(
    chat_id: int, user_id: int, usd_whole: int, rate: float
) -> bool:
    usd_cents = usd_whole * 100
    rub = int(usd_whole * rate)
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT usd_cents, rub_spent_on_usd FROM work_players WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        if not row or row[0] < usd_cents:
            return False
        old_cents = row[0]
        old_spent = row[1] or 0
        if old_cents <= usd_cents:
            new_spent = 0
        else:
            sold_ratio = usd_cents / old_cents
            new_spent = int(old_spent * (1 - sold_ratio))
        await db.execute(
            """
            UPDATE work_players
            SET balance=balance+?, usd_cents=usd_cents-?, rub_spent_on_usd=?
            WHERE chat_id=? AND user_id=?
            """,
            (rub, usd_cents, new_spent, chat_id, user_id),
        )
        await db.commit()
        return True


async def get_casino_owner(chat_id: int) -> int | None:
    meta = await get_work_chat_meta(chat_id)
    return meta.get("casino_owner_id")


async def set_casino_owner(chat_id: int, user_id: int) -> bool:
    initial_balance = 50_000_000

    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT casino_owner_id FROM work_chat_meta WHERE chat_id=?", (chat_id,)
        )
        row = await cur.fetchone()
        if row and row[0]:
            return False
        await db.execute(
            """
            INSERT INTO work_chat_meta (chat_id, exchange_rate, casino_owner_id, last_rate_tick, casino_balance)
            VALUES (?, 90, ?, ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                casino_owner_id=excluded.casino_owner_id,
                casino_balance=COALESCE(work_chat_meta.casino_balance, 0)+excluded.casino_balance
            """,
            (chat_id, user_id, time.time(), initial_balance),
        )
        await db.commit()
        return True


async def add_casino_stake(chat_id: int, user_id: int) -> bool:
    meta = await get_work_chat_meta(chat_id)
    if not meta.get("casino_owner_id"):
        return False
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT 1 FROM work_casino_stakes WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        if await cur.fetchone():
            return False
        await db.execute(
            "INSERT INTO work_casino_stakes (chat_id, user_id, pct) VALUES (?, ?, 3)",
            (chat_id, user_id),
        )
        await db.commit()
        return True


async def get_casino_stakes(chat_id: int) -> list[dict]:
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT user_id, pct FROM work_casino_stakes WHERE chat_id=?",
            (chat_id,),
        )
        return [dict(r) for r in await cur.fetchall()]


async def work_casino_record(
    chat_id: int,
    user_id: int,
    *,
    won: bool,
    day_key: str,
    bet: int = 0,
) -> None:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            """
            SELECT casino_wins, casino_streak, casino_games_day, casino_day_key,
                   casino_losses, casino_max_bet, casino_min_bet, casino_loss_streak
            FROM work_players WHERE chat_id=? AND user_id=?
            """,
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        wins = row[0] or 0
        streak = row[1] or 0
        games = row[2] or 0
        dk = row[3]
        losses = row[4] or 0
        max_bet = row[5] or 0
        min_bet = row[6] or 0
        loss_streak = row[7] or 0
        if dk != day_key:
            games = 0
        games += 1
        if won:
            wins += 1
            streak += 1
            loss_streak = 0
        else:
            losses += 1
            streak = 0
            loss_streak += 1
        if bet > 0:
            max_bet = max(max_bet, bet)
            min_bet = bet if min_bet <= 0 else min(min_bet, bet)
        await db.execute(
            """
            UPDATE work_players SET
                casino_wins=?, casino_streak=?, casino_games_day=?,
                casino_day_key=?, casino_last_game=?, casino_losses=?,
                casino_max_bet=?, casino_min_bet=?, casino_last_bet=?,
                casino_loss_streak=?
            WHERE chat_id=? AND user_id=?
            """,
            (
                wins, streak, games, day_key, time.time(), losses,
                max_bet, min_bet, bet if bet else None, loss_streak,
                chat_id, user_id,
            ),
        )
        await db.commit()


async def casino_adjust_balance(chat_id: int, delta: int) -> int:
    await get_work_chat_meta(chat_id)
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            UPDATE work_chat_meta
            SET casino_balance=COALESCE(casino_balance, 0)+?
            WHERE chat_id=?
            """,
            (delta, chat_id),
        )
        await db.commit()
        cur = await db.execute(
            "SELECT casino_balance FROM work_chat_meta WHERE chat_id=?",
            (chat_id,),
        )
        row = await cur.fetchone()
        return int(row[0] or 0) if row else 0


async def casino_set_withdrawal_pending(chat_id: int, amount: int) -> None:
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            UPDATE work_chat_meta
            SET casino_withdrawal_pending=?, casino_withdrawal_pending_since=?
            WHERE chat_id=?
            """,
            (amount, time.time(), chat_id),
        )
        await db.commit()


async def casino_clear_withdrawal_pending(chat_id: int) -> None:
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            UPDATE work_chat_meta
            SET casino_withdrawal_pending=0, casino_withdrawal_pending_since=0
            WHERE chat_id=?
            """,
            (chat_id,),
        )
        await db.commit()


async def casino_add_share_earnings(chat_id: int, user_id: int, amount: int) -> None:
    if amount <= 0:
        return
    await ensure_work_player(chat_id, user_id)
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            UPDATE work_players
            SET casino_share_earnings=COALESCE(casino_share_earnings, 0)+?
            WHERE chat_id=? AND user_id=?
            """,
            (amount, chat_id, user_id),
        )
        await db.commit()


async def casino_withdraw_share_earnings(chat_id: int, user_id: int, amount: int) -> bool:
    if amount <= 0:
        return False
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            """
            SELECT casino_share_earnings FROM work_players
            WHERE chat_id=? AND user_id=?
            """,
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        earned = int(row[0] or 0) if row else 0
        if earned < amount:
            return False
        await db.execute(
            """
            UPDATE work_players
            SET casino_share_earnings=casino_share_earnings-?,
                balance=balance+?
            WHERE chat_id=? AND user_id=?
            """,
            (amount, amount, chat_id, user_id),
        )
        await db.commit()
        return True


async def work_casino_meta_add(
    chat_id: int,
    *,
    total_won: int = 0,
    total_lost: int = 0,
) -> None:
    if total_won <= 0 and total_lost <= 0:
        return
    async with connect_chat(chat_id) as db:
        if total_won:
            await db.execute(
                """
                UPDATE work_chat_meta SET casino_total_won=COALESCE(casino_total_won,0)+?
                WHERE chat_id=?
                """,
                (total_won, chat_id),
            )
        if total_lost:
            await db.execute(
                """
                UPDATE work_chat_meta SET casino_total_lost=COALESCE(casino_total_lost,0)+?
                WHERE chat_id=?
                """,
                (total_lost, chat_id),
            )
        await db.commit()


async def work_players_above_balance(chat_id: int, min_balance: int) -> list[dict]:
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT user_id, balance, wealth_tax_at FROM work_players
            WHERE chat_id=? AND balance >= ?
            """,
            (chat_id, min_balance),
        )
        return [dict(r) for r in await cur.fetchall()]


async def work_players_poor_bonus_eligible(
    chat_id: int, max_balance: int, cooldown_sec: float, now: float
) -> list[dict]:
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT user_id, balance, poor_bonus_at FROM work_players
            WHERE chat_id=? AND balance < ?
            """,
            (chat_id, max_balance),
        )
        out = []
        for r in await cur.fetchall():
            d = dict(r)
            last = float(d.get("poor_bonus_at") or 0)
            if last and now - last < cooldown_sec:
                continue
            out.append(d)
        return out


async def work_player_has_worked(chat_id: int, user_id: int) -> bool:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            """
            SELECT 1 FROM work_players
            WHERE chat_id=? AND user_id=?
              AND (last_work IS NOT NULL OR COALESCE(exp, 0) > 0)
            """,
            (chat_id, user_id),
        )
        return (await cur.fetchone()) is not None


async def find_user_in_chats(user_id: int, chat_ids: list[int]) -> list[dict]:
    """Чаты, где пользователь есть в chat_members."""
    found = []
    for cid in chat_ids:
        m = await get_member(cid, user_id)
        if m:
            found.append({"chat_id": cid, "member": m})
    return found


async def work_random_player(chat_id: int, exclude_id: int) -> dict | None:
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT * FROM work_players
            WHERE chat_id=? AND user_id!=? AND last_earn > 0
            ORDER BY RANDOM() LIMIT 1
            """,
            (chat_id, exclude_id),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def get_custom_business(chat_id: int, owner_id: int) -> dict | None:
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM work_custom_business WHERE chat_id=? AND owner_id=?",
            (chat_id, owner_id),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def create_custom_business(
    chat_id: int, owner_id: int, name: str, cost: int
) -> bool:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT balance FROM work_players WHERE chat_id=? AND user_id=?",
            (chat_id, owner_id),
        )
        row = await cur.fetchone()
        if not row or row[0] < cost:
            return False
        cur = await db.execute(
            "SELECT 1 FROM work_custom_business WHERE chat_id=? AND owner_id=?",
            (chat_id, owner_id),
        )
        if await cur.fetchone():
            return False
        await db.execute(
            "UPDATE work_players SET balance=balance-? WHERE chat_id=? AND user_id=?",
            (cost, chat_id, owner_id),
        )
        await db.execute(
            """
            INSERT INTO work_custom_business (chat_id, owner_id, name, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (chat_id, owner_id, name, time.time()),
        )
        await db.commit()
        return True


async def count_business_employees(chat_id: int, owner_id: int) -> int:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT COUNT(*) FROM work_business_jobs WHERE chat_id=? AND business_owner_id=?",
            (chat_id, owner_id),
        )
        row = await cur.fetchone()
        return row[0] if row else 0


async def count_employee_jobs(chat_id: int, employee_id: int) -> int:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT COUNT(*) FROM work_business_jobs WHERE chat_id=? AND employee_id=?",
            (chat_id, employee_id),
        )
        row = await cur.fetchone()
        return row[0] if row else 0


async def add_business_job(chat_id: int, owner_id: int, employee_id: int) -> bool:
    if owner_id == employee_id:
        return False
    if await count_business_employees(chat_id, owner_id) >= 15:
        return False
    employee = await get_work_player(chat_id, employee_id)
    slot_limit = max(1, int((employee or {}).get("business_slots") or 1))
    if await count_employee_jobs(chat_id, employee_id) >= slot_limit:
        return False
    async with connect_chat(chat_id) as db:
        try:
            await db.execute(
                """
                INSERT INTO work_business_jobs (chat_id, business_owner_id, employee_id)
                VALUES (?, ?, ?)
                """,
                (chat_id, owner_id, employee_id),
            )
            await db.commit()
            return True
        except Exception:
            return False


async def get_employee_businesses(chat_id: int, employee_id: int) -> list[dict]:
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT b.owner_id, b.name
            FROM work_business_jobs j
            JOIN work_custom_business b
              ON j.chat_id=b.chat_id AND j.business_owner_id=b.owner_id
            WHERE j.chat_id=? AND j.employee_id=?
            """,
            (chat_id, employee_id),
        )
        return [dict(r) for r in await cur.fetchall()]


async def get_business_employees(chat_id: int, owner_id: int) -> list[int]:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT employee_id FROM work_business_jobs WHERE chat_id=? AND business_owner_id=?",
            (chat_id, owner_id),
        )
        return [r[0] for r in await cur.fetchall()]


async def work_add_exp(chat_id: int, user_id: int, amount: int) -> None:
    from bot.services.work_exp import exp_needed, apply_level_up

    if amount <= 0:
        return
    player = await get_work_player(chat_id, user_id)
    if not player:
        return
    exp = int(player.get("exp") or 0) + amount
    level = int(player.get("level") or 1)
    exp, level = apply_level_up(exp, level)
    await work_update_player_fields(chat_id, user_id, exp=exp, level=level)


async def work_hire(chat_id: int, user_id: int, level: int, cost: int) -> bool:
    import logging

    log = logging.getLogger(__name__)
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            """
            SELECT balance, job_level FROM work_players
            WHERE chat_id=? AND user_id=?
            """,
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        if not row or row[0] < cost:
            return False
        balance_before = int(row[0])
        await db.execute(
            """
            UPDATE work_players SET balance=balance-?, job_level=?
            WHERE chat_id=? AND user_id=?
            """,
            (cost, level, chat_id, user_id),
        )
        await db.commit()
        log.info(
            "work_hire chat=%s user=%s level=%s cost=%s balance %s->%s",
            chat_id,
            user_id,
            level,
            cost,
            balance_before,
            balance_before - cost,
        )
        return True


async def work_buy_business(
    chat_id: int, user_id: int, business_idx: int, price: int
) -> bool:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            """
            SELECT balance, business_idx FROM work_players
            WHERE chat_id=? AND user_id=?
            """,
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        if not row or row[0] < price or row[1] is not None:
            return False
        await db.execute(
            """
            UPDATE work_players SET balance=balance-?, business_idx=?
            WHERE chat_id=? AND user_id=?
            """,
            (price, business_idx, chat_id, user_id),
        )
        await db.commit()
        return True


async def lin_top(chat_id: int, limit: int = 10) -> list[dict]:
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT user_id, ml
            FROM lin_players
            WHERE chat_id=? AND ml > 0
            ORDER BY ml DESC
            LIMIT ?
            """,
            (chat_id, limit),
        )
        rows = [dict(r) for r in await cur.fetchall()]
    infos = await get_users_info([r["user_id"] for r in rows])
    for r in rows:
        r["display"] = _label_from_user_info(r["user_id"], infos.get(r["user_id"]))
    return rows


async def list_chat_member_ids(chat_id: int, limit: int = 200) -> list[dict]:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            """
            SELECT user_id FROM chat_members
            WHERE chat_id=?
            ORDER BY last_active DESC
            LIMIT ?
            """,
            (chat_id, limit),
        )
        ids = [r[0] for r in await cur.fetchall()]
    infos = await get_users_info(ids)
    return [
        {
            "user_id": uid,
            "display": _label_from_user_info(uid, infos.get(uid)),
        }
        for uid in ids
    ]


async def get_tickets_auto_close_warn(after_sec: float) -> list[dict]:
    """Предупреждение за ~30 мин до автозакрытия."""
    now = time.time()
    warn_at = after_sec - 1800  # 11.5 ч при закрытии через 12 ч
    async with connect_global() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM tickets WHERE status='open' AND auto_close_warned=0",
        )
        rows = [dict(r) for r in await cur.fetchall()]
    out = []
    for t in rows:
        la = t.get("last_admin_at")
        lu = t.get("last_user_at") or t["created_at"]
        if not la or la <= lu:
            continue
        idle = now - la
        if warn_at <= idle < after_sec:
            out.append(t)
    return out


async def get_tickets_auto_close(after_sec: float) -> list[dict]:
    now = time.time()
    async with connect_global() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM tickets WHERE status='open'")
        rows = [dict(r) for r in await cur.fetchall()]
    out = []
    for t in rows:
        la = t.get("last_admin_at")
        lu = t.get("last_user_at") or t["created_at"]
        if not la or la <= lu:
            continue
        if now - la >= after_sec:
            out.append(t)
    return out


async def mark_ticket_auto_close_warned(ticket_id: int) -> None:
    async with connect_global() as db:
        await db.execute(
            "UPDATE tickets SET auto_close_warned=1 WHERE id=?", (ticket_id,)
        )
        await db.commit()


async def chat_member_counts(chat_id: int, active_days: int = 7) -> dict:
    import datetime

    threshold = time.time() - active_days * 86400
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT COUNT(*) FROM chat_members WHERE chat_id=?", (chat_id,)
        )
        total = (await cur.fetchone())[0]
        cur = await db.execute(
            """
            SELECT COUNT(*) FROM chat_members
            WHERE chat_id=? AND last_active >= ?
            """,
            (chat_id, threshold),
        )
        active = (await cur.fetchone())[0]
    return {
        "total": total,
        "active": active,
        "inactive": max(0, total - active),
    }


async def clear_warns(chat_id: int, user_id: int) -> int:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT COUNT(*) FROM warns WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        n = (await cur.fetchone())[0]
        await db.execute(
            "DELETE FROM warns WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        await db.commit()
        return n


async def get_warn_count(chat_id: int, user_id: int) -> int:
    now = time.time()
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            """
            SELECT COUNT(*) FROM warns
            WHERE chat_id=? AND user_id=? AND expires_at > ?
            """,
            (chat_id, user_id, now),
        )
        return (await cur.fetchone())[0]


async def bump_spam_warn(chat_id: int, user_id: int) -> int:
    now = time.time()
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            INSERT INTO spam_warns (chat_id, user_id, count, updated_at)
            VALUES (?, ?, 1, ?)
            ON CONFLICT(chat_id, user_id) DO UPDATE SET
                count=count+1, updated_at=excluded.updated_at
            """,
            (chat_id, user_id, now),
        )
        cur = await db.execute(
            "SELECT count FROM spam_warns WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        await db.commit()
        return row[0] if row else 1


async def add_to_whitelist(chat_id: int, user_id: int) -> None:
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            INSERT OR REPLACE INTO whitelist (chat_id, user_id, added_at)
            VALUES (?, ?, ?)
            """,
            (chat_id, user_id, time.time()),
        )
        await db.commit()


async def is_whitelisted(chat_id: int, user_id: int) -> bool:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT 1 FROM whitelist WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        return (await cur.fetchone()) is not None


async def reset_daily_msg_counters() -> None:
    from bot.services.chat_approvals import all_chat_ids

    for cid in all_chat_ids():
        async with connect_chat(cid) as db:
            await db.execute("UPDATE chat_members SET msg_day=0")
            await db.commit()


async def all_chats_with_settings() -> list[int]:
    from bot.services.chat_approvals import all_chat_ids

    out: list[int] = []
    for cid in all_chat_ids():
        async with connect_chat(cid) as db:
            cur = await db.execute(
                "SELECT 1 FROM chat_stats WHERE chat_id=? AND settings IS NOT NULL",
                (cid,),
            )
            if await cur.fetchone():
                out.append(cid)
    return out


async def list_all_user_ids() -> list[int]:
    async with connect_global() as db:
        cur = await db.execute("SELECT user_id FROM users")
        return [r[0] for r in await cur.fetchall()]


async def find_user_by_username(username: str) -> int | None:
    un = username.lstrip("@").lower()
    async with connect_global() as db:
        cur = await db.execute(
            "SELECT user_id FROM users WHERE lower(username)=?", (un,)
        )
        row = await cur.fetchone()
        return row[0] if row else None


async def add_sanction(
    chat_id: int,
    user_id: int,
    sanction_type: str,
    moderator_id: int,
    reason: str,
    until_at: float | None,
) -> int:
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            UPDATE sanctions SET active=0, lifted_at=?
            WHERE chat_id=? AND user_id=? AND sanction_type=? AND active=1
            """,
            (time.time(), chat_id, user_id, sanction_type),
        )
        cur = await db.execute(
            """
            INSERT INTO sanctions
            (chat_id, user_id, sanction_type, moderator_id, reason, until_at, created_at, active)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1)
            """,
            (
                chat_id,
                user_id,
                sanction_type,
                moderator_id,
                reason,
                until_at,
                time.time(),
            ),
        )
        await db.commit()
        return cur.lastrowid or 0


async def lift_sanctions(chat_id: int, user_id: int, sanction_type: str | None = None) -> int:
    async with connect_chat(chat_id) as db:
        if sanction_type:
            cur = await db.execute(
                """
                UPDATE sanctions SET active=0, lifted_at=?
                WHERE chat_id=? AND user_id=? AND sanction_type=? AND active=1
                """,
                (time.time(), chat_id, user_id, sanction_type),
            )
        else:
            cur = await db.execute(
                """
                UPDATE sanctions SET active=0, lifted_at=?
                WHERE chat_id=? AND user_id=? AND active=1
                """,
                (time.time(), chat_id, user_id),
            )
        await db.commit()
        return cur.rowcount


async def list_sanctions(
    chat_id: int, sanction_type: str, *, active_only: bool = True, limit: int = 500
) -> list[dict]:
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        q = "SELECT * FROM sanctions WHERE chat_id=? AND sanction_type=?"
        params: list = [chat_id, sanction_type]
        if active_only:
            q += " AND active=1"
        q += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        cur = await db.execute(q, params)
        return [dict(r) for r in await cur.fetchall()]


async def list_active_warns(chat_id: int, limit: int = 500) -> list[dict]:
    now = time.time()
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT w.*, w.id as warn_id FROM warns w
            WHERE w.chat_id=? AND w.expires_at > ?
            ORDER BY w.created_at DESC LIMIT ?
            """,
            (chat_id, now, limit),
        )
        return [dict(r) for r in await cur.fetchall()]


async def list_user_active_warns(
    chat_id: int, user_id: int, limit: int = 50
) -> list[dict]:
    now = time.time()
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT w.*, w.id as warn_id FROM warns w
            WHERE w.chat_id=? AND w.user_id=? AND w.expires_at > ?
            ORDER BY w.created_at DESC LIMIT ?
            """,
            (chat_id, user_id, now, limit),
        )
        return [dict(r) for r in await cur.fetchall()]


async def add_member_messages(chat_id: int, user_id: int, count: int) -> None:
    """Прибавить к счётчикам сообщений (перенос статистики с Iris)."""
    count = max(0, int(count))
    if count == 0:
        return
    now = time.time()
    dk = _day_key(now)
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT 1 FROM chat_members WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        if await cur.fetchone():
            await db.execute(
                """
                UPDATE chat_members SET
                    msg_day=msg_day+?,
                    msg_week=msg_week+?,
                    msg_month=msg_month+?,
                    msg_total=msg_total+?
                WHERE chat_id=? AND user_id=?
                """,
                (count, count, count, count, chat_id, user_id),
            )
        else:
            await db.execute(
                """
                INSERT INTO chat_members
                (chat_id, user_id, first_seen, last_active,
                 msg_day, msg_week, msg_month, msg_total)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (chat_id, user_id, now, now, count, count, count, count),
            )
        await db.execute(
            """
            INSERT INTO daily_messages (chat_id, day_key, count)
            VALUES (?, ?, ?)
            ON CONFLICT(chat_id, day_key) DO UPDATE SET count=count+?
            """,
            (chat_id, dk, count, count),
        )
        await db.execute(
            """
            INSERT INTO user_daily_msgs (chat_id, user_id, day_key, count)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(chat_id, user_id, day_key) DO UPDATE SET count=count+?
            """,
            (chat_id, user_id, dk, count, count),
        )
        await db.commit()


async def get_mod_request(req_id: int) -> dict | None:
    from bot.services.chat_approvals import all_chat_ids

    for cid in all_chat_ids():
        async with connect_chat(cid) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM mod_requests WHERE id=? AND chat_id=?",
                (req_id, cid),
            )
            row = await cur.fetchone()
            if row:
                return dict(row)
    return None


async def set_mod_request_status(req_id: int, status: str) -> bool:
    from bot.services.chat_approvals import all_chat_ids

    for cid in all_chat_ids():
        async with connect_chat(cid) as db:
            cur = await db.execute(
                """
                UPDATE mod_requests SET status=?
                WHERE id=? AND chat_id=? AND status='pending'
                """,
                (status, req_id, cid),
            )
            await db.commit()
            if cur.rowcount:
                return True
    return False


async def add_mod_request(
    chat_id: int,
    requester_id: int,
    target_id: int,
    action: str,
    duration_sec: int,
    reason: str,
) -> int:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            """
            INSERT INTO mod_requests
            (chat_id, requester_id, target_id, action, duration_sec, reason, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                chat_id,
                requester_id,
                target_id,
                action,
                duration_sec,
                reason,
                time.time(),
            ),
        )
        await db.commit()
        return cur.lastrowid or 0


async def save_business_account(
    user_id: int, connection_id: str, settings_json: str
) -> None:
    async with connect_global() as db:
        await db.execute(
            """
            INSERT INTO business_accounts (user_id, business_connection_id, settings_json, connected_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                business_connection_id=excluded.business_connection_id,
                settings_json=excluded.settings_json,
                connected_at=excluded.connected_at
            """,
            (user_id, connection_id, settings_json, time.time()),
        )
        await db.commit()


async def remove_business_account(user_id: int) -> None:
    async with connect_global() as db:
        await db.execute("DELETE FROM business_accounts WHERE user_id=?", (user_id,))
        await db.commit()


async def get_business_account(user_id: int) -> dict | None:
    async with connect_global() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM business_accounts WHERE user_id=?", (user_id,)
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def get_business_by_connection(connection_id: str) -> dict | None:
    async with connect_global() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM business_accounts WHERE business_connection_id=?",
            (connection_id,),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def update_business_settings(user_id: int, settings_json: str) -> None:
    async with connect_global() as db:
        await db.execute(
            "UPDATE business_accounts SET settings_json=? WHERE user_id=?",
            (settings_json, user_id),
        )
        await db.commit()


async def get_award_notify_muted(user_id: int) -> bool:
    async with connect_global() as db:
        cur = await db.execute(
            "SELECT mute_award_changes FROM admin_notify_prefs WHERE user_id=?",
            (user_id,),
        )
        row = await cur.fetchone()
        return bool(row and row[0])


async def set_award_notify_muted(user_id: int, muted: bool) -> None:
    async with connect_global() as db:
        await db.execute(
            """
            INSERT INTO admin_notify_prefs (user_id, mute_award_changes)
            VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET mute_award_changes=excluded.mute_award_changes
            """,
            (user_id, 1 if muted else 0),
        )
        await db.commit()


async def get_chat_reminder_ts(chat_id: int) -> float:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT last_dm_reminder FROM chat_reminders WHERE chat_id=?", (chat_id,)
        )
        row = await cur.fetchone()
        return row[0] if row else 0


async def set_chat_reminder_ts(chat_id: int, ts: float) -> None:
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            INSERT INTO chat_reminders (chat_id, last_dm_reminder)
            VALUES (?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET last_dm_reminder=excluded.last_dm_reminder
            """,
            (chat_id, ts),
        )
        await db.commit()


async def deactivate_sanction(sanction_id: int, chat_id: int | None = None) -> None:
    from bot.services.chat_approvals import all_chat_ids

    targets = [chat_id] if chat_id else list(all_chat_ids())
    for cid in targets:
        if cid is None:
            continue
        async with connect_chat(cid) as db:
            cur = await db.execute(
                """
                UPDATE sanctions SET active=0, lifted_at=?
                WHERE id=? AND chat_id=? AND active=1
                """,
                (time.time(), sanction_id, cid),
            )
            await db.commit()
            if cur.rowcount:
                return


async def get_expiring_sanctions(before_ts: float) -> list[dict]:
    """Санкции с until_at <= before_ts и active."""
    from bot.services.chat_approvals import all_chat_ids

    out: list[dict] = []
    for cid in all_chat_ids():
        async with connect_chat(cid) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                """
                SELECT * FROM sanctions
                WHERE chat_id=? AND active=1 AND until_at IS NOT NULL
                  AND until_at > 0 AND until_at <= ?
                """,
                (cid, before_ts),
            )
            out.extend(dict(r) for r in await cur.fetchall())
    return out


async def amnesty_chat(chat_id: int) -> tuple[int, int, int]:
    """Снять все активные санкции (mute/ban записи). Возвращает (mutes, bans, warns)."""
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            """
            SELECT user_id, sanction_type FROM sanctions
            WHERE chat_id=? AND active=1
            """,
            (chat_id,),
        )
        rows = await cur.fetchall()
        await db.execute(
            "UPDATE sanctions SET active=0, lifted_at=? WHERE chat_id=? AND active=1",
            (time.time(), chat_id),
        )
        cur2 = await db.execute(
            "SELECT COUNT(*) FROM warns WHERE chat_id=?", (chat_id,)
        )
        wn = (await cur2.fetchone())[0]
        await db.execute("DELETE FROM warns WHERE chat_id=?", (chat_id,))
        await db.commit()
    m = sum(1 for _, t in rows if t == "mute")
    b = sum(1 for _, t in rows if t == "ban")
    return m, b, wn


async def find_user_by_custom_tag(chat_id: int, tag: str) -> int | None:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            """
            SELECT user_id FROM chat_members
            WHERE chat_id=? AND lower(custom_tag)=lower(?)
            """,
            (chat_id, tag),
        )
        row = await cur.fetchone()
        return row[0] if row else None


async def track_chat_message(
    chat_id: int, message_id: int, user_id: int, *, keep_per_user: int = 500
) -> None:
    now = time.time()
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            INSERT OR IGNORE INTO message_log (chat_id, message_id, user_id, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (chat_id, message_id, user_id, now),
        )
        await db.execute(
            """
            DELETE FROM message_log
            WHERE chat_id=? AND user_id=? AND message_id NOT IN (
                SELECT message_id FROM message_log
                WHERE chat_id=? AND user_id=?
                ORDER BY created_at DESC
                LIMIT ?
            )
            """,
            (chat_id, user_id, chat_id, user_id, keep_per_user),
        )
        await db.commit()


async def get_user_message_ids(
    chat_id: int, user_id: int, limit: int
) -> list[int]:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            """
            SELECT message_id FROM message_log
            WHERE chat_id=? AND user_id=?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (chat_id, user_id, limit),
        )
        return [r[0] for r in await cur.fetchall()]


async def get_chat_recent_message_ids(
    chat_id: int, limit: int
) -> list[int]:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            """
            SELECT message_id FROM message_log
            WHERE chat_id=?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (chat_id, limit),
        )
        return [r[0] for r in await cur.fetchall()]


async def get_sms_delete_cd(chat_id: int, user_id: int) -> float | None:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT last_use FROM sms_delete_cd WHERE chat_id=? AND user_id=?",
            (chat_id, user_id),
        )
        row = await cur.fetchone()
        return row[0] if row else None


async def set_sms_delete_cd(chat_id: int, user_id: int, ts: float) -> None:
    async with connect_chat(chat_id) as db:
        await db.execute(
            "INSERT OR REPLACE INTO sms_delete_cd (chat_id, user_id, last_use) VALUES (?, ?, ?)",
            (chat_id, user_id, ts),
        )
        await db.commit()


async def log_auto_mod(
    chat_id: int,
    user_id: int,
    message_text: str,
    reason: str,
) -> int:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "INSERT INTO auto_mod_log (chat_id, user_id, message_text, reason, created_at) VALUES (?, ?, ?, ?, ?)",
            (chat_id, user_id, message_text, reason, time.time()),
        )
        await db.commit()
        return cur.lastrowid


async def get_auto_mod_log(chat_id: int, log_id: int) -> dict | None:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            "SELECT id, user_id, message_text, reason, created_at FROM auto_mod_log WHERE chat_id=? AND id=?",
            (chat_id, log_id),
        )
        row = await cur.fetchone()
        if not row:
            return None
        return {
            "id": row[0],
            "user_id": row[1],
            "message_text": row[2],
            "reason": row[3],
            "created_at": row[4],
        }


async def business_dm_stats_inc(
    owner_id: int,
    peer_id: int,
    day_key: str,
    *,
    inbound_msgs: int = 0,
    inbound_words: int = 0,
    outbound_words: int = 0,
) -> None:
    async with connect_global() as db:
        await db.execute(
            """
            INSERT INTO business_dm_stats
                (owner_id, peer_id, day_key, inbound_msgs, inbound_words, outbound_words)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(owner_id, peer_id, day_key) DO UPDATE SET
                inbound_msgs = inbound_msgs + excluded.inbound_msgs,
                inbound_words = inbound_words + excluded.inbound_words,
                outbound_words = outbound_words + excluded.outbound_words
            """,
            (
                owner_id,
                peer_id,
                day_key,
                inbound_msgs,
                inbound_words,
                outbound_words,
            ),
        )
        await db.commit()


async def business_dm_stats_week(owner_id: int, peer_id: int) -> dict:
    from datetime import datetime, timedelta

    from bot.utils.timezone import day_key_msk

    base = datetime.strptime(day_key_msk(), "%Y-%m-%d")
    keys = [(base - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(7)]
    placeholders = ",".join("?" * len(keys))
    async with connect_global() as db:
        cur = await db.execute(
            f"""
            SELECT
                COALESCE(SUM(inbound_msgs), 0),
                COALESCE(SUM(inbound_words), 0),
                COALESCE(SUM(outbound_words), 0)
            FROM business_dm_stats
            WHERE owner_id=? AND peer_id=? AND day_key IN ({placeholders})
            """,
            [owner_id, peer_id, *keys],
        )
        row = await cur.fetchone()
    if not row:
        return {"inbound_msgs": 0, "inbound_words": 0, "outbound_words": 0}
    return {
        "inbound_msgs": int(row[0]),
        "inbound_words": int(row[1]),
        "outbound_words": int(row[2]),
    }


async def work_log_game_message(chat_id: int, message_id: int) -> None:
    now = time.time()
    async with connect_chat(chat_id) as db:
        await db.execute(
            """
            INSERT OR IGNORE INTO work_game_messages (chat_id, message_id, created_at)
            VALUES (?, ?, ?)
            """,
            (chat_id, message_id, now),
        )
        await db.commit()


async def work_get_stale_game_messages(chat_id: int, cutoff: float) -> list[int]:
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            """
            SELECT message_id FROM work_game_messages
            WHERE chat_id=? AND created_at < ?
            """,
            (chat_id, cutoff),
        )
        return [r[0] for r in await cur.fetchall()]


async def work_delete_game_message_logs(chat_id: int, message_ids: list[int]) -> None:
    if not message_ids:
        return
    async with connect_chat(chat_id) as db:
        placeholders = ",".join("?" * len(message_ids))
        await db.execute(
            f"""
            DELETE FROM work_game_messages
            WHERE chat_id=? AND message_id IN ({placeholders})
            """,
            [chat_id, *message_ids],
        )
        await db.commit()


async def business_gift_add(
    *,
    owner_id: int,
    gift_id: str,
    gift_type: str = "regular",
    gift_name: str | None = None,
    from_user_id: int | None = None,
    from_user_name: str | None = None,
    price_gram: float = 0.0,
    price_stars: int = 0,
    owned_gift_id: str | None = None,
) -> None:
    now = time.time()
    async with connect_global() as db:
        await db.execute(
            """
            INSERT INTO business_gift_history (
                owner_id, gift_id, gift_type, gift_name,
                from_user_id, from_user_name, received_at,
                price_gram_at_receive, current_price_gram,
                price_stars, owned_gift_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                owner_id,
                gift_id,
                gift_type,
                gift_name,
                from_user_id,
                from_user_name,
                now,
                price_gram,
                price_gram,
                price_stars,
                owned_gift_id,
            ),
        )
        await db.commit()


async def business_gift_history(owner_id: int, limit: int = 10) -> list[dict]:
    async with connect_global() as db:
        cur = await db.execute(
            """
            SELECT gift_name, from_user_name, price_gram_at_receive,
                   current_price_gram, price_stars, transfer_to_name, received_at
            FROM business_gift_history
            WHERE owner_id=?
            ORDER BY received_at DESC
            LIMIT ?
            """,
            (owner_id, limit),
        )
        cols = [
            "gift_name",
            "from_user_name",
            "price_gram_at_receive",
            "current_price_gram",
            "price_stars",
            "transfer_to_name",
            "received_at",
        ]
        return [dict(zip(cols, row)) for row in await cur.fetchall()]


async def business_gift_update_prices(owner_id: int, prices: dict[str, float]) -> None:
    if not prices:
        return
    async with connect_global() as db:
        for gid, price in prices.items():
            await db.execute(
                """
                UPDATE business_gift_history
                SET current_price_gram=?
                WHERE owner_id=? AND (gift_id=? OR owned_gift_id=?)
                """,
                (price, owner_id, gid, gid),
            )
        await db.commit()


async def add_debt(
    chat_id: int, lender_id: int, borrower_id: int, amount: int, days: int
) -> int:
    now = time.time()
    due_at = now + days * 86400
    async with connect_chat(chat_id) as db:
        cur = await db.execute(
            """
            INSERT INTO work_debts
            (chat_id, lender_id, borrower_id, amount, days, created_at, due_at, repaid)
            VALUES (?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (chat_id, lender_id, borrower_id, amount, days, now, due_at),
        )
        await db.commit()
        return cur.lastrowid or 0


async def get_active_debt(chat_id: int, debt_id: int) -> dict | None:
    async with connect_chat(chat_id) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM work_debts WHERE id=? AND repaid=0", (debt_id,)
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def get_expired_debts(before_ts: float, chat_id: int | None = None) -> list[dict]:
    from bot.services.chat_approvals import all_chat_ids

    result = []
    chats = [chat_id] if chat_id else list(all_chat_ids())
    for cid in chats:
        if cid is None:
            continue
        async with connect_chat(cid) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM work_debts WHERE repaid=0 AND due_at <= ?",
                (before_ts,),
            )
            result.extend([dict(r) for r in await cur.fetchall()])
    return result


async def mark_debt_repaid(chat_id: int, debt_id: int) -> None:
    async with connect_chat(chat_id) as db:
        await db.execute(
            "UPDATE work_debts SET repaid=1 WHERE id=?", (debt_id,)
        )
        await db.commit()
