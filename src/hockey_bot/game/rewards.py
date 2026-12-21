"""Finishing a match: statistics, rating, coins, event points, tasks and the free pack.

Runs in the same transaction that marks the match finished. Double payouts are prevented by
(1) the match row lock + status check and (2) unique keys on every ledger/grant/points row.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy import update as sql_update
from sqlalchemy.ext.asyncio import AsyncSession

from hockey_bot.config import Settings
from hockey_bot.db.models import Match, RewardGrant, User, UserCard
from hockey_bot.game import (
    achievements,
    career,
    economy,
    halloween,
    loot,
    nhlpass,
    plus,
    quests,
    referrals,
    trophies,
)
from hockey_bot.game.events import (
    add_points,
    claim_milestones,
    get_active_event,
    on_match_finished,
)
from hockey_bot.game.ledger import change_coins, grant_once, lock_user
from hockey_bot.game.packs import grant_pack
from hockey_bot.sim.types import MatchState, Side


def elo_delta(rating: int, opponent: int, won: bool, k: int = economy.ELO_K) -> int:
    expected = 1 / (1 + 10 ** ((opponent - rating) / 400))
    return round(k * ((1.0 if won else 0.0) - expected))


def match_coins(won: bool, decided_in: str, goals: int, friendly: bool) -> int:
    if won:
        base = economy.COINS_WIN
    elif decided_in in ("OT", "SO"):
        base = economy.COINS_OT_LOSS
    else:
        base = economy.COINS_LOSS
    total = base + economy.COINS_PER_GOAL * min(goals, economy.COINS_GOALS_CAP)
    return int(total * economy.FRIENDLY_MULTIPLIER) if friendly else total


def day_start(now: datetime) -> datetime:
    """Start of the bonus day (midnight Moscow time) as an aware UTC datetime."""
    shift = timedelta(hours=economy.DAILY_RESET_UTC_OFFSET_HOURS)
    local = now.astimezone(UTC) + shift
    return local.replace(hour=0, minute=0, second=0, microsecond=0) - shift


async def rewarded_since(session: AsyncSession, user_id: int, since: datetime) -> int:
    return (
        await session.scalar(
            select(func.count())
            .select_from(RewardGrant)
            .where(
                RewardGrant.user_id == user_id,
                RewardGrant.source_key.like("match:%"),
                RewardGrant.created_at >= since,
            )
        )
        or 0
    )


async def wins_since(session: AsyncSession, user_id: int, since: datetime) -> int:
    return (
        await session.scalar(
            select(func.count())
            .select_from(RewardGrant)
            .where(
                RewardGrant.user_id == user_id,
                RewardGrant.source_key.like("match:%"),
                RewardGrant.created_at >= since,
                RewardGrant.payload["won"].as_boolean().is_(True),
            )
        )
        or 0
    )


async def daily_trophy(
    session: AsyncSession,
    user: User,
    now: datetime,
    rng: random.Random | None = None,
    is_plus: bool = False,
) -> dict | None:
    """A fixed trophy for each of the first TROPHIES_PER_DAY rewarded wins (8 with plus)."""
    start = day_start(now)
    wins = await wins_since(session, user.id, start)
    limit = economy.PLUS_TROPHIES_PER_DAY if is_plus else economy.TROPHIES_PER_DAY
    if not 0 < wins <= limit:
        return None
    day = (start + timedelta(hours=economy.DAILY_RESET_UTC_OFFSET_HOURS)).date().isoformat()
    key = f"trophy:{day}:{wins}"
    code, title, kind, value = loot.trophy(wins)
    if not await grant_once(session, user.id, key, {"rarity": code}):
        return None
    reward = await loot.grant(session, user, kind, value, key)
    if reward is None:
        return None
    text = reward.text
    if wins == economy.TROPHIES_PER_DAY:  # the last trophy of a usual day
        from hockey_bot.game import steampunk

        extra = await steampunk.on_mythic_trophy(session, user, key, now)
        if extra:
            text += f" + {extra}"
    return {"rarity": code, "title": title, "text": text, "number": wins, "of": limit}


async def _player_metrics(
    session: AsyncSession, match: Match, side: Side, lineup: list, won: bool, card_ids: list[int]
) -> dict[str, int]:
    """Per-player quest progress: played/won with a card, goals scored by a card."""
    if not card_ids:
        return {}
    templates = dict(
        (
            await session.execute(
                select(UserCard.id, UserCard.template_id).where(UserCard.id.in_(card_ids))
            )
        ).all()
    )
    by_name = {}
    metrics: dict[str, int] = {}
    for p in lineup:
        tid = templates.get(int(p["card_id"])) if str(p.get("card_id", "")).isdigit() else None
        if tid is None:
            continue
        by_name[p.get("name")] = tid
        metrics[f"play_with:{tid}"] = 1
        metrics[f"wins_with:{tid}"] = int(won)
    from hockey_bot.game.matches import load_segments  # local import: avoids a cycle

    for segment in await load_segments(session, match.id):
        for e in segment.events or []:
            if (
                e.get("kind") == "goal"
                and e.get("side") == side.value
                and e.get("player") in by_name
            ):
                key = f"goals_by:{by_name[e['player']]}"
                metrics[key] = metrics.get(key, 0) + 1
    return metrics


def match_xp(won: bool, bonus: bool) -> int:
    xp = economy.XP_PER_MATCH + (economy.XP_PER_WIN if won else 0)
    return xp * (economy.DAILY_BONUS_MULTIPLIER if bonus else 1)

def happy_hours_active(now: datetime) -> bool:
    msk = now.astimezone(UTC) + timedelta(hours=3)
    return msk.hour == 17

def event_match_points(won: bool, decided_in: str) -> int:
    if won:
        return economy.EVENT_POINTS_WIN
    return economy.EVENT_POINTS_OT_LOSS if decided_in in ("OT", "SO") else economy.EVENT_POINTS_LOSS


async def _rewardable(
    session: AsyncSession,
    match: Match,
    user_id: int,
    opponent_id: int,
    now: datetime,
    settings: Settings,
) -> tuple[bool, str | None]:
    since = now - timedelta(days=1)

    if settings.daily_rewarded_matches > 0:
        if await rewarded_since(session, user_id, since) >= settings.daily_rewarded_matches:
            return False, "дневной лимит наград за матчи"

    return True, None


async def finalize_match(
    session: AsyncSession, match: Match, state: MatchState, now: datetime, settings: Settings
) -> None:
    if match.status != "active":
        return
    assert state.winner is not None
    match.status = "finished"
    match.phase = "done"
    match.finished_at = now
    match.home_score = state.home.score
    match.away_score = state.away.score
    match.decided_in = state.decided_in
    winner_id = match.home_user_id if state.winner is Side.HOME else match.away_user_id
    match.winner_user_id = winner_id
    if match.mode == "tournament":
        # before any player row is locked: the tournament row always comes first
        from hockey_bot.game import tournaments

        await tournaments.on_match_finished(session, match, now)
    friendly = match.mode == "friendly"
    # Halloween boss fight or a «Trick or Treating» ghost match: no rating, half coins
    boss = match.mode in ("boss", "trick")
    event = await get_active_event(session, now)

    ids = {Side.HOME: match.home_user_id, Side.AWAY: match.away_user_id}
    users = {
        side: await lock_user(session, ids[side]) for side in sorted(Side, key=lambda s: ids[s])
    }
    ratings_before = {side: users[side].rating for side in Side}
    summary: dict[str, dict] = {}
    day_race: list[tuple[User, dict]] = []  # counted last: its day lock is held until commit

    for side in Side:
        user, opponent = users[side], users[side.other]
        team, opp_team = state.team(side), state.team(side.other)
        won = state.winner is side
        rewardable, limit_reason = await _rewardable(
            session, match, user.id, opponent.id, now, settings
        )
        info: dict = {
            "won": won,
            "coins": 0,
            "rating": 0,
            "event_points": 0,
            "tasks": [],
            "final_card": None,
            "free_pack": False,
            "xp": 0,
            "bonus_left": None,
            "limited": limit_reason,
        }
        if user.is_bot:  # bots keep no stats, rating or rewards
            summary[side.value] = info
            continue

        user.matches_played += 1
        from hockey_bot.game import hyper

        await hyper.on_match(session, user.id, user.matches_played)
        user.goals_for += team.score
        user.goals_against += opp_team.score
        if won:
            user.wins += 1
        elif state.decided_in in ("OT", "SO"):
            user.ot_losses += 1
        else:
            user.losses += 1
        user.active_match_id = None

        if not friendly and not boss and rewardable:
            delta = elo_delta(ratings_before[side], ratings_before[side.other], won)
            user.rating = max(0, user.rating + delta)
            info["rating"] = delta

        played_today = await rewarded_since(session, user.id, day_start(now)) if rewardable else 0
        member = await plus.is_plus(session, user.id, now)
        granted = rewardable and await grant_once(
            session, user.id, f"match:{match.id}", {"won": won}
        )
        if granted:
            if won and match.mode == "ranked":
                from hockey_bot.game import hunt

                await hunt.add(
                    session, user.id, economy.HUNT_TOKENS_WIN, f"hunt:win:{match.id}", now
                )
            bonus_matches = (
                economy.PLUS_DAILY_BONUS_MATCHES if member else economy.DAILY_BONUS_MATCHES
            )
            bonus = played_today < bonus_matches
            info["bonus_left"] = max(0, bonus_matches - played_today - 1)
            coins = match_coins(won, state.decided_in or "REG", team.score, friendly or boss)
            if bonus or happy_hours_active(now):
                coins *= economy.DAILY_BONUS_MULTIPLIER

            coins = plus.coins(coins, member)
            lineup = match.home_lineup if side is Side.HOME else match.away_lineup
            card_ids = [
                int(p["card_id"]) for p in lineup or [] if str(p.get("card_id", "")).isdigit()
            ]
            xp = match_xp(won, bonus)
            if member:
                xp = round(xp * economy.PLUS_CARD_XP_MULTIPLIER)
            if card_ids:
                await session.execute(
                    sql_update(UserCard)
                    .where(UserCard.user_id == user.id, UserCard.id.in_(card_ids))
                    .values(xp=UserCard.xp + xp)
                )
                info["xp"] = xp
            if card_ids and not friendly and not boss:
                changes = await trophies.apply_match(
                    session,
                    user.id,
                    card_ids,
                    won,
                    overtime=not won and state.decided_in in ("OT", "SO"),
                )
                info["career"] = career.add_points(user, [c.delta for c in changes])
                info["trophies"] = {
                    "delta": sum(c.delta for c in changes),
                    "total": await trophies.total(session, user.id),
                    "cards": [[c.name, c.delta, c.after] for c in changes],
                }
            if await change_coins(session, user.id, coins, "match", f"match:{match.id}:coins"):
                info["coins"] = coins
            if event is not None and user.side:
                points = event_match_points(won, state.decided_in or "REG")
                if await add_points(
                    session, event.code, user.id, user.side, points, f"match:{match.id}"
                ):
                    info["event_points"] = points
                update = await on_match_finished(
                    session,
                    event,
                    user.id,
                    user.side,
                    won=won,
                    goals=team.score,
                    rival_win=won and bool(opponent.side) and opponent.side != user.side,
                )
                info["tasks"] = [t.title for t in update.completed]
                info["final_card"] = update.final_card
            hw = await halloween.on_match(
                session,
                user,
                match,
                won=won,
                goals=team.score,
                decided_in=state.decided_in or "REG",
                now=now,
            )
            if hw is not None:
                info["halloween"] = hw
            from hockey_bot.game import trick

            tr = await trick.on_match(
                session, user, match, won=won, vs_bot=opponent.is_bot, now=now
            )
            if tr is not None:
                info["trick"] = tr
            from hockey_bot.game import elite

            hearts = await elite.on_match(
                session, user, match, won=won, vs_bot=opponent.is_bot, now=now
            )
            if hearts:
                info["elite"] = hearts
            from hockey_bot.game import neon

            heist = await neon.on_match(
                session,
                user,
                match,
                won=won,
                vs_bot=opponent.is_bot,
                score=team.score,
                against=opp_team.score,
                decided=state.decided_in or "REG",
                now=now,
            )
            if heist is not None:
                info["neon"] = heist.to_dict()
            if match.mode in ("ranked", "tournament"):
                from hockey_bot.game import clans

                clan_points = await clans.on_match(session, user, opponent, won=won, now=now)
                if clan_points:
                    info["clan"] = clan_points

        if user.matches_played >= economy.FREE_PACK_AFTER_MATCHES:
            if await grant_pack(session, user.id, "standard", "free_pack_first3") is not None:
                info["free_pack"] = True
        if granted and won:
            info["trophy"] = await daily_trophy(session, user, now, is_plus=member)
        newcomer = user.wins == 1 or user.created_at >= datetime.fromisoformat(
            economy.FIRST_WIN_SINCE
        )
        if (
            granted
            and won
            and not friendly
            and not boss
            and newcomer
            and await grant_once(session, user.id, "first_win")
        ):
            got = [
                await loot.grant(session, user, kind, value, f"first_win:{i}")
                for i, (kind, value) in enumerate(economy.FIRST_WIN_REWARD)
            ]
            info["first_win"] = [g.text for g in got if g]
        if granted:
            pass_xp = economy.PASS_XP_MATCH + (economy.PASS_XP_WIN if won else 0)
            if info.get("trophy"):
                pass_xp += economy.PASS_XP_TROPHY
            added, texts = await nhlpass.add_xp(session, user, pass_xp, now, member)
            if won and not friendly:  # the first win of a Moscow day: extra pass XP once
                more, more_texts = await nhlpass.first_win_bonus(session, user, now, member)
                added, texts = added + more, texts + more_texts
            info["pass"] = {"xp": added, "rewards": texts}
            opp_score = opp_team.score
            player_metrics = await _player_metrics(
                session, match, side, lineup or [], won, card_ids
            )
            info["quests"] = await quests.track(
                session,
                user,
                now,
                {
                    **player_metrics,
                    "friendly_matches": int(friendly),
                    "friendly_wins": int(friendly and won),
                    "matches": 1,
                    "wins": int(won),
                    "goals": team.score,
                    "shutouts": int(won and opp_score == 0),
                    "big_wins": int(won and team.score - opp_score >= 3),
                    "ot_wins": int(won and state.decided_in in ("OT", "SO")),
                    "rival_wins": int(won and bool(opponent.side) and opponent.side != user.side),
                    "trophies": int(bool(info.get("trophy"))),
                },
            )
            if event is not None and user.side:
                info["event_rewards"] = await claim_milestones(session, user, event)
            if info.get("halloween"):
                info["halloween_rewards"] = await halloween.claim_track(session, user)
            from hockey_bot.game import steampunk

            sp = await steampunk.on_match(session, user, match.id, won, now)
            if sp is not None:
                info["steampunk"] = sp
            if info.get("career"):
                after = user.career_points or 0
                info["career_rewards"] = career.notices(after - info["career"], after)
            if not boss and not user.is_bot:
                info["achievements"] = await achievements.check(session, user)
            info["claim"] = [
                name
                for name, new in (
                    ("pass", any(t.startswith("FACEOFF Pass ·") for t in texts + info["quests"])),
                    ("career", bool(info.get("career_rewards"))),
                    ("ach", bool(info.get("achievements"))),
                )
                if new
            ]
            if not friendly and not boss:
                from hockey_bot.game import creators

                info["support"] = await creators.on_match(session, user, won, now)
            day_race.append((user, info))
            if not friendly and not boss and not opponent.is_bot:  # only games with people
                bonus_text = await referrals.on_ranked_match(session, user, now)
                if bonus_text:
                    info["referral"] = bonus_text
        from hockey_bot.game import antibot  # local import: keeps rewards light

        if (
            not granted
            and limit_reason == "лимит наград за матчи с этим соперником сегодня"
        ):
            coins = match_coins(
                won,
                state.decided_in or "REG",
                team.score,
                friendly or boss,
            )
            coins = round(coins / 2)
            coins = plus.coins(coins, member)

            if await change_coins(
                session,
                user.id,
                coins,
                "match",
                f"match:{match.id}:coins",
            ):
                info["coins"] = coins

        await antibot.after_match(session, user, now)
        summary[side.value] = info

    if day_race:
        from hockey_bot.game import dayrace

        for user, info in day_race:
            info["day_matches"] = await dayrace.on_match(session, user, match, now)
    match.home_rating_delta = summary["home"]["rating"]
    match.away_rating_delta = summary["away"]["rating"]
    match.rewards = summary
    await session.flush()


def utcnow() -> datetime:
    return datetime.now(UTC)
