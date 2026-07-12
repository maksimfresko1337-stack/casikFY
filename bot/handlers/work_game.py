"""Мини-игра: команда «Р», работа, бизнес, экономика."""

from __future__ import annotations

import json
import random
import re
import time
from typing import Any

from aiogram import F, Router
from aiogram.filters import BaseFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from bot import database as db
from bot.emoji_registry import e
from bot.utils.inline_btn import ibtn
from bot.services.games_settings import GAME_MAINTENANCE, work_enabled
from bot.services.confirm_service import ask_confirm, register as register_confirm
from bot.services.economy_taxes import (
    PVP_ROBBERY_CAP,
    PVP_ROBBERY_COOLDOWN_SEC,
    PVP_ROBBERY_PCT,
    PVP_VICTIM_COOLDOWN_SEC,
)
from bot.services.work_economy import (
    add_purchase_tax,
    casino_stats_text,
    get_rate_history,
    is_government_job,
    CASINO_BUY_COST,
    CASINO_STAKE_COST,
    CUSTOM_BIZ_COST,
    FORBES_COST,
    ROBBERY_COOLDOWN,
    ROBBERY_MAX,
    ROBBERY_MIN,
    calc_profit,
    fmt_rate,
    get_rate,
    play_casino,
    usd_display,
)
from bot.services.gram_rate import (
    calc_gram_profit,
    fmt_gram,
    fmt_gram_rate,
    get_ton_rub_rate,
)
from bot.services.work_exp import add_exp_from_work, exp_needed
from bot.services.work_autodelete import track_game_message, track_work_messages
from bot.services.work_mining import (
    buy_mining_equipment,
    ensure_mining_fields,
    fmt_btc,
    fmt_btc_rub,
    get_btc_rub_rate,
    get_btc_usd_rate,
    mining_equipped,
    mining_hourly_btc,
    mining_upgrade_cost,
    MINING_EQUIPMENT,
    mine_tick,
    save_mining_fields,
    upgrade_mining,
    withdraw_mining,
)
from bot.services.mod_levels import can_use_moderation
from bot.services.work_upgrades import (
    BIZ_SLOT_PRICES,
    CASINO_NO_LIMIT_PRICE,
    ILLEGAL_STEALTH_PRICES,
    WORK_CD_REDUCE_PRICE,
    WORK_INCOME_PRICES,
    apply_work_tax,
    catch_chance_pct,
    effective_work_cd_sec,
    illegal_cd_price,
    parse_upgrades,
    robbery_cd_sec,
    work_income_multiplier,
)
from bot.services.work_game import (
    WORK_COOLDOWN_SEC,
    RobberyPendingService,
    JOBS,
    fmt_hire_cost,
    fmt_money,
    fmt_salary_range,
    fmt_usd,
    job_by_level,
    job_label,
    businesses_for_tier,
    owned_business,
    roll_business_income,
    roll_job_income,
    work_cooldown_left,
)
from bot.utils.callback_owner import ensure_callback_owner, with_owner
from bot.utils.helpers import escape_html, safe_edit_text
from bot.utils.timezone import format_msk_datetime

router = Router()

CUSTOM_BIZ_MIN = 500_000
CUSTOM_BIZ_MAX = 1_000_000
EMPLOYEE_SHARE_PCT = 3
OWNER_BONUS_PCT = 8
MAX_EMPLOYEES = 15
MAX_JOBS = 3


class WorkBizStates(StatesGroup):
    waiting_name = State()


class WorkCasinoStates(StatesGroup):
    waiting_deposit = State()
    waiting_withdraw = State()


class WorkGameCommand(BaseFilter):
    async def __call__(self, message: Message) -> bool:
        if message.chat.type not in ("group", "supergroup"):
            return False
        low = (message.text or "").strip().lower()
        return low == "р"


class WorkSubCommand(BaseFilter):
    async def __call__(self, message: Message) -> bool:
        if message.chat.type not in ("group", "supergroup"):
            return False
        low = (message.text or "").strip().lower()
        if not low.startswith("р "):
            return False
        rest = low[2:].strip()
        if rest.startswith("промокод"):
            return False
        return bool(rest)


class WorkPromoCommand(BaseFilter):
    async def __call__(self, message: Message) -> bool:
        if message.chat.type not in ("group", "supergroup"):
            return False
        return (message.text or "").strip().lower().startswith("р промокод")


class WorkFarmaCommand(BaseFilter):
    async def __call__(self, message: Message) -> bool:
        if message.chat.type not in ("group", "supergroup"):
            return False
        return (message.text or "").strip().lower() in ("фарма", "ферма")


@router.message(WorkFarmaCommand())
async def cmd_work_farma(message: Message):
    low = (message.text or "").strip().lower()
    if low == "фарма":
        await work_reply(message, "Не Фарма а ферма", parse_mode="HTML")
    else:
        await work_reply(message, "Не ферма а Р ферма", parse_mode="HTML")


async def _check_work_enabled(message: Message) -> bool:
    settings = await db.get_settings(message.chat.id)
    if not work_enabled(settings):
        await work_reply(message,GAME_MAINTENANCE, parse_mode="HTML")
        return False
    return True


def _robbery_max_for_level(level: int) -> int:
    # Уровень аккаунта больше не влияет на сумму ограбления казны.
    return ROBBERY_MAX


async def _format_extra_label(chat_id: int, uid: int, custom, jobs) -> str:
    parts = []
    if custom:
        parts.append(f"Свой бизнес: {escape_html(custom['name'])}")
    if jobs:
        names = ", ".join(escape_html(j["name"]) for j in jobs)
        parts.append(f"Работаю в: {names}")
    return "; ".join(parts) if parts else "—"


def _player_upgrades(player: dict) -> dict:
    return parse_upgrades(player.get("upgrades_json"))


def _player_cd_sec(player: dict) -> int:
    upgrades = _player_upgrades(player)
    job_level = int(player.get("job_level") or 1)
    return effective_work_cd_sec(job_level, int(upgrades.get("work_cd_reduces") or 0))


def _player_robbery_cd(player: dict) -> int:
    upgrades = _player_upgrades(player)
    return robbery_cd_sec(ROBBERY_COOLDOWN, int(upgrades.get("illegal_cd_reduces") or 0))


def _upgrades_menu_kb(owner_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                ibtn("Бизнес", _cb("work:upg:cat:biz", owner_id), "🏢"),
                ibtn("Работа", _cb("work:upg:cat:job", owner_id), "👔"),
            ],
            [
                ibtn("Казино", _cb("work:upg:cat:casino", owner_id), "🎰"),
                ibtn("Нелегал", _cb("work:upg:cat:ill", owner_id), "🕶"),
            ],
            [ibtn("Меню", _cb("work:menu", owner_id), "◀️")],
        ]
    )


