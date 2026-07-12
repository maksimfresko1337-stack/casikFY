from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from bot.config import config
from bot.utils.callback_owner import with_owner
from bot.utils.inline_btn import ibtn, ibtn_url


def menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="Menu")]],
        resize_keyboard=True,
    )


def sub_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn_url("Перейти в канал", config.channel_url, "📢")],
            [ibtn("Я подписался", "check_sub", "✅")],
        ]
    )


def main_menu_kb(
    *,
    show_free_key: bool = True,
    add_bot_url: str | None = None,
    channel_url: str | None = None,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if add_bot_url:
        rows.append([ibtn_url("Добавить бота в чат", add_bot_url, "🤖")])
    ch = channel_url
    if ch:
        rows.append([ibtn_url("Наш канал", ch, "📢")])
    rows.extend([
        [ibtn("Оставить тикет", "ticket_menu", "🎫")],
        [ibtn("Купить бота/функции", "buy_bot", "💰")],
    ])
    if show_free_key:
        rows.append([ibtn("Бесплатный ключ", "free_key", "🎟")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def buy_bot_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Функции", "funcs", "📋")],
            [ibtn("Назад", "nav:main", "◀️")],
        ]
    )


def panel_open_dm_kb(url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn_url("Открыть в боте", url, "🤖")],
        ]
    )


def moder_where_kb(owner_id: int | None = None) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("В боте (ЛС)", with_owner("mod_where:dm", owner_id), "🤖")],
            [ibtn("В чате", with_owner("mod_where:chat", owner_id), "💬")],
        ]
    )


def _enc_chat(chat_id: int) -> str:
    return str(abs(chat_id))


def stats_chat_kb(chat_id: int | None = None, owner_id: int | None = None) -> InlineKeyboardMarkup:
    suffix = f":{_enc_chat(chat_id)}" if chat_id else ""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("За день", with_owner(f"cstats:day{suffix}", owner_id), "📅")],
            [ibtn("Недельный график", with_owner(f"cstats:week{suffix}", owner_id), "📈")],
            [ibtn("График зашедших", with_owner(f"cstats:join{suffix}", owner_id), "🚪")],
        ]
    )


def ticket_categories_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Вопрос", "tcat:question", "❓")],
            [ibtn("Возврат средств", "tcat:refund", "💰")],
            [ibtn("Замена ключа", "tcat:key", "🔑")],
            [ibtn("Баг", "tcat:bug", "🐛")],
            [ibtn("Улучшение", "tcat:improve", "✨")],
            [ibtn("Назад", "nav:main", "◀️")],
        ]
    )


def question_sub_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Как купить ключ", "tq:buy_key", "🎟")],
            [ibtn("Как скачать чит", "tq:download", "📥")],
            [ibtn("Другой вопрос", "tq:other", "✉️")],
            [ibtn("Назад", "ticket_menu", "◀️")],
        ]
    )


def buy_key_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Через бота", "tq:buy_bot", "🤖")],
            [ibtn("Через админа", "tq:buy_admin", "👤")],
            [ibtn("Назад", "tcat:question", "◀️")],
        ]
    )


def back_main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[ibtn("Назад", "nav:main", "◀️")]]
    )


def back_free_key_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[ibtn("Назад", "nav:free_key", "◀️")]]
    )


def close_ticket_kb(ticket_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Закрыть тикет", f"close_ticket:{ticket_id}", "🔒")]
        ]
    )


def admin_close_ticket_kb(ticket_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("Закрыть тикет", f"admin_close_ticket:{ticket_id}", "🔒")
            ]
        ]
    )


def panel_kb(owner_id: int | None = None) -> InlineKeyboardMarkup:
    from bot.config import config

    rows = [
        [ibtn("Тег пользователя", with_owner("panel:tag", owner_id), "🏷")],
    ]
    if config.commands_url:
        rows.append([ibtn_url("Команды бота", config.commands_url, "📋")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def tag_manage_kb(has_tag: bool, owner_id: int | None = None) -> InlineKeyboardMarkup:
    if has_tag:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn("Изменить", with_owner("tag:edit", owner_id), "✏️")],
                [ibtn("Удалить", with_owner("tag:del", owner_id), "🗑")],
                [ibtn("Назад", with_owner("panel:back", owner_id), "◀️")],
            ]
        )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Поставить", with_owner("tag:set", owner_id), "➕")],
            [ibtn("Назад", with_owner("panel:back", owner_id), "◀️")],
        ]
    )


