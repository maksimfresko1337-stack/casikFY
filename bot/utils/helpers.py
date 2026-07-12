import html

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Message, User


def display_name(user: User) -> str:
    return user.full_name or user.first_name or "User"


def display_name_html(user: User) -> str:
    """Имя для parse_mode=HTML (экранирует <, >, &)."""
    return html.escape(display_name(user))


def escape_html(text: str) -> str:
    return html.escape(text or "")


def message_link(chat_id: int, message_id: int) -> str:
    cid = str(chat_id).replace("-100", "")
    return f"https://t.me/c/{cid}/{message_id}"


def forwarded_user_id(message: Message) -> int | None:
    if message.forward_from:
        return message.forward_from.id
    origin = message.forward_origin
    if origin and getattr(origin, "sender_user", None):
        return origin.sender_user.id
    return None


async def safe_edit_text(message: Message, text: str, **kwargs) -> bool:
    """edit_text без падения, если Telegram считает сообщение неизменённым."""
    try:
        await message.edit_text(text, **kwargs)
        return True
    except TelegramBadRequest as ex:
        if "message is not modified" in str(ex).lower():
            return False
        raise
