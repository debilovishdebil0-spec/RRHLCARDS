"""Trade rooms between two players (like trading in Roblox / Steam).

1. A player invites another one by Telegram ID (status «invited»).
2. The invited player accepts (room «open») or declines.
3. In the room both add or remove their cards (up to TRADE_MAX_CARDS each, several mid cards
   for one top card is fine) and can chat. Any change of cards removes both confirmations.
4. When both confirm, the cards change hands at once. Either player can close the room.

A side can add coins to its cards (or give only coins for the other side's cards): card ↔ card
or card ↔ coins, never coins ↔ coins, no commission. Coins move in the same transaction as the
cards (ledger keys «trade:<id>:…»), checked against the balance at the moment of the swap.

Every rule is checked again under row locks at the moment of the swap, so a card sold, moved
into the line or traded elsewhere in between cannot be swapped.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from hockey_bot.db.models import (
    CardTemplate,
    LineupSlot,
    Trade,
    TradeItem,
    TradeMessage,
    User,
    UserCard,
)
from hockey_bot.game import economy
from hockey_bot.game.cards import OwnedCard, _owned
from hockey_bot.game.errors import AlreadyDone, Forbidden, GameError, NotEnoughCoins, NotFound
from hockey_bot.game.ledger import change_coins, lock_user

ACTIVE = ("invited", "open")
PROMPT_MINUTES = 15  # a bare number after «Новый обмен» is a Telegram ID for this long


def lock_reason(card: OwnedCard, owner_matches: int, now: datetime | None = None) -> str | None:
    """Все карточки можно обменивать сразу после получения."""
    return None


async def _in_lineup(session: AsyncSession, card_id: int) -> bool:
    return (
        await session.scalar(select(LineupSlot).where(LineupSlot.user_card_id == card_id))
        is not None
    )


async def _owned_card(session: AsyncSession, card_id: int, lock: bool = False):
    query = (
        select(UserCard, CardTemplate)
        .join(CardTemplate, CardTemplate.id == UserCard.template_id)
        .where(UserCard.id == card_id)
    )
    if lock:
        query = query.with_for_update(of=UserCard)
    row = (await session.execute(query)).first()
    if row is None:
        raise NotFound("Карточка не найдена.")
    return row[0], _owned(*row)


async def _check(session: AsyncSession, user: User, card_id: int, lock: bool = False):
    row, card = await _owned_card(session, card_id, lock)
    if row.user_id != user.id:
        raise Forbidden(f"{card.short_name} уже не у владельца.")
    reason = lock_reason(card, user.matches_played)
    if reason:
        raise GameError(f"{card.short_name}: {reason}.")
    return row, card


async def tradable_cards(session: AsyncSession, user: User) -> list[OwnedCard]:
    rows = (
        await session.execute(
            select(UserCard, CardTemplate)
            .join(CardTemplate, CardTemplate.id == UserCard.template_id)
            .where(UserCard.user_id == user.id)
        )
    ).all()

    out = [_owned(row, tpl) for row, tpl in rows]
    out.sort(key=lambda c: (-c.ovr, c.last_name, c.id))
    return out


async def _items(session: AsyncSession, trade_id: int, user_id: int | None) -> list[int]:
    if user_id is None:
        return []
    return list(
        (
            await session.scalars(
                select(TradeItem.card_id)
                .where(TradeItem.trade_id == trade_id, TradeItem.user_id == user_id)
                .order_by(TradeItem.id)
            )
        ).all()
    )


async def _cards(session: AsyncSession, ids: list[int]) -> list[OwnedCard]:
    return [(await _owned_card(session, i))[1] for i in ids]


def _extend(trade: Trade, now: datetime) -> None:
    trade.expires_at = now + timedelta(hours=economy.TRADE_OFFER_HOURS)


@dataclass(frozen=True, slots=True)
class Room:
    trade: Trade
    me: User
    other: User
    mine: list[OwnedCard]
    theirs: list[OwnedCard]
    my_ready: bool
    their_ready: bool
    chat: list[tuple[str, str]]  # (author name, text), oldest first
    my_coins: int = 0
    their_coins: int = 0

    @property
    def i_invited(self) -> bool:
        return self.trade.from_user_id == self.me.id


async def room(session: AsyncSession, trade_id: int, user_id: int) -> Room:
    trade = await session.get(Trade, trade_id)
    if trade is None or user_id not in (trade.from_user_id, trade.to_user_id):
        raise NotFound("Обмен не найден.")
    other_id = trade.to_user_id if trade.from_user_id == user_id else trade.from_user_id
    me, other = await session.get(User, user_id), await session.get(User, other_id)
    mine = await _cards(session, await _items(session, trade.id, user_id))
    theirs = await _cards(session, await _items(session, trade.id, other_id))
    owner_side = trade.from_user_id == user_id
    lines = (
        await session.execute(
            select(TradeMessage.user_id, TradeMessage.text)
            .where(TradeMessage.trade_id == trade.id)
            .order_by(TradeMessage.id.desc())
            .limit(4)
        )
    ).all()
    names = {me.id: me.display_name, other.id: other.display_name}
    chat = [(names.get(uid, "?"), text) for uid, text in reversed(lines)]
    return Room(
        trade,
        me,
        other,
        mine,
        theirs,
        trade.from_ready if owner_side else trade.to_ready,
        trade.to_ready if owner_side else trade.from_ready,
        chat,
        trade.from_coins if owner_side else trade.to_coins,
        trade.to_coins if owner_side else trade.from_coins,
    )


async def prompt(session: AsyncSession, user_id: int, now: datetime) -> None:
    """«Новый обмен» pressed: the next bare number is the partner's Telegram ID."""
    user = await lock_user(session, user_id)
    user.trade_prompt_at = now


