"""Promo codes: creation, activation limits and coin rewards."""

from __future__ import annotations

import secrets

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hockey_bot.db.models import PromoActivation, PromoCode
from hockey_bot.game.errors import GameError
from hockey_bot.game.ledger import change_coins, lock_user


ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


async def create(
    session: AsyncSession,
    coins: int,
    max_uses: int,
    created_by: int,
) -> PromoCode:
    """Create a random promocode with a fixed reward and activation limit."""

    if not 1 <= coins <= 1_000_000_000:
        raise GameError("Количество монет должно быть от 1 до 1 000 000 000.")

    if not 1 <= max_uses <= 1_000_000:
        raise GameError("Количество активаций должно быть от 1 до 1 000 000.")

    code = ""

    for _ in range(10):
        suffix = "".join(secrets.choice(ALPHABET) for _ in range(8))
        candidate = f"RRHL-{suffix}"

        exists = await session.scalar(
            select(PromoCode.id).where(PromoCode.code == candidate)
        )

        if exists is None:
            code = candidate
            break

    if not code:
        raise GameError("Не удалось создать уникальный код. Попробуйте ещё раз.")

    promo = PromoCode(
        code=code,
        coins=coins,
        max_uses=max_uses,
        uses=0,
        created_by=created_by,
    )

    session.add(promo)
    await session.flush()

    return promo


async def redeem(
    session: AsyncSession,
    user_id: int,
    raw_code: str,
) -> int:
    """Activate a promocode once per player and grant coins."""

    user = await lock_user(session, user_id)

    if user.promo_prompt_at is None:
        raise GameError("Сначала нажмите кнопку «Промокоды».")

    code = raw_code.strip().upper()

    if not code or len(code) > 24:
        raise GameError("Неверный формат промокода.")

    promo = await session.scalar(
        select(PromoCode)
        .where(PromoCode.code == code)
        .with_for_update()
    )

    if promo is None:
        raise GameError("Такого промокода не существует.")

    if promo.uses >= promo.max_uses:
        raise GameError("У этого промокода закончились активации.")

    already_used = await session.scalar(
        select(PromoActivation.user_id).where(
            PromoActivation.promo_id == promo.id,
            PromoActivation.user_id == user_id,
        )
    )

    if already_used is not None:
        raise GameError("Вы уже активировали этот промокод.")

    session.add(
        PromoActivation(
            promo_id=promo.id,
            user_id=user_id,
        )
    )

    promo.uses += 1

    changed = await change_coins(
        session,
        user_id,
        promo.coins,
        "promocode",
        f"promocode:{promo.id}:{user_id}",
    )

    if not changed:
        raise GameError("Вы уже получали награду за этот промокод.")

    user.promo_prompt_at = None

    await session.flush()

    return promo.coins
