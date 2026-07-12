from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup

from bot import texts
from bot.handlers.dm_nav import set_screen, show_screen
from bot.handlers.start import TicketStates
from bot import db_admin as dba
from bot.config import config
from bot import database as db
from bot.keyboards import (
    back_free_key_kb,
    back_main_kb,
    buy_bot_kb,
    buy_key_kb,
    close_ticket_kb,
    question_sub_kb,
    ticket_categories_kb,
)
from bot.services.subscription import check_channel_member
from bot.cms_keyboards import free_key_v1_kb
from bot.emoji_registry import e

router = Router()

INFO_ONLY = {
    "tq:buy_bot": texts.BUY_KEY_BOT,
    "tq:buy_admin": texts.BUY_KEY_ADMIN,
    "tq:download": texts.DOWNLOAD_CHEAT,
}

CAT_TEXT = {
    "tcat:refund": texts.CAT_REFUND,
    "tcat:key": texts.CAT_KEY,
    "tcat:bug": texts.CAT_BUG,
    "tcat:improve": texts.CAT_IMPROVE,
}


@router.callback_query(F.data.startswith("nav:"))
async def nav_callback(c: CallbackQuery, state: FSMContext):
    target = c.data.split(":", 1)[1]
    await show_screen(
        c.bot,
        c.message.chat.id,
        state,
        target,
        user_id=c.from_user.id,
        edit_message=c.message,
    )
    await c.answer()


@router.callback_query(F.data == "back_main")
async def back_main_callback(c: CallbackQuery, state: FSMContext):
    await show_screen(
        c.bot,
        c.message.chat.id,
        state,
        "main",
        user_id=c.from_user.id,
        edit_message=c.message,
    )
    await c.answer()


@router.callback_query(F.data == "buy_bot")
async def buy_bot(c: CallbackQuery, state: FSMContext):
    await show_screen(
        c.bot, c.message.chat.id, state, "buy_bot",
        user_id=c.from_user.id, edit_message=c.message,
    )
    await c.answer()


@router.callback_query(F.data == "funcs")
async def funcs(c: CallbackQuery, state: FSMContext):
    await set_screen(state, "funcs")
    text = texts.functions_html()
    await c.message.edit_text(text, reply_markup=buy_bot_kb(), parse_mode="HTML")
    await c.answer()


@router.callback_query(F.data == "free_key")
async def free_key(c: CallbackQuery, state: FSMContext):
    if not await check_channel_member(c.bot, c.from_user.id):
        await c.answer("Подпишитесь на канал для доступа к бесплатному ключу!", show_alert=True)
        return
    await show_screen(
        c.bot, c.message.chat.id, state, "free_key",
        user_id=c.from_user.id, edit_message=c.message,
    )
    await c.answer()


@router.callback_query(F.data == "fk:v1")
async def free_key_v1(c: CallbackQuery, state: FSMContext):
    await set_screen(state, "free_key_v1")
    await c.message.edit_text(
        texts.free_key_v1_html(),
        reply_markup=free_key_v1_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "fk:get_link")
async def free_key_get_link(c: CallbackQuery):
    user = c.from_user
    name = (user.username and f"@{user.username}") or (user.first_name or str(user.id))[
        :32
    ]
    try:
        link_obj = await c.bot.create_chat_invite_link(
            config.channel_id,
            name=name[:32],
            creates_join_request=True,
        )
        await dba.save_user_invite_link(user.id, link_obj.invite_link, name)
        await c.message.answer(
            f"{e('🔗')} <b>Ваша персональная ссылка</b>\n\n"
            f"<code>{link_obj.invite_link}</code>\n\n"
            f"<i>Название заявки: {name}</i>",
            parse_mode="HTML",
        )
        await c.answer("Ссылка создана!")
    except Exception as ex:
        await c.answer(f"Ошибка: {ex}", show_alert=True)


@router.callback_query(F.data == "fk:v2")
async def free_key_v2(c: CallbackQuery, state: FSMContext):
    await set_screen(state, "free_key_v2")
    await c.message.edit_text(
        texts.free_key_v2_html(),
        reply_markup=back_free_key_kb(),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "ticket_menu")
