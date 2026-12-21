"""Telegram side of the match runner.

Every shown event (goal, penalty, save...) is its own short message, sent live. The board with
the tactic buttons is sent anew at each of the pauses, so it is always the last message."""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from datetime import UTC, datetime
from html import escape

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hockey_bot.bot import keyboards, texts
from hockey_bot.bot.rendering import rich_caption
from hockey_bot.db.models import Match, User
from hockey_bot.game.matches import SHOWN_EVENTS, decisions_for, visible_events
from hockey_bot.sim.types import Side

log = logging.getLogger(__name__)


class TelegramNotifier:
    def __init__(self, bot: Bot, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.bot = bot
        self.session_factory = session_factory
        self._locks: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
        self._sent: dict[tuple[int, str], int] = {}  # (match, side) -> shown events sent
        self._board_stage: dict[tuple[int, str], int] = {}  # board re-sent at each pause
        # the live feed of a segment: one message edited in place, (match, side) -> (id, lines)
        self._live: dict[tuple[int, str], tuple[int, int, list[str]]] = {}

    async def match_started(self, match_id: int) -> None:
        await self.show_rivals(match_id)
        await self.match_updated(match_id)

    async def _staff_card(self, chat: int, p: dict, text: str | None = None) -> None:
        from aiogram.types import InlineKeyboardMarkup

        from hockey_bot.bot import creator_texts as ct
        from hockey_bot.bot.callbacks import CardsCb, MenuCb
        from hockey_bot.bot.keyboards import _btn

        rows = [[_btn("Открыть коллекцию", CardsCb(page=0), "cards", "primary")]]

        if text is None:
            text = ct.staff_card_text(p)
            rows.append([_btn("Оформление", MenuCb(action="themes"), "predict")])

        markup = InlineKeyboardMarkup(inline_keyboard=rows)
        cap, mode = rich_caption(text)

        try:
            await self._call(
                lambda: self.bot.send_message(
                    chat,
                    cap,
                    parse_mode=mode,
                    reply_markup=markup,
                )
            )
        except TelegramForbiddenError:
            return
        except TelegramBadRequest:
            log.warning("staff card text failed", exc_info=True)

    async def show_rivals(self, match_id: int) -> None:
        """Before the first board: every person sees the line of his opponent as a picture.
        A failed picture never holds the match: the board goes out anyway."""
        from hockey_bot.bot.presentation import send_screen
        from hockey_bot.game.matches import rival_line

        try:
            async with self.session_factory() as session:
                match = await session.get(Match, match_id)
                if match is None or match.stage != 1:  # a match is created at stage 1
                    return
                sends = []
                for side in Side:
                    me = await session.get(
                        User, match.home_user_id if side is Side.HOME else match.away_user_id
                    )
                    if me is None or me.is_bot:
                        continue
                    opponent, line, strength = await rival_line(session, match, side)
                    chat_id = match.home_chat_id if side is Side.HOME else match.away_chat_id
                    sends.append((chat_id, texts.rival_text(opponent, strength), line))
            await asyncio.gather(
                *(
                    send_screen(self.bot, chat, text, None, visual="rival", cards=line)
                    for chat, text, line in sends
                )
            )
        except Exception:
            log.warning("rival line not shown", exc_info=True)

    async def broadcast(self, message: str) -> None:
        async with self.session_factory() as session:
            tg_ids = (
                await session.scalars(
                    select(User.tg_id).where(
                        User.is_bot.is_(False),
                        User.is_banned.is_(False),
                    )
                )
            ).all()

        sent = 0
        failed = 0

        for tg_id in tg_ids:
            try:
                await self._call(
                    lambda tg_id=tg_id: self.bot.send_message(tg_id, message)
                )
                sent += 1
            except TelegramForbiddenError:
                failed += 1
            except Exception:
                failed += 1
                log.warning(
                    "happy hours broadcast failed for user %s", tg_id
                )

            await asyncio.sleep(0.04)

        log.info(
            "happy hours broadcast finished",
            extra={"sent": sent, "failed": failed},
        )
        
    async def queue_timeout(self, chat_id: int) -> None:
        await self._safe_send(
            chat_id,
            "Соперник не найден. Попробуйте ещё раз или вызовите друга по ссылке.",
            keyboards.after_match(),
        )

    async def match_updated(self, match_id: int) -> None:
        # The lock + fresh read guarantees the last edit always shows the latest state.
        async with self._locks[match_id]:
            async with self.session_factory() as session:
                match = await session.get(Match, match_id)
                if match is None:
                    return
                users = {
                    Side.HOME: await session.get(User, match.home_user_id),
                    Side.AWAY: await session.get(User, match.away_user_id),
                }
                decisions = (
                    await decisions_for(session, match.id, match.segment_index)
                    if match.phase == "decide"
                    else {}
                )
                tournament_id = None
                if match.mode == "tournament":
                    from hockey_bot.game.tournaments import game_of_match

                    game = await game_of_match(session, match.id)
                    tournament_id = game.tournament_id if game else None
            events = visible_events(match)
            now = datetime.now(UTC)
            shown = [e for e in events if e.kind in SHOWN_EVENTS]
            names = {s: texts.name(users[s]) for s in Side}
            for side in Side:
                if users[side] is not None and users[side].is_bot:
                    continue
                chat_id = match.home_chat_id if side is Side.HOME else match.away_chat_id
                key = (match.id, side.value)
                # after a restart old events are not repeated
                start = self._sent.get(key, 0 if match.stage == 0 else len(shown))
                await self._feed(match, side, chat_id, shown[start:], names)
                self._sent[key] = len(shown)
                if (
                    match.status == "active"
                    and match.phase == "playback"
                    and match.playback.get("revealed", 0) > 0
                ):
                    continue  # during playback only the event messages
                # the board goes under the events at every pause and at the final whistle
                marker = match.stage if match.status == "active" else -1
                moved = self._board_stage.get(key)
                first_final = marker == -1 and moved != marker
                if (
                    match.phase == "decide" and match.stage > 0 or marker == -1
                ) and moved != marker:
                    await self._move_board_down(match, side)
                self._board_stage[key] = marker
                text = texts.match_board(
                    match,
                    side,
                    users,
                    events,
                    decisions[side].tactic if side in decisions else None,
                    side.other in decisions,
                    now,
                )
                claims = ((match.rewards or {}).get(side.value) or {}).get("claim") or []
                if match.status != "active":
                    markup = keyboards.after_match(claims, tournament_id)
                elif match.phase == "decide" and side not in decisions:
                    from hockey_bot.game.matches import ability_of

                    markup = keyboards.tactics(
                        match.id, match.stage, side.value, ability_of(match, side)
                    )
                else:
                    markup = None
                from hockey_bot.bot.rendering import CURRENT_THEME

                CURRENT_THEME.set(getattr(users[side], "theme", None))
                await self._render(match, side, text, markup)
                if first_final and claims and match.status == "finished":
                    await self._safe_send(
                        chat_id, texts.claims_notice(claims), keyboards.claims_notice(claims)
                    )
            if match.status != "active":
                self._locks.pop(match_id, None)
                for side in Side:
                    self._sent.pop((match.id, side.value), None)
                    self._board_stage.pop((match.id, side.value), None)
                    self._live.pop((match.id, side.value), None)

    async def _feed(self, match: Match, side: Side, chat_id: int, new: list, names) -> None:
        """The match broadcast without a flood of messages: every line of a segment goes into one
        silent «Эфир» message edited in place; only a goal is a message of its own (it rings),
        and the feed goes on in a new message under it, so the chat keeps the order."""
        key = (match.id, side.value)
        segment = int((match.playback or {}).get("segment_index", match.segment_index or 0))
        stage, message_id, lines = self._live.get(key, (segment, 0, []))
        if stage != segment:  # a new segment: a new feed message
            message_id, lines = 0, []
        dirty = False
        for e in new:
            line = texts.live_event(e, side, names)
            if not line:
                continue
            if e.kind in ("goal", "shootout_goal"):
                if dirty:
                    message_id = await self._feed_flush(chat_id, message_id, segment, lines)
                await self._safe_send(chat_id, line, None)
                message_id, lines, dirty = 0, [], False
                continue
            lines.append(line)
            dirty = True
        if dirty:
            message_id = await self._feed_flush(chat_id, message_id, segment, lines)
        self._live[key] = (segment, message_id, lines)

    async def _feed_flush(
        self, chat_id: int, message_id: int, segment: int, lines: list[str]
    ) -> int:
        text = texts.live_feed(segment, lines)
        if message_id:
            try:
                await self._call(
                    lambda: self.bot.edit_message_text(
                        text=text, chat_id=chat_id, message_id=message_id
                    )
                )
                return message_id
            except TelegramForbiddenError:
                return message_id
            except TelegramBadRequest as exc:
                if "not modified" in str(exc):
                    return message_id
                log.info("live feed edit failed, a new message", exc_info=True)
        sent = await self._safe_send(chat_id, text, None, silent=True)
        return sent.message_id if sent is not None else 0

    async def _move_board_down(self, match: Match, side: Side) -> None:
        """Delete the old board so the new one (with buttons) comes after the events."""
        chat_id = match.home_chat_id if side is Side.HOME else match.away_chat_id
        message_id = match.home_message_id if side is Side.HOME else match.away_message_id
        if message_id is None:
            return
        try:
            await self.bot.delete_message(chat_id, message_id)
        except Exception:
            pass
        column = "home_message_id" if side is Side.HOME else "away_message_id"
        setattr(match, column, None)
        async with self.session_factory() as session, session.begin():
            await session.execute(update(Match).where(Match.id == match.id).values({column: None}))

    async def _render(self, match: Match, side: Side, text: str, markup) -> None:
        """Show the match board as text, without uploading a picture."""
        chat_id = match.home_chat_id if side is Side.HOME else match.away_chat_id
        message_id = match.home_message_id if side is Side.HOME else match.away_message_id

        cap, mode = rich_caption(text)

        if message_id is not None:
            try:
                await self._call(
                    lambda: self.bot.edit_message_text(
                        text=cap,
                        chat_id=chat_id,
                        message_id=message_id,
                        parse_mode=mode,
                        reply_markup=markup,
                    )
                )
                return

            except TelegramForbiddenError:
                return

            except TelegramBadRequest as exc:
                if "not modified" in str(exc):
                    return

                # Старое сообщение могло быть фотографией.
                try:
                    await self.bot.delete_message(chat_id, message_id)
                except Exception:
                    pass

        try:
            sent = await self._call(
                lambda: self.bot.send_message(
                    chat_id,
                    cap,
                    parse_mode=mode,
                    reply_markup=markup,
                )
            )
        except TelegramForbiddenError:
            return
        except TelegramBadRequest:
            log.warning("match text board rejected", exc_info=True)
            return

        if sent is not None:
            column = (
                "home_message_id"
                if side is Side.HOME
                else "away_message_id"
            )

            async with self.session_factory() as session, session.begin():
                await session.execute(
                    update(Match)
                    .where(Match.id == match.id)
                    .values({column: sent.message_id})
                )

    async def _safe_send(self, chat_id: int, text: str, markup, silent: bool = False):
        try:
            return await self._call(
                lambda: self.bot.send_message(
                    chat_id, text, reply_markup=markup, disable_notification=silent
                )
            )
        except TelegramForbiddenError:
            log.info("user blocked the bot")
        except TelegramBadRequest:
            log.warning("send failed", exc_info=True)
        return None

    @staticmethod
    async def _call(factory):
        """Run a Bot API call; on flood control wait once and retry."""
        try:
            return await factory()
        except TelegramRetryAfter as exc:
            await asyncio.sleep(exc.retry_after)
            return await factory()

    # --- creators: personal notices from the outbox (game/notices.py) --------------------------

    async def send_notices(self) -> None:
        """Send unsent notices (tournaments, giveaways, creator decisions). A notice is marked sent
        in the same transaction that took it, after its message went out (or the chat is closed)."""
        from hockey_bot.db.models import Creator, Giveaway, Tournament
        from hockey_bot.game import notices

        async with self.session_factory() as session, session.begin():
            batch = await notices.take_unsent(session)
            for notice in batch:
                user = await session.get(User, notice.user_id)
                p = notice.payload or {}
                t = (
                    await session.get(Tournament, p["tournament_id"])
                    if "tournament_id" in p
                    else None
                )
                g = await session.get(Giveaway, p["giveaway_id"]) if "giveaway_id" in p else None
                creator_id = (
                    p.get("creator_id")
                    or (t.creator_id if t else None)
                    or (g.creator_id if g else None)
                )
                creator = await session.get(Creator, creator_id) if creator_id else None
                names = {}
                if "rival_id" in p:
                    rival = await session.get(User, p["rival_id"])
                    names[p["rival_id"]] = rival.display_name if rival else "Игрок"
                if user is not None and not user.is_bot:
                    try:
                        await self._send_notice(user, notice.kind, p, t, g, creator, names, session)
                    except Exception:
                        log.exception("notice failed", extra={"notice_id": notice.id})
                notices.mark_sent(notice, datetime.now(UTC))

    async def _send_notice(self, user, kind, p, t, g, creator, names, session) -> None:
        from hockey_bot.bot import creator_keyboards as ckb
        from hockey_bot.bot import creator_texts as ct
        from hockey_bot.bot.presentation import send_screen
        from hockey_bot.game import giveaways

        chat = user.tg_id
        if kind == "make_part":
            from hockey_bot.bot.handlers.make import part_notice

            await send_screen(
                self.bot, chat, part_notice(p["title"], p["coins"]), None, visual="list"
            )
            return
        if kind == "staff_card":  # the card itself with the welcome under it
            await self._staff_card(chat, p)
            return
        if kind == "gs_pack":  # the card of the pack with the caption under it
            from hockey_bot.bot.creator_texts import gs_pack_text

            await self._staff_card(chat, p, gs_pack_text(p))
            return
        if kind == "elite_goal":
            from hockey_bot.bot.handlers.elite import goal_notice

            await send_screen(self.bot, chat, goal_notice(p["goals"]), None, visual="list")
            return
        if kind == "elite_top":
            from hockey_bot.bot.handlers.elite import top_notice

            await send_screen(
                self.bot,
                chat,
                top_notice(p["place"], p["hearts"], p["prize"]),
                None,
                visual="list",
            )
            return
        if kind in ("neon_goal", "neon_top"):
            from hockey_bot.bot.handlers import neon as neon_screens

            text = (
                neon_screens.goal_notice(p["goals"])
                if kind == "neon_goal"
                else neon_screens.top_notice(p["place"], p["cash"], p["prize"])
            )
            await send_screen(self.bot, chat, text, None, visual="list")
            return
        if kind in ("clan_result", "clan_kicked", "clan_owner"):
            from hockey_bot.bot.handlers import clans as clan_screens

            make = {
                "clan_result": clan_screens.result_notice,
                "clan_kicked": clan_screens.kicked_notice,
                "clan_owner": clan_screens.owner_notice,
            }[kind]
            await send_screen(self.bot, chat, make(p), None, visual="list")
            return
        if kind == "hunt_top":
            from hockey_bot.bot.handlers.hunt import top_notice

            await send_screen(
                self.bot, chat, top_notice(p["place"], p["tokens"]), None, visual="list"
            )
            return
        if kind == "t_report":  # the creator gets the result post, ready to forward
            top = []
            for row in p.get("top") or []:
                member = await session.get(User, row["user_id"])
                top.append((row["place"], member.display_name if member else "Игрок"))
            await send_screen(
                self.bot,
                chat,
                texts.icon("trophy", "🏆")
                + f"<b>{escape(t.title)} завершён</b>\n\nПост с итогами для канала — ниже, "
                "его можно переслать как есть.",
                ckb.to_tournament(t.id),
                visual="cr_notice",
            )
            await send_screen(
                self.bot,
                chat,
                ct.tournament_result_post(t, creator, sorted(top)),
                None,
                visual="post_t_result",
            )
            return
        if kind == "gw_report":
            winners = [u.display_name for u, _ in await giveaways.winners(session, g.id)]
            await send_screen(
                self.bot,
                chat,
                texts.icon("gift", "🎁")
                + f"<b>Итоги розыгрыша подведены</b>\n\nПобедителей: {len(winners)}, призы уже у них. "
                "Пост для канала — ниже.",
                None,
                visual="cr_notice",
            )
            await send_screen(
                self.bot,
                chat,
                ct.giveaway_result_post(g, creator, winners),
                None,
                visual="post_g_result",
            )
            return
        text = ct.notice(kind, p, t, g, creator, names)
        if not text:
            return
        markup = None
        if kind == "creator_approved":
            markup = ckb.to_panel()
        elif kind in ("t_checkin", "t_remind"):
            markup = ckb.checkin(t.id)
        elif kind in ("t_started", "t_out", "t_result"):
            markup = ckb.to_tournament(t.id)
        elif kind in ("t_missed", "t_cancelled", "t_match"):
            markup = ckb.to_tournament(t.id, bracket_first=False) if kind != "t_match" else None
        elif kind in ("gw_won", "support_top", "support_fan", "starter_given"):
            markup = ckb.won_prize()
        elif kind == "pass_given":
            markup = ckb.to_pass()
        await send_screen(self.bot, chat, text, markup, visual="cr_notice")
