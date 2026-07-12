"""Moderation: mute, ban, warn, reverse; по @username или ответу."""

import re
import time

from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.types import ChatPermissions, Message

from bot import database as db
from bot.config import config
from bot.services import mod_levels as ml
from bot.services.mod_notify import (
    notify_mod_request,
    notify_sanction_applied,
    notify_sanction_lifted,
)
from bot.utils import html_ui as h
from bot.utils.helpers import display_name_html, escape_html
from bot.utils.timezone import format_msk_datetime

MUTE_PERMISSIONS = ChatPermissions(
    can_send_messages=False,
    can_send_audios=False,
    can_send_documents=False,
    can_send_photos=False,
    can_send_videos=False,
    can_send_video_notes=False,
    can_send_voice_notes=False,
    can_send_polls=False,
    can_send_other_messages=False,
    can_add_web_page_previews=False,
)

FULL_PERMISSIONS = ChatPermissions(
    can_send_messages=True,
    can_send_audios=True,
    can_send_documents=True,
    can_send_photos=True,
    can_send_videos=True,
    can_send_video_notes=True,
    can_send_voice_notes=True,
    can_send_polls=True,
    can_send_other_messages=True,
    can_add_web_page_previews=True,
    can_invite_users=True,
)

TAG_DEFAULT_SECONDS = {"мут": 2 * 86400, "бан": 30 * 86400, "варн": 7 * 86400}
REPLY_DEFAULT_SECONDS = {"мут": 3 * 86400, "бан": 30 * 86400, "варн": 7 * 86400}

UNMOD_ALIASES = frozenset(
    {
        "размут",
        "анмут",
        "снять мут",
        "unmute",
        "разбан",
        "анбан",
        "снять бан",
        "unban",
        "разварн",
        "анварн",
        "снять варн",
        "unwarn",
    }
)

UNMOD_ACTION = {
    "размут": "размут",
    "анмут": "размут",
    "снять мут": "размут",
    "unmute": "размут",
    "разбан": "разбан",
    "анбан": "разбан",
    "снять бан": "разбан",
    "unban": "разбан",
    "разварн": "разварн",
    "анварн": "разварн",
    "снять варн": "разварн",
    "unwarn": "разварн",
}

_UNMOD_CMD = "|".join(
    re.escape(alias) for alias in sorted(UNMOD_ALIASES, key=len, reverse=True)
)

_TIME_UNITS = r"минут|минуты|минут|час|часа|час|день|дня|дней|месяц|месяца"

_TARGET_TOKEN = r"@?\w+|\d+"

MOD_CMD_RE = re.compile(
    rf"^(мут|бан|варн)(?:\s+(\d+)\s+({_TIME_UNITS}))?(?:\s+({_TARGET_TOKEN}))?(?:\s+(.+))?$",
    re.I,
)

UNMOD_WITH_TARGET_RE = re.compile(
    rf"^({_UNMOD_CMD})\s+({_TARGET_TOKEN})$",
    re.I,
)

SMS_DELETE_RE = re.compile(r"^-смс(?:\s+(\d+))?$", re.I)

SMS_DELETE_CD_SEC = 3 * 60
SMS_DELETE_MAX = 100

TIME_MULT = {
    "минут": 60,
    "минуты": 60,
    "минут": 60,
    "час": 3600,
    "часа": 3600,
    "час": 3600,
    "день": 86400,
    "дня": 86400,
    "дней": 86400,
    "месяц": 2592000,
    "месяца": 2592000,
}


async def can_moderate(bot: Bot, chat_id: int, user_id: int) -> bool:
    return await ml.can_use_moderation(bot, chat_id, user_id)


async def resolve_target_id(
    bot: Bot, chat_id: int, message: Message, text: str
) -> int | None:
    if message.reply_to_message and message.reply_to_message.from_user:
        return message.reply_to_message.from_user.id

    first_line, _ = _split_mod_input(text)
    m = MOD_CMD_RE.match(first_line) or UNMOD_WITH_TARGET_RE.match(first_line)
    if m and MOD_CMD_RE.match(first_line):
        token = (m.group(4) or "").strip().lstrip("@")
        if not token:
            return None
        if token.isdigit():
            return int(token)
        uid = await db.find_user_by_username(token)
        if uid:
            return uid
        uid = await db.find_user_by_custom_tag(chat_id, token)
        if uid:
            return uid
        try:
            cm = await bot.get_chat_member(chat_id, f"@{token}")
            return cm.user.id
        except Exception:
            pass
    elif m:
        token = m.group(2).lstrip("@")
        if token.isdigit():
            return int(token)
        uid = await db.find_user_by_username(token)
        if uid:
            return uid
        uid = await db.find_user_by_custom_tag(chat_id, token)
        if uid:
            return uid
        try:
            cm = await bot.get_chat_member(chat_id, f"@{token}")
            return cm.user.id
        except Exception:
            pass
    return None