def amoder_main_kb(
    owner_id: int | None = None,
    *,
    mod_level: int = 6,
    full_access: bool = True,
    is_creator: bool = False,
    disabled: set[str] | None = None,
) -> InlineKeyboardMarkup:
    off = disabled or set()
    rows: list[list[InlineKeyboardButton]] = []
    if full_access:
        if "mods" not in off:
            rows.append([ibtn("Модераторы", with_owner("adm:mods", owner_id), "👥")])
        if "stats" not in off:
            rows.append([ibtn("Статистика", with_owner("adm:stats", owner_id), "📊")])
        if "settings" not in off:
            rows.append([ibtn("Настройки", with_owner("adm:settings", owner_id), "⚙️")])
        if "access" not in off:
            rows.append(
                [ibtn("Настройки доступа", with_owner("set:access", owner_id), "🔒")]
            )
    if is_creator and "games" not in off:
        rows.append(
            [ibtn("Управление играми", with_owner("gadm:menu", owner_id), "🎮")]
        )
    if mod_level >= 5 and "rules" not in off:
        rows.append([ibtn("Правила", with_owner("adm:rules", owner_id), "📜")])
    if mod_level >= 3 and "reports" not in off:
        rows.append([ibtn("Репорты", with_owner("adm:reports", owner_id), "🚨")])
    if not rows:
        rows.append([ibtn("Нет доступных разделов", "noop", "⛔")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def amoder_where_kb(owner_id: int | None = None) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("В боте (ЛС)", with_owner("adm_where:dm", owner_id), "🤖")],
            [ibtn("В чате", with_owner("adm_where:chat", owner_id), "💬")],
        ]
    )


def moder_main_kb(
    owner_id: int | None = None, *, mod_level: int = 1, disabled: set[str] | None = None
) -> InlineKeyboardMarkup:
    off = disabled or set()
    rows: list[list[InlineKeyboardButton]] = []
    if "stats" not in off:
        rows.append([ibtn("Статистика", with_owner("mod:stats", owner_id), "📊")])
    if "cmds" not in off:
        from bot.config import config

        if config.commands_url:
            rows.append([ibtn_url("Команды", config.commands_url, "📋")])
        else:
            rows.append([ibtn("Команды", with_owner("mod:cmds", owner_id), "📋")])
    if mod_level >= 3 and "reports" not in off:
        rows.append([ibtn("Репорты", with_owner("adm:reports", owner_id), "🚨")])
    if not rows:
        rows.append([ibtn("Нет доступных разделов", "noop", "⛔")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def mods_list_kb(mods: list, chat_id: int, owner_id: int | None = None) -> InlineKeyboardMarkup:
    rows = [
        [ibtn("Добавить модератора", with_owner("adm:add_mod", owner_id), "➕")],
    ]
    for m in mods:
        label = m.get("first_name") or str(m["user_id"])
        rows.append(
            [
                InlineKeyboardButton(
                    text=label,
                    callback_data=with_owner(f"adm:mod:{m['user_id']}", owner_id),
                )
            ]
        )
    rows.append([ibtn("Назад", with_owner("adm:back", owner_id), "◀️")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def rules_admin_kb(owner_id: int | None = None) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Установить ссылку", with_owner("adm:rules_link", owner_id), "🔗")],
            [ibtn("Удалить ссылку", with_owner("adm:rules_del", owner_id), "🗑")],
            [ibtn("Назад", with_owner("adm:back", owner_id), "◀️")],
        ]
    )


def settings_kb(owner_id: int | None = None) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Настройки доступа", with_owner("set:access", owner_id), "🔒")],
            [ibtn("Антирейд", with_owner("set:antiraid", owner_id), "🛡")],
            [ibtn("Антиспам", with_owner("set:antispam", owner_id), "🚫")],
            [ibtn("Слова и ссылки", with_owner("set:modscan", owner_id), "🔍")],
            [ibtn("Автоответ", with_owner("set:chatreply", owner_id), "✉️")],
            [ibtn("Автомодерация", with_owner("set:automod", owner_id), "🤖")],
            [ibtn("Мини-игры", with_owner("set:games", owner_id), "🎮")],
            [ibtn("Комментарии канала", with_owner("set:comments", owner_id), "💬")],
            [ibtn("Назад", with_owner("adm:back", owner_id), "◀️")],
        ]
    )


