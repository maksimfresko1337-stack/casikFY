import datetime
import html
import logging
import time

from aiogram import Bot, F, Router
from aiogram.enums import ChatMemberStatus
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, ChatMemberUpdated, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot import database as db
from bot.config import config
from bot.keyboards import awards_manage_kb, panel_kb, stats_chat_kb
from bot.utils import html_ui as h
from bot.services import auto_moderation, protection
from bot.services.chat_approvals import add_pending, approve, is_approved, _pending
from bot.db_paths import ensure_chat_database
from bot.utils.inline_btn import ibtn, ibtn_url
from bot.services.moderation import try_handle_mod_command, try_handle_sms_delete
from bot.services.mod_levels import can_view_reports
from bot.services.panel_links import bot_username, moder_reports_link
from bot.services.games_settings import (
    GAME_MAINTENANCE,
    lin_cmd_starts_with,
    lin_display_name,
    lin_enabled,
    matches_lin_cmd,
)
from bot.services.stats_send import send_full_chat_stats
from bot.services.stats_images import (
    daily_count_image,
    join_leave_chart,
    week_chart_image,
)
from bot.services.user_stats import send_user_stats
from bot.texts import DEFAULT_RULES, RP_ACTIONS
from bot.utils.helpers import display_name, display_name_html, escape_html, message_link
from bot.utils.callback_owner import ensure_callback_owner
from bot.emoji_registry import e

router = Router()
log = logging.getLogger(__name__)

_comment_groups: dict[tuple[int, str], float] = {}

GUKVIKS_CHAT_ID = -1002459850215
GUKVIKS_TARGET_ID = 1919938379


async def _gukviks_muted(chat_id: int) -> bool:
    if chat_id != GUKVIKS_CHAT_ID:
        return False
    return (await db.get_runtime_ts(f"gukviks_mute_{chat_id}") or 0) > 0.5


async def _set_gukviks_muted(chat_id: int, muted: bool) -> None:
    await db.set_runtime_ts(f"gukviks_mute_{chat_id}", 1.0 if muted else 0.0)


async def _handle_gukviks(message: Message) -> bool:
    if message.chat.id != GUKVIKS_CHAT_ID:
        return False
    low = (message.text or "").strip().lower()
    if low == "-гуkviks":
        mids = await db.get_user_message_ids(
            message.chat.id, GUKVIKS_TARGET_ID, 500
        )
        deleted = 0
        for mid in mids:
            try:
                await message.bot.delete_message(message.chat.id, mid)
                deleted += 1
            except Exception:
                pass
        await _set_gukviks_muted(message.chat.id, True)
        log.info(
            "gukviks mute chat=%s actor=%s deleted=%s",
            message.chat.id,
            message.from_user.id if message.from_user else 0,
            deleted,
        )
        await message.reply(
            f"{e('🗑')} Удалено сообщений: <b>{deleted}</b>. "
            f"Новые сообщения пользователя будут скрыты.",
            parse_mode="HTML",
        )
        return True
    if low == "+гуkviks":
        await _set_gukviks_muted(message.chat.id, False)
        log.info(
            "gukviks unmute chat=%s actor=%s",
            message.chat.id,
            message.from_user.id if message.from_user else 0,
        )
        await message.reply(
            f"{e('✅')} Сообщения пользователя снова разрешены.",
            parse_mode="HTML",
        )
        return True
    if (
        message.from_user
        and message.from_user.id == GUKVIKS_TARGET_ID
        and await _gukviks_muted(message.chat.id)
    ):
        try:
            await message.delete()
        except Exception:
            pass
        return True
    return False


