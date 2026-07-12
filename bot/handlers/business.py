"""Telegram Business: подключение, /tg, профиль, ночной автоответ, антиспам."""

import html
import io
import json
import re
import time
from collections import defaultdict
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BusinessConnection,
    BusinessMessagesDeleted,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputProfilePhotoStatic,
    Message,
)

from bot import database as db
from bot.utils.inline_btn import ibtn
from bot.config import config
from bot.emoji_registry import e
from bot.services import business_cache as bc
from bot.services.entities import entities_from_json
from bot.services.gram_rate import fmt_gram, get_ton_rub_rate
from bot.services.business_gifts import (
    fetch_gifts_summary,
    format_gift_history,
    record_incoming_gift,
)
from bot.services.premium_text import prepare_message_content
from bot.services.business_buttons import buttons_to_markup, parse_business_buttons
from bot.utils.timezone import msk_now

router = Router()

_biz_msg_count: dict[tuple[int, int], int] = defaultdict(int)
_biz_spam_bucket: dict[tuple[str, int], list[float]] = defaultdict(list)
_biz_spam_warns: dict[tuple[str, int], int] = defaultdict(int)
_biz_spam_buffer: dict[tuple[str, int], list[str]] = defaultdict(list)

class TgStates(StatesGroup):
    waiting_group = State()
    waiting_trigger = State()
    waiting_trigger_media = State()
    waiting_bio = State()
    waiting_name = State()
    waiting_username = State()
    waiting_photo = State()
    night_text = State()
    night_freq = State()
    night_time = State()
    antispam_warn_text = State()
    asp_limit = State()
    asp_window = State()
    asp_warn_cnt = State()
    autoreply_edit = State()

def _default_settings() -> dict:
    return {
        "notify_deleted": True,
        "notify_edited": True,
        "log_group_id": None,
        "topic_deleted": None,
        "topic_edited": None,
        "autoreply_enabled": False,
        "autoreply_triggers": [],
        "night_autoreply": {
            "enabled": False,
            "start": "23:00",
            "end": "07:00",
            "text": "Сейчас я не в сети. Отвечу утром!",
            "frequency": 1,
        },
        "dm_antispam": {
            "enabled": False,
            "limit": 5,
            "window": 10,
            "max_warnings": 2,
            "warn_text": "⚠️ Замечен спам. Пожалуйста, перестаньте отправлять сообщения так часто.",
            "blocked_users": [],
        },
        "muted_users": {},
    }

def _on(v: bool) -> str:
    return "✅" if v else "❌"

def _main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Профиль", "tg:cat:profile", "👤")],
            [ibtn("Ночной режим", "tg:cat:night", "🌙")],
            [ibtn("Автоответ", "tg:cat:autoreply", "✉️")],
            [ibtn("Статистика ЛС", "tg:cat:stats", "📊")],
            [ibtn("NFT подарки", "tg:cat:gifts", "🎁")],
        ]
    )

def _gifts_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Обновить", "tg:gifts:refresh", "🔄")],
            [ibtn("История", "tg:gifts:history", "📜")],
            [ibtn("Назад", "tg:cat:main", "◀️")],
        ]
    )


def _profile_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("Имя", "tg:prof:name", "✏️"),
                ibtn("Описание", "tg:prof:bio", "📝"),
            ],
            [
                ibtn("Аватар", "tg:prof:photo", "🖼"),
                ibtn("Username", "tg:prof:username", "🔗"),
            ],
            [ibtn("Назад", "tg:cat:main", "◀️")],
        ]
    )

def _night_kb(na: dict) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"{_on(na.get('enabled'))} Вкл/Выкл",
                    callback_data="tg:night:toggle",
                )
            ],
            [ibtn("Время", "tg:night:time", "🕒")],
            [ibtn("Текст", "tg:night:text", "💬")],
            [ibtn("Частота", "tg:night:freq", "🔁")],
            [ibtn("Назад", "tg:cat:main", "◀️")],
        ]
    )

def _antispam_kb(asp: dict) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"{_on(asp.get('enabled'))} Вкл/Выкл",
                    callback_data="tg:asp:toggle",
                )
            ],
            [ibtn("Лимиты", "tg:asp:limits", "⚙️")],
            [ibtn("Текст предупреждения", "tg:asp:warn", "💬")],
            [ibtn("Блок-лист", "tg:asp:blocked", "🚫")],
            [ibtn("Назад", "tg:cat:main", "◀️")],
        ]
    )

def _limits_kb(asp: dict) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn(f"Лимит: {asp.get('limit', 5)}", "tg:asp:limit:val", "📊")],
            [ibtn(f"Окно: {asp.get('window', 10)}с", "tg:asp:window", "⏱")],
            [ibtn(f"Предупр: {asp.get('max_warnings', 2)}", "tg:asp:warn_cnt", "⚠️")],
            [ibtn("Назад", "tg:cat:antispam", "◀️")],
        ]
    )


def _autoreply_text(settings: dict) -> str:
    triggers = settings.get("autoreply_triggers", [])
    lines = [
        f"{e('✉️')} <b>Автоответ</b>",
        f"Вкл: {_on(settings.get('autoreply_enabled'))}",
        f"Триггеров: {len(triggers)}\n",
    ]
    if triggers:
        for i, tr in enumerate(triggers[:15], 1):
            word = html.escape(tr.get("word") or "?")
            resp = html.escape((tr.get("response") or "")[:40])
            lines.append(f"{i}. <code>{word}</code> → {resp}")
    else:
        lines.append("<i>Нет триггеров. Нажмите «Добавить».</i>")
    return "\n".join(lines)