def _upgrades_cat_kb(cat: str, player: dict, owner_id: int) -> InlineKeyboardMarkup:
    upgrades = _player_upgrades(player)
    slots = max(1, min(3, int(player.get("business_slots") or 1)))
    rows: list[list[InlineKeyboardButton]] = []
    if cat == "biz":
        bought = slots - 1
        if bought < len(BIZ_SLOT_PRICES):
            price = BIZ_SLOT_PRICES[bought]
            rows.append(
                [
                    ibtn(
                        f"+1 слот ({fmt_money(price)}) [{slots}/3]",
                        _cb("work:upg:buy:biz_slot", owner_id),
                        "🏢",
                    )
                ]
            )
    elif cat == "job":
        inc = int(upgrades.get("work_income_lvl") or 0)
        if inc < len(WORK_INCOME_PRICES):
            rows.append(
                [
                    ibtn(
                        f"+5% доход ({fmt_money(WORK_INCOME_PRICES[inc])}) [{inc}/6]",
                        _cb("work:upg:buy:work_income", owner_id),
                        "👔",
                    )
                ]
            )
        cd = int(upgrades.get("work_cd_reduces") or 0)
        if cd < 3:
            rows.append(
                [
                    ibtn(
                        f"−30 мин КД ({fmt_money(WORK_CD_REDUCE_PRICE)}) [{cd}/3]",
                        _cb("work:upg:buy:work_cd", owner_id),
                        "⏱",
                    )
                ]
            )
    elif cat == "casino":
        if not upgrades.get("casino_no_limit"):
            rows.append(
                [
                    ibtn(
                        f"Снять лимит 6 игр/день ({fmt_money(CASINO_NO_LIMIT_PRICE)})",
                        _cb("work:upg:buy:casino_limit", owner_id),
                        "🎰",
                    )
                ]
            )
    elif cat == "ill":
        st = int(upgrades.get("illegal_stealth") or 0)
        if st < len(ILLEGAL_STEALTH_PRICES):
            rows.append(
                [
                    ibtn(
                        f"−шанс поимки ({fmt_money(ILLEGAL_STEALTH_PRICES[st])}) [{st}/3]",
                        _cb("work:upg:buy:illegal_stealth", owner_id),
                        "🕶",
                    )
                ]
            )
        icd = int(upgrades.get("illegal_cd_reduces") or 0)
        if icd < 12:
            price = illegal_cd_price(icd)
            rows.append(
                [
                    ibtn(
                        f"−1ч КД ограбления ({fmt_money(price)}) [{icd}/12]",
                        _cb("work:upg:buy:illegal_cd", owner_id),
                        "⏱",
                    )
                ]
            )
    rows.append(
        [ibtn("Назад", _cb("work:upg:menu", owner_id), "◀️")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _upgrades_cat_text(cat: str, player: dict) -> str:
    upgrades = _player_upgrades(player)
    slots = max(1, min(3, int(player.get("business_slots") or 1)))
    if cat == "biz":
        return (
            f"{e('🏢')} <b>Улучшения — Бизнес</b>\n"
            f"Слотов бизнеса: <b>{slots}/3</b>"
        )
    if cat == "job":
        inc = int(upgrades.get("work_income_lvl") or 0)
        cd = int(upgrades.get("work_cd_reduces") or 0)
        cd_sec = _player_cd_sec(player)
        h, m = cd_sec // 3600, (cd_sec % 3600) // 60
        return (
            f"{e('👔')} <b>Улучшения — Работа</b>\n"
            f"Бонус дохода: <b>+{inc * 5}%</b> ({inc}/6)\n"
            f"Сокращение КД: <b>−{cd * 30} мин</b> ({cd}/3)\n"
            f"Текущий КД смены: <b>{h}ч {m}м</b>"
        )
    if cat == "casino":
        nl = "да" if upgrades.get("casino_no_limit") else "нет"
        return f"{e('🎰')} <b>Улучшения — Казино</b>\nСнят лимит 6 игр/день: <b>{nl}</b>"
    catch = catch_chance_pct(upgrades)
    icd = int(upgrades.get("illegal_cd_reduces") or 0)
    rob_cd = _player_robbery_cd(player)
    rd = rob_cd // 86400
    rh = (rob_cd % 86400) // 3600
    return (
        f"{e('🕶')} <b>Улучшения — Нелегал</b>\n"
        f"Шанс поимки: <b>{catch}%</b>\n"
        f"Сокращение КД ограбления: <b>−{icd}ч</b> ({icd}/12)\n"
        f"Текущий КД: <b>{rd}д {rh}ч</b>"
    )


async def _buy_upgrade(chat_id: int, uid: int, kind: str) -> str:
    player = await db.ensure_work_player(chat_id, uid)
    balance = int(player.get("balance") or 0)
    upgrades = _player_upgrades(player)
    slots = max(1, min(3, int(player.get("business_slots") or 1)))

    if kind == "work_income":
        lvl = int(upgrades.get("work_income_lvl") or 0)
        if lvl >= len(WORK_INCOME_PRICES):
            return "Достигнут максимум (+30%)."
        price = WORK_INCOME_PRICES[lvl]
        if balance < price:
            return f"Нужно {fmt_money(price)}, у вас {fmt_money(balance)}."
        if not await db.work_adjust_balance(chat_id, uid, -price):
            return "Не удалось списать средства."
        upgrades["work_income_lvl"] = lvl + 1
        await db.work_update_player_fields(
            chat_id, uid, upgrades_json=json.dumps(upgrades)
        )
        return f"Куплено: +5% к доходу с работы ({lvl + 1}/6)."

    if kind == "work_cd":
        lvl = int(upgrades.get("work_cd_reduces") or 0)
        if lvl >= 3:
            return "Достигнут максимум (−90 мин)."
        if balance < WORK_CD_REDUCE_PRICE:
            return f"Нужно {fmt_money(WORK_CD_REDUCE_PRICE)}."
        if not await db.work_adjust_balance(chat_id, uid, -WORK_CD_REDUCE_PRICE):
            return "Не удалось списать средства."
        await add_purchase_tax(chat_id, WORK_CD_REDUCE_PRICE)
        upgrades["work_cd_reduces"] = lvl + 1
        await db.work_update_player_fields(
            chat_id, uid, upgrades_json=json.dumps(upgrades)
        )
        return f"Куплено: −30 мин к КД работы ({lvl + 1}/3)."

    if kind == "biz_slot":
        raw_slots = int(player.get("business_slots") or 1)
        if raw_slots < 1:
            raw_slots = 1
        if raw_slots >= 3:
            return "Максимум слотов (3)."
        extra_bought = raw_slots - 1
        price = BIZ_SLOT_PRICES[extra_bought]
        if balance < price:
            return f"Нужно {fmt_money(price)}."
        if not await db.work_adjust_balance(chat_id, uid, -price):
            return "Не удалось списать средства."
        await add_purchase_tax(chat_id, price)
        await db.work_update_player_fields(chat_id, uid, business_slots=raw_slots + 1)
        return f"Куплен слот бизнеса ({raw_slots + 1}/3)."

    if kind == "casino_limit":
        if upgrades.get("casino_no_limit"):
            return "Лимит уже снят."
        if balance < CASINO_NO_LIMIT_PRICE:
            return f"Нужно {fmt_money(CASINO_NO_LIMIT_PRICE)}."
        if not await db.work_adjust_balance(chat_id, uid, -CASINO_NO_LIMIT_PRICE):
            return "Не удалось списать средства."
        await add_purchase_tax(chat_id, CASINO_NO_LIMIT_PRICE)
        upgrades["casino_no_limit"] = True
        await db.work_update_player_fields(
            chat_id, uid, upgrades_json=json.dumps(upgrades)
        )
        return "Лимит 6 игр/день в казино снят."

    if kind == "illegal_stealth":
        lvl = int(upgrades.get("illegal_stealth") or 0)
        if lvl >= len(ILLEGAL_STEALTH_PRICES):
            return "Достигнут максимум скрытности."
        price = ILLEGAL_STEALTH_PRICES[lvl]
        if balance < price:
            return f"Нужно {fmt_money(price)}."
        if not await db.work_adjust_balance(chat_id, uid, -price):
            return "Не удалось списать средства."
        await add_purchase_tax(chat_id, price)
        upgrades["illegal_stealth"] = lvl + 1
        await db.work_update_player_fields(
            chat_id, uid, upgrades_json=json.dumps(upgrades)
        )
        return f"Куплено: −5% шанс поимки ({catch_chance_pct(upgrades)}%)."

    if kind == "illegal_cd":
        lvl = int(upgrades.get("illegal_cd_reduces") or 0)
        if lvl >= 12:
            return "Достигнут максимум (−12ч)."
        price = illegal_cd_price(lvl)
        if balance < price:
            return f"Нужно {fmt_money(price)}."
        if not await db.work_adjust_balance(chat_id, uid, -price):
            return "Не удалось списать средства."
        await add_purchase_tax(chat_id, price)
        upgrades["illegal_cd_reduces"] = lvl + 1
        await db.work_update_player_fields(
            chat_id, uid, upgrades_json=json.dumps(upgrades)
        )
        return f"Куплено: −1ч к КД ограбления ({lvl + 1}/12)."

    return "Неизвестное улучшение."


def _casino_mgmt_kb(owner_id: int, is_owner: bool, has_earnings: bool) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if is_owner:
        rows.append([
            ibtn("Вывести", _cb("work:casino:withdraw", owner_id), "💸"),
            ibtn("Пополнить", _cb("work:casino:deposit", owner_id), "💰"),
        ])
    if has_earnings and not is_owner:
        rows.append([ibtn("Вывести долю", _cb("work:casino:share_out", owner_id), "💸")])
    rows.append([ibtn("Меню", _cb("work:menu", owner_id), "◀️")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _casino_profile(chat_id: int, uid: int) -> tuple[str, InlineKeyboardMarkup] | None:
    from bot.services.casino_ownership import mgmt_text

    text = await mgmt_text(chat_id, uid)
    if not text:
        return None
    owner = await db.get_casino_owner(chat_id)
    player = await db.get_work_player(chat_id, uid) or {}
    earned = int(player.get("casino_share_earnings") or 0)
    kb = _casino_mgmt_kb(uid, owner == uid, earned > 0)
    return text, kb


def _cb(data: str, owner_id: int, _emoji: str = "") -> str:
    return with_owner(data, owner_id)


async def work_reply(message: Message, *args, **kwargs) -> Message | None:
    try:
        sent = await message.reply(*args, **kwargs)
        await track_work_messages(message.chat.id, message.message_id, sent.message_id)
        return sent
    except Exception:
        return None


async def work_edit(message: Message, *args, **kwargs) -> bool:
    try:
        await safe_edit_text(message, *args, **kwargs)
        await track_work_messages(message.chat.id, message.message_id)
        return True
    except Exception:
        return False


async def _send_or_edit(update: Message | CallbackQuery, *args, **kwargs) -> bool | Message | None:
    if isinstance(update, CallbackQuery):
        return await work_edit(update.message, *args, **kwargs)
    return work_reply(update, *args, **kwargs)


def _menu_kb(owner_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Команды", _cb("work:commands", owner_id), "📋")],
        ]
    )


def _back_kb(owner_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Меню", _cb("work:menu", owner_id), "◀️")]
        ]
    )


def _commands_cats_kb(owner_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Работа / Бизнес", _cb("work:commands:cat:job", owner_id), "💼")],
            [ibtn("Казино / Азарт", _cb("work:commands:cat:casino", owner_id), "🎰")],
            [ibtn("Нелегал / PvP", _cb("work:commands:cat:illegal", owner_id), "🕶")],
            [ibtn("Валюта / Биржа", _cb("work:commands:cat:currency", owner_id), "💱")],
            [ibtn("Майнинг", _cb("work:commands:cat:mining", owner_id), "⛏")],
            [ibtn("Улучшения", _cb("work:commands:cat:upgrades", owner_id), "⬆️")],
            [ibtn("Все команды", _cb("work:commands:all", owner_id), "📋")],
        ]
    )


_COMMANDS_CATS = {
    "job": (
        "💼 <b>Работа / Бизнес</b>\n"
        "<code>Р</code> — поработать\n"
        "<code>Р профиль</code> — профиль\n"
        "<code>Р работы</code> — устроиться на работу\n"
        "<code>Р бизнес</code> — мой бизнес\n"
        "<code>Р форбс</code> — Forbes топ\n"
        "<code>Б инвайт</code> — пригласить в бизнес (reply)"
    ),
    "casino": (
        "🎰 <b>Казино / Азарт</b>\n"
        "<code>К [сумма]</code> — казино (6/день)\n"
        "<code>К купить</code> — купить казино\n"
        "<code>К купить долю</code> — купить долю казино\n"
        "<code>К владелец</code> — управление казино\n"
        "<code>К инвестировать</code> — инвестиции в казино"
    ),
    "illegal": (
        "🕶 <b>Нелегал / PvP</b>\n"
        "<code>Р нелегал</code> — ограбление казны\n"
        "<code>Р казна</code> — баланс казны\n"
        "<code>Р ограбить</code> — ограбить игрока (25% баланса, max 100k)\n"
        "<code>Р улучшения</code> — улучшения нелегала"
    ),
    "currency": (
        "💱 <b>Валюта / Биржа</b>\n"
        "<code>Курс</code> — курс $ и GRAM\n"
        "<code>Р биржа</code> — график курса $\n"
        "<code>Обменять ₽ [сумма]</code> — купить $\n"
        "<code>Обменять $ [сумма]</code> — продать $\n"
        "<code>Обменять gram [₽]</code> — купить GRAM\n"
        "<code>Обменять gram [кол-во] g</code> — продать GRAM\n"
        "<code>Профит</code> — прибыль по $ и GRAM"
    ),
    "mining": (
        "⛏ <b>Майнинг</b>\n"
        "<code>Р майнинг</code> — статус фермы\n"
        "<code>Р майнинг купить</code> — закупка оборудования\n"
        "<code>Р майнинг улучшить</code> — улучшить ферму\n"
        "<code>Р майнинг вывести</code> — отмыть BTC"
    ),
    "upgrades": (
        "⬆️ <b>Улучшения</b>\n"
        "<code>Р улучшения</code> — меню улучшений\n"
        "<code>income</code> — доход с работы +5%\n"
        "<code>cd</code> — КД работы −30 мин\n"
        "<code>stealth</code> — скрытность −5%\n"
        "<code>rob_cd</code> — КД ограбления −1ч\n"
        "<code>biz_slot</code> — слот бизнеса\n"
        "<code>casino_limit</code> — снять лимит казино"
    ),
}



def _jobs_kb(player: dict, tier: int, owner_id: int) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    cur = int(player.get("job_level") or 1)
    balance = int(player.get("balance") or 0)
    for job in JOBS:
        cost = fmt_hire_cost(job)
        rows.append(
            [
                ibtn(
                    f"{job.level} Lvl | {job.title} (найм {cost})",
                    _cb(f"work:hire:{job.level}", owner_id),
                    "✅" if job.level == cur else "💼" if balance >= job.hire_cost else "🔒",
                )
            ]
        )
    rows.append([ibtn("Меню", _cb("work:menu", owner_id), "◀️")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _jobs_menu_lines(player: dict) -> list[str]:
    job = job_by_level(int(player.get("job_level") or 1))
    lines = [
        f"{e('👔')} <b>Работы</b>\n",
        f"Текущая: <b>{escape_html(job_label(job))}</b>",
        f"Зарплата за смену: <b>{fmt_salary_range(job)}</b>",
        f"Баланс: <b>{fmt_money(int(player.get('balance') or 0))}</b>\n",
        "<i>Стоимость найма — разовый платёж. Зарплата — доход за каждую смену «Р».</i>",
    ]
    for j in JOBS:
        if j.level > int(player.get("job_level") or 1):
            lines.append(
                f"• {j.level} Lvl {escape_html(j.title)}: "
                f"найм <b>{fmt_hire_cost(j)}</b>, "
                f"з/п <b>{fmt_salary_range(j)}</b>"
            )
    return lines


def _biz_kb(player: dict, tier: int, owner_id: int, has_custom: bool) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    balance = int(player.get("balance") or 0)
    owned_idx = player.get("business_idx")
    for biz in businesses_for_tier(tier):
        rows.append(
            [
                ibtn(
                    f"{biz.title} — {fmt_money(biz.price)}",
                    _cb(f"work:buy:{biz.idx}", owner_id),
                    "✅" if owned_idx == biz.idx else "🏢" if balance >= biz.price else "🔒",
                )
            ]
        )
    if not has_custom:
        rows.append(
            [
                ibtn(
                    f"Свой бизнес — {fmt_money(CUSTOM_BIZ_COST)}",
                    _cb("work:custom:start", owner_id),
                    "🏪",
                )
            ]
        )
    rows.append([ibtn("Меню", _cb("work:menu", owner_id), "◀️")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _forbs_lines(bot, chat_id: int, *, paid_note: bool = False) -> list[str]:
    top = await db.work_forbes_top(chat_id, 10)
    usd_rate = await get_rate(chat_id)
    gram_rate = await get_ton_rub_rate()
    lines = [f"{e('🏆')} <b>Forbs — топ 10</b>\n"]
    if paid_note:
        lines.append(f"{e('✅')} Отображение оплачено!\n")
    if top:
        for i, row in enumerate(top, 1):
            uid = row["user_id"]
            balance = int(row.get("balance") or 0)
            usd_whole = int(row.get("usd_cents") or 0) / 100
            gram_whole = int(row.get("gram_cents") or 0) / 100
            total_rub = balance + int(usd_whole * usd_rate) + int(gram_whole * gram_rate)
            tag = await _user_tag(bot, chat_id, uid)
            lines.append(
                f"{i}. {tag}\n"
                f"   {e('💰')} <b>{fmt_money(balance)}</b> · "
                f"{e('💵')} <b>{fmt_usd(usd_whole)}</b> · "
                f"{e('💎')} <b>{fmt_gram(gram_whole)}</b>\n"
                f"   <i>(≈ {fmt_money(total_rub)})</i>"
            )
    else:
        lines.append("<i>Пока пусто. Оплатите отображение!</i>")
    return lines


def _forbs_kb(owner_id: int, player: dict) -> InlineKeyboardMarkup:
    kb_rows: list[list[InlineKeyboardButton]] = []
    if not int(player.get("forbes_paid") or 0):
        kb_rows.append([
            ibtn(
                f"Оплатить отображение — {fmt_money(FORBES_COST)}",
                _cb("work:forbs:pay", owner_id),
                "💰",
            )
        ])
    kb_rows.append([ibtn("Меню", _cb("work:menu", owner_id), "◀️")])
    return InlineKeyboardMarkup(inline_keyboard=kb_rows)


async def _ensure(chat_id: int, user_id: int) -> tuple[dict, int]:
    player = await db.ensure_work_player(chat_id, user_id)
    tier = int(player.get("business_tier") or 0)
    return player, tier


def _menu_text(player: dict, tier: int) -> str:
    job = job_by_level(int(player.get("job_level") or 1))
    usd = usd_display(int(player.get("usd_cents") or 0))
    gram_cents = int(player.get("gram_cents") or 0)
    gram = fmt_gram(gram_cents / 100) if gram_cents else "0 GRAM"
    text = (
        f"{e('💼')} <b>Меню</b>\n\n"
        f"Работа: {escape_html(job_label(job))}\n"
        f"Баланс: <b>{fmt_money(int(player.get('balance') or 0))}</b> · <b>{usd}</b> · <b>{gram}</b>"
    )
    biz = owned_business(tier, player.get("business_idx"))
    if biz:
        text += f"\nБизнес: <b>{escape_html(biz.title)}</b>"
    return text


def _profile_text(player: dict, tier: int) -> str:
    job = job_by_level(int(player.get("job_level") or 1))
    cd_sec = _player_cd_sec(player)
    left = work_cooldown_left(player.get("last_work"), cd_sec)
    cd = "готово" if left == 0 else f"{left // 3600}ч {(left % 3600) // 60}м"
    lvl = int(player.get("level") or 1)
    exp = int(player.get("exp") or 0)
    need = exp_needed(lvl)
    usd = usd_display(int(player.get("usd_cents") or 0))
    gram_cents = int(player.get("gram_cents") or 0)
    gram = fmt_gram(gram_cents / 100) if gram_cents else "0 GRAM"
    lines = [
        f"{e('👤')} <b>Профиль</b>\n",
        f"Баланс: <b>{fmt_money(int(player.get('balance') or 0))}</b> · <b>{usd}</b> · <b>{gram}</b>",
        f"Exp: <b>{exp}/{need}</b> ({lvl} lvl)",
        f"Работа: <b>{escape_html(job_label(job))}</b>",
        f"Зарплата за смену: {fmt_salary_range(job)}",
        f"КД работы: <b>{cd}</b>",
    ]
    biz = owned_business(tier, player.get("business_idx"))
    if biz:
        lines.append(f"Бизнес: <b>{escape_html(biz.title)}</b>")
        lines.append(
            f"Доход бизнеса: {fmt_money(biz.income_min)}–{fmt_money(biz.income_max)}"
        )
    return "\n".join(lines)


async def _profile_text_full(player: dict, tier: int, chat_id: int, uid: int) -> str:
    text = _profile_text(player, tier)
    custom = await db.get_custom_business(chat_id, uid)
    if custom:
        emp_count = await db.count_business_employees(chat_id, uid)
        text += (
            f"\nСвой бизнес: <b>{escape_html(custom['name'])}</b> "
            f"({emp_count}/{MAX_EMPLOYEES} раб.)"
        )
    jobs = await db.get_employee_businesses(chat_id, uid)
    if jobs:
        names = ", ".join(escape_html(j["name"]) for j in jobs)
        text += f"\nРаботаю в: {names}"
    return text


async def _roll_custom_biz_income(chat_id: int, owner_id: int) -> int:
    base = random.randint(CUSTOM_BIZ_MIN, CUSTOM_BIZ_MAX)
    emp = await db.count_business_employees(chat_id, owner_id)
    bonus = int(base * OWNER_BONUS_PCT / 100) * min(emp, MAX_EMPLOYEES)
    return base + bonus


async def _send_work(message: Message) -> None:
    if not await _check_work_enabled(message):
        return
    chat_id = message.chat.id
    uid = message.from_user.id
    player, tier = await _ensure(chat_id, uid)
    cd_sec = _player_cd_sec(player)
    left = work_cooldown_left(player.get("last_work"), cd_sec)
    if left > 0:
        nxt = format_msk_datetime(float(player["last_work"]) + cd_sec)
        await work_reply(message,
            f"{e('⏳')} Вы уже работали.\n"
            f"Следующая смена: <b>{nxt}</b>",
            reply_markup=_menu_kb(uid),
            parse_mode="HTML",
        )
        return

    job = job_by_level(int(player.get("job_level") or 1))
    upgrades = _player_upgrades(player)
    job_pay = int(roll_job_income(job) * work_income_multiplier(upgrades))
    if is_government_job(job.level):
        treasury = await db.get_work_treasury(chat_id)
        job_pay = min(job_pay, treasury)
        if job_pay > 0:
            await db.work_rob_from_treasury(chat_id, uid, job_pay)
    biz_pay = 0
    biz = owned_business(tier, player.get("business_idx"))
    if biz:
        biz_pay = roll_business_income(biz)

    extra_pay = 0
    custom = await db.get_custom_business(chat_id, uid)
    if custom:
        extra_pay += await _roll_custom_biz_income(chat_id, uid)

    jobs = await db.get_employee_businesses(chat_id, uid)
    for _jb in jobs:
        extra_pay += int(CUSTOM_BIZ_MAX * EMPLOYEE_SHARE_PCT / 100)

    gross = job_pay + biz_pay + extra_pay
    collect_amount = biz_pay + extra_pay
    if not is_government_job(job.level):
        collect_amount += job_pay
    net = gross
    await db.work_collect(chat_id, uid, collect_amount)
    await add_exp_from_work(chat_id, uid)
    if extra_pay:
        await db.work_add_exp(chat_id, uid, 1)

    biz_label = escape_html(biz.title) if biz else "—"
    extra_label = await _format_extra_label(chat_id, uid, custom, jobs)

    await work_reply(message,
        f"{e('💼')} <b>Смена завершена</b>\n"
        f"· Работа: <b>{fmt_money(job_pay)}</b>\n"
        f"· Бизнес: <b>{fmt_money(biz_pay)}</b>\n"
        f"· Доп.: <b>{fmt_money(extra_pay)}</b>\n"
        f"<i>Итого: <b>{fmt_money(net)}</b></i>\n\n"
        f"Должность: <b>{escape_html(job_label(job))}</b> · "
        f"Бизнес: <b>{biz_label}</b>\n"
        f"{extra_label}",
        reply_markup=_menu_kb(uid),
        parse_mode="HTML",
    )


@router.message(WorkGameCommand())
async def cmd_work(message: Message):
    await _send_work(message)


@router.message(WorkPromoCommand())
async def work_promo_cmd(message: Message):
    if not await _check_work_enabled(message):
        return
    parts = (message.text or "").strip().split(maxsplit=2)
    if len(parts) < 3 or not parts[2].strip():
        await work_reply(message, "Формат: <code>Р промокод КОД</code>", parse_mode="HTML")
        return
    code = parts[2].strip().upper()
    chat_id = message.chat.id
    uid = message.from_user.id
    await db.ensure_work_player(chat_id, uid)
    settings = await db.get_settings(chat_id)
    games = settings.get("games") or {}
    promos = games.get("work_promocodes") or {}
    promo = promos.get(code)
    if not promo:
        await work_reply(message, "Промокод не найден.", parse_mode="HTML")
        return
    uses = int(promo.get("uses") or 0)
    max_act = int(promo.get("max_activations") or 0)
    if max_act and uses >= max_act:
        await work_reply(message, "Промокод исчерпал лимит активаций.", parse_mode="HTML")
        return
    claimed = list(promo.get("claimed") or [])
    if uid in claimed:
        await work_reply(message, "Вы уже активировали этот промокод.", parse_mode="HTML")
        return
    amount = int(promo.get("amount") or 0)
    if amount <= 0:
        await work_reply(message, "Промокод недействителен.", parse_mode="HTML")
        return
    await db.work_adjust_balance(chat_id, uid, amount)
    claimed.append(uid)
    promos[code] = {
        **promo,
        "claimed": claimed,
        "uses": int(promo.get("uses") or 0) + 1,
    }
    games["work_promocodes"] = promos
    settings["games"] = games
    await db.save_settings(chat_id, settings)
    await work_reply(message,
        f"{e('🎟')} Промокод активирован! +{fmt_money(amount)}",
        parse_mode="HTML",
    )


@router.message(WorkSubCommand())
async def cmd_work_sub(message: Message):
    if not await _check_work_enabled(message):
        return
    low = (message.text or "").strip().lower()
    sub = low[2:].strip()
    uid = message.from_user.id
    chat_id = message.chat.id
    player, tier = await _ensure(chat_id, uid)

    if sub in ("профиль",):
        text = await _profile_text_full(player, tier, chat_id, uid)
        await work_reply(message,text, reply_markup=_menu_kb(uid), parse_mode="HTML")
        return
    if sub in ("работы", "работа"):
        await work_reply(message,
            "\n".join(_jobs_menu_lines(player)),
            reply_markup=_jobs_kb(player, tier, uid),
            parse_mode="HTML",
        )
        return
    if sub in ("бизнес", "бизнесы"):
        custom = await db.get_custom_business(chat_id, uid)
        lines = [
            f"{e('🏢')} <b>Бизнесы</b>\n",
            f"Баланс: <b>{fmt_money(int(player.get('balance') or 0))}</b>\n",
        ]
        owned = owned_business(tier, player.get("business_idx"))
        if owned:
            lines.append(f"Ваш бизнес: <b>{escape_html(owned.title)}</b>\n")
        if custom:
            lines.append(f"Свой бизнес: <b>{escape_html(custom['name'])}</b>\n")
        await work_reply(message,
            "\n".join(lines),
            reply_markup=_biz_kb(player, tier, uid, bool(custom)),
            parse_mode="HTML",
        )
        return
    if sub in ("форбс", "forbs"):
        lines = await _forbs_lines(message.bot, chat_id)
        await work_reply(message,
            "\n".join(lines),
            reply_markup=_forbs_kb(uid, player),
            parse_mode="HTML",
        )
        return
    if sub in ("нелегал",):
        last = player.get("last_robbery")
        rob_cd = _player_robbery_cd(player)
        cd_text = "готово"
        if last and time.time() - float(last) < rob_cd:
            left = int(rob_cd - (time.time() - float(last)))
            cd_text = f"{left // 86400}д {(left % 86400) // 3600}ч"
        treasury = await db.get_work_treasury(chat_id)
        lvl = int(player.get("level") or 1)
        rmax = _robbery_max_for_level(lvl)
        catch = catch_chance_pct(_player_upgrades(player))
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn("Ограбить казну", _cb("work:rob:start", uid), "🏛")],
                [ibtn("Меню", _cb("work:menu", uid), "◀️")],
            ]
        )
        await work_reply(message,
            f"{e('🕶')} <b>Нелегал</b>\n\n"
            f"Казна чата: <b>{fmt_money(treasury)}</b>\n"
            f"КД ограбления: <b>{cd_text}</b>\n"
            f"<i>Риск быть пойманным — {catch}%</i>\n"
            f"<i>Сумма: {fmt_money(ROBBERY_MIN)}–{fmt_money(rmax)}</i>",
            reply_markup=kb,
            parse_mode="HTML",
        )
        return
    if sub == "ограбить":
        from bot.utils.user_resolve import resolve_user_in_chat

        target = None
        if message.reply_to_message and message.reply_to_message.from_user:
            target = message.reply_to_message.from_user
        elif len(low.split()) >= 3:
            raw = low.split()[2]
            target = await resolve_user_in_chat(
                message.bot, chat_id, raw
            )
        if not target or target.is_bot or target.id == uid:
            await work_reply(message,
                "Формат: reply <code>Р ограбить</code>, "
                "<code>Р ограбить @user</code> или <code>Р ограбить тег</code>",
                reply_markup=_menu_kb(uid),
                parse_mode="HTML",
            )
            return
        last_pvp = player.get("last_robbery_pvp")
        if last_pvp and time.time() - float(last_pvp) < PVP_ROBBERY_COOLDOWN_SEC:
            left = int(PVP_ROBBERY_COOLDOWN_SEC - (time.time() - float(last_pvp)))
            await work_reply(message,
                f"КД PvP ограбления: <b>{left // 86400}д {(left % 86400) // 3600}ч</b>",
                reply_markup=_menu_kb(uid),
                parse_mode="HTML",
            )
            return
        target_player = await db.get_work_player(chat_id, target.id) or {}
        last_robbed = target_player.get("last_robbed_at")
        if last_robbed and time.time() - float(last_robbed) < PVP_VICTIM_COOLDOWN_SEC:
            left = int(PVP_VICTIM_COOLDOWN_SEC - (time.time() - float(last_robbed)))
            await work_reply(message,
                f"Эту цель нельзя ограбить ещё <b>{left // 86400}д {(left % 86400) // 3600}ч</b>.",
                reply_markup=_menu_kb(uid),
                parse_mode="HTML",
            )
            return
        target_balance = int(target_player.get("balance") or 0)
        if target_balance <= 0:
            await work_reply(message,
                "У цели нет средств для ограбления.",
                reply_markup=_menu_kb(uid),
                parse_mode="HTML",
            )
            return
        amount = int(target_balance * PVP_ROBBERY_PCT / 100)
        if amount > PVP_ROBBERY_CAP:
            amount = PVP_ROBBERY_CAP
        if amount <= 0:
            await work_reply(message,
                "У цели недостаточно средств.",
                reply_markup=_menu_kb(uid),
                parse_mode="HTML",
            )
            return
        target_name = escape_html(target.first_name or "Игрок")
        kb = await ask_confirm(
            user_id=uid,
            chat_id=chat_id,
            label=f"pvp_robbery:{target.id}:{amount}",
            payload={
                "kind": "pvp_robbery",
                "chat_id": chat_id,
                "target_id": target.id,
                "target_name": target_name,
                "robber_id": uid,
                "amount": amount,
                "original_message_id": message.message_id,
                "back_kb": _menu_kb(uid),
            },
        )
        await work_reply(
            message,
            f"{e('⚠️')} Подтвердите ограбление:\n"
            f"Цель: <b>{target_name}</b>\n"
            f"Сумма: <b>{fmt_money(amount)}</b>",
            reply_markup=kb,
            parse_mode="HTML",
        )
        return
    if sub == "казна":
        treasury = await db.get_work_treasury(chat_id)
        deposited, withdrawn = await db.work_treasury_stats_24h(chat_id)
        await work_reply(message,
            f"{e('🏛')} <b>Казна чата</b>\n\n"
            f"Баланс: <b>{fmt_money(treasury)}</b>\n\n"
            f"<blockquote>{e('📊')} <b>За последние 24 часа</b>\n"
            f"➕ Пополнено: <b>{fmt_money(deposited)}</b>\n"
            f"➖ Снято: <b>{fmt_money(withdrawn)}</b></blockquote>",
            reply_markup=_menu_kb(uid),
            parse_mode="HTML",
        )
        return
    if sub == "курс":
        await work_reply(message, await _rates_text(chat_id), parse_mode="HTML")
        return
    if sub == "ты кто":
        target_user = message.from_user
        if message.reply_to_message and message.reply_to_message.from_user:
            target_user = message.reply_to_message.from_user
        text = await _who_stats_text(message.bot, chat_id, target_user)
        await work_reply(message, text, reply_markup=_menu_kb(uid), parse_mode="HTML")
        return
    if sub.split()[0] in ("дать", "передать"):
        await _handle_work_transfer(message, chat_id, uid, player)
        return
    if sub == "улучшения":
        await work_reply(message,
            f"{e('⬆️')} <b>Улучшения</b>\nВыберите категорию:",
            reply_markup=_upgrades_menu_kb(uid),
            parse_mode="HTML",
        )
        return
    if sub in ("майнинг", "ферма"):
        data = await mine_tick(chat_id, uid)
        lines = [
            f"{e('⛏')} <b>Майнинг</b>",
            f"Баланс: <b>{fmt_money(int(player.get('balance') or 0))}</b>",
        ]
        if mining_equipped(data):
            hourly = mining_hourly_btc(data)
            lvl = int(data.get("upgrade_level") or 0)
            lines.append(f"Статус: <b>активна</b> (уровень {lvl})")
            lines.append(f"Доход: <b>{hourly:.2f} BTC/час</b>")
            lines.append(f"В ожидании: <b>{fmt_btc(int(data.get('pending_btc_cents') or 0))}</b>")
            lines.append(f"На кошельке: <b>{fmt_btc(int(data.get('mining_btc_cents') or 0))}</b>")
            cost = mining_upgrade_cost(lvl)
            lines.append(f"Улучшение: <b>{fmt_money(cost)}</b>")
            kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("Улучшить", _cb("work:mine:upg", uid), "⛏")],
                    [ibtn("Вывести", _cb("work:mine:withdraw", uid), "💸")],
                    [ibtn("Меню", _cb("work:menu", uid), "◀️")],
                ]
            )
        else:
            lines.append("Статус: <b>не собрана</b>")
            lines.append("Купите детали для сборки фермы:")
            for item in MINING_EQUIPMENT:
                bought = "✅ " if data.get(item["key"]) else "🔒 "
                lines.append(f"• {bought}{item['name']} — {fmt_money(item['cost'])}")
            kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("Купить детали", _cb("work:mine:buy", uid), "🛒")],
                    [ibtn("Меню", _cb("work:menu", uid), "◀️")],
                ]
            )
        await work_reply(message, "\n".join(lines), reply_markup=kb, parse_mode="HTML")
        return
    if sub in ("команды", "меню"):
        await work_reply(message,
            f"{e('📋')} <b>Команды мини-игры Р</b>\nВыберите категорию:",
            reply_markup=_commands_cats_kb(uid),
            parse_mode="HTML",
        )
        return


