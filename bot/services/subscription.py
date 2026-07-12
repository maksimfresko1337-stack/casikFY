from aiogram import Bot
from aiogram.enums import ChatMemberStatus

from bot.config import config


async def check_channel_member(bot: Bot, user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(config.channel_id, user_id)
        return member.status in (
            ChatMemberStatus.MEMBER,
            ChatMemberStatus.ADMINISTRATOR,
            ChatMemberStatus.CREATOR,
        )
    except Exception:
        return False
