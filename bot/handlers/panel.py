import re

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import database as db
from bot import texts
from bot.handlers.start import TagStates
from bot.keyboards import panel_kb, tag_manage_kb
from bot.services.confirm_service import ask_confirm, register as register_confirm
from bot.services.feature_flags import is_enabled
from bot.utils.callback_owner import ensure_callback_owner
from bot.utils import html_ui as h
from bot.emoji_registry import e

router = Router()


async def _apply_telegram_tag(bot: Bot, chat_id: int, user_id: int, tag: str | None) -> str:
    """Promote with custom title (minimal rights) or demote."""
    try:
        if tag:
            await bot.promote_chat_member(
                chat_id,
                user_id,
                can_manage_chat=False,
                can_delete_messages=False,
                can_manage_video_chats=False,
                can_restrict_members=False,
                can_promote_members=False,
                can_change_info=False,
                can_invite_users=False,
                can_pin_messages=False,
                can_post_messages=False,
                can_edit_messages=False,
                is_anonymous=False,
                custom_title=tag[:16],
            )
            return "Тег отображается у участника в чате."
        await bot.promote_chat_member(
            chat_id,
            user_id,
            can_manage_chat=False,
            can_delete_messages=False,
            can_manage_video_chats=False,
            can_restrict_members=False,
            can_promote_members=False,
            can_change_info=False,
            can_invite_users=False,
            can_pin_messages=False,
            custom_title="",
        )
        return "Тег в чате снят."
    except Exception as err:
        return (
            f"Тег сохранён в боте, но Telegram не применил его "
            f"<i>({h.val(str(err)[:80])})</i>"
        )


def _panel_text(name: str) -> str:
    return (
        f"{h.compact('Панель пользователя', f'<b>{name}</b>')}\n\n"
        f"{h.quote('Вспомогательные функции чата — тег, команды словом.')}"
    )


@router.callback_query(F.data.startswith("panel:back"))
async def panel_back(c: CallbackQuery):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    name = c.from_user.full_name
    await c.message.edit_text(
        _panel_text(name),
        reply_markup=panel_kb(c.from_user.id),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("panel:words"))
async def panel_words(c: CallbackQuery):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    if not await is_enabled("panel", "words"):
        await c.answer("Раздел временно отключён администратором.", show_alert=True)
        return
    await c.message.edit_text(
        texts.word_commands_html(),
        reply_markup=panel_kb(c.from_user.id),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("panel:tag"))
async def panel_tag(c: CallbackQuery):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    if not await is_enabled("panel", "tag"):
        await c.answer("Раздел временно отключён администратором.", show_alert=True)
        return
    member = await db.get_member(c.message.chat.id, c.from_user.id)
    has = bool(member and member.get("custom_tag"))
    await c.message.edit_text(
        f"{h.compact('Кастомный тег', 'До 16 символов · буквы и цифры')}",
        reply_markup=tag_manage_kb(has, c.from_user.id),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("tag:set"))
@router.callback_query(F.data.startswith("tag:edit"))
async def tag_set(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    await state.set_state(TagStates.waiting_tag)
    await state.update_data(chat_id=c.message.chat.id)
    await c.message.answer(
        "Отправьте название тега (до 16 букв, только буквы и цифры):"
    )
    await c.answer()


async def _do_tag_del(c: CallbackQuery, payload: dict, state: FSMContext) -> None:
    chat_id = payload.get("chat_id")
    uid = payload.get("user_id")
    if not chat_id or not uid:
        return
    await db.set_custom_tag(chat_id, uid, None)
    note = await _apply_telegram_tag(c.bot, chat_id, uid, None)
    await c.message.edit_text(
        f"{e('✅')} <b>Тег удалён</b>\n<i>{note}</i>",
        reply_markup=tag_manage_kb(False, uid),
        parse_mode="HTML",
    )


register_confirm("tag_del", _do_tag_del)


@router.callback_query(F.data.startswith("tag:del"))
async def tag_del(c: CallbackQuery):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = c.message.chat.id
    uid = c.from_user.id
    kb = await ask_confirm(
        uid,
        chat_id,
        "tag_del",
        {
            "kind": "tag_del",
            "chat_id": chat_id,
            "user_id": uid,
            "cancel_text": f"{e('❌')} Удаление тега отменено.",
        },
    )
    await c.message.edit_text(
        f"{e('⚠️')} <b>Удалить тег?</b>\n{h.hint('Действие необратимо в боте.')}",
        reply_markup=kb,
        parse_mode="HTML",
    )
    await c.answer()


@router.message(TagStates.waiting_tag)
async def tag_receive(message: Message, state: FSMContext):
    tag = (message.text or "").strip()
    if not re.fullmatch(r"[A-Za-zА-Яа-яЁё0-9]{1,16}", tag):
        await message.reply("Только буквы и цифры, до 16 символов.")
        return
    data = await state.get_data()
    chat_id = data.get("chat_id", message.chat.id)
    await db.set_custom_tag(chat_id, message.from_user.id, tag)
    note = await _apply_telegram_tag(
        message.bot, chat_id, message.from_user.id, tag
    )
    await message.reply(
        f"{e('✅')} Ваш тег: <b>{tag}</b>\n<i>{note}</i>",
        parse_mode="HTML",
    )
    await state.clear()
