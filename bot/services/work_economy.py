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

BASE_RATE = 100.0
RATE_MIN = 60.0
RATE_MAX = 200.0
CASINO_BUY_COST = 1_000_000_000
CASINO_STAKE_COST = 300_000_000
CASINO_OWNER_PCT = 10
CASINO_STAKE_PCT = 3
FORBES_COST = 25_000
CUSTOM_BIZ_COST = 50_000_000
# Ограбление казны: КД 6 часов, сумма 5.000–150.000
ROBBERY_COOLDOWN = 6 * 3600
ROBBERY_MIN = 5_000
ROBBERY_MAX = 150_000
INITIAL_TREASURY = 1_000_000

# Множители выигрыша: x1 (возврат ставки) … x30 (редкий джекпот)
WIN_MULTIPLIERS = [
    (1.0, 34),   # возврат ставки
    (1.5, 26),
    (2.0, 18),
    (3.0, 12),
    (4.0, 8),
    (30.0, 2),   # редкий джекпот
]
# Множители проигрыша: x0 (теряет всё), x0.2, x0.5
LOSS_MULTIPLIERS = [
    (0.0, 30),   # теряет всё
    (0.2, 40),
    (0.5, 30),
]
WIN_CHANCE = 0.32

# Гарантированная победа: если игрок много проиграл — рано или поздно
# выпадает гарант x4. Частота рандомная и зависит от суммы ставок/проигрышей.
GUARANTEE_MULT = 4.0
GUARANTEE_MIN_STREAK = 2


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
    rate = float(meta.get("exchange_rate") or BASE_RATE)
    return max(RATE_MIN, min(RATE_MAX, rate))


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
    loss_streak = int(player.get("casino_loss_streak") or 0)

    # Гарант: чем дольше и больше игрок проигрывает, тем выше шанс форс-победы x4.
    # Частота рандомная и зависит от суммы ставок и накопленного минуса.
    net_lost = max(
        0,
        int(player.get("casino_total_lost") or 0) - int(player.get("casino_total_won") or 0),
    )
    guarantee_p = 0.0
    if loss_streak >= GUARANTEE_MIN_STREAK:
        guarantee_p = min(
            0.85,
            0.12 * (loss_streak - GUARANTEE_MIN_STREAK + 1)
            + (net_lost / (bet * 20 + 1)) * 0.10,
        )
    guaranteed = guarantee_p > 0 and random.random() < guarantee_p

    tax = 0
    net_payout = 0
    loss = 0
    mult = 0.0

    if guaranteed:
        win_roll = True
    else:
        win_roll = random.random() < WIN_CHANCE

    if win_roll:
        mult = GUARANTEE_MULT if guaranteed else _weighted_choice(WIN_MULTIPLIERS)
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
            loss = bet          # x0 — теряет всё
        else:
            loss = int(bet * mult)  # x0.2 → 20%, x0.5 → 50%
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


async def tick_exchange_rates(bot) -> None:
    """Игровой динамический курс $ (60–200 ₽).

    Курс полностью игровой (без внешнего API): случайное блуждание с трендом,
    периодические «заморозки» (курс временно держится) и редкие резкие
    спады/подъёмы. Обновление не чаще раза в ~10 минут.
    """
    from bot.services.chat_approvals import all_chat_ids

    now = time.time()

    for chat_id in all_chat_ids():
        meta = await db.get_work_chat_meta(chat_id)
        rate = float(meta.get("exchange_rate") or BASE_RATE)
        last_tick = float(meta.get("last_rate_tick") or 0)
        trend = int(meta.get("rate_trend") or 0)
        vol = float(meta.get("rate_volatility") or 0.5)
        history = meta.get("rate_history", "")
        frozen_until = float(meta.get("rate_frozen_until") or 0)

        if now - last_tick < 600:
            continue

        # Заморозка: курс держится, пока не истечёт срок.
        if frozen_until and now < frozen_until:
            await db.set_work_exchange_rate(
                chat_id, rate, trend=trend, volatility=vol,
                history=history, frozen_until=frozen_until,
            )
            continue

        event = False
        roll = random.random()
        if roll < 0.05:
            # Резкий скачок (спайк) вверх или вниз.
            spike = random.uniform(0.15, 0.35)
            direction = 1 if random.random() < 0.5 else -1
            rate = rate * (1 + direction * spike)
            trend = max(-3, min(3, trend + direction))
            event = True
        elif roll < 0.10:
            # Заморозка курса на 1–4 часа.
            frozen_until = now + random.randint(1, 4) * 3600
        else:
            # Обычное блуждание с трендом.
            if random.random() < 0.15:
                trend += random.randint(-1, 1)
                trend = max(-3, min(3, trend))
            vol = max(0.2, min(2.5, vol + random.uniform(-0.05, 0.05)))
            drift = trend * vol * 0.6
            noise = random.gauss(0, vol) * 1.5
            rate = rate + drift + noise

        rate = max(RATE_MIN, min(RATE_MAX, rate))
        # У границ разворачиваем тренд, чтобы курс не «залипал».
        if rate <= RATE_MIN + 1:
            trend = abs(trend) or 1
        elif rate >= RATE_MAX - 1:
            trend = -(abs(trend) or 1)

        history_parts = (history or "").split(",")
        history_parts.append(f"{int(now)}:{rate:.2f}")
        while len(history_parts) > 120:
            history_parts.pop(0)
        history = ",".join(p for p in history_parts if p)

        await db.set_work_exchange_rate(
            chat_id, rate, event=event, trend=trend, volatility=vol,
            history=history, frozen_until=frozen_until,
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
