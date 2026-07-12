"""Команды: повысить, списки санкций, амнистия, кто админ."""

import re

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot import database as db

from bot.emoji_registry import e

router = Router()
from bot.services.mod_levels import (
    LEVEL_NAMES,
    can_amnesty,
    can_demote,
    can_promote,
    can_use_moderation,
    get_mod_level,
    is_founder,
    level_name,
)
from bot.utils.helpers import display_name, display_name_html, escape_html

PROMOTE_RE = re.compile(r"^повысить(?:\s+(\d+))?$", re.I)
DEMOTE_RE = re.compile(r"^понизить(?:\s+(\d+))?$", re.I)

# Только целая фраза — не путать с «мут @user» / «бан 5 день»
SANCTION_LIST_BY_PHRASE: dict[str, str] = {
    "бан лист": "ban",
    "банлист": "ban",
    "мут лист": "mute",
    "мутлист": "mute",
    "варн лист": "warn",
    "варнлист": "warn",
}


def match_sanction_list_kind(text: str) -> str | None:
    return SANCTION_LIST_BY_PHRASE.get((text or "").strip().lower())


def is_sanction_list_command(text: str) -> bool:
    return match_sanction_list_kind(text) is not None


def is_user_warns_command(text: str) -> bool:
    return (text or "").strip().lower() == "варны"


async def handle_user_warns(message: Message) -> bool:
    if not is_user_warns_command(message.text or ""):
        return False
    if not message.reply_to_message or not message.reply_to_message.from_user:
        return False
    if not await can_use_moderation(message.bot, message.chat.id, message.from_user.id):
        await message.reply("Нет доступа.", parse_mode="HTML")
        return True
    target = message.reply_to_message.from_user
    from bot.services.sanction_lists import build_user_warns_text

    body = await build_user_warns_text(message.bot, message.chat.id, target.id)
    await message.reply(body, parse_mode="HTML", disable_web_page_preview=True)
    return True


async def format_who_admins(bot: Bot, chat_id: int) -> str:
    """Только модераторы бота (уровни 1–6), без админов Telegram."""
    lines = [f"{e('👥')} <b>Модераторы бота</b>", ""]
    mods = await db.list_moderators_sorted(chat_id)
    if not mods:
        lines.append("<i>Нет назначенных модераторов.</i>")
    else:
        for m in mods:
            lvl = m.get("level") or 1
            un = m.get("username")
            raw = f"@{un}" if un else m.get("first_name", str(m["user_id"]))
            label = escape_html(raw)
            lines.append(f"({lvl}) {level_name(lvl)} — {label}")
    lines.append("")
    lines.append(
        "<i>Уровни: 1 Стажёр … 6 Старший админ. Назначение — «Повысить» или /amoder.</i>"
    )
    return "\n".join(lines)


async def handle_promote(message: Message) -> bool:
    text = (message.text or "").strip()
    m = PROMOTE_RE.match(text)
    if not m or not message.reply_to_message or not message.reply_to_message.from_user:
        return False

    chat_id = message.chat.id
    actor = message.from_user.id
    if not await can_promote(message.bot, chat_id, actor):
        await message.reply("Нет прав на повышение.", parse_mode="HTML")
        return True

    target = message.reply_to_message.from_user
    lvl = await get_mod_level(chat_id, target.id)
    if m.group(1):
        new_lvl = max(1, min(6, int(m.group(1))))
    elif lvl == 0:
        new_lvl = 1
    else:
        new_lvl = min(6, lvl + 1)

    if await is_founder(chat_id, target.id):
        await message.reply(
            "Нельзя изменить уровень создателя чата.",
            parse_mode="HTML",
        )
        return True

    if lvl == 0 and not await db.is_bot_moderator(chat_id, target.id):
        await db.add_moderator(
            chat_id, target.id, target.username, target.first_name, level=new_lvl
        )
    else:
        await db.set_moderator_level(
            chat_id, target.id, new_lvl, target.username, target.first_name
        )
    await message.reply(
        f"{e('✅')} {display_name_html(target)} — "
        f"<b>({new_lvl}) {escape_html(level_name(new_lvl))}</b>",
        parse_mode="HTML",
    )
    return True


