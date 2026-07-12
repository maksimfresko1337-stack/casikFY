"""Публикация постов в канал с сохранением entities."""

from __future__ import annotations

import json

from aiogram import Bot

from bot import db_admin as dba
from bot.services.cms_buttons import build_inline_keyboard, parse_buttons_json
from bot.services.formatted_send import send_with_entities


def build_keyboard(buttons_json: list | None):
    return build_inline_keyboard(buttons_json)


async def _buttons_with_counts(buttons: list) -> list:
    out = []
    for row in buttons:
        nrow = []
        for btn in row:
            b = dict(btn)
            if b.get("type") == "counter" and b.get("token"):
                b["count"] = await dba.get_button_count(b["token"])
            nrow.append(b)
        out.append(nrow)
    return out


async def publish_post(bot: Bot, post: dict) -> int:
    buttons = await _buttons_with_counts(parse_buttons_json(post.get("buttons")))
    kb = build_inline_keyboard(buttons)
    msg = await send_with_entities(
        bot, post["channel_id"], post, reply_markup=kb
    )
    return msg.message_id


async def refresh_counter_keyboard(post_id: int, token: str, count: int):
    """Пересобрать клавиатуру поста после клика по счётчику."""
    post = await dba.get_post(post_id)
    if not post:
        return None
    buttons = parse_buttons_json(post.get("buttons"))
    for row in buttons:
        for btn in row:
            if btn.get("type") == "counter" and btn.get("token") == token:
                btn["count"] = count
                goal = int(btn.get("goal", 0))
                label = btn.get("label") or btn.get("text", "Кнопка")
                if goal > 0:
                    btn["text"] = label
                else:
                    btn["text"] = label
    await dba.update_post(
        post_id, buttons_json=json.dumps(buttons, ensure_ascii=False)
    )
    return build_inline_keyboard(buttons)


def parse_counter_token(token: str) -> int | None:
    """Токен вида c{post_id}_{row}_{col}."""
    if not token.startswith("c"):
        return None
    parts = token.split("_", 1)
    if not parts:
        return None
    try:
        return int(parts[0][1:])
    except ValueError:
        return None
