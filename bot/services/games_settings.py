"""Настройки мини-игр Лин и Р в чате."""

from bot.services.settings_defaults import default_settings

GAME_MAINTENANCE = (
    "🔧 Мини-игра временно на техническом обслуживании. "
    "Попробуйте позже."
)


def _games(settings: dict) -> dict:
    base = default_settings().get("games", {})
    g = settings.get("games") or {}
    merged = {**base, **g}
    merged.setdefault("lin_promocodes", {})
    merged.setdefault("work_promocodes", {})
    return merged


def lin_enabled(settings: dict) -> bool:
    return bool(_games(settings).get("lin_enabled", True))


def lin_display_name(settings: dict) -> str:
    from bot.services.chat_settings_helpers import lin_game_name

    return lin_game_name(settings)


def _lin_aliases(settings: dict) -> set[str]:
    name = lin_display_name(settings).lower()
    aliases = {name}
    if name != "лин":
        aliases.add("лин")
    return aliases


def matches_lin_cmd(low: str, settings: dict, suffix: str = "") -> bool:
    low = (low or "").strip()
    for alias in _lin_aliases(settings):
        if suffix:
            if low == f"{alias} {suffix}":
                return True
        elif low == alias:
            return True
    return False


def lin_cmd_starts_with(low: str, settings: dict, suffix: str) -> bool:
    low = (low or "").strip()
    for alias in _lin_aliases(settings):
        if low.startswith(f"{alias} {suffix}"):
            return True
    return False


def work_enabled(settings: dict) -> bool:
    return bool(_games(settings).get("work_enabled", True))
