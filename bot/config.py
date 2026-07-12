import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Config:
    token: str = field(default_factory=lambda: os.getenv("BOT_TOKEN", ""))
    channel_id: int = int(os.getenv("CHANNEL_ID", "-1002631923148"))
    channel_url: str = os.getenv("CHANNEL_URL", "https://t.me/+placeholder")
    ticket_group_id: int = int(os.getenv("TICKET_GROUP_ID", "-1003959339629"))
    allowed_chat_ids: tuple[int, ...] = tuple(
        int(x.strip())
        for x in os.getenv(
            "ALLOWED_CHAT_IDS", "-1002868629404,-1002459850215"
        ).split(",")
        if x.strip()
    )
    owner_username: str = os.getenv("OWNER_USERNAME", "FreskoWIN").lstrip("@")
    bot_username: str = os.getenv("BOT_USERNAME", "").lstrip("@")
    bot_admin_ids: tuple[int, ...] = tuple(
        int(x.strip())
        for x in os.getenv("BOT_ADMIN_IDS", "1708345481").split(",")
        if x.strip()
    )
    comments_chat_id: int = int(os.getenv("COMMENTS_CHAT_ID", "-1002459850215"))
    comments_channel_id: int = int(
        os.getenv("COMMENTS_CHANNEL_ID", "-1002631923148")
    )
    dm_reminder_chat_id: int = int(
        os.getenv("DM_REMINDER_CHAT_ID", "-1002459850215")
    )
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    openrouter_api_key: str = os.getenv("OPENROUTER_API_KEY", "")
    ai_provider: str = os.getenv("AI_PROVIDER", "auto")
    ai_moderation_enabled: bool = os.getenv("AI_MODERATION_ENABLED", "0") == "1"
    auto_approve_chats: bool = os.getenv("AUTO_APPROVE_CHATS", "0") == "1"
    nft_api_base_url: str = os.getenv(
        "NFT_API_BASE_URL", "https://api.marketapp.ws"
    ).rstrip("/")
    nft_api_key: str = os.getenv("NFT_API_KEY", "")
    gram_rate_api: str = os.getenv("GRAM_RATE_API", "coingecko")
    commands_url: str = os.getenv(
        "COMMANDS_URL", "https://example.com/bot-commands"
    )
    add_bot_url: str = os.getenv("ADD_BOT_URL", "")

    sub_text: str = (
        "Привет, подпишись на мой канал чтобы получить доступ к боту"
    )
    welcome_text: str = (
        "Привет, это бот для помощи. Оставить свою заявку можно ниже!"
    )
    wrong_chat_text: str = "⏳ Бот ждёт одобрения для этого чата."


config = Config()
