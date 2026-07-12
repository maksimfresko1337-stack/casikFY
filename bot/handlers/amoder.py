import asyncio

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from bot import database as db
from bot.keyboards import (
    amoder_main_kb,
    amoder_where_kb,
    mods_list_kb,
    panel_open_dm_kb,
    rules_admin_kb,
    stats_chat_kb,
)
from bot.services.mod_levels import (
    can_edit_rules,
    can_open_amoder,
    can_open_amoder_full,
    can_view_reports,
    get_mod_level,
    is_founder,
    level_name,
)
from bot.services.panel_links import bot_username, is_chat_owner, panel_start_link
from bot.services.feature_flags import get_disabled_items, is_category_enabled
from bot.services.access_settings import get_panel_hidden
from bot.services.stats_send import send_full_chat_stats
from bot.services.user_stats import send_user_stats
from bot.texts import DEFAULT_RULES
from bot.utils.callback_owner import ensure_callback_owner, with_owner
from bot.utils.inline_btn import ibtn
from bot.services.confirm_service import ask_confirm, register as register_confirm
from bot.utils.fsm_context import clear_input_state
from bot.utils.panel_edit import edit_panel
from bot.emoji_registry import e

router = Router()


class AdminStates(StatesGroup):
    waiting_mod = State()
    waiting_rules_url = State()


@router.message(Command("amoder"))
async def amoder_cmd(message: Message, state: FSMContext):
    if message.chat.type not in ("group", "supergroup"):
        await message.answer("Используйте /amoder в подключённом чате.")
        return
    chat_id = message.chat.id
    uid = message.from_user.id
    if not await can_open_amoder(message.bot, chat_id, uid):
        await message.reply(
            "Доступ с 6 уровня модератора бота или у владельца чата.",
            parse_mode="HTML",
        )
        return
    if not await is_category_enabled("amoder"):
        await message.reply(
            f"{e('⛔')} Панель /amoder временно отключена администратором бота.",
            parse_mode="HTML",
        )
        return
    await state.update_data(admin_chat_id=message.chat.id)
    await message.reply("Где открыть панель?", reply_markup=amoder_where_kb(message.from_user.id))