def _commands_text() -> str:
    return (
        f"{e('📋')} <b>Команды мини-игры Р</b>\n\n"
        "<code>Р</code> — поработать (смена)\n"
        "<code>Р профиль</code> — профиль игрока\n"
        "<code>Р работы</code> — устроиться на работу\n"
        "<code>Р бизнес</code> — купить бизнес / свой бизнес\n"
        "<code>Р форбс</code> — топ богачей\n"
        "<code>Р нелегал</code> — ограбление казны\n"
        "<code>Р казна</code> — баланс казны + статистика за 24ч\n"
        "<code>Р улучшения</code> — улучшения\n"
        "<code>Р команды</code> — этот список\n"
        "<code>Р майнинг</code> / <code>Р ферма</code> — майнинг BTC\n"
        "<code>Р дать</code> / <code>Р передать</code> — перевести деньги\n"
        "<code>Р ты кто</code> — статистика игрока\n\n"
        "<code>Курс</code> — курс $, GRAM и BTC\n"
        "<code>Обменять ₽ [сумма]</code> — купить $\n"
        "<code>Обменять $ [сумма]</code> — продать $\n"
        "<code>Обменять gram [₽]</code> — купить GRAM\n"
        "<code>Обменять gram [кол-во] g</code> — продать GRAM\n"
        "<code>Профит</code> — ваш плюс по $ и GRAM\n"
        "<code>К [сумма]</code> — казино (6/день, 20 сек)\n"
        "<code>К купить</code> — купить казино\n"
        "<code>Б инвайт</code> — reply, пригласить в свой бизнес\n"
        "<code>Р промокод [код]</code> — активировать промокод"
    )