def _autoreply_kb(settings: dict) -> InlineKeyboardMarkup:
    triggers = settings.get("autoreply_triggers", [])
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text=f"{_on(settings.get('autoreply_enabled'))} Вкл/Выкл",
                callback_data="tg:ar:toggle",
            )
        ],
        [ibtn("Добавить триггер", "tg:ar:add", "➕")],
    ]
    for i, tr in enumerate(triggers[:10]):
        word = (tr.get("word") or "?")[:20]
        rows.append(
            [
                ibtn(word, f"tg:ar:edit:{i}", "✏️"),
                ibtn("🗑", f"tg:ar:del:{i}", "🗑"),
            ]
        )
    rows.append([ibtn("Назад", "tg:cat:main", "◀️")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

async def _ensure_forum_topics(bot: Bot, settings: dict) -> dict:
    gid = settings.get("log_group_id")
    if not gid:
        return settings
    try:
        if not settings.get("topic_deleted"):
            t = await bot.create_forum_topic(chat_id=gid, name="Удалённые")
            settings["topic_deleted"] = t.message_thread_id
        if not settings.get("topic_edited"):
            t = await bot.create_forum_topic(chat_id=gid, name="Изменённые")
            settings["topic_edited"] = t.message_thread_id
    except Exception:
        pass
    return settings

async def _send_log(
    bot: Bot, owner_id: int, settings: dict, body: str, kind: str
) -> None:
    gid = settings.get("log_group_id")
    if gid:
        settings = await _ensure_forum_topics(bot, settings)
        kwargs = {}
        tid = settings.get("topic_deleted" if kind == "deleted" else "topic_edited")
        if tid:
            kwargs["message_thread_id"] = tid
        try:
            await bot.send_message(gid, body, parse_mode="HTML", **kwargs)
            await db.update_business_settings(owner_id, json.dumps(settings))
            return
        except Exception:
            pass
    try:
        await bot.send_message(owner_id, body, parse_mode="HTML")
    except Exception:
        pass


async def _send_deleted_media(
    bot: Bot,
    owner_id: int,
    settings: dict,
    peer_chat_id: int,
    item: dict,
) -> None:
    gid = settings.get("log_group_id")
    kwargs: dict = {}
    if gid:
        settings = await _ensure_forum_topics(bot, settings)
        tid = settings.get("topic_deleted")
        if tid:
            kwargs["message_thread_id"] = tid
    target = gid or owner_id
    if not target:
        return

    name = html.escape(item.get("from_name") or "?")
    caption = (
        f"{e('🗑')} <b>Удалено</b> в чате <code>{peer_chat_id}</code>\n"
        f"#{item['id']} от {name}"
    )
    txt = (item.get("text") or "").strip()
    if txt:
        caption += f"\n{html.escape(txt[:500])}"

    media_type = item.get("media_type", "text")
    file_id = item.get("file_id")
    try:
        if media_type == "photo" and file_id:
            await bot.send_photo(target, file_id, caption=caption, parse_mode="HTML", **kwargs)
        elif media_type == "video" and file_id:
            await bot.send_video(target, file_id, caption=caption, parse_mode="HTML", **kwargs)
        elif media_type == "animation" and file_id:
            await bot.send_animation(target, file_id, caption=caption, parse_mode="HTML", **kwargs)
        elif media_type == "sticker" and file_id:
            await bot.send_message(target, caption, parse_mode="HTML", **kwargs)
            await bot.send_sticker(target, file_id, **kwargs)
        elif media_type == "document" and file_id:
            await bot.send_document(target, file_id, caption=caption, parse_mode="HTML", **kwargs)
        elif media_type == "voice" and file_id:
            await bot.send_voice(target, file_id, caption=caption, parse_mode="HTML", **kwargs)
        elif media_type == "video_note" and file_id:
            await bot.send_message(target, caption, parse_mode="HTML", **kwargs)
            await bot.send_video_note(target, file_id, **kwargs)
        else:
            await bot.send_message(target, caption, parse_mode="HTML", **kwargs)
        if gid:
            await db.update_business_settings(owner_id, json.dumps(settings))
    except Exception:
        try:
            await bot.send_message(owner_id, caption, parse_mode="HTML")
        except Exception:
            pass

async def _panel(message: Message, user_id: int) -> None:
    row = await db.get_business_account(user_id)
    if not row:
        await message.answer(
            f"{e('ℹ️')} Подключите бота в <b>Telegram Business</b> → "
            "Боты → выдайте права на чтение, ответы и редактирование профиля.\n"
            "После подключения снова откройте /tg",
            parse_mode="HTML",
        )
        return
    await message.answer(
        f"{e('💼')} <b>Telegram Business</b>\n"
        f"Подключение: <code>{row.get('business_connection_id', '—')}</code>",
        reply_markup=_main_kb(),
        parse_mode="HTML",
    )

@router.message(Command("tg"))
async def cmd_tg(message: Message):
    if message.chat.type != "private":
        return
    await _panel(message, message.from_user.id)

@router.business_connection()
async def on_business_connection(conn: BusinessConnection, bot: Bot):
    if not conn.is_enabled:
        await db.remove_business_account(conn.user.id)
        try:
            await bot.send_message(
                conn.user.id,
                f"{e('❌')} Бот отключён от Telegram Business.",
                parse_mode="HTML",
            )
        except Exception:
            pass
        return
    await db.save_business_account(
        conn.user.id, conn.id, json.dumps(_default_settings())
    )
    try:
        await bot.send_message(
            conn.user.id,
            f"{e('✅')} Вы подключены к <b>Telegram Business</b>.\n"
            "Команда /tg — настройки.",
            parse_mode="HTML",
        )
    except Exception:
        pass

def _peer_key(chat_id: int) -> str:
    return str(chat_id)


def _is_peer_muted(settings: dict, peer_id: int) -> bool:
    return _peer_key(peer_id) in settings.get("muted_users", {})


def _word_count(text: str) -> int:
    return len((text or "").split())


async def _track_dm_stats(
    owner_id: int, peer_id: int, *, inbound: bool, text: str = ""
) -> None:
    from bot.utils.timezone import day_key_msk

    await db.business_dm_stats_inc(
        owner_id,
        peer_id,
        day_key_msk(),
        inbound_msgs=1 if inbound else 0,
        inbound_words=_word_count(text) if inbound else 0,
        outbound_words=_word_count(text) if not inbound else 0,
    )


async def _store_deleted_message(
    owner_id: int, settings: dict, peer_id: int, text: str
) -> dict:
    if not text:
        return settings
    muted = settings.setdefault("muted_users", {})
    entry = muted.setdefault(
        _peer_key(peer_id),
        {"muted_at": time.time(), "deleted_messages": []},
    )
    msgs = entry.setdefault("deleted_messages", [])
    msgs.append(text)
    entry["deleted_messages"] = msgs[-500:]
    settings["muted_users"] = muted
    await db.update_business_settings(owner_id, json.dumps(settings))
    return settings


async def _handle_owner_business_message(
    bot: Bot,
    message: Message,
    owner_id: int,
    settings: dict,
    conn_id: str,
) -> bool:
    text = (message.text or message.caption or "").strip()
    peer_id = message.chat.id

    if text == ".молчать":
        try:
            await bot.delete_message(
                message.chat.id,
                message.message_id,
                business_connection_id=conn_id,
            )
        except Exception:
            try:
                await bot.delete_message(message.chat.id, message.message_id)
            except Exception:
                pass
        muted = settings.setdefault("muted_users", {})
        muted[_peer_key(peer_id)] = {
            "muted_at": time.time(),
            "deleted_messages": muted.get(_peer_key(peer_id), {}).get(
                "deleted_messages", []
            ),
        }
        settings["muted_users"] = muted
        await db.update_business_settings(owner_id, json.dumps(settings))
        try:
            await bot.send_message(
                message.chat.id,
                f"{e('🔇')} <b>Режим «молчать»</b>\n"
                f"<i>Сообщения собеседника будут удаляться и сохраняться.</i>\n"
                f"Размутить: <code>.говори</code>",
                parse_mode="HTML",
                business_connection_id=conn_id,
            )
        except Exception:
            pass
        return True

    if text == ".стата":
        stats = await db.business_dm_stats_week(owner_id, peer_id)
        try:
            await bot.send_message(
                message.chat.id,
                f"{e('📊')} <b>Статистика за 7 дней</b> (peer <code>{peer_id}</code>)\n"
                f"Сообщений от пользователя: <b>{stats['inbound_msgs']}</b>\n"
                f"Слов от пользователя: <b>{stats['inbound_words']}</b>\n"
                f"Слов от вас: <b>{stats['outbound_words']}</b>",
                parse_mode="HTML",
                business_connection_id=conn_id,
            )
        except Exception:
            pass
        return True

    if text == ".говори":
        muted = settings.get("muted_users", {})
        entry = muted.pop(_peer_key(peer_id), None)
        settings["muted_users"] = muted
        await db.update_business_settings(owner_id, json.dumps(settings))
        try:
            await bot.delete_message(message.chat.id, message.message_id)
        except Exception:
            pass
        deleted = (entry or {}).get("deleted_messages") or []
        try:
            await bot.send_message(
                message.chat.id,
                f"{e('🔊')} Пользователь размучен",
                business_connection_id=conn_id,
            )
        except Exception:
            pass
        if deleted:
            body = "\n---\n".join(deleted)
            bio = io.BytesIO(body.encode("utf-8"))
            bio.name = f"deleted_{peer_id}.txt"
            try:
                await bot.send_document(
                    message.chat.id,
                    bio,
                    caption=f"{e('📄')} Удалённые сообщения ({len(deleted)})",
                    business_connection_id=conn_id,
                )
            except Exception:
                pass
        return True

    parsed = parse_business_buttons(text)
    if parsed:
        body, buttons = parsed
        kb = buttons_to_markup(buttons)
        edited = False
        try:
            await bot.edit_message_text(
                body,
                chat_id=message.chat.id,
                message_id=message.message_id,
                reply_markup=kb,
                business_connection_id=conn_id,
            )
            edited = True
        except Exception:
            pass
        if not edited:
            try:
                await bot.delete_message(
                    message.chat.id,
                    message.message_id,
                    business_connection_id=conn_id,
                )
            except Exception:
                try:
                    await bot.delete_message(message.chat.id, message.message_id)
                except Exception:
                    pass
            try:
                await bot.send_message(
                    message.chat.id,
                    body,
                    reply_markup=kb,
                    business_connection_id=conn_id,
                )
            except Exception:
                pass
        await _track_dm_stats(owner_id, peer_id, inbound=False, text=body)
        return True

    if text:
        await _track_dm_stats(owner_id, peer_id, inbound=False, text=text)
    return False


async def _handle_muted_peer(
    bot: Bot,
    message: Message,
    owner_id: int,
    settings: dict,
) -> bool:
    peer_id = message.chat.id
    muted = settings.get("muted_users", {})
    is_muted = _peer_key(peer_id) in muted
    if not is_muted:
        return False
    text = message.text or message.caption or ""
    conn_id = message.business_connection_id
    deleted = False
    if conn_id:
        try:
            await bot.delete_message(
                message.chat.id,
                message.message_id,
                business_connection_id=conn_id,
            )
            deleted = True
        except Exception:
            pass
    if not deleted:
        try:
            await bot.delete_message(message.chat.id, message.message_id)
        except Exception:
            pass
    await _store_deleted_message(owner_id, settings, peer_id, text)
    return True


def _is_night_active(na: dict) -> bool:
    if not na.get("enabled"):
        return False
    now = msk_now()
    start, end = na.get("start", "23:00"), na.get("end", "07:00")
    sh, sm = map(int, start.split(":"))
    eh, em = map(int, end.split(":"))
    cur = now.hour * 60 + now.minute
    s, e = sh * 60 + sm, eh * 60 + em
    if s > e:
        return cur >= s or cur < e
    return s <= cur < e


async def _handle_dm_antispam(
    bot: Bot,
    message: Message,
    owner_id: int,
    conn_id: str,
    settings: dict,
) -> bool:
    asp = settings.get("dm_antispam", {})
    if not asp.get("enabled"):
        return False
    uid = message.from_user.id if message.from_user else 0
    peer_id = message.chat.id
    now = time.time()
    key = (conn_id, uid)
    bucket = _biz_spam_bucket[key]
    bucket[:] = [t for t in bucket if now - t < asp.get("window", 10)]
    bucket.append(now)

    spam_text = message.text or message.caption or ""

    if len(bucket) <= asp.get("limit", 5):
        return False

    try:
        await bot.delete_message(message.chat.id, message.message_id)
    except Exception:
        pass

    if spam_text:
        _biz_spam_buffer[key].append(spam_text)

    warns = _biz_spam_warns[key] + 1
    _biz_spam_warns[key] = warns
    max_w = asp.get("max_warnings", 2)

    if warns <= max_w:
        warn_text = asp.get(
            "warn_text",
            f"{e('⚠️')} Замечен спам. Пожалуйста, перестаньте отправлять сообщения так часто.",
        )
        try:
            await bot.send_message(
                message.chat.id,
                warn_text,
                parse_mode="HTML",
                business_connection_id=conn_id,
            )
        except Exception:
            pass
        return True

    muted = settings.setdefault("muted_users", {})
    deleted = list(_biz_spam_buffer.get(key, []))
    prev = muted.get(_peer_key(peer_id), {}).get("deleted_messages", [])
    muted[_peer_key(peer_id)] = {
        "muted_at": now,
        "deleted_messages": (prev + deleted)[-500:],
    }
    settings["muted_users"] = muted
    await db.update_business_settings(owner_id, json.dumps(settings))
    _biz_spam_buffer[key] = []

    name = message.from_user.first_name if message.from_user else str(uid)
    notify = (
        f"{e('🚫')} <b>Антиспам ЛС</b>\n"
        f"Пользователь замучен: {html.escape(name)} (<code>{uid}</code>)\n"
        "Слишком частые сообщения — сообщения будут удаляться."
    )
    try:
        await bot.send_message(owner_id, notify, parse_mode="HTML")
    except Exception:
        pass
    return True


@router.callback_query(F.data.startswith("tg:"))
async def tg_callbacks(c: CallbackQuery, state: FSMContext):
    uid = c.from_user.id
    row = await db.get_business_account(uid)
    if not row:
        await c.answer("Сначала подключите Business.", show_alert=True)
        return
    settings = json.loads(row.get("settings_json") or "{}")
    for k, v in _default_settings().items():
        settings.setdefault(k, v)
    conn_id = row.get("business_connection_id")

    parts = (c.data or "").split(":")
    if parts[1] == "cat":
        cat = parts[2]
        if cat == "main":
            await c.message.edit_reply_markup(reply_markup=_main_kb())
            await c.answer()
        elif cat == "profile":
            await c.message.edit_text(
                f"{e('👤')} <b>Профиль Business</b>\n\n"
                "• Имя и фамилия\n"
                "• Описание (bio)\n"
                "• Аватар\n"
                "• Username",
                reply_markup=_profile_kb(),
                parse_mode="HTML",
            )
            await c.answer()
        elif cat == "night":
            na = settings.get("night_autoreply", {})
            await c.message.edit_text(
                f"{e('🌙')} <b>Ночной режим</b>\n"
                f"Вкл: {_on(na.get('enabled'))}\n"
                f"Время: {na.get('start', '23:00')}–{na.get('end', '07:00')}\n"
                f"Частота: {na.get('frequency', 1)} сообщ.\n"
                f"Текст: {html.escape((na.get('text') or '—')[:80])}",
                reply_markup=_night_kb(na),
                parse_mode="HTML",
            )
        elif cat == "antispam":
            asp = settings.get("dm_antispam", {})
            await c.message.edit_text(
                f"{e('🚫')} <b>Антиспам ЛС</b>\n"
                f"Вкл: {_on(asp.get('enabled'))}\n"
                f"Лимит: {asp.get('limit', 5)} сообщ. за {asp.get('window', 10)} сек.\n"
                f"Предупр: {asp.get('max_warnings', 2)}",
                reply_markup=_antispam_kb(asp),
                parse_mode="HTML",
            )
        elif cat == "autoreply":
            await c.message.edit_text(
                _autoreply_text(settings),
                reply_markup=_autoreply_kb(settings),
                parse_mode="HTML",
            )
        elif cat == "stats":
            await c.message.edit_text(
                f"{e('📊')} <b>Статистика ЛС</b>\n\n"
                "Отправьте ID пользователя (peer_id) сообщением после нажатия кнопки ниже, "
                "или откройте ЛС с клиентом и используйте команду <code>.стата</code>.\n\n"
                "<i>Статистика считается за последние 7 дней.</i>",
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [ibtn("Назад", "tg:cat:main", "◀️")]
                    ]
                ),
                parse_mode="HTML",
            )
        elif cat == "gifts":
            summary, items = await fetch_gifts_summary(c.bot, conn_id)
            prices = {str(it["gift_id"]): float(it["gram"]) for it in items if it.get("gram")}
            if prices:
                await db.business_gift_update_prices(uid, prices)
            await c.message.edit_text(
                summary
                + "\n\n<i>Нужно право can_view_gifts_and_stars при подключении Business.</i>",
                reply_markup=_gifts_kb(),
                parse_mode="HTML",
            )
        await c.answer()
    elif parts[1] == "gifts":
        if parts[2] == "refresh":
            summary, items = await fetch_gifts_summary(c.bot, conn_id)
            prices = {str(it["gift_id"]): float(it["gram"]) for it in items if it.get("gram")}
            if prices:
                await db.business_gift_update_prices(uid, prices)
            await c.message.edit_text(
                summary
                + "\n\n<i>Нужно право can_view_gifts_and_stars при подключении Business.</i>",
                reply_markup=_gifts_kb(),
                parse_mode="HTML",
            )
        elif parts[2] == "history":
            hist = await format_gift_history(uid)
            await c.message.edit_text(
                hist,
                reply_markup=_gifts_kb(),
                parse_mode="HTML",
            )
        await c.answer()
    elif parts[1] == "night":
        na = settings.setdefault("night_autoreply", {})
        if parts[2] == "toggle":
            na["enabled"] = not na.get("enabled")
            await db.update_business_settings(uid, json.dumps(settings))
            await c.message.edit_reply_markup(reply_markup=_night_kb(na))
        elif parts[2] == "text":
            await state.set_state(TgStates.night_text)
            await c.message.answer(
                f"{e('💬')} Отправьте текст ночного автоответа (текущий: {html.escape((na.get('text') or '—')[:60])}):",
            )
        elif parts[2] == "freq":
            await state.set_state(TgStates.night_freq)
            await c.message.answer(
                f"Текущая частота: {na.get('frequency', 1)}. "
                "Отправьте число (каждые N сообщений):",
            )
        elif parts[2] == "time":
            await state.set_state(TgStates.night_time)
            await c.message.answer(
                f"Текущее время: {na.get('start', '23:00')}–{na.get('end', '07:00')}. "
                "Отправьте в формате <code>23:00-07:00</code>:",
                parse_mode="HTML",
            )
        await c.answer()
    elif parts[1] == "asp":
        asp = settings.setdefault("dm_antispam", {})
        if parts[2] == "toggle":
            asp["enabled"] = not asp.get("enabled")
            await db.update_business_settings(uid, json.dumps(settings))
            await c.message.edit_reply_markup(reply_markup=_antispam_kb(asp))
        elif parts[2] == "limits":
            await c.message.edit_text(
                f"{e('⚙️')} <b>Лимиты антиспама</b>",
                reply_markup=_limits_kb(asp),
                parse_mode="HTML",
            )
        elif parts[2] == "warn":
            await state.set_state(TgStates.antispam_warn_text)
            await c.message.answer(
                f"Текущий текст предупреждения:\n{asp.get('warn_text', '—')}\n\nОтправьте новый:",
            )
        elif parts[2] == "limit" and len(parts) >= 4 and parts[3] == "val":
            await state.set_state(TgStates.asp_limit)
            await c.message.answer(
                f"Текущий лимит: {asp.get('limit', 5)} сообщений. Отправьте новое число (1–50):",
            )
        elif parts[2] == "window":
            await state.set_state(TgStates.asp_window)
            await c.message.answer(
                f"Текущее окно: {asp.get('window', 10)} сек. Отправьте новое число (5–300):",
            )
        elif parts[2] == "warn_cnt":
            await state.set_state(TgStates.asp_warn_cnt)
            await c.message.answer(
                f"Текущее число предупреждений: {asp.get('max_warnings', 2)}. "
                "Отправьте новое число (1–10):",
            )
        elif parts[2] == "blocked":
            blocked = asp.get("blocked_users", [])
            lines = "\n".join(f"• <code>{x}</code>" for x in blocked) or "Пусто"
            kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("Назад", "tg:cat:antispam", "◀️")]
                ]
            )
            await c.message.edit_text(
                f"{e('🚫')} <b>Заблокированные в ЛС</b>\n{lines}",
                reply_markup=kb,
                parse_mode="HTML",
            )
        await c.answer()
    elif parts[1] == "ar":
        if parts[2] == "toggle":
            settings["autoreply_enabled"] = not settings.get("autoreply_enabled")
            await db.update_business_settings(uid, json.dumps(settings))
            await c.message.edit_text(
                _autoreply_text(settings),
                reply_markup=_autoreply_kb(settings),
                parse_mode="HTML",
            )
        elif parts[2] == "add":
            await state.set_state(TgStates.waiting_trigger)
            await c.message.answer(
                "Формат:\n<code>слово|ответ</code>",
                parse_mode="HTML",
            )
        elif parts[2] == "del" and len(parts) >= 4:
            try:
                idx = int(parts[3])
                triggers = settings.get("autoreply_triggers", [])
                if 0 <= idx < len(triggers):
                    triggers.pop(idx)
                    settings["autoreply_triggers"] = triggers
                    if not triggers:
                        settings["autoreply_enabled"] = False
                    await db.update_business_settings(uid, json.dumps(settings))
            except ValueError:
                pass
            await c.message.edit_text(
                _autoreply_text(settings),
                reply_markup=_autoreply_kb(settings),
                parse_mode="HTML",
            )
        elif parts[2] == "edit" and len(parts) >= 4:
            try:
                idx = int(parts[3])
                triggers = settings.get("autoreply_triggers", [])
                if 0 <= idx < len(triggers):
                    await state.set_state(TgStates.autoreply_edit)
                    await state.update_data(autoreply_idx=idx)
                    word = triggers[idx].get("word", "?")
                    resp = (triggers[idx].get("response") or "")[:80]
                    await c.message.answer(
                        f"Триггер <code>{html.escape(word)}</code>\n"
                        f"Текущий ответ: {html.escape(resp)}\n\n"
                        "Отправьте новый текст ответа:",
                        parse_mode="HTML",
                    )
            except ValueError:
                pass
        await c.answer()
    elif parts[1] == "set" and parts[2] == "group":
        await state.set_state(TgStates.waiting_group)
        await c.message.answer(
            "Отправьте ID супергруппы с темами (бот — админ):\n"
            "<code>-1001234567890</code>",
            parse_mode="HTML",
        )
        await c.answer()
    elif parts[1] == "add" and parts[2] == "trigger":
        await state.set_state(TgStates.waiting_trigger)
        await c.message.answer(
            "Формат:\n<code>слово|ответ</code>",
            parse_mode="HTML",
        )
        await c.answer()
    elif parts[1] == "prof":
        prof = parts[2]
        if prof == "name":
            await state.set_state(TgStates.waiting_name)
            await c.message.answer("Имя и фамилия через пробел:\n<code>Иван Петров</code>")
        elif prof == "bio":
            await state.set_state(TgStates.waiting_bio)
            await c.message.answer("Новое описание (до 140 символов):")
        elif prof == "username":
            await state.set_state(TgStates.waiting_username)
            await c.message.answer("Новый @username (без @) или 0 чтобы убрать:")
        elif prof == "photo":
            await state.set_state(TgStates.waiting_photo)
            await c.message.answer("Отправьте фото для аватара Business-аккаунта.")
        await c.answer()
    elif parts[1] == "spam" and parts[2] == "list":
        blocked = settings.get("dm_antispam", {}).get("blocked_users", [])
        lines = "\n".join(f"• <code>{x}</code>" for x in blocked) or "Пусто"
        await c.message.answer(
            f"{e('🚫')} <b>Заблокированные в ЛС</b>\n{lines}",
            parse_mode="HTML",
        )
        await c.answer()
    elif parts[1] == "unblock" and len(parts) >= 3:
        bid = int(parts[2])
        asp = settings.setdefault("dm_antispam", {})
        blocked = [x for x in asp.get("blocked_users", []) if x != bid]
        asp["blocked_users"] = blocked
        settings["dm_antispam"] = asp
        await db.update_business_settings(uid, json.dumps(settings))
        await c.answer("Разблокирован.", show_alert=True)

