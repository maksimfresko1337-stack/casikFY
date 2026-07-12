"""Создание и публикация постов в каналы."""

import re
import time
from datetime import datetime, timedelta

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import db_admin as dba
from bot.emoji_registry import e
from bot.utils.cms_ui import block, screen
from bot.handlers.bot_admin import is_bot_admin
from bot.cms_keyboards import (
    post_buttons_menu_kb,
    post_media_type_kb,
    post_preview_kb,
    schedule_quick_kb,
)
from bot.services.cms_scheduler import cancel_post_job, schedule_post
from bot.services.entities import entities_to_json
from bot.services.formatted_send import copy_or_send
from bot.services.premium_text import help_premium_syntax
from bot.services.post_publish import build_keyboard, publish_post
from bot.states.cms_states import PostStates

router = Router()

DATE_RE = re.compile(
    r"^(\d{1,2})\.(\d{1,2})\.(\d{4})\s+(\d{1,2}):(\d{2})$"
)


async def _send_post_preview(bot, chat_id: int, post: dict, post_id: int) -> None:
    kb_preview = build_keyboard(post.get("buttons") or [])
    await copy_or_send(
        bot, chat_id, post, reply_markup=kb_preview, allow_copy=True
    )
    await bot.send_message(
        chat_id,
        screen(
            "Редактор поста",
            "Превью с премиум-эмодзи (синтаксис {ID}).",
        ),
        reply_markup=post_preview_kb(post_id),
        parse_mode="HTML",
    )


@router.callback_query(F.data.startswith("post:new:"))
async def post_new(c: CallbackQuery, state: FSMContext):
    if not is_bot_admin(c.from_user.id):
        return
    channel_id = int(c.data.split(":")[2])
    await state.set_state(PostStates.waiting_text)
    await state.update_data(post_channel_id=channel_id, post_buttons=[])
    await c.message.edit_text(
        screen(
            "Создание поста",
            "Отправьте текст одним сообщением.",
            block(
                "Премиум-эмодзи",
                "🎁{ID} — эмодзи + ID в скобках",
                "{ID} — подставится ⭐",
                "пример: 🎁{5368324170671202286}",
            ),
            block(
                "Ещё",
                "жирный, курсив, ссылки из Telegram",
            ),
        ),
        parse_mode="HTML",
    )
    await c.answer()


@router.message(PostStates.waiting_text, F.chat.type == "private")
async def post_text(message: Message, state: FSMContext):
    if not is_bot_admin(message.from_user.id):
        return
    text = message.text or message.caption or ""
    if not text.strip():
        await message.answer("Отправьте текст поста.")
        return
    raw_entities = message.entities or message.caption_entities or []
    data = await state.get_data()
    channel_id = data["post_channel_id"]
    post_id = await dba.create_post(
        {
            "channel_id": channel_id,
            "owner_id": message.from_user.id,
            "text": text,
            "entities": entities_to_json(raw_entities),
            "source_chat_id": message.chat.id,
            "source_message_id": message.message_id,
            "status": "draft",
        }
    )
    await state.update_data(post_id=post_id)
    await state.set_state(None)
    post = await dba.get_post(post_id)
    await _send_post_preview(message.bot, message.chat.id, post, post_id)


@router.callback_query(F.data == "post:help_premium")
async def post_help_premium(c: CallbackQuery):
    await c.message.answer(help_premium_syntax(), parse_mode="HTML")
    await c.answer()


@router.callback_query(F.data.startswith("post:preview:"))
async def post_preview_cb(c: CallbackQuery):
    post_id = int(c.data.split(":")[2])
    post = await dba.get_post(post_id)
    if post:
        await _send_post_preview(c.bot, c.message.chat.id, post, post_id)
    await c.answer()


@router.callback_query(F.data.startswith("post:media:"))
async def post_media_menu(c: CallbackQuery):
    post_id = int(c.data.split(":")[2])
    await c.message.edit_text(
        "Выберите тип медиа:",
        reply_markup=post_media_type_kb(post_id),
    )
    await c.answer()


