"""Уровни модераторов бота (1–6) и проверка прав."""

from __future__ import annotations

from dataclasses import dataclass

from aiogram import Bot
from aiogram.enums import ChatMemberStatus

from bot import database as db
from bot.config import config
from bot.services.panel_links import is_chat_owner

LEVEL_NAMES = {
    1: "Стажёр",
    2: "Модератор-новичок",
    3: "Модератор",
    4: "Младший админ",
    5: "Админ",
    6: "Старший админ (создатель)",
}

MAX_LEVEL = 6

# Лимиты в секундах
MUTE_MAX_L1 = 3 * 86400
MUTE_MAX_L2 = 7 * 86400
BAN_MAX_L1 = 1 * 86400
BAN_MAX_L2 = 3 * 86400
BAN_MAX_L3 = 14 * 86400

WARN_MAX_L2 = 2  # максимум варнов без заявки (3-й = заявка)

# Кто может одобрять заявки
APPROVE_MUTE_WARN_LVL = 3
APPROVE_BAN_LVL = 4


@dataclass
class ModPermission:
    allowed: bool
    needs_request: bool = False
    reason: str = ""


def level_name(level: int) -> str:
    return LEVEL_NAMES.get(max(1, min(level, 6)), "Стажёр")


async def get_mod_level(chat_id: int, user_id: int) -> int:
    if user_id in config.bot_admin_ids:
        return 6
    return await db.get_moderator_level(chat_id, user_id)


async def is_founder(chat_id: int, user_id: int) -> bool:
    return await db.is_founder(chat_id, user_id)


async def is_telegram_admin(bot: Bot, chat_id: int, user_id: int) -> bool:
    try:
        m = await bot.get_chat_member(chat_id, user_id)
        return m.status in (
            ChatMemberStatus.ADMINISTRATOR,
            ChatMemberStatus.CREATOR,
        )
    except Exception:
        return False


async def can_use_moderation(bot: Bot, chat_id: int, user_id: int) -> bool:
    """Модерация только модераторам бота (уровень в БД), не TG-админам автоматически."""
    if user_id in config.bot_admin_ids:
        return True
    if await is_chat_owner(bot, chat_id, user_id):
        return True
    if not await feature_allowed(
        chat_id, user_id, "sanctions", default_min=1, panel="moder", bot=bot
    ):
        return False
    lvl = await get_mod_level(chat_id, user_id)
    return lvl >= 1 and await db.is_bot_moderator(chat_id, user_id)


async def effective_level(bot: Bot, chat_id: int, user_id: int) -> int:
    """Ранг модератора бота для сравнения (без автоматического 5 за TG-админа)."""
    if user_id in config.bot_admin_ids:
        return 6
    return await db.get_moderator_level(chat_id, user_id)


async def punishment_block_reason(
    bot: Bot, chat_id: int, actor_id: int, target_id: int
) -> str | None:
    """Причина отказа в наказании или None."""
    try:
        tm = await bot.get_chat_member(chat_id, target_id)
        if tm.status in (
            ChatMemberStatus.CREATOR,
            ChatMemberStatus.ADMINISTRATOR,
        ):
            return "У пользователя админ права в чате!"
    except Exception:
        pass
    actor_lvl = await effective_level(bot, chat_id, actor_id)
    target_lvl = await effective_level(bot, chat_id, target_id)
    if target_lvl > actor_lvl:
        return "Этот участник выше вас рангом."
    return None


async def can_promote(bot: Bot, chat_id: int, user_id: int) -> bool:
    if user_id in config.bot_admin_ids:
        return True
    if await is_chat_owner(bot, chat_id, user_id):
        return True
    return await get_mod_level(chat_id, user_id) >= 5


async def can_demote(bot: Bot, chat_id: int, user_id: int) -> bool:
    if user_id in config.bot_admin_ids:
        return True
    if await is_chat_owner(bot, chat_id, user_id):
        return True
    return await get_mod_level(chat_id, user_id) >= 5


async def feature_allowed(
    chat_id: int,
    user_id: int,
    feature_key: str,
    *,
    default_min: int = 1,
    panel: str | None = None,
    bot: Bot | None = None,
) -> bool:
    """Проверка per-chat access_rules: вкл, панель, мин. уровень."""
    from bot.services.access_settings import (
        feature_panel,
        get_feature_min_level,
        is_feature_enabled,
    )

    if user_id in config.bot_admin_ids:
        return True
    if await db.is_founder(chat_id, user_id):
        return True
    if bot and await is_chat_owner(bot, chat_id, user_id):
        return True

    settings = await db.get_settings(chat_id)
    if not is_feature_enabled(settings, feature_key):
        return False
    fp = feature_panel(settings, feature_key)
    if fp == "off":
        return False
    if panel == "amoder" and fp == "moder":
        return False
    if panel == "moder" and fp == "amoder":
        return False
    lvl = await get_mod_level(chat_id, user_id)
    return lvl >= get_feature_min_level(settings, feature_key, default_min)


async def can_manage_awards(
    chat_id: int,
    user_id: int,
    *,
    edit: bool = False,
    bot: Bot | None = None,
) -> ModPermission:
    """Наградить / награды — с 2 уровня. 1 уровень не может менять награды."""
    if not await feature_allowed(
        chat_id, user_id, "awards", default_min=2, panel="moder", bot=bot
    ):
        return ModPermission(
            False,
            reason="Награды отключены или недоступны на вашем уровне.",
        )
    lvl = await get_mod_level(chat_id, user_id)
    if lvl < 2:
        return ModPermission(
            False,
            reason="Награды доступны с 2 уровня модератора (1 уровень — без доступа).",
        )
    return ModPermission(True)