@router.message(TgStates.waiting_group)
async def tg_group_input(message: Message, state: FSMContext):
    uid = message.from_user.id
    row = await db.get_business_account(uid)
    if not row:
        await state.clear()
        return
    settings = json.loads(row.get("settings_json") or "{}")
    try:
        settings["log_group_id"] = int(message.text.strip())
        settings["topic_deleted"] = None
        settings["topic_edited"] = None
        settings = await _ensure_forum_topics(message.bot, settings)
        await db.update_business_settings(uid, json.dumps(settings))
        await message.reply(f"{e('✅')} Группа сохранена.", parse_mode="HTML")
    except ValueError:
        await message.reply("Нужен числовой ID.")
    await state.clear()

@router.message(TgStates.waiting_name)
async def tg_name_input(message: Message, state: FSMContext):
    uid = message.from_user.id
    row = await db.get_business_account(uid)
    if not row:
        await state.clear()
        return
    parts = message.text.strip().split(maxsplit=1)
    first = parts[0]
    last = parts[1] if len(parts) > 1 else None
    try:
        ok = await message.bot.set_business_account_name(
            row["business_connection_id"], first, last
        )
        await message.reply(
            f"{e('✅' if ok else '❌')} Имя {'обновлено' if ok else 'не изменено'}.",
            parse_mode="HTML",
        )
    except Exception as ex:
        await message.reply(f"Ошибка: <code>{ex}</code>", parse_mode="HTML")
    await state.clear()

