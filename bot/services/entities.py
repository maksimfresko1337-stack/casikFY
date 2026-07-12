from aiogram.enums import MessageEntityType
from aiogram.types import MessageEntity


def entities_to_json(entities) -> list:
    if not entities:
        return []
    out = []
    for ent in entities:
        d = ent.model_dump(exclude_none=True)
        t = d.get("type")
        if hasattr(t, "value"):
            d["type"] = t.value
        elif isinstance(t, str) and t.startswith("MessageEntityType."):
            d["type"] = t.split(".", 1)[-1]
        if d.get("type") == "custom_emoji" and "custom_emoji_id" in d:
            d["custom_emoji_id"] = str(d["custom_emoji_id"])
        out.append(d)
    return out


def entities_from_json(data: list) -> list[MessageEntity] | None:
    if not data:
        return None
    result: list[MessageEntity] = []
    for raw in data:
        d = dict(raw)
        t = d.get("type")
        if isinstance(t, str):
            try:
                d["type"] = MessageEntityType(t)
            except ValueError:
                pass
        tval = d.get("type")
        if isinstance(tval, MessageEntityType):
            tval = tval.value
        if tval == "custom_emoji" and "custom_emoji_id" in d:
            d["custom_emoji_id"] = str(d["custom_emoji_id"])
        result.append(MessageEntity(**d))
    return result