async def _user_tag(bot, chat_id: int, user_id: int, user=None) -> str:
    """HTML-тег пользователя: @username, иначе кликабельное имя, иначе ID."""
    username = getattr(user, "username", None)
    name = None
    if user is not None:
        name = getattr(user, "full_name", None) or getattr(user, "first_name", None)
    if username is None and name is None:
        try:
            cm = await bot.get_chat_member(chat_id, user_id)
            username = cm.user.username
            name = cm.user.full_name or cm.user.first_name
        except Exception:
            pass
    if username:
        return f"@{username}"
    if name:
        return f'<a href="tg://user?id={user_id}">{escape_html(name)}</a>'
    return f"<code>{user_id}</code>"


async def _who_stats_text(bot, chat_id: int, user) -> str:
    """Компактная статистика игрока в мини-игре «Р»."""
    uid = user.id
    player, tier = await _ensure(chat_id, uid)
    tag = await _user_tag(bot, chat_id, uid, user)
    job = job_by_level(int(player.get("job_level") or 1))
    balance = int(player.get("balance") or 0)
    usd = usd_display(int(player.get("usd_cents") or 0))
    gram_cents = int(player.get("gram_cents") or 0)
    gram = fmt_gram(gram_cents / 100) if gram_cents else "0 GRAM"
    level = int(player.get("level") or 1)
    won = int(player.get("casino_total_won") or 0)
    lost = int(player.get("casino_total_lost") or 0)
    lines = [
        f"{e('👤')} <b>Кто такой</b> {tag}",
        "",
        f"{e('💼')} Работа: <b>{escape_html(job_label(job))}</b>",
        f"{e('⭐')} Уровень: <b>{level}</b>",
        f"{e('💰')} Баланс: <b>{fmt_money(balance)}</b> · <b>{usd}</b> · <b>{gram}</b>",
    ]
    biz = owned_business(tier, player.get("business_idx"))
    custom = await db.get_custom_business(chat_id, uid)
    if biz:
        lines.append(f"{e('🏢')} Бизнес: <b>{escape_html(biz.title)}</b>")
    if custom:
        lines.append(f"{e('🏢')} Свой бизнес: <b>{escape_html(custom['name'])}</b>")
    lines.append(
        f"{e('🎰')} Казино: выиграно <b>{fmt_money(won)}</b>, проиграно <b>{fmt_money(lost)}</b>"
    )
    return "\n".join(lines)


_TRANSFER_MIN = 1


async def _handle_work_transfer(message: Message, chat_id: int, uid: int, player: dict) -> None:
    """Команда «Р дать / Р передать» — перевод денег другому игроку."""
    from bot.utils.user_resolve import resolve_user_in_chat

    raw = (message.text or "").strip()
    # Отбрасываем «Р» и глагол (дать/передать).
    parts = raw.split()
    tokens = parts[2:] if len(parts) >= 2 else []

    target = None
    if message.reply_to_message and message.reply_to_message.from_user:
        target = message.reply_to_message.from_user

    amount_token = None
    target_token = None
    for tok in tokens:
        cleaned = tok.replace(" ", "").replace(".", "").replace("_", "").replace(",", "")
        if cleaned.isdigit():
            amount_token = cleaned
        elif target is None:
            target_token = tok

    if target is None and target_token:
        target = await resolve_user_in_chat(message.bot, chat_id, target_token)

    if amount_token is None:
        await work_reply(
            message,
            "Формат: reply <code>Р дать 5000</code> или <code>Р дать @user 5000</code>.",
            reply_markup=_menu_kb(uid),
            parse_mode="HTML",
        )
        return
    if not target or target.is_bot or target.id == uid:
        await work_reply(
            message,
            "Укажите получателя: ответом на сообщение или тегом (@user).",
            reply_markup=_menu_kb(uid),
            parse_mode="HTML",
        )
        return

    amount = int(amount_token)
    if amount < _TRANSFER_MIN:
        await work_reply(message, "Сумма должна быть больше нуля.", parse_mode="HTML")
        return
    balance = int(player.get("balance") or 0)
    if amount > balance:
        await work_reply(
            message,
            f"Недостаточно средств. Баланс: <b>{fmt_money(balance)}</b>.",
            parse_mode="HTML",
        )
        return

    if not await db.work_adjust_balance(chat_id, uid, -amount):
        await work_reply(message, "Не удалось списать средства.", parse_mode="HTML")
        return
    await db.ensure_work_player(chat_id, target.id)
    await db.work_adjust_balance(chat_id, target.id, amount)
    target_tag = await _user_tag(message.bot, chat_id, target.id, target)
    await work_reply(
        message,
        f"{e('💸')} Перевод выполнен: <b>{fmt_money(amount)}</b> → {target_tag}.",
        reply_markup=_menu_kb(uid),
        parse_mode="HTML",
    )