async def _handle_work_profile_reply(message: Message) -> bool:
    low = (message.text or "").strip().lower()
    if low not in ("р профиль", "р проф"):
        return False
    if not message.reply_to_message or not message.reply_to_message.from_user:
        return False
    from bot.handlers.work_game import _profile_text_full, _ensure, _menu_kb
    from bot.services.games_settings import work_enabled, GAME_MAINTENANCE

    if not work_enabled(await db.get_settings(message.chat.id)):
        await message.reply(GAME_MAINTENANCE, parse_mode="HTML")
        return True
    target = message.reply_to_message.from_user
    chat_id = message.chat.id
    player, tier = await _ensure(chat_id, target.id)
    text = await _profile_text_full(player, tier, chat_id, target.id)
    name = escape_html(target.first_name or "Игрок")
    sent = await message.reply(
        f"{e('👤')} <b>Профиль {name}</b>\n\n{text}",
        reply_markup=_menu_kb(message.from_user.id),
        parse_mode="HTML",
    )
    if sent:
        from bot.services.work_autodelete import track_game_message

        await track_game_message(chat_id, sent.message_id)
    return True


@router.message(Command("panel"))
@router.message(F.text.lower().in_({"!панель", "!п"}))
async def panel_cmd(message: Message):
    from bot.services.feature_flags import is_category_enabled

    if not await is_category_enabled("panel"):
        await message.reply(
            f"{e('⛔')} Панель пользователя временно отключена.",
            parse_mode="HTML",
        )
        return
    name = display_name(message.from_user)
    await message.reply(
        f"{h.compact('Панель пользователя', f'<b>{name}</b>')}\n\n"
        f"{h.quote('Тег, команды словом и другое — кнопки ниже.')}",
        reply_markup=panel_kb(message.from_user.id),
        parse_mode="HTML",
    )


def _decode_chat_id(raw: str) -> int:
    n = int(raw)
    return -n if n > 999_999_999 else n


