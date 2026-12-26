"""Card collection, lineup management, upgrades and quick sell."""

from __future__ import annotations

import dataclasses
import hashlib
from dataclasses import dataclass
import dataclasses
from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from hockey_bot.db.models import CardTemplate, LineupSlot, User, UserCard
from hockey_bot.game import economy
from hockey_bot.game.errors import AlreadyDone, Forbidden, GameError, NotFound
from hockey_bot.game.ledger import change_coins, lock_user
from hockey_bot.sim.ratings import position_fit, team_ratings
from hockey_bot.sim.types import SLOTS, STAT_KEYS, Lineup, PlayerCard

COLLECTION_NAMES = {
    "national": "Национальная",
    "new_year": "Новогодняя",
    "new_year_craft": "Новогодняя · Крафт",
    "default": "Default",
    "first_line": "First Line",
    "totw": "Team of the Week",
    "totm": "Team of the Month",
    "prediction_pass": "Prediction Pass",
    "first_ice": "Первый лёд",
    "nhl_make": "FACEOFF Make",
    "newsmaker": "Newsmaker",
    "cap_hit": "Cap Hit",
    "steampunk": "Steampunk",
    "steampunk_craft": "Steampunk",
    "haunted_ice_exclusive": "Haunted Ice · Эксклюзив",
    "steampunk_exclusive": "Steampunk · Эксклюзив",
    "bashkortostan_exclusive": "Земля Салавата · Эксклюзив",
    "bashkortostan": "Земля Салавата",
    "transfers": "Transfers",
    "promo": "Promo",
    "creator": "Creators",
    "pass_plus": "FACEOFF Pass+",
    "tots": "TOTS Rebirth",
    "tots_exclusive": "TOTS Rebirth · Эксклюзив",
    "hyper": "HYPER",
    "collab": "Collab",
    "live": "LIVE",
    "staff": "Staff",
    "global_series": "Global Series",
    "halloween_king": "Король Хэллоуина",
    "valhalla": "Вальхалла",
    "valhalla_pass": "Вальхалла · Pass+",
    "valhalla_legend": "Вальхалла · Легенда",
    "chat_boost": "Буст чата",
    "elite": "Элита FACEOFF",
    "elite_pick": "Элита FACEOFF",
    "elite_gold": "Элита FACEOFF · 40",
    "elite_crown": "Элита FACEOFF · Корона",
    "neon_crown": "Neon Coast · Корона",
    "neon_wanted": "Neon Coast · Wanted",
    "neon_map": "Neon Coast · Mission Map",
    "neon_loading": "Neon Coast · Loading Screen",
    "neon_drive": "Neon Coast · Night Drive",
    "neon_sunset": "Neon Coast · Sunset",
    "album": "Альбом · Эксклюзив",
}