@router.callback_query(F.data.startswith("adm_where:chat"))
async def adm_where_chat(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    data = await state.get_data()
    chat_id = data.get("admin_chat_id")
    if not chat_id:
        await c.answer("Сначала вызовите /amoder в чате.", show_alert=True)
        return
    if not await can_open_amoder(c.bot, chat_id, c.from_user.id):
        await c.answer("Нет доступа.", show_alert=True)
        return
    full = await can_open_amoder_full(c.bot, chat_id, c.from_user.id)
    creator = await is_chat_owner(c.bot, chat_id, c.from_user.id)
    disabled = await get_disabled_items("amoder")
    disabled |= await get_panel_hidden(chat_id, "amoder", c.from_user.id, c.bot)
    kb = amoder_main_kb(
        c.from_user.id, mod_level=6, full_access=full, is_creator=creator,
        disabled=disabled,
    )
    try:
        sent = await c.bot.send_message(
            chat_id,
            f"{e('🛠')} <b>Панель администратора</b>\n"
            f"Чат: <code>{chat_id}</code>\n\n"
            f"<blockquote><i>Панель исчезнет через 5 мин. "
            f"Для постоянного доступа — «В боте (ЛС)».</i></blockquote>",
            reply_markup=kb,
            parse_mode="HTML",
        )
        await state.update_data(admin_panel_msg_id=sent.message_id)

        async def _auto_delete():
            await asyncio.sleep(300)
            try:
                await c.bot.delete_message(chat_id, sent.message_id)
            except Exception:
                pass

        asyncio.create_task(_auto_delete())
    except Exception:
        pass
    await c.answer("Панель отправлена.")


@router.callback_query(F.data.startswith("adm_where:dm"))
async def adm_where_dm(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    data = await state.get_data()
    chat_id = data.get("admin_chat_id")
    if not chat_id:
        await c.answer("Сначала вызовите /amoder в чате.", show_alert=True)
        return
    if not await can_open_amoder(c.bot, chat_id, c.from_user.id):
        await c.answer("Нет доступа.", show_alert=True)
        return
    uname = await bot_username(c.bot)
    link = panel_start_link(uname, "amoder", chat_id)
    await c.message.answer(
        "Нажмите кнопку ниже — откроется бот с панелью для этого чата:",
        reply_markup=panel_open_dm_kb(link),
    )
    await c.answer()


@router.callback_query(F.data == "adm:mute_award_notify")
async def adm_mute_award_notify(c: CallbackQuery):
    await db.set_award_notify_muted(c.from_user.id, True)
    await c.answer("Уведомления об наградах отключены.", show_alert=True)


@router.callback_query(F.data.startswith("adm:mods"))
async def adm_mods(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    data = await state.get_data()
    chat_id = data.get("admin_chat_id")
    if chat_id and not await can_open_amoder_full(c.bot, chat_id, c.from_user.id):
        await c.answer("Только владелец чата.", show_alert=True)
        return
    if not chat_id:
        await c.answer("Нет контекста чата.", show_alert=True)
        return
    mods = await db.list_moderators(chat_id)
    await edit_panel(
        c,
        f"{e('👥')} <b>Модераторы бота</b>",
        reply_markup=mods_list_kb(mods, chat_id, c.from_user.id),
    )
    await c.answer()


@router.callback_query(F.data.startswith("adm:add_mod"))
async def adm_add_mod(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    await state.set_state(AdminStates.waiting_mod)
    await edit_panel(
        c,
        f"{e('👥')} Введите ID или перешлите сообщение пользователя:",
        reply_markup=None,
    )
    await c.answer()


@router.message(AdminStates.waiting_mod)
async def adm_mod_input(message: Message, state: FSMContext):
    data = await state.get_data()
    chat_id = data.get("admin_chat_id")
    if not chat_id:
        await clear_input_state(state)
        return

    from bot.utils.helpers import forwarded_user_id
    from bot.utils.user_resolve import USER_NOT_FOUND, resolve_user_id

    user_id = forwarded_user_id(message)
    if not user_id and message.text:
        user_id = await resolve_user_id(
            message.bot,
            chat_id,
            message.text,
            reply_user=message.reply_to_message.from_user
            if message.reply_to_message and message.reply_to_message.from_user
            else None,
        )

    if not user_id:
        await message.reply(
            f"Отправьте ID, @username, тег или перешлите сообщение пользователя.\n"
            f"<i>{USER_NOT_FOUND}</i>",
            parse_mode="HTML",
        )
        return

    try:
        cm = await message.bot.get_chat_member(chat_id, user_id)
        u = cm.user
        await db.add_moderator(chat_id, u.id, u.username, u.first_name)
        lvl = await get_mod_level(chat_id, u.id)
        from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="Настроить уровень",
                        callback_data=with_owner(
                            f"adm:mod:{u.id}", message.from_user.id
                        ),
                    )
                ],
                [
                    InlineKeyboardButton(
                        text="К списку модераторов",
                        callback_data=with_owner("adm:mods", message.from_user.id),
                    )
                ],
            ]
        )
        await message.reply(
            f"{e('✅')} {u.first_name} назначен модератором "
            f"(уровень {lvl}: {level_name(lvl)}).",
            reply_markup=kb,
            parse_mode="HTML",
        )
    except Exception as err:
        await message.reply(
            f"Не удалось: {err}. Пользователь должен быть в чате.",
            parse_mode="HTML",
        )
    await clear_input_state(state)


