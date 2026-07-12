from aiogram import F, Router
from aiogram.filters import Command, CommandStart, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import database as db
from bot.config import config
from bot.handlers.dm_nav import handle_menu_button, send_welcome, show_freekey_screen
from bot.keyboards import amoder_main_kb, moder_main_kb, sub_keyboard
from bot.services.mod_levels import (
    can_open_amoder,
    can_open_amoder_full,
    can_open_moder_panel,
    can_view_reports,
    get_mod_level,
)
from bot.services.feature_flags import get_disabled_items
from bot.services.panel_links import is_chat_owner
from bot.services.subscription import check_channel_member
from bot import texts
from bot.emoji_registry import e

router = Router()


class TicketStates(StatesGroup):
    waiting_text = State()


class TagStates(StatesGroup):
    waiting_tag = State()


async def _open_panel_from_start(
    message: Message, state: FSMContext, role: str, chat_id: int
) -> bool:
    user_id = message.from_user.id
    if role == "amoder":
        if not await can_open_amoder(message.bot, chat_id, user_id):
            await message.answer(
                f"{e('❌')} Панель /amoder доступна с 6 уровня модератора бота.",
                parse_mode="HTML",
            )
            return True
        lvl = await get_mod_level(chat_id, user_id)
        full = await can_open_amoder_full(message.bot, chat_id, user_id)
        creator = await is_chat_owner(message.bot, chat_id, user_id)
        disabled = await get_disabled_items("amoder")
        from bot.services.access_settings import get_panel_hidden

        disabled |= await get_panel_hidden(chat_id, "amoder", user_id, message.bot)
        await state.update_data(admin_chat_id=chat_id, dm_screen="amoder_panel")
        await message.answer(
            f"{e('🛠')} <b>Панель администратора</b>\n"
            f"Чат: <code>{chat_id}</code>",
            reply_markup=amoder_main_kb(
                user_id, mod_level=lvl, full_access=full, is_creator=creator,
                disabled=disabled,
            ),
            parse_mode="HTML",
        )
        return True
    if role == "moder":
        if not await can_open_moder_panel(message.bot, chat_id, user_id):
            await message.answer(
                f"{e('❌')} Панель /moder доступна модераторам бота (1+ уровень).",
                parse_mode="HTML",
            )
            return True
        lvl = await get_mod_level(chat_id, user_id)
        disabled = await get_disabled_items("moder")
        from bot.services.access_settings import get_panel_hidden

        disabled |= await get_panel_hidden(chat_id, "moder", user_id, message.bot)
        await state.update_data(moder_chat_id=chat_id, admin_chat_id=chat_id, dm_screen="moder_panel")
        await message.answer(
            f"{e('🛡')} <b>Панель модератора</b>\n"
            f"Чат: <code>{chat_id}</code>",
            reply_markup=moder_main_kb(user_id, mod_level=lvl, disabled=disabled),
            parse_mode="HTML",
        )
        return True
    return False


@router.message(CommandStart())
@router.message(Command("start"))
async def cmd_start(
    message: Message, state: FSMContext, command: CommandObject | None = None
):
    user = message.from_user
    await db.ensure_user(user.id, user.username, user.first_name)

    if message.chat.type != "private":
        return

    args = (command.args if command else None) or ""
    if not args and message.text:
        parts = message.text.split(maxsplit=1)
        if len(parts) > 1:
            args = parts[1].strip()

    if args.startswith("amoder_"):
        try:
            chat_id = int(args.replace("amoder_", "", 1))
            if await check_channel_member(message.bot, user.id):
                if await _open_panel_from_start(message, state, "amoder", chat_id):
                    return
        except ValueError:
            pass
    if args.startswith("automod_"):
        try:
            payload = args.replace("automod_", "", 1)
            chat_id_str, log_id_str = payload.split("_", 1)
            chat_id = int(chat_id_str)
            log_id = int(log_id_str)
            entry = await db.get_auto_mod_log(chat_id, log_id)
            if entry and entry.get("user_id") == user.id:
                await message.answer(
                    f"Ваше сообщение было удалено.\n\n"
                    f"<b>Причина:</b> {entry.get('reason', 'Неизвестно')}\n"
                    f"<b>Текст:</b>\n{entry.get('message_text', '')[:1000]}",
                    parse_mode="HTML",
                )
                return
            await message.answer("Запрос не найден или вы не являетесь автором сообщения.")
            return
        except (ValueError, IndexError):
            pass
    if args.startswith("moder_reports_"):
        try:
            chat_id = int(args.replace("moder_reports_", "", 1))
            if await check_channel_member(message.bot, user.id):
                if not await can_view_reports(chat_id, user.id, message.bot):
                    await message.answer(
                        f"{e('❌')} Репорты доступны с 3 уровня модератора.",
                        parse_mode="HTML",
                    )
                    return
                from bot.handlers.amoder import send_reports_panel_dm

                await send_reports_panel_dm(message, state, chat_id, user.id)
                return
        except ValueError:
            pass
    if args.startswith("moder_"):
        try:
            chat_id = int(args.replace("moder_", "", 1))
            if await check_channel_member(message.bot, user.id):
                if await _open_panel_from_start(message, state, "moder", chat_id):
                    return
        except ValueError:
            pass

    if args == "freekey":
        await state.clear()
        await show_freekey_screen(message, state)
        return
    if args == "freekey_v1":
        await state.clear()
        await show_freekey_screen(message, state, variant="v1")
        return
    if args == "freekey_v2":
        await state.clear()
        await show_freekey_screen(message, state, variant="v2")
        return

    await state.clear()
    await db.set_subscribed(user.id, await check_channel_member(message.bot, user.id))
    await send_welcome(message, state)


@router.message(F.text == "Menu")
async def menu_button(message: Message, state: FSMContext):
    if message.chat.type != "private":
        return
    await handle_menu_button(message, state)


@router.callback_query(F.data == "check_sub")
async def on_check_sub(callback: CallbackQuery, state: FSMContext):
    uid = callback.from_user.id
    if not await check_channel_member(callback.bot, uid):
        await callback.answer("Вы ещё не подписались на канал!", show_alert=True)
        return

    await db.set_subscribed(uid, True)
    data = await state.get_data()
    sub_id = data.get("sub_msg_id")
    try:
        if sub_id:
            await callback.bot.delete_message(callback.message.chat.id, sub_id)
        await callback.message.delete()
    except Exception:
        pass

    await send_welcome(callback.message, state)
    await state.clear()
    await callback.answer()
