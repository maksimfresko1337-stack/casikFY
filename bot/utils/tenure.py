"""Стаж в чате с даты first_seen."""

import datetime


def _plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(n) % 100
    if 11 <= n <= 19:
        return many
    r = n % 10
    if r == 1:
        return one
    if 2 <= r <= 4:
        return few
    return many


def format_tenure_ru(first_seen_ts: float | None, *, now: datetime.datetime | None = None) -> str:
    """Например: «4 года 2 месяца» или «3 недели»."""
    if not first_seen_ts:
        return ""
    now = now or datetime.datetime.now()
    start = datetime.datetime.fromtimestamp(first_seen_ts)
    if start > now:
        return "0 дней"

    years = now.year - start.year
    months = now.month - start.month
    days = now.day - start.day
    if days < 0:
        months -= 1
    if months < 0:
        years -= 1
        months += 12

    parts: list[str] = []
    if years > 0:
        parts.append(
            f"{years} {_plural(years, 'год', 'года', 'лет')}"
        )
    if months > 0:
        parts.append(
            f"{months} {_plural(months, 'месяц', 'месяца', 'месяцев')}"
        )
    if not parts:
        delta = now - start
        d = max(0, delta.days)
        if d >= 7:
            w = d // 7
            parts.append(f"{w} {_plural(w, 'неделя', 'недели', 'недель')}")
        elif d > 0:
            parts.append(f"{d} {_plural(d, 'день', 'дня', 'дней')}")
        else:
            parts.append("менее суток")
    return " ".join(parts)
