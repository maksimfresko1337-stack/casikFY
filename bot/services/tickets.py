import json
import time
from pathlib import Path

from aiogram import Bot
from aiogram.types import FSInputFile

from bot import database as db
from bot.config import config
from bot.services.ticket_labels import format_ticket_category


async def ensure_archive_topic(bot: Bot) -> int:
    """Archive topic lives in ticket group."""
    topic_id = await db.get_archive_topic(config.ticket_group_id)
    if topic_id:
        return topic_id
    topic = await bot.create_forum_topic(
        config.ticket_group_id, name="📁 Архив тикетов"
    )
    await db.set_archive_topic(config.ticket_group_id, topic.message_thread_id)
    return topic.message_thread_id


def build_ticket_txt(ticket: dict) -> Path:
    msgs = json.loads(ticket.get("messages_json") or "[]")
    lines = [
        f"Тикет #{ticket['id']}",
        f"Пользователь: {ticket.get('username')} ({ticket['user_id']})",
        f"Категория: {format_ticket_category(ticket.get('category', ''), ticket.get('subcategory'))}",
        f"Создан: {time.ctime(ticket.get('created_at', 0))}",
        "",
    ]
    for m in msgs:
        role = "USER" if m["role"] == "user" else "ADMIN"
        lines.append(f"[{role}] {time.ctime(m['ts'])}: {m['text']}")
    path = Path("data") / "archives" / f"ticket_{ticket['id']}.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


async def archive_and_delete_topic(bot: Bot, ticket: dict) -> None:
    path = build_ticket_txt(ticket)
    topic_id = await ensure_archive_topic(bot)
    await bot.send_document(
        config.ticket_group_id,
        FSInputFile(path),
        message_thread_id=topic_id,
        caption=f"Архив тикета #{ticket['id']}",
    )
    if ticket.get("thread_id"):
        try:
            await bot.delete_forum_topic(
                config.ticket_group_id, ticket["thread_id"]
            )
        except Exception:
            pass
    await db.delete_ticket_record(ticket["id"])
    path.unlink(missing_ok=True)
