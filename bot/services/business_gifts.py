"""NFT/Stars подарки Telegram Business."""

from __future__ import annotations

import html
import time
from typing import Any

from aiogram import Bot
from aiogram.enums import OwnedGiftType
from aiogram.types import Message, OwnedGiftRegular, OwnedGiftUnique

from bot import database as db
from bot.config import config
from bot.emoji_registry import e
from bot.services.gram_rate import fmt_gram, get_ton_rub_rate
from bot.services.nft_market import fetch_nft_price, fetch_nft_prices


def _stars_to_gram_estimate(stars: int, ton_rub: float) -> float:
    """Грубая оценка: ~0.013 TON за Star (приблизительно)."""
    if stars <= 0:
        return 0.0
    return stars * 0.013


def _nft_address_from_unique(gift: OwnedGiftUnique) -> str:
    """Адрес/slug NFT для API GET /v1/nfts/{nft_address}/."""
    name = gift.gift.name or ""
    if name:
        return name
    if gift.owned_gift_id:
        return str(gift.owned_gift_id)
    return gift.gift.base_name or ""


def price_from_message(message: Message) -> tuple[float, int, str, str]:
    """
    (price_gram, price_stars, gift_id, gift_name)
    """
    ton_rub = 0.0
    if message.unique_gift:
        info = message.unique_gift
        gift = info.gift
        name = gift.name or gift.base_name or "Unique"
        gid = info.owned_gift_id or gift.gift_id or gift.name
        stars = 0
        gram = 0.0
        if info.last_resale_currency == "TON" and info.last_resale_amount:
            gram = info.last_resale_amount / 1_000_000_000
        elif info.last_resale_currency == "XTR" and info.last_resale_amount:
            stars = int(info.last_resale_amount)
            gram = _stars_to_gram_estimate(stars, ton_rub)
        return gram, stars, str(gid), name

    if message.gift:
        info = message.gift
        gift = info.gift
        name = gift.sticker.emoji if gift.sticker else "Gift"
        gid = info.owned_gift_id or gift.id
        stars = int(gift.star_count or 0)
        gram = _stars_to_gram_estimate(stars, ton_rub)
        return gram, stars, str(gid), name

    return 0.0, 0, "", ""


def price_from_owned(gift_item: OwnedGiftRegular | OwnedGiftUnique) -> tuple[float, int]:
    if isinstance(gift_item, OwnedGiftUnique):
        return 0.0, 0
    stars = int(gift_item.gift.star_count or 0)
    return _stars_to_gram_estimate(stars, 0.0), stars


async def _resolve_unique_prices(
    gifts: list,
) -> dict[str, float]:
    """Загрузить цены unique NFT через marketplace API."""
    if not config.nft_api_base_url:
        return {}
    addresses: list[str] = []
    for g in gifts:
        if isinstance(g, OwnedGiftUnique):
            addr = _nft_address_from_unique(g)
            if addr:
                addresses.append(addr)
    if not addresses:
        return {}
    return await fetch_nft_prices(addresses)


async def record_incoming_gift(
    message: Message,
    owner_id: int,
) -> None:
    if not message.unique_gift:
        return
    gram, stars, gid, name = price_from_message(message)
    if message.unique_gift and config.nft_api_base_url:
        addr = _nft_address_from_unique(message.unique_gift)
        if addr:
            api_gram, status = await fetch_nft_price(addr)
            if api_gram is not None and api_gram > 0:
                gram = api_gram
            elif status == "for_sale" and api_gram is not None:
                gram = api_gram
    if not gid:
        return
    from_user = message.from_user
    await db.business_gift_add(
        owner_id=owner_id,
        gift_id=gid,
        gift_type="unique" if message.unique_gift else "regular",
        gift_name=name,
        from_user_id=from_user.id if from_user else None,
        from_user_name=(from_user.first_name if from_user else None),
        price_gram=gram,
        price_stars=stars,
        owned_gift_id=(
            (message.unique_gift or message.gift).owned_gift_id
            if (message.unique_gift or message.gift)
            else None
        ),
    )