def _split_mod_input(text: str) -> tuple[str, str | None]:
    parts = text.strip().split("\n", 1)
    first = parts[0].strip()
    extra = parts[1].strip() if len(parts) > 1 else None
    return first, extra or None


def _parse_mod_text(text: str, *, has_reply: bool = False) -> tuple[str, int, str] | None:
    from bot.handlers.mod_commands import is_sanction_list_command

    first_line, extra_reason = _split_mod_input(text)
    if is_sanction_list_command(first_line):
        return None

    m = MOD_CMD_RE.match(first_line)
    if not m:
        return None

    action = m.group(1).lower()
    if m.group(4) and m.group(4).lower() in ("лист", "list"):
        return None

    reason = extra_reason or m.group(5) or "—"
    if m.group(2) and m.group(3):
        amount = int(m.group(2))
        unit = m.group(3).lower()
        return action, amount * TIME_MULT.get(unit, 60), reason

    has_target = bool(m.group(4))
    if has_target:
        return action, TAG_DEFAULT_SECONDS[action], reason
    if has_reply:
        return action, REPLY_DEFAULT_SECONDS[action], reason
    return None


def _parse_unmod(text: str) -> str | None:
    low = text.strip().lower()
    if low in UNMOD_ALIASES:
        return UNMOD_ACTION.get(low, low)
    return None


def _resolve_unmod_action(first_line: str) -> str | None:
    action = _parse_unmod(first_line)
    if action:
        return action
    um = UNMOD_WITH_TARGET_RE.match(first_line)
    if um:
        key = um.group(1).lower()
        return UNMOD_ACTION.get(key, key)
    return None


async def _member_status(bot: Bot, chat_id: int, user_id: int):
    return await bot.get_chat_member(chat_id, user_id)


async def apply_unmoderation(
    bot: Bot, chat_id: int, target_id: int, action: str, moderator_id: int = 0
) -> str:
    try:
        member = await _member_status(bot, chat_id, target_id)

        if action == "размут":
            if member.status not in (ChatMemberStatus.RESTRICTED,):
                if member.status in (
                    ChatMemberStatus.MEMBER,
                    ChatMemberStatus.ADMINISTRATOR,
                    ChatMemberStatus.CREATOR,
                ) and getattr(member, "can_send_messages", True) is not False:
                    return (
                        f"{h.ce('⚠️', 'warn')} У пользователя "
                        f"{h.val('нет активного мута')}."
                    )
            await bot.restrict_chat_member(
                chat_id,
                target_id,
                permissions=FULL_PERMISSIONS,
                use_independent_chat_permissions=True,
            )
            await db.lift_sanctions(chat_id, target_id, "mute")
            await notify_sanction_lifted(bot, chat_id, target_id, action)
            return f"{h.ce('✅', 'check')} <b>Размут</b> — ограничения сняты."

        if action == "разбан":
            if member.status not in (
                ChatMemberStatus.KICKED,
                ChatMemberStatus.LEFT,
            ):
                return (
                    f"{h.ce('⚠️', 'warn')} Пользователь "
                    f"{h.val('не забанен')} в этом чате."
                )
            await bot.unban_chat_member(chat_id, target_id, only_if_banned=True)
            await db.lift_sanctions(chat_id, target_id, "ban")
            await db.add_to_whitelist(chat_id, target_id)
            try:
                await bot.send_message(
                    target_id,
                    "Вы вынесены с черного списка! Вы в белом списке 👍",
                )
            except Exception:
                pass
            await notify_sanction_lifted(bot, chat_id, target_id, action)
            return f"{h.ce('✅', 'check')} <b>Разбан</b> — пользователь разбанен."

        if action == "разварн":
            n = await db.get_warn_count(chat_id, target_id)
            if n == 0:
                return (
                    f"{h.ce('⚠️', 'warn')} У пользователя "
                    f"{h.val('нет активных варнов')}."
                )
            cleared = await db.clear_warns(chat_id, target_id)
            await notify_sanction_lifted(bot, chat_id, target_id, action)
            return (
                f"{h.ce('✅', 'check')} <b>Разварн</b> — снято: {h.val(cleared)}."
            )

        return f"{h.ce('❌', 'warn')} Неизвестное действие."
    except Exception as e:
        return (
            f"{h.ce('❌', 'warn')} Ошибка: <code>{e}</code>\n"
            f"<i>Нужны права администратора у бота.</i>"
        )


