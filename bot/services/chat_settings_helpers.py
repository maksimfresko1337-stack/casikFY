"""Чтение/запись настроек чата: правила, имя игры Лин."""

from __future__ import annotations

from bot import database as db


async def get_rules_url(chat_id: int) -> str:
    settings = await db.get_settings(chat_id)
    return (settings.get("rules") or {}).get("url") or ""


async def set_rules_url(chat_id: int, url: str | None) -> None:
    settings = await db.get_settings(chat_id)
    block = settings.setdefault("rules", {})
    if url:
        block["url"] = url.strip()
    else:
        block.pop("url", None)
    await db.save_settings(chat_id, settings)


def lin_game_name(settings: dict) -> str:
    name = (settings.get("games") or {}).get("lin_game_name") or ""
    return name.strip() or "Лин"


async def set_lin_game_name(chat_id: int, name: str | None) -> None:
    settings = await db.get_settings(chat_id)
    games = settings.setdefault("games", {})
    if name and name.strip():
        games["lin_game_name"] = name.strip()[:32]
    else:
        games.pop("lin_game_name", None)
    settings["games"] = games
    await db.save_settings(chat_id, settings)
