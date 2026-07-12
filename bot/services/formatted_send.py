"""Публикация с entities (премиум-эмодзи). В каналы — только send*, не copy."""

import logging

from aiogram import Bot
from aiogram.enums import ChatType
from aiogram.methods import (
    SendAnimation,
    SendDocument,
    SendMessage,
    SendPhoto,
    SendVideo,
)
from aiogram.types import InlineKeyboardMarkup, LinkPreviewOptions, Message

from bot.services.entities import entities_from_json
from bot.services.premium_text import has_premium_syntax, prepare_post_dict

log = logging.getLogger(__name__)

_NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


async def _is_channel(bot: Bot, chat_id: int) -> bool:
    try:
        chat = await bot.get_chat(chat_id)
        return chat.type == ChatType.CHANNEL
    except Exception:
        return str(chat_id).startswith("-100")


async def send_formatted_message(
    bot: Bot,
    chat_id: int,
    text: str,
    entities_data: list | None,
    *,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> Message:
    entities = entities_from_json(entities_data)
    return await bot(
        SendMessage(
            chat_id=chat_id,
            text=text[:4096],
            entities=entities,
            reply_markup=reply_markup,
            parse_mode=None,
            link_preview_options=_NO_PREVIEW,
        )
    )


async def send_formatted_caption_media(
    bot: Bot,
    chat_id: int,
    media_type: str,
    file_id: str,
    text: str,
    entities_data: list | None,
    *,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> Message:
    entities = entities_from_json(entities_data)
    caption = text[:1024] if text else None
    common = dict(
        chat_id=chat_id,
        caption=caption,
        caption_entities=entities,
        reply_markup=reply_markup,
        parse_mode=None,
    )
    if media_type == "photo":
        return await bot(SendPhoto(photo=file_id, **common))
    if media_type == "video":
        return await bot(SendVideo(video=file_id, **common))
    if media_type == "animation":
        return await bot(SendAnimation(animation=file_id, **common))
    return await bot(SendDocument(document=file_id, **common))


async def send_with_entities(
    bot: Bot,
    target_chat_id: int,
    post: dict,
    *,
    reply_markup: InlineKeyboardMarkup | None = None,
):
    """Отправка через entities — для каналов и публикации."""
    post = prepare_post_dict(post)
    text = post.get("text") or ""
    entities = post.get("entities") or []
    media_type = post.get("media_type")
    file_id = post.get("media_file_id")

    if media_type and file_id:
        return await send_formatted_caption_media(
            bot,
            target_chat_id,
            media_type,
            file_id,
            text,
            entities,
            reply_markup=reply_markup,
        )
    return await send_formatted_message(
        bot,
        target_chat_id,
        text,
        entities,
        reply_markup=reply_markup,
    )


async def copy_or_send(
    bot: Bot,
    target_chat_id: int,
    post: dict,
    *,
    reply_markup: InlineKeyboardMarkup | None = None,
    allow_copy: bool = True,
):
    """
    Превью в ЛС: copy_message (если allow_copy).
    Канал / публикация: только entities (copy в канал ломает премиум-эмодзи).
    """
    src_chat = post.get("source_chat_id")
    src_msg = post.get("source_message_id")
    media_type = post.get("media_type")

    to_channel = await _is_channel(bot, target_chat_id)
    same_chat = src_chat == target_chat_id

    raw_text = post.get("text") or ""
    if (
        allow_copy
        and not to_channel
        and not has_premium_syntax(raw_text)
        and same_chat
        and src_chat
        and src_msg
        and not media_type
    ):
        try:
            return await bot.copy_message(
                chat_id=target_chat_id,
                from_chat_id=src_chat,
                message_id=src_msg,
                reply_markup=reply_markup,
            )
        except Exception as ex:
            log.warning("copy_message preview failed: %s", ex)

    return await send_with_entities(
        bot, target_chat_id, post, reply_markup=reply_markup
    )
