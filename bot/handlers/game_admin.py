"""Управление мини-играми Лин и Р — только для создателя чата."""

from __future__ import annotations

import re

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from bot import database as db
from bot.keyboards import (
    game_admin_main_kb,
    game_lin_admin_kb,
    game_work_admin_kb,
)
from bot.services.panel_links import is_chat_owner
from bot.utils.callback_owner import ensure_callback_owner, with_owner
from bot.utils.inline_btn import ibtn
from bot.utils.fsm_context import clear_input_state
from bot.services.confirm_service import ask_confirm, register as register_confirm
from bot.utils.helpers import escape_html
from bot.emoji_registry import e

router = Router()


class GameAdminStates(StatesGroup):
    lin_cd_user = State()
    lin_promo = State()
    work_cd_user = State()
    work_treasury = State()
    work_promo = State()
    lin_name = State()


async def _chat_id(state: FSMContext) -> int | None:
    return (await state.get_data()).get("admin_chat_id")


async def _require_creator(c: CallbackQuery, state: FSMContext) -> int | None:
    chat_id = await _chat_id(state)
    if not chat_id:
        await c.answer("Нет чата.", show_alert=True)
        return None
    if not await is_chat_owner(c.bot, chat_id, c.from_user.id):
        await c.answer("Только для создателя чата.", show_alert=True)
        return None
    return chat_id


async def _resolve_user_id(chat_id: int, raw: str, bot=None) -> int | None:
    from bot.utils.user_resolve import resolve_user_id

    if bot:
        return await resolve_user_id(bot, chat_id, raw or "")
    raw = (raw or "").strip().lstrip("@")
    if raw.isdigit():
        return int(raw)
    uid = await db.find_user_by_username(raw)
    if uid:
        return uid
    return await db.find_user_by_custom_tag(chat_id, raw)


async def _show_lin_promo_list(c: CallbackQuery, state: FSMContext) -> None:
    chat_id = await _require_creator(c, state)
    if not chat_id:
        return
    promos = (await db.get_settings(chat_id)).get("games", {}).get("lin_promocodes", {})
    lines = [f"{e('🍾')} Промокоды Лин:"]
    kb_rows = []
    for code, data in promos.items():
        lines.append(
            f"<code>{code}</code> — {data.get('ml', 0)} мл "
            f"(активаций: {data.get('uses', 0)})"
        )
        kb_rows.append([
            ibtn(code, with_owner(f"gadm:lin_promo:del:{code}", c.from_user.id), "🗑")
        ])
    kb_rows.append([ibtn("Назад", with_owner("gadm:lin", c.from_user.id), "◀️")])
    await c.message.edit_text(
        "\n".join(lines) or "Нет промокодов.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows),
        parse_mode="HTML",
    )