@dataclass(frozen=True, slots=True)
class OwnedCard:
    id: int
    template_id: str
    level: int
    collection: str
    league: str
    club: str
    club_ru: str
    first_name: str
    last_name: str
    number: int | None
    position: str
    base_ovr: int
    base_stats: dict[str, int]
    source: str
    xp: int = 0
    trophies: int = 0
    acquired_matches: int = 0
    gear: str = ""  # Steampunk equipment worn during the event: "code:tier"
    lineup_slot: str | None = None

    @property
    def ovr(self) -> int:
        return min(99, self.base_ovr + self.level)

    @property
    def is_hyper(self) -> bool:
        """A HYPER card grows with the owner's matches (game/hyper.py), never by upgrades."""
        return self.collection == "hyper"

    @property
    def is_live(self) -> bool:
        """A LIVE card's level is the real player's form, never upgraded."""
        return self.collection == "live"

    @property
    def is_national(self) -> bool:
        """National collection cards cannot be upgraded."""
        return self.collection == "national"

    @property
    def max_level(self) -> int:
        """The top of the growth: +5 by upgrades, +10 for HYPER cards."""
        if self.is_national:
            return 0

        return economy.HYPER_MAX_LEVEL if self.is_hyper else economy.MAX_LEVEL

    @property
    def hyper_ready(self) -> bool:
        """A card bought into HYPER (game/hyper.hypercharge): +2 OVR and its ability."""
        return self.is_hyper and self.level >= economy.HYPER_LEVEL

    @property
    def ability(self) -> str:
        """The sim gear code of a HYPER card's ability once it is HYPER, "" otherwise."""
        spec = economy.HYPER_CARDS.get(self.template_id)
        return f"{spec['ability']}:1" if spec and self.hyper_ready else ""

    @property
    def xp_needed(self) -> int | None:
        """Card XP required for the next level, or None at the maximum level."""
        if (
            self.is_hyper
            or self.is_live
            or self.is_national
            or self.level >= economy.MAX_LEVEL
        ):
            return None

        return economy.UPGRADE_XP[self.level]

    @property
    def stats(self) -> dict[str, int]:
        return {k: min(99, int(self.base_stats[k]) + self.level) for k in STAT_KEYS}

    @property
    def name(self) -> str:
        return f"{self.first_name.title()} {self.last_name.title()}"

    @property
    def short_name(self) -> str:
        return self.last_name.title()

    @property
    def collection_name(self) -> str:
        return COLLECTION_NAMES.get(self.collection, self.collection)

    def as_player(self, slot: str) -> PlayerCard:
        return PlayerCard(
            card_id=str(self.id),
            name=self.short_name,
            position=self.position,
            slot=slot,
            ovr=self.ovr,
            stats=self.stats,
            club=self.club,
            league=self.league,
            gear=self.gear or self.ability,
            template=self.template_id,
            level=self.level,
        )


def _owned(card: UserCard, tpl: CardTemplate) -> OwnedCard:
    return OwnedCard(
        id=card.id,
        template_id=tpl.id,
        level=card.level,
        collection=tpl.collection,
        league=tpl.league,
        club=tpl.club,
        club_ru=tpl.club_ru,
        first_name=tpl.first_name,
        last_name=tpl.last_name,
        number=tpl.number,
        position=tpl.position,
        base_ovr=tpl.base_ovr,
        base_stats=dict(tpl.stats),
        source=card.source,
        xp=card.xp or 0,
        trophies=card.trophies or 0,
        acquired_matches=card.acquired_matches or 0,
    )


def slot_accepts(slot: str, position: str) -> bool:
    if slot == "G":
        return position == "G"
    if position == "G":
        return False
    return True

async def add_card(
    session: AsyncSession, user_id: int, template_id: str, source: str, level: int = 0
) -> OwnedCard:
    tpl = await session.get(CardTemplate, template_id)
    if tpl is None:
        raise NotFound(f"Карточка {template_id} не найдена в каталоге.")
    played = await session.scalar(select(User.matches_played).where(User.id == user_id))
    if tpl.collection == "live":  # its level is the real player's form, from any source
        from hockey_bot.game import live

        level = await live.form_of(session, template_id)
    card = UserCard(
        user_id=user_id,
        template_id=template_id,
        level=level,
        source=source,
        acquired_matches=int(played or 0),
    )
    session.add(card)
    await session.flush()
    return _owned(card, tpl)


async def get_card(session: AsyncSession, user_id: int, card_id: int) -> OwnedCard:
    row = (
        await session.execute(
            select(UserCard, CardTemplate)
            .join(CardTemplate, CardTemplate.id == UserCard.template_id)
            .where(UserCard.id == card_id)
        )
    ).first()
    if row is None:
        raise NotFound("Карточка не найдена.")
    card, tpl = row
    if card.user_id != user_id:
        raise Forbidden("Это не ваша карточка.")
    return _owned(card, tpl)


async def count_cards(session: AsyncSession, user_id: int) -> int:
    return int(
        await session.scalar(
            select(func.count()).select_from(UserCard).where(UserCard.user_id == user_id)
        )
        or 0
    )