@router.message(F.text)
async def word_commands(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return

    text = (message.text or "").strip()
    low = text.lower()

    from bot.handlers.mod_commands import handle_sanction_list_cmd, handle_user_warns

    if await handle_user_warns(message):
        return

    if await handle_sanction_list_cmd(message):
        return

    if await try_handle_sms_delete(message):
        return

    if await try_handle_mod_command(message):
        return

    from bot.handlers.mod_commands import handle_tg_admin_commands

    from bot.handlers.mod_commands import handle_manual_mod_scan

    if await handle_manual_mod_scan(message):
        return

    if await handle_tg_admin_commands(message):
        return

    if await _handle_gukviks(message):
        return

    if await _handle_work_profile_reply(message):
        return

    from bot.services.chat_autoreply import try_chat_autoreply

    if await try_chat_autoreply(message):
        return

    chat_id = message.chat.id
    uid = message.from_user.id

    await db.touch_member(
        chat_id, uid, message.from_user.username, message.from_user.first_name
    )

    if low == "рп":
        from bot import texts as t
        from bot.utils import html_ui as h

        words = ", ".join(sorted(RP_ACTIONS.keys()))
        await message.reply(
            f"{h.section('РП КОМАНДЫ', 'fire')}\n\n"
            f"<i>Ответом на сообщение:</i>\n<code>{words}</code>",
            parse_mode="HTML",
        )
        return

    for action, (male, female) in RP_ACTIONS.items():
        if low == action and message.reply_to_message and message.reply_to_message.from_user:
            target = message.reply_to_message.from_user
            if target.id == uid:
                await message.reply("Нельзя применить РП к себе.", parse_mode="HTML")
                return
            verb = male
            try:
                await message.reply(
                    f"Пользователь {display_name_html(message.from_user)} "
                    f"{verb} {display_name_html(target)}.",
                    parse_mode="HTML",
                )
            except Exception as ex:
                await message.reply(
                    f"Не удалось выполнить РП: {escape_html(str(ex))}",
                    parse_mode="HTML",
                )
            return

    if await protection.on_message(message.bot, message):
        return

    if await auto_moderation.process_auto_moderation(message.bot, message):
        return

    if low == "кто я":
        await send_user_stats(
            message.bot, chat_id, chat_id, uid, message.message_id
        )
        return
    if low == "кто ты" and message.reply_to_message and message.reply_to_message.from_user:
        t = message.reply_to_message.from_user
        await send_user_stats(message.bot, chat_id, chat_id, t.id, message.message_id)
        return

    if low in ("+", "-") and message.reply_to_message and message.reply_to_message.from_user:
        target = message.reply_to_message.from_user
        if target.id == uid:
            return
        ok = await db.rep_limit_check(uid, target.id, chat_id, 3)
        if not ok:
            await message.reply("Лимит: 3 раза в день на одного пользователя.")
            return
        delta = 1 if low == "+" else -1
        await db.change_reputation(chat_id, target.id, delta)
        msg = (
            "Вы повысили рейтинг пользователю."
            if delta > 0
            else "Вы понизили рейтинг пользователю."
        )
        await message.reply(msg, reply_to_message_id=message.message_id)
        return

    if low == "репорт" and message.reply_to_message:
        rm = message.reply_to_message
        target = rm.from_user
        link = message_link(chat_id, rm.message_id)
        rid = await db.add_report(
            chat_id, uid, target.id, link, rm.text or "[медиа]"
        )
        tag = f"@{target.username}" if target.username else f"id{target.id}"
        await message.reply(
            f"На это сообщение пожаловались! Сообщение: {link}. Тег нарушителя: [{tag}]"
        )
        from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

        uname = await bot_username(message.bot)
        reports_url = moder_reports_link(uname, chat_id)
        mod_kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="Подробнее",
                        url=reports_url,
                    )
                ]
            ]
        )
        mod_text = (
            f"{e('🚨')} <b>Репорт #{rid}</b>\n"
            f"Сообщение: {link}\n"
            f"Нарушитель: {escape_html(tag)}\n"
            f"От: {uid}"
        )
        sent: set[int] = set()
        for mod in await db.list_moderators(chat_id):
            mod_uid = mod["user_id"]
            if mod_uid in sent:
                continue
            if not await can_view_reports(chat_id, mod_uid, message.bot):
                continue
            try:
                await message.bot.send_message(
                    mod_uid,
                    mod_text,
                    reply_markup=mod_kb,
                    parse_mode="HTML",
                )
                sent.add(mod_uid)
            except Exception:
                pass
        for admin_uid in config.bot_admin_ids:
            if admin_uid in sent:
                continue
            try:
                await message.bot.send_message(
                    admin_uid,
                    mod_text,
                    reply_markup=mod_kb,
                    parse_mode="HTML",
                )
                sent.add(admin_uid)
            except Exception:
                pass
        return

    if low.startswith("наградить ") and message.reply_to_message:
        from bot.services.mod_levels import can_manage_awards

        perm = await can_manage_awards(chat_id, uid)
        if not perm.allowed:
            await message.reply(perm.reason, parse_mode="HTML")
            return
        award = text.split(maxsplit=1)[1].strip() if " " in text else ""
        if not award:
            return
        target = message.reply_to_message.from_user
        ok = await db.add_award(chat_id, target.id, award, uid, 1)
        if ok:
            from bot.services.mod_notify import notify_award_change

            await notify_award_change(
                message.bot, chat_id, uid, target.id, "Добавлена", award
            )
            await message.reply(f"Награда «{award}» выдана!")
        else:
            await message.reply("Лимит: 1 награда в день.")
        return

    if low == "награды" and message.reply_to_message and message.reply_to_message.from_user:
        from bot.services.mod_levels import can_manage_awards

        perm = await can_manage_awards(chat_id, uid)
        if not perm.allowed:
            await message.reply(perm.reason, parse_mode="HTML")
            return
        target = message.reply_to_message.from_user
        awards = await db.get_awards(chat_id, target.id)
        await message.reply(
            f"{e('🏆')} Награды {display_name_html(target)}:",
            reply_markup=awards_manage_kb(awards, chat_id, target.id),
            parse_mode="HTML",
        )
        return

    if low == "кто админ":
        from bot.handlers.mod_commands import format_who_admins

        await message.reply(
            await format_who_admins(message.bot, chat_id), parse_mode="HTML"
        )
        return

    from bot.handlers.mod_commands import (
        handle_amnesty,
        handle_demote,
        handle_promote,
    )

    if await handle_promote(message):
        return
    if await handle_demote(message):
        return
    if await handle_amnesty(message):
        return

    if low == "топ":
        await _cmd_top(message, today=True)
        return
    if low in ("топ вся", "топ все", "топ всё"):
        await _cmd_top(message, today=False)
        return

    settings = await db.get_settings(chat_id)

    if matches_lin_cmd(low, settings, "топ"):
        if not lin_enabled(settings):
            await message.reply(GAME_MAINTENANCE, parse_mode="HTML")
            return
        await _lin_top(message, settings)
        return
    if lin_cmd_starts_with(low, settings, "промокод"):
        if not lin_enabled(settings):
            await message.reply(GAME_MAINTENANCE, parse_mode="HTML")
            return
        await _lin_promo(message, low, settings)
        return
    if matches_lin_cmd(low, settings):
        if not lin_enabled(settings):
            await message.reply(GAME_MAINTENANCE, parse_mode="HTML")
            return
        await _lin_grow(message, settings)
        return
    if matches_lin_cmd(low, settings, "профиль") or matches_lin_cmd(low, settings, "кд"):
        if not lin_enabled(settings):
            await message.reply(GAME_MAINTENANCE, parse_mode="HTML")
            return
        await _lin_profile(message, settings)
        return

    if low == "созвать":
        from bot.services.mod_levels import can_summon

        if not await can_summon(chat_id, uid, message.bot):
            await message.reply("Команда «Созвать» доступна с 3 уровня.", parse_mode="HTML")
            return
        await _cmd_summon(message)
        return

    if low == "общий сбор":
        from bot.services.mod_levels import can_general_assembly

        if not await can_general_assembly(chat_id, uid, message.bot):
            await message.reply(
                "Команда «общий сбор» доступна с 2 уровня модератора.",
                parse_mode="HTML",
            )
            return
        await _cmd_general_assembly(message)
        return

    if low == "статистика":
        await send_full_chat_stats(
            message.bot,
            chat_id,
            chat_id,
            reply_markup=stats_chat_kb(chat_id, message.from_user.id),
        )
        return

    if low == "правила":
        from bot.services.chat_settings_helpers import get_rules_url
        from bot.utils.inline_btn import ibtn_url

        rules_url = await get_rules_url(chat_id)
        if rules_url:
            kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn_url("📖 Правила чата", rules_url, "📖")]
                ]
            )
            await message.reply(
                f"{e('📜')} <b>Правила чата</b>\n"
                f"<i>Нажмите кнопку ниже, чтобы открыть правила.</i>",
                reply_markup=kb,
                parse_mode="HTML",
            )
        else:
            await message.reply(
                f"{e('📜')} Правила не установлены.\n"
                f"<i>Администратор может добавить ссылку в /amoder → Правила.</i>",
                parse_mode="HTML",
            )
        return