async def handle_demote(message: Message) -> bool:
    text = (message.text or "").strip()
    m = DEMOTE_RE.match(text)
    if not m or not message.reply_to_message or not message.reply_to_message.from_user:
        return False

    chat_id = message.chat.id
    actor = message.from_user.id
    if not await can_demote(message.bot, chat_id, actor):
        await message.reply("Нет прав на понижение.", parse_mode="HTML")
        return True

    target = message.reply_to_message.from_user
    lvl = await get_mod_level(chat_id, target.id)
    if lvl == 0:
        await message.reply("Пользователь не модератор бота.", parse_mode="HTML")
        return True

    if m.group(1):
        new_lvl = max(0, min(6, int(m.group(1))))
    else:
        new_lvl = max(0, lvl - 1)

    if await is_founder(chat_id, target.id):
        await message.reply(
            "Нельзя снять или понизить создателя чата.",
            parse_mode="HTML",
        )
        return True

    if new_lvl == 0:
        if not await db.remove_moderator(chat_id, target.id):
            await message.reply(
                "Нельзя снять создателя чата.",
                parse_mode="HTML",
            )
            return
        await message.reply(
            f"{e('✅')} {display_name_html(target)} снят с должности модератора.",
            parse_mode="HTML",
        )
    else:
        await db.set_moderator_level(
            chat_id, target.id, new_lvl, target.username, target.first_name
        )
        await message.reply(
            f"{e('✅')} {display_name_html(target)} — "
            f"<b>({new_lvl}) {escape_html(level_name(new_lvl))}</b>",
            parse_mode="HTML",
        )
    return True


def _list_kb(kind: str, chat_id: int, page: int, total_pages: int) -> InlineKeyboardMarkup:
    rows = []
    nav = []
    if page > 0:
        nav.append(
            InlineKeyboardButton(
                text="◀️", callback_data=f"mlist:{kind}:{chat_id}:{page - 1}"
            )
        )
    nav.append(
        InlineKeyboardButton(
            text=f"{page + 1}/{max(1, total_pages)}",
            callback_data="noop",
        )
    )
    if page < total_pages - 1:
        nav.append(
            InlineKeyboardButton(
                text="▶️", callback_data=f"mlist:{kind}:{chat_id}:{page + 1}"
            )
        )
    if nav:
        rows.append(nav)
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _render_sanction_list(
    bot: Bot, chat_id: int, kind: str, page: int = 0, *, edit_msg=None
) -> None:
    from bot.services.sanction_lists import build_sanction_list_text

    text, page, total_pages = await build_sanction_list_text(bot, chat_id, kind, page)
    kb = _list_kb(kind, chat_id, page, total_pages)
    if edit_msg:
        await edit_msg.edit_text(text, reply_markup=kb, parse_mode="HTML", disable_web_page_preview=True)
    else:
        await bot.send_message(
            chat_id, text, reply_markup=kb, parse_mode="HTML", disable_web_page_preview=True
        )


async def handle_sanction_list_cmd(message: Message, kind: str | None = None) -> bool:
    matched = match_sanction_list_kind(message.text or "")
    if not matched:
        return False
    if kind is not None and matched != kind:
        return False
    if not await can_use_moderation(message.bot, message.chat.id, message.from_user.id):
        await message.reply("Нет доступа.", parse_mode="HTML")
        return True
    await _render_sanction_list(message.bot, message.chat.id, matched, 0)
    return True


async def handle_tg_admin_commands(message: Message) -> bool:
    """+админ / -админ / +преф / -преф — права администратора Telegram."""
    from bot.utils.user_resolve import resolve_user_from_message
    from bot.services.panel_links import is_chat_owner
    from bot.services.mod_levels import get_mod_level

    low = (message.text or "").strip().lower()
    if low not in ("+админ", "-админ", "+преф", "-преф"):
        return False
    chat_id = message.chat.id
    actor = message.from_user.id
    actor_level = await get_mod_level(chat_id, actor)
    is_owner = await is_chat_owner(message.bot, chat_id, actor)
    if not is_owner and actor_level < 6:
        await message.reply("Нужен 6+ уровень модерации или создатель чата.", parse_mode="HTML")
        return True
    target = await resolve_user_from_message(message)
    if not target or target.is_bot:
        await message.reply(
            "Укажите пользователя ответом или тегом: <code>+админ @user</code>",
            parse_mode="HTML",
        )
        return True
    target_level = await get_mod_level(chat_id, target.id)
    if not is_owner and target_level >= actor_level:
        await message.reply("Нельзя изменить права пользователя с равным или более высоким уровнем.", parse_mode="HTML")
        return True
    no_rights = dict(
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
    )
    full_rights = dict(
        can_manage_chat=True,
        can_delete_messages=True,
        can_manage_video_chats=True,
        can_restrict_members=True,
        can_promote_members=False,
        can_change_info=True,
        can_invite_users=True,
        can_pin_messages=True,
        is_anonymous=False,
    )
    try:
        if low == "+админ":
            await message.bot.promote_chat_member(chat_id, target.id, **full_rights)
            await db.set_moderator_level(chat_id, target.id, 6, target.username, target.first_name)
            await message.reply(
                f"{e('✅')} <b>{display_name_html(target)}</b> назначен администратором.",
                parse_mode="HTML",
            )
        elif low == "+преф":
            await message.bot.promote_chat_member(chat_id, target.id, **no_rights)
            await db.set_moderator_level(chat_id, target.id, 1, target.username, target.first_name)
            await message.reply(
                f"{e('✅')} <b>{display_name_html(target)}</b> — админ без прав (преф).",
                parse_mode="HTML",
            )
        elif low in ("-админ", "-преф"):
            await message.bot.promote_chat_member(
                chat_id, target.id, **no_rights, custom_title=""
            )
            await db.remove_moderator(chat_id, target.id)
            await message.reply(
                f"{e('✅')} Права сняты с <b>{display_name_html(target)}</b>.",
                parse_mode="HTML",
            )
    except Exception as ex:
        await message.reply(f"Ошибка: {escape_html(str(ex)[:120])}", parse_mode="HTML")
    return True


