"""Панель владельца бота: /admin — только BOT_ADMIN_IDS."""

import asyncio
import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from bot import db_admin as dba
from bot import database as db
from bot.config import config
from bot.emoji_registry import e
from bot.utils.inline_btn import ibtn, ibtn_url
from bot.services.chat_approvals import pending as pending_chats, all_approved
from bot.services.ai_moderation import check_with_ai, is_ai_available
from bot.utils.callback_owner import ensure_callback_owner
from bot.utils.inline_btn import ibtn
from bot.utils.cms_ui import block, screen
from bot.utils.helpers import escape_html
from bot.services.confirm_service import ask_confirm, register as register_confirm
from bot.cms_keyboards import (
    bot_admin_back_kb,
    bot_admin_cms_kb,
    bot_admin_feature_cat_kb,
    bot_admin_features_kb,
    bot_admin_main_kb,
    bot_admin_settings_kb,
    bot_admin_stats_kb,
    bot_admin_users_kb,
    broadcast_confirm_kb,
    broadcast_target_kb,
)
from bot.states.cms_states import BroadcastStates

router = Router()
log = logging.getLogger(__name__)


class AdminAiTestStates(StatesGroup):
    waiting_text = State()


class BotSettingsStates(StatesGroup):
    waiting_timezone = State()


class GameMgmtStates(StatesGroup):
    waiting_user = State()
    waiting_amount = State()
    waiting_chat = State()


def is_bot_admin(user_id: int) -> bool:
    return user_id in config.bot_admin_ids


async def _chat_titles(bot, chat_ids: list[int]) -> dict[int, str]:
    out: dict[int, str] = {}
    for cid in chat_ids:
        try:
            ch = await bot.get_chat(cid)
            out[cid] = ch.title or str(cid)
        except Exception:
            out[cid] = str(cid)
    return out


async def _runtime_flags() -> tuple[bool, bool]:
    auto_approve = (await db.get_runtime_ts("auto_approve_chats") or 0.0) > 0.5
    requests_disabled = (await db.get_runtime_ts("disable_access_requests") or 0.0) > 0.5
    return auto_approve, not requests_disabled


def _settings_panel_text(
    auto_approve: bool,
    access_requests_enabled: bool,
    *,
    timezone: str = "Europe/Moscow",
) -> str:
    auto_st = "включён — новые чаты сразу получают доступ" if auto_approve else "выключен"
    req_st = "включены" if access_requests_enabled else "отключены — чаты подключаются без заявки"
    from bot.utils.timezone import tz_label

    tz_disp = f"{timezone} ({tz_label(timezone)})"
    return screen(
        "Настройки бота",
        "",
        block(
            "Доступ к чатам",
            f"Открытый доступ: <b>{auto_st}</b>",
            f"Заявки в чатах: <b>{req_st}</b>",
        ),
        block(
            "Часовой пояс",
            f"Текущий: <code>{tz_disp}</code>",
            "<i>IANA: Europe/Moscow, Europe/Kiev, Asia/Almaty…</i>",
        ),
        block(
            "Инструменты",
            "Функции панелей, ссылки «Бесплатный ключ».",
        ),
    )


async def _show_settings_panel(message_or_c, *, edit: bool = True) -> None:
    auto_approve, access_requests_enabled = await _runtime_flags()
    from bot.utils.timezone import get_bot_timezone_name

    tz = await get_bot_timezone_name()
    text = _settings_panel_text(
        auto_approve, access_requests_enabled, timezone=tz
    )
    kb = bot_admin_settings_kb(auto_approve, access_requests_enabled)
    if edit:
        await message_or_c.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    else:
        await message_or_c.answer(text, reply_markup=kb, parse_mode="HTML")


async def admin_panel_text() -> str:
    st = await dba.global_bot_stats()
    overview = _stats_overview(st)
    return (
        f"{overview}\n"
        f"<blockquote><i>{e('🛠')} Выберите раздел в меню ниже.</i></blockquote>"
    )


