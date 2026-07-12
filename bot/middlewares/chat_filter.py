from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import Message, TelegramObject

from bot.config import config
from bot.services.chat_approvals import all_approved


class AllowedChatsMiddleware(BaseMiddleware):
    """In group chats only approved IDs; private always passes."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if isinstance(event, Message) and event.chat.type in ("group", "supergroup"):
            allowed = set(all_approved()) | {config.ticket_group_id}
            if event.chat.id not in allowed:
                await event.answer(config.wrong_chat_text)
                return None
        return await handler(event, data)