@router.callback_query(F.data.startswith("post:mt:"))
async def post_media_type(c: CallbackQuery, state: FSMContext):
    parts = c.data.split(":")
    mt = parts[2]
    post_id = int(parts[-1])
    if mt == "none":
        await dba.update_post(post_id, media_type=None, media_file_id=None)
        post = await dba.get_post(post_id)
        await _send_post_preview(c.bot, c.message.chat.id, post, post_id)
        await c.answer()
        return
    await state.set_state(PostStates.waiting_media_file)
    await state.update_data(post_id=post_id, pending_media_type=mt)
    await c.message.edit_text(f"Отправьте файл ({mt}):")
    await c.answer()


@router.message(PostStates.waiting_media_file, F.chat.type == "private")
async def post_media_file(message: Message, state: FSMContext):
    data = await state.get_data()
    post_id = data["post_id"]
    mt = data["pending_media_type"]
    file_id = None
    if mt == "photo" and message.photo:
        file_id = message.photo[-1].file_id
    elif mt == "video" and message.video:
        file_id = message.video.file_id
    elif mt == "animation" and message.animation:
        file_id = message.animation.file_id
    if not file_id:
        await message.answer("Пришлите нужный тип файла.")
        return
    await dba.update_post(
        post_id,
        media_type=mt,
        media_file_id=file_id,
        source_chat_id=None,
        source_message_id=None,
    )
    await state.clear()
    post = await dba.get_post(post_id)
    await _send_post_preview(message.bot, message.chat.id, post, post_id)


@router.callback_query(F.data.startswith("post:btn:"))
async def post_btn_menu(c: CallbackQuery):
    post_id = int(c.data.split(":")[2])
    await c.message.edit_text(
        "Выберите тип кнопки:",
        reply_markup=post_buttons_menu_kb(post_id),
    )
    await c.answer()


@router.callback_query(F.data.startswith("post:bt:"))
async def post_btn_type_pick(c: CallbackQuery, state: FSMContext):
    parts = c.data.split(":")
    btype = parts[2]
    post_id = int(parts[-1])
    await state.update_data(post_id=post_id, btn_type=btype)
    if btype == "url":
        await state.set_state(PostStates.waiting_button_text)
        await c.message.answer(
            "Текст кнопки (URL). Отмена: /cancel",
        )
    elif btype == "bot":
        await state.set_state(PostStates.waiting_button_text)
        await c.message.answer(
            "Текст кнопки (ответ бота в ЛС). Отмена: /cancel",
        )
    elif btype == "cnt":
        await state.set_state(PostStates.waiting_button_text)
        await c.message.answer(
            "Подпись счётчика (например «Участвовать»). Отмена: /cancel",
        )
    elif btype == "react":
        import secrets

        post = await dba.get_post(post_id)
        buttons = post.get("buttons") or []
        tok_l = f"c{post_id}_l{secrets.token_hex(3)}"
        tok_d = f"c{post_id}_d{secrets.token_hex(3)}"
        buttons.append(
            [
                {
                    "type": "counter",
                    "text": "👍",
                    "label": "👍",
                    "token": tok_l,
                    "count": 0,
                },
                {
                    "type": "counter",
                    "text": "👎",
                    "label": "👎",
                    "token": tok_d,
                    "count": 0,
                },
            ]
        )
        import json

        await dba.update_post(
            post_id, buttons_json=json.dumps(buttons, ensure_ascii=False)
        )
        post = await dba.get_post(post_id)
        await _send_post_preview(c.bot, c.message.chat.id, post, post_id)
    await c.answer()