async def handle_amnesty(message: Message) -> bool:
    if (message.text or "").strip().lower() != "амнистия":
        return False
    chat_id = message.chat.id
    if not await can_amnesty(chat_id, message.from_user.id, message.bot):
        await message.reply("Амнистия доступна с 5 уровня.", parse_mode="HTML")
        return True

    bot = message.bot
    mute_rows = await db.list_sanctions(chat_id, "mute")
    ban_rows = await db.list_sanctions(chat_id, "ban")
    mutes, bans, warns = await db.amnesty_chat(chat_id)
    for s in mute_rows:
        try:
            from bot.services.moderation import FULL_PERMISSIONS

            await bot.restrict_chat_member(
                chat_id,
                s["user_id"],
                permissions=FULL_PERMISSIONS,
                use_independent_chat_permissions=True,
            )
        except Exception:
            pass
    for s in ban_rows:
        try:
            await bot.unban_chat_member(chat_id, s["user_id"], only_if_banned=True)
        except Exception:
            pass

    await message.reply(
        f"{e('✅')} <b>Амнистия</b>\n"
        f"Снято записей: мут {mutes}, бан {bans}, варнов {warns}.\n"
        f"<i>Разбаньте/размутьте вручную при необходимости.</i>",
        parse_mode="HTML",
    )
    return True


async def handle_manual_mod_scan(message: Message) -> bool:
    """/mats и /links — ручная проверка сообщения (reply)."""
    low = (message.text or "").strip().lower()
    if low not in ("/mats", "/links", "мат", "ссылка", "ссылки"):
        return False
    if not message.reply_to_message:
        await message.reply(
            "Ответьте на сообщение командой <code>/mats</code> или <code>/links</code>.",
            parse_mode="HTML",
        )
        return True
    if not await can_use_moderation(message.bot, message.chat.id, message.from_user.id):
        await message.reply("Нет доступа.", parse_mode="HTML")
        return True
    target = message.reply_to_message
    if not target.from_user or target.from_user.is_bot:
        await message.reply("Некорректное сообщение.", parse_mode="HTML")
        return True
    text = (target.text or target.caption or "").strip()
    if not text:
        await message.reply("В сообщении нет текста.", parse_mode="HTML")
        return True
    from bot.services.auto_moderation import _detect_links, _detect_mats

    check_links = low in ("/links", "ссылка", "ссылки")
    if check_links:
        settings = await db.get_settings(message.chat.id)
        whitelist = settings.get("antispam", {}).get("whitelist", [])
        hit = _detect_links(text) and not any(
            dom.lower() in text.lower() for dom in whitelist
        )
        reason = "Ссылки"
    else:
        hit = _detect_mats(text)
        reason = "Мат"
    if not hit:
        await message.reply(
            f"{e('✅')} Нарушений ({reason.lower()}) не обнаружено.",
            parse_mode="HTML",
        )
        return True
    try:
        await message.bot.delete_message(message.chat.id, target.message_id)
    except Exception:
        pass
    await message.reply(
        f"{e('🗑')} Сообщение удалено модератором.\n"
        f"<i>Причина: {reason}</i>",
        parse_mode="HTML",
    )
    return True


@router.callback_query(F.data.startswith("mlist:"))
async def mlist_page(c: CallbackQuery):
    parts = (c.data or "").split(":")
    if len(parts) < 4:
        await c.answer()
        return
    _, kind, chat_id_s, page_s = parts[0], parts[1], parts[2], parts[3]
    if not await can_use_moderation(c.bot, int(chat_id_s), c.from_user.id):
        await c.answer("Нет доступа.", show_alert=True)
        return
    try:
        await _render_sanction_list(
            c.bot, int(chat_id_s), kind, int(page_s), edit_msg=c.message
        )
    except Exception:
        await _render_sanction_list(c.bot, int(chat_id_s), kind, int(page_s))
    await c.answer()