@router.message(TgStates.waiting_bio)
async def tg_bio_input(message: Message, state: FSMContext):
    uid = message.from_user.id
    row = await db.get_business_account(uid)
    if not row:
        await state.clear()
        return
    bio = message.text.strip()[:140]
    try:
        ok = await message.bot.set_business_account_bio(
            row["business_connection_id"], bio
        )
        await message.reply(
            f"{e('✅' if ok else '❌')} Описание {'обновлено' if ok else 'не изменено'}.",
            parse_mode="HTML",
        )
    except Exception as ex:
        await message.reply(f"Ошибка: <code>{ex}</code>", parse_mode="HTML")
    await state.clear()

@router.message(TgStates.waiting_username)
async def tg_username_input(message: Message, state: FSMContext):
    uid = message.from_user.id
    row = await db.get_business_account(uid)
    if not row:
        await state.clear()
        return
    raw = message.text.strip().lstrip("@")
    username = None if raw in ("0", "-", "") else raw
    try:
        ok = await message.bot.set_business_account_username(
            row["business_connection_id"], username
        )
        await message.reply(
            f"{e('✅' if ok else '❌')} Username {'обновлён' if ok else 'не изменён'}.",
            parse_mode="HTML",
        )
    except Exception as ex:
        await message.reply(f"Ошибка: <code>{ex}</code>", parse_mode="HTML")
    await state.clear()