async def fetch_gifts_summary(bot: Bot, conn_id: str) -> tuple[str, list[dict[str, Any]]]:
    """Текущие подарки аккаунта + строка для UI."""
    try:
        owned = await bot.get_business_account_gifts(
            conn_id, sort_by_price=True, limit=20
        )
    except Exception as ex:
        return f"{e('⚠️')} Нет доступа к подаркам: {html.escape(str(ex)[:120])}", []

    try:
        star_bal = await bot.get_business_account_star_balance(conn_id)
        stars_total = int(getattr(star_bal, "amount", 0) or 0)
    except Exception:
        stars_total = None

    api_prices = await _resolve_unique_prices(list(owned.gifts or []))

    lines = []
    items: list[dict[str, Any]] = []
    total_gram = 0.0
    for g in owned.gifts or []:
        if g.type != OwnedGiftType.UNIQUE or not isinstance(g, OwnedGiftUnique):
            continue
        gram = 0.0
        stars = 0
        addr = _nft_address_from_unique(g)
        gram = api_prices.get(addr, 0.0)
        label = g.gift.name or g.gift.base_name or "NFT"
        gid = g.owned_gift_id or g.gift.name
        total_gram += gram
        sender = ""
        if g.sender_user:
            sender = g.sender_user.first_name or str(g.sender_user.id)
        items.append(
            {
                "gift_id": gid,
                "name": label,
                "stars": stars,
                "gram": gram,
                "sender": sender,
            }
        )
        price_part = f" — <b>{fmt_gram(gram)}</b>" if gram else ""
        if not gram and isinstance(g, OwnedGiftUnique) and config.nft_api_base_url:
            price_part = " — <i>не в продаже</i>"
        elif not gram and isinstance(g, OwnedGiftUnique):
            price_part = " — <i>укажите NFT_API_BASE_URL</i>"
        lines.append(
            f"• <b>{html.escape(str(label))}</b>{price_part}"
            + (f" · ⭐ {stars}" if stars else "")
        )

    header = f"{e('🎁')} <b>NFT подарки</b>\n"
    if stars_total is not None:
        header += f"Баланс Stars: <b>{stars_total}</b> <i>(не учитывается в списке)</i>\n"
    ton_rub = await get_ton_rub_rate()
    header += f"Курс GRAM: <b>{ton_rub:.2f} ₽</b>\n"
    if total_gram > 0:
        header += f"Оценка портфеля: <b>{fmt_gram(total_gram)}</b>\n"
    header += "\n"
    if lines:
        header += "<b>Подарки на аккаунте:</b>\n" + "\n".join(lines[:15])
    else:
        header += "Подарков на аккаунте нет или нет прав <code>can_view_gifts_and_stars</code>."
    if config.nft_api_base_url:
        header += f"\n\n<i>Цены unique NFT — API {html.escape(config.nft_api_base_url)}</i>"
    return header, items


async def format_gift_history(owner_id: int, limit: int = 10) -> str:
    rows = await db.business_gift_history(owner_id, limit=limit)
    if not rows:
        return f"{e('📜')} История подарков пуста."
    lines = [f"{e('📜')} <b>История подарков</b> (последние {len(rows)})\n"]
    for r in rows:
        name = html.escape(r.get("gift_name") or "?")
        from_name = html.escape(r.get("from_user_name") or "?")
        recv = r.get("price_gram_at_receive") or 0
        cur = r.get("current_price_gram") or recv
        profit_pct = 0.0
        if recv > 0:
            profit_pct = (cur - recv) / recv * 100
        sign = "+" if profit_pct >= 0 else ""
        stars = r.get("price_stars") or 0
        lines.append(
            f"• <b>{name}</b> <i>от</i> {from_name}\n"
            f"  ⭐ {stars} · {fmt_gram(recv)} → {fmt_gram(cur)} "
            f"<b>({sign}{profit_pct:.1f}%)</b>"
        )
        if r.get("transfer_to_name"):
            lines.append(
                f"  ↪ <i>передан:</i> {html.escape(r['transfer_to_name'])}"
            )
    return "\n".join(lines)