async def _cmd_top(message: Message, *, today: bool) -> None:
    chat_id = message.chat.id
    rows = await db.get_top_members(chat_id, today=today, limit=15)
    title = "за сегодня" if today else "за всё время"
    lines = [f"{e('📊')} <b>Топ 15 {title}</b>", ""]
    if not rows:
        lines.append("<i>Нет данных — напишите в чат, чтобы попасть в статистику.</i>")
    else:
        for i, r in enumerate(rows, 1):
            name = escape_html(r.get("display") or str(r["user_id"]))
            score = r.get("score", 0)
            lines.append(f"{i}. {name} — <b>{score}</b> сообщ.")
    await message.reply("\n".join(lines), parse_mode="HTML")


async def _lin_promo(message: Message, low: str, settings: dict) -> None:
    name = lin_display_name(settings)
    parts = low.split(maxsplit=2)
    if len(parts) < 3 or not parts[2].strip():
        await message.reply(
            f"Формат: <code>{escape_html(name)} промокод КОД</code>",
            parse_mode="HTML",
        )
        return
    code = parts[2].strip().upper()
    chat_id = message.chat.id
    uid = message.from_user.id
    settings = await db.get_settings(chat_id)
    games = settings.get("games") or {}
    promos = games.get("lin_promocodes") or {}
    promo = promos.get(code)
    if not promo:
        await message.reply("Промокод не найден или уже недействителен.", parse_mode="HTML")
        return
    claimed = promo.setdefault("claimed", [])
    if uid in claimed:
        await message.reply("Вы уже активировали этот промокод.", parse_mode="HTML")
        return
    ml_bonus = int(promo.get("ml") or 0)
    data = await db.get_lin(chat_id, uid)
    new_ml = max(0, min(1000, int(data.get("ml") or 0) + ml_bonus))
    await db.set_lin(chat_id, uid, new_ml, float(data.get("last_play") or 0))
    claimed.append(uid)
    promo["uses"] = int(promo.get("uses") or 0) + 1
    promos[code] = promo
    games["lin_promocodes"] = promos
    settings["games"] = games
    await db.save_settings(chat_id, settings)
    await message.reply(
        f"{e('🎟')} Промокод активирован! +{ml_bonus} мл.\n"
        f"Теперь: <b>{new_ml} мл</b>",
        parse_mode="HTML",
    )


