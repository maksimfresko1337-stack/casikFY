"""Розыгрыши в каналах — редактор и завершение."""

import json
import random
import time
from datetime import datetime

from aiogram import F, Router
from aiogram.enums import ChatMemberStatus
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import db_admin as dba
from bot.config import config
from bot.emoji_registry import e
from bot.handlers.bot_admin import is_bot_admin
from bot.cms_keyboards import (
    giveaway_claim_kb,
    giveaway_editor_kb,
    join_giveaway_kb,
)
from bot.services.entities import entities_to_json
from bot.services.formatted_send import send_with_entities
from bot.states.cms_states import GiveawayStates

router = Router()


def _channel_url(ch: dict | None) -> str | None:
    if not ch:
        return config.channel_url or None
    if ch.get("username"):
        return f"https://t.me/{ch['username']}"
    return config.channel_url or None


def _gw_summary(gw: dict) -> str:
    ends = gw.get("ends_at")
    ends_fmt = (
        datetime.utcfromtimestamp(ends).strftime("%d.%m.%Y %H:%M UTC")
        if ends
        else "не задано"
    )
    prizes = gw.get("prizes") or []
    prize_line = (
        "\n".join(f"  {i+1}. {p}" for i, p in enumerate(prizes))
        if prizes
        else (gw.get("prize_value") or "—")
    )
    sub = "да" if gw.get("require_subscription") else "нет"
    prem = "да" if gw.get("require_premium") else "нет"
    return (
        f"{e('📋')} <b>Розыгрыш #{gw['id']}</b>\n\n"
        f"🏆 Победителей: <b>{gw.get('winner_count', 1)}</b>\n"
        f"⏰ Окончание: {ends_fmt}\n"
        f"📢 Обязательная подписка: {sub}\n"
        f"⭐ Только Premium: {prem}\n"
        f"🎁 Призы:\n{prize_line}"
    )


async def _check_subscription(bot, gw: dict, uid: int) -> bool:
    if not gw.get("require_subscription"):
        return True
    channel_ids = gw.get("sub_channel_ids") or []
    if not channel_ids:
        channel_ids = [gw["channel_id"]]
    for cid in channel_ids:
        try:
            m = await bot.get_chat_member(cid, uid)
            if m.status in (
                ChatMemberStatus.LEFT,
                ChatMemberStatus.KICKED,
                ChatMemberStatus.BANNED,
            ):
                return False
        except Exception:
            return False
    return True


@router.callback_query(F.data.startswith("join_gw:"))
async def join_giveaway(c: CallbackQuery):
    gid = int(c.data.split(":")[1])
    gw = await dba.get_giveaway(gid)
    if not gw or gw.get("status") != "active":
        await c.answer("Розыгрыш недоступен", show_alert=True)
        return

    channel_id = gw["channel_id"]
    ch = await dba.get_channel(channel_id)
    ch_url = _channel_url(ch)
    uid = c.from_user.id

    if c.from_user.is_bot:
        await c.answer("Боты не могут участвовать", show_alert=True)
        return

    if gw.get("require_premium") and not c.from_user.is_premium:
        await c.answer("Нужен Telegram Premium для участия.", show_alert=True)
        return

    if not await _check_subscription(c.bot, gw, uid):
        await c.answer(
            "❌ Подпишитесь на обязательные каналы!",
            show_alert=True,
        )
        return

    added = await dba.add_giveaway_participant(
        gid, uid, c.from_user.username, c.from_user.first_name
    )
    if not added:
        await c.answer("⚠️ Вы уже участвуете!", show_alert=True)
        return

    count = await dba.count_participants(gid)
    if gw.get("message_id"):
        try:
            await c.bot.edit_message_reply_markup(
                chat_id=channel_id,
                message_id=gw["message_id"],
                reply_markup=join_giveaway_kb(gid, count, ch_url),
            )
        except Exception:
            pass
    await c.answer("✅ Вы участвуете! Удачи! 🍀", show_alert=False)


