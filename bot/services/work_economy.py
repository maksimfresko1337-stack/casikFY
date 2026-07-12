"""Валюта, казино, курс $ для мини-игры «Р»."""

from __future__ import annotations

import random
import time

from bot import database as db
from bot.services.economy_taxes import (
    CASINO_GAME_COOLDOWN_SEC,
    CASINO_MAX_GAMES_DAY,
    CASINO_WIN_TAX_DISPLAY_PCT,
    GOVERNMENT_JOB_LEVEL,
    POOR_BONUS_AMOUNT,
    POOR_BONUS_COOLDOWN_SEC,
    POOR_BONUS_MAX_BALANCE,
    WEALTH_TAX_AMOUNT,
    WEALTH_TAX_INTERVAL_SEC,
    WEALTH_TAX_MIN_BALANCE,
    WEALTH_TAX_MIN_TREASURY,
    casino_win_tax,
    purchase_to_treasury,
)
from bot.services.work_game import fmt_money, fmt_usd

BASE_RATE = 90.0
CASINO_BUY_COST = 1_000_000_000
CASINO_STAKE_COST = 300_000_000
CASINO_OWNER_PCT = 10
CASINO_STAKE_PCT = 3
FORBES_COST = 25_000
CUSTOM_BIZ_COST = 50_000_000
ROBBERY_COOLDOWN = 7 * 86400
ROBBERY_MIN = 15_000
ROBBERY_MAX = 60_000
INITIAL_TREASURY = 1_000_000

# Реалистичные шансы: частые проигрыши, редкие крупные выигрыши
WIN_MULTIPLIERS = [
    (1.2, 28),
    (1.5, 18),
    (2.0, 10),
    (2.5, 5),
    (5.0, 2),
    (30.0, 1),
]
LOSS_MULTIPLIERS = [
    (1.0, 45),
    (0.5, 35),
    (0.0, 20),
]
WIN_CHANCE = 0.28


def _weighted_choice(options: list[tuple[float, int]]) -> float:
    total = sum(w for _, w in options)
    r = random.randint(1, total)
    acc = 0
    for mult, w in options:
        acc += w
        if r <= acc:
            return mult
    return options[-1][0]


async def add_purchase_tax(chat_id: int, amount: int) -> None:
    """100% покупки → казна."""
    treasury_share = purchase_to_treasury(amount)
    if treasury_share:
        await db.work_add_treasury(chat_id, treasury_share)


def fmt_rate(rate: float) -> str:
    return f"{rate:.2f} ₽/$"


def usd_display(cents: int) -> str:
    return fmt_usd(cents / 100)


def calc_profit(player: dict, rate: float) -> tuple[int, int, int]:
    usd_cents = int(player.get("usd_cents") or 0)
    rub_spent = int(player.get("rub_spent_on_usd") or 0)
    if usd_cents <= 0:
        return 0, 0, 0
    usd_whole = usd_cents / 100
    current_value = int(usd_whole * rate)
    avg_buy = rub_spent / usd_whole if usd_whole else 0
    profit = int(current_value - rub_spent)
    return current_value, int(avg_buy), profit


async def get_rate(chat_id: int) -> float:
    meta = await db.get_work_chat_meta(chat_id)
    return float(meta.get("exchange_rate") or BASE_RATE)


async def distribute_casino_loss(chat_id: int, loser_id: int, loss: int) -> int:
    if loss <= 0:
        return 0
    owner = await db.get_casino_owner(chat_id)
    if owner:
        from bot.services.casino_ownership import on_player_loss

        await on_player_loss(chat_id, loss)
    else:
        await db.work_add_treasury(chat_id, loss)
    await db.work_casino_meta_add(chat_id, total_lost=loss)
    return loss