async def _lin_top(message: Message, settings: dict) -> None:
    chat_id = message.chat.id
    name = lin_display_name(settings)
    rows = await db.lin_top(chat_id, 10)
    lines = [f"{e('🍾')} <b>Топ 10 {escape_html(name.lower())} (мл)</b>", ""]
    if not rows:
        lines.append(f"<i>Никто ещё не играл — напишите «{escape_html(name)}».</i>")
    else:
        for i, r in enumerate(rows, 1):
            name = escape_html(r.get("display") or str(r["user_id"]))
            lines.append(f"{i}. {name} — <b>{r.get('ml', 0)}</b> мл")
    await message.reply("\n".join(lines), parse_mode="HTML")


async def _cmd_summon(message: Message) -> None:
    chat_id = message.chat.id
    members = await db.list_chat_member_ids(chat_id, 200)
    if not members:
        await message.reply("В базе бота пока нет участников этого чата.")
        return
    from aiogram.types import MessageEntity, User

    parts: list[str] = ["📢 Созыв\n"]
    entities: list[MessageEntity] = []
    offset = len(parts[0])
    for m in members:
        uid = m["user_id"]
        if uid == message.from_user.id:
            continue
        name = (m.get("display") or str(uid))[:32]
        if parts:
            parts.append(" ")
            offset += 1
        parts.append(name)
        entities.append(
            MessageEntity(
                type="text_mention",
                offset=offset,
                length=len(name),
                user=User(id=uid, is_bot=False, first_name=name),
            )
        )
        offset += len(name)
    text = "".join(parts)
    await message.bot.send_message(
        chat_id,
        text,
        entities=entities,
    )


async def _cmd_general_assembly(message: Message) -> None:
    from bot.services.general_assembly import send_general_assembly

    sent = await send_general_assembly(
        message.bot,
        message.chat.id,
        exclude_user_id=message.from_user.id,
        reply_to_message_id=message.message_id,
    )
    if not sent:
        await message.reply(
            "Не удалось собрать участников чата. "
            "Бот должен видеть участников (они писали в чат или в списке админов)."
        )


