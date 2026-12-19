"""FACEOFF Pass and the FACEOFF+ subscription (payments are not connected yet)."""

from __future__ import annotations

from datetime import UTC, datetime

from aiogram import F
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from hockey_bot.bot import keyboards, texts
from hockey_bot.bot.callbacks import MenuCb, ShopCb
from hockey_bot.bot.presentation import show
from hockey_bot.bot.routes import RouteTable
from hockey_bot.db.models import User
from hockey_bot.game import nhlpass, plus

router = RouteTable("shop")


async def _pass(sf, user: User, claim: bool = False):
    now = datetime.now(UTC)
    got: list[str] = []
    async with sf() as session, session.begin():
        if claim:
            fresh = await session.get(User, user.id, with_for_update=True)
            got = await nhlpass.claim(session, fresh, now)
        view = await nhlpass.view(session, user.id, now)
    return texts.pass_text(view, got), keyboards.nhl_pass(
        view.is_plus, view.pending, view.has_rules
    )


async def _plus(sf, user: User):
    async with sf() as session:
        until = await plus.active_until(session, user.id, datetime.now(UTC))
    return texts.plus_text(until), keyboards.nhl_plus(until is not None)


@router.message(Command("pass"))
async def cmd_pass(message: Message, sf, user: User) -> None:
    text, markup = await _pass(sf, user)
    await show(message, text, markup, visual="pass")


@router.message(Command("plus"))
async def cmd_plus(message: Message, sf, user: User) -> None:
    text, markup = await _plus(sf, user)
    await show(message, text, markup, visual="plus")


@router.callback_query(MenuCb.filter(F.action == "pass"))
@router.callback_query(ShopCb.filter(F.action == "pass"))
async def on_pass(query: CallbackQuery, sf, user: User) -> None:
    await query.answer()
    text, markup = await _pass(sf, user)
    await show(query, text, markup, visual="pass")


@router.callback_query(MenuCb.filter(F.action == "pass_claim"))
async def on_pass_claim(query: CallbackQuery, sf, user: User) -> None:
    text, markup = await _pass(sf, user, claim=True)
    await query.answer("Награды получены" if "Получено" in text else "Нечего забирать")
    await show(query, text, markup, visual="pass")


@router.callback_query(MenuCb.filter(F.action == "plus"))
@router.callback_query(ShopCb.filter(F.action == "plus"))
async def on_plus(query: CallbackQuery, sf, user: User) -> None:
    await query.answer(
        "Данная функция пока не доступна",
        show_alert=True,
    )


async def _quests(sf, user: User):
    from hockey_bot.game import quests

    async with sf() as session, session.begin():
        view = await quests.view(session, user.id, datetime.now(UTC))
    return texts.quests_text(view)


@router.message(Command("quests"))
async def cmd_quests(message: Message, sf, user: User) -> None:
    await show(message, await _quests(sf, user), keyboards.back_to_menu(), visual="quests")


@router.callback_query(MenuCb.filter(F.action == "quests"))
async def on_quests(query: CallbackQuery, sf, user: User) -> None:
    await query.answer()
    await show(query, await _quests(sf, user), keyboards.back_to_menu(), visual="quests")


@router.callback_query(ShopCb.filter(F.action == "plus_buy"))
async def on_plus_buy(query: CallbackQuery) -> None:
    await query.answer("Подписка FACEOFF+ будет доступна позже.", show_alert=True)
