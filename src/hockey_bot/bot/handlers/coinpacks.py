"""Random packs purchased with in-game coins."""

from __future__ import annotations

import asyncio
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


def screen_text(coins: int) -> str:
    lines = [
        texts.icon("packs", "🎁") + "<b>Случайные паки</b>",
        "",
        "В каждом паке выпадает одна карточка.",
        "Вероятности указаны заранее.",
        "",
    ]

    for kind, pack in economy.RANDOM_PACKS.items():
        lines.append(
            f"<b>{pack['title']}</b> — {pack['price']} монет"
        )
        lines.append(coinpacks.random_odds_text(kind))
        lines.append("")

    lines.append(f"Баланс: {coins} монет")

    return "\n".join(lines)


def screen_kb() -> InlineKeyboardMarkup:
    rows = []

    for kind, pack in economy.RANDOM_PACKS.items():
        rows.append([
            _btn(
                f"{pack['title']} · {pack['price']} монет",
                CPackCb(
                    action="confirm",
                    kind=kind,
                    key=secrets.token_hex(6),
                ),
                "packs",
                "danger" if kind == "new_year" else "success",
            )
        ])

    rows.append([
        _btn("Вернуться в магазин", MenuCb(action="packs"), "shop")
    ])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def opened_text(opened, coins: int) -> str:
    title = economy.RANDOM_PACKS[opened.kind]["title"]

    if opened.tier == "new_year":
        rarity = "новогодняя"
    else:
        rarity = economy.PACK_TIERS[opened.tier][0]

    card = opened.card

    return "\n".join([
        texts.icon("packs", "🎁") + f"<b>{title} открыт!</b>",
        "",
        f"Выпала карточка: <b>{rarity}</b>",
        "",
        f"<b>{card.name}</b>",
        f"OVR: {card.ovr}",
        "",
        f"Стоимость: {opened.price} монет",
        f"Остаток: {coins} монет",
    ])


def opened_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn("Ещё паки", MenuCb(action="cpacks"), "packs"),
                _btn("Коллекция", CardsCb(page=0), "cards"),
            ],
            [
                _btn("Магазин", MenuCb(action="packs"), "shop"),
                _btn("Меню", MenuCb(action="main")),
            ],
        ]
    )


@router.callback_query(MenuCb.filter(F.action == "cpacks"))
async def on_screen(query: CallbackQuery, sf, user: User) -> None:
    await query.answer()

    async with sf() as session:
        fresh = await session.get(User, user.id)

    await show(
        query,
        screen_text(fresh.coins),
        screen_kb(),
        visual="shop",
    )

def confirm_kb(kind: str, key: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn(
                    "Подтвердить покупку",
                    CPackCb(action="buy", kind=kind, key=key),
                    "packs",
                    "success",
                )
            ],
            [
                _btn(
                    "Отмена",
                    MenuCb(action="cpacks"),
                )
            ],
        ]
    )

@router.callback_query(CPackCb.filter())
async def on_buy(
    query: CallbackQuery,
    callback_data: CPackCb,
    sf,
    user: User,
) -> None:
    if callback_data.action == "confirm":
        config = economy.RANDOM_PACKS.get(callback_data.kind)

        if config is None:
            await query.answer("Такого пака нет.", show_alert=True)
            return

        async with sf() as session:
            fresh = await session.get(User, user.id)

        text = (
            "🎁 <b>Подтверждение покупки</b>\n\n"
            f"Пак: <b>{config['title']}</b>\n"
            f"Стоимость: <b>{config['price']} монет</b>\n"
            f"Ваш баланс: <b>{fresh.coins} монет</b>\n\n"
            f"Вероятности: {coinpacks.random_odds_text(callback_data.kind)}\n\n"
            "Подтвердите покупку. Монеты будут списаны только после подтверждения."
        )

        await query.answer()
        await show(
            query,
            text,
            confirm_kb(callback_data.kind, callback_data.key),
            visual="shop",
        )
        return

    if callback_data.action != "buy":
        await query.answer()
        return
    try:
        async with sf() as session, session.begin():
            opened = await coinpacks.open_random_pack(
                session,
                user.id,
                callback_data.kind,
                callback_data.key,
            )

            fresh = await session.get(User, user.id)
            balance = fresh.coins

    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return

    await query.answer("Пак куплен!")

    # Показываем промежуточное сообщение.
    opening_message = await show(
        query,
        "🎁 <b>ПАК ОТКРЫВАЕТСЯ...</b>\n\n"
        "🔒 Проверяем содержимое пака...\n\n"
        "Совсем скоро ты узнаешь, какая карточка тебе досталась!",
        visual=None,
    )

    await asyncio.sleep(5)

    # Удаляем промежуточное сообщение.
    if opening_message is not None:
        try:
            await opening_message.delete()
        except Exception:
            pass

    # Показываем полученную карточку.
    await show(
        query,
        opened_text(opened, balance),
        opened_kb(),
        visual="card",
        cards=[opened.card],
    )