@router.callback_query(F.data.startswith("gw:new:"))
async def gw_new(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        return
    channel_id = int(c.data.split(":")[2])
    await state.set_state(GiveawayStates.waiting_text)
    await state.update_data(gw_channel_id=channel_id, gw_edit_gid=None)
    await c.message.edit_text(
        f"{e('🎁')} <b>Текст розыгрыша</b>\n\n"
        "Премиум-эмодзи: <code>🎁{{ID}}</code> или <code>{{ID}}</code>\n"
        "Отмена: /cancel",
        parse_mode="HTML",
    )
    await c.answer()


@router.message(GiveawayStates.waiting_text, F.chat.type == "private")
async def gw_text(message: Message, state: FSMContext):
    if not is_bot_admin(message.from_user.id):
        return
    if (message.text or "").strip() == "/cancel":
        await state.clear()
        await message.answer("Отменено.")
        return
    text = message.text or message.caption or ""
    if not text.strip():
        await message.answer("Отправьте текст розыгрыша.")
        return
    entities = message.entities or message.caption_entities or []
    data = await state.get_data()
    edit_gid = data.get("gw_edit_gid")

    if edit_gid:
        await dba.update_giveaway(
            edit_gid,
            text=text,
            entities_json=json.dumps(entities_to_json(entities), ensure_ascii=False),
            source_chat_id=message.chat.id,
            source_message_id=message.message_id,
        )
        await state.clear()
        gw = await dba.get_giveaway(edit_gid)
        await message.answer(
            _gw_summary(gw),
            reply_markup=giveaway_editor_kb(edit_gid, gw),
            parse_mode="HTML",
        )
        return

    ends_at = time.time() + 24 * 3600
    gid = await dba.create_giveaway(
        {
            "channel_id": data["gw_channel_id"],
            "owner_id": message.from_user.id,
            "text": text,
            "entities": entities_to_json(entities),
            "source_chat_id": message.chat.id,
            "source_message_id": message.message_id,
            "prize_type": "custom",
            "prize_value": "—",
            "winner_count": 1,
            "ends_at": ends_at,
            "status": "draft",
            "prizes": [],
        }
    )
    await state.clear()
    gw = await dba.get_giveaway(gid)
    gw["id"] = gid
    await message.answer(
        _gw_summary(gw),
        reply_markup=giveaway_editor_kb(gid, gw),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("gw:edit:text:"))
async def gw_edit_text(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        return
    gid = int(c.data.split(":")[3])
    await state.set_state(GiveawayStates.waiting_text)
    await state.update_data(gw_edit_gid=gid)
    await c.message.answer("Новый текст розыгрыша. Отмена: /cancel")
    await c.answer()


@router.callback_query(F.data.startswith("gw:set:"))
async def gw_set_field(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        return
    parts = c.data.split(":")
    field = parts[2]
    gid = int(parts[3])
    await state.update_data(gw_edit_gid=gid, gw_edit_field=field)
    if field == "prizes":
        await state.set_state(GiveawayStates.waiting_prizes_list)
        gw = await dba.get_giveaway(gid)
        wc = gw.get("winner_count", 1) if gw else 1
        await c.message.answer(
            f"Введите призы — по одному на строку ({wc} строк для {wc} победителей).\n"
            "Отмена: /cancel",
        )
    else:
        await state.set_state(GiveawayStates.waiting_field_value)
        prompts = {
            "wc": "Количество победителей (1–100):",
            "time": "Длительность: часы (24) или 1д, 3д, 7д:",
        }
        await c.message.answer(prompts.get(field, "Значение:") + "\nОтмена: /cancel")
    await c.answer()


@router.message(GiveawayStates.waiting_field_value, F.chat.type == "private")
async def gw_field_value(message: Message, state: FSMContext):
    if (message.text or "").strip() == "/cancel":
        await state.clear()
        await message.answer("Отменено.")
        return
    data = await state.get_data()
    gid = data["gw_edit_gid"]
    field = data["gw_edit_field"]
    raw = (message.text or "").strip()

    if field == "wc":
        try:
            wc = max(1, min(100, int(raw)))
        except ValueError:
            await message.answer("Введите число.")
            return
        await dba.update_giveaway(gid, winner_count=wc)
    elif field == "time":
        hours = 24
        low = raw.lower()
        if low.endswith("д"):
            try:
                hours = int(low[:-1]) * 24
            except ValueError:
                await message.answer("Пример: 1д или 48")
                return
        else:
            try:
                hours = int(raw)
            except ValueError:
                await message.answer("Пример: 24 или 1д")
                return
        await dba.update_giveaway(gid, ends_at=time.time() + hours * 3600)

    await state.clear()
    gw = await dba.get_giveaway(gid)
    gw["id"] = gid
    await message.answer(
        _gw_summary(gw),
        reply_markup=giveaway_editor_kb(gid, gw),
        parse_mode="HTML",
    )


@router.message(GiveawayStates.waiting_prizes_list, F.chat.type == "private")
async def gw_prizes_list(message: Message, state: FSMContext):
    if (message.text or "").strip() == "/cancel":
        await state.clear()
        await message.answer("Отменено.")
        return
    gid = (await state.get_data()).get("gw_edit_gid")
    lines = [ln.strip() for ln in (message.text or "").splitlines() if ln.strip()]
    if not lines:
        await message.answer("Введите хотя бы один приз.")
        return
    await dba.update_giveaway(
        gid,
        prizes_json=json.dumps(lines, ensure_ascii=False),
        prize_value=lines[0],
    )
    await state.clear()
    gw = await dba.get_giveaway(gid)
    gw["id"] = gid
    await message.answer(
        _gw_summary(gw),
        reply_markup=giveaway_editor_kb(gid, gw),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("gw:toggle:"))
async def gw_toggle(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        return
    kind = c.data.split(":")[2]
    gid = int(c.data.split(":")[3])
    gw = await dba.get_giveaway(gid)
    if not gw:
        await c.answer("Не найдено", show_alert=True)
        return
    if kind == "sub":
        new = not bool(gw.get("require_subscription"))
        sub_ids = [gw["channel_id"]] if new else []
        await dba.update_giveaway(
            gid,
            require_subscription=int(new),
            sub_channel_ids=json.dumps(sub_ids, ensure_ascii=False),
        )
    elif kind == "prem":
        new = not bool(gw.get("require_premium"))
        await dba.update_giveaway(gid, require_premium=int(new))
    gw = await dba.get_giveaway(gid)
    gw["id"] = gid
    await c.message.edit_text(
        _gw_summary(gw),
        reply_markup=giveaway_editor_kb(gid, gw),
        parse_mode="HTML",
    )
    await c.answer("Сохранено")


@router.callback_query(F.data.startswith("gw:pub:"))
async def gw_publish(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        return
    gid = int(c.data.split(":")[2])
    gw = await dba.get_giveaway(gid)
    if not gw:
        await c.answer("Не найдено", show_alert=True)
        return

    channel_id = gw["channel_id"]
    ch = await dba.get_channel(channel_id)
    ch_url = _channel_url(ch)
    kb = join_giveaway_kb(gid, 0, ch_url)

    post_like = {
        "text": gw.get("text") or "",
        "entities": gw.get("entities") or [],
        "media_type": gw.get("media_type"),
        "media_file_id": gw.get("media_file_id"),
        "source_chat_id": gw.get("source_chat_id"),
        "source_message_id": gw.get("source_message_id"),
    }
    msg = await send_with_entities(c.bot, channel_id, post_like, reply_markup=kb)

    await dba.update_giveaway(gid, status="active", message_id=msg.message_id)

    from bot.services.cms_scheduler import get_scheduler

    ends = gw.get("ends_at")
    if ends:
        run_at = datetime.utcfromtimestamp(ends)
        get_scheduler().add_job(
            finish_giveaway,
            "date",
            run_date=run_at,
            args=[gid, c.bot],
            id=f"giveaway_{gid}",
            replace_existing=True,
        )

    await c.message.answer(f"{e('✅')} Розыгрыш опубликован!", parse_mode="HTML")
    await c.answer()


async def finish_giveaway(giveaway_id: int, bot) -> None:
    gw = await dba.get_giveaway(giveaway_id)
    if not gw:
        return
    channel_id = gw["channel_id"]
    participants = await dba.list_participants(giveaway_id)
    valid = []
    for p in participants:
        if gw.get("require_premium"):
            try:
                u = await bot.get_chat(p["user_id"])
                if not getattr(u, "is_premium", False):
                    continue
            except Exception:
                continue
        if not await _check_subscription(bot, gw, p["user_id"]):
            continue
        valid.append(p)

    wc = gw.get("winner_count", 1)
    winners = random.sample(valid, min(wc, len(valid))) if valid else []
    prizes = gw.get("prizes") or []
    default_prize = gw.get("prize_value") or "—"

    lines = []
    winners_data = []
    for i, w in enumerate(winners, 1):
        un = w.get("username")
        mention = (
            f"@{un}"
            if un
            else f"<a href='tg://user?id={w['user_id']}'>{w.get('first_name', 'User')}</a>"
        )
        prize = prizes[i - 1] if i - 1 < len(prizes) else default_prize
        lines.append(f"{i}. {mention}")
        winners_data.append((w["user_id"], prize))

    if winners_data:
        await dba.save_giveaway_winners(giveaway_id, winners_data)

    winner_text = "\n".join(lines) if lines else "— нет участников —"
    if gw.get("message_id"):
        try:
            await bot.send_message(
                channel_id,
                f"🏆 <b>Розыгрыш завершён!</b>\n\n"
                f"Победители:\n{winner_text}\n\n"
                f"Участвовало: {len(participants)} чел.\n\n"
                f"Победители — нажмите кнопку ниже, чтобы получить приз в ЛС.",
                reply_markup=giveaway_claim_kb(giveaway_id) if winners_data else None,
                parse_mode="HTML",
            )
        except Exception:
            pass

    await dba.update_giveaway(giveaway_id, status="finished")

    owner = gw.get("owner_id")
    if owner:
        try:
            await bot.send_message(
                owner,
                f"🏆 Розыгрыш #{giveaway_id} завершён!\n{winner_text}",
                parse_mode="HTML",
            )
        except Exception:
            pass


@router.callback_query(F.data.startswith("gw:cancel:"))
async def gw_cancel(c: CallbackQuery):
    gid = int(c.data.split(":")[2])
    await dba.update_giveaway(gid, status="cancelled")
    await c.message.answer("Розыгрыш отменён.")
    await c.answer()
