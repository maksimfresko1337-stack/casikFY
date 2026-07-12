from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardMarkup,
    InputMediaPhoto,
)

from bot.services.chat_stats import build_stats_summary
from bot.services.stats_images import (
    daily_count_image,
    join_leave_chart,
    week_chart_image,
)
from bot.emoji_registry import e


async def send_full_chat_stats(
    bot: Bot,
    chat_id: int,
    reply_chat_id: int,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    summary = await build_stats_summary(bot, chat_id)
    imgs = [
        await daily_count_image(chat_id),
        await week_chart_image(chat_id),
        await join_leave_chart(chat_id),
    ]
    media = [
        InputMediaPhoto(media=BufferedInputFile(imgs[0], "day.png")),
        InputMediaPhoto(media=BufferedInputFile(imgs[1], "week.png")),
        InputMediaPhoto(
            media=BufferedInputFile(imgs[2], "join.png"),
            caption=summary[:1024],
            parse_mode="HTML",
        ),
    ]
    messages = await bot.send_media_group(reply_chat_id, media=media)
    if reply_markup and messages:
        try:
            await bot.edit_message_reply_markup(
                chat_id=reply_chat_id,
                message_id=messages[-1].message_id,
                reply_markup=reply_markup,
            )
        except TelegramBadRequest as e:
            if "message is not modified" not in str(e).lower():
                await bot.send_message(
                    reply_chat_id,
                    f"{e('📎')} Кнопки статистики:",
                    reply_markup=reply_markup,
                    parse_mode="HTML",
                )
