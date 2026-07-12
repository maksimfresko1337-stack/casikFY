"""Кэш business-сообщений для уведомлений об удалении."""

from collections import OrderedDict

_MAX = 8000
_cache: OrderedDict[tuple[str, int, int], dict] = OrderedDict()


def _extract_media(message: object) -> dict:
    sticker = getattr(message, "sticker", None)
    if sticker:
        return {"media_type": "sticker", "file_id": sticker.file_id}

    animation = getattr(message, "animation", None)
    if animation:
        return {
            "media_type": "animation",
            "file_id": animation.file_id,
            "mime_type": getattr(animation, "mime_type", None),
        }

    video = getattr(message, "video", None)
    if video:
        return {"media_type": "video", "file_id": video.file_id}

    photos = getattr(message, "photo", None)
    if photos:
        return {"media_type": "photo", "file_id": photos[-1].file_id}

    document = getattr(message, "document", None)
    if document:
        return {
            "media_type": "document",
            "file_id": document.file_id,
            "mime_type": getattr(document, "mime_type", None),
        }

    voice = getattr(message, "voice", None)
    if voice:
        return {"media_type": "voice", "file_id": voice.file_id}

    video_note = getattr(message, "video_note", None)
    if video_note:
        return {"media_type": "video_note", "file_id": video_note.file_id}

    return {"media_type": "text"}


def remember(connection_id: str, chat_id: int, message: object) -> None:
    mid = message.message_id
    key = (connection_id, chat_id, mid)
    text = (getattr(message, "text", None) or getattr(message, "caption", None) or "")
    media = _extract_media(message)
    _cache[key] = {
        "text": text[:2000],
        "from_id": message.from_user.id if message.from_user else None,
        "from_name": (
            message.from_user.first_name if message.from_user else "?"
        ),
        **media,
    }
    _cache.move_to_end(key)
    while len(_cache) > _MAX:
        _cache.popitem(last=False)


def pop_many(connection_id: str, chat_id: int, message_ids: list[int]) -> list[dict]:
    out = []
    for mid in message_ids:
        key = (connection_id, chat_id, mid)
        item = _cache.pop(key, None)
        if item:
            out.append({"id": mid, **item})
    return out
