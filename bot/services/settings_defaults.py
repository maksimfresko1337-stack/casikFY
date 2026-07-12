"""Default chat protection settings."""


def default_settings() -> dict:
    return {
        "antiraid": {
            "enabled": False,
            "threshold": 10,
            "window_min": 5,
            "reaction": "mute",
            "min_account_days": 3,
            "require_avatar": False,
            "auto_off_min": 30,
            "raid_until": 0,
            "join_timestamps": [],
        },
        "antispam": {
            "enabled": False,
            "limit": 8,
            "window": 10,
            "dup_check": True,
            "link_filter": False,
            "whitelist": ["t.me", "telegram.org", "youtu.be", "youtube.com"],
            "warn_limit": 3,
            "mute_minutes": 60,
        },
        "banned_words": {
            "enabled": False,
            "words": [],
            "categories": {
                "мат": {"words": [], "action": "delete"},
                "реклама": {"words": [], "action": "warn"},
                "политика": {"words": [], "action": "delete"},
            },
            "anti_leet": True,
            "use_regex": False,
            "silent": True,
            "action": "delete",
        },
        "automod": {
            "enabled": False,
            "mode": "always",
            "notify": True,
            "ai_enabled": True,
            "mats_action": "delete",
            "links_action": "delete",
            "spam_limit": 8,
            "spam_window": 5,
            "spam_mute_minutes": 30,
        },
        "games": {
            "lin_enabled": True,
            "work_enabled": True,
            "work_autodelete": True,
            "lin_game_name": "",
            "lin_promocodes": {},
            "work_promocodes": {},
        },
        "rules": {
            "url": "",
        },
        "channel_comments": {
            "enabled": False,
            "channel_id": 0,
            "text": "",
            "entities": [],
        },
        "access": {},
        "chat_autoreply": {
            "enabled": False,
            "triggers": [],
            "rate_limit_per_min": 10,
        },
    }


def merge_settings(saved: dict) -> dict:
    base = default_settings()
    for key, val in saved.items():
        if isinstance(val, dict) and isinstance(base.get(key), dict):
            base[key].update(val)
        else:
            base[key] = val
    return base