@router.message(TgStates.waiting_photo, F.photo)
async def tg_photo_input(message: Message, state: FSMContext):
    uid = message.from_user.id
    row = await db.get_business_account(uid)
    if not row:
        await state.clear()
        return
    file_id = message.photo[-1].file_id
    try:
        ok = await message.bot.set_business_account_profile_photo(
            row["business_connection_id"],
            InputProfilePhotoStatic(photo=file_id),
        )
        await message.reply(
            f"{e('✅' if ok else '❌')} Аватар {'обновлён' if ok else 'не изменён'}.",
            parse_mode="HTML",
        )
    except Exception as ex:
        await message.reply(f"Ошибка: <code>{ex}</code>", parse_mode="HTML")
    await state.clear()

@router.message(TgStates.night_text)
async def tg_night_input(message: Message, state: FSMContext):
    uid = message.from_user.id
    row = await db.get_business_account(uid)
    if not row:
        await state.clear()
        return
    settings = json.loads(row.get("settings_json") or "{}")
    na = settings.setdefault("night_autoreply", _default_settings()["night_autoreply"])
    na["text"] = message.text.strip()
    na["enabled"] = True
    settings["night_autoreply"] = na
    await db.update_business_settings(uid, json.dumps(settings))
    await message.reply(f"{e('✅')} Текст ночного автоответа сохранён.", parse_mode="HTML")
    await state.clear()