async def _rates_text(chat_id: int) -> str:
    """Красиво оформленное сообщение с игровыми курсами валют."""
    rate = await get_rate(chat_id)
    gram_rate = await get_ton_rub_rate()
    btc_rub = await get_btc_rub_rate()
    return (
        f"{e('🏦')} <b>Курсы валют</b>\n\n"
        f"<blockquote>"
        f"{e('💵')} <b>Доллар</b> — <code>{rate:.2f} ₽</code>\n"
        f"{e('💎')} <b>GRAM</b> — <code>{gram_rate:.2f} ₽</code>\n"
        f"₿ <b>Биткоин</b> — <code>{fmt_btc_rub(btc_rub)}</code> <i>за 1 BTC</i>"
        f"</blockquote>\n"
        f"<i>Курсы игровые и динамически меняются со временем.</i>"
    )


class WorkTextCommand(BaseFilter):
    _PATTERNS = (
        "курс",
        "профит",
        "р биржа",
        "к купить",
        "к старта",
        "к профиль",
    )

    async def __call__(self, message: Message) -> bool:
        if message.chat.type not in ("group", "supergroup"):
            return False
        text = (message.text or "").strip().lower()
        if text in self._PATTERNS:
            return True
        if re.match(r"^обменять\s*gram\s*\d+$", text, re.I):
            return True
        if re.match(r"^обменять\s*gram\s*\d+\s*g$", text, re.I):
            return True
        if re.match(r"^обменять\s*₽\s*\d+$", text, re.I):
            return True
        if re.match(r"^обменять\s*\$\s*\d+$", text, re.I):
            return True
        if re.match(r"^к\s+\d+$", text):
            return True
        if text == "б инвайт" and message.reply_to_message:
            return True
        return False


@router.message(WorkTextCommand())
async def work_text_commands(message: Message):
    if not await _check_work_enabled(message):
        return
    text = (message.text or "").strip()
    low = text.lower()
    chat_id = message.chat.id
    uid = message.from_user.id

    if low == "курс":
        await work_reply(message, await _rates_text(chat_id), parse_mode="HTML")
        return

    if low == "к старта":
        target_uid = uid
        if message.reply_to_message and message.reply_to_message.from_user:
            target_uid = message.reply_to_message.from_user.id
        text = await casino_stats_text(chat_id, target_uid)
        await work_reply(message, text, parse_mode="HTML")
        return

    if low == "к профиль":
        profile = await _casino_profile(chat_id, uid)
        if not profile:
            await work_reply(
                message,
                f"{e('🎰')} Казино не куплено или у вас нет доли.",
                parse_mode="HTML",
            )
            return
        text, kb = profile
        await work_reply(message, text, reply_markup=kb, parse_mode="HTML")
        return

    if low == "р биржа":
        from bot.services.work_game import rate_history_chart_image
        rate = await get_rate(chat_id)
        history = await get_rate_history(chat_id, 20)
        img = await rate_history_chart_image(chat_id, history)
        sent = await message.bot.send_photo(
            chat_id,
            BufferedInputFile(img, "rate.png"),
            caption=f"{e('📈')} График курса доллара за 20 часов",
            parse_mode="HTML",
        )
        await track_game_message(chat_id, sent.message_id)
        return

    if low == "профит":
        player, _ = await _ensure(chat_id, uid)
        rate = await get_rate(chat_id)
        gram_rate = await get_ton_rub_rate()
        cur_val, avg_buy, profit = calc_profit(player, rate)
        usd = int(player.get("usd_cents") or 0) / 100
        gram_cents = int(player.get("gram_cents") or 0)
        g_cur, g_avg, g_profit = calc_gram_profit(player, gram_rate)
        lines = [f"{e('📊')} <b>Профит</b>"]
        if usd > 0:
            sign = "+" if profit >= 0 else ""
            lines.extend([
                f"\n<b>$</b> Долларов: <b>{fmt_usd(usd)}</b>",
                f"Средняя покупка: <b>{avg_buy} ₽/$</b>",
                f"Сейчас продаст за: <b>{fmt_money(cur_val)}</b>",
                f"Профит: <b>{sign}{fmt_money(profit)}</b>",
            ])
        if gram_cents > 0:
            sign_g = "+" if g_profit >= 0 else ""
            lines.extend([
                f"\n<b>GRAM</b> Баланс: <b>{fmt_gram(gram_cents / 100)}</b>",
                f"Средняя покупка: <b>{g_avg} ₽/GRAM</b>",
                f"Сейчас продаст за: <b>{fmt_money(g_cur)}</b>",
                f"Профит: <b>{sign_g}{fmt_money(g_profit)}</b>",
            ])
        if usd <= 0 and gram_cents <= 0:
            await work_reply(message,"У вас нет $ и GRAM.", parse_mode="HTML")
            return
        await work_reply(message, "\n".join(lines), parse_mode="HTML")
        return

    m = re.match(r"^обменять\s*gram\s*(\d+)\s*g$", low, re.I)
    if m:
        grams = int(m.group(1))
        gram_rate = await get_ton_rub_rate()
        rub = int(grams * gram_rate)
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn("Подтвердить обмен", _cb(f"work:ex:gram_s:{grams}", uid), "✅")],
            ]
        )
        await work_reply(message,
            f"Обмен: {fmt_gram(grams)} → <b>{fmt_money(rub)}</b> по курсу {fmt_gram_rate(gram_rate)}",
            reply_markup=kb,
            parse_mode="HTML",
        )
        return

    m = re.match(r"^обменять\s*gram\s*(\d+)$", low, re.I)
    if m:
        rub = int(m.group(1))
        gram_rate = await get_ton_rub_rate()
        grams = rub / gram_rate
        if grams < 0.0001:
            await work_reply(message,"Слишком малая сумма.", parse_mode="HTML")
            return
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn("Подтвердить обмен", _cb(f"work:ex:gram_b:{rub}", uid), "✅")],
            ]
        )
        await work_reply(message,
            f"Обмен: {fmt_money(rub)} → <b>{fmt_gram(grams)}</b> по курсу {fmt_gram_rate(gram_rate)}",
            reply_markup=kb,
            parse_mode="HTML",
        )
        return

    m = re.match(r"^обменять\s*₽\s*(\d+)$", low, re.I)
    if m:
        rub = int(m.group(1))
        rate = await get_rate(chat_id)
        usd = int(rub / rate)
        if usd <= 0:
            await work_reply(message,"Слишком малая сумма.", parse_mode="HTML")
            return
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn("Подтвердить обмен", _cb(f"work:ex:rub:{rub}", uid), "✅")],
            ]
        )
        await work_reply(message,
            f"Обмен: {fmt_money(rub)} → <b>{fmt_usd(usd)}</b> по курсу {fmt_rate(rate)}",
            reply_markup=kb,
            parse_mode="HTML",
        )
        return

    m = re.match(r"^обменять\s*\$\s*(\d+)$", low, re.I)
    if m:
        usd = int(m.group(1))
        rate = await get_rate(chat_id)
        rub = int(usd * rate)
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn("Подтвердить обмен", _cb(f"work:ex:usd:{usd}", uid), "✅")],
            ]
        )
        await work_reply(message,
            f"Обмен: {fmt_usd(usd)} → <b>{fmt_money(rub)}</b> по курсу {fmt_rate(rate)}",
            reply_markup=kb,
            parse_mode="HTML",
        )
        return

    m = re.match(r"^к\s+(\d+)$", low)
    if m:
        bet = int(m.group(1))
        result = await play_casino(chat_id, uid, bet)
        if isinstance(result, str):
            await work_reply(message,result, parse_mode="HTML")
        else:
            msg, _ = result
            await work_reply(message,msg, parse_mode="HTML")
        return

    if low == "к купить":
        owner = await db.get_casino_owner(chat_id)
        player, _ = await _ensure(chat_id, uid)
        balance = int(player.get("balance") or 0)
        if not owner:
            if balance < CASINO_BUY_COST:
                await work_reply(message,
                    f"Нужно {fmt_money(CASINO_BUY_COST)} для покупки казино.",
                    parse_mode="HTML",
                )
                return
            kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn(f"Купить за {fmt_money(CASINO_BUY_COST)}", _cb("work:casino:buy", uid), "🎰")],
                ]
            )
            await work_reply(message,
                f"🎰 Купить казино за <b>{fmt_money(CASINO_BUY_COST)}</b>?\n"
                f"Вы будете управлять балансом казино и получать прибыль с проигрышей.",
                reply_markup=kb,
                parse_mode="HTML",
            )
            return
        if owner == uid:
            await work_reply(message,"Вы уже владелец казино.", parse_mode="HTML")
            return
        stakes = await db.get_casino_stakes(chat_id)
        if any(s["user_id"] == uid for s in stakes):
            await work_reply(message,"У вас уже есть доля в казино.", parse_mode="HTML")
            return
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn(f"Купить 3% за {fmt_money(CASINO_STAKE_COST)}", _cb("work:casino:stake", uid), "🎰")],
            ]
        )
        await work_reply(message,
            f"🎰 Казино уже куплено игроком <code>{owner}</code>.\n"
            f"Вы можете купить <b>3%</b> от проигрышей за "
            f"<b>{fmt_money(CASINO_STAKE_COST)}</b>.",
            reply_markup=kb,
            parse_mode="HTML",
        )
        return

    if low == "б инвайт" and message.reply_to_message and message.reply_to_message.from_user:
        target = message.reply_to_message.from_user
        if target.is_bot:
            await work_reply(message,"Нельзя пригласить бота.", parse_mode="HTML")
            return
        custom = await db.get_custom_business(chat_id, uid)
        if not custom:
            await work_reply(message,"Сначала создайте свой бизнес.", parse_mode="HTML")
            return
        if await db.count_business_employees(chat_id, uid) >= MAX_EMPLOYEES:
            await work_reply(message,f"Лимит работников: {MAX_EMPLOYEES}.", parse_mode="HTML")
            return
        if target.id == uid:
            await work_reply(message,"Нельзя пригласить себя.", parse_mode="HTML")
            return
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    ibtn("Устроиться", _cb(f"work:job:accept:{uid}", target.id), "✅"),
                    ibtn("Отказ", _cb(f"work:job:decline:{uid}", target.id), "❌"),
                ]
            ]
        )
        await work_reply(message,
            f"{escape_html(target.first_name or 'Игрок')}, "
            f"вас приглашают в бизнес <b>{escape_html(custom['name'])}</b>!",
            reply_markup=kb,
            parse_mode="HTML",
        )


