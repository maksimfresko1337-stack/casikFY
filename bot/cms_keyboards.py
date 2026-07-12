from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.utils.inline_btn import ibtn, ibtn_url


def bot_admin_main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Мониторинг", "badm:stats", "📊")],
            [ibtn("Управление контентом", "badm:cat:cms", "📢")],
            [ibtn("Пользователи", "badm:cat:users", "👤")],
            [ibtn("Настройки бота", "badm:cat:settings", "⚙️")],
        ]
    )


def bot_admin_cms_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Каналы", "badm:channels", "📢")],
            [ibtn("Рассылка", "badm:broadcast", "📣")],
            [ibtn("В панель", "badm:home", "◀️")],
        ]
    )


def bot_admin_users_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Пользователи чатов", "badm:users", "👤")],
            [ibtn("Текст Iris", "badm:iris", "ℹ️")],
            [ibtn("Управление играми", "badm:game_mgmt", "🎮")],
            [ibtn("В панель", "badm:home", "◀️")],
        ]
    )


def bot_admin_settings_kb(
    auto_approve: bool,
    access_requests_enabled: bool,
) -> InlineKeyboardMarkup:
    if auto_approve:
        auto_btn = ibtn("Выключить открытый доступ", "badm:toggle_auto_approve", "🌐")
    else:
        auto_btn = ibtn("Включить открытый доступ", "badm:toggle_auto_approve", "🌐")
    if access_requests_enabled:
        req_btn = ibtn("Отключить заявки в чатах", "badm:toggle_access_requests", "🔒")
    else:
        req_btn = ibtn("Включить заявки в чатах", "badm:toggle_access_requests", "🔓")
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [auto_btn],
            [req_btn],
            [ibtn("Часовой пояс", "badm:timezone", "🌍")],
            [ibtn("Тест ИИ", "badm:test_ai", "🧪")],
            [ibtn("Функции панелей", "badm:features", "🎛")],
            [ibtn("Ссылка: Бесплатный ключ", "badm:freekey_link", "🔗")],
            [ibtn("В панель", "badm:home", "◀️")],
        ]
    )


def bot_admin_features_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Панель /panel", "badm:ff:panel", "📋")],
            [ibtn("Панель /moder", "badm:ff:moder", "🛡")],
            [ibtn("Панель /amoder", "badm:ff:amoder", "🛠")],
            [ibtn("Назад", "badm:cat:settings", "◀️")],
        ]
    )


def bot_admin_feature_cat_kb(category: str, items: dict[str, str], states: dict[str, bool]) -> InlineKeyboardMarkup:
    rows: list[list] = []
    cat_on = states.get("__cat__", True)
    rows.append([
        ibtn(
            f"{'🟢' if cat_on else '🔴'} Вся категория",
            f"badm:ff:cat_toggle:{category}",
            "🎛",
        )
    ])
    for key, label in items.items():
        on = states.get(key, True) and cat_on
        rows.append([
            ibtn(f"{'🟢' if on else '🔴'} {label}", f"badm:ff:item:{category}:{key}", "⚙️")
        ])
    rows.append([ibtn("Назад", "badm:features", "◀️")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_users_chats_kb(chat_ids: list[int], titles: dict[int, str]) -> InlineKeyboardMarkup:
    rows = [[ibtn("Все чаты (поиск)", "badm:usr_all_chats", "🔍")]]
    for cid in chat_ids:
        label = (titles.get(cid) or f"Чат {cid}")[:40]
        rows.append([ibtn(label, f"badm:usr_chat:{cid}", "💬")])
    rows.append([ibtn("В панель", "badm:home", "◀️")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_user_detail_kb(chat_id: int, user_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn(
                    "Дата в этом чате",
                    f"badm:usr_fs:{chat_id}:{user_id}",
                    "📅",
                )
            ],
            [ibtn("Дата во всех чатах", f"badm:usr_fs_all:{user_id}", "📅")],
            [
                ibtn(
                    "Прибавить сообщения",
                    f"badm:usr_msgs:{chat_id}:{user_id}",
                    "📊",
                )
            ],
            [ibtn("Другой пользователь", f"badm:usr_chat:{chat_id}", "👤")],
            [ibtn("К чатам", "badm:users", "◀️")],
        ]
    )


def iris_settings_kb(enabled: bool) -> InlineKeyboardMarkup:
    on = "✅" if enabled else "❌"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn(f"{on} Показывать в «Кто я/ты»", "badm:iris_toggle", "🔔")],
            [ibtn("Изменить текст", "badm:iris_edit", "✏️")],
            [ibtn("Сбросить по умолчанию", "badm:iris_reset", "🔄")],
            [ibtn("В панель", "badm:home", "◀️")],
        ]
    )


