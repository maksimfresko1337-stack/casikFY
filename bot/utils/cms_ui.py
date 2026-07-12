"""Единый стиль экранов CMS / админ-панели."""

from bot.emoji_registry import e


def block(title: str, *lines: str) -> str:
    body = "\n".join(f"· {line}" for line in lines if line)
    return f"{e('🔷')} <b>{title}</b>\n{body}\n"


def screen(title: str, intro: str = "", *blocks: str) -> str:
    parts = [f"{e('✨')} <b>{title}</b>"]
    if intro:
        parts.append(intro)
    parts.extend(blocks)
    return "\n".join(parts)
