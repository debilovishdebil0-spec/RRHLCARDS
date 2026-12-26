"""«Путь в Зал славы»: a permanent road up to 100 000 career points.

Career points are every card point the player's cards ever won (losses and the season cut do not
take them away), so the road never goes back. Fresh cards win +10 per victory and old ones only
+3, which is why playing many different cards climbs the road much faster.

A passed step only sends a notice; the player takes it with «Забрать» on the road screen. Every
step is paid once through grant_once; steps passed before the road appeared wait there too.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from hockey_bot.db.models import (
    CardTemplate,
    CoinLedger,
    Pack,
    RewardGrant,
    User,
    UserCard,
)
from hockey_bot.game.errors import GameError
from hockey_bot.game import economy, loot
from hockey_bot.game.ledger import grant_once


def is_open(now: datetime | None = None) -> bool:
    """The road, its leaderboards and rewards are visible only after the release."""
    return (now or datetime.now(UTC)) >= datetime.fromisoformat(economy.CAREER_START)


def rank_of(points: int) -> str:
    name = economy.CAREER_RANKS[0][1]
    for need, title in economy.CAREER_RANKS:
        if points >= need:
            name = title
    return name


def next_step(points: int):
    return next((s for s in economy.CAREER_STEPS if points < s[0]), None)


def reward_name(kind: str, value) -> str:
    if kind == "coins":
        return f"{value} монет"
    if kind == "singles":
        if value == 1:
            return "карточка"
        word = "карточки" if 2 <= int(value) <= 4 else "карточек"
        return f"{value} {word} по одной"
    if kind == "pack":
        return "3 карты на выбор" if value == 1 else f"{value} × 3 карты на выбор"
    if kind == "totw":
        return "карта Team of the Week"
    return "эксклюзивная карта Зала славы"


async def _grant(session: AsyncSession, user: User, kind: str, value, key: str) -> list[str]:
    if kind == "coins":
        got = await loot.grant(session, user, "coins", value, key)
        return [got.text] if got else []
    if kind == "singles":
        out = []
        for i in range(int(value)):
            if await loot.grant(session, user, "pack", "single", f"{key}:{i}"):
                out.append("x")
        return [reward_name(kind, len(out))] if out else []
    if kind == "pack":
        n = 0
        for i in range(int(value)):
            if await loot.grant(session, user, "pack", "standard", f"{key}:{i}"):
                n += 1
        return [reward_name(kind, n)] if n else []
    if kind == "totw":
        got = await loot.grant(session, user, "card", "totw", key)
        return [got.text] if got else []
    got = await loot.grant(session, user, "template", (str(value), 0), key)
    return [got.text] if got else []


async def _reward_delivered(
    session: AsyncSession,
    user_id: int,
    kind: str,
    value,
    key: str,
) -> bool:
    """Check that the actual reward exists, not just its claim marker."""

    if kind == "coins":
        found = await session.scalar(
            select(CoinLedger.id)
            .where(
                CoinLedger.user_id == user_id,
                CoinLedger.source_key == key,
            )
            .limit(1)
        )
        return found is not None

    if kind in ("singles", "pack"):
        source_keys = [f"{key}:{i}" for i in range(int(value))]
    elif kind == "totw":
        source_keys = [key]
    elif kind == "exclusive":
        found = await session.scalar(
            select(UserCard.id)
            .where(
                UserCard.user_id == user_id,
                UserCard.source == key,
            )
            .limit(1)
        )
        return found is not None
    else:
        return False

    found_keys = set(
        (
            await session.scalars(
                select(Pack.source_key).where(
                    Pack.user_id == user_id,
                    Pack.source_key.in_(source_keys),
                )
            )
        ).all()
    )

    return set(source_keys).issubset(found_keys)


async def pending(session: AsyncSession, user: User) -> list[int]:
    """Reached steps whose actual rewards have not been delivered."""
    if not is_open():
        return []

    taken = set(
        (
            await session.scalars(
                select(RewardGrant.source_key).where(
                    RewardGrant.user_id == user.id,
                    RewardGrant.source_key.like("career:%"),
                )
            )
        ).all()
    )

    points = user.career_points or 0
    waiting = []

    for need, kind, value in economy.CAREER_STEPS:
        if need > points:
            break

        key = f"career:{need}"
        delivered = await _reward_delivered(
            session,
            user.id,
            kind,
            value,
            key,
        )

        if key not in taken or not delivered:
            waiting.append(need)

    return waiting

def notices(before: int, after: int) -> list[str]:
    """Steps passed by going from `before` to `after` career points."""
    if not is_open():
        return []
    return [
        f"Путь в Зал славы · шаг {need:,} пройден: награда ждёт, заберите её на «Пути»".replace(
            ",", " "
        )
        for need, kind, value in economy.CAREER_STEPS
        if before < need <= after
    ]


async def claim(
    session: AsyncSession,
    user: User,
) -> tuple[list[str], list[str]]:
    """Pay every reached step independently. Failed rewards remain claimable."""

    if not is_open():
        return [], []

    received = []
    errors = []

    taken = set(
        (
            await session.scalars(
                select(RewardGrant.source_key).where(
                    RewardGrant.user_id == user.id,
                    RewardGrant.source_key.like("career:%"),
                )
            )
        ).all()
    )

    for need, kind, value in economy.CAREER_STEPS:
        if user.career_points < need:
            break

        key = f"career:{need}"
        marked = key in taken

        delivered = await _reward_delivered(
            session,
            user.id,
            kind,
            value,
            key,
        )

        if marked and delivered:
            continue

        step_rewards = []

        try:
            async with session.begin_nested():
                if not delivered:
                    step_rewards = await _grant(
                        session,
                        user,
                        kind,
                        value,
                        key,
                    )

                    delivered = await _reward_delivered(
                        session,
                        user.id,
                        kind,
                        value,
                        key,
                    )

                    if not delivered:
                        raise GameError(
                            "Награда не выдана. Она останется доступной для повторной попытки."
                        )

                if not marked:
                    if not await grant_once(
                        session,
                        user.id,
                        key,
                        {"points": user.career_points},
                    ):
                        raise GameError(
                            "Награда уже обрабатывается. Откройте экран ещё раз."
                        )

                from hockey_bot.game import credits

                credit_amount = await credits.on_career_step(
                    session,
                    user,
                    need,
                )

                if credit_amount:
                    step_rewards.append(f"{credit_amount} кредитов")

        except GameError as exc:
            errors.append(
                f"Шаг {need:,}: {exc.message}".replace(",", " ")
            )
            continue

        if not step_rewards:
            step_rewards.append("основная награда уже была выдана ранее")

        received.append(
            f"Путь в Зал славы · {need:,}: {' + '.join(step_rewards)}".replace(",", " ")
        )

        taken.add(key)

    return received, errors

def add_points(user: User, deltas: list[int]) -> int:
    """Add the positive card-point gains of one match. Returns the added amount."""
    gained = sum(d for d in deltas if d > 0)
    user.career_points = (user.career_points or 0) + gained
    return gained


async def leaderboard(session: AsyncSession, limit: int = 10) -> list[User]:
    return list(
        (
            await session.scalars(
                select(User)
                .where(User.is_bot.is_(False), User.is_banned.is_(False), User.career_points > 0)
                .order_by(User.career_points.desc(), User.id)
                .limit(limit)
            )
        ).all()
    )


async def place(session: AsyncSession, user: User) -> int | None:
    if not user.career_points:
        return None
    ahead = await session.scalar(
        select(func.count())
        .select_from(User)
        .where(
            User.is_bot.is_(False),
            User.is_banned.is_(False),
            User.career_points > user.career_points,
        )
    )
    return int(ahead or 0) + 1


async def card_leaderboard(
    session: AsyncSession, template_id: str, limit: int = 10
) -> list[tuple[User, int]]:
    """Who has the most card points on this exact card (best copy per player)."""
    best = func.max(UserCard.trophies).label("pts")
    rows = (
        await session.execute(
            select(User, best)
            .join(UserCard, UserCard.user_id == User.id)
            .where(
                UserCard.template_id == template_id,
                User.is_bot.is_(False),
                User.is_banned.is_(False),
            )
            .group_by(User.id)
            .having(func.max(UserCard.trophies) > 0)
            .order_by(best.desc(), User.id)
            .limit(limit)
        )
    ).all()
    return [(u, int(p)) for u, p in rows]


@dataclass(frozen=True, slots=True)
class View:
    points: int
    rank: str
    place: int | None
    next_need: int | None
    next_reward: str | None
    prev_need: int
    passed: int
    total: int
    exclusives: list[tuple[int, str, bool]]  # (need, card name, reached)
    pending: int = 0  # passed steps waiting for «Забрать»


async def view(session: AsyncSession, user: User) -> View:
    points = user.career_points or 0
    nxt = next_step(points)

    prev = max(
        [need for need, _, _ in economy.CAREER_STEPS if need <= points],
        default=0,
    )

    exclusives = []

    for need, kind, value in economy.CAREER_STEPS:
        if kind != "exclusive":
            continue

        tpl = await session.get(CardTemplate, str(value))

        if tpl is None:
            card_name = f"не найдена в каталоге ({value})"
        else:
            card_name = (
                f"{tpl.first_name.title()} "
                f"{tpl.last_name.title()} · {tpl.base_ovr}"
            )

        owned = await session.scalar(
            select(UserCard.id)
            .where(
                UserCard.user_id == user.id,
                UserCard.template_id == str(value),
            )
            .limit(1)
        )

        exclusives.append((need, card_name, owned is not None))

    return View(
        points=points,
        rank=rank_of(points),
        place=await place(session, user),
        next_need=nxt[0] if nxt else None,
        next_reward=reward_name(nxt[1], nxt[2]) if nxt else None,
        prev_need=prev,
        passed=sum(
            1 for need, _, _ in economy.CAREER_STEPS if need <= points
        ),
        total=len(economy.CAREER_STEPS),
        exclusives=exclusives,
        pending=len(await pending(session, user)),
    )


async def exclusive_cards(session: AsyncSession) -> list:
    """The road's exclusive cards (level 0) for the screen, in road order."""
    from hockey_bot.game.cards import _owned

    out = []
    for _, kind, value in economy.CAREER_STEPS:
        if kind == "exclusive":
            tpl = await session.get(CardTemplate, str(value))
            if tpl is not None:
                out.append(_owned(UserCard(id=0, template_id=tpl.id, level=0, source=""), tpl))
    return out