@router.message(PostStates.waiting_button_text, F.chat.type == "private")
async def post_btn_text(message: Message, state: FSMContext):
    if (message.text or "").strip() == "/cancel":
        await state.clear()
        await message.answer("Отменено.")
        return
    await state.update_data(btn_text=message.text)
    data = await state.get_data()
    btype = data.get("btn_type", "url")
    if btype == "url":
        await state.set_state(PostStates.waiting_button_url)
        await message.answer("URL для кнопки. Отмена: /cancel")
        return
    if btype == "bot":
        await state.set_state(PostStates.waiting_button_bot_text)
        await message.answer(
            "Текст ответа бота (отправится в ЛС при нажатии). Отмена: /cancel",
        )
        return
    if btype == "cnt":
        await state.set_state(PostStates.waiting_button_counter_goal)
        await message.answer(
            "Цель счётчика (число, 0 — без лимита). Отмена: /cancel",
        )
        return


@router.message(PostStates.waiting_button_url, F.chat.type == "private")
async def post_btn_url(message: Message, state: FSMContext):
    if (message.text or "").strip() == "/cancel":
        await state.clear()
        await message.answer("Отменено.")
        return
    data = await state.get_data()
    post_id = data["post_id"]
    post = await dba.get_post(post_id)
    buttons = post.get("buttons") or []
    buttons.append(
        [{"type": "url", "text": data["btn_text"], "url": message.text.strip()}]
    )
    import json

    await dba.update_post(post_id, buttons_json=json.dumps(buttons, ensure_ascii=False))
    await state.clear()
    post = await dba.get_post(post_id)
    await _send_post_preview(message.bot, message.chat.id, post, post_id)


@router.message(PostStates.waiting_button_bot_text, F.chat.type == "private")
async def post_btn_bot_response(message: Message, state: FSMContext):
    if (message.text or "").strip() == "/cancel":
        await state.clear()
        await message.answer("Отменено.")
        return
    import secrets
    import json

    from bot.services.entities import entities_to_json

    data = await state.get_data()
    post_id = data["post_id"]
    token = secrets.token_hex(8)
    text = message.text or message.caption or ""
    entities = message.entities or message.caption_entities or []
    await dba.save_bot_response(
        token, text, entities_to_json(entities), message.from_user.id
    )
    post = await dba.get_post(post_id)
    buttons = post.get("buttons") or []
    buttons.append(
        [{"type": "bot", "text": data["btn_text"], "token": token}]
    )
    await dba.update_post(post_id, buttons_json=json.dumps(buttons, ensure_ascii=False))
    await state.clear()
    post = await dba.get_post(post_id)
    await _send_post_preview(message.bot, message.chat.id, post, post_id)


@router.message(PostStates.waiting_button_counter_goal, F.chat.type == "private")
async def post_btn_counter_goal(message: Message, state: FSMContext):
    if (message.text or "").strip() == "/cancel":
        await state.clear()
        await message.answer("Отменено.")
        return
    import json
    import secrets

    try:
        goal = max(0, int((message.text or "0").strip()))
    except ValueError:
        await message.answer("Введите число.")
        return
    data = await state.get_data()
    post_id = data["post_id"]
    token = f"c{post_id}_{secrets.token_hex(4)}"
    post = await dba.get_post(post_id)
    buttons = post.get("buttons") or []
    buttons.append(
        [
            {
                "type": "counter",
                "text": data["btn_text"],
                "label": data["btn_text"],
                "token": token,
                "goal": goal,
                "count": 0,
            }
        ]
    )
    await dba.update_post(post_id, buttons_json=json.dumps(buttons, ensure_ascii=False))
    await state.clear()
    post = await dba.get_post(post_id)
    await _send_post_preview(message.bot, message.chat.id, post, post_id)


@router.callback_query(F.data.startswith("post:pub:"))
async def post_publish_now(c: CallbackQuery):
    if not is_bot_admin(c.from_user.id):
        return
    post_id = int(c.data.split(":")[2])
    post = await dba.get_post(post_id)
    if not post:
        await c.answer("Пост не найден", show_alert=True)
        return
    try:
        msg_id = await publish_post(c.bot, post)
        await dba.update_post(
            post_id,
            status="published",
            message_id=msg_id,
            published_at=time.time(),
        )
        await c.message.answer(
            f"{e('✅')} Пост опубликован! message_id={msg_id}",
            parse_mode="HTML",
        )
    except Exception as ex:
        await c.message.answer(f"{e('❌')} Ошибка: {ex}", parse_mode="HTML")
    await c.answer()


