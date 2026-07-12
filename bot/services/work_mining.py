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

# --- Игровой курс биткоина ---
# Цена за 0.10 BTC: 30.000–60.000 ₽ → за 1 BTC: 300.000–600.000 ₽.
BTC_UNIT_MIN_RUB = 30_000
BTC_UNIT_MAX_RUB = 60_000
BTC_GAME_RUB_KEY = "btc_game_rub_per_btc"     # цена за целый 1 BTC
BTC_GAME_TS_KEY = "btc_game_rate_ts"
BTC_GAME_PERIOD_SEC = 24 * 3600                # курс меняется раз в сутки


async def get_btc_rub_rate() -> float:
    """Игровой курс 1 BTC в рублях. Меняется раз в 24 часа.

    Хранит цену за 0.10 BTC в диапазоне 30.000–60.000 ₽, а возвращает цену
    за целый 1 BTC (×10), т.е. 300.000–600.000 ₽.
    """
    now = time.time()
    rate = await db.get_runtime_ts(BTC_GAME_RUB_KEY)
    ts = await db.get_runtime_ts(BTC_GAME_TS_KEY)
    if rate and ts and now - ts < BTC_GAME_PERIOD_SEC:
        return float(rate)
    unit_price = random.randint(BTC_UNIT_MIN_RUB, BTC_UNIT_MAX_RUB)  # за 0.10 BTC
    rate = float(unit_price * 10)  # за 1 BTC
    await db.set_runtime_ts(BTC_GAME_RUB_KEY, rate)
    await db.set_runtime_ts(BTC_GAME_TS_KEY, now)
    return rate


def fmt_btc_rub(rate_per_btc: float) -> str:
    return fmt_money(int(rate_per_btc))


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
    """Начислить добытые BTC за все прошедшие полные часы.

    Раньше майнинг начислял лишь за один час и сбрасывал таймер, поэтому
    «останавливался на 0.10 BTC». Теперь объём растёт за каждый прошедший час.
    """
    data = await ensure_mining_fields(chat_id, user_id)
    now = time.time()
    last = float(data.get("last_mine_ts") or 0)
    if not mining_equipped(data):
        return data
    if last <= 0:
        # Первый запуск фермы — начинаем отсчёт часов от текущего момента.
        data["last_mine_ts"] = now
        await save_mining_fields(chat_id, user_id, data)
        return data
    hours = int((now - last) // 3600)
    if hours >= 1:
        earned_btc = mining_hourly_btc(data)
        earned_cents = int(earned_btc * 100) * hours
        data["pending_btc_cents"] = int(data.get("pending_btc_cents") or 0) + earned_cents
        # Двигаем таймер ровно на отработанные часы (остаток минут сохраняется).
        data["last_mine_ts"] = last + hours * 3600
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
    # Отмыв денег: 80% успех, 20% провал.
    if random.random() < 0.8:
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
