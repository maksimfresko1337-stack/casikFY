"""Сборка inline-клавиатур для постов и розыгрышей."""

from __future__ import annotations

import json
from typing import Any

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.emoji_registry import EMOJI_IDS


def _styled_btn(
    text: str,
    *,
    url: str | None = None,
    callback_data: str | None = None,
    style: str | None = None,
    icon_key: str | None = None,
) -> InlineKeyboardButton:
    kwargs: dict[str, Any] = {"text": text}
    if url:
        kwargs["url"] = url
    if callback_data:
        kwargs["callback_data"] = callback_data[:64]
    if style in ("primary", "success", "danger"):
        kwargs["style"] = style
    eid = EMOJI_IDS.get(icon_key) if icon_key else None
    if eid:
        kwargs["icon_custom_emoji_id"] = eid
    return InlineKeyboardButton(**kwargs)


def build_inline_keyboard(buttons_json: list | None) -> InlineKeyboardMarkup | None:
    if not buttons_json:
        return None
    rows: list[list[InlineKeyboardButton]] = []
    for row in buttons_json:
        if not isinstance(row, list):
            continue
        btn_row: list[InlineKeyboardButton] = []
        for btn in row:
            if not isinstance(btn, dict):
                continue
            btype = btn.get("type", "url")
            text = btn.get("text", "Кнопка")
            style = btn.get("style")
            if btype == "url" and btn.get("url"):
                btn_row.append(_styled_btn(text, url=btn["url"], style=style))
            elif btype == "callback" and btn.get("callback_data"):
                btn_row.append(
                    _styled_btn(text, callback_data=btn["callback_data"], style=style)
                )
            elif btype == "bot" and btn.get("token"):
                label = text
                target = int(btn.get("target", 0))
                if target:
                    label = f"{text} ({target})"
                btn_row.append(
                    _styled_btn(
                        label,
                        callback_data=f"cmsbtn:{btn['token'][:40]}",
                        style=style,
                    )
                )
            elif btype == "counter" and btn.get("token"):
                goal = int(btn.get("goal", 0))
                cur = int(btn.get("count", 0))
                label = btn.get("label") or text
                if goal > 0:
                    disp = f"{label} {cur}/{goal}"
                else:
                    disp = f"{label} {cur}"
                btn_row.append(
                    _styled_btn(
                        disp,
                        callback_data=f"cnt:{btn['token'][:50]}",
                        style=style,
                    )
                )
        if btn_row:
            rows.append(btn_row)
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


def parse_buttons_json(raw: str | list | None) -> list:
    if isinstance(raw, list):
        return raw
    if not raw:
        return []
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return []
