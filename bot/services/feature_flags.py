"""Глобальное включение/выключение разделов панелей (moder, amoder, panel)."""

from __future__ import annotations

from bot import database as db

FEATURES: dict[str, dict] = {
    "panel": {
        "title": "Панель пользователя",
        "items": {
            "tag": "Тег пользователя",
            "words": "Команды словом",
        },
    },
    "moder": {
        "title": "Панель /moder",
        "items": {
            "stats": "Статистика",
            "cmds": "Команды",
            "reports": "Репорты",
        },
    },
    "amoder": {
        "title": "Панель /amoder",
        "items": {
            "mods": "Модераторы",
            "stats": "Статистика",
            "settings": "Настройки",
            "rules": "Правила",
            "reports": "Репорты",
            "games": "Управление играми",
            "access": "Настройки доступа",
        },
    },
}


def _cat_key(category: str) -> str:
    return f"ff:cat:{category}"


def _item_key(category: str, item: str) -> str:
    return f"ff:{category}:{item}"


async def is_category_enabled(category: str) -> bool:
    val = await db.get_runtime_ts(_cat_key(category))
    if val is not None and val < 0.5:
        return False
    return True


async def is_enabled(category: str, item: str) -> bool:
    if not await is_category_enabled(category):
        return False
    val = await db.get_runtime_ts(_item_key(category, item))
    if val is not None and val < 0.5:
        return False
    return True


async def set_category_enabled(category: str, enabled: bool) -> None:
    await db.set_runtime_ts(_cat_key(category), 1.0 if enabled else 0.0)


async def set_enabled(category: str, item: str, enabled: bool) -> None:
    await db.set_runtime_ts(_item_key(category, item), 1.0 if enabled else 0.0)


async def is_category_on(category: str) -> bool:
    val = await db.get_runtime_ts(_cat_key(category))
    return val is None or val > 0.5


async def is_item_on(category: str, item: str) -> bool:
    val = await db.get_runtime_ts(_item_key(category, item))
    return val is None or val > 0.5


async def toggle_category(category: str) -> bool:
    on = await is_category_on(category)
    await set_category_enabled(category, not on)
    return not on


async def toggle_item(category: str, item: str) -> bool:
    on = await is_item_on(category, item)
    await set_enabled(category, item, not on)
    return not on


async def get_disabled_items(category: str) -> set[str]:
    """Множество отключённых пунктов категории (для клавиатур)."""
    if category not in FEATURES:
        return set()
    if not await is_category_enabled(category):
        return set(FEATURES[category]["items"].keys())
    disabled: set[str] = set()
    for key in FEATURES[category]["items"]:
        if not await is_enabled(category, key):
            disabled.add(key)
    return disabled
