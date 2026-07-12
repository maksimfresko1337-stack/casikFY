"""Full admin settings UI (/amoder → Настройки)."""

import time
import uuid

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot import database as db
from bot.keyboards import (
    access_feature_kb,
    access_settings_kb,
    antiraid_settings_kb,
    antispam_settings_kb,
    automod_settings_kb,
    comments_settings_kb,
    chat_autoreply_kb,
    games_settings_kb,
    settings_kb,
    words_settings_kb,
)
from bot.services.entities import entities_to_json
from bot.utils.callback_owner import ensure_callback_owner, with_owner
from bot.utils.fsm_context import clear_input_state
from bot.emoji_registry import e

router = Router()


class SetStates(StatesGroup):
    input_value = State()
    input_word = State()
    input_word_del = State()
    input_comment_text = State()
    chatreply_word = State()
    chatreply_text = State()
    chatreply_del = State()


async def _chat_id(state: FSMContext) -> int | None:
    return (await state.get_data()).get("admin_chat_id")


async def _save_section(state: FSMContext, section: str, data: dict) -> int:
    chat_id = await _chat_id(state)
    if not chat_id:
        return 0
    settings = await db.get_settings(chat_id)
    settings[section] = data
    await db.save_settings(chat_id, settings)
    return chat_id


