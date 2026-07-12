"""HTML-разметка и premium emoji (Bot API 9.4+)."""

from bot.emoji_registry import e

SEP = "──────────"


def ce(char: str, kind: str = "star") -> str:
    return e(char)


def section(title: str, kind: str = "crown") -> str:
    return f"<b>{ce('🔷', kind)} {title}</b>"


def cmd_block(cmd: str, description: str) -> str:
    return f"<blockquote>{cmd}</blockquote>\n<i>{description}</i>"


def val(text: str | int) -> str:
    return f"<code>{text}</code>"


def truncate_caption(text: str, limit: int = 1024) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def compact(title: str, *lines: str) -> str:
    """Компактный блок: жирный заголовок + строки через ·"""
    body = "\n".join(f"· {line}" for line in lines if line)
    return f"<b>{ce('🔷')} {title}</b>\n{body}" if body else f"<b>{ce('🔷')} {title}</b>"


def quote(text: str) -> str:
    return f"<blockquote>{text}</blockquote>"


def hint(text: str) -> str:
    return f"<i>{text}</i>"


def line(label: str, value: str | int, *, bold_value: bool = True) -> str:
    v = f"<b>{value}</b>" if bold_value else str(value)
    return f"{label}: {v}"