SLOW_DELAY_OPTIONS: list[tuple[str, int]] = [
    ("5 сек", 5),
    ("10 сек", 10),
    ("30 сек", 30),
    ("1 мин", 60),
    ("5 мин", 300),
    ("15 мин", 900),
    ("1 час", 3600),
]

WORD_ACTION_LABELS = {
    "delete": "Удалить",
    "warn": "Варн",
    "mute": "Мут",
}

ANTIRAID_REACTION_LABELS = {
    "mute": "Мут",
    "kick": "Кик",
    "ban": "Бан",
    "captcha": "Капча",
}


def _toggle_label(enabled: bool) -> str:
    # У Telegram inline-кнопок нет API для цвета фона,
    # поэтому имитируем цветовой переключатель иконками.
    return "🟢" if enabled else "🔴"


def _slow_delay_label(seconds: int) -> str:
    for label, val in SLOW_DELAY_OPTIONS:
        if val == seconds:
            return label
    return f"{seconds} сек"


def night_settings_kb(nm: dict, owner_id: int | None = None) -> InlineKeyboardMarkup:
    mode = nm.get("mode", "readonly")
    mode_labels = {
        "readonly": "Только чтение",
        "slow": "Slow mode",
        "text_only": "Только текст",
    }
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text=f"{_toggle_label(nm.get('enabled'))} Вкл/выкл",
                callback_data=with_owner("sn:toggle", owner_id),
            )
        ],
        [
            InlineKeyboardButton(
                text=f"⏰ {nm.get('start', '23:00')}–{nm.get('end', '07:00')}",
                callback_data=with_owner("sn:time", owner_id),
            ),
        ],
        [
            InlineKeyboardButton(
                text=f"🌍 Часовой пояс UTC{nm.get('tz_offset', 3):+d}",
                callback_data=with_owner("sn:tz", owner_id),
            ),
        ],
        [
            InlineKeyboardButton(
                text=f"📋 {mode_labels.get(mode, mode)}",
                callback_data=with_owner("sn:mode", owner_id),
            ),
        ],
        [
            InlineKeyboardButton(
                text=f"🐌 Slow: {_slow_delay_label(nm.get('slow_delay', 30))}",
                callback_data=with_owner("sn:slow", owner_id),
            ),
        ],
        [
            InlineKeyboardButton(
                text=f"{_toggle_label(nm.get('weekend_enabled'))} Выходные",
                callback_data=with_owner("sn:weekend", owner_id),
            ),
        ],
    ]
    if nm.get("weekend_enabled"):
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"⏰ Вых. {nm.get('weekend_start', '00:00')}–{nm.get('weekend_end', '10:00')}",
                    callback_data=with_owner("sn:wtime", owner_id),
                ),
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text=f"{_toggle_label(nm.get('notify', True))} Уведомления в чат",
                callback_data=with_owner("sn:notify", owner_id),
            ),
        ]
    )
    rows.append(
        [ibtn("Назад", with_owner("adm:settings", owner_id), "◀️")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def slow_delay_pick_kb(owner_id: int | None = None) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for label, sec in SLOW_DELAY_OPTIONS:
        row.append(
            InlineKeyboardButton(
                text=label,
                callback_data=with_owner(f"sn:sd:{sec}", owner_id),
            )
        )
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append(
        [ibtn("Назад", with_owner("set:night", owner_id), "◀️")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def antiraid_settings_kb(ar: dict, owner_id: int | None = None) -> InlineKeyboardMarkup:
    reaction = ar.get("reaction", "mute")
    react_lbl = ANTIRAID_REACTION_LABELS.get(reaction, reaction)
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn(
                    f"{_toggle_label(ar.get('enabled'))} Режим",
                    with_owner("sa:toggle", owner_id),
                    "🛡",
                )
            ],
            [
                ibtn(
                    f"Порог: {ar.get('threshold', 10)}",
                    with_owner("sa:threshold", owner_id),
                    "📊",
                ),
                ibtn(
                    f"Окно: {ar.get('window_min', 5)}м",
                    with_owner("sa:window", owner_id),
                    "⏱",
                ),
            ],
            [
                ibtn(
                    f"Реакция: {react_lbl}",
                    with_owner("sa:reaction", owner_id),
                    "⚠️",
                ),
                ibtn(
                    f"Откат: {ar.get('auto_off_min', 30)}м",
                    with_owner("sa:autooff", owner_id),
                    "🔄",
                ),
            ],
            [
                ibtn("Возраст", with_owner("sa:age", owner_id), "👤"),
                ibtn("Аватар", with_owner("sa:avatar", owner_id), "🖼"),
            ],
            [ibtn("Назад", with_owner("adm:settings", owner_id), "◀️")],
        ]
    )


def antispam_settings_kb(asp: dict, owner_id: int | None = None) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn(
                    f"{_toggle_label(asp.get('enabled'))} Режим",
                    with_owner("ss:toggle", owner_id),
                    "🚫",
                )
            ],
            [
                ibtn("Лимит", with_owner("ss:limit", owner_id), "📊"),
                ibtn("Окно", with_owner("ss:window", owner_id), "⏱"),
            ],
            [
                ibtn(
                    f"{_toggle_label(asp.get('dup_check'))} Дубли",
                    with_owner("ss:dup", owner_id),
                    "🔁",
                ),
                ibtn(
                    f"{_toggle_label(asp.get('link_filter'))} Ссылки",
                    with_owner("ss:links", owner_id),
                    "🔗",
                ),
            ],
            [
                ibtn("Warns", with_owner("ss:warns", owner_id), "⚠️"),
                ibtn("Мут", with_owner("ss:mute", owner_id), "🔇"),
            ],
            [ibtn("Назад", with_owner("adm:settings", owner_id), "◀️")],
        ]
    )