@router.callback_query(F.data.regexp(r"^adm:mod:\d+"))
async def adm_mod_detail(c: CallbackQuery, state: FSMContext):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    data_key, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    uid = int(data_key.split(":")[2])
    data = await state.get_data()
    chat_id = data.get("admin_chat_id")
    if not chat_id:
        await c.answer("Нет контекста чата.", show_alert=True)
        return
    lvl = await get_mod_level(chat_id, uid)
    name = str(uid)
    try:
        cm = await c.bot.get_chat_member(chat_id, uid)
        u = cm.user
        name = u.full_name or u.first_name or str(uid)
    except Exception:
        pass
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="➖ Уровень",
                    callback_data=with_owner(f"adm:modlvl:{uid}:down", c.from_user.id),
                ),
                InlineKeyboardButton(
                    text="➕ Уровень",
                    callback_data=with_owner(f"adm:modlvl:{uid}:up", c.from_user.id),
                ),
            ],
            [
                InlineKeyboardButton(
                    text="Разжаловать",
                    callback_data=with_owner(f"adm:demote:{uid}", c.from_user.id),
                )
            ],
            [ibtn("Назад", with_owner("adm:mods", c.from_user.id), "◀️")],
        ]
    )
    await c.message.edit_text(
        f"{e('👤')} <b>{name}</b>\n"
        f"ID: <code>{uid}</code>\n"
        f"Уровень: <b>({lvl}) {level_name(lvl)}</b>",
        reply_markup=kb,
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("adm:modlvl:"))
async def adm_mod_level(c: CallbackQuery, state: FSMContext):
    data_key, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    parts = data_key.split(":")
    if len(parts) < 4:
        await c.answer()
        return
    uid = int(parts[2])
    direction = parts[3]
    data = await state.get_data()
    chat_id = data.get("admin_chat_id")
    if not chat_id:
        await c.answer("Нет чата.", show_alert=True)
        return
    if not await can_open_amoder_full(c.bot, chat_id, c.from_user.id):
        await c.answer("Только владелец чата.", show_alert=True)
        return
    lvl = await get_mod_level(chat_id, uid)
    if await is_founder(chat_id, uid):
        await c.answer("Нельзя изменить уровень создателя чата.", show_alert=True)
        return
    if direction == "up":
        new_lvl = min(6, lvl + 1) if lvl else 1
    else:
        new_lvl = max(0, lvl - 1)
    if new_lvl == 0:
        if not await db.remove_moderator(chat_id, uid):
            await c.answer("Нельзя снять создателя чата.", show_alert=True)
            return
    else:
        try:
            cm = await c.bot.get_chat_member(chat_id, uid)
            u = cm.user
            await db.set_moderator_level(
                chat_id, uid, new_lvl, u.username, u.first_name
            )
        except Exception:
            await db.set_moderator_level(chat_id, uid, new_lvl)
    await adm_mod_detail(c, state)


@router.callback_query(F.data.startswith("adm:demote:"))
async def adm_demote(c: CallbackQuery, state: FSMContext):
    data_key, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    uid = int(data_key.split(":")[2])
    data = await state.get_data()
    chat_id = data.get("admin_chat_id")
    if chat_id:
        if not await db.remove_moderator(chat_id, uid):
            await c.answer("Нельзя снять создателя чата.", show_alert=True)
            return
    await c.answer("Снят с должности.")
    await adm_mods(c, state)


