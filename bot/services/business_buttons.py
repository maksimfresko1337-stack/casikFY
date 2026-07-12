"""Разбор синтаксиса inline-кнопок для Telegram Business."""

from __future__ import annotations

import re

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

# []Текст[]URL  или  []к1[]url1&&[]к2[]url2
_BRACKET_RE = re.compile(r"\[\]([^\[]+?)\[\]([^\s&\[\]]+)")
# legacy: body()label()url()
_LEGACY_RE = re.compile(
    r"^(.+?)\(\)(.+?)\(\)(https?://[^\s()]+)\(\)\s*$",
    re.DOTALL,
)


def parse_business_buttons(text: str) -> tuple[str, list[tuple[str, str]]] | None:
    """
    Возвращает (текст сообщения, [(label, url), ...]) или None.
    """
    raw = (text or "").strip()
    if not raw:
        return None

    legacy = _LEGACY_RE.match(raw)
    if legacy:
        body, label, url = legacy.group(1).strip(), legacy.group(2).strip(), legacy.group(3).strip()
        return body or " ", [(label[:64], url)]

    buttons = [(m.group(1).strip(), m.group(2).strip()) for m in _BRACKET_RE.finditer(raw)]
    if not buttons:
        return None

    body = _BRACKET_RE.sub("", raw)
    body = re.sub(r"&&+", " ", body).strip()
    return body or " ", buttons


def buttons_to_markup(buttons: list[tuple[str, str]]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for label, url in buttons:
        if not url.startswith(("http://", "https://", "tg://")):
            if url.startswith("t.me/"):
                url = "https://" + url
            elif url.startswith("@"):
                url = f"https://t.me/{url.lstrip('@')}"
        row.append(InlineKeyboardButton(text=label[:64], url=url[:512]))
        if len(row) >= 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return InlineKeyboardMarkup(inline_keyboard=rows or [[InlineKeyboardButton(text="·", url="https://t.me/")]])