@router.callback_query(F.data.startswith("work:"))
async def work_callbacks(c: CallbackQuery, state: FSMContext):
    base, ok = await ensure_callback_owner(c)
    if not ok:
        return
    if not c.message:
        await c.answer()
        return

    chat_id = c.message.chat.id
    uid = c.from_user.id
    parts = base.split(":")

    if base == "work:menu":
        await c.answer()
        player, tier = await _ensure(chat_id, uid)
        await work_edit(
            c.message,
            _menu_text(player, tier),
            reply_markup=_menu_kb(uid),
            parse_mode="HTML",
        )
        return

    if base == "work:jobs":
        await c.answer()
        player, tier = await _ensure(chat_id, uid)
        await work_edit(
            c.message,
            "\n".join(_jobs_menu_lines(player)),
            reply_markup=_jobs_kb(player, tier, uid),
            parse_mode="HTML",
        )
        return

    if parts[0] == "work" and parts[1] == "hire" and len(parts) == 3:
        try:
            level = int(parts[2])
        except ValueError:
            await c.answer("Ошибка.", show_alert=True)
            return
        player, tier = await _ensure(chat_id, uid)
        job = next((j for j in JOBS if j.level == level), None)
        if not job:
            await c.answer("Работа не найдена.", show_alert=True)
            return
        cur = int(player.get("job_level") or 1)
        if level <= cur:
            if level == cur:
                await c.answer("Вы уже на этой работе.", show_alert=True)
            else:
                await c.answer("Вы уже прошли эту работу.", show_alert=True)
            return
        balance = int(player.get("balance") or 0)
        if job.hire_cost > balance:
            await c.answer(
                f"Нужно {fmt_money(job.hire_cost)}, у вас {fmt_money(balance)}.",
                show_alert=True,
            )
            return
        balance_before = balance
        ok_h = await db.work_hire(chat_id, uid, level, job.hire_cost)
        if not ok_h:
            await c.answer("Не удалось устроиться.", show_alert=True)
            return
        await add_purchase_tax(chat_id, job.hire_cost)
        await c.answer(f"Вы устроились: {job.title}!")
        player = await db.get_work_player(chat_id, uid)
        debited = fmt_hire_cost(job) if job.hire_cost else "0 ₽"
        await work_edit(
            c.message,
            f"{e('✅')} Вы устроились на работу <b>{escape_html(job_label(job))}</b>!\n"
            f"Списано: <b>{debited}</b>\n"
            f"Зарплата за смену: <b>{fmt_salary_range(job)}</b>\n"
            f"Баланс: <b>{fmt_money(int(player.get('balance') or 0))}</b> "
            f"(было {fmt_money(balance_before)})",
            reply_markup=_back_kb(uid),
            parse_mode="HTML",
        )
        return

    if base == "work:biz":
        await c.answer()
        player, tier = await _ensure(chat_id, uid)
        custom = await db.get_custom_business(chat_id, uid)
        lines = [
            f"{e('🏢')} <b>Бизнесы</b>\n",
            f"Баланс: <b>{fmt_money(int(player.get('balance') or 0))}</b>\n",
        ]
        owned = owned_business(tier, player.get("business_idx"))
        if owned:
            lines.append(f"Ваш бизнес: <b>{escape_html(owned.title)}</b>\n")
        elif not custom:
            lines.append("<i>Купите один из доступных вам бизнесов.</i>\n")
        if custom:
            lines.append(f"Свой бизнес: <b>{escape_html(custom['name'])}</b>\n")
        await work_edit(
            c.message,
            "\n".join(lines),
            reply_markup=_biz_kb(player, tier, uid, bool(custom)),
            parse_mode="HTML",
        )
        return

    if parts[0] == "work" and parts[1] == "buy" and len(parts) == 3:
        try:
            idx = int(parts[2])
        except ValueError:
            await c.answer("Ошибка.", show_alert=True)
            return
        player, tier = await _ensure(chat_id, uid)
        if player.get("business_idx") is not None:
            await c.answer("У вас уже есть бизнес.", show_alert=True)
            return
        biz = next((b for b in businesses_for_tier(tier) if b.idx == idx), None)
        if not biz:
            await c.answer("Бизнес недоступен.", show_alert=True)
            return
        balance = int(player.get("balance") or 0)
        if balance < biz.price:
            await c.answer(
                f"Нужно {fmt_money(biz.price)}, у вас {fmt_money(balance)}.",
                show_alert=True,
            )
            return
        ok_b = await db.work_buy_business(chat_id, uid, idx, biz.price)
        if not ok_b:
            await c.answer("Не удалось купить.", show_alert=True)
            return
        await add_purchase_tax(chat_id, biz.price)
        await c.answer(f"Куплен: {biz.title}!")
        player = await db.get_work_player(chat_id, uid)
        await work_edit(
            c.message,
            f"{e('✅')} Вы купили <b>{escape_html(biz.title)}</b>!\n"
            f"Доход при «Р»: {fmt_money(biz.income_min)}–{fmt_money(biz.income_max)}\n"
            f"Баланс: <b>{fmt_money(int(player.get('balance') or 0))}</b>",
            reply_markup=_back_kb(uid),
            parse_mode="HTML",
        )
        return

    if base == "work:profile":
        await c.answer()
        player, tier = await _ensure(chat_id, uid)
        text = await _profile_text_full(player, tier, chat_id, uid)
        await work_edit(
            c.message, text, reply_markup=_menu_kb(uid), parse_mode="HTML"
        )
        return

    if base == "work:commands":
        await c.answer()
        await work_edit(
            c.message,
            f"{e('📋')} <b>Команды мини-игры Р</b>\nВыберите категорию:",
            reply_markup=_commands_cats_kb(uid),
            parse_mode="HTML",
        )
        return

    if base == "work:commands:all":
        await c.answer()
        text = _commands_text()
        kb = _back_kb(uid)
        await work_edit(
            c.message,
            text,
            reply_markup=kb,
            parse_mode="HTML",
        )
        return

    if base.startswith("work:commands:cat:"):
        await c.answer()
        cat = base.split(":")[3]
        text = _COMMANDS_CATS.get(cat, "Категория не найдена.")
        kb = _commands_cats_kb(uid)
        await work_edit(
            c.message,
            text,
            reply_markup=kb,
            parse_mode="HTML",
        )
        return

    if base == "work:forbs":
        await c.answer()
        player, _ = await _ensure(chat_id, uid)
        await work_edit(
            c.message,
            "\n".join(await _forbs_lines(c.bot, chat_id)),
            reply_markup=_forbs_kb(uid, player),
            parse_mode="HTML",
        )
        return

    if base == "work:forbs:pay":
        player, _ = await _ensure(chat_id, uid)
        if int(player.get("forbes_paid") or 0):
            await c.answer("Отображение уже оплачено.", show_alert=True)
            return
        balance = int(player.get("balance") or 0)
        if balance < FORBES_COST:
            await c.answer(
                f"Нужно {fmt_money(FORBES_COST)}, у вас {fmt_money(balance)}.",
                show_alert=True,
            )
            return
        ok_p = await db.work_forbes_pay(chat_id, uid, FORBES_COST)
        if not ok_p:
            await c.answer("Не удалось оплатить отображение.", show_alert=True)
            return
        await c.answer("Вы в Forbs!")
        await work_edit(
            c.message,
            "\n".join(await _forbs_lines(c.bot, chat_id, paid_note=True)),
            reply_markup=_back_kb(uid),
            parse_mode="HTML",
        )
        return

    if base == "work:illegal":
        await c.answer()
        player, _ = await _ensure(chat_id, uid)
        last = player.get("last_robbery")
        rob_cd = _player_robbery_cd(player)
        cd_text = "готово"
        if last and time.time() - float(last) < rob_cd:
            left = int(rob_cd - (time.time() - float(last)))
            cd_text = f"{left // 86400}д {(left % 86400) // 3600}ч"
        treasury = await db.get_work_treasury(chat_id)
        lvl = int(player.get("level") or 1)
        rmax = _robbery_max_for_level(lvl)
        catch = catch_chance_pct(_player_upgrades(player))
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn("Ограбить казну", _cb("work:rob:start", uid), "🏛")],
                [ibtn("Меню", _cb("work:menu", uid), "◀️")],
            ]
        )
        await work_edit(
            c.message,
            f"{e('🕶')} <b>Нелегал</b>\n\n"
            f"Казна чата: <b>{fmt_money(treasury)}</b>\n"
            f"КД ограбления: <b>{cd_text}</b>\n"
            f"<i>Риск быть пойманным — {catch}%</i>\n"
            f"<i>Сумма: {fmt_money(ROBBERY_MIN)}–{fmt_money(rmax)}</i>",
            reply_markup=kb,
            parse_mode="HTML",
        )
        return

    if base == "work:rob:start":
        player, _ = await _ensure(chat_id, uid)
        last = player.get("last_robbery")
        rob_cd = _player_robbery_cd(player)
        if last and time.time() - float(last) < rob_cd:
            await c.answer("Ограбление на кд, терпи.", show_alert=True)
            return
        treasury = await db.get_work_treasury(chat_id)
        lvl = int(player.get("level") or 1)
        rmax = _robbery_max_for_level(lvl)
        if treasury < ROBBERY_MIN:
            await c.answer("В казне недостаточно средств.", show_alert=True)
            return
        stolen = random.randint(ROBBERY_MIN, min(rmax, treasury))
        await db.work_update_player_fields(chat_id, uid, last_robbery=time.time())
        catch_pct = catch_chance_pct(_player_upgrades(player))
        if random.random() < catch_pct / 100:
            RobberyPendingService.set_treasury((chat_id, uid), {"stolen": stolen})
            kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        ibtn("Сьебаться", _cb("work:rob:escape", uid), "🏃"),
                        ibtn("Сдаться", _cb("work:rob:caught", uid), "🚨"),
                    ]
                ]
            )
            await work_edit(
                c.message,
                f"{e('🚨')} Вас заметили! Вы украли <b>{fmt_money(stolen)}</b> из казны.\n"
                f"Выберите — 50/50:",
                reply_markup=kb,
                parse_mode="HTML",
            )
            await c.answer()
            return
        ok = await db.work_rob_from_treasury(chat_id, uid, stolen)
        if not ok:
            await c.answer("Не удалось ограбить казну.", show_alert=True)
            return
        await work_edit(
            c.message,
            f"{e('💰')} Ограбление успешно! Из казны украдено <b>{fmt_money(stolen)}</b>.",
            reply_markup=_back_kb(uid),
            parse_mode="HTML",
        )
        await c.answer()
        return

    if base == "work:rob:escape":
        pending = RobberyPendingService.pop_treasury((chat_id, uid), None)
        if not pending:
            await c.answer("Нет активного ограбления.", show_alert=True)
            return
        stolen = pending["stolen"]
        if random.random() < 0.5:
            ok = await db.work_rob_from_treasury(chat_id, uid, stolen)
            if not ok:
                await c.answer("В казне уже нет этой суммы.", show_alert=True)
                return
            await work_edit(
                c.message,
                f"{e('🏃')} Вы сбежали с <b>{fmt_money(stolen)}</b> из казны!",
                reply_markup=_back_kb(uid),
                parse_mode="HTML",
            )
        else:
            balance = int((await db.get_work_player(chat_id, uid) or {}).get("balance") or 0)
            fine = int(balance * 0.20)
            if fine:
                await db.work_adjust_balance(chat_id, uid, -fine)
            await work_edit(
                c.message,
                f"{e('🚔')} Вас поймали! Штраф {fmt_money(fine)}.",
                reply_markup=_back_kb(uid),
                parse_mode="HTML",
            )
        await c.answer()
        return

    if base == "work:rob:caught":
        pending = RobberyPendingService.pop_treasury((chat_id, uid), None)
        if not pending:
            await c.answer("Нет активного ограбления.", show_alert=True)
            return
        stolen = pending["stolen"]
        r = random.random()
        if r < 0.33:
            await work_edit(
                c.message,
                f"{e('🤝')} Вас помиловали, но конфисковали украденное.\n"
                f"Потеряно: <b>{fmt_money(stolen)}</b>.",
                reply_markup=_back_kb(uid),
                parse_mode="HTML",
            )
        elif r < 0.66:
            ok = await db.work_rob_from_treasury(chat_id, uid, stolen)
            if not ok:
                await c.answer("В казне уже нет этой суммы.", show_alert=True)
                return
            await work_edit(
                c.message,
                f"{e('🤝')} Вас помиловали! Оставили украденное.\n"
                f"Получено: <b>{fmt_money(stolen)}</b>.",
                reply_markup=_back_kb(uid),
                parse_mode="HTML",
            )
        else:
            balance = int((await db.get_work_player(chat_id, uid) or {}).get("balance") or 0)
            fine = int(balance * 0.15)
            if fine > 0:
                await db.work_adjust_balance(chat_id, uid, -fine)
                await db.work_add_treasury(chat_id, fine)
            await work_edit(
                c.message,
                f"{e('🚔')} Вас не помиловали!\n"
                f"Штраф: <b>{fmt_money(fine)}</b> → казна.",
                reply_markup=_back_kb(uid),
                parse_mode="HTML",
            )
        await c.answer()
        return

    if base == "work:rob:pvp:fight":
        key = (chat_id, uid)
        pending = RobberyPendingService.pop_pvp(key)
        if not pending:
            await c.answer("Нет активного ограбления.", show_alert=True)
            return
        robber_id = pending["robber_id"]
        amount = pending["amount"]
        if random.random() < 0.5:
            robber = await db.get_work_player(chat_id, robber_id) or {}
            robber_balance = int(robber.get("balance") or 0)
            recover = min(amount, robber_balance)
            if recover <= 0:
                await c.answer("Грабитель уже потратил украденное.", show_alert=True)
                return
            if not await db.work_adjust_balance(chat_id, robber_id, -recover):
                await c.answer("Не удалось вернуть средства.", show_alert=True)
                return
            if not await db.work_adjust_balance(chat_id, uid, recover):
                await db.work_adjust_balance(chat_id, robber_id, recover)
                await c.answer("Не удалось вернуть средства.", show_alert=True)
                return
            robber = await db.get_work_player(chat_id, robber_id) or {}
            robber_balance = int(robber.get("balance") or 0)
            fine = int(robber_balance * 0.05)
            if fine > 0:
                await db.work_adjust_balance(chat_id, robber_id, -fine)
                await db.work_add_treasury(chat_id, fine)
            await work_edit(
                c.message,
                f"{e('🛡')} Вы отбили грабителя! Деньги возвращены <b>{fmt_money(recover)}</b>.\n"
                f"Штраф с грабителя: <b>{fmt_money(fine)}</b> → казна.",
                reply_markup=_back_kb(uid),
                parse_mode="HTML",
            )
            try:
                await c.bot.send_message(
                    robber_id,
                    f"{e('🚨')} <b>{escape_html(c.from_user.first_name or 'Игрок')}</b> отбил вас "
                    f"и вернул <b>{fmt_money(recover)}</b>!\n"
                    f"Штраф: <b>{fmt_money(fine)}</b> → казна.",
                    parse_mode="HTML",
                )
            except Exception:
                pass
        else:
            await work_edit(
                c.message,
                f"{e('💸')} Вы не смогли отбить грабителя! Деньги украдены окончательно.\n"
                f"Потеряно: <b>{fmt_money(amount)}</b>.",
                reply_markup=_back_kb(uid),
                parse_mode="HTML",
            )
            try:
                await c.bot.send_message(
                    robber_id,
                    f"{e('💰')} <b>{escape_html(c.from_user.first_name or 'Игрок')}</b> не смог вас отбить!\n"
                    f"Деньги ваши: <b>{fmt_money(amount)}</b>.",
                    parse_mode="HTML",
                )
            except Exception:
                pass
        await c.answer()
        return

    if base == "work:custom:start":
        player, _ = await _ensure(chat_id, uid)
        if await db.get_custom_business(chat_id, uid):
            await c.answer("У вас уже есть свой бизнес.", show_alert=True)
            return
        if int(player.get("balance") or 0) < CUSTOM_BIZ_COST:
            await c.answer(f"Нужно {fmt_money(CUSTOM_BIZ_COST)}.", show_alert=True)
            return
        await state.set_state(WorkBizStates.waiting_name)
        await state.update_data(work_biz_chat=chat_id)
        await work_edit(
            c.message,
            f"Введите название бизнеса (3–32 символа).\n"
            f"Стоимость: <b>{fmt_money(CUSTOM_BIZ_COST)}</b>",
            parse_mode="HTML",
        )
        await c.answer()
        return

    if parts[0] == "work" and parts[1] == "ex":
        rate = await get_rate(chat_id)
        if parts[2] == "rub" and len(parts) == 4:
            rub = int(parts[3])
            ok_ex = await db.work_exchange_rub_to_usd(chat_id, uid, rub, rate)
            if not ok_ex:
                await c.answer("Не удалось обменять.", show_alert=True)
                return
            usd = int(rub / rate)
            await c.answer("Обмен выполнен!")
            await work_edit(
                c.message,
                f"{e('✅')} Обменено {fmt_money(rub)} → <b>{fmt_usd(usd)}</b>",
                parse_mode="HTML",
            )
            return
        if parts[2] == "usd" and len(parts) == 4:
            usd = int(parts[3])
            rub = int(usd * rate)
            ok_ex = await db.work_exchange_usd_to_rub(chat_id, uid, usd, rate)
            if not ok_ex:
                await c.answer("Не удалось обменять.", show_alert=True)
                return
            await c.answer("Обмен выполнен!")
            await work_edit(
                c.message,
                f"{e('✅')} Обменено {fmt_usd(usd)} → <b>{fmt_money(rub)}</b>",
                parse_mode="HTML",
            )
            return
        if parts[2] == "gram_b" and len(parts) == 4:
            rub = int(parts[3])
            gram_rate = await get_ton_rub_rate()
            ok_ex = await db.work_exchange_rub_to_gram(chat_id, uid, rub, gram_rate)
            if not ok_ex:
                await c.answer("Не удалось обменять.", show_alert=True)
                return
            grams = rub / gram_rate
            await c.answer("Обмен выполнен!")
            await work_edit(
                c.message,
                f"{e('✅')} Обменено {fmt_money(rub)} → <b>{fmt_gram(grams)}</b>",
                parse_mode="HTML",
            )
            return
        if parts[2] == "gram_s" and len(parts) == 4:
            grams = int(parts[3])
            gram_rate = await get_ton_rub_rate()
            ok_ex = await db.work_exchange_gram_to_rub(chat_id, uid, grams, gram_rate)
            if not ok_ex:
                await c.answer("Не удалось обменять.", show_alert=True)
                return
            rub = int(grams * gram_rate)
            await c.answer("Обмен выполнен!")
            await work_edit(
                c.message,
                f"{e('✅')} Обменено {fmt_gram(grams)} → <b>{fmt_money(rub)}</b>",
                parse_mode="HTML",
            )
            return

    if base == "work:casino:buy":
        player, _ = await _ensure(chat_id, uid)
        if int(player.get("balance") or 0) < CASINO_BUY_COST:
            await c.answer("Недостаточно средств.", show_alert=True)
            return
        if not await db.work_adjust_balance(chat_id, uid, -CASINO_BUY_COST):
            await c.answer("Ошибка.", show_alert=True)
            return
        if not await db.set_casino_owner(chat_id, uid):
            await db.work_adjust_balance(chat_id, uid, CASINO_BUY_COST)
            await c.answer("Казино уже куплено.", show_alert=True)
            return
        await add_purchase_tax(chat_id, CASINO_BUY_COST)
        await c.answer("Казино куплено!")
        await work_edit(
            c.message,
            f"{e('🎰')} Вы купили казино!\n"
            f"Откройте <code>К профиль</code> для управления.",
            reply_markup=_casino_mgmt_kb(uid, True, False),
            parse_mode="HTML",
        )
        return

    if base == "work:casino:mgmt":
        profile = await _casino_profile(chat_id, uid)
        if not profile:
            await c.answer("Нет доступа.", show_alert=True)
            return
        text, kb = profile
        await c.answer()
        await work_edit(c.message, text, reply_markup=kb, parse_mode="HTML")
        return

    if base == "work:casino:deposit":
        owner = await db.get_casino_owner(chat_id)
        if owner != uid:
            await c.answer("Только владелец.", show_alert=True)
            return
        await state.set_state(WorkCasinoStates.waiting_deposit)
        await state.update_data(casino_chat_id=chat_id)
        await c.answer()
        await work_edit(
            c.message,
            f"{e('💰')} Введите сумму пополнения казино (₽):",
            parse_mode="HTML",
        )
        return

    if base == "work:casino:withdraw":
        owner = await db.get_casino_owner(chat_id)
        if owner != uid:
            await c.answer("Только владелец.", show_alert=True)
            return
        await state.set_state(WorkCasinoStates.waiting_withdraw)
        await state.update_data(casino_chat_id=chat_id)
        await c.answer()
        await work_edit(
            c.message,
            f"{e('💸')} Введите сумму вывода из казино (₽):",
            parse_mode="HTML",
        )
        return

    if base == "work:casino:share_out":
        from bot.services.casino_ownership import withdraw_share_earnings

        ok, msg = await withdraw_share_earnings(chat_id, uid)
        await c.answer(msg[:200], show_alert=not ok)
        if ok:
            profile = await _casino_profile(chat_id, uid)
            if profile:
                text, kb = profile
                await work_edit(c.message, text, reply_markup=kb, parse_mode="HTML")
        return

    if base == "work:casino:stake":
        player, _ = await _ensure(chat_id, uid)
        if int(player.get("balance") or 0) < CASINO_STAKE_COST:
            await c.answer("Недостаточно средств.", show_alert=True)
            return
        if not await db.work_adjust_balance(chat_id, uid, -CASINO_STAKE_COST):
            await c.answer("Ошибка.", show_alert=True)
            return
        if not await db.add_casino_stake(chat_id, uid):
            await db.work_adjust_balance(chat_id, uid, CASINO_STAKE_COST)
            await c.answer("Не удалось купить долю.", show_alert=True)
            return
        await add_purchase_tax(chat_id, CASINO_STAKE_COST)
        await c.answer("Доля куплена!")
        await work_edit(
            c.message,
            f"{e('🎰')} Вы купили <b>3%</b> от проигрышей в казино!",
            parse_mode="HTML",
        )
        return

    if base == "work:upg:menu":
        await c.answer()
        await work_edit(
            c.message,
            f"{e('⬆️')} <b>Улучшения</b>\nВыберите категорию:",
            reply_markup=_upgrades_menu_kb(uid),
            parse_mode="HTML",
        )
        return

    if parts[0] == "work" and parts[1] == "upg" and parts[2] == "cat" and len(parts) >= 4:
        cat = parts[3]
        await c.answer()
        player, _ = await _ensure(chat_id, uid)
        await work_edit(
            c.message,
            _upgrades_cat_text(cat, player),
            reply_markup=_upgrades_cat_kb(cat, player, uid),
            parse_mode="HTML",
        )
        return

    if parts[0] == "work" and parts[1] == "upg" and parts[2] == "buy" and len(parts) >= 4:
        kind = parts[3]
        msg = await _buy_upgrade(chat_id, uid, kind)
        await c.answer(msg[:200], show_alert=len(msg) > 60)
        player, _ = await _ensure(chat_id, uid)
        cat_map = {
            "biz_slot": "biz",
            "work_income": "job",
            "work_cd": "job",
            "casino_limit": "casino",
            "illegal_stealth": "ill",
            "illegal_cd": "ill",
        }
        cat = cat_map.get(kind, "job")
        await work_edit(
            c.message,
            _upgrades_cat_text(cat, player),
            reply_markup=_upgrades_cat_kb(cat, player, uid),
            parse_mode="HTML",
        )
        return

    if parts[0] == "work" and parts[1] == "job":
        action = parts[2] if len(parts) > 2 else ""
        owner_id = int(parts[3]) if len(parts) > 3 else 0
        if action == "accept":
            player_slots = max(1, int((await db.get_work_player(chat_id, uid) or {}).get("business_slots") or 1))
            if await db.count_employee_jobs(chat_id, uid) >= player_slots:
                await c.answer(f"Лимит: {player_slots} бизнеса.", show_alert=True)
                return
            if not await db.add_business_job(chat_id, owner_id, uid):
                await c.answer("Не удалось устроиться.", show_alert=True)
                return
            custom = await db.get_custom_business(chat_id, owner_id)
            await c.answer("Вы устроились!")
            await work_edit(
                c.message,
                f"{e('✅')} Вы устроились в "
                f"<b>{escape_html(custom['name'] if custom else 'бизнес')}</b>!",
                parse_mode="HTML",
            )
            return
        if action == "decline":
            await c.answer("Отказ.")
            await work_edit(c.message, "Вы отказались от предложения.", parse_mode="HTML")
            return

    if base == "work:mine:buy":
        await c.answer()
        data = await ensure_mining_fields(chat_id, uid)
        rows = []
        for item in MINING_EQUIPMENT:
            rows.append(
                [
                    ibtn(
                        f"{item['name']} — {fmt_money(item['cost'])}",
                        _cb(f"work:mine:buy_item:{item['key']}", uid),
                        "✅" if data.get(item["key"]) else "🛒",
                    )
                ]
            )
        rows.append([ibtn("Назад", _cb("work:menu", uid), "◀️")])
        await work_edit(
            c.message,
            f"{e('⛏')} <b>Майнинг — магазин</b>\n"
            f"Баланс: <b>{fmt_money(int((await db.get_work_player(chat_id, uid) or {}).get('balance') or 0))}</b>",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )
        return

    if parts[0] == "work" and parts[1] == "mine" and parts[2] == "buy_item" and len(parts) == 4:
        key = parts[3]
        ok, msg = await buy_mining_equipment(chat_id, uid, key)
        await c.answer(msg[:200], show_alert=not ok)
        data = await ensure_mining_fields(chat_id, uid)
        player = await db.get_work_player(chat_id, uid)
        lines = [
            f"{e('⛏')} <b>Майнинг</b>",
            f"Баланс: <b>{fmt_money(int(player.get('balance') or 0))}</b>",
        ]
        if mining_equipped(data):
            lines.append("Статус: <b>активна</b>")
            lines.append(f"В ожидании: <b>{fmt_btc(int(data.get('pending_btc_cents') or 0))}</b>")
            kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("Улучшить", _cb("work:mine:upg", uid), "⛏")],
                    [ibtn("Вывести", _cb("work:mine:withdraw", uid), "💸")],
                    [ibtn("Меню", _cb("work:menu", uid), "◀️")],
                ]
            )
        else:
            lines.append("Статус: <b>не собрана</b>")
            kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [ibtn("Купить детали", _cb("work:mine:buy", uid), "🛒")],
                    [ibtn("Меню", _cb("work:menu", uid), "◀️")],
                ]
            )
        await work_edit(c.message, "\n".join(lines), reply_markup=kb, parse_mode="HTML")
        return

    if base == "work:mine:upg":
        ok, msg = await upgrade_mining(chat_id, uid)
        await c.answer(msg[:200], show_alert=not ok)
        data = await ensure_mining_fields(chat_id, uid)
        player = await db.get_work_player(chat_id, uid)
        lvl = int(data.get("upgrade_level") or 0)
        lines = [
            f"{e('⛏')} <b>Майнинг</b> — улучшения",
            f"Уровень: <b>{lvl}</b>",
            f"Доход: <b>{mining_hourly_btc(data):.2f} BTC/час</b>",
            f"Следующее: <b>{fmt_money(mining_upgrade_cost(lvl))}</b>",
            f"Баланс: <b>{fmt_money(int(player.get('balance') or 0))}</b>",
        ]
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn("Улучшить", _cb("work:mine:upg", uid), "⛏")],
                [ibtn("Вывести", _cb("work:mine:withdraw", uid), "💸")],
                [ibtn("Назад", _cb("work:menu", uid), "◀️")],
            ]
        )
        await work_edit(c.message, "\n".join(lines), reply_markup=kb, parse_mode="HTML")
        return

    if base == "work:mine:withdraw":
        data = await ensure_mining_fields(chat_id, uid)
        pending = int(data.get("pending_btc_cents") or 0)
        if pending <= 0:
            await c.answer("Нет BTC для вывода.", show_alert=True)
            return
        await c.answer()
        rate = await get_btc_usd_rate()
        btc = pending / 100
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    ibtn("Отмыть", _cb("work:mine:withdraw:confirm", uid), "🔄"),
                    ibtn("Отмена", _cb("work:mine:withdraw:cancel", uid), "❌"),
                ]
            ]
        )
        await work_edit(
            c.message,
            f"{e('💸')} <b>Вывод BTC</b>\n"
            f"Сумма: <b>{fmt_btc(pending)}</b>\n"
            f"Примерно: <b>{fmt_money(int(btc * rate * 90))}</b> по курсу\n"
            f"50/50 шанс отмыва. При провале — штраф 15% от баланса в казну.",
            reply_markup=kb,
            parse_mode="HTML",
        )
        return

    if base == "work:mine:withdraw:confirm":
        ok, msg = await withdraw_mining(chat_id, uid)
        await c.answer(msg[:200], show_alert=not ok)
        data = await ensure_mining_fields(chat_id, uid)
        player = await db.get_work_player(chat_id, uid)
        lines = [
            f"{e('⛏')} <b>Майнинг</b>",
            f"Баланс: <b>{fmt_money(int(player.get('balance') or 0))}</b>",
            f"На кошельке: <b>{fmt_btc(int(data.get('mining_btc_cents') or 0))}</b>",
            f"В ожидании: <b>{fmt_btc(int(data.get('pending_btc_cents') or 0))}</b>",
        ]
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [ibtn("Вывести", _cb("work:mine:withdraw", uid), "💸")],
                [ibtn("Меню", _cb("work:menu", uid), "◀️")],
            ]
        )
        await work_edit(c.message, "\n".join(lines), reply_markup=kb, parse_mode="HTML")
        return

    if base == "work:mine:withdraw:cancel":
        await c.answer("Отменено.")
        await c.message.edit_text(
            c.message.text + "\n\n❌ Отменено.",
            reply_markup=_back_kb(uid),
            parse_mode="HTML",
        )
        return

    await c.answer()


