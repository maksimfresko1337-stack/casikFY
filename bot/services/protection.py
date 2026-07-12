"""Antispam, anti-raid, banned words."""

import re
import time
from collections import defaultdict

from aiogram import Bot
from aiogram.types import ChatPermissions, Message, User

from bot import database as db
from bot.emoji_registry import e
from bot.utils.helpers import escape_html

_msg_buckets: dict[tuple[int, int], list[float]] = defaultdict(list)
_dup_cache: dict[tuple[int, int], str] = {}

LEET_MAP = str.maketrans(
    {
        "0": "о",
        "1": "и",
        "3": "е",
        "4": "а",
        "@": "а",
        "$": "с",
        "6": "б",
        "7": "т",
    }
)


def _normalize(text: str, anti_leet: bool) -> str:
    t = text.lower().replace(" ", "")
    if anti_leet:
        t = t.translate(LEET_MAP)
    return t


def _estimate_account_age_days(user_id: int) -> int:
    """Грубая оценка возраста аккаунта по user_id."""
    if user_id < 50_000_000:
        return 4000
    if user_id < 200_000_000:
        return 3500
    if user_id < 500_000_000:
        return 3000
    if user_id < 1_000_000_000:
        return 2500
    if user_id < 2_000_000_000:
        return 2000
    if user_id < 3_000_000_000:
        return 1500
    if user_id < 4_000_000_000:
        return 1000
    if user_id < 5_000_000_000:
        return 700
    if user_id < 6_000_000_000:
        return 400
    if user_id < 7_000_000_000:
        return 200
    if user_id < 8_000_000_000:
        return 90
    if user_id < 9_000_000_000:
        return 30
    return 0


def _is_suspicious(user: User | None, ar: dict) -> bool:
    if not user:
        return False
    min_days = int(ar.get("min_account_days", 0) or 0)
    if min_days > 0 and _estimate_account_age_days(user.id) < min_days:
        return True
    if ar.get("require_avatar") and not user.photo:
        return True
    return False


async def _apply_antiraid_reaction(
    bot: Bot,
    chat_id: int,
    user_id: int,
    reaction: str,
    *,
    until: int | None = None,
) -> None:
    now = int(time.time())
    until = until or now + 3600
    try:
        if reaction == "ban":
            await bot.ban_chat_member(chat_id, user_id)
        elif reaction == "kick":
            await bot.ban_chat_member(chat_id, user_id)
            await bot.unban_chat_member(chat_id, user_id)
        else:
            await bot.restrict_chat_member(
                chat_id,
                user_id,
                until_date=until,
                permissions=ChatPermissions(),
            )
    except Exception:
        pass


async def _notify_raid_mods(bot: Bot, chat_id: int, text: str) -> None:
    for mod in await db.list_moderators(chat_id):
        try:
            await bot.send_message(mod["user_id"], text, parse_mode="HTML")
        except Exception:
            pass


async def on_new_member(bot: Bot, chat_id: int, user_id: int, user: User | None) -> None:
    settings = await db.get_settings(chat_id)
    ar = settings.get("antiraid", {})
    if not ar.get("enabled"):
        return

    now = time.time()
    reaction = ar.get("reaction", "mute")

    if ar.get("raid_until", 0) > now:
        await _apply_antiraid_reaction(bot, chat_id, user_id, reaction)
        return

    joins = ar.get("join_timestamps", [])
    window = int(ar.get("window_min", 5)) * 60
    joins = [t for t in joins if now - t < window]
    joins.append(now)
    ar["join_timestamps"] = joins
    settings["antiraid"] = ar
    await db.save_settings(chat_id, settings)

    suspicious = _is_suspicious(user, ar)
    threshold = int(ar.get("threshold", 10))

    if len(joins) >= threshold:
        ar["raid_until"] = now + int(ar.get("auto_off_min", 30)) * 60
        settings["antiraid"] = ar
        await db.save_settings(chat_id, settings)
        try:
            await bot.send_message(
                chat_id,
                f"{e('🛡')} <b>Антирейд активирован!</b>\n"
                f"{len(joins)} вступлений за {ar.get('window_min', 5)} мин. "
                f"Новые участники будут ограничены "
                f"ещё {ar.get('auto_off_min', 30)} мин.",
                parse_mode="HTML",
            )
        except Exception:
            pass
        await _notify_raid_mods(
            bot,
            chat_id,
            f"{e('🛡')} Антирейд в чате <code>{chat_id}</code>: "
            f"{len(joins)} вступлений за {ar.get('window_min')} мин.",
        )

    if suspicious or len(joins) >= threshold:
        await _apply_antiraid_reaction(bot, chat_id, user_id, reaction)
        if reaction == "captcha" and suspicious:
            name = escape_html(user.first_name if user else str(user_id))
            try:
                await bot.send_message(
                    chat_id,
                    f"{e('🛡')} Антирейд: {name} ограничен до проверки модератором.",
                    parse_mode="HTML",
                )
            except Exception:
                pass


