"""Система подтверждений для критичных действий."""

from __future__ import annotations

import hashlib
import time
from typing import Any, Awaitable, Callable

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup

from bot.utils.inline_btn import ibtn
from bot.emoji_registry import e

confirm_router = Router()

_pending_confirm: dict[str, dict[str, Any]] = {}
_HANDLERS: dict[str, Callable[[CallbackQuery, dict[str, Any], FSMContext], Awaitable[None]]] = {}


def register(kind: str, func: Callable[[CallbackQuery, dict[str, Any], FSMContext], Awaitable[None]]) -> None:
    _HANDLERS[kind] = func


def _make_hash(user_id: int, action: str) -> str:
    raw = f"{user_id}:{action}:{time.time()}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


async def ask_confirm(
    user_id: int,
    chat_id: int,
    label: str,
    payload: dict[str, Any],
    ttl: int = 60,
) -> InlineKeyboardMarkup | None:
    h = _make_hash(user_id, label)
    _pending_confirm[h] = {
        "user_id": user_id,
        "chat_id": chat_id,
        "payload": payload,
        "expires": time.time() + ttl,
    }
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("Да", f"confirm:yes:{h}", "✅"),
                ibtn("Отмена", f"confirm:no:{h}", "❌"),
            ]
        ]
    )


def pop_confirm(hash_str: str) -> dict[str, Any] | None:
    entry = _pending_confirm.pop(hash_str, None)
    if entry and time.time() > entry["expires"]:
        return None
    return entry


def _cleanup_expired() -> None:
    now = time.time()
    expired = [k for k, v in _pending_confirm.items() if now > v["expires"]]
    for k in expired:
        del _pending_confirm[k]


@confirm_router.callback_query(F.data.startswith("confirm:"))
async def handle_confirm(c: CallbackQuery, state: FSMContext):
    _cleanup_expired()
    parts = c.data.split(":")
    if len(parts) < 3:
        return
    _, action, h = parts[0], parts[1], ":".join(parts[2:])
    entry = pop_confirm(h)
    if not entry:
        await c.answer("Подтверждение истекло.", show_alert=True)
        return
    if entry["user_id"] != c.from_user.id:
        await c.answer("⛔ Не для тебя.", show_alert=True)
        return
    payload = entry["payload"]
    await c.answer()
    if action == "yes":
        handler = _HANDLERS.get(payload.get("kind", ""))
        if handler:
            await handler(c, payload, state)
        else:
            await c.message.edit_text("Неизвестное действие.", reply_markup=payload.get("back_kb"))
    else:
        await _cancel_confirm(c, payload, state)


async def _cancel_confirm(c: CallbackQuery, payload: dict[str, Any], state: FSMContext) -> None:
    back_kb = payload.get("back_kb")
    text = payload.get("cancel_text", "Действие отменено.")
    if back_kb:
        await c.message.edit_text(text, reply_markup=back_kb)
    else:
        await c.message.edit_text(text)
    if payload.get("clear_state"):
        await state.set_state(None)