async def _format_mod_success(
    bot: Bot,
    chat_id: int,
    target_id: int,
    moderator_id: int,
    action: str,
    reason: str,
    until_ts: float,
) -> str:
    try:
        tm = await bot.get_chat_member(chat_id, target_id)
        target_name = display_name_html(tm.user)
    except Exception:
        target_name = str(target_id)
    try:
        mm = await bot.get_chat_member(chat_id, moderator_id)
        mod_name = display_name_html(mm.user)
    except Exception:
        mod_name = str(moderator_id)
    return (
        f"{h.ce('✅', 'check')} <b>{action.capitalize()}</b> "
        f"до {h.val(format_msk_datetime(until_ts))}\n"
        f"Кому: {target_name}\n"
        f"Кто: {mod_name}\n"
        f"\nПричина: {escape_html(reason)}"
    )


async def apply_moderation(
    bot: Bot,
    chat_id: int,
    target_id: int,
    action: str,
    seconds: int,
    reason: str,
    moderator_id: int = 0,
    *,
    skip_request: bool = False,
    violation_text: str = "",
) -> str:
    block = await ml.punishment_block_reason(
        bot, chat_id, moderator_id, target_id
    )
    if block:
        return f"{h.ce('❌', 'warn')} {block}"

    level = await ml.get_mod_level(chat_id, moderator_id)
    if action == "мут":
        perm = ml.check_mute(level, seconds)
    elif action == "бан":
        perm = ml.check_ban(level, seconds)
    else:
        perm = await ml.check_warn(chat_id, level, target_id)

    if not perm.allowed and not skip_request:
        if perm.needs_request:
            rid = await db.add_mod_request(
                chat_id, moderator_id, target_id, action, seconds, reason
            )
            await notify_mod_request(
                bot,
                chat_id,
                moderator_id,
                target_id,
                action,
                seconds,
                reason,
                rid,
                violation_text=violation_text,
            )
            return (
                f"{h.ce('📨', 'warn')} <b>Заявка #{rid}</b> отправлена старшим модераторам.\n"
                f"{perm.reason}"
            )
        return f"{h.ce('❌', 'warn')} {perm.reason}"

    from datetime import datetime

    now = time.time()
    until_ts = now + seconds
    until_dt = datetime.fromtimestamp(int(until_ts))
    try:
        if action == "мут":
            await bot.restrict_chat_member(
                chat_id,
                target_id,
                permissions=MUTE_PERMISSIONS,
                until_date=until_dt,
                use_independent_chat_permissions=True,
            )
            await db.add_sanction(
                chat_id, target_id, "mute", moderator_id, reason, until_ts
            )
        elif action == "бан":
            await bot.ban_chat_member(chat_id, target_id, until_date=until_dt)
            await db.add_sanction(
                chat_id, target_id, "ban", moderator_id, reason, until_ts
            )
        else:
            await db.add_warn(chat_id, target_id, reason, until_ts)
            await db.add_sanction(
                chat_id, target_id, "warn", moderator_id, reason, until_ts
            )
            wc = await db.get_warn_count(chat_id, target_id)
            settings = await db.get_settings(chat_id)
            limit = settings.get("antispam", {}).get("warn_limit", 3)
            if wc >= limit:
                await bot.restrict_chat_member(
                    chat_id,
                    target_id,
                    permissions=MUTE_PERMISSIONS,
                    until_date=until_dt,
                    use_independent_chat_permissions=True,
                )
        await notify_sanction_applied(
            bot, chat_id, target_id, action, reason, until_ts, moderator_id
        )
        return await _format_mod_success(
            bot, chat_id, target_id, moderator_id, action, reason, until_ts
        )
    except Exception as e:
        return (
            f"{h.ce('❌', 'warn')} Ошибка: <code>{e}</code>\n"
            f"<i>Права бота: ограничение / бан участников.</i>"
        )


