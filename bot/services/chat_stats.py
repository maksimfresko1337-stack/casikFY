import datetime

from aiogram import Bot

from bot import database as db
from bot.utils import html_ui as h


async def build_stats_summary(bot: Bot, chat_id: int) -> str:
    counts = await db.get_daily_counts(chat_id, 1)
    today = counts[-1][1] if counts else 0
    yesterday_list = await db.get_daily_counts(chat_id, 2)
    yesterday = yesterday_list[0][1] if len(yesterday_list) > 1 else 0

    mc = await db.chat_member_counts(chat_id, 7)
    today_key = datetime.date.today().strftime("%Y-%m-%d")
    yest_key = (datetime.date.today() - datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    jt, lt = await db.get_join_leave(chat_id, today_key)
    jy, ly = await db.get_join_leave(chat_id, yest_key)

    try:
        members_tg = await bot.get_chat_member_count(chat_id)
    except Exception:
        try:
            chat = await bot.get_chat(chat_id)
            members_tg = chat.member_count
        except Exception:
            members_tg = None
    if members_tg is None:
        members_tg = "—"

    return (
        f"{h.section('СТАТИСТИКА ЧАТА', 'chart')}\n\n"
        f"{h.ce('👥', 'user')} Участников в TG: {h.val(members_tg)}\n"
        f"{h.ce('📈', 'chart')} В базе бота: {h.val(mc['total'])}\n"
        f"{h.ce('🟢', 'check')} Активных (7 дн.): {h.val(mc['active'])}\n"
        f"{h.ce('⚪', 'star')} Неактивных: {h.val(mc['inactive'])}\n\n"
        f"{h.SEP}\n\n"
        f"{h.ce('💬', 'chart')} Сегодня: {h.val(today)} сообщ.\n"
        f"{h.ce('💬', 'chart')} Вчера: {h.val(yesterday)} сообщ.\n\n"
        f"{h.ce('🚪', 'door')} Сегодня +{h.val(jt)} / −{h.val(lt)}\n"
        f"{h.ce('🚪', 'door')} Вчера +{h.val(jy)} / −{h.val(ly)}"
    )
