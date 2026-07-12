"""Автоответы по триггерам в групповых чатах."""

from __future__ import annotations

import time

from aiogram.types import Message

from bot import database as db

MAX_TRIGGERS = 50


def _cfg(settings: dict) -> dict:
    return settings.setdefault(
        "chat_autoreply",
        {"enabled": False, "triggers": [], "rate_limit_per_min": 10},
    )


async def try_chat_autoreply(message: Message) -> bool:
    """True если отправлен автоответ."""
    if message.chat.type not in ("group", "supergroup"):
        return False
    if not message.text and not message.caption:
        return False
    if message.from_user and message.from_user.is_bot:
        return False

    chat_id = message.chat.id
    settings = await db.get_settings(chat_id)
    cfg = _cfg(settings)
    if not cfg.get("enabled"):
        return False

    text = (message.text or message.caption or "").lower()
    now = time.time()
    triggers = cfg.get("triggers") or []
    limit = max(1, int(cfg.get("rate_limit_per_min") or 10))
    recent = [t for t in cfg.get("_recent_ts", []) if now - t < 60]
    if len(recent) >= limit:
        return False

    for tr in triggers:
        word = (tr.get("word") or "").strip().lower()
        if not word or word not in text:
            continue
        cooldown = max(0, int(tr.get("cooldown") or 30))
        last_at = float(tr.get("last_at") or 0)
        if cooldown and now - last_at < cooldown:
            continue
        response = (tr.get("text") or "").strip()
        if not response:
            continue
        tr["last_at"] = now
        cfg["triggers"] = triggers
        cfg["_recent_ts"] = recent + [now]
        settings["chat_autoreply"] = cfg
        await db.save_settings(chat_id, settings)
        await message.reply(response, parse_mode="HTML")
        return True
    return False