async def _lin_grow(message: Message, settings: dict):
    import random

    chat_id = message.chat.id
    uid = message.from_user.id
    name = lin_display_name(settings)
    data = await db.get_lin(chat_id, uid)
    now = time.time()
    cd = 12 * 3600
    if data.get("last_play") and now - data["last_play"] < cd:
        ml = data["ml"]
        cr = await db.lin_chat_rank(chat_id, uid)
        gr = await db.lin_global_rank(uid)
        from bot.utils.timezone import format_msk_datetime

        nxt = format_msk_datetime(data["last_play"] + cd)
        uname = display_name_html(message.from_user)
        await message.reply(
            f"{e('🍾')} <b>{escape_html(name)}</b> · <i>КД</i>\n"
            f"<blockquote>Объём: <b>{ml} мл</b> · чат <b>#{cr}</b> · мир <b>#{gr}</b>\n"
            f"Следующая игра: <b>{nxt}</b></blockquote>",
            parse_mode="HTML",
        )
        return

    ml = data.get("ml", 0)
    if ml is None:
        ml = 0

    up_chance = 0.80
    gain = (3, 10)
    loss = (2, 6)

    r = random.random()
    if r < up_chance:
        change = random.randint(*gain)
        word = "выросла"
    else:
        change = -random.randint(*loss)
        word = "уменьшилась"
    ml = max(0, min(1000, ml + change))
    await db.set_lin(chat_id, uid, ml, now)
    cr = await db.lin_chat_rank(chat_id, uid)
    uname = display_name_html(message.from_user)
    await message.reply(
        f"{e('🍾')} <b>{escape_html(name)}</b> · <b>{'+' if change > 0 else '−'}{abs(change)} мл</b>\n"
        f"<blockquote>Объём: <b>{ml} мл</b> · чат <b>#{cr}</b>\n"
        f"<i>Следующая игра через 12 ч</i></blockquote>",
        parse_mode="HTML",
    )


async def _lin_profile(message: Message, settings: dict):
    chat_id = message.chat.id
    uid = message.from_user.id
    name = lin_display_name(settings)
    data = await db.get_lin(chat_id, uid)
    cd = 12 * 3600
    now = time.time()
    left = 0
    if data.get("last_play"):
        left = max(0, int(cd - (now - data["last_play"])))
    h, m = left // 3600, (left % 3600) // 60
    gr = await db.lin_global_rank(uid)
    cr = await db.lin_chat_rank(chat_id, uid)
    await message.reply(
        f"{e('🍾')} <b>{escape_html(name)} · профиль</b>\n"
        f"<blockquote>Объём: <b>{data.get('ml', 0)} мл</b>\n"
        f"Чат: <b>#{cr}</b> · мир: <b>#{gr}</b>\n"
        f"КД: <b>{h}ч {m}м</b></blockquote>",
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("cstats:"))
async def chat_stats_cb(c, state: FSMContext):
    data_key, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    parts = data_key.split(":")
    kind = parts[1]
    if len(parts) > 2:
        chat_id = _decode_chat_id(parts[2])
    elif c.message.chat.type == "private":
        data = await state.get_data()
        chat_id = data.get("admin_chat_id") or data.get("moder_chat_id")
        if not chat_id:
            await c.answer("Нет привязки к чату.", show_alert=True)
            return
    else:
        chat_id = c.message.chat.id

    if kind == "day":
        img = await daily_count_image(chat_id)
        await c.message.answer_photo(BufferedInputFile(img, "day.png"))
    elif kind == "week":
        img = await week_chart_image(chat_id)
        await c.message.answer_photo(BufferedInputFile(img, "week.png"))
    elif kind == "join":
        img = await join_leave_chart(chat_id)
        await c.message.answer_photo(BufferedInputFile(img, "join.png"))
    await c.answer()


@router.message(F.is_automatic_forward == True)
async def on_channel_post_mirror(message: Message):
    """Автокомментарий к постам канала в обсуждении."""
    if message.chat.type not in ("group", "supergroup"):
        return
    settings = await db.get_settings(message.chat.id)
    cc = settings.get("channel_comments", {})
    if not cc.get("enabled"):
        return
    channel_id = int(cc.get("channel_id") or 0)
    if not channel_id:
        return
    origin = message.forward_origin
    src_chat = getattr(origin, "chat", None) if origin else None
    if not src_chat or src_chat.id != channel_id:
        return
    if message.media_group_id:
        key = (message.chat.id, message.media_group_id)
        now = time.time()
        if key in _comment_groups and now - _comment_groups[key] < 10:
            return
        _comment_groups[key] = now
        if len(_comment_groups) > 500:
            cutoff = now - 60
            for k in list(_comment_groups):
                if _comment_groups[k] < cutoff:
                    del _comment_groups[k]
    text = (cc.get("text") or "").strip()
    if not text:
        return
    from aiogram.types import ReplyParameters

    from bot.services.entities import entities_from_json
    from bot.services.premium_text import prepare_message_content

    try:
        out_text, out_ents = prepare_message_content(text, cc.get("entities") or [])
        await message.bot.send_message(
            message.chat.id,
            out_text[:4096],
            entities=entities_from_json(out_ents),
            reply_parameters=ReplyParameters(message_id=message.message_id),
            parse_mode=None,
        )
    except Exception:
        try:
            await message.reply(text, parse_mode="HTML")
        except Exception:
            pass