async def waits_for_id(session: AsyncSession, user_id: int, now: datetime) -> bool:
    at = await session.scalar(select(User.trade_prompt_at).where(User.id == user_id))
    return at is not None and at > now - timedelta(minutes=PROMPT_MINUTES)


async def invite(
    session: AsyncSession, user_id: int, target_tg_id: int, now: datetime
) -> tuple[Trade, User, bool]:
    """Invite a player by Telegram ID. Returns (trade, target, created)."""
    user = await lock_user(session, user_id)
    target = await session.scalar(select(User).where(User.tg_id == target_tg_id))
    if target is None:
        raise NotFound("Игрок с таким Telegram ID ещё не запускал бота.")
    if target.id == user_id:
        raise Forbidden("Нельзя меняться с самим собой.")
    user.trade_prompt_at = None
    existing = await session.scalar(
        select(Trade).where(
            Trade.status.in_(ACTIVE),
            Trade.expires_at > now,
            ((Trade.from_user_id == user_id) & (Trade.to_user_id == target.id))
            | ((Trade.from_user_id == target.id) & (Trade.to_user_id == user_id)),
        )
    )
    if existing is not None:
        return existing, target, False
    trade = Trade(
        token=secrets.token_urlsafe(9),
        from_user_id=user_id,
        to_user_id=target.id,
        status="invited",
        expires_at=now + timedelta(hours=economy.TRADE_OFFER_HOURS),
    )
    session.add(trade)
    await session.flush()
    return trade, target, True


async def _locked(session: AsyncSession, trade_id: int, user_id: int, now: datetime) -> Trade:
    trade = await session.scalar(select(Trade).where(Trade.id == trade_id).with_for_update())
    if trade is None or user_id not in (trade.from_user_id, trade.to_user_id):
        raise NotFound("Обмен не найден.")
    if trade.status not in ACTIVE or trade.expires_at <= now:
        raise AlreadyDone("Этот обмен уже закрыт.")
    return trade


async def respond(
    session: AsyncSession, user_id: int, trade_id: int, accept: bool, now: datetime
) -> Trade:
    """The invited player opens the room or declines."""
    trade = await _locked(session, trade_id, user_id, now)
    if trade.to_user_id != user_id:
        raise Forbidden("Ответить на приглашение может только приглашённый.")
    if trade.status != "invited":
        raise AlreadyDone("Обмен уже открыт.")
    trade.status = "open" if accept else "declined"
    _extend(trade, now)
    await session.flush()
    return trade


async def toggle(
    session: AsyncSession, user_id: int, trade_id: int, card_id: int, now: datetime
) -> bool:
    """Add or remove one of the user's cards. Both confirmations are removed."""
    trade = await _locked(session, trade_id, user_id, now)
    if trade.status != "open":
        raise GameError("Сначала игрок должен принять приглашение.")
    existing = await session.scalar(
        select(TradeItem).where(
            TradeItem.trade_id == trade.id,
            TradeItem.user_id == user_id,
            TradeItem.card_id == card_id,
        )
    )
    if existing is not None:
        await session.delete(existing)
        added = False
    else:
        if len(await _items(session, trade.id, user_id)) >= economy.TRADE_MAX_CARDS:
            raise GameError(f"Не больше {economy.TRADE_MAX_CARDS} карточек с одной стороны.")
        user = await lock_user(session, user_id)
        await _check(session, user, card_id)
        session.add(TradeItem(trade_id=trade.id, user_id=user_id, card_id=card_id))
        added = True
    trade.from_ready = trade.to_ready = False
    _extend(trade, now)
    await session.flush()
    return added

