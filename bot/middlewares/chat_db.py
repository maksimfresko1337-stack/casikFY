"""Привязка апдейта к chat_id для выбора файла БД + трекинг сообщений для -смс."""

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from bot import database as db
from bot.config import config
from bot.db_connect import set_request_chat_id
from bot.services.chat_approvals import all_approved


class ChatDbMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        chat_id = None
        if isinstance(event, Message) and event.chat.type in ("group", "supergroup"):
            allowed = set(all_approved()) | {config.ticket_group_id}
            if event.chat.id not in allowed:
                await event.answer(config.wrong_chat_text)
                return None
        return await handler(event, data)


class MessageTrackMiddleware(BaseMiddleware):
    """Логирует все групповые сообщения (включая «Р», «К», мод-команды) для -смс."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if (
            isinstance(event, Message)
            and event.chat.type in ("group", "supergroup")
            and event.chat.id in all_approved()
            and event.from_user
            and not event.from_user.is_bot
        ):
            await db.track_chat_message(
                event.chat.id, event.message_id, event.from_user.id
            )
        return await handler(event, data)
