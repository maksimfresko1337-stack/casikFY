"""Московское время (MSK, UTC+3) для отображения и ключей дат."""

from __future__ import annotations

import datetime as dt
import time
from zoneinfo import ZoneInfo

MSK = ZoneInfo("Europe/Moscow")
DEFAULT_TZ_NAME = "Europe/Moscow"
PERMANENT_YEARS = 100
PERMANENT_SECONDS = PERMANENT_YEARS * 365 * 86400


def resolve_tz(name: str | None) -> ZoneInfo:
    if not name:
        return MSK
    try:
        return ZoneInfo(name)
    except Exception:
        return MSK


def is_valid_tz_name(name: str) -> bool:
    name = (name or "").strip()
    if not name:
        return False
    try:
        ZoneInfo(name)
        return True
    except Exception:
        return False


async def get_bot_timezone_name() -> str:
    from bot import db_admin as dba

    return await dba.get_bot_setting("bot_timezone", DEFAULT_TZ_NAME) or DEFAULT_TZ_NAME


async def get_bot_tz() -> ZoneInfo:
    return resolve_tz(await get_bot_timezone_name())


def tz_label(name: str) -> str:
    if name == "Europe/Moscow":
        return "MSK"
    return name.split("/")[-1] if "/" in name else name


def msk_now() -> dt.datetime:
    return dt.datetime.now(tz=MSK)


async def bot_now() -> dt.datetime:
    tz = await get_bot_tz()
    return dt.datetime.now(tz=tz)


def ts_to_msk(ts: float) -> dt.datetime:
    return dt.datetime.fromtimestamp(ts, tz=MSK)


async def ts_to_bot(ts: float) -> dt.datetime:
    tz = await get_bot_tz()
    return dt.datetime.fromtimestamp(ts, tz=tz)


def format_msk_datetime(ts: float | dt.datetime | None) -> str:
    return format_datetime(ts, MSK, "MSK")


async def format_bot_datetime(ts: float | dt.datetime | None) -> str:
    tz_name = await get_bot_timezone_name()
    tz = resolve_tz(tz_name)
    return format_datetime(ts, tz, tz_label(tz_name))


def format_datetime(
    ts: float | dt.datetime | None,
    tz: ZoneInfo,
    label: str,
) -> str:
    if ts is None:
        return "—"
    if isinstance(ts, dt.datetime):
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=tz)
        else:
            ts = ts.astimezone(tz)
    else:
        years_ahead = (ts - time.time()) / (365 * 86400)
        if years_ahead > 100:
            return "пожизненно"
        ts = dt.datetime.fromtimestamp(ts, tz=tz)
    return f"{ts.strftime('%d.%m.%Y %H:%M')} ({label})"


def day_key_msk(ts: float | None = None) -> str:
    return ts_to_msk(ts or time.time()).strftime("%Y-%m-%d")


def permanent_until_ts(from_ts: float | None = None) -> float:
    base = from_ts or time.time()
    return base + PERMANENT_SECONDS
