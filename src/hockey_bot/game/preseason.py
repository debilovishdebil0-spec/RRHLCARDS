"""Free predictions for the RRHL preseason tournament."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from hockey_bot.db.models import (
    PreseasonMatch,
    PreseasonPick,
    User,
)
from hockey_bot.game.errors import GameError, NotFound
from hockey_bot.game.settings_store import is_preseason_frozen
from hockey_bot.game.ledger import change_coins, lock_user


REWARD_COINS = 650


def _team_name(value: str) -> str:
    name = value.strip()

    if not name or len(name) > 64:
        raise GameError(
            "Название команды должно содержать от 1 до 64 символов."
        )

    return name


async def list_matches(session: AsyncSession) -> list[PreseasonMatch]:
    return list(
        (
            await session.scalars(
                select(PreseasonMatch).order_by(PreseasonMatch.id)
            )
        ).all()
    )


async def list_for_user(
    session: AsyncSession,
    user_id: int,
) -> list[tuple[PreseasonMatch, str | None]]:
    rows = (
        await session.execute(
            select(PreseasonMatch, PreseasonPick.pick)
            .outerjoin(
                PreseasonPick,
                (PreseasonPick.match_id == PreseasonMatch.id)
                & (PreseasonPick.user_id == user_id),
            )
            .order_by(PreseasonMatch.id)
        )
    ).all()

    return list(rows)


async def match_for_user(
    session: AsyncSession,
    user_id: int,
    match_id: int,
) -> tuple[PreseasonMatch, str | None]:
    row = (
        await session.execute(
            select(PreseasonMatch, PreseasonPick.pick)
            .outerjoin(
                PreseasonPick,
                (PreseasonPick.match_id == PreseasonMatch.id)
                & (PreseasonPick.user_id == user_id),
            )
            .where(PreseasonMatch.id == match_id)
        )
    ).first()

    if row is None:
        raise NotFound("Матч не найден.")

    return row[0], row[1]


async def add_match(
    session: AsyncSession,
    home_name: str,
    away_name: str,
) -> PreseasonMatch:
    home = _team_name(home_name)
    away = _team_name(away_name)

    if home.casefold() == away.casefold():
        raise GameError("Укажи две разные команды.")

    match = PreseasonMatch(
        home_name=home,
        away_name=away,
        status="open",
    )

    session.add(match)
    await session.flush()

    return match


async def edit_match(
    session: AsyncSession,
    match_id: int,
    home_name: str,
    away_name: str,
) -> PreseasonMatch:
    match = await session.scalar(
        select(PreseasonMatch)
        .where(PreseasonMatch.id == match_id)
        .with_for_update()
    )

    if match is None:
        raise NotFound("Матч не найден.")

    if match.status != "open":
        raise GameError("Нельзя менять завершённый матч.")

    count = await session.scalar(
        select(func.count())
        .select_from(PreseasonPick)
        .where(PreseasonPick.match_id == match_id)
    )

    if count:
        raise GameError(
            "Игроки уже сделали прогнозы. "
            "Изменять команды после этого нельзя."
        )

    home = _team_name(home_name)
    away = _team_name(away_name)

    if home.casefold() == away.casefold():
        raise GameError("Укажи две разные команды.")

    match.home_name = home
    match.away_name = away

    await session.flush()

    return match


async def delete_match(
    session: AsyncSession,
    match_id: int,
) -> None:
    match = await session.scalar(
        select(PreseasonMatch)
        .where(PreseasonMatch.id == match_id)
        .with_for_update()
    )

    if match is None:
        raise NotFound("Матч не найден.")

    if match.status != "open":
        raise GameError("Завершённый матч удалить нельзя.")

    count = await session.scalar(
        select(func.count())
        .select_from(PreseasonPick)
        .where(PreseasonPick.match_id == match_id)
    )

    if count:
        raise GameError(
            "На этот матч уже сделаны прогнозы. Удаление невозможно."
        )

    await session.delete(match)
    await session.flush()


async def set_pick(
    session: AsyncSession,
    user_id: int,
    match_id: int,
    pick: str,
    now: datetime,
) -> PreseasonMatch:
    if pick not in ("home", "away"):
        raise GameError("Неизвестный выбор.")

    match = await session.scalar(
        select(PreseasonMatch)
        .where(PreseasonMatch.id == match_id)
        .with_for_update()
    )

    if match is None:
        raise NotFound("Матч не найден.")

    if match.status != "open":
        raise GameError("Этот матч уже завершён. Прогноз закрыт.")

    if await is_preseason_frozen(session):
        raise GameError(
            "🔒 Предикты временно заморожены администратором. "
            "Выбор варианта ответа закрыт."
        )

    await lock_user(session, user_id)

    existing = await session.scalar(
        select(PreseasonPick)
        .where(
            PreseasonPick.match_id == match_id,
            PreseasonPick.user_id == user_id,
        )
        .with_for_update()
    )

    if existing is None:
        session.add(
            PreseasonPick(
                match_id=match_id,
                user_id=user_id,
                pick=pick,
                created_at=now,
            )
        )
    else:
        existing.pick = pick
        existing.created_at = now

    await session.flush()

    return match


async def set_result(
    session: AsyncSession,
    match_id: int,
    winner: str,
    now: datetime,
) -> tuple[str, list[tuple[int, str]]]:
    """Set a winner and pay 650 coins to every correct prediction."""

    if winner not in ("home", "away"):
        raise GameError("Победитель указан неправильно.")

    match = await session.scalar(
        select(PreseasonMatch)
        .where(PreseasonMatch.id == match_id)
        .with_for_update()
    )

    if match is None:
        raise NotFound("Матч не найден.")

    if match.status != "open":
        raise GameError("Результат этого матча уже был объявлен.")

    rows = (
        await session.execute(
            select(
                User.id,
                User.tg_id,
                User.display_name,
                PreseasonPick.pick,
            )
            .join(
                User,
                User.id == PreseasonPick.user_id,
            )
            .where(PreseasonPick.match_id == match_id)
            .order_by(User.id)
        )
    ).all()

    rewarded = []

    for user_id, tg_id, display_name, player_pick in rows:
        if player_pick != winner:
            continue

        paid = await change_coins(
            session,
            user_id,
            REWARD_COINS,
            "preseason_prediction",
            f"preseason:{match_id}:winner:{user_id}",
        )

        if paid:
            rewarded.append((tg_id, display_name))

    match.winner = winner
    match.status = "settled"
    match.settled_at = now

    await session.flush()

    winning_team = (
        match.home_name if winner == "home" else match.away_name
    )

    return winning_team, rewarded
