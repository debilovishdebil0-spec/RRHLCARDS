"""Craft coin exchange and shop."""

from __future__ import annotations

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from hockey_bot.db.models import CardTemplate, LineupSlot, UserCard
from hockey_bot.game import economy
from hockey_bot.game.cards import add_card, get_card
from hockey_bot.game.errors import AlreadyDone, GameError, NotFound
from hockey_bot.game.ledger import grant_once, lock_user


async def exchange_card(
    session: AsyncSession,
    user_id: int,
    card_id: int,
) -> int:
    owner = await lock_user(session, user_id)

    card = await get_card(
        session,
        user_id,
        card_id,
    )

    if card.collection != "default":
        raise GameError("Карточки событий нельзя обменять.")

    reward = economy.craft_coin_reward(card.ovr)

    if reward <= 0:
        raise GameError("Карточку этой редкости нельзя обменять.")

    if not await grant_once(
        session,
        user_id,
        f"craft_exchange:{card_id}",
        {
            "template": card.template_id,
            "reward": reward,
        },
    ):
        raise AlreadyDone("Эта карточка уже обменяна.")

    owner.craft_coins += reward

    await session.execute(
        update(LineupSlot)
        .where(
            LineupSlot.user_id == user_id,
            LineupSlot.user_card_id == card_id,
        )
        .values(user_card_id=None)
    )

    await session.execute(
        delete(UserCard).where(
            UserCard.id == card_id,
            UserCard.user_id == user_id,
        )
    )

    return reward


async def buy_shop_card(
    session: AsyncSession,
    user_id: int,
    index: int,
    action_key: str,
):
    if not 0 <= index < len(economy.CRAFT_SHOP_CARDS):
        raise NotFound("Эта карточка больше не продаётся.")

    template_id, price = economy.CRAFT_SHOP_CARDS[index]

    owner = await lock_user(session, user_id)

    template = await session.get(CardTemplate, template_id)
    if (
        template is None
        or not template.enabled
        or template.collection != "new_year_craft"
    ):
        raise NotFound("Карточка больше недоступна.")

    if owner.craft_coins < price:
        raise GameError(
            f"Не хватает крафт-коинов: нужно {price}, у вас {owner.craft_coins}."
        )

    if not await grant_once(
        session,
        user_id,
        f"craft_shop:{index}:{action_key}",
        {"template": template_id, "price": price},
    ):
        raise AlreadyDone("Эта покупка уже выполнена.")

    owner.craft_coins -= price

    card = await add_card(
        session,
        user_id,
        template_id,
        source="craft-shop",
    )

    return card, price