def bot_admin_stats_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("Обновить", "badm:stats", "🔄"),
                ibtn("Тикеты", "badm:stats:tickets", "🎫"),
            ],
            [
                ibtn("Контент", "badm:stats:cms", "📝"),
                ibtn("Чаты", "badm:stats:chats", "💬"),
            ],
            [ibtn("Мини-игры", "badm:stats:games", "🎮")],
            [ibtn("В панель", "badm:home", "◀️")],
        ]
    )


def bot_admin_back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[ibtn("В панель", "badm:home", "◀️")]]
    )


def channels_list_kb(channels: list[dict]) -> InlineKeyboardMarkup:
    rows = []
    for ch in channels:
        title = (ch.get("title") or "Канал")[:36]
        rows.append(
            [
                ibtn(title, f"channel:{ch['channel_id']}", "📢"),
            ]
        )
    rows.append(
        [
            ibtn("Добавить", "badm:ch_add", "➕"),
            ibtn("Контент", "badm:ch_settings", "⚙️"),
        ]
    )
    rows.append([ibtn("Назад", "badm:home", "◀️")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def channel_panel_list_kb(channels: list[dict]) -> InlineKeyboardMarkup:
    rows = []
    for ch in channels:
        title = (ch.get("title") or "Канал")[:36]
        rows.append([ibtn(title, f"chpanel:open:{ch['channel_id']}", "📢")])
    rows.append([ibtn("Добавить", "chpanel:ch_add", "➕")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def channel_menu_kb(channel_id: int) -> InlineKeyboardMarkup:
    cid = channel_id
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("Пост", f"post:new:{cid}", "✍️"),
                ibtn("Розыгрыш", f"gw:new:{cid}", "🎁"),
            ],
            [
                ibtn("План", f"post:sched:{cid}", "📅"),
                ibtn("Стата", f"channel:stats:{cid}", "📊"),
            ],
            [ibtn("Настройки", f"channel:set:{cid}", "⚙️")],
            [ibtn("Каналы", "badm:channels", "◀️")],
        ]
    )


def _toggle_on(enabled: bool) -> str:
    return "✅" if enabled else "⬜"


def channel_settings_kb(channel_id: int, settings: dict) -> InlineKeyboardMarkup:
    auto = settings.get("auto_approve_requests", False)
    cap = settings.get("captcha_enabled", False)
    auto_label = "Автозаявки: вкл" if auto else "Автозаявки: выкл"
    cap_label = "Капча: вкл" if cap else "Капча: выкл"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn(
                    auto_label,
                    f"channel:toggle:auto:{channel_id}",
                    "✅" if auto else "⚪",
                )
            ],
            [
                ibtn(
                    cap_label,
                    f"channel:toggle:cap:{channel_id}",
                    "🔐" if cap else "⚪",
                )
            ],
            [
                ibtn(
                    "Обновить подписчиков",
                    f"channel:refresh:{channel_id}",
                    "🔄",
                )
            ],
            [ibtn("Меню канала", f"channel:{channel_id}", "◀️")],
        ]
    )


def post_buttons_menu_kb(post_id: int) -> InlineKeyboardMarkup:
    pid = post_id
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("URL", f"post:bt:url:{pid}", "🔗"),
                ibtn("Ответ бота", f"post:bt:bot:{pid}", "🤖"),
            ],
            [
                ibtn("Счётчик", f"post:bt:cnt:{pid}", "🔢"),
                ibtn("Лайк/диз", f"post:bt:react:{pid}", "👍"),
            ],
            [ibtn("Назад", f"post:preview:{pid}", "◀️")],
        ]
    )


