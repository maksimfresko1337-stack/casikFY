from aiogram import Bot
from aiogram.enums import ChatMemberStatus

from bot.config import config
from bot import database as db


async def bot_username(bot: Bot) -> str:
    if config.bot_username:
        return config.bot_username.lstrip("@")
    me = await bot.get_me()
    return me.username or ""


def panel_start_link(username: str, role: str, chat_id: int) -> str:
    """role: amoder | moder"""
    return f"https://t.me/{username}?start={role}_{chat_id}"


def moder_reports_link(username: str, chat_id: int) -> str:
    return f"https://t.me/{username}?start=moder_reports_{chat_id}"


async def is_chat_owner(bot: Bot, chat_id: int, user_id: int) -> bool:
    if user_id in config.bot_admin_ids:
        return True
    if await db.is_founder(chat_id, user_id):
        return True
    try:
        m = await bot.get_chat_member(chat_id, user_id)
        return m.status == ChatMemberStatus.CREATOR
    except Exception:
        return False


def effective_channel_url() -> str | None:
    url = (config.channel_url or "").strip()
    if not url or "placeholder" in url:
        return None
    return url


def effective_commands_url() -> str | None:
    url = (config.commands_url or "").strip()
    if not url or url.startswith("https://example.com"):
        return None
    return url


async def effective_add_bot_url(bot: Bot | None = None) -> str | None:
    if config.add_bot_url:
        return config.add_bot_url.strip()
    uname = config.bot_username.lstrip("@") if config.bot_username else ""
    if not uname and bot:
        uname = await bot_username(bot)
    if not uname:
        return None
    return f"https://t.me/{uname}?startgroup=invite"