def modscan_settings_kb(owner_id: int | None = None) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Запрещённые слова", with_owner("set:words", owner_id), "📝")],
            [ibtn("Назад", with_owner("adm:settings", owner_id), "◀️")],
        ]
    )


def words_settings_kb(bw: dict, owner_id: int | None = None) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"{_toggle_label(bw.get('enabled'))} Режим",
                    callback_data=with_owner("sw:toggle", owner_id),
                )
            ],
            [
                InlineKeyboardButton(text="Слово", callback_data=with_owner("sw:add", owner_id)),
                InlineKeyboardButton(text="Список", callback_data=with_owner("sw:list", owner_id)),
            ],
            [
                InlineKeyboardButton(
                    text=f"Anti-leet {_toggle_label(bw.get('anti_leet', True))}",
                    callback_data=with_owner("sw:leet", owner_id),
                ),
                InlineKeyboardButton(
                    text=f"Действие: {WORD_ACTION_LABELS.get(bw.get('action', 'delete'), 'Удалить')}",
                    callback_data=with_owner("sw:action", owner_id),
                ),
            ],
            [
                InlineKeyboardButton(
                    text=f"Regex {_toggle_label(bw.get('use_regex'))}",
                    callback_data=with_owner("sw:regex", owner_id),
                ),
                InlineKeyboardButton(text="Удалить слово", callback_data=with_owner("sw:del", owner_id)),
            ],
            [ibtn("Назад", with_owner("set:modscan", owner_id), "◀️")],
        ]
    )


def chat_autoreply_kb(cfg: dict, owner_id: int | None = None) -> InlineKeyboardMarkup:
    count = len(cfg.get("triggers") or [])
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"{_toggle_label(cfg.get('enabled'))} Автоответ",
                    callback_data=with_owner("car:toggle", owner_id),
                )
            ],
            [ibtn("Добавить триггер", with_owner("car:add", owner_id), "➕")],
            [ibtn(f"Список ({count})", with_owner("car:list", owner_id), "📋")],
            [ibtn("Назад", with_owner("adm:settings", owner_id), "◀️")],
        ]
    )


def comments_settings_kb(
    cc: dict,
    owner_id: int | None = None,
    *,
    back_callback: str = "adm:settings",
) -> InlineKeyboardMarkup:
    preview = (cc.get("text") or "—")[:40]
    ch_id = cc.get("channel_id") or 0
    ch_label = str(ch_id) if ch_id else "не задан"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"{_toggle_label(cc.get('enabled'))} Автокомментарии",
                    callback_data=with_owner("cc:toggle", owner_id),
                )
            ],
            [
                InlineKeyboardButton(
                    text=f"Канал: {ch_label}",
                    callback_data=with_owner("cc:channel", owner_id),
                )
            ],
            [
                InlineKeyboardButton(
                    text=f"Текст: {preview}",
                    callback_data=with_owner("cc:text", owner_id),
                )
            ],
            [ibtn("Назад", back_callback, "◀️")],
        ]
    )


