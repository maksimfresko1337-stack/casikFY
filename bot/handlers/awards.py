from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import database as db
from bot.keyboards import awards_manage_kb
from bot.services.mod_levels import can_manage_awards, get_mod_level
from bot.services.mod_notify import notify_award_change
from bot.services.moderation import can_moderate
from bot.emoji_registry import e

router = Router()


class AwardEditStates(StatesGroup):
    waiting_text = State()


@router.callback_query(F.data.startswith("awd:del:"))
async def award_delete(c: CallbackQuery):
    _, _, chat_id, user_id, idx = c.data.split(":")
    chat_id, user_id, idx = int(chat_id), int(user_id), int(idx)
    perm = await can_manage_awards(chat_id, c.from_user.id)
    if not perm.allowed:
        await c.answer(perm.reason, show_alert=True)
        return
    awards_before = await db.get_awards(chat_id, user_id)
    old = awards_before[idx] if idx < len(awards_before) else "?"
    await db.remove_award_at(chat_id, user_id, idx)
    await notify_award_change(
        c.bot, chat_id, c.from_user.id, user_id, "Удалена", old
    )
    awards = await db.get_awards(chat_id, user_id)
    await c.message.edit_reply_markup(reply_markup=awards_manage_kb(awards, chat_id, user_id))
    await c.answer("Удалено.")


@router.callback_query(F.data.startswith("awd:edit:"))
async def award_edit(c: CallbackQuery, state: FSMContext):
    _, _, chat_id, user_id, idx = c.data.split(":")
    chat_id, user_id, idx = int(chat_id), int(user_id), int(idx)
    perm = await can_manage_awards(chat_id, c.from_user.id)
    if not perm.allowed:
        await c.answer(perm.reason, show_alert=True)
        return
    await state.update_data(
        award_chat_id=chat_id, award_user_id=user_id, award_idx=idx
    )
    await state.set_state(AwardEditStates.waiting_text)
    await c.message.answer("Введите новый текст награды:")
    await c.answer()


@router.message(AwardEditStates.waiting_text)
async def award_edit_save(message: Message, state: FSMContext):
    data = await state.get_data()
    chat_id = data.get("award_chat_id")
    user_id = data.get("award_user_id")
    idx = data.get("award_idx")
    if chat_id is None:
        await state.clear()
        return
    perm = await can_manage_awards(chat_id, message.from_user.id)
    if not perm.allowed:
        await state.clear()
        return
    new_text = message.text.strip()
    await db.edit_award_at(chat_id, user_id, idx, new_text)
    await notify_award_change(
        message.bot, chat_id, message.from_user.id, user_id, "Изменена", new_text
    )
    awards = await db.get_awards(chat_id, user_id)
    await message.reply(
        f"{e('✅')} Изменено.",
        reply_markup=awards_manage_kb(awards, chat_id, user_id),
        parse_mode="HTML",
    )
    await state.clear()


@router.callback_query(F.data == "noop")
async def noop(c: CallbackQuery):
    await c.answer()