@router.chat_member()
async def on_member(update: ChatMemberUpdated):
    if not await is_approved(update.chat.id):
        return
    old = update.old_chat_member.status
    new = update.new_chat_member.status
    user = update.new_chat_member.user
    if old in ("left", "kicked") and new == "member":
        await db.record_join_leave(update.chat.id, True)
        await db.touch_member(
            update.chat.id,
            user.id,
            user.username,
            user.first_name,
            count_message=False,
        )
        await protection.on_new_member(
            update.bot, update.chat.id, user.id, user
        )
    elif new in ("left", "kicked") and old == "member":
        await db.record_join_leave(update.chat.id, False)


_UPDATE_NOTE = (
    f"{e('ℹ️')} <i>Бот обновляется почти каждый день, дорабатываются все баги и "
    f"недочёты, а также добавляются новые функции!</i>"
)


def _bot_functions_text() -> str:
    return (
        f"{e('📋')} <b>Все функции бота</b>\n\n"
        f"{e('🍾')} <b>Лин (мини-игра)</b>\n"
        f"· Лин — игра с 12ч КД, рост бутылки\n"
        f"· Промокоды — только для создателя чата\n"
        f"· Снятие КД — только создатель чата (никто не может снять за него)\n\n"
        f"{e('💼')} <b>Р (работа)</b>\n"
        f"· Работа, ограбление, казна\n"
        f"· Казночист — только создатель чата\n"
        f"· Промокоды — только для этого чата\n\n"
        f"{e('🛡')} <b>Модерация</b>\n"
        f"· Варны, муты, баны с уровнями\n"
        f"· Репорты и заявки\n"
        f"· Автомодерация и антирейд\n"
        f"· Правила и ночной режим\n\n"
        f"{e('🎁')} <b>Скрытые системы</b>\n"
        f"· Система опыта и уровней в работе\n"
        f"· Казино с выбором ставы\n"
        f"· Бизнес-слоты и подростки\n"
        f"· Forbes топ с оплатой\n\n"
        f"{_UPDATE_NOTE}"
    )


def _welcome_text(open_access: bool, bot_name: str) -> str:
    if open_access:
        ch_hint = ""
        from bot.services.panel_links import effective_channel_url

        if effective_channel_url():
            ch_hint = f"· Подпишитесь на {e('📢')} <b>наш канал</b> — кнопка ниже\n"
        return (
            f"Привет! Бот <b>{bot_name}</b> подключён к чату.\n\n"
            f"{e('🛠')} <b>Краткий туториал</b>\n"
            f"· /amoder — панель администратора (создатель чата)\n"
            f"· /moder — панель модератора\n"
            f"· Лин — мини-игра | Р — работа и экономика\n"
            f"· «Кто я» / «Кто ты» — статистика участника\n"
            f"{ch_hint}\n"
            f"{_UPDATE_NOTE}"
        )
    return (
        f"Привет! Бот приватный, но написав в лс <b>@{config.owner_username}</b> "
        f"и попросив доступ к боту — он вам его выдаст!\n\n"
        f"Заявка на одобрение уже отправлена! (принимают всех)\n\n"
        f"{_UPDATE_NOTE}"
    )