@router.callback_query(F.data.startswith("adm:settings"))
async def adm_settings_menu(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    from bot.services.mod_levels import can_open_amoder_full

    data = await state.get_data()
    chat_id = data.get("admin_chat_id")
    if chat_id and not await can_open_amoder_full(c.bot, chat_id, c.from_user.id):
        await c.answer("Настройки — только владелец чата.", show_alert=True)
        return
    await c.message.edit_text(
        "Настройки защиты и автоматизации.\nВыберите модуль:",
        reply_markup=settings_kb(c.from_user.id),
    )
    await c.answer()


@router.callback_query(F.data.startswith("set:antiraid"))
async def set_antiraid(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = await _chat_id(state)
    if not chat_id:
        await c.answer("Нет чата.", show_alert=True)
        return
    ar = (await db.get_settings(chat_id))["antiraid"]
    react = ar.get("reaction", "mute")
    text = (
        f"{e('🛡')} <b>Антирейд</b> — {'вкл' if ar.get('enabled') else 'выкл'}\n\n"
        f"<i>Считает вступления в чат. При превышении порога — реакция на новых.</i>\n\n"
        f"<b>Порог:</b> {ar.get('threshold', 10)} человек за {ar.get('window_min', 5)} мин\n"
        f"<b>Реакция:</b> {react}\n"
        f"<b>Автооткат:</b> {ar.get('auto_off_min', 30)} мин\n"
        f"<b>Мин. возраст аккаунта:</b> {ar.get('min_account_days', 3)} дн\n"
        f"<b>Без аватара:</b> {'да' if ar.get('require_avatar') else 'нет'}"
    )
    await c.message.edit_text(
        text,
        reply_markup=antiraid_settings_kb(ar, c.from_user.id),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("sa:"))
async def antiraid_actions(c: CallbackQuery, state: FSMContext):
    data_key, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = await _chat_id(state)
    if not chat_id:
        return
    settings = await db.get_settings(chat_id)
    ar = settings["antiraid"]
    act = data_key.split(":")[1]

    if act == "toggle":
        ar["enabled"] = not ar.get("enabled")
    elif act == "avatar":
        ar["require_avatar"] = not ar.get("require_avatar")
    elif act == "reaction":
        opts = ["mute", "kick", "ban", "captcha"]
        i = opts.index(ar.get("reaction", "mute")) if ar.get("reaction") in opts else 0
        ar["reaction"] = opts[(i + 1) % len(opts)]
    elif act in ("threshold", "window", "autooff", "age"):
        await state.update_data(set_section="antiraid", set_field=act)
        await state.set_state(SetStates.input_value)
        await c.message.answer("Введите число:")
        await c.answer()
        return
    settings["antiraid"] = ar
    await db.save_settings(chat_id, settings)
    await set_antiraid(c, state)


@router.callback_query(F.data.startswith("set:antispam"))
async def set_antispam(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = await _chat_id(state)
    if not chat_id:
        await c.answer("Нет чата.", show_alert=True)
        return
    asp = (await db.get_settings(chat_id))["antispam"]
    text = (
        f"{e('🚫')} <b>Антиспам</b> — {'вкл' if asp.get('enabled') else 'выкл'}\n\n"
        f"<i>Лимит сообщений, дубли, ссылки — при превышении удаление и варны.</i>\n\n"
        f"<b>Лимит:</b> {asp.get('limit', 8)} сообщ. / {asp.get('window', 10)} сек\n"
        f"<b>После {asp.get('warn_limit', 3)} варнов:</b> мут {asp.get('mute_minutes', 60)} мин\n"
        f"<b>Дубли:</b> {'да' if asp.get('dup_check', True) else 'нет'}\n"
        f"<b>Фильтр ссылок:</b> {'да' if asp.get('link_filter') else 'нет'}"
    )
    await c.message.edit_text(
        text,
        reply_markup=antispam_settings_kb(asp, c.from_user.id),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("ss:"))
async def antispam_actions(c: CallbackQuery, state: FSMContext):
    data_key, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = await _chat_id(state)
    if not chat_id:
        await c.answer("Нет чата.", show_alert=True)
        return
    settings = await db.get_settings(chat_id)
    asp = settings["antispam"]
    act = data_key.split(":")[1]

    if act == "toggle":
        asp["enabled"] = not asp.get("enabled")
    elif act == "dup":
        asp["dup_check"] = not asp.get("dup_check", True)
    elif act == "links":
        asp["link_filter"] = not asp.get("link_filter", False)
    elif act in ("limit", "window", "warns", "mute"):
        await state.update_data(set_section="antispam", set_field=act)
        await state.set_state(SetStates.input_value)
        await c.message.answer("Введите число:")
        await c.answer()
        return
    settings["antispam"] = asp
    await db.save_settings(chat_id, settings)
    await set_antispam(c, state)


@router.callback_query(F.data.startswith("set:automod"))
async def set_automod(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = await _chat_id(state)
    if not chat_id:
        await c.answer("Нет чата.", show_alert=True)
        return
    am = (await db.get_settings(chat_id))["automod"]
    mode_label = "ночной (23:00–07:00)" if am.get("mode") == "night" else "круглосуточно"
    text = (
        f"{e('🤖')} <b>Автомодерация</b> — {'<b>вкл</b>' if am.get('enabled') else 'выкл'}\n\n"
        f"<blockquote>Спам и ИИ-проверка (маты/ссылки — вручную через /mats и /links)</blockquote>\n"
        f"· Режим: <i>{mode_label}</i>\n"
        f"· ИИ: {'<b>да</b>' if am.get('ai_enabled', True) else 'нет'}\n"
        f"· Уведомления: {'<b>да</b>' if am.get('notify', True) else 'нет'}\n"
        f"· Мут спама: <b>{am.get('spam_mute_minutes', 30)} мин</b>"
    )
    await c.message.edit_text(
        text,
        reply_markup=automod_settings_kb(am, c.from_user.id),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("am:"))
async def am_actions(c: CallbackQuery, state: FSMContext):
    data_key, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = await _chat_id(state)
    if not chat_id:
        await c.answer("Нет чата.", show_alert=True)
        return
    settings = await db.get_settings(chat_id)
    am = settings["automod"]
    act = data_key.split(":")[1]

    if act == "toggle":
        am["enabled"] = not am.get("enabled", False)
    elif act == "mode":
        cur = am.get("mode", "always")
        am["mode"] = "night" if cur == "always" else "always"
    elif act == "mute":
        cur = am.get("spam_mute_minutes", 30)
        cycle = [15, 30, 60]
        idx = cycle.index(cur) if cur in cycle else 1
        am["spam_mute_minutes"] = cycle[(idx + 1) % len(cycle)]
    elif act == "notify":
        am["notify"] = not am.get("notify", True)
    elif act == "ai":
        am["ai_enabled"] = not am.get("ai_enabled", True)

    settings["automod"] = am
    await db.save_settings(chat_id, settings)
    await set_automod(c, state)


@router.callback_query(F.data.startswith("set:modscan"))
async def set_modscan(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    from bot.keyboards import modscan_settings_kb
    from bot.utils.panel_edit import edit_panel

    text = (
        f"{e('🔍')} <b>Слова и ссылки</b>\n\n"
        f"<blockquote><i>Автоудаление мата и ссылок отключено — "
        f"проверка только вручную модераторами.</i></blockquote>\n\n"
        f"<b>Команды в чате</b> (ответом на сообщение):\n"
        f"• <code>/mats</code> — проверка мата\n"
        f"• <code>/links</code> — проверка ссылок\n\n"
        f"<i>Модераторы и админы чата не затрагиваются.</i>"
    )
    await edit_panel(c, text, reply_markup=modscan_settings_kb(c.from_user.id))
    await c.answer()


@router.callback_query(F.data.startswith("set:chatreply"))
async def set_chatreply(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = await _chat_id(state)
    if not chat_id:
        await c.answer("Нет чата.", show_alert=True)
        return
    settings = await db.get_settings(chat_id)
    cfg = settings.setdefault(
        "chat_autoreply",
        {"enabled": False, "triggers": [], "rate_limit_per_min": 10},
    )
    count = len(cfg.get("triggers") or [])
    text = (
        f"{e('✉️')} <b>Автоответ в чате</b>\n\n"
        f"Триггеров: <b>{count}</b> · лимит: <b>{cfg.get('rate_limit_per_min', 10)}/мин</b>\n\n"
        f"<blockquote><i>Бот отвечает, когда сообщение содержит ключевое слово.</i></blockquote>"
    )
    await c.message.edit_text(
        text,
        reply_markup=chat_autoreply_kb(cfg, c.from_user.id),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("car:"))
async def chatreply_actions(c: CallbackQuery, state: FSMContext):
    data_key, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = await _chat_id(state)
    if not chat_id:
        return
    settings = await db.get_settings(chat_id)
    cfg = settings.setdefault(
        "chat_autoreply",
        {"enabled": False, "triggers": [], "rate_limit_per_min": 10},
    )
    act = data_key.split(":")[1]
    triggers = cfg.get("triggers") or []

    if act == "toggle":
        cfg["enabled"] = not cfg.get("enabled")
    elif act == "add":
        await state.set_state(SetStates.chatreply_word)
        from bot.utils.panel_edit import edit_panel

        await edit_panel(
            c,
            f"{e('✉️')} Введите <b>триггер</b> (ключевое слово):",
            reply_markup=None,
        )
        await c.answer()
        return
    elif act == "list":
        if not triggers:
            body = "<i>Триггеров пока нет.</i>"
        else:
            lines = []
            for i, tr in enumerate(triggers[:20], 1):
                word = tr.get("word") or "?"
                preview = (tr.get("text") or "")[:40]
                lines.append(f"{i}. <code>{word}</code> → {preview}")
            body = "\n".join(lines)
        await c.message.edit_text(
            f"{e('✉️')} <b>Триггеры автоответа</b>\n\n{body}",
            reply_markup=chat_autoreply_kb(cfg, c.from_user.id),
            parse_mode="HTML",
        )
        await c.answer()
        return
    elif act == "del":
        await state.set_state(SetStates.chatreply_del)
        from bot.utils.panel_edit import edit_panel

        await edit_panel(c, f"{e('✉️')} Введите триггер для удаления:", reply_markup=None)
        await c.answer()
        return

    settings["chat_autoreply"] = cfg
    await db.save_settings(chat_id, settings)
    await set_chatreply(c, state)


@router.message(SetStates.chatreply_word, F.chat.type == "private")
async def chatreply_word_input(message: Message, state: FSMContext):
    chat_id = await _chat_id(state)
    if not chat_id:
        await clear_input_state(state)
        return
    word = (message.text or "").strip().lower()
    if not word:
        await message.reply("Укажите слово.")
        return
    await state.update_data(chatreply_word=word)
    await state.set_state(SetStates.chatreply_text)
    await message.reply("Теперь отправьте текст ответа (HTML):")


@router.message(SetStates.chatreply_text, F.chat.type == "private")
async def chatreply_text_input(message: Message, state: FSMContext):
    chat_id = await _chat_id(state)
    if not chat_id:
        await clear_input_state(state)
        return
    data = await state.get_data()
    word = data.get("chatreply_word")
    text = (message.text or message.caption or "").strip()
    if not word or not text:
        await message.reply("Нужны триггер и текст.")
        return
    settings = await db.get_settings(chat_id)
    cfg = settings.setdefault(
        "chat_autoreply",
        {"enabled": False, "triggers": [], "rate_limit_per_min": 10},
    )
    triggers = cfg.get("triggers") or []
    triggers.append({"word": word, "text": text, "cooldown": 30, "last_at": 0})
    cfg["triggers"] = triggers[-50:]
    cfg["enabled"] = True
    settings["chat_autoreply"] = cfg
    await db.save_settings(chat_id, settings)
    await clear_input_state(state)
    await message.reply(f"{e('✅')} Триггер «{word}» добавлен.", parse_mode="HTML")


@router.message(SetStates.chatreply_del, F.chat.type == "private")
async def chatreply_del_input(message: Message, state: FSMContext):
    chat_id = await _chat_id(state)
    if not chat_id:
        await clear_input_state(state)
        return
    word = (message.text or "").strip().lower()
    settings = await db.get_settings(chat_id)
    cfg = settings.setdefault("chat_autoreply", {"triggers": []})
    triggers = [t for t in cfg.get("triggers") or [] if (t.get("word") or "").lower() != word]
    cfg["triggers"] = triggers
    settings["chat_autoreply"] = cfg
    await db.save_settings(chat_id, settings)
    await clear_input_state(state)
    await message.reply(f"{e('✅')} Триггер удалён.", parse_mode="HTML")


@router.callback_query(F.data.startswith("set:words"))
async def set_words(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = await _chat_id(state)
    if not chat_id:
        await c.answer("Нет чата.", show_alert=True)
        return
    bw = (await db.get_settings(chat_id))["banned_words"]
    text = f"{e('📝')} <b>Запрещённые слова</b> ({len(bw.get('words', []))} шт.)"
    await c.message.edit_text(
        text,
        reply_markup=words_settings_kb(bw, c.from_user.id),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("sw:"))
async def words_actions(c: CallbackQuery, state: FSMContext):
    data_key, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = await _chat_id(state)
    if not chat_id:
        await c.answer("Нет чата.", show_alert=True)
        return
    settings = await db.get_settings(chat_id)
    bw = settings["banned_words"]
    act = data_key.split(":")[1]

    if act == "toggle":
        bw["enabled"] = not bw.get("enabled")
    elif act == "leet":
        bw["anti_leet"] = not bw.get("anti_leet", True)
    elif act == "action":
        opts = ["delete", "warn", "mute"]
        i = opts.index(bw.get("action", "delete"))
        bw["action"] = opts[(i + 1) % len(opts)]
    elif act == "add":
        await state.set_state(SetStates.input_word)
        from bot.utils.panel_edit import edit_panel

        await edit_panel(
            c,
            f"{e('📝')} Введите запрещённое слово:",
            reply_markup=None,
        )
        await c.answer()
        return
    elif act == "list":
        words = bw.get("words", [])
        body = ", ".join(words) if words else "—"
        from bot.utils.panel_edit import edit_panel

        await edit_panel(
            c,
            f"{e('📝')} <b>Запрещённые слова</b>\n\n{body}",
            reply_markup=words_settings_kb(bw, c.from_user.id),
        )
        await c.answer()
        return
    elif act == "regex":
        bw["use_regex"] = not bw.get("use_regex", False)
    elif act == "del":
        await state.set_state(SetStates.input_word_del)
        from bot.utils.panel_edit import edit_panel

        await edit_panel(
            c,
            f"{e('📝')} Введите слово для удаления из списка:",
            reply_markup=None,
        )
        await c.answer()
        return
    settings["banned_words"] = bw
    await db.save_settings(chat_id, settings)
    await set_words(c, state)


@router.message(SetStates.input_value, F.chat.type == "private")
async def settings_input_value(message: Message, state: FSMContext):
    data = await state.get_data()
    chat_id = data.get("admin_chat_id")
    section = data.get("set_section")
    field = data.get("set_field")
    if not chat_id or not section:
        await clear_input_state(state)
        return

    settings = await db.get_settings(chat_id)
    block = settings[section]
    val = message.text.strip()

    if section == "antiraid":
        mapping = {
            "threshold": "threshold",
            "window": "window_min",
            "autooff": "auto_off_min",
            "age": "min_account_days",
        }
        block[mapping[field]] = int(val)
    elif section == "antispam":
        mapping = {
            "limit": "limit",
            "window": "window",
            "warns": "warn_limit",
            "mute": "mute_minutes",
        }
        block[mapping[field]] = int(val)
    elif section == "channel_comments" and field == "channel_id":
        cc = settings.setdefault("channel_comments", {})
        cc["channel_id"] = int(val)
        settings["channel_comments"] = cc
        await db.save_settings(chat_id, settings)
        await message.reply(f"{e('✅')} ID канала сохранён.", parse_mode="HTML")
        await clear_input_state(state)
        return

    settings[section] = block
    await db.save_settings(chat_id, settings)
    await message.reply(f"{e('✅')} Сохранено.", parse_mode="HTML")
    await clear_input_state(state)


@router.message(SetStates.input_word_del, F.chat.type == "private")
async def settings_input_word_del(message: Message, state: FSMContext):
    chat_id = await _chat_id(state)
    if not chat_id:
        await message.reply("Нет привязки к чату. Откройте /amoder заново.")
        await clear_input_state(state)
        return
    word = message.text.strip().lower()
    settings = await db.get_settings(chat_id)
    bw = settings["banned_words"]
    words = [w for w in bw.get("words", []) if w != word]
    bw["words"] = words
    settings["banned_words"] = bw
    await db.save_settings(chat_id, settings)
    await message.reply(f"{e('✅')} Слово удалено.", parse_mode="HTML")
    await clear_input_state(state)


@router.message(SetStates.input_word, F.chat.type == "private")
async def settings_input_word(message: Message, state: FSMContext):
    chat_id = await _chat_id(state)
    if not chat_id:
        await message.reply("Нет привязки к чату. Откройте /amoder заново.")
        await clear_input_state(state)
        return
    settings = await db.get_settings(chat_id)
    bw = settings["banned_words"]
    words = bw.get("words", [])
    words.append(message.text.strip().lower())
    bw["words"] = words[-200:]
    settings["banned_words"] = bw
    await db.save_settings(chat_id, settings)
    await message.reply(f"{e('✅')} Слово добавлено.", parse_mode="HTML")
    await clear_input_state(state)


@router.callback_query(F.data.startswith("set:games"))
async def set_games(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    from bot.services.mod_levels import can_open_amoder_full

    chat_id = await _chat_id(state)
    if not chat_id:
        await c.answer("Нет чата.", show_alert=True)
        return
    if not await can_open_amoder_full(c.bot, chat_id, c.from_user.id):
        await c.answer("Только владелец чата.", show_alert=True)
        return
    settings = await db.get_settings(chat_id)
    games = settings.setdefault("games", {})
    games.setdefault("lin_promocodes", {})
    games.setdefault("work_promocodes", {})
    text = (
        f"{e('🎮')} <b>Мини-игры</b>\n\n"
        f"Лин: <b>{'вкл' if games.get('lin_enabled', True) else 'выкл'}</b>\n"
        f"Р: <b>{'вкл' if games.get('work_enabled', True) else 'выкл'}</b>\n"
        f"Автоудаление сообщений Р: <b>{'вкл (1ч)' if games.get('work_autodelete', True) else 'выкл'}</b>\n\n"
        f"<blockquote><i>Автоудаление — все сообщения мини-игры Р удаляются через час.</i></blockquote>"
    )
    await c.message.edit_text(
        text,
        reply_markup=games_settings_kb(games, c.from_user.id),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("sg:"))
async def games_toggle(c: CallbackQuery, state: FSMContext):
    data_key, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    from bot.services.mod_levels import can_open_amoder_full

    chat_id = await _chat_id(state)
    if not chat_id:
        await c.answer("Нет чата.", show_alert=True)
        return
    if not await can_open_amoder_full(c.bot, chat_id, c.from_user.id):
        await c.answer("Только владелец чата.", show_alert=True)
        return
    settings = await db.get_settings(chat_id)
    games = settings.setdefault("games", {})
    act = data_key.split(":")[1]
    if act == "lin":
        games["lin_enabled"] = not games.get("lin_enabled", True)
    elif act == "work":
        games["work_enabled"] = not games.get("work_enabled", True)
    elif act == "both_off":
        games["lin_enabled"] = False
        games["work_enabled"] = False
    elif act == "both_on":
        games["lin_enabled"] = True
        games["work_enabled"] = True
    elif act == "autodel":
        games["work_autodelete"] = not games.get("work_autodelete", True)
    settings["games"] = games
    await db.save_settings(chat_id, settings)
    await set_games(c, state)


@router.callback_query(F.data.startswith("set:access"))
async def set_access_menu(c: CallbackQuery, state: FSMContext):
    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = await _chat_id(state)
    if not chat_id:
        await c.answer("Нет чата.", show_alert=True)
        return
    settings = await db.get_settings(chat_id)
    access = settings.get("access") or {}
    await c.message.edit_text(
        f"{e('🔒')} <b>Настройки доступа</b>\n\n"
        f"<blockquote><i>Минимальный уровень модератора и панель для каждой функции. "
        f"Нажмите на функцию для настройки.</i></blockquote>",
        reply_markup=access_settings_kb(access, 0, c.from_user.id),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("acc:"))
async def access_actions(c: CallbackQuery, state: FSMContext):
    from bot.keyboards import access_feature_kb, access_settings_kb
    from bot.services.access_settings import merge_access_settings

    data_key, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = await _chat_id(state)
    if not chat_id:
        return
    settings = await db.get_settings(chat_id)
    access = settings.setdefault("access", {})
    merged = merge_access_settings(access)
    parts = data_key.split(":")
    act = parts[1]

    if act == "page":
        page = int(parts[2])
        await c.message.edit_text(
            f"{e('🔒')} <b>Настройки доступа</b> · стр. {page + 1}",
            reply_markup=access_settings_kb(access, page, c.from_user.id),
            parse_mode="HTML",
        )
        await c.answer()
        return

    key = parts[2]
    page = int(parts[3]) if len(parts) > 3 else 0
    entry = dict(merged.get(key, {}))

    if act == "feat":
        label = next((x[1] for x in __import__(
            "bot.services.access_settings", fromlist=["ACCESS_FEATURES"]
        ).ACCESS_FEATURES if x[0] == key), key)
        await c.message.edit_text(
            f"{e('⚙️')} <b>{label}</b>\n\n"
            f"Уровень: <b>{entry.get('min_level', 1)}</b>\n"
            f"Панель: <b>{entry.get('panel', 'both')}</b>\n"
            f"Статус: <b>{'вкл' if entry.get('enabled', True) else 'выкл'}</b>",
            reply_markup=access_feature_kb(key, entry, page, c.from_user.id),
            parse_mode="HTML",
        )
        await c.answer()
        return

    if act == "lvl":
        entry["min_level"] = (int(entry.get("min_level", 1)) % 6) + 1
    elif act == "panel":
        opts = ["amoder", "moder", "both", "off"]
        cur = entry.get("panel", "both")
        i = opts.index(cur) if cur in opts else 0
        entry["panel"] = opts[(i + 1) % len(opts)]
        entry["enabled"] = entry["panel"] != "off"
    elif act == "toggle":
        entry["enabled"] = not entry.get("enabled", True)

    access[key] = entry
    settings["access"] = access
    await db.save_settings(chat_id, settings)
    from bot.keyboards import access_feature_kb
    from bot.services.access_settings import ACCESS_FEATURES

    label = next((x[1] for x in ACCESS_FEATURES if x[0] == key), key)
    await c.message.edit_text(
        f"{e('⚙️')} <b>{label}</b>\n\n"
        f"Уровень: <b>{entry.get('min_level', 1)}</b>\n"
        f"Панель: <b>{entry.get('panel', 'both')}</b>\n"
        f"Статус: <b>{'вкл' if entry.get('enabled', True) else 'выкл'}</b>",
        reply_markup=access_feature_kb(key, entry, page, c.from_user.id),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("set:comments"))
async def set_comments(c: CallbackQuery, state: FSMContext):
    from bot.config import config
    from bot.keyboards import comments_settings_kb

    _, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = await _chat_id(state)
    if not chat_id:
        await c.answer("Нет чата.", show_alert=True)
        return
    settings = await db.get_settings(chat_id)
    cc = settings.setdefault("channel_comments", {})
    if not cc.get("channel_id") and config.comments_channel_id:
        cc["channel_id"] = config.comments_channel_id
    ch_id = cc.get("channel_id") or 0
    text = (
        f"{e('💬')} <b>Комментарии канала</b>\n\n"
        f"Канал: <code>{ch_id or '—'}</code>\n"
        f"Статус: <b>{'вкл' if cc.get('enabled') else 'выкл'}</b>\n\n"
        f"<blockquote><i>Бот отвечает один раз под каждым постом канала "
        f"в этом чате-обсуждении.</i></blockquote>"
    )
    await c.message.edit_text(
        text,
        reply_markup=comments_settings_kb(cc, c.from_user.id),
        parse_mode="HTML",
    )
    await c.answer()


@router.callback_query(F.data.startswith("cc:"))
async def comments_actions(c: CallbackQuery, state: FSMContext):
    from bot.services.entities import entities_to_json
    from bot.services.premium_text import prepare_message_content

    data_key, allowed = await ensure_callback_owner(c)
    if not allowed:
        return
    chat_id = await _chat_id(state)
    if not chat_id:
        return
    settings = await db.get_settings(chat_id)
    cc = settings.setdefault("channel_comments", {})
    act = data_key.split(":")[1]

    if act == "toggle":
        cc["enabled"] = not cc.get("enabled")
        settings["channel_comments"] = cc
        await db.save_settings(chat_id, settings)
        await set_comments(c, state)
        return
    if act == "channel":
        await state.update_data(set_section="channel_comments", set_field="channel_id")
        await state.set_state(SetStates.input_value)
        from bot.utils.panel_edit import edit_panel

        await edit_panel(
            c,
            f"{e('💬')} Введите <b>ID канала</b>\n"
            f"<i>Например: <code>-1002631923148</code></i>",
            reply_markup=None,
        )
        await c.answer()
        return
    if act == "text":
        await state.set_state(SetStates.input_comment_text)
        from bot.utils.panel_edit import edit_panel

        await edit_panel(
            c,
            f"{e('💬')} Отправьте текст комментария (HTML).\n"
            f"<i>Можно переслать готовое сообщение.</i>",
            reply_markup=None,
        )
        await c.answer()


@router.message(SetStates.input_comment_text, F.chat.type == "private")
async def comments_text_input(message: Message, state: FSMContext):
    from bot.services.entities import entities_to_json
    from bot.services.premium_text import prepare_message_content

    chat_id = await _chat_id(state)
    if not chat_id:
        await clear_input_state(state)
        return
    raw = message.text or message.caption or ""
    if not raw.strip():
        await message.reply("Нужен текст.")
        return
    text, entities = prepare_message_content(
        raw, entities_to_json(message.entities or message.caption_entities)
    )
    settings = await db.get_settings(chat_id)
    cc = settings.setdefault("channel_comments", {})
    cc["text"] = text
    cc["entities"] = entities
    settings["channel_comments"] = cc
    await db.save_settings(chat_id, settings)
    await clear_input_state(state)
    await message.reply(f"{e('✅')} Текст комментария сохранён.", parse_mode="HTML")
