"""Инлайн-кнопки с icon_custom_emoji_id (Bot API)."""

from aiogram.types import InlineKeyboardButton

from bot.emoji_registry import EMOJI_IDS


def ibtn(
    text: str,
    callback_data: str,
    emoji_key: str | None = None,
) -> InlineKeyboardButton:
    """Кнопка с премиум-иконкой, если ID задан в EMOJI_IDS."""
    eid = EMOJI_IDS.get(emoji_key) if emoji_key else None
    if eid:
        return InlineKeyboardButton(
            text=text,
            callback_data=callback_data,
            icon_custom_emoji_id=eid,
        )
    return InlineKeyboardButton(text=text, callback_data=callback_data)


def ibtn_url(
    text: str,
    url: str,
    emoji_key: str | None = None,
) -> InlineKeyboardButton:
    eid = EMOJI_IDS.get(emoji_key) if emoji_key else None
    if eid:
        return InlineKeyboardButton(
            text=text,
            url=url,
            icon_custom_emoji_id=eid,
        )
    return InlineKeyboardButton(text=text, url=url)
