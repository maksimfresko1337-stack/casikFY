import re
from pathlib import Path

GLOBAL_FUNCS = {
    "ensure_user",
    "set_subscribed",
    "is_subscribed_db",
    "next_ticket_number",
    "create_ticket",
    "get_open_ticket",
    "get_ticket_by_thread",
    "get_ticket_by_id",
    "append_ticket_message",
    "close_ticket",
    "get_stale_open_tickets",
    "get_tickets_for_reminder",
    "mark_ticket_reminded",
    "reset_ticket_reminded",
    "get_closed_tickets_for_cleanup",
    "delete_ticket_record",
    "mark_ticket_pinned",
    "get_stale_unpinned_tickets",
    "save_business_account",
    "remove_business_account",
    "get_business_account",
    "get_business_by_connection",
    "update_business_settings",
    "get_award_notify_muted",
    "set_award_notify_muted",
    "lin_global_rank",
    "list_all_user_ids",
    "find_user_by_username",
}

path = Path(__file__).resolve().parent.parent / "bot" / "database.py"
text = path.read_text(encoding="utf-8")

header_old = """import aiosqlite

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "bot.db"
"""

header_new = """import aiosqlite

from bot.db_connect import connect, connect_chat, connect_global
from bot.db_paths import (
    GLOBAL_DB_PATH,
    init_all_chat_databases,
    init_global_database,
    migrate_legacy_database,
)

DB_PATH = GLOBAL_DB_PATH
"""

if header_old.strip() in text:
    text = text.replace(header_old, header_new)

funcs = re.split(r"\n(?=async def )", text)
out = []
for block in funcs:
    m = re.match(r"async def (\w+)", block)
    fname = m.group(1) if m else None
    if "aiosqlite.connect(DB_PATH)" in block:
        if fname in GLOBAL_FUNCS:
            block = block.replace("aiosqlite.connect(DB_PATH)", "connect_global()")
        elif fname and re.search(r"async def \w+\([^)]*chat_id", block):
            block = block.replace("aiosqlite.connect(DB_PATH)", "connect_chat(chat_id)")
        else:
            block = block.replace("aiosqlite.connect(DB_PATH)", "connect()")
    out.append(block)

text = "\n".join(out)
path.write_text(text, encoding="utf-8")
print("patched", path)