@router.message(TgStates.night_freq)
async def tg_night_freq_input(message: Message, state: FSMContext):
    uid = message.from_user.id
    row = await db.get_business_account(uid)
    if not row:
        await state.clear()
        return
    try:
        freq = max(1, int(message.text.strip()))
    except ValueError:
        await message.reply("Отправьте число, например: 3")
        return
    settings = json.loads(row.get("settings_json") or "{}")
    na = settings.setdefault("night_autoreply", _default_settings()["night_autoreply"])
    na["frequency"] = freq
    settings["night_autoreply"] = na
    await db.update_business_settings(uid, json.dumps(settings))
    await message.reply(f"{e('✅')} Частота ночного автоответа: каждые {freq} сообщ.", parse_mode="HTML")
    await state.clear()


@router.message(TgStates.night_time)
async def tg_night_time_input(message: Message, state: FSMContext):
    uid = message.from_user.id
    row = await db.get_business_account(uid)
    if not row:
        await state.clear()
        return
    raw = message.text.strip()
    if "-" not in raw:
        await message.reply("Формат: 23:00-07:00")
        return
    a, b = raw.split("-", 1)
    settings = json.loads(row.get("settings_json") or "{}")
    na = settings.setdefault("night_autoreply", _default_settings()["night_autoreply"])
    na["start"], na["end"] = a.strip(), b.strip()
    settings["night_autoreply"] = na
    await db.update_business_settings(uid, json.dumps(settings))
    await message.reply(
        f"{e('✅')} Время ночного режима: {na['start']}–{na['end']}",
        parse_mode="HTML",
    )
    await state.clear()

