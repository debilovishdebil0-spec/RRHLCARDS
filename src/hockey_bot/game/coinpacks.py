"""Packs for coins with chances: «Обычный», «Редкий», «Элитный» (economy.COIN_PACKS).

Only coins pay for them (never rubles or Stars directly).
Each card of a pack is drawn by its own roll: first the tier by the pack's odds (the shop shows
them in full), then a card of that tier from its pool (economy.PACK_TIERS). Pity: users.pack_pity
counts packs in a row without an elite card; the PACK_PITY_EVERY-th such pack turns its weakest
card into an elite one, and any elite (or TOTW / TOTS) card resets the counter.

A purchase is one transaction under the player's row lock; the button carries a one-time key
(«cpack:<user>:<key>» in the coin ledger), so a repeated press never charges or opens twice.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hockey_bot.db.models import CardTemplate
from hockey_bot.game import economy
from hockey_bot.game.cards import OwnedCard, add_card
from hockey_bot.game.errors import AlreadyDone, GameError
from hockey_bot.game.ledger import change_coins, grant_once, lock_user

TIER_ORDER = ("common", "rare", "elite", "live", "totw", "totm", "tots")  # from the weakest
_SYSTEM = random.SystemRandom()


def percent(value: float) -> str:
    return f"{value:g}".replace(".", ",") + " %"


def odds(kind: str, now: datetime | None = None) -> dict[str, float]:
    """The odds of a pack now: before LIVE_START the LIVE share stays with its old tier."""
    from hockey_bot.game import live

    out = dict(economy.COIN_PACKS[kind]["odds"])
    if not live.is_open(now) and out.get("live"):
        back = economy.LIVE_PACK_FROM[kind]
        out[back] = round(out.get(back, 0) + out.pop("live"), 6)
    return out


def odds_text(kind: str, now: datetime | None = None) -> str:
    """«обычная 79,5 % · редкая 18 % · …» (tiers with 0 % are left out)."""
    table = odds(kind, now)
    return " · ".join(
        f"{economy.PACK_TIERS[t][0]} {percent(table[t])}" for t in TIER_ORDER if table.get(t)
    )


def at_least_pity(tier: str) -> bool:
    """Elite or better: such a card resets the pity counter."""
    return TIER_ORDER.index(tier) >= TIER_ORDER.index(economy.PACK_PITY_TIER)


def roll_tier(kind: str, rng: random.Random, now: datetime | None = None) -> str:
    table = odds(kind, now)
    point = rng.random() * sum(table.values())
    for tier in TIER_ORDER:
        point -= table.get(tier, 0)
        if point < 0:
            return tier
    return TIER_ORDER[-1]


async def pool(session: AsyncSession, tier: str) -> list[CardTemplate]:
    if tier == "national":
        query = (
            select(CardTemplate)
            .where(
                CardTemplate.collection == "national",
                CardTemplate.enabled.is_(True),
                CardTemplate.base_ovr.between(65, 85),
            )
            .order_by(CardTemplate.id)
        )
    else:
        _, collection, low, high = economy.PACK_TIERS[tier]
        query = (
            select(CardTemplate)
            .where(
                CardTemplate.collection == collection,
                CardTemplate.enabled.is_(True),
                CardTemplate.base_ovr.between(low, high),
                CardTemplate.id.not_in(
                    [*economy.RETIRED_TEMPLATES, economy.LIVE_FREE]
                ),
            )
            .order_by(CardTemplate.id)
        )

    return list((await session.scalars(query)).all())

@dataclass(frozen=True, slots=True)
class RandomPackOpened:
    kind: str
    tier: str
    card: OwnedCard
    price: int


def random_odds_text(kind: str) -> str:
    table = economy.RANDOM_PACKS[kind]["odds"]
    parts = []

    for tier in ("common", "rare", "mythic", "elite"):
        chance = table.get(tier, 0)
        if chance:
            title = economy.PACK_TIERS[tier][0]
            parts.append(f"{title} {percent(chance)}")

    return " · ".join(parts)


async def open_random_pack(
    session: AsyncSession,
    user_id: int,
    kind: str,
    key: str,
    rng: random.Random | None = None,
) -> RandomPackOpened:
    config = economy.RANDOM_PACKS.get(kind)

    if config is None:
        raise GameError("Такого пака нет.")

    table = config["odds"]
    allowed = {"common", "rare", "mythic", "elite"}

    if set(table) - allowed:
        raise GameError("В паке указана неизвестная редкость.")

    if any(v < 0 for v in table.values()):
        raise GameError("Некорректная вероятность.")

    if round(sum(table.values()), 6) != 100:
        raise GameError("Вероятности должны составлять 100%.")

    rng = rng or _SYSTEM

    # Определяем редкость карточки.
    point = rng.random() * 100
    selected_tier = None

    for tier in ("common", "rare", "mythic", "elite"):
        point -= table.get(tier, 0)

        if point < 0:
            selected_tier = tier
            break

    if selected_tier is None:
        raise GameError("Не удалось определить редкость.")

    # Получаем карточки выбранной редкости.
    available = await pool(session, selected_tier)

    if not available:
        raise GameError("Карточки этой редкости пока недоступны.")

    # Случайная карточка из подходящего списка.
    template = rng.choice(available)

    price = config["price"]

    # Списываем монеты с защитой от повторного нажатия.
    charged = await change_coins(
        session,
        user_id,
        -price,
        "random_pack",
        f"random_pack:{key}",
    )

    if not charged:
        raise AlreadyDone("Этот пак уже открыт.")

    # Добавляем карточку в коллекцию.
    card = await add_card(
        session,
        user_id,
        template.id,
        source=f"random_pack:{kind}"[:48],
    )

    await session.flush()

    return RandomPackOpened(
        kind=kind,
        tier=selected_tier,
        card=card,
        price=price,
    )

@dataclass(frozen=True, slots=True)
class Opened:
    kind: str
    cards: list[OwnedCard]
    tiers: list[str]
    price: int
    pity_used: bool
    pity_left: int  # packs until the guaranteed elite card


def pity_left(counter: int) -> int:
    return max(1, economy.PACK_PITY_EVERY - counter)


async def open_reward_pack(
    session: AsyncSession,
    user_id: int,
    kind: str,
    source_key: str,
    rng: random.Random | None = None,
) -> RandomReward | None:
    config = economy.RANDOM_PACKS.get(kind)

    if config is None:
        raise GameError("Такого пака нет.")

    table = config["odds"]

    if (
        set(table) - {"common", "rare", "mythic", "elite"}
        or sum(table.values()) != 100
    ):
        raise GameError("Некорректные вероятности пака.")

    if not await grant_once(
        session,
        user_id,
        f"random_pack:{source_key}",
        {"kind": kind},
    ):
        return None

    rng = rng or _SYSTEM
    point = rng.random() * 100
    tier = "elite"

    for candidate in ("common", "rare", "mythic", "elite"):
        point -= table.get(candidate, 0)
        if point < 0:
            tier = candidate
            break

    available = await pool(session, tier)

    if not available:
        raise GameError("Карточки этой редкости пока недоступны.")

    template = rng.choice(available)

    card = await add_card(
        session,
        user_id,
        template.id,
        source=f"reward_pack:{kind}"[:48],
    )

    await session.flush()

    return RandomReward(kind, tier, card)


async def open_pack(
    session: AsyncSession,
    user_id: int,
    kind: str,
    key: str,
    rng: random.Random | None = None,
    free: bool = False,
) -> Opened:
    pack = economy.COIN_PACKS.get(kind)
    if pack is None:
        raise GameError("Такого пака нет.")
    rng = rng or _SYSTEM
    user = await lock_user(session, user_id)
    if free:  # a reward (an event step): once per key, no charge
        if not await grant_once(session, user.id, f"cpack:{key}", {"kind": kind}):
            raise AlreadyDone("Этот пак уже открыт.")
    elif not await change_coins(session, user.id, -pack["price"], "coin_pack", f"cpack:{key}"):
        raise AlreadyDone("Этот пак уже открыт.")
    tiers = [roll_tier(kind, rng) for _ in range(pack["cards"])]
    pity_used = False
    lucky = any(at_least_pity(t) for t in tiers)
    if not lucky and user.pack_pity + 1 >= economy.PACK_PITY_EVERY:
        weakest = min(range(len(tiers)), key=lambda i: TIER_ORDER.index(tiers[i]))
        tiers[weakest] = economy.PACK_PITY_TIER
        pity_used = True
    user.pack_pity = 0 if any(at_least_pity(t) for t in tiers) else user.pack_pity + 1
    pools: dict[str, list[CardTemplate]] = {}
    cards = []
    for tier in tiers:
        if tier not in pools:
            pools[tier] = await pool(session, tier)
        if not pools[tier]:
            raise GameError("Пак сейчас недоступен.")
        tpl = rng.choice(pools[tier])
        cards.append(await add_card(session, user.id, tpl.id, source=f"cpack:{kind}"[:48]))
    await session.flush()
    price = 0 if free else pack["price"]
    return Opened(kind, cards, tiers, price, pity_used, pity_left(user.pack_pity))
