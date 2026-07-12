"""Таблицы и CRUD для /admin: каналы, посты, розыгрыши, рассылки."""

import json
import time
from pathlib import Path
from typing import Any

import aiosqlite

from bot.db_paths import ADMIN_DB_PATH
from bot.db_connect import connect_admin

DB_PATH = ADMIN_DB_PATH


async def init_admin_tables() -> None:
    async with connect_admin() as db:
        await db.executescript(
            """
            CREATE TABLE IF NOT EXISTS admin_users (
                user_id INTEGER PRIMARY KEY,
                timezone TEXT DEFAULT 'UTC+3',
                active_channel_id INTEGER,
                channels_json TEXT DEFAULT '[]'
            );

            CREATE TABLE IF NOT EXISTS managed_channels (
                channel_id INTEGER PRIMARY KEY,
                title TEXT,
                username TEXT,
                owner_id INTEGER,
                subscriber_count INTEGER DEFAULT 0,
                settings_json TEXT DEFAULT '{}',
                created_at REAL
            );

            CREATE TABLE IF NOT EXISTS cms_posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_id INTEGER,
                owner_id INTEGER,
                text TEXT,
                entities_json TEXT DEFAULT '[]',
                media_type TEXT,
                media_file_id TEXT,
                buttons_json TEXT DEFAULT '[]',
                scheduled_at REAL,
                published_at REAL,
                message_id INTEGER,
                source_chat_id INTEGER,
                source_message_id INTEGER,
                status TEXT DEFAULT 'draft'
            );

            CREATE TABLE IF NOT EXISTS cms_giveaways (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_id INTEGER,
                owner_id INTEGER,
                text TEXT,
                entities_json TEXT DEFAULT '[]',
                media_type TEXT,
                media_file_id TEXT,
                prize_type TEXT,
                prize_value TEXT,
                winner_count INTEGER DEFAULT 1,
                ends_at REAL,
                message_id INTEGER,
                source_chat_id INTEGER,
                source_message_id INTEGER,
                status TEXT DEFAULT 'draft'
            );

            CREATE TABLE IF NOT EXISTS giveaway_participants (
                giveaway_id INTEGER,
                user_id INTEGER,
                username TEXT,
                first_name TEXT,
                joined_at REAL,
                is_valid INTEGER DEFAULT 1,
                PRIMARY KEY (giveaway_id, user_id)
            );

            CREATE TABLE IF NOT EXISTS bot_responses (
                token TEXT PRIMARY KEY,
                text TEXT,
                entities_json TEXT DEFAULT '[]',
                creator_id INTEGER,
                created_at REAL
            );

            CREATE TABLE IF NOT EXISTS user_invite_links (
                user_id INTEGER PRIMARY KEY,
                invite_link TEXT,
                link_name TEXT,
                created_at REAL
            );

            CREATE TABLE IF NOT EXISTS bot_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        await db.commit()
    await _migrate_admin_columns()


async def _migrate_admin_columns() -> None:
    alters = [
        "ALTER TABLE managed_channels ADD COLUMN settings_json TEXT DEFAULT '{}'",
        "ALTER TABLE cms_posts ADD COLUMN source_chat_id INTEGER",
        "ALTER TABLE cms_posts ADD COLUMN source_message_id INTEGER",
        "ALTER TABLE cms_giveaways ADD COLUMN source_chat_id INTEGER",
        "ALTER TABLE cms_giveaways ADD COLUMN source_message_id INTEGER",
        "ALTER TABLE cms_giveaways ADD COLUMN require_subscription INTEGER DEFAULT 0",
        "ALTER TABLE cms_giveaways ADD COLUMN require_premium INTEGER DEFAULT 0",
        "ALTER TABLE cms_giveaways ADD COLUMN sub_channel_ids TEXT DEFAULT '[]'",
        "ALTER TABLE cms_giveaways ADD COLUMN prizes_json TEXT DEFAULT '[]'",
        "ALTER TABLE users ADD COLUMN created_at REAL",
    ]
    async with connect_admin() as db:
        for sql in alters:
            try:
                await db.execute(sql)
            except Exception:
                pass
        await db.executescript(
            """
            CREATE TABLE IF NOT EXISTS button_clicks (
                token TEXT,
                user_id INTEGER,
                clicked_at REAL,
                PRIMARY KEY (token, user_id)
            );
            CREATE TABLE IF NOT EXISTS pending_join_requests (
                channel_id INTEGER,
                user_id INTEGER,
                created_at REAL,
                PRIMARY KEY (channel_id, user_id)
            );
            CREATE TABLE IF NOT EXISTS channel_join_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_id INTEGER,
                user_id INTEGER,
                event_type TEXT,
                created_at REAL
            );
            CREATE TABLE IF NOT EXISTS channel_daily_stats (
                channel_id INTEGER,
                day_key TEXT,
                subscriber_count INTEGER DEFAULT 0,
                join_requests INTEGER DEFAULT 0,
                joins INTEGER DEFAULT 0,
                leaves INTEGER DEFAULT 0,
                PRIMARY KEY (channel_id, day_key)
            );
            CREATE TABLE IF NOT EXISTS giveaway_winners (
                giveaway_id INTEGER,
                user_id INTEGER,
                prize_text TEXT,
                claimed INTEGER DEFAULT 0,
                PRIMARY KEY (giveaway_id, user_id)
            );
            """
        )
        await db.commit()


# ── admin user / channels ──────────────────────────────────────────────

DEFAULT_IRIS_TRANSFER_TEXT = (
    "Чтобы перенести статистику с Iris в нового бота, напишите в ЛС "
    "@FreskoWin — просто скажите «перенеси меня», и всё."
)

IRIS_SETTING_ENABLED = "iris_transfer_enabled"
IRIS_SETTING_TEXT = "iris_transfer_text"


async def get_bot_setting(key: str, default: str | None = None) -> str | None:
    async with connect_admin() as db:
        cur = await db.execute(
            "SELECT value FROM bot_settings WHERE key=?", (key,)
        )
        row = await cur.fetchone()
        return row[0] if row else default


async def set_bot_setting(key: str, value: str) -> None:
    async with connect_admin() as db:
        await db.execute(
            """
            INSERT INTO bot_settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value
            """,
            (key, value),
        )
        await db.commit()


async def get_iris_transfer_settings() -> tuple[bool, str]:
    en = await get_bot_setting(IRIS_SETTING_ENABLED, "1")
    text = await get_bot_setting(IRIS_SETTING_TEXT, DEFAULT_IRIS_TRANSFER_TEXT)
    return (en != "0", text or DEFAULT_IRIS_TRANSFER_TEXT)


async def set_iris_transfer_enabled(enabled: bool) -> None:
    await set_bot_setting(IRIS_SETTING_ENABLED, "1" if enabled else "0")


async def set_iris_transfer_text(text: str) -> None:
    await set_bot_setting(IRIS_SETTING_TEXT, text)


async def ensure_admin_user(user_id: int) -> None:
    async with connect_admin() as db:
        await db.execute(
            "INSERT OR IGNORE INTO admin_users (user_id) VALUES (?)",
            (user_id,),
        )
        await db.commit()
    if await get_bot_setting(IRIS_SETTING_TEXT) is None:
        await set_bot_setting(IRIS_SETTING_TEXT, DEFAULT_IRIS_TRANSFER_TEXT)
    if await get_bot_setting(IRIS_SETTING_ENABLED) is None:
        await set_bot_setting(IRIS_SETTING_ENABLED, "1")


async def get_admin_user(user_id: int) -> dict:
    async with connect_admin() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM admin_users WHERE user_id=?", (user_id,)
        )
        row = await cur.fetchone()
        return dict(row) if row else {}


async def set_active_channel(user_id: int, channel_id: int) -> None:
    async with connect_admin() as db:
        await db.execute(
            """
            INSERT INTO admin_users (user_id, active_channel_id)
            VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET active_channel_id=excluded.active_channel_id
            """,
            (user_id, channel_id),
        )
        await db.commit()


async def add_user_channel(user_id: int, channel_id: int) -> None:
    au = await get_admin_user(user_id)
    chs = json.loads(au.get("channels_json") or "[]")
    if channel_id not in chs:
        chs.append(channel_id)
    async with connect_admin() as db:
        await db.execute(
            """
            INSERT INTO admin_users (user_id, channels_json)
            VALUES (?, ?)
            ON CONFLICT(user_id) DO UPDATE SET channels_json=excluded.channels_json
            """,
            (user_id, json.dumps(chs)),
        )
        await db.commit()


async def list_user_channels(user_id: int) -> list[dict]:
    au = await get_admin_user(user_id)
    ids = json.loads(au.get("channels_json") or "[]")
    out = []
    for cid in ids:
        ch = await get_channel(cid)
        if ch:
            out.append(ch)
    return out


async def save_channel(
    channel_id: int,
    title: str,
    username: str | None,
    owner_id: int,
    subscriber_count: int,
) -> None:
    async with connect_admin() as db:
        await db.execute(
            """
            INSERT INTO managed_channels
            (channel_id, title, username, owner_id, subscriber_count, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(channel_id) DO UPDATE SET
                title=excluded.title,
                username=excluded.username,
                subscriber_count=excluded.subscriber_count
            """,
            (channel_id, title, username, owner_id, subscriber_count, time.time()),
        )
        await db.commit()
    await add_user_channel(owner_id, channel_id)


async def is_managed_channel(channel_id: int) -> bool:
    ch = await get_channel(channel_id)
    return ch is not None


async def get_channel(channel_id: int) -> dict | None:
    async with connect_admin() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM managed_channels WHERE channel_id=?", (channel_id,)
        )
        row = await cur.fetchone()
        if not row:
            return None
        d = dict(row)
        d["settings"] = json.loads(d.get("settings_json") or "{}")
        return d


async def get_channel_settings(channel_id: int) -> dict:
    ch = await get_channel(channel_id)
    if not ch:
        return {}
    return ch.get("settings") or {}


async def update_channel_settings(channel_id: int, **settings) -> dict:
    current = await get_channel_settings(channel_id)
    current.update(settings)
    async with connect_admin() as db:
        await db.execute(
            "UPDATE managed_channels SET settings_json=? WHERE channel_id=?",
            (json.dumps(current, ensure_ascii=False), channel_id),
        )
        await db.commit()
    return current


# ── posts ──────────────────────────────────────────────────────────────

async def create_post(data: dict) -> int:
    async with connect_admin() as db:
        cur = await db.execute(
            """
            INSERT INTO cms_posts
            (channel_id, owner_id, text, entities_json, media_type, media_file_id,
             buttons_json, scheduled_at, status, source_chat_id, source_message_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["channel_id"],
                data["owner_id"],
                data.get("text", ""),
                json.dumps(data.get("entities", []), ensure_ascii=False),
                data.get("media_type"),
                data.get("media_file_id"),
                json.dumps(data.get("buttons", []), ensure_ascii=False),
                data.get("scheduled_at"),
                data.get("status", "draft"),
                data.get("source_chat_id"),
                data.get("source_message_id"),
            ),
        )
        await db.commit()
        return cur.lastrowid or 0