def _welcome_kb(open_access: bool, bot_username_str: str) -> InlineKeyboardMarkup:
    from bot.services.panel_links import effective_channel_url

    rows: list[list[InlineKeyboardButton]] = []
    ch = effective_channel_url()
    if ch:
        rows.append([ibtn_url("Наш канал", ch, "📢")])
    if open_access:
        add_url = config.add_bot_url or (
            f"https://t.me/{bot_username_str}?startgroup=invite"
            if bot_username_str
            else ""
        )
        if add_url:
            rows.append([ibtn_url("Добавить бота в чат", add_url, "🤖")])
        if bot_username_str:
            rows.append(
                [ibtn_url("Открыть бота", f"https://t.me/{bot_username_str}", "🤖")]
            )
        rows.append([ibtn("Функции бота", "show_bot_functions", "📋")])
        return InlineKeyboardMarkup(inline_keyboard=rows)
    rows.append([ibtn("Функции бота", "show_bot_functions", "📋")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.my_chat_member()
async def on_my_chat_member(update: ChatMemberUpdated, bot: Bot):
    chat = update.chat
    old_status = update.old_chat_member.status if update.old_chat_member else None
    new_status = update.new_chat_member.status
    if new_status not in ("member", "administrator"):
        return

    if old_status in ("member", "administrator", "creator"):
        return

    creator_id: int | None = None
    creator_name = "Unknown"
    await ensure_chat_database(chat.id)
    admins = [m for m in await bot.get_chat_administrators(chat.id) if m.status == "creator"]
    if admins:
        owner = admins[0].user
        creator_id = owner.id
        creator_name = owner.full_name or owner.first_name or str(creator_id)
        await db.add_moderator(
            chat.id, owner.id, owner.username, owner.first_name, level=6, founder=True
        )

    if creator_id is None:
        for m in await bot.get_chat_administrators(chat.id):
            if m.status == "administrator":
                creator_id = m.user.id
                creator_name = m.user.full_name or m.user.first_name or str(creator_id)
                await db.add_moderator(
                    chat.id, m.user.id, m.user.username, m.user.first_name,
                    level=6, founder=True,
                )
                break

    auto_approve = (await db.get_runtime_ts("auto_approve_chats") or 0.0) > 0.5 or config.auto_approve_chats
    disable_requests = (await db.get_runtime_ts("disable_access_requests") or 0.0) > 0.5
    open_access = auto_approve or disable_requests

    if open_access:
        await approve(chat.id)
    else:
        for admin_id in config.bot_admin_ids:
            try:
                await bot.send_message(
                    admin_id,
                    f"Новый чат: <b>{html.escape(chat.title or '')}</b> (<code>{chat.id}</code>)\n"
                    f"Создатель: <b>{html.escape(creator_name)}</b> (<code>{creator_id or '?'}</code>)\n\n"
                    f"Заявка на доступ уже отправлена!",
                    reply_markup=InlineKeyboardMarkup(
                        inline_keyboard=[
                            [
                                ibtn("Выдать доступ", f"approve_chat:{chat.id}", "✅"),
                                ibtn("Отклонить", f"deny_chat:{chat.id}", "❌"),
                            ]
                        ]
                    ),
                    parse_mode="HTML",
                )
            except Exception:
                pass
        add_pending(chat.id, {
            "title": chat.title,
            "owner_id": creator_id,
            "owner_name": creator_name,
        })

    try:
        bname = await bot_username(bot) or ""
        await bot.send_message(
            chat.id,
            _welcome_text(open_access, "Fresko helper"),
            reply_markup=_welcome_kb(open_access, bname),
            parse_mode="HTML",
        )
    except Exception:
        pass


@router.callback_query(F.data == "show_bot_functions")
async def show_bot_functions(c: CallbackQuery):
    await c.message.edit_text(
        _bot_functions_text(),
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn("🔙 Назад", "back_to_welcome", "◀️")],
            ]
        ),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "back_to_welcome")
async def back_to_welcome(c: CallbackQuery):
    auto_approve = (await db.get_runtime_ts("auto_approve_chats") or 0.0) > 0.5 or config.auto_approve_chats
    disable_requests = (await db.get_runtime_ts("disable_access_requests") or 0.0) > 0.5
    open_access = auto_approve or disable_requests
    bname = await bot_username(c.bot) or ""
    await c.message.edit_text(
        _welcome_text(open_access, "Fresko helper"),
        reply_markup=_welcome_kb(open_access, bname),
        parse_mode="HTML",
    )
    await c.answer()

