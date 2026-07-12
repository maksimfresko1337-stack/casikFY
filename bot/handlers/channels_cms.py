"""Подключение каналов для CMS (только BOT_ADMIN_IDS)."""

from aiogram import F, Router
from aiogram.enums import ChatMemberStatus, ChatType
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    ChatJoinRequest,
    ChatMemberUpdated,
    InlineKeyboardMarkup,
    Message,
)

from bot import database as db
from bot import db_admin as dba
from bot.config import config
from bot.emoji_registry import e
from bot.utils.cms_ui import block, screen
from bot.handlers.bot_admin import is_bot_admin
from bot.cms_keyboards import (
    bot_admin_back_kb,
    channel_menu_kb,
    channel_settings_kb,
    channels_list_kb,
)
from bot.services.formatted_send import send_formatted_message
from bot.states.cms_states import ChannelStates

router = Router()

_CAPTCHA_DEFAULT_TEXT = (
    "👋 Заявка на вступление\n\n"
    "Нажмите кнопку ниже, чтобы подтвердить, что вы не бот."
)


async def _show_channels_list(message: Message, user_id: int, *, edit: bool = False) -> None:
    channels = await dba.list_user_channels(user_id)
    text = screen(
        "Ваши каналы",
        "Выберите канал или подключите новый."
        if channels
        else "Пока нет каналов — нажмите «Добавить».",
    )
    kb = channels_list_kb(channels)
    if edit:
        await message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    else:
        await message.answer(text, reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data == "badm:channels")