async def remove_card(
    session: AsyncSession, user_id: int, trade_id: int, card_id: int, now: datetime
) -> bool:
    """Remove a card from the current user's trade offer."""
    trade = await _locked(session, trade_id, user_id, now)

    if trade.status != "open":
        raise GameError("Сначала игрок должен принять приглашение.")

    existing = await session.scalar(
        select(TradeItem).where(
            TradeItem.trade_id == trade.id,
            TradeItem.user_id == user_id,
            TradeItem.card_id == card_id,
        )
    )

    if existing is None:
        return False

    await session.delete(existing)

    trade.from_ready = trade.to_ready = False
    _extend(trade, now)

    await session.flush()
    return True

async def remove_card(
    session: AsyncSession, user_id: int, trade_id: int, card_id: int, now: datetime
) -> bool:
    """Remove a card from the current user's trade offer."""
    trade = await _locked(session, trade_id, user_id, now)

    if trade.status != "open":
        raise GameError("Сначала игрок должен принять приглашение.")

    existing = await session.scalar(
        select(TradeItem).where(
            TradeItem.trade_id == trade.id,
            TradeItem.user_id == user_id,
            TradeItem.card_id == card_id,
        )
    )

    if existing is None:
        return False

    await session.delete(existing)

    trade.from_ready = trade.to_ready = False
    _extend(trade, now)

    await session.flush()
    return True

async def set_coins(
    session: AsyncSession,
    user_id: int,
    trade_id: int,
    amount: int,
    now: datetime,
) -> int:
    """Set the exact number of coins this side adds to the trade."""

    trade = await _locked(session, trade_id, user_id, now)

    if trade.status != "open":
        raise GameError("Сначала игрок должен принять приглашение.")

    amount = int(amount)

    if amount < 0:
        raise GameError("Сумма монет не может быть отрицательной.")

    user = await lock_user(session, user_id)

    if amount > 0 and (
        user.matches_played < economy.TRADE_COINS_MIN_MATCHES
        or now - user.created_at < timedelta(days=economy.TRADE_COINS_MIN_DAYS)
    ):
        raise Forbidden(
            f"Платить монетами в обменах можно после "
            f"{economy.TRADE_COINS_MIN_MATCHES} матчей "
            f"и {economy.TRADE_COINS_MIN_DAYS} дней в игре."
        )

    if amount > user.coins:
        raise NotEnoughCoins(
            f"Не хватает монет: у вас {user.coins}."
        )

    if trade.from_user_id == user_id:
        trade.from_coins = amount
    else:
        trade.to_coins = amount

    trade.from_ready = trade.to_ready = False

    _extend(trade, now)

    await session.flush()

    return amount

async def set_ready(
    session: AsyncSession, user_id: int, trade_id: int, ready: bool, now: datetime
) -> Trade:
    """Confirm (or take back) the current deal. When both confirm, the swap happens."""
    trade = await _locked(session, trade_id, user_id, now)
    if trade.status != "open":
        raise GameError("Сначала игрок должен принять приглашение.")
    if ready:
        give = await _items(session, trade.id, trade.from_user_id)
        take = await _items(session, trade.id, trade.to_user_id)
        if not (give or trade.from_coins) or not (take or trade.to_coins):
            raise GameError("С каждой стороны нужна карточка или монеты.")
        if not give and not take:
            raise GameError("В обмене должна быть хотя бы одна карточка.")
    if trade.from_user_id == user_id:
        trade.from_ready = ready
    else:
        trade.to_ready = ready
    if trade.from_ready and trade.to_ready:
        await _swap(session, trade, now)
    await session.flush()
    return trade


