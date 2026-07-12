"""Управление участниками чатов и текст переноса Iris — /admin."""

import datetime
import time

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import database as db
from bot import db_admin as dba
from bot.config import config
from bot.emoji_registry import e
from bot.utils.inline_btn import ibtn
from bot.handlers.bot_admin import is_bot_admin
from bot.cms_keyboards import (
    admin_user_detail_kb,
    admin_users_chats_kb,
    bot_admin_back_kb,
    iris_settings_kb,
)
from bot.states.cms_states import AdminUserStates, IrisTransferStates
from bot.utils.helpers import forwarded_user_id
from bot.utils.tenure import format_tenure_ru

router = Router()


def _parse_first_seen(text: str) -> float | None:
    t = text.strip()
    for fmt in ("%d.%m.%Y %H:%M", "%d.%m.%Y", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.datetime.strptime(t, fmt)
            return dt.timestamp()
        except ValueError:
            continue
    return None


async def _chat_titles(bot, chat_ids: list[int]) -> dict[int, str]:
    out: dict[int, str] = {}
    for cid in chat_ids:
        try:
            ch = await bot.get_chat(cid)
            out[cid] = ch.title or str(cid)
        except Exception:
            out[cid] = str(cid)
    return out


@router.callback_query(F.data == "badm:users")
async def badm_users_menu(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    chats = list(config.allowed_chat_ids)
    if not chats:
        await c.answer("Нет привязанных чатов в ALLOWED_CHAT_IDS.", show_alert=True)
        return
    titles = await _chat_titles(c.bot, chats)
    await c.message.edit_text(
        f"{e('👤')} <b>Пользователи чатов</b>\n\n"
        "Выберите чат, затем укажите ID пользователя или перешлите его сообщение.\n"
        "Можно изменить <b>дату первого появления</b> (для переноса с Iris).",
        reply_markup=admin_users_chats_kb(chats, titles),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "badm:usr_all_chats")
async def badm_user_all_chats(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    await state.set_state(AdminUserStates.waiting_user_all_chats)
    await c.message.edit_text(
        f"{e('🔍')} <b>Все чаты</b>\n\n"
        "Отправьте <b>ID</b>, <b>@username</b> или <b>тег</b> пользователя — "
        "бот найдёт все чаты, где он есть с этим ботом.",
        reply_markup=bot_admin_back_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.message(AdminUserStates.waiting_user_all_chats, F.chat.type == "private")
async def badm_user_all_chats_search(message: Message, state: FSMContext):
    if not is_bot_admin(message.from_user.id):
        return
    from bot.services.chat_approvals import all_approved
    from bot.utils.user_resolve import USER_NOT_FOUND, resolve_user_global

    raw = (message.text or "").strip()
    uid = await resolve_user_global(message.bot, raw)
    if not uid:
        await message.reply(USER_NOT_FOUND)
        return
    chats = list(all_approved()) or list(config.allowed_chat_ids)
    found = await db.find_user_in_chats(uid, chats)
    if not found:
        await message.reply("Пользователь не найден ни в одном чате.")
        return
    titles = await _chat_titles(message.bot, [f["chat_id"] for f in found])
    rows = []
    for item in found[:20]:
        cid = item["chat_id"]
        title = titles.get(cid, str(cid))
        rows.append([ibtn(title[:36], f"badm:usr_chat:{cid}", "💬")])
    from aiogram.types import InlineKeyboardMarkup

    await state.update_data(adm_usr_uid=uid)
    await state.set_state(AdminUserStates.waiting_user_id)
    kb = InlineKeyboardMarkup(inline_keyboard=rows + [[ibtn("Назад", "badm:users", "◀️")]])
    await message.reply(
        f"{e('👤')} Найдено чатов: <b>{len(found)}</b> для <code>{uid}</code>\n"
        f"Выберите чат:",
        reply_markup=kb,
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("badm:usr_chat:"))
async def badm_user_pick_chat(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    chat_id = int(c.data.split(":")[-1])
    await state.update_data(adm_usr_chat_id=chat_id)
    await state.set_state(AdminUserStates.waiting_user_id)
    titles = await _chat_titles(c.bot, [chat_id])
    title = titles.get(chat_id, str(chat_id))
    await c.message.edit_text(
        f"{e('👤')} Чат: <b>{title}</b>\n<code>{chat_id}</code>\n\n"
        "Отправьте <b>ID</b> пользователя или <b>перешлите</b> его сообщение из чата.",
        reply_markup=bot_admin_back_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.message(AdminUserStates.waiting_user_id, F.chat.type == "private")
async def badm_user_id_input(message: Message, state: FSMContext):
    if not is_bot_admin(message.from_user.id):
        return
    data = await state.get_data()
    chat_id = data.get("adm_usr_chat_id")
    if not chat_id:
        await state.clear()
        return

    uid = forwarded_user_id(message)
    if not uid and message.text:
        from bot.utils.user_resolve import resolve_user_global

        uid = await resolve_user_global(
            message.bot,
            message.text.strip(),
            chat_id=chat_id,
        )

    if not uid:
        await message.reply("Нужен числовой ID, @username, тег или пересланное сообщение.")
        return

    member = await db.get_member(chat_id, uid)
    if not member:
        try:
            cm = await message.bot.get_chat_member(chat_id, uid)
            u = cm.user
            await db.set_member_first_seen(chat_id, uid, time.time())
            member = await db.get_member(chat_id, uid) or {}
            await db.ensure_user(uid, u.username, u.first_name)
        except Exception as err:
            await message.reply(f"Пользователь не найден в чате: {err}")
            return

    fs = member.get("first_seen")
    fs_d = (
        datetime.datetime.fromtimestamp(fs).strftime("%d.%m.%Y %H:%M")
        if fs
        else "—"
    )
    tenure = format_tenure_ru(fs) or "—"
    await state.update_data(adm_usr_uid=uid)
    await state.set_state(None)

    text = (
        f"{e('👤')} <b>Пользователь</b> <code>{uid}</code>\n\n"
        f"Первое появление: <b>{fs_d}</b> ({tenure})\n"
        f"Сообщений всего: <b>{member.get('msg_total', 0)}</b>\n"
        f"Репутация: <b>{member.get('reputation', 0)}</b>"
    )
    await message.answer(
        text,
        reply_markup=admin_user_detail_kb(chat_id, uid),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("badm:usr_fs_all:"))
async def badm_user_set_fs_all_start(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    uid = int(c.data.split(":")[-1])
    await state.update_data(adm_usr_chat_id=None, adm_usr_uid=uid, adm_usr_all_chats=True)
    await state.set_state(AdminUserStates.waiting_first_seen)
    await c.message.answer(
        f"{e('📅')} Дата будет установлена во <b>всех</b> чатах из ALLOWED_CHAT_IDS.\n\n"
        "Формат: <code>ДД.ММ.ГГГГ</code> или <code>ДД.ММ.ГГГГ ЧЧ:ММ</code>",
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(
    F.data.startswith("badm:usr_fs:") & ~F.data.startswith("badm:usr_fs_all:")
)
async def badm_user_set_fs_start(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    parts = c.data.split(":")
    chat_id = int(parts[2])
    uid = int(parts[3])
    await state.update_data(
        adm_usr_chat_id=chat_id, adm_usr_uid=uid, adm_usr_all_chats=False
    )
    await state.set_state(AdminUserStates.waiting_first_seen)
    await c.message.answer(
        f"{e('📅')} Введите дату первого появления:\n"
        "<code>ДД.ММ.ГГГГ</code> или <code>ДД.ММ.ГГГГ ЧЧ:ММ</code>\n"
        "Пример: <code>15.03.2020</code> или <code>01.06.2021 14:30</code>",
        parse_mode="HTML",
    )
    await c.answer()


@router.message(AdminUserStates.waiting_first_seen, F.chat.type == "private")
async def badm_user_set_fs_save(message: Message, state: FSMContext):
    if not is_bot_admin(message.from_user.id):
        return
    data = await state.get_data()
    chat_id = data.get("adm_usr_chat_id")
    uid = data.get("adm_usr_uid")
    all_chats = data.get("adm_usr_all_chats")
    if not uid or (not all_chats and not chat_id):
        await state.clear()
        return

    ts = _parse_first_seen(message.text or "")
    if ts is None:
        await message.reply("Не удалось разобрать дату. Формат: ДД.ММ.ГГГГ или ДД.ММ.ГГГГ ЧЧ:ММ")
        return

    if all_chats:
        updated = []
        for cid in config.allowed_chat_ids:
            await db.set_member_first_seen(cid, uid, ts)
            updated.append(str(cid))
        fs_d = datetime.datetime.fromtimestamp(ts).strftime("%d.%m.%Y %H:%M")
        tenure = format_tenure_ru(ts)
        await state.set_state(None)
        chats_line = ", ".join(updated) if updated else "—"
        first_cid = config.allowed_chat_ids[0] if config.allowed_chat_ids else 0
        await message.reply(
            f"{e('✅')} Дата установлена в чатах: <code>{chats_line}</code>\n"
            f"<b>{fs_d}</b> ({tenure})",
            reply_markup=admin_user_detail_kb(first_cid, uid) if first_cid else None,
            parse_mode="HTML",
        )
        return

    await db.set_member_first_seen(chat_id, uid, ts)
    fs_d = datetime.datetime.fromtimestamp(ts).strftime("%d.%m.%Y %H:%M")
    tenure = format_tenure_ru(ts)
    await state.set_state(None)
    await message.reply(
        f"{e('✅')} Дата появления обновлена.\n"
        f"<b>{fs_d}</b> ({tenure})",
        reply_markup=admin_user_detail_kb(chat_id, uid),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("badm:usr_msgs:"))
async def badm_user_add_msgs_start(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    parts = c.data.split(":")
    chat_id = int(parts[2])
    uid = int(parts[3])
    await state.update_data(
        adm_usr_chat_id=chat_id, adm_usr_uid=uid, adm_usr_all_chats=False
    )
    await state.set_state(AdminUserStates.waiting_msg_add)
    await c.message.answer(
        f"{e('📊')} Введите <b>сколько сообщений прибавить</b> к статистике "
        f"пользователя <code>{uid}</code> в этом чате.\n"
        "Только положительное число — значения не заменяются, а увеличиваются.",
        parse_mode="HTML",
    )
    await c.answer()


@router.message(AdminUserStates.waiting_msg_add, F.chat.type == "private")
async def badm_user_add_msgs_save(message: Message, state: FSMContext):
    if not is_bot_admin(message.from_user.id):
        return
    data = await state.get_data()
    chat_id = data.get("adm_usr_chat_id")
    uid = data.get("adm_usr_uid")
    if not chat_id or not uid:
        await state.clear()
        return

    raw = (message.text or "").strip().replace(" ", "")
    if not raw.isdigit() or int(raw) <= 0:
        await message.reply("Введите положительное целое число.")
        return

    count = int(raw)
    await db.add_member_messages(chat_id, uid, count)
    member = await db.get_member(chat_id, uid) or {}
    await state.set_state(None)
    await message.reply(
        f"{e('✅')} Прибавлено <b>{count}</b> сообщений.\n"
        f"Всего в чате: <b>{member.get('msg_total', 0)}</b>",
        reply_markup=admin_user_detail_kb(chat_id, uid),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "badm:iris")
async def badm_iris_menu(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        await c.answer("Нет доступа", show_alert=True)
        return
    enabled, text = await dba.get_iris_transfer_settings()
    on = "включено" if enabled else "выключено"
    preview = text[:400] + ("…" if len(text) > 400 else "")
    await c.message.edit_text(
        f"{e('ℹ️')} <b>Текст переноса с Iris</b>\n\n"
        f"Статус в «Кто я» / «Кто ты»: <b>{on}</b>\n\n"
        f"<i>{preview}</i>",
        reply_markup=iris_settings_kb(enabled),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "badm:iris_toggle")
async def badm_iris_toggle(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        return
    enabled, _ = await dba.get_iris_transfer_settings()
    await dba.set_iris_transfer_enabled(not enabled)
    await badm_iris_menu(c)


@router.callback_query(F.data == "badm:iris_edit")
async def badm_iris_edit(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        return
    await state.set_state(IrisTransferStates.waiting_text)
    await c.message.answer(
        f"{e('✏️')} Отправьте новый текст (HTML: &lt;b&gt;, &lt;i&gt;).\n"
        "Он показывается внизу профиля «Кто я» / «Кто ты».",
        parse_mode="HTML",
    )
    await c.answer()


@router.message(IrisTransferStates.waiting_text, F.chat.type == "private")
async def badm_iris_text_save(message: Message, state: FSMContext):
    if not is_bot_admin(message.from_user.id):
        return
    if not message.text:
        await message.reply("Нужен текст.")
        return
    await dba.set_iris_transfer_text(message.text)
    await state.clear()
    await message.reply(
        f"{e('✅')} Текст сохранён.",
        reply_markup=iris_settings_kb(True),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "badm:iris_reset")
async def badm_iris_reset(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        return
    await dba.set_iris_transfer_text(dba.DEFAULT_IRIS_TRANSFER_TEXT)
    await dba.set_iris_transfer_enabled(True)
    await c.answer("Сброшено.")
    await badm_iris_menu(c)