async def ticket_menu(c: CallbackQuery, state: FSMContext):
    await state.set_state(None)
    existing = await db.get_open_ticket(c.from_user.id)
    if existing:
        text = (
            "У вас уже открыт тикет, закройте его кнопкой ниже или продолжите "
            "писать в этот чат чтобы обратится к администрации!"
        )
        await c.message.edit_text(
            text,
            reply_markup=close_ticket_kb(existing["id"]),
            parse_mode="HTML",
        )
        await c.answer()
        return
    await show_screen(
        c.bot, c.message.chat.id, state, "ticket_menu",
        user_id=c.from_user.id, edit_message=c.message,
    )
    await c.answer()


@router.callback_query(F.data == "tcat:question")
async def cat_question(c: CallbackQuery):
    await c.message.edit_text(texts.CAT_QUESTION, reply_markup=question_sub_kb())
    await c.answer()


@router.callback_query(F.data.startswith("tcat:"))
async def cat_other(c: CallbackQuery, state: FSMContext):
    key = c.data
    if key == "tcat:question":
        return
    text = CAT_TEXT.get(key)
    if not text:
        return
    await state.update_data(category=key.split(":")[1], subcategory=None)
    await state.set_state(TicketStates.waiting_text)
    await c.message.edit_text(
        text + f"\n\n{e('✏️')} Напишите текст тикета:",
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data == "tq:buy_key")
async def tq_buy_key(c: CallbackQuery):
    await c.message.edit_text("Как купить ключ?", reply_markup=buy_key_kb())
    await c.answer()


@router.callback_query(F.data.startswith("tq:"))
async def tq_sub(c: CallbackQuery, state: FSMContext):
    sub = c.data.split(":")[1]
    if sub in INFO_ONLY:
        await c.message.answer(INFO_ONLY[sub], reply_markup=back_main_kb())
        await c.answer()
        return
    if sub == "buy_key":
        return
    if sub in ("buy_bot", "buy_admin", "download"):
        await c.message.answer(INFO_ONLY.get(f"tq:{sub}", ""), reply_markup=back_main_kb())
        await c.answer()
        return
    if sub == "other":
        await state.update_data(category="question", subcategory="other")
        await state.set_state(TicketStates.waiting_text)
        await c.message.answer(f"{e('✏️')} Напишите текст вашего вопроса:", parse_mode="HTML")
        await c.answer()
        return
    await state.update_data(category="question", subcategory=sub)
    await state.set_state(TicketStates.waiting_text)
    await c.message.answer(f"{e('✏️')} Напишите текст вашего вопроса:", parse_mode="HTML")
    await c.answer()


@router.callback_query(F.data.startswith("close_ticket:"))
async def close_ticket_cb(c: CallbackQuery):
    from bot.services.ticket_flow import close_user_ticket

    tid = int(c.data.split(":")[1])
    ok = await close_user_ticket(c.bot, c.from_user.id, tid)
    if ok:
        await c.message.edit_text(f"{e('✅')} Тикет закрыт.", parse_mode="HTML")
    else:
        await c.answer("Тикет не найден.", show_alert=True)
    await c.answer()


@router.callback_query(F.data == "act:confirm")
async def activity_confirm(c: CallbackQuery):
    from bot.services.activity_broadcast import confirm_activity

    await confirm_activity(c.from_user.id)
    await c.message.edit_text(
        f"{e('✅')} Спасибо! Активность подтверждена.",
        parse_mode="HTML",
    )
    await c.answer("Активность учтена")


@router.callback_query(F.data == "func:broadcast")
async def func_broadcast_click(c: CallbackQuery):
    from bot.services.activity_broadcast import record_functions_click
    from bot.services.panel_links import effective_commands_url
    from bot.utils.inline_btn import ibtn_url

    await record_functions_click()
    url = effective_commands_url()
    if not url:
        await c.answer("Ссылка не настроена (COMMANDS_URL)", show_alert=True)
        return
    await c.answer()
    await c.message.reply(
        f"{e('📋')} <b>Функции бота</b>\n\n"
        f"<i>Полное описание возможностей бота:</i>",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[ibtn_url("Открыть", url, "📋")]]
        ),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("admin_close_ticket:"))
async def admin_close_ticket_cb(c: CallbackQuery):
    from bot.services.ticket_flow import close_staff_ticket

    tid = int(c.data.split(":")[1])
    ok = await close_staff_ticket(c.bot, c.from_user.id, tid)
    if ok:
        await c.answer("Тикет закрыт.", show_alert=True)
        try:
            await c.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
    else:
        await c.answer("Нет прав или тикет уже закрыт.", show_alert=True)