@router.message(TgStates.antispam_warn_text)
async def tg_antispam_warn_input(message: Message, state: FSMContext):
    uid = message.from_user.id
    row = await db.get_business_account(uid)
    if not row:
        await state.clear()
        return
    settings = json.loads(row.get("settings_json") or "{}")
    asp = settings.setdefault("dm_antispam", {})
    asp["warn_text"] = message.text.strip()[:500]
    settings["dm_antispam"] = asp
    await db.update_business_settings(uid, json.dumps(settings))
    await message.reply(f"{e('✅')} Текст предупреждения сохранён.", parse_mode="HTML")
    await state.clear()


@router.message(TgStates.asp_limit)
async def tg_asp_limit_input(message: Message, state: FSMContext):
    uid = message.from_user.id
    row = await db.get_business_account(uid)
    if not row:
        await state.clear()
        return
    try:
        val = max(1, min(50, int(message.text.strip())))
    except ValueError:
        await message.reply("Отправьте число от 1 до 50")
        return
    settings = json.loads(row.get("settings_json") or "{}")
    asp = settings.setdefault("dm_antispam", {})
    asp["limit"] = val
    settings["dm_antispam"] = asp
    await db.update_business_settings(uid, json.dumps(settings))
    await message.reply(f"{e('✅')} Лимит: {val} сообщений", parse_mode="HTML")
    await state.clear()


@router.message(TgStates.asp_window)
async def tg_asp_window_input(message: Message, state: FSMContext):
    uid = message.from_user.id
    row = await db.get_business_account(uid)
    if not row:
        await state.clear()
        return
    try:
        val = max(5, min(300, int(message.text.strip())))
    except ValueError:
        await message.reply("Отправьте число от 5 до 300")
        return
    settings = json.loads(row.get("settings_json") or "{}")
    asp = settings.setdefault("dm_antispam", {})
    asp["window"] = val
    settings["dm_antispam"] = asp
    await db.update_business_settings(uid, json.dumps(settings))
    await message.reply(f"{e('✅')} Окно: {val} сек.", parse_mode="HTML")
    await state.clear()


@router.message(TgStates.asp_warn_cnt)
async def tg_asp_warn_cnt_input(message: Message, state: FSMContext):
    uid = message.from_user.id
    row = await db.get_business_account(uid)
    if not row:
        await state.clear()
        return
    try:
        val = max(1, min(10, int(message.text.strip())))
    except ValueError:
        await message.reply("Отправьте число от 1 до 10")
        return
    settings = json.loads(row.get("settings_json") or "{}")
    asp = settings.setdefault("dm_antispam", {})
    asp["max_warnings"] = val
    settings["dm_antispam"] = asp
    await db.update_business_settings(uid, json.dumps(settings))
    await message.reply(f"{e('✅')} Предупреждений до блока: {val}", parse_mode="HTML")
    await state.clear()


@router.message(TgStates.autoreply_edit)
async def tg_autoreply_edit_input(message: Message, state: FSMContext):
    uid = message.from_user.id
    row = await db.get_business_account(uid)
    if not row:
        await state.clear()
        return
    data = await state.get_data()
    idx = data.get("autoreply_idx")
    if idx is None:
        await state.clear()
        return
    settings = json.loads(row.get("settings_json") or "{}")
    triggers = settings.get("autoreply_triggers", [])
    if not (0 <= idx < len(triggers)):
        await state.clear()
        await message.reply("Триггер не найден.")
        return
    triggers[idx]["response"] = message.text.strip()
    settings["autoreply_triggers"] = triggers
    await db.update_business_settings(uid, json.dumps(settings))
    await message.reply(f"{e('✅')} Ответ триггера обновлён.", parse_mode="HTML")
    await state.clear()


@router.message(TgStates.waiting_trigger)
async def tg_trigger_input(message: Message, state: FSMContext):
    uid = message.from_user.id
    row = await db.get_business_account(uid)
    if not row:
        await state.clear()
        return
    settings = json.loads(row.get("settings_json") or "{}")
    raw = message.text.strip()
    if "|" not in raw:
        await message.reply("Формат: слово|ответ")
        return
    word, resp = raw.split("|", 1)
    triggers = settings.get("autoreply_triggers", [])
    triggers.append(
        {
            "word": word.strip().lower(),
            "type": "text",
            "response": resp.strip(),
            "parse_mode": "HTML",
            "mode": "contains",
        }
    )
    settings["autoreply_triggers"] = triggers[-50:]
    settings["autoreply_enabled"] = True
    await db.update_business_settings(uid, json.dumps(settings))
    await message.reply(f"{e('✅')} Автоответ добавлен.", parse_mode="HTML")
    await state.clear()

def _match_trigger(text: str, tr: dict) -> bool:
    w = (tr.get("word") or "").strip().lower()
    if not w:
        return False
    tl = (text or "").strip().lower()
    mode = tr.get("mode", "contains")
    if mode == "exact":
        return tl == w
    if mode == "startswith":
        return tl.startswith(w)
    return w in tl

async def _send_autoreply(bot: Bot, message: Message, tr: dict, conn_id: str) -> None:
    rtype = tr.get("type", "text")
    chat_id = message.chat.id
    response = tr.get("response") or tr.get("caption") or ""
    text, entities_data = prepare_message_content(response, tr.get("entities"))
    entities = entities_from_json(entities_data) if entities_data else None
    if rtype == "photo" and tr.get("file_id"):
        await bot.send_photo(
            chat_id,
            tr["file_id"],
            caption=text or None,
            caption_entities=entities,
            parse_mode=None,
            business_connection_id=conn_id,
        )
    else:
        await bot.send_message(
            chat_id,
            text,
            entities=entities,
            parse_mode=None,
            business_connection_id=conn_id,
        )

