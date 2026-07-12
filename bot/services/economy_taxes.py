"""
Настройка налогов и отчислений мини-игры «Р».

Реально снимаются с баланса игрока — только перечисленные в REAL_TAXES.
Остальное — отображение / перенаправление 100% в казну без списания «налога» с игрока.
"""

from __future__ import annotations

# --- Реально снимается с игрока ---
CASINO_WIN_TAX_PCT = 15  # % от чистого выигрыша (payout - bet)

# --- Устаревшие «налоги» (не применяются, тексты убраны) ---
WORK_TAX_PCT = 0
PURCHASE_TAX_PCT = 0  # вместо этого 100% покупки уходит в казну

# --- В казну ---
PURCHASE_TO_TREASURY_PCT = 50  # 50% покупки → казна (без уведомления игроку)
CASINO_LOSS_TO_TREASURY_PCT = 100
CASINO_WIN_TAX_DISPLAY_PCT = 15  # отображается как % от выигрыша в казну

# --- Казино ---
CASINO_GAME_COOLDOWN_SEC = 3
CASINO_MAX_GAMES_DAY = 6

# --- Налог на богатых (раз в 14 дней, если казна < 500k) ---
WEALTH_TAX_MIN_TREASURY = 500_000
WEALTH_TAX_MIN_BALANCE = 1_000_000
WEALTH_TAX_AMOUNT = 250_000
WEALTH_TAX_INTERVAL_SEC = 14 * 86400

# --- Бонус бедным из казны ---
POOR_BONUS_MAX_BALANCE = 50_000
POOR_BONUS_AMOUNT = 45_000
POOR_BONUS_COOLDOWN_SEC = 2 * 86400

# --- PvP ограбление (ограбление человека) ---
PVP_ROBBERY_PCT = 10          # крадёт 10% от баланса жертвы
PVP_ROBBERY_CAP = 100_000     # максимум за одно ограбление
PVP_ROBBERY_COOLDOWN_SEC = 7 * 86400   # КД грабителя — 7 дней
PVP_VICTIM_COOLDOWN_SEC = 5 * 86400    # иммунитет жертвы — 5 дней

# --- Гос. работа (уровень 1) — выплата из казны ---
GOVERNMENT_JOB_LEVEL = 1


def purchase_to_treasury(amount: int) -> int:
    if amount <= 0:
        return 0
    return int(amount * PURCHASE_TO_TREASURY_PCT / 100)


def casino_win_tax(net_win: int) -> int:
    """Налог с чистого выигрыша (не со всей выплаты)."""
    if net_win <= 0:
        return 0
    return int(net_win * CASINO_WIN_TAX_PCT / 100)
