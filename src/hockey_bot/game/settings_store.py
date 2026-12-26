"""Runtime switches stored in the database (survive restarts, changed by admins)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from hockey_bot.db.models import AppSetting


async def is_matchmaking_enabled(session: AsyncSession) -> bool:
    row = await session.scalar(select(AppSetting).where(AppSetting.key == "matchmaking"))
    return True if row is None else bool(row.value.get("enabled", True))


async def set_matchmaking_enabled(session: AsyncSession, enabled: bool) -> None:
    stmt = insert(AppSetting).values(key="matchmaking", value={"enabled": enabled})
    stmt = stmt.on_conflict_do_update(
        index_elements=[AppSetting.key], set_={"value": stmt.excluded.value}
    )
    await session.execute(stmt)


async def is_bots_enabled(session: AsyncSession) -> bool:
    row = await session.scalar(select(AppSetting).where(AppSetting.key == "bots"))
    return True if row is None else bool(row.value.get("enabled", True))


async def set_bots_enabled(session: AsyncSession, enabled: bool) -> None:
    stmt = insert(AppSetting).values(key="bots", value={"enabled": enabled})
    stmt = stmt.on_conflict_do_update(
        index_elements=[AppSetting.key], set_={"value": stmt.excluded.value}
    )
    await session.execute(stmt)

async def is_preseason_frozen(session: AsyncSession) -> bool:
    row = await session.scalar(
        select(AppSetting).where(
            AppSetting.key == "preseason_predictions"
        )
    )

    return False if row is None else bool(
        row.value.get("frozen", False)
    )


async def set_preseason_frozen(
    session: AsyncSession,
    frozen: bool,
) -> None:
    stmt = insert(AppSetting).values(
        key="preseason_predictions",
        value={"frozen": frozen},
    )

    stmt = stmt.on_conflict_do_update(
        index_elements=[AppSetting.key],
        set_={"value": stmt.excluded.value},
    )

    await session.execute(stmt)