def access_settings_kb(
    access: dict, page: int, owner_id: int | None = None
) -> InlineKeyboardMarkup:
    from bot.services.access_settings import ACCESS_FEATURES, PAGE_SIZE, merge_access_settings

    merged = merge_access_settings(access)
    total_pages = max(1, (len(ACCESS_FEATURES) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, total_pages - 1))
    start = page * PAGE_SIZE
    chunk = ACCESS_FEATURES[start : start + PAGE_SIZE]
    rows: list[list[InlineKeyboardButton]] = []
    for key, label, _def_lvl, panel in chunk:
        entry = merged.get(key, {})
        lvl = entry.get("min_level", 1)
        enabled = entry.get("enabled", True)
        pnl = entry.get("panel", panel)
        st = "🟢" if enabled else "🔴"
        rows.append([
            ibtn(
                f"{st} {label} · ур.{lvl} · {pnl}",
                with_owner(f"acc:feat:{key}:{page}", owner_id),
                "⚙️",
            )
        ])
    nav = []
    if page > 0:
        nav.append(ibtn("◀", with_owner(f"acc:page:{page - 1}", owner_id), "◀️"))
    if page < total_pages - 1:
        nav.append(ibtn("▶", with_owner(f"acc:page:{page + 1}", owner_id), "▶️"))
    if nav:
        rows.append(nav)
    rows.append([ibtn("Назад", with_owner("adm:settings", owner_id), "◀️")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def access_feature_kb(
    key: str, entry: dict, page: int, owner_id: int | None = None
) -> InlineKeyboardMarkup:
    lvl = int(entry.get("min_level", 1))
    panel = entry.get("panel", "both")
    enabled = entry.get("enabled", True)
    rows: list[list[InlineKeyboardButton]] = [
        [ibtn(f"Уровень: {lvl}", with_owner(f"acc:lvl:{key}:{page}", owner_id), "➕")],
        [ibtn(f"Панель: {panel}", with_owner(f"acc:panel:{key}:{page}", owner_id), "📋")],
        [
            ibtn(
                "Вкл" if not enabled else "Выкл",
                with_owner(f"acc:toggle:{key}:{page}", owner_id),
                "✅" if enabled else "❌",
            )
        ],
    ]
    if key == "mods":
        rows.append(
            [ibtn("Список модераторов", with_owner("adm:mods", owner_id), "👥")]
        )
    rows.append([ibtn("Назад", with_owner(f"acc:page:{page}", owner_id), "◀️")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def awards_manage_kb(awards: list, chat_id: int, user_id: int) -> InlineKeyboardMarkup:
    rows = []
    for i, a in enumerate(awards):
        rows.append(
            [
                InlineKeyboardButton(
                    text=a[:18],
                    callback_data=f"awd:edit:{chat_id}:{user_id}:{i}",
                ),
                InlineKeyboardButton(
                    text="🗑",
                    callback_data=f"awd:del:{chat_id}:{user_id}:{i}",
                ),
            ]
        )
    if not rows:
        rows = [[InlineKeyboardButton(text="Нет наград", callback_data="noop")]]
    return InlineKeyboardMarkup(inline_keyboard=rows)


MODE_LABELS = {
    "always": "Всегда",
    "night": "Только ночью",
}

MUTE_CYCLE = [15, 30, 60]


def automod_settings_kb(am: dict, owner_id: int | None = None) -> InlineKeyboardMarkup:
    mode = am.get("mode", "always")
    mute_min = am.get("spam_mute_minutes", 30)
    notify_on = am.get("notify", True)
    ai_on = am.get("ai_enabled", True)
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text=f"{_toggle_label(am.get('enabled'))} Вкл/выкл",
                callback_data=with_owner("am:toggle", owner_id),
            )
        ],
        [
            InlineKeyboardButton(
                text=f"🌓 Режим: {MODE_LABELS.get(mode, mode)}",
                callback_data=with_owner("am:mode", owner_id),
            )
        ],
        [
            InlineKeyboardButton(
                text=f"{'🟢' if ai_on else '🔴'} ИИ-проверка",
                callback_data=with_owner("am:ai", owner_id),
            )
        ],
        [
            InlineKeyboardButton(
                text=f"{'🟢' if notify_on else '🔴'} Уведомления",
                callback_data=with_owner("am:notify", owner_id),
            )
        ],
        [
            InlineKeyboardButton(
                text=f"🔇 Мут спама: {mute_min} мин",
                callback_data=with_owner("am:mute", owner_id),
            )
        ],
        [
            ibtn("Назад", with_owner("adm:settings", owner_id), "◀️")
        ],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def games_settings_kb(games: dict, owner_id: int | None = None) -> InlineKeyboardMarkup:
    lin_on = games.get("lin_enabled", True)
    work_on = games.get("work_enabled", True)
    autodel = games.get("work_autodelete", True)
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"{'✅' if lin_on else '❌'} Лин",
                    callback_data=with_owner("sg:lin", owner_id),
                ),
                InlineKeyboardButton(
                    text=f"{'✅' if work_on else '❌'} Р",
                    callback_data=with_owner("sg:work", owner_id),
                ),
            ],
            [
                ibtn(
                    f"{'✅' if autodel else '❌'} Автоудаление Р (1ч)",
                    with_owner("sg:autodel", owner_id),
                    "🗑",
                )
            ],
            [
                ibtn("Обе выкл", with_owner("sg:both_off", owner_id), "🚫"),
                ibtn("Обе вкл", with_owner("sg:both_on", owner_id), "✅"),
            ],
            [ibtn("Назад", with_owner("adm:settings", owner_id), "◀️")],
        ]
    )


