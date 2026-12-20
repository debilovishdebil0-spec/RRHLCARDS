"""Shop like Brawl Stars: daily cards, a free daily gift, FACEOFF+ bonuses and paid offers.

Daily cards are the same for every player and shown before buying (no chance in anything that
costs coins or money); they change at 00:00 MSK. The daily gift is free and the only random thing.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from hockey_bot.db.models import CardTemplate, RewardGrant, User
from hockey_bot.game import economy, loot, plus, sales
from hockey_bot.game.cards import add_card
from hockey_bot.game.errors import AlreadyDone, GameError, NotFound
from hockey_bot.game.ledger import change_coins, grant_once

MSK = timedelta(hours=economy.DAILY_RESET_UTC_OFFSET_HOURS)


def msk_day(now: datetime) -> date:
    return (now + MSK).date()


def next_reset(now: datetime) -> datetime:
    day = msk_day(now) + timedelta(days=1)
    return datetime(day.year, day.month, day.day, tzinfo=UTC) - MSK


@dataclass(frozen=True, slots=True)
class DailyOffer:
    template: CardTemplate
    level: int

    @property
    def ovr(self) -> int:
        return self.template.base_ovr + self.level


def card_price(ovr: int) -> int:
    try:
        return economy.SHOP_CARD_PRICE[ovr]
    except KeyError as exc:
        raise GameError(
            f"Для OVR {ovr} нет цены в магазине."
        ) from exc


def _pick(
    pool: list[DailyOffer],
    day: date,
    slot: int,
) -> DailyOffer | None:
    """The same daily offer for everyone."""
    if not pool:
        return None

    digest = hashlib.sha256(
        f"shop:{day.isoformat()}:{slot}".encode()
    ).digest()

    return pool[
        int.from_bytes(digest[:8], "big") % len(pool)
    ]


async def daily_cards(
    session: AsyncSession,
    now: datetime,
) -> list[DailyOffer]:
    day = msk_day(now)

    templates = list(
        (
            await session.scalars(
                select(CardTemplate)
                .where(
                    CardTemplate.collection == "default",
                    CardTemplate.enabled.is_(True),
                )
                .order_by(CardTemplate.id)
            )
        ).all()
    )

    variants: list[DailyOffer] = []

    for tpl in templates:
        # Goalies and cards with OVR 80+ cannot be upgraded.
        if tpl.position == "G" or tpl.base_ovr >= 80:
            max_level = 0
        else:
            max_level = min(
                economy.MAX_LEVEL,
                80 - tpl.base_ovr,
            )

        for level in range(max_level + 1):
            offer = DailyOffer(
                template=tpl,
                level=level,
            )

            if 65 <= offer.ovr <= 85:
                variants.append(offer)

    result: list[DailyOffer] = []
    used_templates: set[str] = set()

    for i, (low, high) in enumerate(economy.SHOP_DAILY_SLOTS):
        pool = [
            offer
            for offer in variants
            if low <= offer.ovr <= high
            and offer.template.id not in used_templates
        ]

        selected = _pick(pool, day, i)

        # Fallback if a particular OVR range has no available cards.
        if selected is None:
            fallback = [
                offer
                for offer in variants
                if offer.template.id not in used_templates
            ]
            selected = _pick(fallback, day, i + 10)

        if selected is not None:
            result.append(selected)
            used_templates.add(selected.template.id)

    return result


async def bought_today(session: AsyncSession, user_id: int, now: datetime) -> set[int]:
    prefix = f"shop:{msk_day(now).isoformat()}:"
    keys = (
        await session.scalars(
            select(RewardGrant.source_key).where(
                RewardGrant.user_id == user_id, RewardGrant.source_key.like(prefix + "%")
            )
        )
    ).all()
    return {int(k[len(prefix) :]) for k in keys if k[len(prefix) :].isdigit()}


async def buy_daily(
    session: AsyncSession,
    user: User,
    slot: int,
    now: datetime,
):
    """Buy the exact daily card version shown in the shop."""
    is_plus = await plus.is_plus(session, user.id, now)

    offers = await daily_cards(session, now)

    if not 0 <= slot < len(offers):
        raise NotFound("Этой карты сегодня нет в магазине.")

    offer = offers[slot]
    tpl = offer.template

    key = f"shop:{msk_day(now).isoformat()}:{slot}"

    if not await grant_once(
        session,
        user.id,
        key,
        {
            "template": tpl.id,
            "level": offer.level,
        },
    ):
        raise AlreadyDone(
            "Эту карту дня вы уже купили. Новые карты в 00:00 МСК."
        )

    price = plus.price(
        sales.price(card_price(offer.ovr), "shop", now),
        is_plus,
    )

    await change_coins(
        session,
        user.id,
        -price,
        "shop_card",
        key,
    )

    card = await add_card(
        session,
        user.id,
        tpl.id,
        source=key[:48],
        level=offer.level,
    )

    return card, price

# --- free daily gift (a calendar: nothing random) ----------------------------------------------
def gift_ready(keys: set[str], now: datetime) -> bool:
    return f"gift:{msk_day(now).isoformat()}" not in keys


def gift_of(day: date) -> tuple[str, object]:
    """The gift of a Moscow day: the same for everyone, known in advance."""
    return economy.DAILY_GIFT[day.weekday() % len(economy.DAILY_GIFT)]


def gift_title(day: date) -> str:
    kind, value = gift_of(day)
    if kind == "coins":
        return f"{value} монет"
    if kind == "pass_xp":
        return f"{value} опыта FACEOFF Pass"
    from hockey_bot.game.packs import pack_name

    return pack_name(str(value))


async def daily_gift(session: AsyncSession, user: User, now: datetime, rng=None) -> str:
    key = f"gift:{msk_day(now).isoformat()}"
    if not await grant_once(session, user.id, key):
        raise AlreadyDone("Подарок дня уже забран. Следующий в 00:00 МСК.")
    kind, value = gift_of(msk_day(now))
    if kind == "pass_xp":
        from hockey_bot.game import nhlpass

        added, _ = await nhlpass.add_xp(session, user, int(value), now)
        if added:
            return f"+{added} опыта FACEOFF Pass"
        await change_coins(session, user.id, 100, "gift", key)  # no pass season right now
        return "+100 монет"
    got = await loot.grant(session, user, kind, value, key)
    return got.text if got else "ничего"


# --- FACEOFF+ bonuses (fixed, no chance: the subscription is paid) ------------------------------
async def plus_bonus(session: AsyncSession, user: User, now: datetime) -> list[str]:
    """Daily coins and a weekly card of your choice for FACEOFF+."""
    if not await plus.is_plus(session, user.id, now):
        raise GameError("Бонус дня есть только с FACEOFF+.")
    out = []
    day = msk_day(now)
    key = f"plusday:{day.isoformat()}"
    if await change_coins(session, user.id, economy.PLUS_DAILY_COINS, "plus_daily", key):
        out.append(f"{economy.PLUS_DAILY_COINS} монет")
    week = day - timedelta(days=day.weekday())
    got = await loot.grant(
        session, user, "pack", economy.PLUS_WEEKLY_PICK, f"plusweek:{week.isoformat()}"
    )
    if got:
        out.append(got.text)
    if not out:
        raise AlreadyDone("Бонус FACEOFF+ на сегодня уже забран.")
    return out


async def plus_bonus_ready(session: AsyncSession, user_id: int, now: datetime) -> bool:
    from hockey_bot.db.models import CoinLedger

    key = f"plusday:{msk_day(now).isoformat()}"
    return (
        await session.scalar(
            select(CoinLedger.id).where(CoinLedger.user_id == user_id, CoinLedger.source_key == key)
        )
    ) is None


# --- paid offers ---------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Offer:
    code: str
    title: str
    price_rub: int
    ends: datetime | None


def offers(now: datetime) -> list[Offer]:
    from hockey_bot.game import bashkortostan, halloween, steampunk

    out = []
    # «Земля Салавата» is sold by hand (a chat with the seller) until the provider is on
    if bashkortostan.bundle_state(now) == "on":
        out.append(
            Offer(
                "bs_bundle",
                economy.BS_BUNDLE_TITLE,
                economy.BS_BUNDLE_PRICE_RUB,
                datetime.fromisoformat(economy.BS_BUNDLE_SALE[1]),
            )
        )
    from hockey_bot.game import nhlpass

    if nhlpass.season_at(now) is not None:  # FACEOFF Pass+ alone, sold by hand for now
        out.append(
            Offer(
                "pass_plus",
                "FACEOFF Pass+",
                economy.PASS_PLUS_PRICE_RUB,
                nhlpass.season_at(now).ends_at,
            )
        )
        if nhlpass.rules(nhlpass.season_at(now).code):  # «Рывок»: Pass+ and 10 levels
            out.append(
                Offer(
                    "pass_boost",
                    "FACEOFF Pass+ · Рывок",
                    economy.PASS_BOOST_PRICE_RUB,
                    nhlpass.season_at(now).ends_at,
                )
            )
    if not economy.PAYMENTS_ON:  # by hand: the event bundles; nothing else for money
        if halloween.bundle_state(now) == "on":
            out.append(
                Offer(
                    "hw_bundle",
                    "Набор Хэллоуина",
                    economy.HW_BUNDLE_PRICE_RUB,
                    datetime.fromisoformat(economy.HW_BUNDLE_SALE[1]),
                )
            )
        if steampunk.bundle_state(now) == "on":
            out.append(
                Offer(
                    "sp_bundle",
                    "Стимпанк · Ранний доступ",
                    economy.SP_BUNDLE_PRICE_RUB,
                    datetime.fromisoformat(economy.SP_BUNDLE_SALE[1]),
                )
            )
        return out
    if halloween.bundle_state(now) == "on":
        out.append(
            Offer(
                "hw_bundle",
                "Набор Хэллоуина",
                economy.HW_BUNDLE_PRICE_RUB,
                datetime.fromisoformat(economy.HW_BUNDLE_SALE[1]),
            )
        )
    if steampunk.bundle_state(now) == "on":
        out.append(
            Offer(
                "sp_bundle",
                "Стимпанк · Ранний доступ",
                economy.SP_BUNDLE_PRICE_RUB,
                datetime.fromisoformat(economy.SP_BUNDLE_SALE[1]),
            )
        )
    from hockey_bot.game.packs import cap_hit_sale_state

    if cap_hit_sale_state(now) == "on":
        out.append(
            Offer(
                "cap_hit",
                "Карта Cap Hit на выбор",
                economy.CAP_HIT_PACK_PRICE_RUB,
                datetime.fromisoformat(economy.CAP_HIT_PACK_SALE[1]),
            )
        )
    out.append(Offer("plus", "FACEOFF+ на 30 дней", economy.PLUS_PRICE_RUB, None))
    return out


async def _offers_for(session: AsyncSession, user_id: int, now: datetime) -> list[Offer]:
    """The offers of everyone, «Пак Global Series» while the player lacks one of its cards and
    «Стартовый набор» first while the player is a first buyer."""
    from hockey_bot.game import gseries, starter

    out = offers(now)
    if await gseries.available(session, user_id, now):  # while a card of the three is missing
        out.insert(0, Offer("gs_pack", economy.GS_PACK_TITLE, economy.GS_PACK_PRICE_RUB, None))
    if await starter.available(session, user_id, now):
        out.insert(0, Offer("starter", economy.STARTER_TITLE, economy.STARTER_PRICE_RUB, None))
    return out


@dataclass(frozen=True, slots=True)
class ShopView:
    day: date
    reset_at: datetime
    coins: int
    is_plus: bool
    cards: list[DailyOffer]
    prices: list[int]
    bought: set[int]
    gift_ready: bool
    plus_ready: bool
    offers: list[Offer]
    promo_left: int | None = None  # TOTW coin promo: cards the player may still buy, None if off
    totm_left: int | None = None  # the same for the Team of the Month promo
    transfer_gift: str | None = None  # name of the player's free Transfers card while not taken
    gift_week: tuple[int, bool] | None = None  # «Неделя подарков»: (day index, still to take)
    hyper: tuple[tuple[int, str], ...] = ()  # free HYPER cards to take: (index, title)
    live_free: str | None = None  # name of the free LIVE card while not taken
    live_daily: tuple[CardTemplate, int, bool] | None = None  # LIVE card of the day, price, bought


async def view(session: AsyncSession, user: User, now: datetime) -> ShopView:
    # local: packs and shop import each other
    from hockey_bot.game import giftweek, hyper, live, packs, transfers

    is_plus = await plus.is_plus(session, user.id, now)
    cards = await daily_cards(session, now)
    keys = set(
        (
            await session.scalars(
                select(RewardGrant.source_key).where(
                    RewardGrant.user_id == user.id,
                    RewardGrant.source_key == f"gift:{msk_day(now).isoformat()}",
                )
            )
        ).all()
    )
    return ShopView(
        day=msk_day(now),
        reset_at=next_reset(now),
        coins=user.coins,
        is_plus=is_plus,
        cards=cards,
        prices=[
            plus.price(sales.price(card_price(offer.ovr), "shop", now), is_plus)
            for offer in cards
        ],
        bought=await bought_today(session, user.id, now),
        gift_ready=gift_ready(keys, now),
        plus_ready=is_plus and await plus_bonus_ready(session, user.id, now),
        offers=await _offers_for(session, user.id, now),
        promo_left=(
            max(0, economy.TOTW_PROMO["limit"] - await packs.promo_bought(session, user.id))
            if packs.promo_on(now)
            else None
        ),
        totm_left=(
            max(
                0,
                economy.TOTM_PROMO["limit"]
                - await packs.promo_bought(session, user.id, economy.TOTM_PROMO),
            )
            if packs.promo_on(now, economy.TOTM_PROMO)
            else None
        ),
        gift_week=(
            (week_day, await giftweek.ready(session, user.id, now))
            if (week_day := giftweek.day_index(now)) is not None
            else None
        ),
        hyper=tuple(
            (list(economy.HYPER_CARDS).index(o.template_id), o.title)
            for o in await hyper.to_take(session, user.id)
        ),
        live_daily=(
            (
                tpl,
                sales.price(live.shop_price(tpl.base_ovr), "shop", now),
                await live.daily_bought(session, user.id, now),
            )
            if (tpl := await live.daily(session, now)) is not None
            else None
        ),  # fmt: skip
        live_free=(
            (await session.get(CardTemplate, economy.LIVE_FREE)).last_name.title()
            if await live.free_ready(session, user.id, now)
            else None
        ),
        transfer_gift=(
            transfers.gift_name(user.id)
            if await transfers.gift_ready(session, user.id, now)
            else None
        ),
    )


async def collect_free(session: AsyncSession, user: User, now: datetime) -> list[str]:
    """Take every free reward of the shop at once (opening the shop does it): the gift of the
    day, the gift week, the Transfers gift, free HYPER and LIVE cards, the FACEOFF+ bonus.

    Each one runs in its own savepoint with its own idempotent grant, so one that fails or was
    taken a moment ago (another device, a double press) never blocks the rest and never pays
    twice. Returns what was given, one short line each."""
    from hockey_bot.game import giftweek, hyper, live, transfers

    v = await view(session, user, now)
    steps = []
    if v.gift_ready:
        steps.append(("Подарок дня", lambda: daily_gift(session, user, now)))
    if v.gift_week and v.gift_week[1]:
        steps.append(("Неделя подарков", lambda: giftweek.claim(session, user, now)))
    if v.transfer_gift:
        steps.append(("Подарок Transfers", lambda: transfers.claim_gift(session, user, now)))
    ids = list(economy.HYPER_CARDS)
    for index, title in v.hyper:
        steps.append((title, lambda tid=ids[index]: hyper.take(session, user.id, tid)))
    if v.live_free:
        steps.append(("LIVE", lambda: live.take_free(session, user.id)))
    if v.plus_ready:
        steps.append(("FACEOFF+", lambda: plus_bonus(session, user, now)))
    got = []
    for title, step in steps:
        try:
            async with session.begin_nested():
                result = await step()
        except GameError:
            continue
        if isinstance(result, list):
            result = ", ".join(result)
        elif not isinstance(result, str):  # a card
            result = f"{result.name} · {result.ovr}"
        got.append(f"{title}: {result}")
    return got