async def list_cards(
    session: AsyncSession,
    user_id: int,
    offset: int = 0,
    limit: int = 8,
    for_slot: str | None = None,
) -> tuple[list[OwnedCard], int]:
    query = (
        select(UserCard, CardTemplate)
        .join(CardTemplate, CardTemplate.id == UserCard.template_id)
        .where(UserCard.user_id == user_id)
    )
    rows = [(c, t) for c, t in (await session.execute(query)).all()]
    cards = [_owned(c, t) for c, t in rows]

    if for_slot is not None:
        occupied_ids = set(
            (
                await session.scalars(
                    select(LineupSlot.user_card_id).where(
                        LineupSlot.user_id == user_id,
                        LineupSlot.slot != for_slot,
                    )
                )
            ).all()
        )

        occupied_templates = set(
            (
                await session.scalars(
                    select(UserCard.template_id)
                    .join(
                        LineupSlot,
                        LineupSlot.user_card_id == UserCard.id,
                    )
                    .where(
                        LineupSlot.user_id == user_id,
                        LineupSlot.slot != for_slot,
                    )
                )
            ).all()
        )
        cards = [
            c for c in cards
            if slot_accepts(for_slot, c.position)
            and c.id not in occupied_ids
            and c.template_id not in occupied_templates
        ]

        cards.sort(
            key=lambda c: (
                -int(position_fit(for_slot, c.position) * 100),
                -c.ovr,
                c.id,
            )
        )
    else:
        lineup_rows = (
            await session.execute(
                select(LineupSlot.slot, LineupSlot.user_card_id).where(
                    LineupSlot.user_id == user_id,
                    LineupSlot.user_card_id.is_not(None),
                )
            )
        ).all()

        lineup_positions = {
            card_id: slot
            for slot, card_id in lineup_rows
        }

        slot_order = {
            slot: index
            for index, slot in enumerate(SLOTS)
        }

        cards = [
            dataclasses.replace(
                card,
                lineup_slot=lineup_positions.get(card.id),
            )
            for card in cards
        ]

        cards.sort(
            key=lambda c: (
                0 if c.lineup_slot is not None else 1,
                slot_order.get(c.lineup_slot, 999),
                -c.ovr,
                c.last_name,
                c.id,
            )
        )

    return cards[offset : offset + limit], len(cards)


async def repair_lineup(session: AsyncSession, user_id: int) -> None:
    """Repair invalid lineup cards without refilling intentionally empty slots."""
    await lock_user(session, user_id)

    slot_rows = (
        await session.scalars(
            select(LineupSlot).where(LineupSlot.user_id == user_id)
        )
    ).all()

    intentionally_empty = {
        row.slot for row in slot_rows if row.user_card_id is None
    }

    current_rows = (
        await session.execute(
            select(LineupSlot.slot, UserCard, CardTemplate)
            .join(UserCard, UserCard.id == LineupSlot.user_card_id)
            .join(CardTemplate, CardTemplate.id == UserCard.template_id)
            .where(LineupSlot.user_id == user_id)
        )
    ).all()

    owned_rows = (
        await session.execute(
            select(UserCard, CardTemplate)
            .join(CardTemplate, CardTemplate.id == UserCard.template_id)
            .where(UserCard.user_id == user_id)
        )
    ).all()

    owned = [_owned(card, tpl) for card, tpl in owned_rows]

    assigned: dict[str, OwnedCard] = {}
    used_ids: set[int] = set()
    used_templates: set[str] = set()

    for slot, card, tpl in current_rows:
        owned_card = _owned(card, tpl)

        if (
            card.user_id == user_id
            and slot_accepts(slot, owned_card.position)
            and owned_card.id not in used_ids
            and owned_card.template_id not in used_templates
        ):
            assigned[slot] = owned_card
            used_ids.add(owned_card.id)
            used_templates.add(owned_card.template_id)

    for slot in SLOTS:
        if slot in assigned or slot in intentionally_empty:
            continue

        candidates = [
            card
            for card in owned
            if card.id not in used_ids
            and card.template_id not in used_templates
            and slot_accepts(slot, card.position)
        ]

        if not candidates:
            continue

        chosen = max(
            candidates,
            key=lambda card: (
                position_fit(slot, card.position),
                card.ovr,
                -card.id,
            ),
        )

        assigned[slot] = chosen
        used_ids.add(chosen.id)
        used_templates.add(chosen.template_id)

    old_state = {
        row.slot: row.user_card_id
        for row in slot_rows
    }

    new_state = {
        slot: card.id
        for slot, card in assigned.items()
    }

    new_state.update({
        slot: None for slot in intentionally_empty
    })

    if old_state != new_state:
        await session.execute(
            delete(LineupSlot).where(LineupSlot.user_id == user_id)
        )
        await session.flush()

        session.add_all(
            LineupSlot(
                user_id=user_id,
                slot=slot,
                user_card_id=card.id,
            )
            for slot, card in assigned.items()
        )

        session.add_all(
            LineupSlot(
                user_id=user_id,
                slot=slot,
                user_card_id=None,
            )
            for slot in intentionally_empty
        )

        await session.flush()