def game_admin_main_kb(owner_id: int | None = None) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Управление Лин", with_owner("gadm:lin", owner_id), "🍾")],
            [ibtn("Управление Р", with_owner("gadm:work", owner_id), "💼")],
            [ibtn("Назад", with_owner("adm:back", owner_id), "◀️")],
        ]
    )


def game_lin_admin_kb(owner_id: int | None = None) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Снять КД у всех", with_owner("gadm:lin_cd_all", owner_id), "⏱")],
            [ibtn("Снять КД по тегу", with_owner("gadm:lin_cd_user", owner_id), "⏱")],
            [ibtn("Создать промокод", with_owner("gadm:lin_promo", owner_id), "🎟")],
            [ibtn("Список промокодов", with_owner("gadm:lin_promo:list", owner_id), "📋")],
            [ibtn("Название игры", with_owner("gadm:lin_name", owner_id), "✏️")],
            [ibtn("Назад", with_owner("gadm:menu", owner_id), "◀️")],
        ]
    )


def game_work_admin_kb(owner_id: int | None = None) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Снять КД ограбления у всех", with_owner("gadm:work_cd_all", owner_id), "⏱")],
            [ibtn("Снять КД по тегу", with_owner("gadm:work_cd_user", owner_id), "⏱")],
            [ibtn("Пополнить казну", with_owner("gadm:work_treasury", owner_id), "🏛")],
            [ibtn("Создать промокод", with_owner("gadm:work_promo", owner_id), "🎟")],
            [ibtn("Список промокодов", with_owner("gadm:work_promo:list", owner_id), "📋")],
            [ibtn("Назад", with_owner("gadm:menu", owner_id), "◀️")],
        ]
    )


def free_key_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="1 вариант — видео", callback_data="fk:v1")],
            [InlineKeyboardButton(text="2 вариант — реф. ссылка", callback_data="fk:v2")],
            [ibtn("Назад", "nav:main", "◀️")],
        ]
    )


def new_chat_welcome_kb(bot_username: str) -> InlineKeyboardMarkup:
    from bot.services.panel_links import effective_channel_url

    rows: list[list[InlineKeyboardButton]] = []
    ch = effective_channel_url()
    if ch:
        rows.append([ibtn_url("Наш канал", ch, "📢")])
    if bot_username:
        rows.append(
            [ibtn_url("Открыть бота", f"https://t.me/{bot_username}", "🤖")]
        )
    rows.append([ibtn("Функции бота", "show_bot_functions", "📋")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
