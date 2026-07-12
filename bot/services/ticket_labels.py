"""Человекочитаемые названия категорий тикетов."""

CATEGORY_LABELS = {
    "question": "Вопрос",
    "refund": "Возврат средств",
    "key": "Замена ключа",
    "bug": "Баг",
    "improve": "Улучшение",
    "other": "Другое",
}

SUBCATEGORY_LABELS = {
    "buy_key": "Как купить ключ",
    "download": "Как скачать чит",
    "other": "Другой вопрос",
    "buy_bot": "Купить бота",
    "buy_admin": "Через админа",
}


def format_ticket_category(category: str, subcategory: str | None = None) -> str:
    cat = CATEGORY_LABELS.get(category, category)
    if not subcategory:
        return cat
    sub = SUBCATEGORY_LABELS.get(subcategory, subcategory)
    return f"{cat} / {sub}"