async def _show_work_promo_list(c: CallbackQuery, state: FSMContext) -> None:
    chat_id = await _require_creator(c, state)
    if not chat_id:
        return
    from bot.services.work_game import fmt_money

    promos = (await db.get_settings(chat_id)).get("games", {}).get("work_promocodes", {})
    lines = [f"{e('💼')} Промокоды Р:"]
    kb_rows = []
    for code, data in promos.items():
        uses = int(data.get("uses") or 0)
        max_act = int(data.get("max_activations") or 0)
        remain = f" / {max_act}" if max_act else ""
        lines.append(
            f"<code>{code}</code> — {fmt_money(data.get('amount', 0))} "
            f"(активаций: {uses}{remain})"
        )
        kb_rows.append([
            ibtn(code, with_owner(f"gadm:work_promo:del:{code}", c.from_user.id), "🗑")
        ])
    kb_rows.append([ibtn("Назад", with_owner("gadm:work", c.from_user.id), "◀️")])
    await c.message.edit_text(
        "\n".join(lines) or "Нет промокодов.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("gadm:menu"))
async def gadm_menu(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = await _require_creator(c, state)
    if not chat_id:
        return
    await c.message.edit_text(
        f"{e('🎮')} <b>Управление играми</b>\nЧат: <code>{chat_id}</code>",
        reply_markup=game_admin_main_kb(c.from_user.id),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("gadm:lin"))
async def gadm_lin(c: CallbackQuery, state: FSMContext):
    base, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = await _require_creator(c, state)
    if not chat_id:
        return

    if base == "gadm:lin":
        from bot.services.games_settings import lin_display_name

        settings = await db.get_settings(chat_id)
        name = lin_display_name(settings)
        await c.message.edit_text(
            f"{e('🍾')} <b>Управление {escape_html(name)}</b>\n"
            f"Текущее имя: <b>{escape_html(name)}</b>",
            reply_markup=game_lin_admin_kb(c.from_user.id),
            parse_mode="HTML",
        )
        await c.answer()
        return

    if base == "gadm:lin_name":
        await state.set_state(GameAdminStates.lin_name)
        await c.message.answer(
            "Введите новое отображаемое имя игры (3–32 символа)\n"
            "или <code>-</code> чтобы сбросить на «Лин».",
            parse_mode="HTML",
        )
        await c.answer()
        return

    if base == "gadm:lin_cd_all":
        n = await db.lin_clear_cooldown(chat_id)
        await c.answer(f"КД снят у {n} игроков.", show_alert=True)
        return

    if base == "gadm:lin_cd_user":
        await state.set_state(GameAdminStates.lin_cd_user)
        await c.message.answer("Укажите @username, id или тег пользователя:")
        await c.answer()
        return

    if base == "gadm:lin_promo":
        await state.set_state(GameAdminStates.lin_promo)
        await c.message.answer(
            "Формат: <code>КОД|мл</code>\nПример: <code>SUMMER|50</code>",
            parse_mode="HTML",
        )
        await c.answer()
        return

    if base == "gadm:lin_promo:list":
        await _show_lin_promo_list(c, state)
        await c.answer()
        return

    if base.startswith("gadm:lin_promo:del:"):
        chat_id = await _require_creator(c, state)
        if not chat_id:
            return
        code = base.split(":")[-1]
        settings = await db.get_settings(chat_id)
        games = settings.setdefault("games", {})
        promos = games.setdefault("lin_promocodes", {})
        if code in promos:
            del promos[code]
            settings["games"] = games
            await db.save_settings(chat_id, settings)
        await c.answer("Удалено.")
        await _show_lin_promo_list(c, state)
        return


@router.callback_query(F.data.startswith("gadm:work"))
async def gadm_work(c: CallbackQuery, state: FSMContext):
    base, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = await _require_creator(c, state)
    if not chat_id:
        return

    if base == "gadm:work":
        treasury = await db.get_work_treasury(chat_id)
        from bot.services.work_game import fmt_money

        await c.message.edit_text(
            f"{e('💼')} <b>Управление Р</b>\n"
            f"Казна: <b>{fmt_money(treasury)}</b>",
            reply_markup=game_work_admin_kb(c.from_user.id),
            parse_mode="HTML",
        )
        await c.answer()
        return

    if base == "gadm:work_cd_all":
        n = await db.work_clear_robbery_cd(chat_id)
        await c.answer(f"КД ограбления снят у {n} игроков.", show_alert=True)
        return

    if base == "gadm:work_cd_user":
        await state.set_state(GameAdminStates.work_cd_user)
        await c.message.answer("Укажите @username, id или тег пользователя:")
        await c.answer()
        return

    if base == "gadm:work_treasury":
        await state.set_state(GameAdminStates.work_treasury)
        await c.message.answer("Введите сумму пополнения казны (₽):")
        await c.answer()
        return

    if base == "gadm:work_promo":
        await state.set_state(GameAdminStates.work_promo)
        await c.message.answer(
            "Формат: <code>КОД|сумма|лимит</code>\n"
            "Пример: <code>BONUS|100000|50</code> (лимит необязателен)",
            parse_mode="HTML",
        )
        await c.answer()
        return

    if base == "gadm:work_promo:list":
        await _show_work_promo_list(c, state)
        await c.answer()
        return

    if base.startswith("gadm:work_promo:del:"):
        chat_id = await _require_creator(c, state)
        if not chat_id:
            return
        code = base.split(":")[-1]
        settings = await db.get_settings(chat_id)
        games = settings.setdefault("games", {})
        promos = games.setdefault("work_promocodes", {})
        if code in promos:
            del promos[code]
            settings["games"] = games
            await db.save_settings(chat_id, settings)
        await c.answer("Удалено.")
        await _show_work_promo_list(c, state)
        return


@router.message(GameAdminStates.lin_cd_user, F.chat.type == "private")
async def gadm_lin_cd_user_input(message: Message, state: FSMContext):
    chat_id = await _chat_id(state)
    if not chat_id:
        await message.answer("Сначала вызовите /amoder в чате.")
        return
    uid = await _resolve_user_id(chat_id, message.text or "", message.bot)
    if not uid:
        await message.reply("Пользователь не найден.")
        return
    n = await db.lin_clear_cooldown(chat_id, uid)
    await message.reply(
        f"{e('✅')} КД Лин снят" + ("" if n else " (игрок не найден)."),
        parse_mode="HTML",
    )
    await clear_input_state(state)


@router.message(GameAdminStates.lin_name, F.chat.type == "private")
async def gadm_lin_name_input(message: Message, state: FSMContext):
    from bot.services.chat_settings_helpers import set_lin_game_name
    from bot.services.games_settings import lin_display_name

    chat_id = await _chat_id(state)
    if not chat_id:
        await message.answer("Сначала вызовите /amoder в чате.")
        return
    raw = (message.text or "").strip()
    if raw == "-":
        await set_lin_game_name(chat_id, None)
        await message.reply(f"{e('✅')} Имя сброшено: <b>Лин</b>", parse_mode="HTML")
    elif len(raw) < 3 or len(raw) > 32:
        await message.reply("Имя должно быть от 3 до 32 символов (или «-» для сброса).")
        return
    else:
        await set_lin_game_name(chat_id, raw)
        settings = await db.get_settings(chat_id)
        name = lin_display_name(settings)
        await message.reply(
            f"{e('✅')} Отображаемое имя: <b>{escape_html(name)}</b>",
            parse_mode="HTML",
        )
    await clear_input_state(state)


@router.message(GameAdminStates.lin_promo, F.chat.type == "private")
async def gadm_lin_promo_input(message: Message, state: FSMContext):
    chat_id = await _chat_id(state)
    if not chat_id:
        await message.answer("Сначала вызовите /amoder в чате.")
        return
    raw = (message.text or "").strip()
    if "|" not in raw:
        await message.reply("Формат: КОД|мл")
        return
    code, val = raw.split("|", 1)
    code = code.strip().upper()
    if not re.match(r'^[A-Z0-9]{3,20}$', code):
        await message.reply("Код: 3–20 символов, uppercase, без пробелов.")
        return
    try:
        ml = int(val.strip())
    except ValueError:
        await message.reply("Мл должны быть числом.")
        return
    if ml <= 0:
        await message.reply("Мл должны быть больше 0.")
        return
    kb = await ask_confirm(
        user_id=message.from_user.id,
        chat_id=chat_id,
        label=f"lin_promo:{chat_id}:{code}",
        payload={
            "kind": "lin_promo",
            "chat_id": chat_id,
            "code": code,
            "ml": ml,
            "clear_state": True,
        },
    )
    await message.answer(
        f"Создать промокод Лин <code>{code}</code> (+{ml} мл)?",
        reply_markup=kb,
        parse_mode="HTML",
    )


@router.message(GameAdminStates.work_cd_user, F.chat.type == "private")
async def gadm_work_cd_user_input(message: Message, state: FSMContext):
    chat_id = await _chat_id(state)
    if not chat_id:
        await message.answer("Сначала вызовите /amoder в чате.")
        return
    uid = await _resolve_user_id(chat_id, message.text or "", message.bot)
    if not uid:
        await message.reply("Пользователь не найден.")
        return
    n = await db.work_clear_robbery_cd(chat_id, uid)
    await message.reply(
        f"{e('✅')} КД ограбления снят" + ("" if n else " (игрок не найден)."),
        parse_mode="HTML",
    )
    await clear_input_state(state)


@router.message(GameAdminStates.work_treasury, F.chat.type == "private")
async def gadm_work_treasury_input(message: Message, state: FSMContext):
    chat_id = await _chat_id(state)
    if not chat_id:
        await message.answer("Сначала вызовите /amoder в чате.")
        return
    try:
        amount = int((message.text or "").strip().replace(" ", ""))
    except ValueError:
        await message.reply("Введите число.")
        return
    if amount <= 0:
        await message.reply("Сумма должна быть больше 0.")
        return
    kb = await ask_confirm(
        user_id=message.from_user.id,
        chat_id=chat_id,
        label=f"work_treasury:{chat_id}:{amount}",
        payload={
            "kind": "work_treasury",
            "chat_id": chat_id,
            "amount": amount,
            "clear_state": True,
        },
    )
    from bot.services.work_game import fmt_money
    await message.answer(
        f"Пополнить казну на <b>{fmt_money(amount)}</b>?",
        reply_markup=kb,
        parse_mode="HTML",
    )


@router.message(GameAdminStates.work_promo, F.chat.type == "private")
async def gadm_work_promo_input(message: Message, state: FSMContext):
    chat_id = await _chat_id(state)
    if not chat_id:
        await message.answer("Сначала вызовите /amoder в чате.")
        return
    raw = (message.text or "").strip()
    if "|" not in raw:
        await message.reply("Формат: КОД|сумма|лимит")
        return
    parts = raw.split("|")
    code = parts[0].strip().upper()
    val = parts[1] if len(parts) > 1 else ""
    max_act_raw = parts[2].strip() if len(parts) > 2 else "0"
    if not re.match(r'^[A-Z0-9]{3,20}$', code):
        await message.reply("Код: 3–20 символов, uppercase, без пробелов.")
        return
    try:
        amount = int(val.strip().replace(" ", ""))
    except ValueError:
        await message.reply("Сумма должна быть числом.")
        return
    if amount <= 0:
        await message.reply("Сумма должна быть больше 0.")
        return
    try:
        max_activations = int(max_act_raw.replace(" ", "") or "0")
    except ValueError:
        await message.reply("Лимит активаций должен быть числом.")
        return
    if max_activations < 0:
        await message.reply("Лимит не может быть отрицательным.")
        return
    kb = await ask_confirm(
        user_id=message.from_user.id,
        chat_id=chat_id,
        label=f"work_promo:{chat_id}:{code}",
        payload={
            "kind": "work_promo",
            "chat_id": chat_id,
            "code": code,
            "amount": amount,
            "max_activations": max_activations,
            "clear_state": True,
        },
    )
    from bot.services.work_game import fmt_money
    limit_line = f", лимит {max_activations}" if max_activations else ""
    await message.answer(
        f"Создать промокод Р <code>{code}</code> ({fmt_money(amount)}{limit_line})?",
        reply_markup=kb,
        parse_mode="HTML",
    )


async def _execute_work_treasury(c: CallbackQuery, payload: dict, state: FSMContext) -> None:
    chat_id = payload["chat_id"]
    amount = payload["amount"]
    total = await db.work_add_treasury(chat_id, amount)
    from bot.services.work_game import fmt_money
    await c.message.edit_text(
        f"{e('✅')} Казна пополнена на {fmt_money(amount)}.\n"
        f"Сейчас: <b>{fmt_money(total)}</b>",
        parse_mode="HTML",
    )
    await state.set_state(None)


async def _execute_work_promo(c: CallbackQuery, payload: dict, state: FSMContext) -> None:
    chat_id = payload["chat_id"]
    code = payload["code"]
    amount = payload["amount"]
    max_activations = int(payload.get("max_activations") or 0)
    settings = await db.get_settings(chat_id)
    games = settings.setdefault("games", {})
    promos = games.setdefault("work_promocodes", {})
    promos[code] = {
        "amount": amount,
        "uses": 0,
        "max_activations": max_activations,
        "claimed": promos.get(code, {}).get("claimed", []),
    }
    settings["games"] = games
    await db.save_settings(chat_id, settings)
    from bot.services.work_game import fmt_money
    await c.message.edit_text(
        f"{e('✅')} Промокод Р создан: <code>{code}</code> ({fmt_money(amount)})\n"
        f"Активация: <code>Р промокод {code}</code>",
        parse_mode="HTML",
    )
    await state.set_state(None)


async def _execute_lin_promo(c: CallbackQuery, payload: dict, state: FSMContext) -> None:
    chat_id = payload["chat_id"]
    code = payload["code"]
    ml = payload["ml"]
    try:
        settings = await db.get_settings(chat_id)
        games = settings.setdefault("games", {})
        promos = games.setdefault("lin_promocodes", {})
        promos[code] = {"ml": ml, "uses": 0, "claimed": promos.get(code, {}).get("claimed", [])}
        settings["games"] = games
        await db.save_settings(chat_id, settings)
    except Exception as ex:
        await c.message.edit_text(
            f"Ошибка сохранения: <code>{escape_html(str(ex))}</code>",
            parse_mode="HTML",
        )
        await state.set_state(None)
        return
    await c.message.edit_text(
        f"{e('✅')} Промокод Лин создан: <code>{code}</code> (+{ml} мл)\n"
        f"Активация: <code>Лин промокод {code}</code>",
        parse_mode="HTML",
    )
    await state.set_state(None)


register_confirm("work_treasury", _execute_work_treasury)
register_confirm("work_promo", _execute_work_promo)
register_confirm("lin_promo", _execute_lin_promo)