async def get_lineup(session: AsyncSession, user_id: int) -> dict[str, OwnedCard]:
    rows = (
        await session.execute(
            select(LineupSlot.slot, UserCard, CardTemplate)
            .join(UserCard, UserCard.id == LineupSlot.user_card_id)
            .join(CardTemplate, CardTemplate.id == UserCard.template_id)
            .where(LineupSlot.user_id == user_id)
        )
    ).all()

    lineup = {
        slot: _owned(card, tpl)
        for slot, card, tpl in rows
        if card.user_id == user_id and slot_accepts(slot, tpl.position)
    }

    return await with_gear(session, user_id, lineup)


async def with_gear(
    session: AsyncSession, user_id: int, cards: dict[str, OwnedCard]
) -> dict[str, OwnedCard]:
    """Attach worn Steampunk equipment while the event runs (it burns at the end)."""
    from hockey_bot.game import steampunk

    if not cards or not steampunk.is_active():
        return cards

    worn = await steampunk.worn(session, user_id)

    return {
        k: dataclasses.replace(c, gear=worn[c.id]) if c.id in worn else c
        for k, c in cards.items()
    }


def to_sim_lineup(lineup: dict[str, OwnedCard]) -> Lineup:
    missing = [s for s in SLOTS if s not in lineup]

    if missing:
        raise GameError(
            "Состав неполный: заполните позиции " + ", ".join(missing) + "."
        )

    invalid = [
        slot
        for slot in SLOTS
        if not slot_accepts(slot, lineup[slot].position)
    ]

    if invalid:
        raise GameError(
            "Неподходящие карточки на позициях: " + ", ".join(invalid) + "."
        )

    return Lineup(tuple(lineup[s].as_player(s) for s in SLOTS))


async def require_full_lineup(session: AsyncSession, user_id: int) -> Lineup:
    await repair_lineup(session, user_id)
    return to_sim_lineup(await get_lineup(session, user_id))


def lineup_strength(lineup: dict[str, OwnedCard]) -> float | None:
    try:
        return team_ratings(to_sim_lineup(lineup)).line_strength
    except (GameError, ValueError):
        return None


def lineup_strength(lineup: dict[str, OwnedCard]) -> float | None:
    try:
        return team_ratings(to_sim_lineup(lineup)).line_strength
    except GameError:
        return None


