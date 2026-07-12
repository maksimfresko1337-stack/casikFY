"""Навигация в ЛС: Menu = шаг назад, не всегда в главное меню."""

from aiogram import Bot
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import texts
from bot.keyboards import (
    buy_bot_kb,
    free_key_kb,
    main_menu_kb,
    menu_keyboard,
    sub_keyboard,
    ticket_categories_kb,
)
from bot.services.subscription import check_channel_member

# экран → родитель (шаг назад)
NAV_PARENT: dict[str, str] = {
    "free_key_v1": "free_key",
    "free_key_v2": "free_key",
    "funcs": "buy_bot",
    "buy_bot": "main",
    "free_key": "main",
    "ticket_menu": "main",
}


async def set_screen(state: FSMContext, screen: str) -> None:
    await state.update_data(dm_screen=screen)


async def show_screen(
    bot: Bot,
    chat_id: int,
    state: FSMContext,
    screen: str,
    *,
    user_id: int | None = None,
    edit_message: Message | None = None,
) -> None:
    await set_screen(state, screen)
    text, markup = await _screen_content(bot, screen, user_id)

    if edit_message:
        try:
            await edit_message.edit_text(text, reply_markup=markup, parse_mode="HTML")
            return
        except Exception:
            pass

    await bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")


async def _screen_content(
    bot: Bot, screen: str, user_id: int | None
) -> tuple[str, object]:
    from bot.services.panel_links import (
        bot_username,
        effective_add_bot_url,
        effective_channel_url,
    )

    uname = await bot_username(bot)
    add_url = await effective_add_bot_url(bot)
    channel_url = effective_channel_url()
    if screen == "main":
        show_free = False
        if user_id is not None:
            show_free = await check_channel_member(bot, user_id)
        return texts.welcome_html(bot_username=uname), main_menu_kb(
            show_free_key=show_free,
            add_bot_url=add_url,
            channel_url=channel_url,
        )
    if screen == "buy_bot":
        return texts.buy_bot_html(), buy_bot_kb()
    if screen == "free_key":
        return texts.free_key_html(), free_key_kb()
    if screen == "free_key_v1":
        from bot.cms_keyboards import free_key_v1_kb
        from bot.keyboards import back_main_kb

        return texts.free_key_v1_html(), free_key_v1_kb()
    if screen == "free_key_v2":
        from bot.keyboards import back_main_kb

        return texts.free_key_v2_html(), back_main_kb()
    if screen == "ticket_menu":
        return texts.ticket_start_html(), ticket_categories_kb()
    show_free = False
    if user_id is not None:
        show_free = await check_channel_member(bot, user_id)
    return texts.welcome_html(), main_menu_kb(show_free_key=show_free)


async def go_back(
    bot: Bot,
    chat_id: int,
    state: FSMContext,
    *,
    user_id: int | None = None,
    edit_message: Message | None = None,
) -> None:
    data = await state.get_data()
    current = data.get("dm_screen", "main")
    parent = NAV_PARENT.get(current, "main")
    await show_screen(
        bot, chat_id, state, parent, user_id=user_id, edit_message=edit_message
    )


async def handle_menu_button(message: Message, state: FSMContext) -> None:
    """Кнопка Menu — один шаг назад."""
    await go_back(
        message.bot,
        message.chat.id,
        state,
        user_id=message.from_user.id,
    )


async def handle_menu_callback(callback: CallbackQuery, state: FSMContext) -> None:
    await go_back(
        callback.bot,
        callback.message.chat.id,
        state,
        user_id=callback.from_user.id,
        edit_message=callback.message,
    )
    await callback.answer()


async def send_welcome(message: Message, state: FSMContext) -> None:
    from bot.services.panel_links import (
        bot_username,
        effective_add_bot_url,
        effective_channel_url,
    )

    await set_screen(state, "main")
    show_free = await check_channel_member(message.bot, message.from_user.id)
    uname = await bot_username(message.bot)
    add_url = await effective_add_bot_url(message.bot)
    channel_url = effective_channel_url()
    await message.answer(
        texts.welcome_html(bot_username=uname),
        reply_markup=main_menu_kb(
            show_free_key=show_free,
            add_bot_url=add_url,
            channel_url=channel_url,
        ),
        parse_mode="HTML",
    )
    await message.answer("Меню:", reply_markup=menu_keyboard())


async def show_freekey_screen(
    message: Message, state: FSMContext, *, variant: str | None = None
) -> None:
    """Deep-link /start freekey[_v1|_v2]."""
    if await check_channel_member(message.bot, message.from_user.id):
        screen = "free_key"
        if variant == "v1":
            screen = "free_key_v1"
        elif variant == "v2":
            screen = "free_key_v2"
        await show_screen(
            message.bot,
            message.chat.id,
            state,
            screen,
            user_id=message.from_user.id,
        )
        return
    await message.answer(
        f"{texts.sub_html()}\n\n<i>Бесплатный ключ доступен после подписки на канал.</i>",
        reply_markup=sub_keyboard(),
        parse_mode="HTML",
    )