@router.message(WorkBizStates.waiting_name, F.chat.type.in_({"group", "supergroup"}))
async def work_biz_name(message: Message, state: FSMContext):
    name = (message.text or "").strip()
    if len(name) < 3 or len(name) > 32:
        await work_reply(message,"Название: от 3 до 32 символов.")
        return
    data = await state.get_data()
    chat_id = data.get("work_biz_chat") or message.chat.id
    uid = message.from_user.id
    ok = await db.create_custom_business(chat_id, uid, name, CUSTOM_BIZ_COST)
    await state.clear()
    if not ok:
        await work_reply(message,"Не удалось создать бизнес (средства или уже есть).")
        return
    await add_purchase_tax(chat_id, CUSTOM_BIZ_COST)
    await work_reply(message,
        f"{e('🏪')} Бизнес <b>{escape_html(name)}</b> создан!\n"
        f"Доход при «Р»: {fmt_money(CUSTOM_BIZ_MIN)}–{fmt_money(CUSTOM_BIZ_MAX)} "
        f"(+{OWNER_BONUS_PCT}% за работника)\n"
        f"Приглашайте: reply + <code>Б инвайт</code>",
        parse_mode="HTML",
    )


P_CMD_RE = re.compile(r"^p\s+(\d+)\s+(\d+)$", re.I)
P_DEBT_RE = re.compile(r"^p\s+debt\s+(\d+)\s+(\d+)\s+(\d+)$", re.I)


