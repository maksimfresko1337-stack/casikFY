from aiogram.types import CallbackQuery


def with_owner(callback_data: str, user_id: int | None = None) -> str:
    if user_id is None:
        return callback_data
    return f"{callback_data}_{user_id}"


def split_owner(callback_data: str) -> tuple[str, int | None]:
    base, sep, tail = callback_data.rpartition("_")
    if sep and tail.isdigit():
        return base, int(tail)
    return callback_data, None


async def ensure_callback_owner(query: CallbackQuery) -> tuple[str, bool]:
    base_data, owner_id = split_owner(query.data or "")
    if owner_id is not None and query.from_user.id != owner_id:
        await query.answer(
            "⛔ Эта кнопка не для тебя. Введи команду сам.",
            show_alert=True,
        )
        return base_data, False
    return base_data, True
