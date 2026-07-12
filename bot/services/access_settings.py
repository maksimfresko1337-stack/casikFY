"""Настройки доступа к функциям панелей /amoder и /moder."""

from __future__ import annotations

# key -> (label, default_min_level, panel: amoder|moder|both|off)
ACCESS_FEATURES: list[tuple[str, str, int, str]] = [
    ("mods", "Модераторы", 6, "amoder"),
    ("stats", "Статистика", 1, "both"),
    ("settings", "Настройки", 6, "amoder"),
    ("rules", "Правила", 5, "both"),
    ("reports", "Репорты", 3, "both"),
    ("games", "Управление играми", 6, "amoder"),
    ("antiraid", "Антирейд", 6, "amoder"),
    ("antispam", "Антиспам", 6, "amoder"),
    ("words", "Слова и ссылки", 6, "amoder"),
    ("automod", "Автомодерация", 6, "amoder"),
    ("games_cfg", "Мини-игры", 6, "amoder"),
    ("comments", "Комментарии канала", 6, "amoder"),
    ("summon", "Созвать", 3, "moder"),
    ("assembly", "Общий сбор", 2, "moder"),
    ("amnesty", "Амнистия", 5, "moder"),
    ("promote", "Повысить/понизить", 5, "moder"),
    ("sanctions", "Мут/бан/варн", 1, "moder"),
    ("awards", "Награды", 2, "moder"),
]

PAGE_SIZE = 8


def default_access_settings() -> dict:
    out: dict = {}
    for key, _label, lvl, panel in ACCESS_FEATURES:
        out[key] = {"min_level": lvl, "panel": panel, "enabled": True}
    return out


def merge_access_settings(saved: dict | None) -> dict:
    base = default_access_settings()
    if not saved:
        return base
    for key, val in saved.items():
        if key in base and isinstance(val, dict):
            base[key].update(val)
    return base


def feature_page(page: int) -> tuple[list[tuple[str, str, int, str]], int]:
    total_pages = max(1, (len(ACCESS_FEATURES) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))
    start = page * PAGE_SIZE
    chunk = ACCESS_FEATURES[start : start + PAGE_SIZE]
    return chunk, total_pages


def get_feature_min_level(settings: dict, key: str, default: int = 1) -> int:
    merged = merge_access_settings(settings.get("access"))
    entry = merged.get(key, {})
    if not entry.get("enabled", True):
        return 99
    return int(entry.get("min_level", default))


def is_feature_enabled(settings: dict, key: str) -> bool:
    merged = merge_access_settings(settings.get("access"))
    entry = merged.get(key, {})
    return bool(entry.get("enabled", True))


def feature_panel(settings: dict, key: str) -> str:
    merged = merge_access_settings(settings.get("access"))
    return str(merged.get(key, {}).get("panel", "both"))


# Ключи ACCESS_FEATURES → ключи кнопок панелей amoder/moder
_PANEL_KEY_MAP: dict[str, str] = {
    "mods": "mods",
    "stats": "stats",
    "settings": "settings",
    "rules": "rules",
    "reports": "reports",
    "games": "games",
}


async def get_panel_hidden(
    chat_id: int,
    panel: str,
    user_id: int,
    bot=None,
) -> set[str]:
    """
    Скрытые пункты панели: выключено, не та панель, или уровень ниже минимума.
    """
    from bot import database as db
    from bot.config import config
    from bot.services.mod_levels import get_mod_level
    from bot.services.panel_links import is_chat_owner

    settings = await db.get_settings(chat_id)
    merged = merge_access_settings(settings.get("access"))
    hidden: set[str] = set()
    user_lvl = await get_mod_level(chat_id, user_id)
    bypass = user_id in config.bot_admin_ids
    if not bypass and bot:
        bypass = await is_chat_owner(bot, chat_id, user_id)
    if not bypass:
        bypass = await db.is_founder(chat_id, user_id)

    for key, _label, default_lvl, default_panel in ACCESS_FEATURES:
        ui_key = _PANEL_KEY_MAP.get(key)
        if not ui_key:
            continue
        entry = merged.get(key, {})
        if not entry.get("enabled", True):
            hidden.add(ui_key)
            continue
        fp = str(entry.get("panel", default_panel))
        if fp == "off":
            hidden.add(ui_key)
            continue
        if panel == "amoder" and fp == "moder":
            hidden.add(ui_key)
            continue
        if panel == "moder" and fp == "amoder":
            hidden.add(ui_key)
            continue
        min_lvl = int(entry.get("min_level", default_lvl))
        if not bypass and user_lvl < min_lvl:
            hidden.add(ui_key)
    return hidden
