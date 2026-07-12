import aiohttp
import asyncio
import atexit
import hashlib
import logging
import os
import tempfile
from aiohttp import ClientTimeout, TCPConnector
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramNetworkError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats, BotCommandScopeDefault, MenuButtonDefault

from bot.config import config
from bot.database import init_db
from bot.handlers import (
    channel_admin,
    amoder,
    awards,
    admin_users,
    bot_admin,
    business,
    callbacks,
    channels_cms,
    chat,
    cms_interactions,
    giveaways_cms,
    mod_commands,
    mod_requests,
    moder,
    panel,
    posts_cms,
    settings_admin,
    start,
    tickets,
    work_game,
    game_admin,
)
from bot.services.cms_scheduler import restore_scheduled_jobs, start_scheduler
from bot.services.confirm_service import confirm_router
from bot.middlewares.chat_db import ChatDbMiddleware, MessageTrackMiddleware
from bot.middlewares.chat_filter import AllowedChatsMiddleware
from bot.middlewares.subscription import SubscriptionMiddleware
from bot.services.scheduler import run_scheduler
from bot.db_pool import close_all

logging.basicConfig(level=logging.INFO)


def _instance_lock_path(token: str) -> Path:
    digest = hashlib.sha256(token.encode()).hexdigest()[:16]
    return Path(tempfile.gettempdir()) / f"helper-bot-{digest}.lock"


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def ensure_single_instance(token: str) -> None:
    """Не даёт запустить второй polling с тем же BOT_TOKEN."""
    lock_path = _instance_lock_path(token)
    if lock_path.exists():
        try:
            old_pid = int(lock_path.read_text(encoding="utf-8").strip())
            if _pid_alive(old_pid) and old_pid != os.getpid():
                raise SystemExit(
                    f"Бот уже запущен (PID {old_pid}). "
                    "Остановите другой экземпляр с этим BOT_TOKEN."
                )
        except ValueError:
            pass
    lock_path.write_text(str(os.getpid()), encoding="utf-8")

    def _cleanup() -> None:
        try:
            if (
                lock_path.exists()
                and lock_path.read_text(encoding="utf-8").strip() == str(os.getpid())
            ):
                lock_path.unlink()
        except OSError:
            pass

    atexit.register(_cleanup)


async def main() -> None:
    if not config.token:
        raise SystemExit("Укажите BOT_TOKEN в .env")

    ensure_single_instance(config.token)

    await init_db()

    connector = TCPConnector(
        limit=100,
        ttl_dns_cache=300,
        enable_cleanup_closed=False,
    )
    timeout = ClientTimeout(
        total=30,
        connect=10,
        sock_read=30,
        sock_connect=10,
    )
    session = aiohttp.ClientSession(connector=connector, timeout=timeout)

    bot = Bot(
        token=config.token,
        http_session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    for scope in (
        BotCommandScopeDefault(),
        BotCommandScopeAllPrivateChats(),
        BotCommandScopeAllGroupChats(),
    ):
        try:
            await bot.delete_my_commands(scope=scope)
        except Exception:
            pass
    try:
        await bot.set_chat_menu_button(menu_button=MenuButtonDefault())
    except Exception:
        pass

    dp = Dispatcher(storage=MemoryStorage())

    dp.message.middleware(SubscriptionMiddleware())
    dp.message.middleware(AllowedChatsMiddleware())
    dp.message.middleware(ChatDbMiddleware())
    dp.message.middleware(MessageTrackMiddleware())
    dp.callback_query.middleware(SubscriptionMiddleware())
    dp.callback_query.middleware(ChatDbMiddleware())

    dp.include_router(cms_interactions.router)
    dp.include_router(giveaways_cms.router)
    dp.include_router(bot_admin.router)
    dp.include_router(admin_users.router)
    dp.include_router(channels_cms.router)
    dp.include_router(channel_admin.router)
    dp.include_router(posts_cms.router)
    dp.include_router(business.router)
    dp.include_router(start.router)
    dp.include_router(callbacks.router)
    dp.include_router(panel.router)
    dp.include_router(settings_admin.router)
    dp.include_router(game_admin.router)
    dp.include_router(confirm_router)
    dp.include_router(work_game.router)
    dp.include_router(amoder.router)
    dp.include_router(moder.router)
    dp.include_router(awards.router)
    dp.include_router(mod_requests.router)
    dp.include_router(mod_commands.router)
    dp.include_router(tickets.router)
    dp.include_router(chat.router)

    asyncio.create_task(run_scheduler(bot))
    start_scheduler()
    await restore_scheduled_jobs(bot)

    max_poll_retries = 5
    poll_retry_delay = 1.0

    try:
        for attempt in range(max_poll_retries):
            try:
                await bot.delete_webhook(drop_pending_updates=True)
                await dp.start_polling(bot)
                break
            except (TelegramNetworkError, asyncio.TimeoutError) as exc:
                if attempt < max_poll_retries - 1:
                    backoff = poll_retry_delay * (2 ** attempt)
                    logging.getLogger(__name__).warning(
                        "Polling failed (attempt %d/%d): %s. Retrying in %.1fs...",
                        attempt + 1,
                        max_poll_retries,
                        exc,
                        backoff,
                    )
                    await asyncio.sleep(backoff)
                else:
                    raise
    finally:
        await close_all()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