async def badm_channels(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await _show_channels_list(c.message, c.from_user.id, edit=True)
    await c.answer()


@router.callback_query(F.data == "badm:ch_add")
async def badm_ch_add(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(ChannelStates.waiting_channel_input)
    await state.update_data(channel_panel=None)
    await c.message.edit_text(
        f"{e('📢')} <b>Подключение канала</b>\n\n"
        "Перешлите любой пост из канала <b>или</b> отправьте @username канала.\n\n"
        "Бот должен быть админом с правами:\n"
        "✅ Публикация · ✅ Редактирование · ✅ Удаление",
        reply_markup=bot_admin_back_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "badm:ch_settings")
async def badm_ch_settings(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        return
    au = await dba.get_admin_user(c.from_user.id)
    tz = au.get("timezone") or "UTC+3"
    active = au.get("active_channel_id") or "—"
    await c.message.edit_text(
        f"{e('⚙️')} <b>Настройки контента</b>\n\n"
        f"Часовой пояс: <code>{tz}</code>\n"
        f"Активный канал: <code>{active}</code>",
        reply_markup=bot_admin_back_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.message(ChannelStates.waiting_channel_input, F.chat.type == "private")
async def channel_input(message: Message, state: FSMContext):
    data = await state.get_data()
    from_panel = data.get("channel_panel") == "chpanel"

    channel_id = None
    fwd_chat = message.forward_from_chat
    if not fwd_chat and message.forward_origin:
        origin = message.forward_origin
        if getattr(origin, "chat", None):
            fwd_chat = origin.chat
    if fwd_chat and fwd_chat.type in (ChatType.CHANNEL, ChatType.SUPERGROUP):
        channel_id = fwd_chat.id
    elif message.text and message.text.strip().startswith("@"):
        username = message.text.strip().lstrip("@")
        try:
            chat = await message.bot.get_chat(f"@{username}")
            if chat.type not in (ChatType.CHANNEL, ChatType.SUPERGROUP):
                await message.answer(
                    f"{e('❌')} Это не канал. Укажите @username канала.",
                    parse_mode="HTML",
                )
                return
            channel_id = chat.id
        except Exception:
            await message.answer(
                f"{e('❌')} Канал не найден. Проверьте @username.",
                parse_mode="HTML",
            )
            return
    else:
        await message.answer(
            f"{e('❌')} Перешлите пост из канала или отправьте @username.",
            parse_mode="HTML",
        )
        return

    me = await message.bot.get_me()
    try:
        member = await message.bot.get_chat_member(channel_id, me.id)
    except Exception:
        await message.answer(
            f"{e('❌')} Не удалось проверить права бота в канале.",
            parse_mode="HTML",
        )
        return

    if member.status != ChatMemberStatus.ADMINISTRATOR:
        await message.answer(
            f"{e('❌')} Бот не является администратором канала.\n"
            "Добавьте бота с правами:\n"
            "✅ Публикация сообщений\n"
            "✅ Редактирование сообщений\n"
            "✅ Удаление сообщений",
            parse_mode="HTML",
        )
        return

    if not (
        getattr(member, "can_post_messages", False)
        and getattr(member, "can_edit_messages", False)
        and getattr(member, "can_delete_messages", False)
    ):
        await message.answer(
            f"{e('❌')} У бота недостаточно прав в канале.\n"
            "Нужны: публикация, редактирование и удаление сообщений.",
            parse_mode="HTML",
        )
        return

    chat_info = await message.bot.get_chat(channel_id)
    count = await message.bot.get_chat_member_count(channel_id)
    title = chat_info.title or "Канал"
    username = chat_info.username

    await dba.save_channel(
        channel_id,
        title,
        username,
        message.from_user.id,
        count,
    )
    await dba.set_active_channel(message.from_user.id, channel_id)
    await state.clear()

    uname = f"@{username}" if username else "—"
    if from_panel:
        from bot.cms_keyboards import channel_panel_list_kb

        channels = await dba.list_user_channels(message.from_user.id)
        await message.answer(
            f"{e('✅')} Канал <b>{title}</b> подключён!\n"
            f"👥 Подписчики: <b>{count}</b>\n"
            f"🆔 ID: <code>{channel_id}</code>\n"
            f"🔗 {uname}",
            reply_markup=channel_panel_list_kb(channels),
            parse_mode="HTML",
        )
        return

    await message.answer(
        f"{e('✅')} Канал <b>{title}</b> успешно подключён!\n"
        f"👥 Подписчики: <b>{count}</b>\n"
        f"🆔 ID: <code>{channel_id}</code>\n"
        f"🔗 {uname}",
        reply_markup=channel_menu_kb(channel_id),
        parse_mode="HTML",
    )


@router.chat_join_request()
async def on_chat_join_request(event: ChatJoinRequest):
    channel_id = event.chat.id
    uid = event.from_user.id
    settings = await dba.get_channel_settings(channel_id)
    await dba.record_join_event(channel_id, uid, "request")

    captcha = settings.get("captcha_enabled", False)

    if captcha:
        from bot.utils.inline_btn import ibtn

        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn("✅ Подтвердить", f"cap:ok:{channel_id}", "✅")]
            ]
        )
        await dba.add_pending_join(channel_id, uid)
        try:
            await send_formatted_message(
                event.bot,
                uid,
                _CAPTCHA_DEFAULT_TEXT,
                [],
                reply_markup=kb,
            )
        except Exception:
            pass
        if not settings.get("auto_approve_requests"):
            return

    if settings.get("auto_approve_requests") and not captcha:
        try:
            await event.approve()
            await dba.record_join_event(channel_id, uid, "approved")
        except Exception:
            pass


@router.callback_query(F.data.startswith("channel:"))
async def channel_open(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    parts = c.data.split(":")
    if len(parts) < 2:
        return

    if parts[1] == "stats" and len(parts) >= 3:
        cid = int(parts[2])
        ch = await dba.get_channel(cid)
        if not ch:
            await c.answer("Канал не найден", show_alert=True)
            return
        st = await dba.channel_cms_stats(cid)
        det = await dba.channel_detailed_stats(cid)
        refs = await db.channel_referral_stats(cid, days=7)
        ref_lines = ""
        if refs:
            ref_lines = "\n<b>Реф. ссылки (7 дн.):</b>\n"
            for r in refs[:8]:
                lid = r["link_id"] or "—"
                ref_lines += f"· <code>{lid[:24]}</code>: <b>{r['cnt']}</b>\n"
        try:
            subs = await c.bot.get_chat_member_count(cid)
            await dba.snapshot_subscribers(cid, subs)
        except Exception:
            subs = ch.get("subscriber_count", "—")
        settings = await dba.get_channel_settings(cid)
        auto = "✅" if settings.get("auto_approve_requests") else "⬜"
        cap = "✅" if settings.get("captcha_enabled") else "⬜"
        await c.message.edit_text(
            f"{e('📊')} <b>{ch['title']}</b>\n\n"
            f"👥 Подписчиков: <b>{subs}</b>\n"
            f"🆔 <code>{cid}</code>\n\n"
            f"📥 Заявки сегодня: <b>{det['requests_today']}</b>\n"
            f"📥 Заявки за месяц: <b>{det['requests_month']}</b>\n"
            f"➕ Входов сегодня: <b>{det['joins_today']}</b> · "
            f"➖ Отписок сегодня: <b>{det['leaves_today']}</b>\n"
            f"➖ Отписок за месяц: <b>{det['leaves_month']}</b> · "
            f"Δ подписчиков: <b>{det.get('net_unsubs_snapshot', 0)}</b>\n"
            f"{ref_lines}\n"
            f"📝 Посты: ⏳ {st['posts_scheduled']} · "
            f"✅ {st['posts_published']}\n"
            f"🎁 Розыгрыши: активно {st['giveaways_active']} / "
            f"всего {st['giveaways_total']}\n"
            f"⚙️ Автозаявки: {auto} · Капча: {cap}",
            reply_markup=channel_menu_kb(cid),
            parse_mode="HTML",
        )
        await c.answer()
        return

    if parts[1] == "set" and len(parts) >= 3:
        cid = int(parts[2])
        ch = await dba.get_channel(cid)
        if not ch:
            await c.answer("Канал не найден", show_alert=True)
            return
        settings = await dba.get_channel_settings(cid)
        auto = settings.get("auto_approve_requests", False)
        await c.message.edit_text(
            f"{e('⚙️')} <b>Настройки — {ch['title']}</b>\n\n"
            f"· <b>Автопринятие заявок</b>: "
            f"{'включено ✅' if auto else 'выключено ⬜'}\n"
            f"· <b>Капча</b>: "
            f"{'вкл ✅' if settings.get('captcha_enabled') else 'выкл ⬜'}\n"
            f"<i>Бот должен быть админом канала с правом "
            f"приглашать пользователей.</i>",
            reply_markup=channel_settings_kb(cid, settings),
            parse_mode="HTML",
        )
        await c.answer()
        return

    if parts[1] == "toggle" and len(parts) >= 4:
        cid = int(parts[3])
        settings = await dba.get_channel_settings(cid)
        if parts[2] == "auto":
            new_val = not settings.get("auto_approve_requests", False)
            settings = await dba.update_channel_settings(
                cid, auto_approve_requests=new_val
            )
        elif parts[2] == "cap":
            new_val = not settings.get("captcha_enabled", False)
            settings = await dba.update_channel_settings(
                cid, captcha_enabled=new_val
            )
        else:
            await c.answer()
            return
        ch = await dba.get_channel(cid)
        title = ch["title"] if ch else str(cid)
        await c.message.edit_text(
            f"{e('⚙️')} <b>Настройки — {title}</b>\n\n"
            f"· Автозаявки: {'✅' if settings.get('auto_approve_requests') else '⬜'}\n"
            f"· Капча: {'✅' if settings.get('captcha_enabled') else '⬜'}",
            reply_markup=channel_settings_kb(cid, settings),
            parse_mode="HTML",
        )
        await c.answer("Сохранено")
        return

    if parts[1] == "refresh" and len(parts) >= 3:
        cid = int(parts[2])
        try:
            count = await c.bot.get_chat_member_count(cid)
            ch = await dba.get_channel(cid)
            if ch:
                await dba.save_channel(
                    cid,
                    ch["title"],
                    ch.get("username"),
                    ch["owner_id"],
                    count,
                )
            await c.answer(f"Обновлено: {count} подписчиков")
        except Exception as ex:
            await c.answer(f"Ошибка: {ex}", show_alert=True)
        return

    channel_id = int(parts[1])
    ch = await dba.get_channel(channel_id)
    if not ch:
        await c.answer("Канал не найден", show_alert=True)
        return

    await dba.set_active_channel(c.from_user.id, channel_id)
    await state.update_data(active_channel_id=channel_id)

    try:
        count = await c.bot.get_chat_member_count(channel_id)
    except Exception:
        count = ch.get("subscriber_count", "?")

    uname = f"@{ch['username']}" if ch.get("username") else "—"
    await c.message.edit_text(
        f"{e('📢')} <b>{ch['title']}</b>\n"
        f"{uname} · 👥 {count}",
        reply_markup=channel_menu_kb(channel_id),
        parse_mode="HTML",
    )
    await c.answer()


@router.chat_member()
async def on_channel_member(update: ChatMemberUpdated):
    channel_id = update.chat.id
    if update.chat.type != ChatType.CHANNEL:
        return
    if not await dba.is_managed_channel(channel_id):
        return
    old = update.old_chat_member.status
    new = update.new_chat_member.status
    uid = update.new_chat_member.user.id
    if old in (ChatMemberStatus.LEFT, ChatMemberStatus.KICKED) and new == ChatMemberStatus.MEMBER:
        await dba.record_join_event(channel_id, uid, "join")
        ch = await dba.get_channel(channel_id)
        link_id = ""
        inv = getattr(update, "invite_link", None)
        if inv:
            link_id = getattr(inv, "invite_link", None) or str(getattr(inv, "name", "") or "")
        await db.record_channel_join(
            ch.get("owner_id") or channel_id if ch else channel_id,
            channel_id,
            uid,
            link_id=link_id or None,
        )
    elif old == ChatMemberStatus.MEMBER and new in (
        ChatMemberStatus.LEFT,
        ChatMemberStatus.KICKED,
    ):
        await dba.record_join_event(channel_id, uid, "leave")