async def set_slot(
    session: AsyncSession,
    user_id: int,
    slot: str,
    card_id: int,
) -> None:
    """Put a card into a slot; swap cards when the destination is occupied."""
    if slot not in SLOTS:
        raise GameError("Неизвестная позиция.")

    # Сначала исправляем возможные дубли в старом составе.
    await repair_lineup(session, user_id)

    card = await get_card(session, user_id, card_id)

    if not slot_accepts(slot, card.position):
        if slot == "G":
            raise GameError("На позицию вратаря можно поставить только вратаря.")
        raise GameError("Вратаря нельзя поставить полевым игроком.")

    # Проверяем, не стоит ли другая копия этого же игрока
    # на другой позиции.
    duplicate_slot = await session.scalar(
        select(LineupSlot.slot)
        .join(UserCard, UserCard.id == LineupSlot.user_card_id)
        .where(
            LineupSlot.user_id == user_id,
            LineupSlot.slot != slot,
            UserCard.template_id == card.template_id,
            UserCard.id != card_id,
        )
        .limit(1)
    )

    if duplicate_slot is not None:
        raise GameError(
            f"Этот игрок уже стоит на позиции {duplicate_slot}."
        )

    current = {
        row.slot: row
        for row in (
            await session.scalars(
                select(LineupSlot).where(LineupSlot.user_id == user_id)
            )
        ).all()
    }

    old_slot = next(
        (s for s, row in current.items() if row.user_card_id == card_id),
        None,
    )

    if old_slot == slot:
        raise AlreadyDone("Эта карточка уже стоит на этой позиции.")

    destination = current.get(slot)
    displaced_card = None

    if old_slot and destination is not None and destination.user_card_id is not None:
        displaced_card = await get_card(
            session,
            user_id,
            destination.user_card_id,
        )

        if not slot_accepts(old_slot, displaced_card.position):
            raise GameError(
                "Нельзя поменять местами вратаря и полевого игрока."
            )

    slots_to_clear = [
        s for s in (slot, old_slot) if s is not None
    ]

    await session.execute(
        delete(LineupSlot).where(
            LineupSlot.user_id == user_id,
            LineupSlot.slot.in_(slots_to_clear),
        )
    )
    await session.flush()

    session.add(
        LineupSlot(
            user_id=user_id,
            slot=slot,
            user_card_id=card_id,
        )
    )

    if old_slot is not None:
        if displaced_card is not None:
            session.add(
                LineupSlot(
                    user_id=user_id,
                    slot=old_slot,
                    user_card_id=displaced_card.id,
                )
            )
        else:
            session.add(
                LineupSlot(
                    user_id=user_id,
                    slot=old_slot,
                    user_card_id=None,
                )
            )

    await session.flush()

async def remove_from_slot(
    session: AsyncSession,
    user_id: int,
    slot: str,
    card_id: int,
) -> None:
    """Remove a card while preserving the slot as intentionally empty."""
    if slot not in SLOTS:
        raise GameError("Неизвестная позиция.")

    await lock_user(session, user_id)

    row = await session.scalar(
        select(LineupSlot)
        .where(
            LineupSlot.user_id == user_id,
            LineupSlot.slot == slot,
        )
        .with_for_update()
    )

    if row is None or row.user_card_id is None:
        raise AlreadyDone("На этой позиции уже нет карточки.")

    if row.user_card_id != card_id:
        raise GameError("Карточка уже не стоит на этой позиции. Обновите состав.")

    await get_card(session, user_id, card_id)

    row.user_card_id = None
    await session.flush()

def upgrade_cost(level: int) -> int:
    if not 0 <= level < len(economy.UPGRADE_COSTS):
        raise GameError("Недопустимый уровень улучшения.")

    return economy.UPGRADE_COSTS[level]

async def upgrade_card(
    session: AsyncSession, user_id: int, card_id: int, from_level: int
) -> OwnedCard:
    card = await get_card(session, user_id, card_id)

    if card.level != from_level:
        raise AlreadyDone("Карточка уже улучшена.")

    if card.is_national:
        raise GameError("Национальные карточки нельзя улучшать.")

    if card.is_hyper:
        raise GameError("HYPER-карта растёт сама: +1 за каждые 100 матчей.")

    if card.is_live:
        raise GameError("LIVE-карту не улучшить: её уровень — форма реального игрока.")

    if card.position == "G":
        raise GameError("Карточки вратарей нельзя улучшать.")

    if card.ovr >= 80:
        raise GameError("Карточки с рейтингом 80 и выше нельзя улучшать.")

    if card.level >= economy.MAX_LEVEL:
        raise GameError("Карточка уже на максимальном уровне +5.")

    need = economy.UPGRADE_XP[card.level]

    if card.xp < need:
        raise GameError(
            f"Не хватает опыта: {card.xp} из {need}. Карточка получает опыт в матчах в составе."
        )

    cost = upgrade_cost(card.level)

    applied = await change_coins(
        session,
        user_id,
        -cost,
        "upgrade",
        f"upgrade:{card_id}:{card.level + 1}",
    )

    if not applied:
        raise AlreadyDone("Это улучшение уже оплачено.")

    row = await session.get(UserCard, card_id, with_for_update=True)
    assert row is not None

    row.level = card.level + 1
    await session.flush()

    from hockey_bot.game import credits

    await credits.on_upgrade(session, user_id, card_id, row.level)

    return await get_card(session, user_id, card_id)