@router.message(F.text.regexp(P_CMD_RE))
async def p_transfer_cmd(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return
    if not await can_use_moderation(message.bot, message.chat.id, message.from_user.id):
        await work_reply(message, "Нет прав.")
        return
    m = P_CMD_RE.match((message.text or "").strip())
    if not m:
        return
    target_id = int(m.group(1))
    amount = int(m.group(2))
    chat_id = message.chat.id
    uid = message.from_user.id
    if target_id == uid:
        await work_reply(message, "Нельзя перевести самому себе.")
        return
    sender = await db.get_work_player(chat_id, uid)
    if not sender or int(sender.get("balance") or 0) < amount:
        await work_reply(message, "Недостаточно средств.")
        return
    ok = await db.work_adjust_balance(chat_id, uid, -amount)
    if not ok:
        await work_reply(message, "Не удалось списать.")
        return
    await db.work_adjust_balance(chat_id, target_id, amount)
    try:
        target_cm = await message.bot.get_chat_member(chat_id, target_id)
        target_name = target_cm.user.first_name or str(target_id)
    except Exception:
        target_name = str(target_id)
    await work_reply(message, f"{e('✅')} {amount} → {target_name}.")


@router.message(F.text.regexp(P_DEBT_RE))
async def p_debt_cmd(message: Message):
    if message.chat.type not in ("group", "supergroup"):
        return
    if not await can_use_moderation(message.bot, message.chat.id, message.from_user.id):
        await work_reply(message, "Нет прав.")
        return
    m = P_DEBT_RE.match((message.text or "").strip())
    if not m:
        return
    target_id = int(m.group(1))
    amount = int(m.group(2))
    days = int(m.group(3))
    chat_id = message.chat.id
    uid = message.from_user.id
    if target_id == uid:
        await work_reply(message, "Нельзя дать в долг самому себе.")
        return
    debt_id = await db.add_debt(chat_id, uid, target_id, amount, days)
    try:
        target_cm = await message.bot.get_chat_member(chat_id, target_id)
        target_name = target_cm.user.first_name or str(target_id)
    except Exception:
        target_name = str(target_id)
    await work_reply(message, f"{e('✅')} Долг {fmt_money(amount)} на {days} дней выдан {target_name}.")
    try:
        await message.bot.send_message(
            target_id,
            f"{e('💰')} Вам выдан долг {fmt_money(amount)} на {days} дней. "
            f"Через {days} дней сумма будет автоматически переведена обратно.",
            parse_mode="HTML",
        )
    except Exception:
        pass


async def _execute_pvp_robbery(c: CallbackQuery, payload: dict, state: FSMContext) -> None:
    chat_id = payload["chat_id"]
    target_id = payload["target_id"]
    target_name = payload["target_name"]
    robber_id = payload["robber_id"]
    amount = payload["amount"]
    original_message_id = payload.get("original_message_id")
    back_kb = payload.get("back_kb", _back_kb(robber_id))

    await db.ensure_work_player(chat_id, target_id)
    ok = await db.work_adjust_balance(chat_id, target_id, -amount)
    if not ok:
        await c.message.edit_text(
            "Не удалось списать средства.", reply_markup=back_kb, parse_mode="HTML"
        )
        return
    await db.ensure_work_player(chat_id, robber_id)
    await db.work_adjust_balance(chat_id, robber_id, amount)
    now = time.time()
    await db.work_update_player_fields(
        chat_id, robber_id, last_robbery_pvp=now
    )
    await db.work_update_player_fields(
        chat_id, target_id, last_robbed_at=now
    )
    from bot.services.work_exp import add_exp_silent
    await add_exp_silent(chat_id, robber_id, 1)
    RobberyPendingService.set_pvp((chat_id, target_id), {
        "robber_id": robber_id,
        "amount": amount,
        "expires": time.time() + 24 * 3600,
    })
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [ibtn("Отбить грабителя", _cb("work:rob:pvp:fight", target_id), "🛡")]
        ]
    )
    victim_tag = await _user_tag(c.bot, chat_id, target_id)
    try:
        sent = await c.bot.send_message(
            chat_id,
            f"{e('🚨')} {victim_tag}, вас ограбили — отбейте!\n"
            f"<b>{escape_html(c.from_user.first_name or 'Игрок')}</b> украл у вас "
            f"<b>{fmt_money(amount)}</b>.\n"
            f"У вас есть 24 часа, чтобы отбить грабителя.",
            reply_to_message_id=original_message_id,
            reply_markup=kb,
            parse_mode="HTML",
        )
        await track_game_message(chat_id, sent.message_id)
    except Exception:
        pass
    await c.message.edit_text(
        f"{e('💰')} Вы ограбили <b>{target_name}</b> на <b>{fmt_money(amount)}</b>!",
        reply_markup=back_kb,
        parse_mode="HTML",
    )
    await track_game_message(chat_id, c.message.message_id)


@router.message(WorkCasinoStates.waiting_deposit, F.chat.type.in_({"group", "supergroup"}))
async def casino_deposit_input(message: Message, state: FSMContext):
    from bot.services.casino_ownership import owner_deposit

    data = await state.get_data()
    chat_id = data.get("casino_chat_id") or message.chat.id
    try:
        amount = int((message.text or "").strip().replace(" ", "").replace(".", ""))
    except ValueError:
        await work_reply(message, "Введите число.", parse_mode="HTML")
        return
    ok, msg = await owner_deposit(chat_id, message.from_user.id, amount)
    await state.clear()
    profile = await _casino_profile(chat_id, message.from_user.id)
    if profile:
        text, kb = profile
        await work_reply(message, f"{e('✅' if ok else '❌')} {msg}\n\n{text}", reply_markup=kb, parse_mode="HTML")
    else:
        await work_reply(message, msg, parse_mode="HTML")


@router.message(WorkCasinoStates.waiting_withdraw, F.chat.type.in_({"group", "supergroup"}))
async def casino_withdraw_input(message: Message, state: FSMContext):
    from bot.services.casino_ownership import owner_withdraw

    data = await state.get_data()
    chat_id = data.get("casino_chat_id") or message.chat.id
    try:
        amount = int((message.text or "").strip().replace(" ", "").replace(".", ""))
    except ValueError:
        await work_reply(message, "Введите число.", parse_mode="HTML")
        return
    ok, msg = await owner_withdraw(chat_id, message.from_user.id, amount)
    await state.clear()
    profile = await _casino_profile(chat_id, message.from_user.id)
    if profile:
        text, kb = profile
        await work_reply(message, f"{e('✅' if ok else '❌')} {msg}\n\n{text}", reply_markup=kb, parse_mode="HTML")
    else:
        await work_reply(message, msg, parse_mode="HTML")


register_confirm("pvp_robbery", _execute_pvp_robbery)