def _check_banned_words(text: str, bw: dict) -> tuple[bool, str]:
    """Возвращает (найдено, действие: delete|warn|mute)."""
    anti = bw.get("anti_leet", True)
    norm = _normalize(text, anti)

    for w in bw.get("words", []):
        if not w:
            continue
        if bw.get("use_regex"):
            try:
                if re.search(w, text, re.I):
                    return True, bw.get("action", "delete")
            except re.error:
                pass
        elif _normalize(w, anti) in norm:
            return True, bw.get("action", "delete")

    for cat in bw.get("categories", {}).values():
        if not isinstance(cat, dict):
            continue
        cat_action = cat.get("action", bw.get("action", "delete"))
        for w in cat.get("words", []):
            if not w:
                continue
            if bw.get("use_regex"):
                try:
                    if re.search(w, text, re.I):
                        return True, cat_action
                except re.error:
                    pass
            elif _normalize(w, anti) in norm:
                return True, cat_action

    return False, "delete"


async def _apply_word_action(
    bot: Bot,
    chat_id: int,
    uid: int,
    action: str,
    reason: str = "Запрещённое слово",
) -> None:
    if action == "warn":
        await db.add_warn(chat_id, uid, reason, time.time() + 86400 * 7)
    elif action == "mute":
        try:
            await bot.restrict_chat_member(
                chat_id,
                uid,
                until_date=int(time.time()) + 3600,
                permissions=ChatPermissions(can_send_messages=False),
            )
        except Exception:
            pass


async def on_message(bot: Bot, message: Message) -> bool:
    """Returns True if message was handled/blocked."""
    if message.from_user and message.from_user.is_bot:
        return False
    if not message.text and not message.caption:
        return False

    chat_id = message.chat.id
    settings = await db.get_settings(chat_id)
    text = (message.text or message.caption or "").strip()
    uid = message.from_user.id if message.from_user else 0

    from bot.services.mod_levels import get_mod_level
    if await get_mod_level(chat_id, uid) >= 1:
        return False

    bw = settings.get("banned_words", {})
    if bw.get("enabled"):
        found, word_action = _check_banned_words(text, bw)
        if found:
            silent = bw.get("silent", True)
            try:
                await message.delete()
            except Exception:
                pass
            await _apply_word_action(bot, chat_id, uid, word_action)
            if not silent:
                await message.answer(
                    f"{e('⚠️')} Сообщение удалено (фильтр слов).",
                    parse_mode="HTML",
                )
            return True

    asp = settings.get("antispam", {})
    if asp.get("enabled"):
        limit = asp.get("limit", 8)
        window = asp.get("window", 10)
        key = (chat_id, uid)
        now = time.time()
        bucket = _msg_buckets[key]
        bucket[:] = [t for t in bucket if now - t < window]
        bucket.append(now)

        blocked = False
        if len(bucket) > limit:
            blocked = True
        if asp.get("dup_check"):
            prev = _dup_cache.get(key)
            if prev == text:
                blocked = True
            _dup_cache[key] = text

        if asp.get("link_filter") and re.search(r"https?://|t\.me/", text, re.I):
            allowed = False
            for dom in asp.get("whitelist", []):
                if dom.lower() in text.lower():
                    allowed = True
                    break
            if not allowed:
                blocked = True

        if blocked:
            try:
                await message.delete()
            except Exception:
                pass
            if await db.is_whitelisted(chat_id, uid):
                return False
            cnt = await db.bump_spam_warn(chat_id, uid)
            warn_limit = asp.get("warn_limit", 3)
            if cnt < warn_limit:
                try:
                    await bot.send_message(
                        uid,
                        f"{e('⚠️')} Замечен спам в чате. Пожалуйста, не отправляйте "
                        f"сообщения так часто ({cnt}/{warn_limit}).",
                        parse_mode="HTML",
                    )
                except Exception:
                    pass
            if cnt >= warn_limit:
                try:
                    await bot.restrict_chat_member(
                        chat_id,
                        uid,
                        until_date=int(now) + asp.get("mute_minutes", 60) * 60,
                        permissions=ChatPermissions(can_send_messages=False),
                    )
                except Exception:
                    pass
            return True

    return False


async def apply_slow_delay(bot: Bot, chat_id: int, delay: int) -> None:
    try:
        await bot.set_slow_mode_delay(chat_id, max(0, min(int(delay), 21600)))
    except Exception:
        pass


async def clear_raid_if_expired(chat_id: int) -> None:
    settings = await db.get_settings(chat_id)
    ar = settings.get("antiraid", {})
    if ar.get("raid_until", 0) and ar["raid_until"] <= time.time():
        ar["raid_until"] = 0
        ar["join_timestamps"] = []
        settings["antiraid"] = ar
        await db.save_settings(chat_id, settings)
