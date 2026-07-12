import logging
from datetime import datetime

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from bot import db_admin as dba
from bot.services.post_publish import publish_post

log = logging.getLogger(__name__)
_scheduler: AsyncIOScheduler | None = None


def get_scheduler() -> AsyncIOScheduler:
    global _scheduler
    if _scheduler is None:
        _scheduler = AsyncIOScheduler()
    return _scheduler


async def publish_scheduled_post(post_id: int, bot: Bot) -> None:
    post = await dba.get_post(post_id)
    if not post or post["status"] != "scheduled":
        return
    try:
        msg_id = await publish_post(bot, post)
        await dba.update_post(
            post_id,
            status="published",
            message_id=msg_id,
            published_at=datetime.utcnow().timestamp(),
        )
    except Exception as e:
        log.exception("publish post %s: %s", post_id, e)
        await dba.update_post(post_id, status="failed")


def schedule_post(post_id: int, run_at: datetime, bot: Bot) -> None:
    sched = get_scheduler()
    sched.add_job(
        publish_scheduled_post,
        "date",
        run_date=run_at,
        args=[post_id, bot],
        id=f"post_{post_id}",
        replace_existing=True,
    )


def cancel_post_job(post_id: int) -> None:
    try:
        get_scheduler().remove_job(f"post_{post_id}")
    except Exception:
        pass


def start_scheduler() -> None:
    sched = get_scheduler()
    if not sched.running:
        sched.start()


async def restore_scheduled_jobs(bot: Bot) -> None:
    for p in await dba.list_scheduled_posts():
        if p.get("scheduled_at"):
            run_at = datetime.utcfromtimestamp(p["scheduled_at"])
            if run_at > datetime.utcnow():
                schedule_post(p["id"], run_at, bot)