async def play_casino(chat_id: int, user_id: int, bet: int) -> tuple[str, int] | str:
    player = await db.ensure_work_player(chat_id, user_id)
    balance = int(player.get("balance") or 0)
    if bet <= 0:
        return "Укажите сумму ставки."
    if bet > balance:
        return f"Недостаточно средств. Баланс: {fmt_money(balance)}."

    from bot.services.work_upgrades import parse_upgrades

    upgrades = parse_upgrades(player.get("upgrades_json"))
    no_limit = bool(upgrades.get("casino_no_limit"))

    day_key = time.strftime("%Y-%m-%d")
    games = int(player.get("casino_games_day") or 0)
    if player.get("casino_day_key") != day_key:
        games = 0
    if not no_limit and games >= CASINO_MAX_GAMES_DAY:
        return "Лимит: 6 игр в день."

    last = player.get("casino_last_game")
    if last and time.time() - float(last) < CASINO_GAME_COOLDOWN_SEC:
        left = int(CASINO_GAME_COOLDOWN_SEC - (time.time() - float(last)))
        return f"Подождите {left} сек. между играми."

    prev_wins = int(player.get("casino_wins") or 0)
    prev_losses = int(player.get("casino_losses") or 0)

    win_roll = random.random() < WIN_CHANCE
    tax = 0
    net_payout = 0
    loss = 0
    mult = 0.0

    if win_roll:
        mult = _weighted_choice(WIN_MULTIPLIERS)
        payout = int(bet * mult)
        net_win = max(0, payout - bet)
        tax = casino_win_tax(net_win)
        net_to_player = payout - tax
        delta = net_to_player - bet
        result = "выигрыш"
        owner = await db.get_casino_owner(chat_id)
        if owner:
            from bot.services.casino_ownership import pay_player_win

            if not await pay_player_win(chat_id, net_to_player):
                return "Казино временно не может выплатить выигрыш. Попробуйте позже."
        await db.work_add_treasury(chat_id, payout)
        await db.work_casino_meta_add(chat_id, total_won=payout)
        await db.work_update_player_fields(
            chat_id,
            user_id,
            casino_total_won=int(player.get("casino_total_won") or 0) + payout,
        )
    else:
        mult = _weighted_choice(LOSS_MULTIPLIERS)
        if mult == 0.0:
            loss = bet
        elif mult == 1.0:
            loss = bet
        else:
            loss = int(bet * mult)
        await distribute_casino_loss(chat_id, user_id, loss)
        delta = -loss
        result = "проигрыш"
        await db.work_update_player_fields(
            chat_id,
            user_id,
            casino_total_lost=int(player.get("casino_total_lost") or 0) + loss,
        )

    await db.work_adjust_balance(chat_id, user_id, delta)
    await db.work_casino_record(chat_id, user_id, won=win_roll, day_key=day_key, bet=bet)
    from bot.services.work_exp import add_exp_silent

    if win_roll:
        new_wins = prev_wins + 1
        if new_wins % 3 == 0:
            await add_exp_silent(chat_id, user_id, 1)
    else:
        new_losses = prev_losses + 1
        if new_losses % 5 == 0:
            await add_exp_silent(chat_id, user_id, 1)

    if win_roll:
        tax_line = (
            f"\n<i>Вы выиграли <b>{fmt_money(payout)}</b>, "
            f"{CASINO_WIN_TAX_DISPLAY_PCT}% (<b>{fmt_money(tax)}</b>) ушло в казну.</i>"
            if tax
            else ""
        )
        text = (
            f"🎰 <b>Казино — {result}</b>\n"
            f"Ставка: <b>{fmt_money(bet)}</b> → на счёт <b>{fmt_money(net_to_player)}</b> "
            f"(×{mult:g}){tax_line}"
        )
        return text, delta
    text = (
        f"🎰 <b>Казино — {result}</b>\n"
        f"Ставка: <b>{fmt_money(bet)}</b> → потеряно <b>{fmt_money(loss)}</b> (×{mult:g})"
    )
    return text, delta


def next_win_chance_display() -> str:
    return f"{int(WIN_CHANCE * 100)}%"


async def casino_stats_text(chat_id: int, user_id: int) -> str:
    player = await db.ensure_work_player(chat_id, user_id)
    meta = await db.get_work_chat_meta(chat_id)
    won = int(player.get("casino_total_won") or 0)
    lost = int(player.get("casino_total_lost") or 0)
    max_bet = int(player.get("casino_max_bet") or 0)
    min_bet = int(player.get("casino_min_bet") or 0)
    if min_bet == 0:
        min_bet = int(player.get("casino_last_bet") or 0)
    treasury_won = int(meta.get("casino_total_won") or 0)
    treasury_lost = int(meta.get("casino_total_lost") or 0)
    owner = meta.get("casino_owner_id")
    casino_bal = int(meta.get("casino_balance") or 0)
    share_earned = int(player.get("casino_share_earnings") or 0)
    lines = [
        f"🎰 <b>Статистика казино</b>\n\n"
        f"<b>Ваши игры</b>\n"
        f"· Выиграно: <b>{fmt_money(won)}</b>\n"
        f"· Проиграно: <b>{fmt_money(lost)}</b>\n"
        f"· Макс. ставка: <b>{fmt_money(max_bet)}</b>\n"
        f"· Мин. ставка: <b>{fmt_money(min_bet) if min_bet else '—'}</b>\n\n"
        f"<b>Казино чата</b>\n"
        f"· Выплачено игрокам: <b>{fmt_money(treasury_won)}</b>\n"
        f"· Получено от проигрышей: <b>{fmt_money(treasury_lost)}</b>\n"
    ]
    if owner == user_id:
        lines.append(f"· Баланс казино: <b>{fmt_money(casino_bal)}</b>\n")
    elif share_earned:
        lines.append(f"· Накоплено с доли: <b>{fmt_money(share_earned)}</b>\n")
    lines.append(f"\n<i>Шанс на победу в следующей игре: ~{next_win_chance_display()}</i>")
    return "".join(lines)