async def _swap(session: AsyncSession, trade: Trade, now: datetime) -> None:
    assert trade.to_user_id is not None

    first, second = sorted((trade.from_user_id, trade.to_user_id))
    users = {
        first: await lock_user(session, first),
        second: await lock_user(session, second),
    }

    owner = users[trade.from_user_id]
    partner = users[trade.to_user_id]

    give_ids = await _items(session, trade.id, owner.id)
    take_ids = await _items(session, trade.id, partner.id)

    try:
        give_rows = [
            (await _check(session, owner, card_id, lock=True))[0]
            for card_id in give_ids
        ]
        take_rows = [
            (await _check(session, partner, card_id, lock=True))[0]
            for card_id in take_ids
        ]
    except GameError:
        trade.from_ready = trade.to_ready = False
        raise

    moved = give_ids + take_ids

    if moved:
        await session.execute(
            delete(LineupSlot).where(LineupSlot.user_card_id.in_(moved))
        )

    try:
        for payer, payee, coins in (
            (owner, partner, trade.from_coins),
            (partner, owner, trade.to_coins),
        ):
            if coins > 0:
                await change_coins(
                    session,
                    payer.id,
                    -coins,
                    "trade",
                    f"trade:{trade.id}:pay",
                )
                await change_coins(
                    session,
                    payee.id,
                    coins,
                    "trade",
                    f"trade:{trade.id}:get",
                )
    except GameError:
        trade.from_ready = trade.to_ready = False
        raise

    for row, new_owner in (
        [(row, partner) for row in give_rows]
        + [(row, owner) for row in take_rows]
    ):
        row.user_id = new_owner.id
        row.acquired_matches = new_owner.matches_played
        # Card trophies are preserved when ownership changes.
        row.source = f"trade:{trade.id}"

    trade.status = "done"
    trade.done_at = now

    others = select(TradeItem.trade_id).where(
        TradeItem.card_id.in_(moved),
        TradeItem.trade_id != trade.id,
    )

    await session.execute(
        update(Trade)
        .where(
            Trade.id.in_(others),
            Trade.status.in_(ACTIVE),
        )
        .values(status="cancelled")
    )

    await _leave_chats(session, trade.id)

async def _leave_chats(session: AsyncSession, trade_id: int) -> None:
    await session.execute(
        update(User).where(User.chat_trade_id == trade_id).values(chat_trade_id=None)
    )


async def close(session: AsyncSession, user_id: int, trade_id: int, now: datetime) -> Trade:
    """Either player closes the room (or declines the invitation)."""
    trade = await _locked(session, trade_id, user_id, now)
    trade.status = "declined" if trade.status == "invited" else "cancelled"
    await _leave_chats(session, trade.id)
    await session.flush()
    return trade


async def enter_chat(session: AsyncSession, user_id: int, trade_id: int, now: datetime) -> None:
    trade = await _locked(session, trade_id, user_id, now)
    if trade.status != "open":
        raise GameError("Чат откроется, когда игрок примет приглашение.")
    user = await lock_user(session, user_id)
    user.chat_trade_id = trade.id


async def leave_chat(session: AsyncSession, user_id: int) -> None:
    user = await lock_user(session, user_id)
    user.chat_trade_id = None


async def chat_trade(session: AsyncSession, user_id: int, now: datetime) -> Trade | None:
    """The open trade this user is chatting in, if any."""
    trade_id = await session.scalar(select(User.chat_trade_id).where(User.id == user_id))
    if trade_id is None:
        return None
    trade = await session.get(Trade, trade_id)
    if trade is None or trade.status != "open" or trade.expires_at <= now:
        return None
    return trade


async def say(
    session: AsyncSession, user_id: int, trade_id: int, text: str, now: datetime
) -> tuple[Trade, User]:
    """Store a chat line; returns (trade, the other player) to relay it."""
    trade = await _locked(session, trade_id, user_id, now)
    text = text.strip()[:500]
    if not text:
        raise GameError("Пустое сообщение.")
    session.add(TradeMessage(trade_id=trade.id, user_id=user_id, text=text))
    _extend(trade, now)
    other_id = trade.to_user_id if trade.from_user_id == user_id else trade.from_user_id
    await session.flush()
    return trade, await session.get(User, other_id)


@dataclass(frozen=True, slots=True)
class TradeRow:
    trade_id: int
    partner: str
    mine: int
    theirs: int
    state: str  # answer (invite to you) | waiting (your invite) | room | confirm


async def my_trades(session: AsyncSession, user_id: int, now: datetime) -> list[TradeRow]:
    rows = (
        await session.scalars(
            select(Trade)
            .where(
                Trade.status.in_(ACTIVE),
                Trade.expires_at > now,
                (Trade.from_user_id == user_id) | (Trade.to_user_id == user_id),
            )
            .order_by(Trade.id.desc())
            .limit(20)
        )
    ).all()
    out = []
    for t in rows:
        owner_side = t.from_user_id == user_id
        other_id = t.to_user_id if owner_side else t.from_user_id
        other = await session.get(User, other_id)
        if t.status == "invited":
            state = "waiting" if owner_side else "answer"
        else:
            their_ready = t.to_ready if owner_side else t.from_ready
            state = "confirm" if their_ready else "room"
        out.append(
            TradeRow(
                t.id,
                other.display_name if other else "?",
                len(await _items(session, t.id, user_id)),
                len(await _items(session, t.id, other_id)),
                state,
            )
        )
    order = {"answer": 0, "confirm": 1, "room": 2, "waiting": 3}
    out.sort(key=lambda r: (order[r.state], -r.trade_id))
    return out