@router.business_message()
async def on_business_message(message: Message, bot: Bot):
    if not message.business_connection_id:
        return
    bc.remember(message.business_connection_id, message.chat.id, message)

    row = await db.get_business_by_connection(message.business_connection_id)
    if not row:
        return
    owner_id = row["user_id"]
    settings = json.loads(row.get("settings_json") or "{}")
    for k, v in _default_settings().items():
        settings.setdefault(k, v)
    conn_id = message.business_connection_id

    if message.from_user and message.from_user.id == owner_id:
        if await _handle_owner_business_message(
            bot, message, owner_id, settings, conn_id
        ):
            return
        return

    text = message.text or message.caption or ""
    await _track_dm_stats(owner_id, message.chat.id, inbound=True, text=text)

    if message.unique_gift:
        try:
            await record_incoming_gift(message, owner_id)
            from bot.services.business_gifts import price_from_message
            from bot.utils.market_api import lookup_nft_gift

            gram, _stars, gid, gname = price_from_message(message)
            gift = message.unique_gift.gift
            slug = gift.name or gift.base_name or ""
            api_info = await lookup_nft_gift(slug) if slug else None
            if api_info and api_info.get("price_gram"):
                gram = api_info["price_gram"]
            collection = (api_info or {}).get("collection") or gift.base_name or ""
            display_name = (api_info or {}).get("name") or gname or slug or gid or "NFT"
            address = (api_info or {}).get("address") or slug
            ton_rub = await get_ton_rub_rate()
            usd_approx = gram * ton_rub / 90 if gram and ton_rub else 0
            sender = message.from_user
            sender_name = html.escape(sender.first_name or "User") if sender else "?"
            notify = (
                f"{e('🎁')} <b>NFT Подарок</b>\n"
                f"<b>Имя:</b> {html.escape(display_name)}\n"
            )
            if collection:
                notify += f"<b>Коллекция:</b> {html.escape(str(collection))}\n"
            notify += (
                f"<b>Цена:</b> {fmt_gram(gram)} GRAM"
                f"{f' (${usd_approx:.2f})' if usd_approx else ''}\n"
                f"<b>От кого:</b> {sender_name}\n"
            )
            if address:
                notify += (
                    f"<b>Ссылка:</b> "
                    f"<a href=\"https://market.app/gift/{html.escape(address)}\">"
                    f"market.app</a>\n"
                )
            notify += f"Чат: <code>{message.chat.id}</code>"
            await bot.send_message(owner_id, notify, parse_mode="HTML")
        except Exception:
            pass

    if await _handle_muted_peer(bot, message, owner_id, settings):
        return

    na = settings.get("night_autoreply", {})
    if na.get("enabled") and _is_night_active(na) and na.get("text"):
        freq = max(1, int(na.get("frequency", 1)))
        ck = (owner_id, message.chat.id)
        _biz_msg_count[ck] += 1
        if _biz_msg_count[ck] % freq == 0:
            try:
                await bot.send_message(
                    message.chat.id,
                    na["text"],
                    parse_mode="HTML",
                    business_connection_id=message.business_connection_id,
                )
            except Exception:
                pass
            return

    if not settings.get("autoreply_enabled"):
        return
    for tr in settings.get("autoreply_triggers", []):
        if _match_trigger(text, tr):
            try:
                await _send_autoreply(
                    bot, message, tr, message.business_connection_id
                )
            except Exception:
                pass
            break

@router.edited_business_message()
async def on_edited_business(message: Message, bot: Bot):
    if not message.business_connection_id:
        return
    row = await db.get_business_by_connection(message.business_connection_id)
    if not row:
        return
    settings = json.loads(row.get("settings_json") or "{}")
    if not settings.get("notify_edited"):
        return

    owner_id = row["user_id"]
    old_items = bc.pop_many(
        message.business_connection_id,
        message.chat.id,
        [message.message_id],
    )
    old_text = old_items[0]["text"] if old_items else "—"
    bc.remember(message.business_connection_id, message.chat.id, message)

    new_text = html.escape((message.text or message.caption or "")[:800])
    old_esc = html.escape(old_text[:800])
    who = message.from_user.first_name if message.from_user else "?"
    body = (
        f"{e('✏️')} <b>Изменено сообщение</b>\n"
        f"От: {html.escape(who)} (<code>{message.chat.id}</code>)\n\n"
        f"<b>Было:</b>\n{old_esc or '—'}\n\n"
        f"<b>Стало:</b>\n{new_text or '—'}"
    )
    await _send_log(bot, owner_id, settings, body, "edited")

@router.deleted_business_messages()
async def on_deleted_business(event: BusinessMessagesDeleted, bot: Bot):
    row = await db.get_business_by_connection(event.business_connection_id)
    if not row:
        return
    settings = json.loads(row.get("settings_json") or "{}")
    if not settings.get("notify_deleted"):
        return

    owner_id = row["user_id"]
    items = bc.pop_many(
        event.business_connection_id, event.chat.id, event.message_ids
    )
    if items:
        for it in items:
            if it.get("media_type") and it.get("media_type") != "text":
                await _send_deleted_media(
                    bot, owner_id, settings, event.chat.id, it
                )
            else:
                txt = html.escape(it.get("text") or "—")[:500]
                name = html.escape(it.get("from_name") or "?")
                body = (
                    f"{e('🗑')} <b>Удалено</b> в чате <code>{event.chat.id}</code>\n\n"
                    f"#{it['id']} от {name}:\n{txt}"
                )
                await _send_log(bot, owner_id, settings, body, "deleted")
    else:
        body = (
            f"{e('🗑')} <b>Удалено</b> в чате <code>{event.chat.id}</code>\n\n"
            f"ID: {', '.join(str(i) for i in event.message_ids)} "
            f"(сообщение не было в кэше)"
        )
        await _send_log(bot, owner_id, settings, body, "deleted")