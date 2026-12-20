"""Middlewares: player loading, anti-spam for buttons, structured request logging."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.methods import AnswerCallbackQuery
from aiogram.types import CallbackQuery, Message, TelegramObject
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hockey_bot.game.users import get_or_create_user

log = logging.getLogger("hockey_bot.requests")


class UserMiddleware(BaseMiddleware):
    """Loads or creates the player for every message and button press (private chats only)."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        allowed_tg_ids: frozenset[int] | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.allowed_tg_ids = allowed_tg_ids

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        from_user = getattr(event, "from_user", None)
        chat = getattr(event, "chat", None) or getattr(
            getattr(event, "message", None), "chat", None
        )
        if from_user is None or from_user.is_bot:
            return None
        if chat is not None and chat.type != "private":
            return None  # the game works only in private chats
        if self.allowed_tg_ids is not None and from_user.id not in self.allowed_tg_ids:
            text = (
                "Сейчас идёт закрытое тестирование. Доступ пока ограничен.\n"
                f"Ваш Telegram ID: {from_user.id} — передайте его администратору."
            )
            if isinstance(event, CallbackQuery):
                await event.answer(text, show_alert=True)
            elif isinstance(event, Message):
                await event.answer(text)
            return None
        async with self.session_factory() as session, session.begin():
            user, created = await get_or_create_user(
                session,
                from_user.id,
                from_user.first_name,
                from_user.username,
            )
        if user.is_banned:
            if isinstance(event, CallbackQuery):
                await event.answer("Доступ ограничен.", show_alert=True)
            return None
        if user.side is None and isinstance(event, CallbackQuery):
            await event.answer("Отправьте /start", show_alert=True)
            return None
        if (
            user.side is None
            and isinstance(event, Message)
            and not (event.text or "").startswith("/start")
        ):
            await event.answer("Для начала отправьте /start")
            return None
        data["user"] = user
        from hockey_bot.bot.rendering import CURRENT_THEME

        CURRENT_THEME.set(user.theme)
        data["user_created"] = created
        return await handler(event, data)


class ThrottleMiddleware(BaseMiddleware):
    """Ignores button presses that come faster than `interval` seconds from the same user, and
    presses while his previous press is still being handled: a Telegram picture upload sometimes
    takes seconds, the player presses again and every extra press queued one more upload."""

    def __init__(self, interval: float = 0.4) -> None:
        self.interval = interval
        self._last: dict[int, float] = {}
        self._busy: set[int] = set()

    async def __call__(self, handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        if not (isinstance(event, CallbackQuery) and event.from_user):
            return await handler(event, data)
        uid = event.from_user.id
        if uid in self._busy:
            await event.answer("Загружаю экран…")
            return None
        now = time.monotonic()
        if now - self._last.get(uid, 0.0) < self.interval:
            await event.answer("Подождите секунду.")
            return None
        self._last[uid] = now
        if len(self._last) > 50_000:
            self._last.clear()
        self._busy.add(uid)
        try:
            return await handler(event, data)
        finally:
            self._busy.discard(uid)


class LoggingMiddleware(BaseMiddleware):
    """One structured line per handled update: type, internal user id, duration. No texts."""

    async def __call__(self, handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        started = time.monotonic()
        try:
            return await handler(event, data)
        finally:
            user = data.get("user")
            kind = (
                "callback"
                if isinstance(event, CallbackQuery)
                else ("message" if isinstance(event, Message) else type(event).__name__)
            )
            handler_obj = data.get("handler")
            log.info(
                "update handled",
                extra={
                    "update_type": kind,
                    "user_id": getattr(user, "id", None),
                    "handler": getattr(getattr(handler_obj, "callback", None), "__name__", None),
                    "duration_ms": round((time.monotonic() - started) * 1000, 1),
                },
            )


def launch_left(launch_at, now) -> str:
    seconds = max(0, int((launch_at - now).total_seconds()))
    hours, rest = divmod(seconds, 3600)
    return f"{hours} ч {rest // 60:02d} мин"


def launch_text(launch_at, now, link: str | None) -> str:
    from hockey_bot.bot import texts

    lines = [
        texts.icon("play", "🏒") + "<b>FACEOFF — скоро старт</b>",
        "",
        f"До старта: <b>{launch_left(launch_at, now)}</b>",
        "Старт: 5 октября в 00:00 по Москве.",
        "",
        "В момент старта бот пришлёт сообщение — можно будет выбрать сторону, получить "
        "стартовое звено и сыграть первый матч.",
    ]
    if link:
        lines += [
            "",
            "Позовите друзей уже сейчас — за друзей, которые сыграют 5 матчей, будут "
            f"награды вплоть до Мэтью Маджио и FACEOFF+:\n{link}",
        ]
    return "\n".join(lines)


class LaunchGate(BaseMiddleware):
    """Before the public launch everyone except admins sees a countdown screen."""

    def __init__(self, launch_at, admin_ids: frozenset[int], bot_username: str) -> None:
        self.launch_at = launch_at
        self.admin_ids = admin_ids
        self.bot_username = bot_username

    async def __call__(self, handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        from datetime import UTC, datetime

        now = datetime.now(UTC)
        user = data.get("user")
        if self.launch_at is None or now >= self.launch_at or user is None:
            return await handler(event, data)
        if user.tg_id in self.admin_ids:
            return await handler(event, data)
        from hockey_bot.bot import keyboards
        from hockey_bot.bot.presentation import show
        from hockey_bot.game import referrals

        sf = data.get("sf")
        if isinstance(event, Message) and event.text and event.text.startswith("/start r_") and sf:
            inviter = referrals.parse(event.text.split(maxsplit=1)[1].strip())
            if inviter is not None:
                async with sf() as session, session.begin():
                    fresh = await session.get(type(user), user.id)
                    if fresh is not None:
                        await referrals.attach(session, fresh, inviter, now)
        link = f"https://t.me/{self.bot_username}?start={referrals.payload(user.id)}"
        text = launch_text(self.launch_at, now, link)
        if isinstance(event, CallbackQuery):
            await event.answer(f"Старт через {launch_left(self.launch_at, now)}")
        await show(event, text, keyboards.launch(), visual="launch")
        return None


class AnswerInBackground(BaseRequestMiddleware):
    """Bot API middleware: a callback answer (the end of the button's loading spinner, a toast)
    goes out without the handler waiting for it. It took about 200 ms of every press before the
    screen could even start; nothing reads its result."""

    def __init__(self) -> None:
        self._tasks: set[asyncio.Task] = set()

    async def __call__(self, make_request, bot, method):
        if not isinstance(method, AnswerCallbackQuery):
            return await make_request(bot, method)
        task = asyncio.create_task(self._answer(make_request, bot, method))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return True

    @staticmethod
    async def _answer(make_request, bot, method) -> None:
        try:
            await make_request(bot, method)
        except Exception:
            log.info("callback answer failed", exc_info=True)
