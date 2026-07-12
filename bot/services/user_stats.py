import html
from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.types import BufferedInputFile

from bot import database as db
from bot import db_admin as dba
from bot.services.mod_levels import get_mod_level, level_name
from bot.services.stats_images import user_activity_chart
from bot.utils import html_ui as h
from bot.utils.helpers import display_name
from bot.utils.tenure import format_tenure_ru


async def chat_rank(bot: Bot, chat_id: int, user_id: int) -> str:
    lvl = await get_mod_level(chat_id, user_id)
    if lvl >= 1:
        return f"({lvl}) {level_name(lvl)}"
    try:
        m = await bot.get_chat_member(chat_id, user_id)
        if m.status == ChatMemberStatus.CREATOR:
            return "Создатель Telegram"
        if m.status == ChatMemberStatus.ADMINISTRATOR:
            return "Админ Telegram"
    except Exception:
        pass
    return "Участник"


def build_user_stats_html(
    target_user,
    member: dict,
    rank: str,
    awards: list[str],
) -> str:
    from bot.utils.timezone import ts_to_msk

    def fmt_ts(ts):
        if not ts:
            return "—", ""
        msk = ts_to_msk(ts)
        return msk.strftime("%d.%m.%Y"), msk.strftime("%H:%M")

    fs_ts = member.get("first_seen")
    fs, fs_t = fmt_ts(fs_ts)
    tenure = format_tenure_ru(fs_ts)
    fs_line = f"{fs} ({tenure})" if tenure else fs
    la, la_t = fmt_ts(member.get("last_active"))
    uname = target_user.username
    safe_name = html.escape(display_name(target_user))
    name_link = (
        f'<a href="https://t.me/{uname}">{safe_name}</a>' if uname else safe_name
    )
    tag = member.get("custom_tag")
    tag_line = f"\n{h.ce('🏷', 'star')} Тег: {h.val(tag)}" if tag else ""

    awards_txt = ", ".join(html.escape(str(a)) for a in awards) if awards else "—"

    return h.truncate_caption(
        f"{h.section('ПРОФИЛЬ', 'user')}\n\n"
        f"{h.ce('👤', 'user')} {name_link}{tag_line}\n\n"
        f"{h.ce('▫️', 'star')} Ранг: {h.val(rank)}\n"
        f"{h.ce('✨', 'star')} Репутация: {h.val(member.get('reputation', 0))} | "
        f"{h.ce('➕', 'check')} {h.val(member.get('rep_plus', 0))} | "
        f"{h.ce('➖', 'warn')} {h.val(member.get('rep_minus', 0))}\n\n"
        f"{h.ce('📅', 'chart')} Первое появление: {h.val(fs_line)}\n"
        f"{h.ce('🕐', 'chart')} Последний актив: {h.val(la)} ({la_t})\n\n"
        f"{h.section('АКТИВ', 'chart')}\n"
        f"день {h.val(member.get('msg_day', 0))} | "
        f"нед {h.val(member.get('msg_week', 0))} | "
        f"мес {h.val(member.get('msg_month', 0))} | "
        f"всего {h.val(member.get('msg_total', 0))}\n\n"
        f"{h.section('НАГРАДЫ', 'crown')}\n{awards_txt}"
    )


async def _iris_footer() -> str:
    enabled, text = await dba.get_iris_transfer_settings()
    if not enabled or not text.strip():
        return ""
    return f"\n\n{h.ce('ℹ️', 'star')} {text.strip()}"


async def build_user_stats_html_async(
    target_user,
    member: dict,
    rank: str,
    awards: list[str],
) -> str:
    base = build_user_stats_html(target_user, member, rank, awards)
    footer = await _iris_footer()
    if not footer:
        return base
    return h.truncate_caption(base + footer)


async def send_user_stats(
    bot: Bot,
    reply_chat_id: int,
    target_chat_id: int,
    target_id: int,
    reply_to: int | None = None,
) -> None:
    try:
        cm = await bot.get_chat_member(target_chat_id, target_id)
        target_user = cm.user
    except Exception:
        await bot.send_message(
            reply_chat_id,
            "Пользователь не найден.",
            parse_mode="HTML",
        )
        return

    await db.touch_member(
        target_chat_id,
        target_id,
        target_user.username,
        target_user.first_name,
    )
    member = await db.get_member(target_chat_id, target_id) or {}
    rank = await chat_rank(bot, target_chat_id, target_id)
    awards = await db.get_awards(target_chat_id, target_id)

    caption = await build_user_stats_html_async(target_user, member, rank, awards)
    chart = await user_activity_chart(target_chat_id, target_id)
    kwargs = {"reply_to_message_id": reply_to} if reply_to else {}

    await bot.send_photo(
        reply_chat_id,
        BufferedInputFile(chart, "activity7d.png"),
        caption=caption,
        parse_mode="HTML",
        **kwargs,
    )