async def try_handle_mod_command(message: Message) -> bool:
    if message.chat.type not in ("group", "supergroup"):
        return False

    text = (message.text or "").strip()
    if not text:
        return False

    from bot.handlers.mod_commands import is_sanction_list_command

    if is_sanction_list_command(text):
        return False

    first_line, _ = _split_mod_input(text)
    has_reply = bool(
        message.reply_to_message and message.reply_to_message.from_user
    )
    mod_match = MOD_CMD_RE.match(first_line)
    if mod_match and mod_match.group(4) and mod_match.group(4).lower() in (
        "лист",
        "list",
    ):
        mod_match = None
    is_mod_cmd = bool(
        _parse_mod_text(text, has_reply=has_reply)
        or _parse_unmod(first_line)
        or mod_match
        or UNMOD_WITH_TARGET_RE.match(first_line)
    )
    if not is_mod_cmd:
        return False

    if not await can_moderate(message.bot, message.chat.id, message.from_user.id):
        await message.reply("Нет прав на модерацию.", parse_mode="HTML")
        return True

    target_id = await resolve_target_id(
        message.bot, message.chat.id, message, text
    )
    if not target_id:
        await message.reply(
            "Укажите пользователя: ответом на сообщение, "
            f"{h.val('@username')} или тег из панели.",
            parse_mode="HTML",
        )
        return True

    if target_id == message.from_user.id:
        await message.reply("Нельзя применить к себе.", parse_mode="HTML")
        return True

    unmod = _resolve_unmod_action(first_line)
    if unmod:
        result = await apply_unmoderation(
            message.bot,
            message.chat.id,
            target_id,
            unmod,
            message.from_user.id,
        )
        await message.reply(result, parse_mode="HTML")
        return True

    parsed = _parse_mod_text(text, has_reply=bool(message.reply_to_message))
    if not parsed:
        return False

    action, seconds, reason = parsed
    violation = ""
    if message.reply_to_message:
        rm = message.reply_to_message
        violation = (rm.text or rm.caption or "[медиа]")[:800]
    result = await apply_moderation(
        message.bot,
        message.chat.id,
        target_id,
        action,
        seconds,
        reason,
        message.from_user.id,
        violation_text=violation,
    )
    await message.reply(result, parse_mode="HTML")
    return True


async def try_handle_sms_delete(message: Message) -> bool:
    """«-смс» / «-смс N» — ответом на пользователя или без ответа."""
    if message.chat.type not in ("group", "supergroup"):
        return False
    m = SMS_DELETE_RE.match((message.text or "").strip())
    if not m:
        return False
    if not await can_moderate(message.bot, message.chat.id, message.from_user.id):
        await message.reply("Нет прав на модерацию.", parse_mode="HTML")
        return True
    lvl = await ml.get_mod_level(message.chat.id, message.from_user.id)
    if lvl < 2:
        await message.reply("Удаление сообщений доступно с 2 уровня.", parse_mode="HTML")
        return True

    chat_id = message.chat.id
    mod_id = message.from_user.id

    now = time.time()
    last_cd = await db.get_sms_delete_cd(chat_id, mod_id)
    if last_cd and now - last_cd < SMS_DELETE_CD_SEC:
        left = int(SMS_DELETE_CD_SEC - (now - last_cd))
        mm, ss = left // 60, left % 60
        await message.reply(
            f"КД на -смс: {mm}м {ss}с",
            parse_mode="HTML",
        )
        return True

    count = int(m.group(1)) if m.group(1) else 1
    count = max(1, min(count, SMS_DELETE_MAX))

    target_id: int | None = None
    if message.reply_to_message and message.reply_to_message.from_user:
        target_id = message.reply_to_message.from_user.id

    ids: list[int] = []
    if target_id is not None:
        ids = await db.get_user_message_ids(chat_id, target_id, count)
        reply_id = message.reply_to_message.message_id
        if reply_id not in ids:
            ids.insert(0, reply_id)
    else:
        ids = await db.get_chat_recent_message_ids(chat_id, count)

    deleted = 0
    for mid in ids:
        try:
            await message.bot.delete_message(chat_id, mid)
            deleted += 1
        except Exception:
            pass
    try:
        await message.bot.delete_message(chat_id, message.message_id)
    except Exception:
        pass

    await db.set_sms_delete_cd(chat_id, mod_id, now)

    if deleted == 0:
        await message.answer(
            f"{h.ce('❌', 'warn')} Не удалось удалить сообщения. "
            "Бот видит только сообщения, отправленные после его запуска.",
            parse_mode="HTML",
        )
    return True