def post_preview_kb(post_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("Медиа", f"post:media:{post_id}", "🖼"),
                ibtn("Кнопки", f"post:btn:{post_id}", "🔘"),
            ],
            [
                ibtn("В канал", f"post:pub:{post_id}", "📤"),
                ibtn("План", f"post:sched_pick:{post_id}", "🕐"),
            ],
            [
                ibtn("Синтаксис {ID}", "post:help_premium", "❗"),
                ibtn("Отмена", f"post:cancel:{post_id}", "❌"),
            ],
        ]
    )


def post_media_type_kb(post_id: int) -> InlineKeyboardMarkup:
    pid = post_id
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("Фото", f"post:mt:photo:{pid}", "🖼"),
                ibtn("Видео", f"post:mt:video:{pid}", "🎬"),
            ],
            [
                ibtn("GIF", f"post:mt:animation:{pid}", "🎞"),
                ibtn("Без медиа", f"post:mt:none:{pid}", "⏭"),
            ],
            [ibtn("Назад", f"post:preview:{pid}", "◀️")],
        ]
    )


def schedule_quick_kb(post_id: int) -> InlineKeyboardMarkup:
    pid = post_id
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("1 ч", f"post:sq:1h:{pid}", "🕐"),
                ibtn("3 ч", f"post:sq:3h:{pid}", "🕐"),
                ibtn("6 ч", f"post:sq:6h:{pid}", "🕐"),
            ],
            [ibtn("Своя дата", f"post:sched_custom:{pid}", "📅")],
            [ibtn("Назад", f"post:preview:{pid}", "◀️")],
        ]
    )


def giveaway_editor_kb(gid: int, gw: dict) -> InlineKeyboardMarkup:
    sub = "✅" if gw.get("require_subscription") else "⬜"
    prem = "✅" if gw.get("require_premium") else "⬜"
    wc = gw.get("winner_count", 1)
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn(f"Победители · {wc}", f"gw:set:wc:{gid}", "🏆"),
                ibtn("Время", f"gw:set:time:{gid}", "⏰"),
            ],
            [
                ibtn(f"Подписка {sub}", f"gw:toggle:sub:{gid}", "📢"),
                ibtn(f"Премиум {prem}", f"gw:toggle:prem:{gid}", "⭐"),
            ],
            [
                ibtn("Призы", f"gw:set:prizes:{gid}", "🎁"),
                ibtn("Текст", f"gw:edit:text:{gid}", "✏️"),
            ],
            [
                ibtn("В канал", f"gw:pub:{gid}", "📤"),
                ibtn("Отмена", f"gw:cancel:{gid}", "❌"),
            ],
        ]
    )


def giveaway_preview_kb(gid: int) -> InlineKeyboardMarkup:
    return giveaway_editor_kb(gid, {"winner_count": 1})


def giveaway_claim_kb(gid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("🎁 Получить приз", f"gw_claim:{gid}", "🎁")],
        ]
    )


def broadcast_target_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("Пользователи бота", "badm:bc_target:bot", "👤"),
                ibtn("Чаты", "badm:bc_target:chats", "💬"),
            ],
            [ibtn("Отмена", "badm:bc_cancel", "◀️")],
        ]
    )


def join_giveaway_kb(
    giveaway_id: int,
    count: int,
    channel_url: str | None = None,
) -> InlineKeyboardMarkup:
    rows = [
        [
            ibtn(
                f"Участвовать · {count}",
                f"join_gw:{giveaway_id}",
                "🎉",
            )
        ]
    ]
    if channel_url:
        rows.append([ibtn_url("Подписаться", channel_url, "📢")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def broadcast_confirm_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("Отправить", "badm:bc_send", "✅"),
                ibtn("Отмена", "badm:bc_cancel", "❌"),
            ],
        ]
    )


def free_key_v1_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Взять ссылку", "fk:get_link", "🔗")],
            [ibtn("Назад", "nav:free_key", "◀️")],
        ]
    )