async def get_post(post_id: int) -> dict | None:
    async with connect_admin() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM cms_posts WHERE id=?", (post_id,))
        row = await cur.fetchone()
        if not row:
            return None
        d = dict(row)
        d["entities"] = json.loads(d.get("entities_json") or "[]")
        d["buttons"] = json.loads(d.get("buttons_json") or "[]")
        return d


async def update_post(post_id: int, **fields) -> None:
    allowed = {
        "text",
        "entities_json",
        "media_type",
        "media_file_id",
        "buttons_json",
        "scheduled_at",
        "published_at",
        "message_id",
        "status",
        "source_chat_id",
        "source_message_id",
    }
    sets = []
    vals = []
    for k, v in fields.items():
        if k in allowed:
            sets.append(f"{k}=?")
            vals.append(v)
    if not sets:
        return
    vals.append(post_id)
    async with connect_admin() as db:
        await db.execute(
            f"UPDATE cms_posts SET {', '.join(sets)} WHERE id=?", vals
        )
        await db.commit()


async def list_scheduled_posts(channel_id: int | None = None) -> list[dict]:
    async with connect_admin() as db:
        db.row_factory = aiosqlite.Row
        if channel_id:
            cur = await db.execute(
                """
                SELECT * FROM cms_posts
                WHERE channel_id=? AND status='scheduled'
                ORDER BY scheduled_at
                """,
                (channel_id,),
            )
        else:
            cur = await db.execute(
                "SELECT * FROM cms_posts WHERE status='scheduled' ORDER BY scheduled_at"
            )
        return [dict(r) for r in await cur.fetchall()]


