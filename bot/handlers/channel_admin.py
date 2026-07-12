"""Панель /channel — управление каналами (зеркало CMS для владельцев)."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import db_admin as dba
from bot.cms_keyboards import channel_menu_kb, channel_panel_list_kb
from bot.emoji_registry import e
from bot.handlers.bot_admin import is_bot_admin
from bot.states.cms_states import ChannelStates
from bot.utils.cms_ui import screen

router = Router()


@router.message(Command("channel"))
async def channel_cmd(message: Message, state: FSMContext):
    if message.chat.type != "private":
        await message.answer("Команда /channel работает в личных сообщениях с ботом.")
        return
    await dba.ensure_admin_user(message.from_user.id)
    channels = await dba.list_user_channels(message.from_user.id)
    if not channels and not is_bot_admin(message.from_user.id):
        await message.answer(
            f"{e('📢')} <b>Управление каналами</b>\n\n"
            "Пока нет подключённых каналов.\n"
            "Нажмите «Добавить» и перешлите пост из канала или укажите @username.",
            reply_markup=channel_panel_list_kb([]),
            parse_mode="HTML",
        )
        return
    text = screen(
        "Управление каналами",
        "Выберите канал или подключите новый.",
    )
    await message.answer(
        text,
        reply_markup=channel_panel_list_kb(channels),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "chpanel:home")
async def chpanel_home(c: CallbackQuery):
    channels = await dba.list_user_channels(c.from_user.id)
    text = screen(
        "Управление каналами",
        "Выберите канал или подключите новый.",
    )
    await c.message.edit_text(
        text,
        reply_markup=channel_panel_list_kb(channels),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "chpanel:ch_add")
async def chpanel_add(c: CallbackQuery, state: FSMContext):
    await state.set_state(ChannelStates.waiting_channel_input)
    await state.update_data(channel_panel="chpanel")
    await c.message.edit_text(
        f"{e('📢')} <b>Подключение канала</b>\n\n"
        "Перешлите пост из канала или отправьте @username.\n"
        "Бот должен быть админом канала с правами публикации.",
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("chpanel:open:"))
async def chpanel_open(c: CallbackQuery):
    cid = int(c.data.split(":")[-1])
    ch = await dba.get_channel(cid)
    if not ch:
        await c.answer("Канал не найден.", show_alert=True)
        return
    title = ch.get("title") or "Канал"
    subs = ch.get("subscriber_count") or 0
    await c.message.edit_text(
        f"{e('📢')} <b>{title}</b>\n"
        f"ID: <code>{cid}</code>\n"
        f"Подписчиков: <b>{subs}</b>",
        reply_markup=channel_menu_kb(cid),
        parse_mode="HTML",
    )
    await c.answer()
