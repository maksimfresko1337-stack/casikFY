"""Редактирование сообщения панели вместо отправки нового."""

from __future__ import annotations

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup


async def edit_panel(
    callback: CallbackQuery,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
    *,
    parse_mode: str = "HTML",
) -> bool:
    """Пробует edit_message_text; при невозможности — answer."""
    try:
        await callback.message.edit_text(
            text,
            reply_markup=reply_markup,
            parse_mode=parse_mode,
        )
        return True
    except TelegramBadRequest as err:
        err_l = str(err).lower()
        if "not modified" in err_l:
            return True
        if "can't be edited" in err_l or "no text" in err_l:
            await callback.message.answer(
                text,
                reply_markup=reply_markup,
                parse_mode=parse_mode,
            )
            return False
        raise
