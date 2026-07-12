import asyncio

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.keyboards import (
    moder_main_kb,
    moder_where_kb,
    panel_open_dm_kb,
    stats_chat_kb,
)
from bot.emoji_registry import e
from bot.services.mod_levels import can_open_moder_panel, get_mod_level
from bot.services.panel_links import bot_username, panel_start_link
from bot.services.feature_flags import get_disabled_items, is_category_enabled
from bot.services.access_settings import get_panel_hidden
from bot.services.stats_send import send_full_chat_stats
from bot import texts
from bot.utils.callback_owner import ensure_callback_owner, with_owner
from bot.utils.panel_edit import edit_panel

router = Router()


@router.message(Command("moder"))
async def moder_cmd(message: Message, state: FSMContext):
    chat_id = message.chat.id
    if message.chat.type not in ("group", "supergroup"):
        return
    if not await can_open_moder_panel(message.bot, chat_id, message.from_user.id):
        await message.reply("Нет доступа.")
        return
    if not await is_category_enabled("moder"):
        await message.reply(
            f"{e('⛔')} Панель /moder временно отключена администратором бота.",
            parse_mode="HTML",
        )
        return
    await state.update_data(moder_chat_id=chat_id, admin_chat_id=chat_id)
    await message.reply(
        "Где открыть панель?",
        reply_markup=moder_where_kb(message.from_user.id),
    )


@router.callback_query(F.data.startswith("mod_where:chat"))
async def mod_where_chat(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    data = await state.get_data()
    chat_id = data.get("moder_chat_id")
    if not chat_id:
        await c.answer("Сначала вызовите /moder в чате.", show_alert=True)
        return
    if not await can_open_moder_panel(c.bot, chat_id, c.from_user.id):
        await c.answer("Нет доступа.", show_alert=True)
        return
    lvl = await get_mod_level(chat_id, c.from_user.id)
    disabled = await get_disabled_items("moder")
    disabled |= await get_panel_hidden(chat_id, "moder", c.from_user.id, c.bot)
    kb = moder_main_kb(c.from_user.id, mod_level=lvl, disabled=disabled)
    try:
        sent = await c.bot.send_message(
            chat_id,
            f"{e('🛡')} <b>Панель модератора</b>\n"
            f"Чат: <code>{chat_id}</code>\n\n"
            f"<blockquote><i>Исчезнет через 5 мин. Для постоянного доступа — «В боте (ЛС)».</i></blockquote>",
            reply_markup=kb,
            parse_mode="HTML",
        )
        await state.update_data(moder_panel_msg_id=sent.message_id)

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


@router.callback_query(F.data.startswith("mod_where:dm"))
async def mod_where_dm(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    data = await state.get_data()
    chat_id = data.get("moder_chat_id")
    if not chat_id:
        await c.answer("Сначала /moder в чате.", show_alert=True)
        return
    if not await can_open_moder_panel(c.bot, chat_id, c.from_user.id):
        await c.answer("Нет доступа.", show_alert=True)
        return
    uname = await bot_username(c.bot)
    link = panel_start_link(uname, "moder", chat_id)
    await c.message.answer(
        "Нажмите кнопку — откроется бот с панелью модератора:",
        reply_markup=panel_open_dm_kb(link),
    )
    await c.answer()


@router.callback_query(F.data.startswith("mod:cmds"))
async def mod_cmds(c: CallbackQuery):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    from bot.utils.inline_btn import ibtn
    from aiogram.types import InlineKeyboardMarkup

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Назад", with_owner("adm:back", c.from_user.id), "◀️")],
        ]
    )
    await edit_panel(c, texts.moder_help_html(), reply_markup=kb)
    await c.answer()


@router.callback_query(F.data.startswith("mod:stats"))
async def mod_stats(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    data = await state.get_data()
    chat_id = data.get("moder_chat_id") or c.message.chat.id
    if c.message.chat.type == "private" and not data.get("moder_chat_id"):
        await c.answer("Откройте панель через /moder в чате.", show_alert=True)
        return
    await send_full_chat_stats(
        c.bot,
        chat_id,
        c.message.chat.id,
        reply_markup=stats_chat_kb(chat_id, c.from_user.id),
    )
    await c.answer()