def _stats_overview(st: dict) -> str:
    sub_pct = (
        round(100 * st["subscribed"] / st["users"], 1) if st["users"] else 0
    )
    return (
        f"{e('📊')} <b>Мониторинг бота</b>\n\n"
        f"{e('👥')} <b>Пользователей в боте:</b> {st['users']}\n"
        f"{e('🗨')} <b>Чатов где бот админ:</b> {st.get('admin_chats', st.get('approved_chats', 0))}\n"
        f"{e('✅')} <b>Пользователей не удаливших бота:</b> {st.get('active_users', st['users'])}\n"
        f"{e('⏳')} <b>Активных за 7 дней:</b> {st.get('weekly_active', 0)}\n"
        f"{e('📢')} <b>Подписано на основной канал:</b> {sub_pct}%\n"
        f"{e('💎')} <b>Премиум пользователей:</b> {st.get('premium_count', 0)}\n\n"
        f"<blockquote><i>Тикеты: {st['tickets_open']}/{st['tickets_total']} · "
        f"Контент-каналов: {st['channels']} · Business: {st.get('business_accounts', 0)} · "
        f"Игроков Р: {st.get('games_work_players', 0)}</i></blockquote>"
    )


def _stats_tickets(st: dict) -> str:
    return (
        f"{e('🎫')} <b>Тикеты</b>\n\n"
        f"· Открыто: <b>{st['tickets_open']}</b>\n"
        f"· Закрыто: <b>{st['tickets_closed']}</b>\n"
        f"· Всего: <b>{st['tickets_total']}</b>\n\n"
        f"Группа тикетов:\n<code>{config.ticket_group_id}</code>"
    )


def _stats_cms(st: dict) -> str:
    return (
        f"{e('📝')} <b>Управление контентом</b>\n\n"
        f"· Подключённых каналов: <b>{st['channels']}</b>\n"
        f"· Черновики постов: <b>{st['posts_draft']}</b>\n"
        f"· Запланировано: <b>{st['posts_scheduled']}</b>\n"
        f"· Опубликовано: <b>{st['posts_published']}</b>\n"
        f"· Активных розыгрышей: <b>{st['giveaways_active']}</b>\n"
        f"· Завершённых: <b>{st['giveaways_finished']}</b>\n"
        f"· Участников: <b>{st['giveaway_participants']}</b>"
    )


def _stats_games(st: dict, *, per_chat: list | None = None) -> str:
    won = int(st.get("games_casino_won") or 0)
    lost = int(st.get("games_casino_lost") or 0)
    treasury = int(st.get("games_treasury_total") or 0)
    lines = [
        f"{e('🎮')} <b>Мини-игры (сводка)</b>\n\n",
        f"· Игроков Р: <b>{st.get('games_work_players', 0)}</b>\n",
        f"· Игроков Лин: <b>{st.get('games_lin_players', 0)}</b>\n",
        f"· Казино выиграно: <b>{won:,}</b> ₽\n",
        f"· Казино проиграно: <b>{lost:,}</b> ₽\n",
        f"· Казна (сумма по чатам): <b>{treasury:,}</b> ₽\n",
    ]
    if per_chat:
        lines.append("\n<b>По чатам:</b>\n")
        for row in per_chat[:12]:
            cid = row["chat_id"]
            lines.append(
                f"· <code>{cid}</code>: Р {row['players']}, Лин {row['lin']}, "
                f"казна {row['treasury']:,} ₽\n"
            )
    lines.append(
        f"\n<blockquote><i>Агрегация по одобренным чатам.</i></blockquote>"
    )
    return "".join(lines)


def _stats_chats(st: dict) -> str:
    chats = ", ".join(str(x) for x in config.allowed_chat_ids)
    return (
        f"{e('💬')} <b>Чаты и каналы</b>\n\n"
        f"· Разрешённых групп: <b>{len(config.allowed_chat_ids)}</b>\n"
        f"<code>{chats}</code>\n\n"
        f"· Канал подписки: <code>{config.channel_id}</code>\n"
        f"· Группа тикетов: <code>{config.ticket_group_id}</code>\n\n"
        f"· Участников (записей): <b>{st['chat_members']}</b>\n"
        f"· Сообщений за 24ч: <b>{st['msgs_24h']}</b>"
    )