async def _fetch_usd_rub_rate() -> float | None:
    """Курс USD/RUB (CoinGecko tether proxy или open.er-api.com)."""
    import aiohttp

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                "https://open.er-api.com/v6/latest/USD",
                timeout=aiohttp.ClientTimeout(total=12),
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    rub = float(data.get("rates", {}).get("RUB", 0))
                    if rub > 0:
                        return rub
    except Exception:
        pass
    return None


async def tick_exchange_rates(bot) -> None:
    """Динамический курс $ — обновление из API каждые 10 минут."""
    from bot.services.chat_approvals import all_chat_ids

    now = time.time()
    api_rate = await _fetch_usd_rub_rate()
    base = api_rate if api_rate else BASE_RATE

    for chat_id in all_chat_ids():
        meta = await db.get_work_chat_meta(chat_id)
        rate = float(meta.get("exchange_rate") or BASE_RATE)
        last_tick = float(meta.get("last_rate_tick") or 0)
        trend = int(meta.get("rate_trend") or 0)
        vol = float(meta.get("rate_volatility") or 0.5)
        history = meta.get("rate_history", "")

        if now - last_tick >= 600:
            if api_rate:
                rate = max(30.0, min(200.0, api_rate + random.gauss(0, 0.8)))
            else:
                if random.random() < 0.08:
                    trend += random.randint(-1, 1)
                    trend = max(-3, min(3, trend))
                vol = max(0.1, min(2.0, vol + random.uniform(-0.02, 0.02)))
                drift = trend * vol * 0.08
                noise = random.gauss(0, vol * 0.015) * BASE_RATE
                rate = max(30.0, min(200.0, rate + drift + noise))
            history_parts = (history or "").split(",")
            history_parts.append(f"{int(now)}:{rate:.2f}")
            while len(history_parts) > 120:
                history_parts.pop(0)
            history = ",".join(history_parts)
            await db.set_work_exchange_rate(
                chat_id, rate, event=False, trend=trend, volatility=vol, history=history
            )
            continue

        last_event = meta.get("last_rate_event")
        if last_event and now - float(last_event) < 7200:
            continue
        if random.random() > 0.04:
            continue
        event_mult = random.uniform(0.92, 1.08)
        rate = max(30.0, min(200.0, rate * event_mult))
        trend = trend + (1 if event_mult > 1 else -1)
        await db.set_work_exchange_rate(
            chat_id, rate, event=True, trend=trend, volatility=vol, history=history
        )


async def tick_treasury_policies(bot) -> None:
    """Бонус бедным и налог на богатых."""
    from bot.services.chat_approvals import all_chat_ids

    now = time.time()
    for chat_id in all_chat_ids():
        treasury = await db.get_work_treasury(chat_id)
        if treasury < WEALTH_TAX_MIN_TREASURY:
            rich = await db.work_players_above_balance(chat_id, WEALTH_TAX_MIN_BALANCE)
            for p in rich:
                uid = p["user_id"]
                last = float(p.get("wealth_tax_at") or 0)
                if last and now - last < WEALTH_TAX_INTERVAL_SEC:
                    continue
                if await db.work_adjust_balance(chat_id, uid, -WEALTH_TAX_AMOUNT):
                    await db.work_add_treasury(chat_id, WEALTH_TAX_AMOUNT)
                    await db.work_update_player_fields(chat_id, uid, wealth_tax_at=now)
                    try:
                        await bot.send_message(
                            uid,
                            f"Сбор в казну чата: <b>{fmt_money(WEALTH_TAX_AMOUNT)}</b>",
                            parse_mode="HTML",
                        )
                    except Exception:
                        pass

        if treasury >= POOR_BONUS_AMOUNT:
            poor = await db.work_players_poor_bonus_eligible(
                chat_id, POOR_BONUS_MAX_BALANCE, POOR_BONUS_COOLDOWN_SEC, now
            )
            for p in poor:
                uid = p["user_id"]
                if not await db.work_player_has_worked(chat_id, uid):
                    continue
                if await db.work_rob_from_treasury(chat_id, uid, POOR_BONUS_AMOUNT):
                    await db.work_update_player_fields(
                        chat_id, uid, poor_bonus_at=now
                    )
                    try:
                        await bot.send_message(
                            uid,
                            f"Социальная выплата из казны: <b>{fmt_money(POOR_BONUS_AMOUNT)}</b>",
                            parse_mode="HTML",
                        )
                    except Exception:
                        pass


def is_government_job(job_level: int) -> bool:
    return job_level == GOVERNMENT_JOB_LEVEL


async def get_rate_history(chat_id: int, limit: int = 20) -> list[tuple[float, float]]:
    meta = await db.get_work_chat_meta(chat_id)
    history = meta.get("rate_history", "")
    if not history:
        now = time.time()
        rate = float(meta.get("exchange_rate") or BASE_RATE)
        return [(now - i * 3600, rate) for i in range(limit)]
    out = []
    for part in history.split(",")[-limit:]:
        if not part:
            continue
        try:
            ts, val = part.split(":")
            out.append((float(ts), float(val)))
        except ValueError:
            continue
    return out
