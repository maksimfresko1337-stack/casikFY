import re
import time
from collections import defaultdict

from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.types import ChatPermissions, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot import database as db
from bot.emoji_registry import e
from bot.services.ai_moderation import check_with_ai
from bot.services.panel_links import bot_username, panel_start_link
from bot.utils.helpers import escape_html


MATS = {
    "бля", "блядь", "сука", "хуй", "пизда", "ебать", "ебаный", "нахуй",
    "охуеть", "пиздец", "ёбаный", "мудак", "гандон", "чмо", "еблан",
    "долбоеб", "уебок", "уёбок", "ебало", "пиздабол", "хуеплет", "хуйло",
    "блять", "ебан", "пидор", "пидорас", "шлюха", "залупа",
}

LEET_MAP = str.maketrans({
    "4": "а", "@": "а", "0": "о", "3": "е", "$": "с", "6": "б", "7": "т",
    "1": "i", "!": "i",
})

LATIN_TO_CYR = str.maketrans({
    "a": "а", "b": "в", "c": "с", "e": "е", "h": "н", "k": "к", "m": "м",
    "o": "о", "p": "р", "t": "т", "x": "х", "y": "у", "i": "и",
})

LINK_RE = re.compile(
    r"(?:"
    r"https?://\S+|"
    r"(?:t\.me|telegram\.me|telegram\.dog)/\S+|"
    r"(?:discord\.gg|discord\.com/invite)/\S+|"
    r"@[a-zA-Z0-9_]{4,}|"
    r"\[\s*dot\s*\]|"
    r"xn--[a-z0-9-]+|"
    r"\b\d{1,3}(?:\.\d{1,3}){3}\b"
    r")",
    re.I,
)

SPAM_LIMIT = 8
SPAM_WINDOW = 5
SPAM_MUTE_MINUTES_DEFAULT = 30

_links_warn_cache: dict[tuple[int, int], float] = {}
_spam_buckets: dict[tuple[int, int], list[tuple[float, int]]] = defaultdict(list)
_night_notified: dict[int, float] = {}


def _normalize_mat(text: str) -> str:
    t = text.lower()
    t = t.translate(LEET_MAP)
    t = t.translate(LATIN_TO_CYR)
    t = re.sub(r"[^а-яa-z0-9ё]", "", t, flags=re.I)
    return t


def _detect_mats(text: str) -> bool:
    normed = _normalize_mat(text)
    if any(m in normed for m in MATS):
        return True
    compact = re.sub(r"(.)\1{2,}", r"\1\1", normed)
    return any(m in compact for m in MATS)


def _detect_links(text: str) -> bool:
    normalized = text.replace("[dot]", ".").replace("(dot)", ".")
    return bool(LINK_RE.search(normalized))


async def _notify_user_dm(bot: Bot, user_id: int, text: str) -> bool:
    try:
        await bot.send_message(
            user_id,
            f"Ваше сообщение было удалено.\nПричина: {text}",
            parse_mode="HTML",
        )
        return True
    except Exception:
        return False


async def _notify_chat(bot: Bot, chat_id: int, user_id: int, text: str, log_id: int) -> None:
    uname = await bot_username(bot)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Узнать причину удаления",
                    url=panel_start_link(uname, "automod", chat_id) + f"_{log_id}",
                )
            ]
        ]
    )
    try:
        await bot.send_message(
            chat_id,
            f"{e('⚠️')} Сообщение пользователя удалено за нарушение правил чата.\n"
            f"Чтобы увидеть текст и причину, нажмите кнопку ниже:",
            reply_markup=kb,
            parse_mode="HTML",
        )
    except Exception:
        pass


async def _send_night_if_needed(bot: Bot, chat_id: int, automod: dict, bot_u: str) -> None:
    if not automod.get("notify"):
        return
    last = _night_notified.get(chat_id)
    if last and time.time() - last < 3600:
        return
    _night_notified[chat_id] = time.time()
    text = (
        "Ночью ночь а модерировать чат надо🤷 Включена Автоматическая модерация чата ✅  "
        "Я (Fresko helper) буду удалять все сообщения с матами, ссылками и другое до 7 утра! \n\n"
        "Все удалённые сообщения будут сохранятся и отправляются вам в лс бота."
    )
    try:
        await bot.send_message(chat_id, text, parse_mode="HTML")
    except Exception:
        pass


async def _delete_spam_batch(bot: Bot, chat_id: int, entries: list[tuple[float, int]]) -> None:
    for _, mid in entries:
        try:
            await bot.delete_message(chat_id, mid)
        except Exception:
            pass


async def process_auto_moderation(bot: Bot, message: Message) -> bool:
    if message.from_user and message.from_user.is_bot:
        return False
    if message.chat.type not in ("group", "supergroup"):
        return False

    chat_id = message.chat.id
    uid = message.from_user.id if message.from_user else 0
    text = (message.text or message.caption or "").strip()
    if not text:
        return False

    from bot.services.mod_levels import get_mod_level
    if await get_mod_level(chat_id, uid) >= 1:
        return False

    from aiogram.enums import ChatMemberStatus

    try:
        cm = await bot.get_chat_member(chat_id, uid)
        if cm.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR):
            return False
    except Exception:
        pass

    settings = await db.get_settings(chat_id)
    automod = settings.get("automod", {})
    if not automod.get("enabled"):
        return False

    mode = automod.get("mode", "always")
    if mode == "night":
        from bot.utils.timezone import msk_now

        hour = msk_now().hour
        if not (hour >= 23 or hour < 7):
            return False

    bot_u = await bot_username(bot)
    await _send_night_if_needed(bot, chat_id, automod, bot_u)

    reason = None
    spam_batch: list[tuple[float, int]] | None = None

    ai_hit = None
    if automod.get("ai_enabled", True):
        ai_hit = await check_with_ai(text)
    if ai_hit is True and reason != "Матерные выражения":
        reason = "Нарушение правил (ИИ)"

    if reason is None:
        limit = automod.get("spam_limit", SPAM_LIMIT)
        window = automod.get("spam_window", SPAM_WINDOW)
        key = (chat_id, uid)
        now_ts = time.time()
        bucket = _spam_buckets[key]
        bucket[:] = [(t, m) for t, m in bucket if now_ts - t < window]
        bucket.append((now_ts, message.message_id))
        if len(bucket) >= limit:
            reason = "Спам (частота)"
            spam_batch = list(bucket)
            bucket.clear()
            mute_min = automod.get("spam_mute_minutes", SPAM_MUTE_MINUTES_DEFAULT)
            try:
                await bot.restrict_chat_member(
                    chat_id,
                    uid,
                    until_date=int(now_ts) + mute_min * 60,
                    permissions=ChatPermissions(can_send_messages=False),
                )
            except Exception:
                pass

    if reason is None:
        return False

    if spam_batch:
        await _delete_spam_batch(bot, chat_id, spam_batch)
    else:
        try:
            await message.delete()
        except Exception:
            return False

    log_id = await db.log_auto_mod(chat_id, uid, text[:2000], reason)

    notified = await _notify_user_dm(
        bot,
        uid,
        f"{escape_html(reason)}.\nСообщение: {escape_html(text[:200])}",
    )
    if not notified:
        await _notify_chat(bot, chat_id, uid, escape_html(reason), log_id)

    return True