@router.callback_query(F.data.startswith("adm:stats"))
async def adm_stats(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    data = await state.get_data()
    chat_id = data.get("admin_chat_id")
    if chat_id and not await can_open_amoder_full(c.bot, chat_id, c.from_user.id):
        await c.answer("Статистика — только владелец.", show_alert=True)
        return
    if not chat_id:
        await c.answer("Откройте панель из чата через /amoder.", show_alert=True)
        return
    await send_full_chat_stats(
        c.bot,
        chat_id,
        c.message.chat.id,
        reply_markup=stats_chat_kb(chat_id, c.from_user.id),
    )
    await c.answer()


@router.callback_query(F.data.startswith("adm:rules_link"))
async def adm_rules_link(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    data = await state.get_data()
    chat_id = data.get("admin_chat_id")
    if chat_id and not await can_edit_rules(chat_id, c.from_user.id, c.bot):
        await c.answer("Нет прав.", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_rules_url)
    await edit_panel(
        c,
        f"{e('🔗')} Отправьте URL правил чата\n"
        f"<i>Telegram-пост, канал или внешняя страница.</i>",
        reply_markup=None,
    )
    await c.answer()


@router.callback_query(F.data.startswith("adm:rules_edit"))
async def adm_rules_edit(c: CallbackQuery, state: FSMContext):
    await adm_rules_link(c, state)


@router.callback_query(F.data.startswith("adm:rules_del"))
async def adm_rules_del(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    data = await state.get_data()
    chat_id = data.get("admin_chat_id")
    if chat_id and not await can_edit_rules(chat_id, c.from_user.id, c.bot):
        await c.answer("Нет прав.", show_alert=True)
        return
    if not chat_id:
        await c.answer("Нет чата.", show_alert=True)
        return
    kb = await ask_confirm(
        c.from_user.id,
        chat_id,
        "rules_del",
        {
            "kind": "rules_del",
            "chat_id": chat_id,
            "user_id": c.from_user.id,
            "back_kb": rules_admin_kb(c.from_user.id),
            "cancel_text": f"{e('❌')} Удаление правил отменено.",
        },
    )
    await c.message.edit_text(
        f"{e('⚠️')} <b>Удалить правила чата?</b>\n"
        f"<i>Будут сброшены на стандартные.</i>",
        reply_markup=kb,
        parse_mode="HTML",
    )
    await c.answer()


async def _confirm_rules_del(c: CallbackQuery, payload: dict, state: FSMContext) -> None:
    from bot.services.chat_settings_helpers import set_rules_url

    chat_id = payload.get("chat_id")
    if chat_id:
        await set_rules_url(chat_id, None)
        await db.set_chat_rules(chat_id, None)
    back_kb = payload.get("back_kb")
    await c.message.edit_text(
        f"{e('✅')} Правила удалены.",
        reply_markup=back_kb,
        parse_mode="HTML",
    )


register_confirm("rules_del", _confirm_rules_del)


@router.callback_query(F.data == "adm:rules")
async def adm_rules(c: CallbackQuery, state: FSMContext):
    data_key, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    data = await state.get_data()
    chat_id = data.get("admin_chat_id")
    if chat_id and not await can_edit_rules(chat_id, c.from_user.id, c.bot):
        await c.answer("Правила доступны с 5 уровня.", show_alert=True)
        return
    from bot.services.chat_settings_helpers import get_rules_url

    rules_url = await get_rules_url(chat_id) if chat_id else ""
    if rules_url:
        body = (
            f"{e('📜')} <b>Правила чата</b>\n\n"
            f"Ссылка: <code>{rules_url}</code>\n\n"
            f"<i>Пользователи видят кнопку «Правила чата».</i>"
        )
    else:
        body = (
            f"{e('📜')} <b>Правила чата</b>\n\n"
            f"<i>Ссылка не установлена. Нажмите «Установить ссылку».</i>"
        )
    await c.message.edit_text(
        body,
        reply_markup=rules_admin_kb(c.from_user.id),
        parse_mode="HTML",
    )
    await c.answer()


@router.message(AdminStates.waiting_rules_url, F.chat.type == "private")
async def adm_rules_url_save(message: Message, state: FSMContext):
    from bot.services.chat_settings_helpers import set_rules_url

    data = await state.get_data()
    chat_id = data.get("admin_chat_id")
    url = (message.text or "").strip()
    if chat_id and url:
        if not url.startswith(("http://", "https://", "tg://", "t.me/")):
            if url.startswith("t.me"):
                url = "https://" + url
            else:
                await message.reply("Укажите корректный URL (https://...).")
                return
        await set_rules_url(chat_id, url)
        await message.reply(
            f"{e('✅')} Ссылка на правила сохранена.",
            parse_mode="HTML",
        )
    await clear_input_state(state)


def _reports_list_kb(reports: list[dict], owner_id: int):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    rows = []
    for r in reports[:20]:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"#{r['id']} от {r['reporter_id']}",
                    callback_data=with_owner(f"adm:rep:{r['id']}", owner_id),
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text="◀️ Назад",
                callback_data=with_owner("adm:back", owner_id),
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def send_reports_panel_dm(
    message: Message,
    state: FSMContext,
    chat_id: int,
    user_id: int,
) -> None:
    if not await can_view_reports(chat_id, user_id, message.bot):
        await message.answer(
            "Репорты доступны с 3 уровня модератора.",
            parse_mode="HTML",
        )
        return
    await state.update_data(
        moder_chat_id=chat_id,
        admin_chat_id=chat_id,
        dm_screen="moder_panel",
    )
    reports = await db.list_open_reports(chat_id)
    if not reports:
        await message.answer("Нет открытых репортов.", parse_mode="HTML")
        return
    await message.answer(
        f"Репорты чата <code>{chat_id}</code>:",
        reply_markup=_reports_list_kb(reports, user_id),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("adm:reports"))
async def adm_reports(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return

    data = await state.get_data()
    chat_id = data.get("admin_chat_id")
    if chat_id and not await can_view_reports(chat_id, c.from_user.id, c.bot):
        await c.answer("Репорты доступны с 3 уровня.", show_alert=True)
        return
    reports = await db.list_open_reports(chat_id) if chat_id else []
    if not reports:
        await c.message.edit_text("Нет открытых репортов.")
        await c.answer()
        return
    await c.message.edit_text(
        "Репорты:",
        reply_markup=_reports_list_kb(reports, c.from_user.id),
    )
    await c.answer()


@router.callback_query(F.data.startswith("adm:rep:"))
async def adm_rep_detail(c: CallbackQuery, state: FSMContext):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
    import datetime

    data_key, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    rid = int(data_key.split(":")[2])
    data = await state.get_data()
    chat_id = data.get("admin_chat_id")
    reports = await db.list_open_reports(chat_id) if chat_id else []
    rep = next((x for x in reports if x["id"] == rid), None)
    if not rep:
        await c.answer("Не найден.")
        return
    t = datetime.datetime.fromtimestamp(rep["created_at"]).strftime("%d.%m.%Y %H:%M")
    text = (
        f"Репорт #{rid}\n"
        f"Сообщение: {rep['message_link']}\n"
        f"На кого: {rep['target_id']}\n"
        f"Кто: {rep['reporter_id']}\n"
        f"Время: {t}\n"
        f"Текст: {rep.get('message_text', '')[:200]}"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Закрыть обращение",
                    callback_data=with_owner(f"adm:repclose:{rid}", c.from_user.id),
                )
            ]
        ]
    )
    await c.message.edit_text(text, reply_markup=kb)
    await c.answer()


@router.callback_query(F.data.startswith("adm:repclose:"))
async def adm_rep_close(c: CallbackQuery):
    data_key, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    rid = int(data_key.split(":")[2])
    await db.close_report(rid)
    await c.message.edit_text(f"{e('✅')} Обращение закрыто.", parse_mode="HTML")
    await c.answer()


@router.callback_query(F.data.startswith("adm:back"))
async def adm_back(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return

    data = await state.get_data()
    chat_id = data.get("admin_chat_id")
    if not chat_id:
        await c.answer("Сначала вызовите /amoder в чате.", show_alert=True)
        return
    lvl = await get_mod_level(chat_id, c.from_user.id)
    if data.get("dm_screen") == "moder_panel":
        from bot.keyboards import moder_main_kb

        title = f"{e('🛡')} Панель модератора\nЧат: <code>{chat_id}</code>"
        disabled = await get_disabled_items("moder")
        disabled |= await get_panel_hidden(chat_id, "moder", c.from_user.id, c.bot)
        markup = moder_main_kb(c.from_user.id, mod_level=lvl, disabled=disabled)
    else:
        title = (
            f"{e('🛠')} <b>Панель администратора</b>\n"
            f"Чат: <code>{chat_id}</code>\n\n"
            f"{e('ℹ️')} <i>Бот обновляется почти каждый день, дорабатываются все баги и "
            f"недочёты, а также добавляются новые функции!</i>"
        )
        full = await can_open_amoder_full(c.bot, chat_id, c.from_user.id)
        creator = await is_chat_owner(c.bot, chat_id, c.from_user.id)
        disabled = await get_disabled_items("amoder")
        disabled |= await get_panel_hidden(chat_id, "amoder", c.from_user.id, c.bot)
        markup = amoder_main_kb(
            c.from_user.id,
            mod_level=lvl,
            full_access=full,
            is_creator=creator,
            disabled=disabled,
        )
    try:
        await edit_panel(c, title, reply_markup=markup)
    except Exception:
        await c.message.answer(title, reply_markup=markup, parse_mode="HTML")
    await c.answer()
