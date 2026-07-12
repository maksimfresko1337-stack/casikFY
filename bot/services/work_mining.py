"""Майнинг биткоинов в мини-игре «Р»."""

from __future__ import annotations

import json
import random
import time
from typing import Any

import aiohttp

from bot import database as db
from bot.services.work_economy import fmt_money

MINING_EQUIPMENT = [
    {"key": "gpus", "name": "6 видеокарт", "cost": 600_000},
    {"key": "psu", "name": "Блок питания", "cost": 50_000},
    {"key": "soft", "name": "Софт", "cost": 95_000},
    {"key": "cooling", "name": "Охлаждение", "cost": 67_000},
]

MINING_BASE_RATE_BTC = 0.1
MINING_UPGRADE_BASE_COST = 800_000
MINING_UPGRADE_MULTIPLIER = 1.5
MAX_MINING_UPGRADES = 10

_BTC_CACHE: tuple[float, float] | None = None
_BTC_CACHE_TS = 0.0
BTC_CACHE_TTL = 120


def _default_mining() -> dict[str, Any]:
    return {
        "gpus": False,
        "psu": False,
        "soft": False,
        "cooling": False,
        "mining_btc_cents": 0,
        "pending_btc_cents": 0,
        "last_mine_ts": 0,
        "upgrade_level": 0,
    }


def _parse_mining(raw: str | None) -> dict[str, Any]:
    if not raw:
        return _default_mining()
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            out = _default_mining()
            out.update(data)
            return out
    except (json.JSONDecodeError, TypeError):
        pass
    return _default_mining()


def _serialize_mining(data: dict[str, Any]) -> str:
    return json.dumps(data)


def mining_equipped(data: dict[str, Any]) -> bool:
    return all(data.get(k) for k in ("gpus", "psu", "soft", "cooling"))


def mining_hourly_btc(data: dict[str, Any]) -> float:
    if not mining_equipped(data):
        return 0.0
    lvl = int(data.get("upgrade_level") or 0)
    return MINING_BASE_RATE_BTC * (1.0 + lvl * 0.5)


def mining_upgrade_cost(level: int) -> int:
    return int(MINING_UPGRADE_BASE_COST * (MINING_UPGRADE_MULTIPLIER ** level))


async def get_btc_usd_rate() -> float:
    global _BTC_CACHE, _BTC_CACHE_TS
    now = time.time()
    if _BTC_CACHE and now - _BTC_CACHE_TS < BTC_CACHE_TTL:
        return _BTC_CACHE[0]
    rate = 100_000.0
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd",
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    rate = float(data.get("bitcoin", {}).get("usd", rate))
    except Exception:
        pass
    _BTC_CACHE = (rate, now)
    _BTC_CACHE_TS = now
    return rate


def fmt_btc(cents: int) -> str:
    whole = cents // 100
    frac = cents % 100
    return f"{whole}.{frac:02d} BTC"


async def ensure_mining_fields(chat_id: int, user_id: int) -> dict[str, Any]:
    player = await db.ensure_work_player(chat_id, user_id)
    m_json = player.get("mining_json") or ""
    data = _parse_mining(m_json)
    if data != _parse_mining(_serialize_mining(data)):
        data = _default_mining()
    return data


async def save_mining_fields(chat_id: int, user_id: int, data: dict[str, Any]) -> None:
    await db.work_update_player_fields(
        chat_id, user_id, mining_json=_serialize_mining(data)
    )


async def mine_tick(chat_id: int, user_id: int) -> dict[str, Any]:
    data = await ensure_mining_fields(chat_id, user_id)
    now = time.time()
    last = float(data.get("last_mine_ts") or 0)
    if not mining_equipped(data):
        return data
    if now - last >= 3600:
        earned_btc = mining_hourly_btc(data)
        data["pending_btc_cents"] = int(data.get("pending_btc_cents") or 0) + int(earned_btc * 100)
        data["last_mine_ts"] = now
        await save_mining_fields(chat_id, user_id, data)
    return data


async def buy_mining_equipment(chat_id: int, user_id: int, key: str) -> tuple[bool, str]:
    data = await ensure_mining_fields(chat_id, user_id)
    if data.get(key):
        return False, "Уже куплено."
    item = next((x for x in MINING_EQUIPMENT if x["key"] == key), None)
    if not item:
        return False, "Неизвестная деталь."
    player = await db.get_work_player(chat_id, user_id)
    balance = int(player.get("balance") or 0)
    if balance < item["cost"]:
        return False, f"Нужно {fmt_money(item['cost'])}, у вас {fmt_money(balance)}."
    ok = await db.work_adjust_balance(chat_id, user_id, -item["cost"])
    if not ok:
        return False, "Не удалось списать."
    tax = int(item["cost"] * 5 / 100)
    if tax:
        await db.work_add_treasury(chat_id, tax)
    data[key] = True
    await save_mining_fields(chat_id, user_id, data)
    return True, f"Куплено: {item['name']}"


async def upgrade_mining(chat_id: int, user_id: int) -> tuple[bool, str]:
    data = await ensure_mining_fields(chat_id, user_id)
    if not mining_equipped(data):
        return False, "Сначала купите все детали."
    lvl = int(data.get("upgrade_level") or 0)
    if lvl >= MAX_MINING_UPGRADES:
        return False, "Достигнут максимум улучшений."
    cost = mining_upgrade_cost(lvl)
    player = await db.get_work_player(chat_id, user_id)
    balance = int(player.get("balance") or 0)
    if balance < cost:
        return False, f"Нужно {fmt_money(cost)}, у вас {fmt_money(balance)}."
    ok = await db.work_adjust_balance(chat_id, user_id, -cost)
    if not ok:
        return False, "Не удалось списать."
    tax = int(cost * 5 / 100)
    if tax:
        await db.work_add_treasury(chat_id, tax)
    data["upgrade_level"] = lvl + 1
    await save_mining_fields(chat_id, user_id, data)
    return True, f"Ферма улучшена до {lvl + 1} уровня."


async def withdraw_mining(chat_id: int, user_id: int) -> tuple[bool, str]:
    data = await ensure_mining_fields(chat_id, user_id)
    pending = int(data.get("pending_btc_cents") or 0)
    if pending <= 0:
        return False, "Нет накопленных BTC для вывода."
    if random.random() < 0.5:
        data["mining_btc_cents"] = int(data.get("mining_btc_cents") or 0) + pending
        data["pending_btc_cents"] = 0
        await save_mining_fields(chat_id, user_id, data)
        return True, f"Отмыв успешен! Получено {fmt_btc(pending)}."
    lost = pending
    data["pending_btc_cents"] = 0
    await save_mining_fields(chat_id, user_id, data)
    player = await db.get_work_player(chat_id, user_id)
    balance = int(player.get("balance") or 0)
    fine = int(balance * 0.15)
    if fine > 0:
        await db.work_adjust_balance(chat_id, user_id, -fine)
        await db.work_add_treasury(chat_id, fine)
    return False, f"Отмыв провалился! Потеряно {fmt_btc(lost)}. Штраф {fmt_money(fine)} → казна."