@router.message(Command("admin"), F.chat.type == "private")
async def cmd_admin(message: Message, state: FSMContext):
    if not is_bot_admin(message.from_user.id):
        return
    await state.clear()
    await dba.ensure_admin_user(message.from_user.id)
    await message.answer(
        await admin_panel_text(),
        reply_markup=bot_admin_main_kb(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "badm:home")
async def badm_home(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await state.clear()
    await c.message.edit_text(
        await admin_panel_text(),
        reply_markup=bot_admin_main_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "badm:cat:cms")
async def badm_cat_cms(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await state.clear()
    await c.message.edit_text(
        screen("Управление контентом", "", "Каналы, рассылки и комментарии к постам."),
        reply_markup=bot_admin_cms_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "badm:cat:users")
async def badm_cat_users(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await state.clear()
    await c.message.edit_text(
        screen("Пользователи", "", "Участники чатов, текст Iris и начисления в играх."),
        reply_markup=bot_admin_users_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "badm:cat:settings")
async def badm_cat_settings(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await state.clear()
    await _show_settings_panel(c)
    await c.answer()


@router.callback_query(F.data == "badm:stats")
async def badm_stats(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    st = await dba.global_bot_stats()
    await c.message.edit_text(
        _stats_overview(st),
        reply_markup=bot_admin_stats_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "badm:stats:tickets")
async def badm_stats_tickets(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        return
    st = await dba.global_bot_stats()
    await c.message.edit_text(
        _stats_tickets(st),
        reply_markup=bot_admin_stats_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "badm:stats:cms")
async def badm_stats_cms(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        return
    st = await dba.global_bot_stats()
    await c.message.edit_text(
        _stats_cms(st),
        reply_markup=bot_admin_stats_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "badm:stats:games")
async def badm_stats_games(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    st = await dba.global_bot_stats()
    per_chat = await dba.per_chat_games_stats()
    await c.message.edit_text(
        _stats_games(st, per_chat=per_chat),
        reply_markup=bot_admin_stats_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "badm:stats:chats")
async def badm_stats_chats(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        return
    st = await dba.global_bot_stats()
    await c.message.edit_text(
        _stats_chats(st),
        reply_markup=bot_admin_stats_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "badm:broadcast")
async def badm_broadcast_start(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(BroadcastStates.waiting_target)
    await c.message.edit_text(
        f"{e('📣')} <b>Рассылка</b>\n\n"
        "Кому отправить сообщение?",
        reply_markup=broadcast_target_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("badm:bc_target:"))
async def badm_broadcast_target(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    target = c.data.split(":")[-1]
    await state.update_data(bc_target=target)
    await state.set_state(BroadcastStates.waiting_message)
    label = "пользователям бота" if target == "bot" else "в чаты"
    await c.message.edit_text(
        f"{e('📣')} <b>Рассылка</b> → {label}\n\n"
        "Отправьте сообщение (текст, фото, видео).\n"
        "Форматирование сохранится (copy).",
        reply_markup=bot_admin_back_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.message(BroadcastStates.waiting_message, F.chat.type == "private")
async def badm_broadcast_message(message: Message, state: FSMContext):
    if not is_bot_admin(message.from_user.id):
        return
    await state.update_data(
        bc_chat_id=message.chat.id,
        bc_message_id=message.message_id,
    )
    await state.set_state(BroadcastStates.waiting_confirm)
    data = await state.get_data()
    target = data.get("bc_target", "bot")
    label = "пользователям бота" if target == "bot" else "в чаты"
    await message.answer(
        f"{e('📣')} Подтвердите рассылку ({label}):",
        reply_markup=broadcast_confirm_kb(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "badm:bc_cancel")
async def badm_bc_cancel(c: CallbackQuery, state: FSMContext):
    await state.clear()
    await badm_home(c, state)


@router.callback_query(F.data == "badm:bc_send")
async def badm_bc_send(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    data = await state.get_data()
    from_chat = data.get("bc_chat_id")
    msg_id = data.get("bc_message_id")
    target = data.get("bc_target", "bot")
    if not from_chat or not msg_id:
        await c.answer("Нет сообщения для рассылки", show_alert=True)
        return
    await state.clear()

    from bot.services.chat_approvals import all_chat_ids

    if target == "chats":
        targets = list(all_chat_ids())
    else:
        targets = await db.list_all_user_ids()

    ok, fail = 0, 0
    total = len(targets)
    await c.message.edit_text(
        f"{e('⏳')} Рассылка… 0/{total}",
        parse_mode="HTML",
    )
    for tid in targets:
        if target == "bot" and tid in config.bot_admin_ids:
            continue
        try:
            await c.bot.copy_message(tid, from_chat, msg_id)
            ok += 1
        except Exception:
            fail += 1
        if (ok + fail) % 25 == 0:
            try:
                await c.message.edit_text(
                    f"{e('⏳')} Рассылка… {ok + fail}/{total}",
                    parse_mode="HTML",
                )
            except Exception:
                pass
        await asyncio.sleep(0.05)
    await c.message.edit_text(
        f"{e('✅')} Рассылка завершена.\n"
        f"Доставлено: <b>{ok}</b>\n"
        f"Ошибок: <b>{fail}</b>",
        reply_markup=bot_admin_back_kb(),
        parse_mode="HTML",
    )
    await c.answer()


def _freekey_link(variant: str | None = None) -> str:
    username = config.bot_username
    if not username:
        return ""
    if variant == "v1":
        return f"https://t.me/{username}?start=freekey_v1"
    if variant == "v2":
        return f"https://t.me/{username}?start=freekey_v2"
    return f"https://t.me/{username}?start=freekey"


@router.callback_query(F.data == "badm:freekey_link")
async def badm_freekey_link(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    link = _freekey_link()
    link_v1 = _freekey_link("v1")
    link_v2 = _freekey_link("v2")
    if not link:
        await c.message.edit_text(
            f"{e('⚠️')} Задайте <code>BOT_USERNAME</code> в .env для генерации ссылки.",
            reply_markup=bot_admin_back_kb(),
            parse_mode="HTML",
        )
        await c.answer()
        return
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn_url("Канал", config.channel_url, "📢")],
            [ibtn("Назад", "badm:home", "◀️")],
        ]
    )
    await c.message.edit_text(
        f"{e('🔗')} <b>Ссылки «Бесплатный ключ»</b>\n\n"
        f"<b>Оба варианта:</b>\n<code>{link}</code>\n\n"
        f"<b>Только 1 вариант (видео):</b>\n<code>{link_v1}</code>\n\n"
        f"<b>Только 2 вариант (реф.):</b>\n<code>{link_v2}</code>",
        reply_markup=kb,
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "badm:test_ai")
async def badm_test_ai_start(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(AdminAiTestStates.waiting_text)
    ai_on = await is_ai_available()
    await c.message.answer(
        f"{e('🤖')} <b>Тест ИИ-модерации</b>\n\n"
        f"Статус: <b>{'включена' if ai_on else 'выключена'}</b>\n"
        f"<blockquote>Отправьте текст — ИИ ответит YES (нарушение) или NO (ок).</blockquote>\n"
        f"<i>Используется провайдер из AI_PROVIDER (Groq/OpenRouter/OpenAI).</i>",
        parse_mode="HTML",
    )
    await c.answer()


@router.message(AdminAiTestStates.waiting_text, F.chat.type == "private")
async def badm_test_ai_input(message: Message, state: FSMContext):
    if not is_bot_admin(message.from_user.id):
        await state.clear()
        return
    text = (message.text or message.caption or "").strip()
    if not text:
        await message.reply("Отправьте текст для проверки.")
        return
    await state.clear()
    ai_on = await is_ai_available()
    from bot.services.ai_service import ai_configured

    has_key = ai_configured()
    if not has_key:
        await message.reply(
            f"{e('🤖')} <b>Тест ИИ</b>\n\n"
            f"❌ Задайте <code>GROQ_API_KEY</code>, <code>OPENROUTER_API_KEY</code> "
            f"или <code>OPENAI_API_KEY</code> в .env",
            parse_mode="HTML",
        )
        return
    from bot.services.auto_moderation import _detect_links, _detect_mats

    mat_hit = _detect_mats(text)
    link_hit = _detect_links(text)
    try:
        result = await check_with_ai(text)
        answer = {True: "YES — нарушение", False: "NO — ок", None: "None — ошибка API"}.get(result, str(result))
        await message.reply(
            f"{e('🤖')} <b>Результат теста</b>\n\n"
            f"· ИИ глобально: <b>{'вкл' if ai_on else 'выкл'}</b>\n"
            f"· Regex-маты: <b>{'да' if mat_hit else 'нет'}</b>\n"
            f"· Regex-ссылки: <b>{'да' if link_hit else 'нет'}</b>\n\n"
            f"<blockquote>{escape_html(text[:300])}</blockquote>\n"
            f"Ответ ИИ: <b>{answer}</b>",
            parse_mode="HTML",
        )
    except Exception as ex:
        await message.reply(
            f"{e('🤖')} <b>Тест ИИ</b>\n\nОшибка: <code>{escape_html(str(ex))}</code>",
            parse_mode="HTML",
        )


@router.callback_query(F.data == "badm:timezone")
async def badm_timezone(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(BotSettingsStates.waiting_timezone)
    await c.message.answer(
        f"{e('🌍')} Введите часовой пояс IANA\n"
        f"<i>Например: <code>Europe/Moscow</code>, <code>Asia/Almaty</code></i>",
        parse_mode="HTML",
    )
    await c.answer()


@router.message(BotSettingsStates.waiting_timezone, F.chat.type == "private")
async def badm_timezone_save(message: Message, state: FSMContext):
    if not is_bot_admin(message.from_user.id):
        return
    from bot.utils.timezone import is_valid_tz_name, tz_label

    name = (message.text or "").strip()
    if not name:
        await message.reply("Укажите часовой пояс.")
        return
    if not is_valid_tz_name(name):
        await message.reply("Неизвестный часовой пояс. Пример: Europe/Moscow")
        return
    await dba.set_bot_setting("bot_timezone", name)
    await state.clear()
    await message.reply(
        f"{e('✅')} Часовой пояс: <code>{name}</code> ({tz_label(name)})",
        parse_mode="HTML",
    )


@router.callback_query(F.data == "badm:features")
async def badm_features(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await c.message.edit_text(
        f"{e('🎛')} <b>Функции панелей</b>\n\n"
        f"<blockquote>Отключайте целые категории или отдельные кнопки в /panel, /moder, /amoder.</blockquote>",
        reply_markup=bot_admin_features_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("badm:ff:"))
async def badm_feature_flags(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    from bot.services.feature_flags import (
        FEATURES,
        is_category_on,
        is_item_on,
        toggle_category,
        toggle_item,
    )

    parts = c.data.split(":")
    cat: str | None = None

    if len(parts) == 3 and parts[2] in FEATURES:
        cat = parts[2]
    elif len(parts) >= 4 and parts[2] == "cat_toggle":
        cat = parts[3]
        on = await toggle_category(cat)
        await c.answer(f"Категория {'включена' if on else 'выключена'}")
    elif len(parts) >= 5 and parts[2] == "item":
        cat, item = parts[3], parts[4]
        on = await toggle_item(cat, item)
        await c.answer(f"{'Включено' if on else 'Выключено'}")
    else:
        await c.answer()
        return

    if not cat or cat not in FEATURES:
        await c.answer()
        return

    meta = FEATURES[cat]
    states = {"__cat__": await is_category_on(cat)}
    for key in meta["items"]:
        states[key] = await is_item_on(cat, key)
    await c.message.edit_text(
        f"{e('🎛')} <b>{meta['title']}</b>\n\n"
        f"<i>🟢 — доступно · 🔴 — скрыто в панели</i>",
        reply_markup=bot_admin_feature_cat_kb(cat, meta["items"], states),
        parse_mode="HTML",
    )
    if len(parts) == 3:
        await c.answer()


@router.callback_query(F.data == "badm:toggle_auto_approve")
async def toggle_auto_approve(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    current = await db.get_runtime_ts("auto_approve_chats") or 0.0
    new_val = 1.0 if not current else 0.0
    await db.set_runtime_ts("auto_approve_chats", new_val)
    if new_val:
        from bot.services.chat_approvals import approve
        for chat_id in list(pending_chats.keys()):
            await approve(chat_id)
    status = "включён" if new_val else "выключен"
    await c.answer(f"Открытый доступ: {status}")
    await _show_settings_panel(c)


@router.callback_query(F.data == "badm:toggle_access_requests")
async def toggle_access_requests(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    current = await db.get_runtime_ts("disable_access_requests") or 0.0
    new_val = 0.0 if current > 0.5 else 1.0
    await db.set_runtime_ts("disable_access_requests", new_val)
    status = "выключены" if new_val > 0.5 else "включены"
    await c.answer(f"Заявки в чатах: {status}")
    await _show_settings_panel(c)


@router.callback_query(F.data.startswith("approve_chat:"))
async def approve_chat(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    chat_id = int(c.data.split(":")[1])
    from bot.services.chat_approvals import approve as do_approve
    await do_approve(chat_id)
    await c.answer("Доступ выдан!")
    await c.message.edit_text(
        c.message.text + "\n\n✅ Доступ выдан.",
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("deny_chat:"))
async def deny_chat(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    chat_id = int(c.data.split(":")[1])
    from bot.services.chat_approvals import persist_deny
    await persist_deny(chat_id)
    await c.answer("Доступ отклонён.")
    await c.message.edit_text(
        c.message.text + "\n\n❌ Доступ отклонён.",
        parse_mode="HTML",
    )


@router.callback_query(F.data == "badm:game_mgmt")
async def game_mgmt_menu(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(GameMgmtStates.waiting_user)
    await c.message.edit_text(
        f"{e('🎮')} <b>Управление играми</b>\n\n"
        f"Введите @username или ID пользователя:",
        reply_markup=bot_admin_back_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.message(GameMgmtStates.waiting_user, F.chat.type == "private")
async def game_mgmt_user(message: Message, state: FSMContext):
    try:
        if not is_bot_admin(message.from_user.id):
            await state.set_state(None)
            return
        raw = (message.text or "").strip().lstrip("@")
        from bot.utils.user_resolve import USER_NOT_FOUND, resolve_user_global

        uid = await resolve_user_global(message.bot, raw)
        if not uid:
            await message.reply(USER_NOT_FOUND)
            return
        await state.update_data(target_user_id=uid)
        from bot.services.chat_approvals import all_approved
        chats = list(all_approved())
        if not chats:
            await message.answer("Нет подключённых чатов.", reply_markup=bot_admin_back_kb(), parse_mode="HTML")
            await state.set_state(None)
            return
        if len(chats) == 1:
            await state.update_data(target_chat_id=chats[0])
            await state.set_state(GameMgmtStates.waiting_amount)
            await message.answer(
                f"Пользователь: <code>{uid}</code>\n"
                f"Введите сумму для начисления (₽):",
                reply_markup=bot_admin_back_kb(),
                parse_mode="HTML",
            )
        else:
            from bot.services.chat_approvals import all_approved

            titles = await _chat_titles(message.bot, chats)
            rows = []
            for ch in chats[:12]:
                label = (titles.get(ch) or str(ch))[:36]
                rows.append([ibtn(label, f"badm:gm_chat:{ch}", "💬")])
            rows.append([ibtn("Другой ID", "badm:gm_chat:other", "🔢")])
            rows.append([ibtn("Назад", "badm:home", "◀️")])
            kb = InlineKeyboardMarkup(inline_keyboard=rows)
            await state.set_state(GameMgmtStates.waiting_chat)
            await message.answer(
                f"Пользователь: <code>{uid}</code>\nВыберите чат:",
                reply_markup=kb,
                parse_mode="HTML",
            )
    except Exception as ex:
        await message.reply(f"Ошибка: <code>{escape_html(str(ex))}</code>", parse_mode="HTML")
        await state.set_state(None)


@router.callback_query(F.data.startswith("badm:gm_chat:"), GameMgmtStates.waiting_chat)
async def game_mgmt_select_chat(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    chat_part = c.data.split(":")[2]
    chat_id = int(chat_part) if chat_part != "other" else None
    if chat_id is None:
        await c.message.answer("Введите ID чата (число, например -100...):")
        await state.set_state(GameMgmtStates.waiting_chat)
        await c.answer()
        return
    await state.update_data(target_chat_id=chat_id)
    await state.set_state(GameMgmtStates.waiting_amount)
    data = await state.get_data()
    uid = data.get("target_user_id")
    await c.message.edit_text(
        f"Пользователь: <code>{uid}</code>\nЧат: <code>{chat_id}</code>\n"
        f"Введите сумму для начисления (₽):",
        reply_markup=bot_admin_back_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.message(GameMgmtStates.waiting_chat, F.chat.type == "private")
async def game_mgmt_chat_input(message: Message, state: FSMContext):
    try:
        if not is_bot_admin(message.from_user.id):
            await state.set_state(None)
            return
        raw = (message.text or "").strip()
        try:
            chat_id = int(raw)
        except ValueError:
            await message.reply("Введите числовой ID чата.")
            return
        from bot.services.chat_approvals import all_approved
        approved = all_approved()
        if chat_id not in approved:
            await message.reply("Этот чат не подключён.")
            return
        if chat_id >= 0:
            await message.reply("ID должен быть отрицательным (группа/супергруппа).")
            return
        await state.update_data(target_chat_id=chat_id)
        await state.set_state(GameMgmtStates.waiting_amount)
        data = await state.get_data()
        uid = data.get("target_user_id")
        await message.answer(
            f"Пользователь: <code>{uid}</code>\n"
            f"Чат: <code>{chat_id}</code>\n"
            f"Введите сумму для начисления (₽):",
            reply_markup=bot_admin_back_kb(),
            parse_mode="HTML",
        )
    except Exception as ex:
        await message.reply(f"Ошибка: <code>{escape_html(str(ex))}</code>", parse_mode="HTML")
        await state.set_state(None)


@router.message(GameMgmtStates.waiting_amount, F.chat.type == "private")
async def game_mgmt_amount(message: Message, state: FSMContext):
    if not is_bot_admin(message.from_user.id):
        await state.set_state(None)
        return
    try:
        amount = int((message.text or "").strip().replace(" ", ""))
    except ValueError:
        await message.reply("Введите число.")
        return
    if amount <= 0:
        await message.reply("Сумма должна быть больше 0.")
        return
    data = await state.get_data()
    uid = data.get("target_user_id")
    chat_id = data.get("target_chat_id")
    if not chat_id:
        await message.reply("Чат не выбран.")
        return
    kb = await ask_confirm(
        user_id=message.from_user.id,
        chat_id=message.chat.id,
        label=f"game_mgmt:{chat_id}:{uid}:{amount}",
        payload={
            "kind": "game_mgmt",
            "chat_id": chat_id,
            "user_id": uid,
            "amount": amount,
            "clear_state": True,
        },
    )
    from bot.services.work_game import fmt_money
    await message.answer(
        f"Начислить <b>{fmt_money(amount)}</b> пользователю <code>{uid}</code> в чат <code>{chat_id}</code>?",
        reply_markup=kb,
        parse_mode="HTML",
    )


async def _execute_game_mgmt(c: CallbackQuery, payload: dict, state: FSMContext) -> None:
    chat_id = payload["chat_id"]
    uid = payload["user_id"]
    amount = payload["amount"]
    await db.ensure_work_player(chat_id, uid)
    await db.work_adjust_balance(chat_id, uid, amount, allow_negative=True)
    from bot.services.work_game import fmt_money
    await c.message.edit_text(
        f"{e('✅')} Начислено {fmt_money(amount)} пользователю <code>{uid}</code> в чат <code>{chat_id}</code>",
        parse_mode="HTML",
    )
    await state.set_state(None)


register_confirm("game_mgmt", _execute_game_mgmt)