# ── giveaways ──────────────────────────────────────────────────────────

async def create_giveaway(data: dict) -> int:
    async with connect_admin() as db:
        cur = await db.execute(
            """
            INSERT INTO cms_giveaways
            (channel_id, owner_id, text, entities_json, media_type, media_file_id,
             prize_type, prize_value, winner_count, ends_at, status,
             source_chat_id, source_message_id,
             require_subscription, require_premium, sub_channel_ids, prizes_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["channel_id"],
                data["owner_id"],
                data.get("text", ""),
                json.dumps(data.get("entities", []), ensure_ascii=False),
                data.get("media_type"),
                data.get("media_file_id"),
                data.get("prize_type"),
                data.get("prize_value"),
                data.get("winner_count", 1),
                data.get("ends_at"),
                data.get("status", "draft"),
                data.get("source_chat_id"),
                data.get("source_message_id"),
                int(data.get("require_subscription", 0)),
                int(data.get("require_premium", 0)),
                json.dumps(data.get("sub_channel_ids", []), ensure_ascii=False),
                json.dumps(data.get("prizes", []), ensure_ascii=False),
            ),
        )
        await db.commit()
        return cur.lastrowid or 0


async def get_giveaway(gid: int) -> dict | None:
    async with connect_admin() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM cms_giveaways WHERE id=?", (gid,))
        row = await cur.fetchone()
        if not row:
            return None
        d = dict(row)
        d["entities"] = json.loads(d.get("entities_json") or "[]")
        d["sub_channel_ids"] = json.loads(d.get("sub_channel_ids") or "[]")
        d["prizes"] = json.loads(d.get("prizes_json") or "[]")
        return d


async def add_giveaway_participant(
    giveaway_id: int, user_id: int, username: str | None, first_name: str | None
) -> bool:
    async with connect_admin() as db:
        try:
            await db.execute(
                """
                INSERT INTO giveaway_participants
                (giveaway_id, user_id, username, first_name, joined_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (giveaway_id, user_id, username, first_name, time.time()),
            )
            await db.commit()
            return True
        except Exception:
            return False


async def count_participants(giveaway_id: int) -> int:
    async with connect_admin() as db:
        cur = await db.execute(
            "SELECT COUNT(*) FROM giveaway_participants WHERE giveaway_id=?",
            (giveaway_id,),
        )
        return (await cur.fetchone())[0]


async def list_participants(giveaway_id: int) -> list[dict]:
    async with connect_admin() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM giveaway_participants WHERE giveaway_id=? AND is_valid=1",
            (giveaway_id,),
        )
        return [dict(r) for r in await cur.fetchall()]


