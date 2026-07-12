"""Казино чата: баланс, доли акционеров, выплаты."""

from __future__ import annotations

import time

from aiogram import Bot

from bot import database as db
from bot.services.work_game import fmt_money

CASINO_INITIAL_BALANCE = 50_000_000
WITHDRAWAL_PENDING_TIMEOUT = 86400
WITHDRAWAL_TREASURY_TOPUP = 1_000_000
TREASURY_TOPUP_THRESHOLD = 300_000_000


async def get_balance(chat_id: int) -> int:
    meta = await db.get_work_chat_meta(chat_id)
    return int(meta.get("casino_balance") or 0)


async def adjust_balance(chat_id: int, delta: int) -> int:
    return await db.casino_adjust_balance(chat_id, delta)


async def distribute_loss_to_stakeholders(chat_id: int, loss: int) -> None:
    """Доля от проигрыша игроков → earnings акционеров."""
    if loss <= 0:
        return
    stakes = await db.get_casino_stakes(chat_id)
    for s in stakes:
        pct = int(s.get("pct") or 0)
        if pct <= 0:
            continue
        share = int(loss * pct / 100)
        if share > 0:
            await db.casino_add_share_earnings(chat_id, s["user_id"], share)


async def on_player_loss(chat_id: int, loss: int) -> None:
    owner = await db.get_casino_owner(chat_id)
    if not owner:
        return
    await adjust_balance(chat_id, loss)
    await distribute_loss_to_stakeholders(chat_id, loss)


async def pay_player_win(chat_id: int, payout: int) -> bool:
    """Списать выплату с баланса казино; при нехватке — из казны."""
    if payout <= 0:
        return True
    bal = await get_balance(chat_id)
    if bal >= payout:
        await adjust_balance(chat_id, -payout)
        return True
    need = payout - bal
    if bal > 0:
        await adjust_balance(chat_id, -bal)
    treasury = await db.get_work_treasury(chat_id)
    if treasury >= need:
        await db.work_add_treasury(chat_id, -need)
        return True
    return False


async def owner_deposit(chat_id: int, owner_id: int, amount: int) -> tuple[bool, str]:
    if amount <= 0:
        return False, "Сумма должна быть больше 0."
    owner = await db.get_casino_owner(chat_id)
    if owner != owner_id:
        return False, "Только владелец казино."
    if not await db.work_adjust_balance(chat_id, owner_id, -amount):
        return False, "Недостаточно средств."
    await adjust_balance(chat_id, amount)
    meta = await db.get_work_chat_meta(chat_id)
    if int(meta.get("casino_withdrawal_pending") or 0) > 0:
        await db.casino_clear_withdrawal_pending(chat_id)
    return True, f"Казино пополнено на {fmt_money(amount)}."


async def owner_withdraw(chat_id: int, owner_id: int, amount: int) -> tuple[bool, str]:
    if amount <= 0:
        return False, "Сумма должна быть больше 0."
    owner = await db.get_casino_owner(chat_id)
    if owner != owner_id:
        return False, "Только владелец казино."
    bal = await get_balance(chat_id)
    if amount > bal:
        return False, f"В казино только {fmt_money(bal)}."
    await adjust_balance(chat_id, -amount)
    if not await db.work_adjust_balance(chat_id, owner_id, amount):
        await adjust_balance(chat_id, amount)
        return False, "Не удалось зачислить на баланс."
    await db.casino_set_withdrawal_pending(chat_id, amount)
    return True, f"Выведено {fmt_money(amount)} на ваш баланс."


async def withdraw_share_earnings(chat_id: int, user_id: int) -> tuple[bool, str]:
    player = await db.get_work_player(chat_id, user_id) or {}
    earned = int(player.get("casino_share_earnings") or 0)
    if earned <= 0:
        return False, "Нет доступных выплат по доле."
    if not await db.casino_withdraw_share_earnings(chat_id, user_id, earned):
        return False, "Не удалось вывести."
    return True, f"Выведено {fmt_money(earned)} с доли казино."


async def mgmt_text(chat_id: int, user_id: int) -> str | None:
    owner = await db.get_casino_owner(chat_id)
    if not owner:
        return None
    meta = await db.get_work_chat_meta(chat_id)
    bal = int(meta.get("casino_balance") or 0)
    total_won = int(meta.get("casino_total_won") or 0)
    total_lost = int(meta.get("casino_total_lost") or 0)
    pending = int(meta.get("casino_withdrawal_pending") or 0)

    if user_id == owner:
        lines = [
            f"🎰 <b>Управление казино</b>",
            f"Баланс казино: <b>{fmt_money(bal)}</b>",
            f"Сумма выигрышей игроков: <b>{fmt_money(total_won)}</b>",
            f"Сумма проигрышей игроков: <b>{fmt_money(total_lost)}</b>",
        ]
        if pending:
            lines.append(f"<i>Ожидает пополнения: {fmt_money(pending)}</i>")
        return "\n".join(lines)

    player = await db.get_work_player(chat_id, user_id) or {}
    earned = int(player.get("casino_share_earnings") or 0)
    stakes = await db.get_casino_stakes(chat_id)
    stake = next((s for s in stakes if s["user_id"] == user_id), None)
    if not stake and earned <= 0:
        return None
    pct = int(stake["pct"]) if stake else 0
    return (
        f"🎰 <b>Ваша доля в казино</b>\n"
        f"Доля: <b>{pct}%</b>\n"
        f"Накоплено с доли: <b>{fmt_money(earned)}</b>"
    )


async def tick_withdrawal_pending(bot: Bot) -> None:
    """Если владелец вывел средства и не пополнил за сутки — казна подкладывает 1M."""
    from bot.services.chat_approvals import all_chat_ids

    now = time.time()
    for chat_id in all_chat_ids():
        meta = await db.get_work_chat_meta(chat_id)
        pending = int(meta.get("casino_withdrawal_pending") or 0)
        since = float(meta.get("casino_withdrawal_pending_since") or 0)
        if pending <= 0 or not since or now - since < WITHDRAWAL_PENDING_TIMEOUT:
            continue
        treasury = await db.get_work_treasury(chat_id)
        topup = WITHDRAWAL_TREASURY_TOPUP
        if treasury >= TREASURY_TOPUP_THRESHOLD:
            if treasury >= topup:
                await db.work_add_treasury(chat_id, -topup)
                await adjust_balance(chat_id, topup)
        else:
            await adjust_balance(chat_id, topup)
        await db.casino_clear_withdrawal_pending(chat_id)
        owner = await db.get_casino_owner(chat_id)
        if owner:
            try:
                await bot.send_message(
                    owner,
                    f"Казино автоматически пополнено на {fmt_money(topup)} "
                    f"(истёк срок после вывода).",
                    parse_mode="HTML",
                )
            except Exception:
                pass
