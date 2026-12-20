"""Admin operations. Every action is written to admin_actions for audit."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from hockey_bot.db.models import AdminAction, CardTemplate, Match, RewardGrant, User, UserCard
from hockey_bot.game.cards import OwnedCard, add_card
from hockey_bot.game.errors import GameError, NotFound
from hockey_bot.game.ledger import change_coins, lock_user
from hockey_bot.game.matches import cancel_match
from hockey_bot.game.settings_store import set_bots_enabled, set_matchmaking_enabled


async def audit(
    session: AsyncSession,
    admin_tg_id: int,
    action: str,
    target_user_id: int | None,
    payload: dict[str, Any],
) -> AdminAction:
    row = AdminAction(
        admin_tg_id=admin_tg_id, action=action, target_user_id=target_user_id, payload=payload
    )
    session.add(row)
    await session.flush()
    return row


async def find_user(session: AsyncSession, ref: str) -> User:
    """`ref` is a Telegram id (digits) or an internal id with '#' (e.g. #15)."""
    ref = ref.strip()
    if ref.startswith("#") and ref[1:].isdigit():
        user = await session.get(User, int(ref[1:]))
    elif ref.lstrip("-").isdigit():
        user = await session.scalar(select(User).where(User.tg_id == int(ref)))
    else:
        raise GameError("Укажите Telegram ID (число) или #внутренний_id.")
    if user is None:
        raise NotFound("Пользователь не найден.")
    return user


async def find_users(session: AsyncSession, ref: str, limit: int = 10) -> list[User]:
    ref = ref.strip()

    # Внутренний номер (#15) или числовой Telegram ID
    if ref.startswith("#") or ref.lstrip("-").isdigit():
        return [await find_user(session, ref)]

    # Поиск по точному Telegram username: @username
    if ref.startswith("@"):
        username = ref[1:].strip()

        if len(username) < 2:
            raise GameError("Укажите Telegram username после символа @.")

        users = (
            await session.scalars(
                select(User)
                .where(
                    User.username.ilike(username),
                    User.is_bot.is_(False),
                )
                .order_by(User.id)
                .limit(limit)
            )
        ).all()

    else:
        # Поиск по отображаемому имени или username без @
        if len(ref) < 2:
            raise GameError(
                "Укажите ник, @username, Telegram ID или #внутренний_id."
            )

        pattern = f"%{ref}%"

        users = (
            await session.scalars(
                select(User)
                .where(
                    or_(
                        User.display_name.ilike(pattern),
                        User.username.ilike(pattern),
                    ),
                    User.is_bot.is_(False),
                )
                .order_by(User.id)
                .limit(limit)
            )
        ).all()

    if not users:
        raise NotFound("Игрок не найден.")

    return list(users)

async def give_card(
    session: AsyncSession, admin_tg_id: int, ref: str, template_id: str, level: int = 0
) -> tuple[User, OwnedCard]:
    if not 0 <= level <= 5:
        raise GameError("Уровень должен быть от 0 до 5.")
    user = await find_user(session, ref)
    card = await add_card(session, user.id, template_id, source=f"admin:{admin_tg_id}", level=level)
    await audit(
        session,
        admin_tg_id,
        "give_card",
        user.id,
        {"template_id": template_id, "level": level, "card_id": card.id},
    )
    return user, card


async def give_coins(session: AsyncSession, admin_tg_id: int, ref: str, amount: int) -> User:
    if amount == 0:
        raise GameError("Сумма не может быть нулевой.")
    user = await find_user(session, ref)
    action = await audit(session, admin_tg_id, "give_coins", user.id, {"amount": amount})
    await change_coins(session, user.id, amount, "admin", f"admin:{action.id}")
    return user


async def give_pack(session: AsyncSession, admin_tg_id: int, ref: str, pack_type: str) -> User:
    """Test grant of a card choice: single, standard, pick72, pick75 or pick:<collection>."""
    from hockey_bot.game import economy
    from hockey_bot.game.packs import grant_pack

    if pack_type not in economy.PICKS and not pack_type.startswith("pick:"):
        raise GameError("Тип: " + ", ".join(economy.PICKS) + " или pick:<коллекция>")
    user = await find_user(session, ref)
    action = await audit(session, admin_tg_id, "give_pack", user.id, {"pack": pack_type})
    await grant_pack(session, user.id, pack_type, f"admin:{action.id}")
    return user


async def set_balance(session: AsyncSession, admin_tg_id: int, ref: str, balance: int) -> User:
    if balance < 0:
        raise GameError("Баланс не может быть отрицательным.")
    user = await find_user(session, ref)
    locked = await lock_user(session, user.id)
    delta = balance - locked.coins
    action = await audit(
        session, admin_tg_id, "set_balance", user.id, {"from": locked.coins, "to": balance}
    )
    if delta:
        await change_coins(session, user.id, delta, "admin_set", f"admin:{action.id}")
    return locked


@dataclass(frozen=True, slots=True)
class UserInfo:
    user: User
    cards: int


async def user_info(session: AsyncSession, ref: str) -> UserInfo:
    user = await find_user(session, ref)
    cards = await session.scalar(
        select(func.count()).select_from(UserCard).where(UserCard.user_id == user.id)
    )
    return UserInfo(user, int(cards or 0))


async def toggle_matchmaking(session: AsyncSession, admin_tg_id: int, enabled: bool) -> None:
    await set_matchmaking_enabled(session, enabled)
    await audit(session, admin_tg_id, "matchmaking", None, {"enabled": enabled})


async def toggle_bots(session: AsyncSession, admin_tg_id: int, enabled: bool) -> None:
    await set_bots_enabled(session, enabled)
    await audit(session, admin_tg_id, "bots", None, {"enabled": enabled})


async def admin_cancel_match(session: AsyncSession, admin_tg_id: int, match_id: int) -> Match:
    match = await cancel_match(session, match_id, "Матч отменён администратором.")
    await audit(session, admin_tg_id, "cancel_match", None, {"match_id": match_id})
    return match


async def search_templates(
    session: AsyncSession, query: str, limit: int = 10
) -> list[CardTemplate]:
    q = f"%{query.strip().upper()}%"
    return list(
        (
            await session.scalars(
                select(CardTemplate)
                .where((CardTemplate.last_name.ilike(q)) | (CardTemplate.id.ilike(q)))
                .order_by(CardTemplate.collection, CardTemplate.base_ovr.desc())
                .limit(limit)
            )
        ).all()
    )


async def broadcast_recipients(session: AsyncSession) -> list[int]:
    return list(
        (
            await session.scalars(
                select(User.tg_id)
                .where(User.is_banned.is_(False), User.is_bot.is_(False))
                .order_by(User.id)
            )
        ).all()
    )


async def give_plus(
    session: AsyncSession, admin_tg_id: int, ref: str, days: int, now
) -> tuple[User, object]:
    """Test grant of FACEOFF+ while payments are not connected."""
    from hockey_bot.game import plus

    if not 1 <= days <= 365:
        raise GameError("Срок от 1 до 365 дней.")
    user = await find_user(session, ref)
    action = await audit(session, admin_tg_id, "give_plus", user.id, {"days": days})
    until = await plus.grant(session, user, days, now, f"admin:{action.id}")
    return user, until


async def _bundle_given(session: AsyncSession, user_id: int, prefix: str) -> bool:
    """A bundle is sold once per account. Earlier grants were keyed by the audit row
    (`<prefix>:bundle:admin:<id>`), so any grant under the prefix counts."""
    found = await session.scalar(
        select(RewardGrant.id)
        .where(
            RewardGrant.user_id == user_id,
            RewardGrant.source_key.like(f"{prefix}:bundle:%"),
        )
        .limit(1)
    )
    return found is not None


async def give_sp_bundle(
    session: AsyncSession, admin_tg_id: int, ref: str
) -> tuple[User, list[str]]:
    """«Ранний доступ» (Steampunk) by hand while payments are not connected."""
    from hockey_bot.game import steampunk

    user = await lock_user(session, (await find_user(session, ref)).id)
    await audit(session, admin_tg_id, "give_sp_bundle", user.id, {})
    if await _bundle_given(session, user.id, "sp"):
        return user, []
    return user, await steampunk.grant_bundle(session, user, "sold")


async def give_sp(session: AsyncSession, admin_tg_id: int, ref: str, gears: int, blueprints: int):
    """Steampunk gears and blueprints for tests."""
    from hockey_bot.game import steampunk

    user = await find_user(session, ref)
    await audit(session, admin_tg_id, "give_sp", user.id, {"gears": gears, "bp": blueprints})
    await steampunk.wallet(session, user.id)
    await steampunk._add(session, user.id, gears=gears, blueprints=blueprints)
    return user


async def give_bs_bundle(
    session: AsyncSession, admin_tg_id: int, ref: str
) -> tuple[User, list[str]]:
    """«Земля Салавата» by hand while payments are not connected."""
    from hockey_bot.game import bashkortostan

    user = await lock_user(session, (await find_user(session, ref)).id)
    await audit(session, admin_tg_id, "give_bs_bundle", user.id, {})
    if await _bundle_given(session, user.id, "bs"):
        return user, []
    return user, await bashkortostan.grant_bundle(session, user, "sold")


async def give_pass(session: AsyncSession, admin_tg_id: int, ref: str, now) -> tuple[User, bool]:
    """FACEOFF Pass+ of the current season by hand (sold by the seller until payments are on).
    False if the player has it already: a repeated command gives nothing."""
    from hockey_bot.game import nhlpass

    user = await find_user(session, ref)
    action = await audit(session, admin_tg_id, "give_pass", user.id, {})
    return user, await nhlpass.grant_pass(session, user.id, now, {"admin_action": action.id})


async def give_pass_boost(
    session: AsyncSession, admin_tg_id: int, ref: str, now
) -> tuple[User, int]:
    """FACEOFF Pass+ «Рывок» by hand: Pass+ and 10 levels, once a season (0 if given before)."""
    from hockey_bot.game import nhlpass

    user = await lock_user(session, (await find_user(session, ref)).id)
    action = await audit(session, admin_tg_id, "give_pass_boost", user.id, {})
    return user, await nhlpass.boost(session, user.id, now, {"admin_action": action.id})


async def give_starter(session: AsyncSession, admin_tg_id: int, ref: str) -> tuple[User, list[str]]:
    """«Стартовый набор» by hand: only to an account that has bought nothing yet, once."""
    from hockey_bot.game import economy, starter

    user = await lock_user(session, (await find_user(session, ref)).id)
    await audit(session, admin_tg_id, "give_starter", user.id, {})
    if await starter.got_it(session, user.id):
        return user, []  # a repeated command gives nothing
    if await starter.bought_before(session, user.id):
        raise GameError(
            f"Игрок #{user.id} уже что-то покупал: «{economy.STARTER_TITLE}» только для "
            "первой покупки. Деньги не берите."
        )
    return user, await starter.grant(session, user)


async def give_gs_pack(session: AsyncSession, admin_tg_id: int, ref: str) -> tuple[User, str]:
    """«Пак Global Series» by hand: one card of the three the player does not have yet."""
    from hockey_bot.game import gseries

    user = await lock_user(session, (await find_user(session, ref)).id)
    await audit(session, admin_tg_id, "give_gs_pack", user.id, {})
    return user, await gseries.grant(session, user)


async def elite_ok(session: AsyncSession, admin_tg_id: int, ref: str, now) -> tuple[User, object]:
    """«Элита FACEOFF»: confirm a pink avatar the bot cannot see (hidden by privacy)."""
    from hockey_bot.game import elite

    user = await find_user(session, ref)
    await audit(session, admin_tg_id, "elite_ok", user.id, {})
    return user, await elite.confirm(session, user, now)


async def clan_rename(
    session: AsyncSession, admin_tg_id: int, clan_id: int, name: str
) -> tuple[str, str]:
    """A new name for a clan (an offensive one). Returns (old, new)."""
    from hockey_bot.game import clans

    old, new = await clans.rename(session, clan_id, name)
    await audit(session, admin_tg_id, "clan_rename", None, {"clan_id": clan_id, "old": old})
    return old, new


async def give_hw_bundle(
    session: AsyncSession, admin_tg_id: int, ref: str
) -> tuple[User, list[str]]:
    """The Halloween bundle by hand while payments are not connected."""
    from hockey_bot.game import halloween

    user = await lock_user(session, (await find_user(session, ref)).id)
    await audit(session, admin_tg_id, "give_hw_bundle", user.id, {})
    if await _bundle_given(session, user.id, "hw"):
        return user, []
    return user, await halloween.grant_bundle(session, user, "sold")
