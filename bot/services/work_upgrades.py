"""Улучшения мини-игры «Р» — цены, лимиты, расчёты."""

from __future__ import annotations

import json
from typing import Any

WORK_INCOME_PRICES = [
    1_000_000,
    35_000_000,
    80_000_000,
    150_000_000,
    300_000_000,
    500_000_000,
]
BIZ_SLOT_PRICES = [25_000_000, 500_000_000]
WORK_CD_REDUCE_PRICE = 5_000_000
WORK_CD_REDUCE_SEC = 30 * 60
CASINO_NO_LIMIT_PRICE = 1_000_000
ILLEGAL_STEALTH_PRICES = [500_000, 2_000_000, 5_000_000]
ILLEGAL_CD_BASE = 500_000
ILLEGAL_CD_STEP = 750_000

from bot.services.economy_taxes import CASINO_WIN_TAX_PCT, WORK_TAX_PCT
BASE_CATCH_PCT = 30
STEALTH_REDUCE_PCT = 5
MIN_CATCH_PCT = 15


def default_upgrades() -> dict[str, Any]:
    return {
        "work_income_lvl": 0,
        "work_cd_reduces": 0,
        "illegal_stealth": 0,
        "illegal_cd_reduces": 0,
        "casino_no_limit": False,
    }


def parse_upgrades(raw: str | None) -> dict[str, Any]:
    out = default_upgrades()
    if not raw:
        return out
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            out.update(data)
    except (json.JSONDecodeError, TypeError):
        pass
    return out


def illegal_cd_price(current_lvl: int) -> int:
    return ILLEGAL_CD_BASE + current_lvl * ILLEGAL_CD_STEP


def effective_work_cd_sec(job_level: int, work_cd_reduces: int) -> int:
    base = 24 * 3600 - job_level * 3600 - work_cd_reduces * WORK_CD_REDUCE_SEC
    return max(3600, base)


def work_income_multiplier(upgrades: dict[str, Any]) -> float:
    lvl = int(upgrades.get("work_income_lvl") or 0)
    return 1.0 + lvl * 0.05


def catch_chance_pct(upgrades: dict[str, Any]) -> int:
    stealth = int(upgrades.get("illegal_stealth") or 0)
    return max(MIN_CATCH_PCT, BASE_CATCH_PCT - stealth * STEALTH_REDUCE_PCT)


def robbery_cd_sec(base_cd: int, illegal_cd_reduces: int) -> int:
    return max(3600, base_cd - illegal_cd_reduces * 3600)


def apply_work_tax(gross: int) -> tuple[int, int]:
    tax = int(gross * WORK_TAX_PCT / 100)
    return gross - tax, tax


def apply_casino_win_tax(payout: int, bet: int) -> tuple[int, int]:
    from bot.services.economy_taxes import casino_win_tax

    net_win = max(0, payout - bet)
    tax = casino_win_tax(net_win)
    return payout - tax, tax