# ── invite links / bot responses / stats ───────────────────────────────

async def save_user_invite_link(user_id: int, link: str, name: str) -> None:
    async with connect_admin() as db:
        await db.execute(
            """
            INSERT INTO user_invite_links (user_id, invite_link, link_name, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                invite_link=excluded.invite_link,
                link_name=excluded.link_name,
                created_at=excluded.created_at
            """,
            (user_id, link, name, time.time()),
        )
        await db.commit()


async def get_user_invite_link(user_id: int) -> str | None:
    async with connect_admin() as db:
        cur = await db.execute(
            "SELECT invite_link FROM user_invite_links WHERE user_id=?", (user_id,)
        )
        row = await cur.fetchone()
        return row[0] if row else None


async def save_bot_response(token: str, text: str, entities: list, creator_id: int) -> None:
    async with connect_admin() as db:
        await db.execute(
            """
            INSERT OR REPLACE INTO bot_responses
            (token, text, entities_json, creator_id, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (token, text, json.dumps(entities, ensure_ascii=False), creator_id, time.time()),
        )
        await db.commit()


async def get_bot_response(token: str) -> dict | None:
    async with connect_admin() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM bot_responses WHERE token=?", (token,)
        )
        row = await cur.fetchone()
        if not row:
            return None
        d = dict(row)
        d["entities"] = json.loads(d.get("entities_json") or "[]")
        return d


async def update_giveaway(gid: int, **fields) -> None:
    allowed = {
        "status",
        "message_id",
        "text",
        "entities_json",
        "media_type",
        "media_file_id",
        "prize_type",
        "prize_value",
        "winner_count",
        "ends_at",
        "require_subscription",
        "require_premium",
        "sub_channel_ids",
        "prizes_json",
        "source_chat_id",
        "source_message_id",
    }
    sets, vals = [], []
    for k, v in fields.items():
        if k in allowed:
            sets.append(f"{k}=?")
            vals.append(v)
    if not sets:
        return
    vals.append(gid)
    async with connect_admin() as db:
        await db.execute(
            f"UPDATE cms_giveaways SET {', '.join(sets)} WHERE id=?", vals
        )
        await db.commit()


async def channel_cms_stats(channel_id: int) -> dict[str, int]:
    async with connect_admin() as db:
        async def cnt(sql, params=()):
            cur = await db.execute(sql, params)
            return (await cur.fetchone())[0]

        return {
            "posts_scheduled": await cnt(
                "SELECT COUNT(*) FROM cms_posts WHERE channel_id=? AND status='scheduled'",
                (channel_id,),
            ),
            "posts_published": await cnt(
                "SELECT COUNT(*) FROM cms_posts WHERE channel_id=? AND status='published'",
                (channel_id,),
            ),
            "giveaways_active": await cnt(
                "SELECT COUNT(*) FROM cms_giveaways WHERE channel_id=? AND status='active'",
                (channel_id,),
            ),
            "giveaways_total": await cnt(
                "SELECT COUNT(*) FROM cms_giveaways WHERE channel_id=?",
                (channel_id,),
            ),
        }


async def global_bot_stats() -> dict[str, Any]:
    from bot.config import config
    from bot.db_connect import connect_chat, connect_global
    async def cnt_global(sql, params=()):
        async with connect_global() as db:
            cur = await db.execute(sql, params)
            return (await cur.fetchone())[0]

    async def cnt_admin(sql, params=()):
        async with connect_admin() as db:
            cur = await db.execute(sql, params)
            return (await cur.fetchone())[0]

    async def sum_chats(sql, params=()):
        total = 0
        for cid in config.allowed_chat_ids:
            async with connect_chat(cid) as db:
                cur = await db.execute(sql, params)
                row = await cur.fetchone()
                total += row[0] if row else 0
        return total

    async def safe_cnt(sql, params=(), default=0):
        try:
            return await cnt_global(sql, params)
        except Exception:
            return default

    day_ago = time.time() - 86400
    week_ago = time.time() - 7 * 86400
    from bot.services.chat_approvals import all_approved

    business_cnt = await cnt_global(
        "SELECT COUNT(*) FROM business_accounts WHERE business_connection_id IS NOT NULL AND business_connection_id != ''"
    )
    active_users = await safe_cnt(
        "SELECT COUNT(*) FROM user_profiles WHERE is_blocked=0",
        default=await cnt_global("SELECT COUNT(*) FROM users"),
    )
    weekly_active = await safe_cnt(
        "SELECT COUNT(*) FROM user_profiles WHERE last_seen >= ?",
        (week_ago,),
    )
    premium_count = await safe_cnt("SELECT COUNT(*) FROM users WHERE is_premium=1")

    async def sum_approved(sql, params=()):
        from bot.services.chat_approvals import all_approved
        from bot.db_connect import connect_chat

        total = 0
        for cid in all_approved():
            try:
                async with connect_chat(cid) as db:
                    cur = await db.execute(sql, params)
                    row = await cur.fetchone()
                    if row and row[0] is not None:
                        total += row[0]
            except Exception:
                pass
        return total

    stats = {
        "users": await cnt_global("SELECT COUNT(*) FROM users"),
        "active_users": active_users or await cnt_global("SELECT COUNT(*) FROM users"),
        "weekly_active": weekly_active,
        "premium_count": premium_count,
        "subscribed": await cnt_global(
            "SELECT COUNT(*) FROM users WHERE subscribed=1"
        ),
        "users_new_24h": await cnt_global(
            "SELECT COUNT(*) FROM users WHERE created_at >= ?",
            (day_ago,),
        ),
        "tickets_open": await cnt_global(
            "SELECT COUNT(*) FROM tickets WHERE status='open'"
        ),
        "tickets_closed": await cnt_global(
            "SELECT COUNT(*) FROM tickets WHERE status='closed'"
        ),
        "tickets_total": await cnt_global("SELECT COUNT(*) FROM tickets"),
        "channels": await cnt_admin("SELECT COUNT(*) FROM managed_channels"),
        "posts_draft": await cnt_admin(
            "SELECT COUNT(*) FROM cms_posts WHERE status='draft'"
        ),
        "posts_scheduled": await cnt_admin(
            "SELECT COUNT(*) FROM cms_posts WHERE status='scheduled'"
        ),
        "posts_published": await cnt_admin(
            "SELECT COUNT(*) FROM cms_posts WHERE status='published'"
        ),
        "giveaways_active": await cnt_admin(
            "SELECT COUNT(*) FROM cms_giveaways WHERE status='active'"
        ),
        "giveaways_finished": await cnt_admin(
            "SELECT COUNT(*) FROM cms_giveaways WHERE status='finished'"
        ),
        "giveaway_participants": await cnt_admin(
            "SELECT COUNT(*) FROM giveaway_participants"
        ),
        "chat_members": await sum_chats("SELECT COUNT(*) FROM chat_members"),
        "warns": await sum_chats("SELECT COUNT(*) FROM warns"),
        "reports_open": await sum_chats(
            "SELECT COUNT(*) FROM reports WHERE status='open'"
        ),
        "msgs_24h": await sum_chats(
            "SELECT COALESCE(SUM(count),0) FROM daily_messages WHERE day_key >= date('now','-1 day')"
        ),
        "business_accounts": business_cnt,
        "approved_chats": len(list(all_approved())),
        "admin_chats": len(list(all_approved())),
        "games_work_players": await sum_approved(
            "SELECT COUNT(*) FROM work_players"
        ),
        "games_lin_players": await sum_approved(
            "SELECT COUNT(*) FROM lin_players"
        ),
        "games_casino_won": await sum_approved(
            "SELECT COALESCE(SUM(casino_total_won),0) FROM work_players"
        ),
        "games_casino_lost": await sum_approved(
            "SELECT COALESCE(SUM(casino_total_lost),0) FROM work_players"
        ),
        "games_treasury_total": await sum_approved(
            "SELECT COALESCE(SUM(treasury),0) FROM work_chat_meta"
        ),
    }
    return stats


async def per_chat_games_stats(limit: int = 15) -> list[dict]:
    from bot.db_connect import connect_chat
    from bot.services.chat_approvals import all_approved

    rows: list[dict] = []
    for cid in all_approved():
        try:
            async with connect_chat(cid) as db:
                cur = await db.execute("SELECT COUNT(*) FROM work_players")
                players = int((await cur.fetchone())[0])
                cur = await db.execute(
                    "SELECT COALESCE(SUM(treasury),0) FROM work_chat_meta"
                )
                treasury = int((await cur.fetchone())[0] or 0)
                cur = await db.execute(
                    "SELECT COALESCE(SUM(casino_total_won),0), COALESCE(SUM(casino_total_lost),0) FROM work_players"
                )
                wrow = await cur.fetchone()
                won = int(wrow[0] or 0)
                lost = int(wrow[1] or 0)
                cur = await db.execute("SELECT COUNT(*) FROM lin_players")
                lin = int((await cur.fetchone())[0])
            rows.append(
                {
                    "chat_id": cid,
                    "players": players,
                    "lin": lin,
                    "treasury": treasury,
                    "won": won,
                    "lost": lost,
                }
            )
        except Exception:
            continue
    rows.sort(key=lambda x: x["players"], reverse=True)
    return rows[:limit]


def _day_key(ts: float | None = None) -> str:
    from bot.utils.timezone import day_key_msk

    return day_key_msk(ts)


async def record_button_click(token: str, user_id: int) -> bool:
    async with connect_admin() as db:
        try:
            await db.execute(
                "INSERT INTO button_clicks (token, user_id, clicked_at) VALUES (?, ?, ?)",
                (token, user_id, time.time()),
            )
            await db.commit()
            return True
        except Exception:
            return False


async def get_button_count(token: str) -> int:
    async with connect_admin() as db:
        cur = await db.execute(
            "SELECT COUNT(*) FROM button_clicks WHERE token=?", (token,)
        )
        return (await cur.fetchone())[0]


async def add_pending_join(channel_id: int, user_id: int) -> None:
    async with connect_admin() as db:
        await db.execute(
            """
            INSERT OR REPLACE INTO pending_join_requests
            (channel_id, user_id, created_at) VALUES (?, ?, ?)
            """,
            (channel_id, user_id, time.time()),
        )
        await db.commit()


async def get_pending_join(channel_id: int, user_id: int) -> bool:
    async with connect_admin() as db:
        cur = await db.execute(
            "SELECT 1 FROM pending_join_requests WHERE channel_id=? AND user_id=?",
            (channel_id, user_id),
        )
        return (await cur.fetchone()) is not None


async def remove_pending_join(channel_id: int, user_id: int) -> None:
    async with connect_admin() as db:
        await db.execute(
            "DELETE FROM pending_join_requests WHERE channel_id=? AND user_id=?",
            (channel_id, user_id),
        )
        await db.commit()


async def record_join_event(channel_id: int, user_id: int, event_type: str) -> None:
    dk = _day_key()
    async with connect_admin() as db:
        await db.execute(
            """
            INSERT INTO channel_join_events (channel_id, user_id, event_type, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (channel_id, user_id, event_type, time.time()),
        )
        col = "join_requests" if event_type == "request" else "joins"
        if event_type == "leave":
            col = "leaves"
        await db.execute(
            f"""
            INSERT INTO channel_daily_stats (channel_id, day_key, {col})
            VALUES (?, ?, 1)
            ON CONFLICT(channel_id, day_key) DO UPDATE SET {col}={col}+1
            """,
            (channel_id, dk),
        )
        await db.commit()


async def snapshot_subscribers(channel_id: int, count: int) -> None:
    dk = _day_key()
    async with connect_admin() as db:
        await db.execute(
            """
            INSERT INTO channel_daily_stats (channel_id, day_key, subscriber_count)
            VALUES (?, ?, ?)
            ON CONFLICT(channel_id, day_key) DO UPDATE SET subscriber_count=excluded.subscriber_count
            """,
            (channel_id, dk, count),
        )
        await db.commit()


async def channel_detailed_stats(channel_id: int) -> dict[str, int]:
    dk = _day_key()
    month_start = dk[:7] + "-01"
    async with connect_admin() as db:
        async def one(sql, params=()):
            cur = await db.execute(sql, params)
            row = await cur.fetchone()
            return row[0] if row else 0

        leaves_events_today = await one(
            """
            SELECT COUNT(*) FROM channel_join_events
            WHERE channel_id=? AND event_type='leave'
              AND created_at >= ?
            """,
            (channel_id, time.time() - 86400),
        )
        leaves_events_month = await one(
            """
            SELECT COUNT(*) FROM channel_join_events
            WHERE channel_id=? AND event_type='leave'
              AND created_at >= ?
            """,
            (channel_id, time.time() - 30 * 86400),
        )
        leaves_db_today = await one(
            """
            SELECT COALESCE(leaves,0) FROM channel_daily_stats
            WHERE channel_id=? AND day_key=?
            """,
            (channel_id, dk),
        )
        leaves_today = max(leaves_events_today, leaves_db_today)

        cur = await db.execute(
            """
            SELECT subscriber_count, day_key FROM channel_daily_stats
            WHERE channel_id=? AND subscriber_count > 0
            ORDER BY day_key DESC
            LIMIT 2
            """,
            (channel_id,),
        )
        rows = await cur.fetchall()
        net_unsubs = 0
        if len(rows) >= 2:
            net_unsubs = max(0, rows[1][0] - rows[0][0])

        return {
            "requests_today": await one(
                """
                SELECT COALESCE(join_requests,0) FROM channel_daily_stats
                WHERE channel_id=? AND day_key=?
                """,
                (channel_id, dk),
            ),
            "requests_month": await one(
                """
                SELECT COALESCE(SUM(join_requests),0) FROM channel_daily_stats
                WHERE channel_id=? AND day_key >= ?
                """,
                (channel_id, month_start),
            ),
            "joins_today": await one(
                """
                SELECT COALESCE(joins,0) FROM channel_daily_stats
                WHERE channel_id=? AND day_key=?
                """,
                (channel_id, dk),
            ),
            "leaves_today": leaves_today,
            "leaves_month": max(
                leaves_events_month,
                await one(
                    """
                    SELECT COALESCE(SUM(leaves),0) FROM channel_daily_stats
                    WHERE channel_id=? AND day_key >= ?
                    """,
                    (channel_id, month_start),
                ),
            ),
            "net_unsubs_snapshot": net_unsubs,
        }


async def save_giveaway_winners(
    giveaway_id: int, winners: list[tuple[int, str]]
) -> None:
    async with connect_admin() as db:
        for uid, prize in winners:
            await db.execute(
                """
                INSERT OR REPLACE INTO giveaway_winners
                (giveaway_id, user_id, prize_text, claimed)
                VALUES (?, ?, ?, 0)
                """,
                (giveaway_id, uid, prize),
            )
        await db.commit()


async def get_giveaway_winner(giveaway_id: int, user_id: int) -> dict | None:
    async with connect_admin() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM giveaway_winners WHERE giveaway_id=? AND user_id=?",
            (giveaway_id, user_id),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def mark_winner_claimed(giveaway_id: int, user_id: int) -> None:
    async with connect_admin() as db:
        await db.execute(
            "UPDATE giveaway_winners SET claimed=1 WHERE giveaway_id=? AND user_id=?",
            (giveaway_id, user_id),
        )
        await db.commit()


async def list_giveaway_winners(giveaway_id: int) -> list[dict]:
    async with connect_admin() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM giveaway_winners WHERE giveaway_id=?",
            (giveaway_id,),
        )
        return [dict(r) for r in await cur.fetchall()]
