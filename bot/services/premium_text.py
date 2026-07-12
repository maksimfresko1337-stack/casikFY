"""
Премиум-эмодзи через синтаксис в тексте:

  🎁{5368324170671202286}  — обычный эмодзи + ID в скобках (он станет премиум)
  {5368324170671202286}   — вместо скобок подставится ⭐ с этим ID

Смещения entities — в UTF-16 (требование Telegram API).
"""

from __future__ import annotations

import re
from typing import Any

from aiogram.enums import MessageEntityType
from aiogram.types import MessageEntity

# Один символ-заглушка, если перед {id} нет своего эмодзи
DEFAULT_FALLBACK = "⭐"

PREMIUM_ID_RE = re.compile(r"\{(\d+)\}")


def utf16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _prev_grapheme(s: str, end: int) -> tuple[str, int]:
    """Последний графемный кластер в s[:end]."""
    if end <= 0:
        return "", 0
    if end >= 2:
        o2, o1 = ord(s[end - 2]), ord(s[end - 1])
        if 0xD800 <= o2 <= 0xDBFF and 0xDC00 <= o1 <= 0xDFFF:
            return s[end - 2 : end], end - 2
    return s[end - 1 : end], end - 1


def _looks_like_emoji(ch: str) -> bool:
    if not ch:
        return False
    for c in ch:
        o = ord(c)
        if o == 0xFE0F or o == 0x200D:
            continue
        if o >= 0x1F000 or 0x2600 <= o <= 0x27BF or 0x2300 <= o <= 0x23FF:
            return True
    return len(ch) > 1


def has_premium_syntax(text: str | None) -> bool:
    return bool(text and PREMIUM_ID_RE.search(text))


def apply_premium_syntax(text: str) -> tuple[str, list[dict[str, Any]]]:
    """Разобрать {id} и собрать custom_emoji entities."""
    if not has_premium_syntax(text):
        return text, []

    out_parts: list[str] = []
    entities: list[dict[str, Any]] = []
    cursor = 0

    for m in PREMIUM_ID_RE.finditer(text):
        before = text[cursor : m.start()]
        emoji_id = m.group(1)
        brace_at = m.start()

        prefix = text[cursor:brace_at]
        fb, fb_at_rel = _prev_grapheme(prefix, len(prefix))

        if fb and _looks_like_emoji(fb) and prefix.endswith(fb):
            out_parts.append(prefix)
            offset = utf16_len("".join(out_parts)) - utf16_len(fb)
            entities.append(
                {
                    "type": MessageEntityType.CUSTOM_EMOJI.value,
                    "offset": offset,
                    "length": utf16_len(fb),
                    "custom_emoji_id": emoji_id,
                }
            )
        else:
            out_parts.append(before)
            offset = utf16_len("".join(out_parts))
            out_parts.append(DEFAULT_FALLBACK)
            entities.append(
                {
                    "type": MessageEntityType.CUSTOM_EMOJI.value,
                    "offset": offset,
                    "length": utf16_len(DEFAULT_FALLBACK),
                    "custom_emoji_id": emoji_id,
                }
            )

        cursor = m.end()

    out_parts.append(text[cursor:])
    return "".join(out_parts), entities


def merge_entities(
    base_entities: list | None,
    premium_entities: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Оставить форматирование (жирный и т.д.) + премиум из синтаксиса."""
    if not premium_entities:
        return list(base_entities or [])
    kept = []
    for e in base_entities or []:
        t = e.get("type") if isinstance(e, dict) else getattr(e, "type", None)
        if hasattr(t, "value"):
            t = t.value
        if t == "custom_emoji":
            continue
        if isinstance(e, dict):
            kept.append(dict(e))
        else:
            kept.append(e)
    return kept + premium_entities


def prepare_message_content(
    text: str,
    stored_entities: list | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """
    Итоговый текст и entities для sendMessage.
    Если есть {id} — применяем синтаксис премиум-эмодзи.
    """
    new_text, premium = apply_premium_syntax(text)
    if premium:
        return new_text, merge_entities(stored_entities, premium)
    return text, list(stored_entities or [])


def prepare_post_dict(post: dict) -> dict:
    """Копия post с обработанным text/entities."""
    text = post.get("text") or ""
    ents = post.get("entities") or []
    new_text, new_ents = prepare_message_content(text, ents)
    out = dict(post)
    out["text"] = new_text
    out["entities"] = new_ents
    return out


def help_premium_syntax() -> str:
    return (
        "<b>Премиум-эмодзи в канал</b>\n\n"
        "Поставьте обычный эмодзи и сразу ID в фигурных скобках:\n"
        "<code>🎁{5368324170671202286}</code>\n\n"
        "Или только ID — подставится ⭐:\n"
        "<code>{5368324170671202286}</code>\n\n"
        "<i>ID можно взять из @stickers или из emoji_registry.py</i>"
    )