async def awards_notify_admins(level: int) -> bool:
    """Уровень 2: уведомлять админов об изменении наград."""
    return level == 2


async def can_amnesty(chat_id: int, user_id: int, bot: Bot | None = None) -> bool:
    return await feature_allowed(
        chat_id, user_id, "amnesty", default_min=5, panel="moder", bot=bot
    )


async def can_view_reports(
    chat_id: int, user_id: int, bot: Bot | None = None
) -> bool:
    return await feature_allowed(
        chat_id, user_id, "reports", default_min=3, panel="both", bot=bot
    )


async def can_summon(chat_id: int, user_id: int, bot: Bot | None = None) -> bool:
    return await feature_allowed(
        chat_id, user_id, "summon", default_min=3, panel="moder", bot=bot
    )


async def can_general_assembly(
    chat_id: int, user_id: int, bot: Bot | None = None
) -> bool:
    return await feature_allowed(
        chat_id, user_id, "assembly", default_min=2, panel="moder", bot=bot
    )


async def can_edit_rules(chat_id: int, user_id: int, bot: Bot | None = None) -> bool:
    return await feature_allowed(
        chat_id, user_id, "rules", default_min=5, panel="both", bot=bot
    )


async def can_open_amoder(bot: Bot, chat_id: int, user_id: int) -> bool:
    """Панель /amoder: владелец чата, bot_admin или модератор бота 6 уровня."""
    if user_id in config.bot_admin_ids:
        return True
    if await is_chat_owner(bot, chat_id, user_id):
        return True
    return await get_mod_level(chat_id, user_id) >= 6


async def can_open_amoder_full(bot: Bot, chat_id: int, user_id: int) -> bool:
    """Настройки чата в /amoder — владелец, bot_admin или 6 уровень."""
    if user_id in config.bot_admin_ids:
        return True
    if await is_chat_owner(bot, chat_id, user_id):
        return True
    return await get_mod_level(chat_id, user_id) >= 6


async def can_open_moder_panel(bot: Bot, chat_id: int, user_id: int) -> bool:
    """Панель /moder — модератор бота 1+."""
    return await can_use_moderation(bot, chat_id, user_id)


async def can_moder_panel_full(chat_id: int, user_id: int) -> bool:
    """Все разделы /moder — 5+ уровень."""
    if user_id in config.bot_admin_ids:
        return True
    return await get_mod_level(chat_id, user_id) >= 5


def min_level_to_approve_request(action: str) -> int:
    if action == "бан":
        return APPROVE_BAN_LVL
    return APPROVE_MUTE_WARN_LVL


async def can_approve_mod_request(chat_id: int, user_id: int, action: str) -> bool:
    if user_id in config.bot_admin_ids:
        return True
    return await get_mod_level(chat_id, user_id) >= min_level_to_approve_request(action)


def check_mute(level: int, seconds: int) -> ModPermission:
    if level >= 3:
        return ModPermission(True)
    if level == 2:
        if seconds <= MUTE_MAX_L2:
            return ModPermission(True)
        return ModPermission(
            False,
            needs_request=True,
            reason="Мут > 7 дней — нужна заявка (уровень 3+).",
        )
    if level == 1:
        if seconds <= MUTE_MAX_L1:
            return ModPermission(True)
        return ModPermission(
            False,
            needs_request=True,
            reason="Мут > 3 дней — нужна заявка (уровень 3+).",
        )
    return ModPermission(False, reason="Нет прав на мут.")


def check_ban(level: int, seconds: int) -> ModPermission:
    if level >= 4:
        return ModPermission(True)
    if level == 3:
        if seconds <= BAN_MAX_L3:
            return ModPermission(True)
        return ModPermission(
            False,
            needs_request=True,
            reason="Бан > 14 дней — нужна заявка (уровень 4+).",
        )
    if level == 2:
        if seconds <= BAN_MAX_L2:
            return ModPermission(True)
        return ModPermission(
            False,
            needs_request=True,
            reason="Бан > 3 дней — нужна заявка (уровень 4+).",
        )
    if level == 1:
        if seconds <= BAN_MAX_L1:
            return ModPermission(True)
        return ModPermission(
            False,
            needs_request=True,
            reason="Бан > 1 дня — нужна заявка (уровень 4+).",
        )
    return ModPermission(False, reason="Нет прав на бан.")


async def check_warn(chat_id: int, level: int, target_id: int) -> ModPermission:
    if level >= 3:
        return ModPermission(True)
    if level == 2:
        n = await db.get_warn_count(chat_id, target_id)
        if n < WARN_MAX_L2:
            return ModPermission(True)
        return ModPermission(
            False,
            needs_request=True,
            reason="3-й варн — нужна заявка (уровень 3+).",
        )
    if level == 1:
        return ModPermission(
            False,
            needs_request=True,
            reason="Варн — только через заявку (уровень 3+).",
        )
    return ModPermission(False, reason="Нет прав на варн.")


def check_unmod(level: int) -> ModPermission:
    if level >= 1:
        return ModPermission(True)
    return ModPermission(False, reason="Нет прав.")
