import asyncio
import datetime
import logging
import time

from aiogram import Bot

from bot import database as db
from bot.config import config
from bot.keyboards import close_ticket_kb
from bot.services.mod_notify import send_dm_start_reminder
from bot.services.protection import clear_raid_if_expired
from bot.services.tickets import archive_and_delete_topic
from bot.services.ticket_flow import auto_close_ticket
from bot.services.work_economy import tick_exchange_rates, tick_treasury_policies
from bot.emoji_registry import e

log = logging.getLogger(__name__)

AUTO_CLOSE_AFTER = 12 * 3600
PIN_AFTER = 3600 * 4
REMIND_AFTER = 3600 * 2
CLEANUP_AFTER = 3600 * 2
DM_REMINDER_INTERVAL = 12 * 3600
_last_day_reset = ""
_last_work_purge = 0.0


async def run_scheduler(bot: Bot) -> None:
    while True:
        try:
            await _tick(bot)
        except Exception as e:
            log.exception("scheduler: %s", e)
        await asyncio.sleep(60)


async def _tick(bot: Bot) -> None:
    global _last_day_reset, _last_work_purge
    from bot.utils.timezone import day_key_msk
    from bot.services.db_backup import maybe_run_backup
    from bot.services.work_autodelete import PURGE_INTERVAL_SEC, purge_stale_work_messages

    today = day_key_msk()
    if _last_day_reset != today:
        await db.reset_daily_msg_counters()
        _last_day_reset = today

    now = time.time()
    try:
        await tick_treasury_policies(bot)
    except Exception as ex:
        log.debug("treasury policies: %s", ex)

    try:
        await tick_exchange_rates(bot)
    except Exception as ex:
        log.debug("exchange tick: %s", ex)

    try:
        from bot.services.gram_rate import tick_gram_rate

        last_gram = await db.get_runtime_ts("gram_rate_tick")
        if not last_gram or now - last_gram >= 3600:
            await tick_gram_rate()
            await db.set_runtime_ts("gram_rate_tick", now)
    except Exception as ex:
        log.debug("gram rate tick: %s", ex)

    try:
        from bot.services.casino_ownership import tick_withdrawal_pending

        await tick_withdrawal_pending(bot)
    except Exception as ex:
        log.debug("casino withdrawal tick: %s", ex)

    try:
        from bot.services.nft_sync import tick_nft_gift_sync

        await tick_nft_gift_sync(bot)
    except Exception as ex:
        log.debug("nft sync: %s", ex)

    try:
        from bot.services.activity_broadcast import tick_broadcasts

        await tick_broadcasts(bot)
    except Exception as ex:
        log.debug("broadcasts: %s", ex)

    if now - _last_work_purge >= PURGE_INTERVAL_SEC:
        try:
            await purge_stale_work_messages(bot)
        except Exception as ex:
            log.debug("work autodelete: %s", ex)
        _last_work_purge = now

    try:
        await maybe_run_backup(bot)
    except Exception as ex:
        log.debug("db backup: %s", ex)

    from bot.services.chat_approvals import all_chat_ids

    for chat_id in all_chat_ids():
        try:
            await clear_raid_if_expired(chat_id)
        except Exception as ex:
            log.debug("raid %s: %s", chat_id, ex)
        last = await db.get_chat_reminder_ts(chat_id)
        if now - last >= DM_REMINDER_INTERVAL:
            await send_dm_start_reminder(bot, chat_id)
            await db.set_chat_reminder_ts(chat_id, now)

    for s in await db.get_expiring_sanctions(now):
        try:
            from bot.services.moderation import apply_unmoderation

            chat_id = s["chat_id"]
            user_id = s["user_id"]
            stype = s.get("sanction_type") or "mute"
            action = {"mute": "размут", "ban": "разбан", "warn": "разварн"}.get(
                stype, "размут"
            )
            await apply_unmoderation(bot, chat_id, user_id, action, moderator_id=0)
            await db.deactivate_sanction(s["id"], chat_id)
        except Exception as e:
            log.debug("sanction expiry %s: %s", s.get("id"), e)

    for d in await db.get_expired_debts(now):
        try:
            from bot.services.work_economy import fmt_money

            debt_id = d["id"]
            chat_id = d["chat_id"]
            borrower_id = d["borrower_id"]
            lender_id = d["lender_id"]
            amount = int(d["amount"])
            await db.work_adjust_balance(chat_id, borrower_id, -amount, allow_negative=True)
            await db.work_adjust_balance(chat_id, lender_id, amount)
            await db.mark_debt_repaid(chat_id, debt_id)
            try:
                await bot.send_message(
                    borrower_id,
                    f"Погашение долга: {fmt_money(amount)} переведено владельцу. "
                    f"Спасибо!",
                    parse_mode="HTML",
                )
            except Exception:
                pass
        except Exception as e:
            log.debug("debt repayment %s: %s", d.get("id"), e)

    for t in await db.get_tickets_auto_close_warn(AUTO_CLOSE_AFTER):
        try:
            await bot.send_message(
                t["user_id"],
                f"{e('⏰')} Тикет #{t['id']} будет закрыт через ~30 минут, "
                "если вы не ответите.",
                reply_markup=close_ticket_kb(t["id"]),
            )
            await db.mark_ticket_auto_close_warned(t["id"])
        except Exception:
            pass

    for t in await db.get_tickets_auto_close(AUTO_CLOSE_AFTER):
        try:
            await auto_close_ticket(bot, t)
        except Exception as e:
            log.warning("auto close ticket %s: %s", t.get("id"), e)

    for t in await db.get_stale_unpinned_tickets(PIN_AFTER):
        if not t.get("thread_id") or not t.get("group_msg_id"):
            continue
        try:
            await bot.pin_chat_message(
                config.ticket_group_id,
                t["group_msg_id"],
                disable_notification=True,
            )
            await db.mark_ticket_pinned(t["id"])
        except Exception:
            pass

    for t in await db.get_tickets_for_reminder(REMIND_AFTER):
        try:
            await bot.send_message(
                t["user_id"],
                "Ваш тикет до сих пор открыт и ждёт вас без ответа 2 часа!!! "
                "Закройте тикет кнопкой ниже, если помощь вам не нужна!",
                reply_markup=close_ticket_kb(t["id"]),
            )
            await db.mark_ticket_reminded(t["id"])
        except Exception:
            pass

    for t in await db.get_closed_tickets_for_cleanup(CLEANUP_AFTER):
        try:
            await archive_and_delete_topic(bot, t)
        except Exception as e:
            log.warning("archive ticket %s: %s", t.get("id"), e)