@router.callback_query(F.data.startswith("post:sched_pick:"))
async def post_sched_pick(c: CallbackQuery):
    post_id = int(c.data.split(":")[2])
    await c.message.edit_text(
        "🕐 Выберите время публикации:",
        reply_markup=schedule_quick_kb(post_id),
    )
    await c.answer()


@router.callback_query(F.data.startswith("post:sq:"))
async def post_sched_quick(c: CallbackQuery):
    _, _, delta, post_id_s = c.data.split(":")
    post_id = int(post_id_s)
    hours = {"1h": 1, "3h": 3, "6h": 6}[delta]
    run_at = datetime.utcnow() + timedelta(hours=hours)
    await _schedule_post(c, post_id, run_at)


@router.callback_query(F.data.startswith("post:sched_custom:"))
async def post_sched_custom(c: CallbackQuery, state: FSMContext):
    post_id = int(c.data.split(":")[2])
    await state.set_state(PostStates.waiting_schedule_time)
    await state.update_data(post_id=post_id)
    await c.message.answer(
        "Введите дату и время:\n<b>ДД.ММ.ГГГГ ЧЧ:ММ</b>\nПример: 25.12.2025 18:00",
        parse_mode="HTML",
    )
    await c.answer()


@router.message(PostStates.waiting_schedule_time, F.chat.type == "private")
async def post_sched_time_msg(message: Message, state: FSMContext):
    m = DATE_RE.match((message.text or "").strip())
    if not m:
        await message.answer("Неверный формат. Пример: 25.12.2025 18:00")
        return
    d, mo, y, h, mi = map(int, m.groups())
    run_at = datetime(y, mo, d, h, mi)
    data = await state.get_data()
    post_id = data["post_id"]
    await state.clear()
    await dba.update_post(post_id, scheduled_at=run_at.timestamp(), status="scheduled")
    schedule_post(post_id, run_at, message.bot)
    await message.answer(
        f"{e('✅')} Пост запланирован на {run_at.strftime('%d.%m.%Y %H:%M')} UTC",
        parse_mode="HTML",
    )


async def _schedule_post(c: CallbackQuery, post_id: int, run_at: datetime) -> None:
    await dba.update_post(post_id, scheduled_at=run_at.timestamp(), status="scheduled")
    schedule_post(post_id, run_at, c.bot)
    await c.message.edit_text(
        f"{e('✅')} Запланировано: {run_at.strftime('%d.%m.%Y %H:%M')} UTC",
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("post:sched:"))
async def post_sched_list(c: CallbackQuery):
    if c.data.startswith("post:sched_pick"):
        return
    channel_id = int(c.data.split(":")[2])
    posts = await dba.list_scheduled_posts(channel_id)
    if not posts:
        text = "Нет запланированных постов."
    else:
        lines = []
        for p in posts[:15]:
            ts = p.get("scheduled_at")
            tstr = (
                datetime.utcfromtimestamp(ts).strftime("%d.%m %H:%M")
                if ts
                else "?"
            )
            preview = (p.get("text") or "")[:40]
            lines.append(f"· {preview}… — {tstr}")
        text = f"{e('📅')} <b>Запланированные</b>\n\n" + "\n".join(lines)
    await c.message.edit_text(text, parse_mode="HTML")
    await c.answer()


@router.callback_query(F.data.startswith("post:cancel:"))
async def post_cancel(c: CallbackQuery):
    post_id = int(c.data.split(":")[2])
    cancel_post_job(post_id)
    await dba.update_post(post_id, status="cancelled")
    await c.message.answer(f"{e('❌')} Пост отменён.", parse_mode="HTML")
    await c.answer()
