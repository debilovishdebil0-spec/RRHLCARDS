"""«Паки с шансами»: packs for coins (game/coinpacks.py) — the shop screen and a purchase."""

from __future__ import annotations

import secrets

from aiogram import F
from aiogram.types import CallbackQuery, InlineKeyboardMarkup

from hockey_bot.bot import texts
from hockey_bot.bot.callbacks import CardsCb, CPackCb, MenuCb
from hockey_bot.bot.keyboards import _btn
from hockey_bot.bot.presentation import show
from hockey_bot.bot.routes import RouteTable
from hockey_bot.db.models import User
from hockey_bot.game import coinpacks, economy
from hockey_bot.game.errors import GameError

router = RouteTable("coinpacks")
TIER_MARK = {
    "common": "",
    "rare": " · редкая",
    "elite": " · ЭЛИТНАЯ",
    "totw": " · TEAM OF THE WEEK",
    "totm": " · TEAM OF THE MONTH",
    "tots": " · TEAM OF THE SEASON",
}


def screen_text(coins: int, pity: int) -> str:
    lines = [
        texts.icon("packs", "🎁") + "<b>Паки с шансами</b>",
        "",
        "Только за монеты. В паке 3 карты, каждая выпадает по шансам ниже.",
        "",
    ]
    for kind, pack in economy.COIN_PACKS.items():
        lines.append(f"<b>{pack['title']}</b> — {pack['price']} монет")
        lines.append(coinpacks.odds_text(kind))
    tiers = " · ".join(
        f"{title} — OVR {low}–{high}" if collection == "default" else f"{title} — любая карта"
        for title, collection, low, high in economy.PACK_TIERS.values()
    )
    lines += [
        "",
        f"Карты: {tiers}.",
        f"Гарант: элитная карта не реже чем раз в {economy.PACK_PITY_EVERY} паков — "
        f"до гарантированной: <b>{coinpacks.pity_left(pity)}</b>.",
        f"У вас {coins} монет.",
    ]
    return "\n".join(lines)


def screen_kb() -> InlineKeyboardMarkup:
    rows = [
        [
            _btn(
                f"{pack['title']} · {pack['price']}",
                CPackCb(action="buy", kind=kind, key=secrets.token_hex(6)),
                "packs",
                "success" if kind == "elite" else None,
            )
        ]
        for kind, pack in economy.COIN_PACKS.items()
    ]
    rows.append([_btn("Магазин", MenuCb(action="packs"), "shop")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def opened_text(opened: coinpacks.Opened, coins: int) -> str:
    pack = economy.COIN_PACKS[opened.kind]
    lines = [texts.icon("packs", "🎁") + f"<b>{pack['title']} открыт!</b>", ""]
    for card, tier in zip(opened.cards, opened.tiers, strict=True):
        lines.append(f"• {texts.card_line(card)}{TIER_MARK[tier]}")
    lines.append("")
    if opened.pity_used:
        lines.append("Сработал гарант — элитная карта.")
    lines.append(
        f"До гарантированной элитной: {opened.pity_left}. Осталось {coins} монет. "
        "Карты уже в коллекции."
    )
    return "\n".join(lines)


def opened_kb(kind: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn(
                    f"Ещё {economy.COIN_PACKS[kind]['title'].lower()}",
                    CPackCb(action="buy", kind=kind, key=secrets.token_hex(6)),
                    "packs",
                )
            ],
            [
                _btn("Паки с шансами", MenuCb(action="cpacks"), "packs"),
                _btn("Коллекция", CardsCb(page=0), "cards"),
            ],
        ]
    )


@router.callback_query(MenuCb.filter(F.action == "cpacks"))
async def on_screen(query: CallbackQuery, sf, user: User) -> None:
    await query.answer(
        "Этот раздел больше недоступен. Используйте паки с выбором карточек.",
        show_alert=True,
    )
    await query.answer()
    async with sf() as session:
        fresh = await session.get(User, user.id)
    await show(query, screen_text(fresh.coins, fresh.pack_pity), screen_kb(), visual="packs")


@router.callback_query(CPackCb.filter(F.action == "buy"))
async def on_buy(query: CallbackQuery) -> None:
    await query.answer(
        "Этот тип паков больше не продаётся.",
        show_alert=True,
    )