async def quick_sell(session: AsyncSession, user_id: int, card_id: int) -> int:
    await lock_user(session, user_id)

    card = await get_card(session, user_id, card_id)

    if card.collection != "default":
        raise GameError("Карточки событий нельзя продать.")

    in_lineup = await session.scalar(
        select(LineupSlot).where(LineupSlot.user_card_id == card_id)
    )

    if in_lineup is not None:
        raise GameError("Сначала уберите карточку из состава.")

    price = economy.quick_sell_price(card.base_ovr, card.level)

    if price <= 0:
        raise GameError("Для карточек выше 90 OVR цена продажи не установлена.")

    applied = await change_coins(
        session,
        user_id,
        price,
        "quick_sell",
        f"sell:{card_id}",
    )

    if not applied:
        raise AlreadyDone("Карточка уже продана.")

    await session.execute(
        delete(UserCard).where(UserCard.id == card_id)
    )

    return price

async def sell_duplicates(
    session: AsyncSession,
    user_id: int,
) -> tuple[int, int]:
    """Sell duplicate default cards, keeping one copy of each template and level."""
    await lock_user(session, user_id)

    rows = (
        await session.execute(
            select(UserCard, CardTemplate)
            .join(CardTemplate, CardTemplate.id == UserCard.template_id)
            .where(
                UserCard.user_id == user_id,
                CardTemplate.collection == "default",
            )
            .order_by(UserCard.id)
            .with_for_update(of=UserCard)
        )
    ).all()

    lineup_ids = set(
        (
            await session.scalars(
                select(LineupSlot.user_card_id).where(
                    LineupSlot.user_id == user_id,
                    LineupSlot.user_card_id.is_not(None),
                )
            )
        ).all()
    )

    groups: dict[tuple[str, int], list[tuple[UserCard, CardTemplate]]] = {}

    for card, template in rows:
        key = (card.template_id, card.level)
        groups.setdefault(key, []).append((card, template))

    to_sell = []

    for group in groups.values():
        if len(group) < 2:
            continue

        # Сначала сохраняем карточку, которая стоит в составе.
        # Если такой нет — сохраняем копию с лучшими показателями.
        group.sort(
            key=lambda item: (
                item[0].id in lineup_ids,
                item[0].xp or 0,
                item[0].trophies or 0,
                -item[0].id,
            ),
            reverse=True,
        )

        to_sell.extend(group[1:])

    if not to_sell:
        raise GameError("Повторных карточек для продажи нет.")

    total_coins = sum(
        economy.quick_sell_price(template.base_ovr, card.level)
        for card, template in to_sell
    )

    sold_ids = sorted(card.id for card, _ in to_sell)
    fingerprint = hashlib.sha256(
        ",".join(map(str, sold_ids)).encode()
    ).hexdigest()[:24]

    applied = await change_coins(
        session,
        user_id,
        total_coins,
        "quick_sell_duplicates",
        f"sell_duplicates:{fingerprint}",
    )

    if not applied:
        raise AlreadyDone("Эти повторные карточки уже проданы.")

    await session.execute(
        delete(UserCard).where(
            UserCard.id.in_(sold_ids),
            UserCard.user_id == user_id,
        )
    )

    return len(to_sell), total_coins
