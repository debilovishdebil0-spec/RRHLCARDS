"""Assemble the bot: dispatcher, routers, middlewares, runner, error handler."""

from __future__ import annotations

import logging

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand, CallbackQuery, ErrorEvent, Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hockey_bot.bot import keyboards
from hockey_bot.bot.handlers import (
    admin,
    album,
    bashkortostan,
    clans,
    collection,
    common,
    creators,
    credits,
    forge,
    halloween,
    legal,
    make,
    neon,
    play,
    predict,
    sbc,
    shop,
    steampunk,
    themes,
    trades,
    trick,
    tutorial,
)
from hockey_bot.bot.middlewares import (
    LaunchGate,
    LoggingMiddleware,
    ThrottleMiddleware,
    UserMiddleware,
)
from hockey_bot.bot.notifier import TelegramNotifier
from hockey_bot.config import Settings
from hockey_bot.game.errlog import record_error
from hockey_bot.game.runner import MatchRunner

log = logging.getLogger(__name__)

COMMANDS = [
    BotCommand(command="menu", description="Главное меню"),
    BotCommand(command="play", description="Найти соперника"),
    BotCommand(command="challenge", description="Вызвать друга"),
    BotCommand(command="lineup", description="Состав"),
    BotCommand(command="cards", description="Коллекция"),
    BotCommand(command="packs", description="Магазин"),
    BotCommand(command="trades", description="Обмены карточками"),
    BotCommand(command="friends", description="Позови друзей"),
    BotCommand(command="creators", description="Креаторы: турниры и розыгрыши"),
    BotCommand(command="themes", description="Оформление"),
    BotCommand(command="credits", description="Кредиты"),
    BotCommand(command="quests", description="Квесты"),
    BotCommand(command="pass", description="FACEOFF Pass"),
    BotCommand(command="plus", description="Подписка FACEOFF+"),
    BotCommand(command="event", description="Событие NHL vs KHL"),
    BotCommand(command="profile", description="Профиль"),
    BotCommand(command="top", description="Таблица лидеров"),
    BotCommand(command="daytop", description="Топ дня по матчам"),
    BotCommand(command="history", description="Последние матчи"),
    BotCommand(command="help", description="Правила"),
    BotCommand(command="prices", description="Цены"),
    BotCommand(command="support", description="Поддержка"),
    BotCommand(command="terms", description="Пользовательское соглашение"),
    BotCommand(command="privacy", description="Политика конфиденциальности"),
]


def create_bot(token: str, session=None) -> Bot:
    from hockey_bot.bot.middlewares import AnswerInBackground

    bot = Bot(token=token, session=session, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    bot.session.middleware(AnswerInBackground())
    return bot


def fallback_router() -> Router:
    router = Router(name="fallback")

    @router.callback_query()
    async def stale_button(query: CallbackQuery) -> None:
        log.warning("UNMATCHED CALLBACK: %s", query.data)
        await query.answer("Кнопка устарела. Откройте /menu", show_alert=False)

    @router.message(F.text)
    async def unknown(message: Message) -> None:
        await message.answer("Не понял команду. Откройте меню:", reply_markup=keyboards.main_menu())

    return router


def build_dispatcher(
    bot: Bot,
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
    bot_username: str,
) -> tuple[Dispatcher, MatchRunner, TelegramNotifier]:
    notifier = TelegramNotifier(bot, session_factory)
    runner = MatchRunner(session_factory, settings, notifier)
    dp = Dispatcher(
        sf=session_factory,
        settings=settings,
        runner=runner,
        notifier=notifier,
        bot_username=bot_username,
    )
    user_mw = UserMiddleware(session_factory, settings.allowed_tg_ids)
    gate = LaunchGate(settings.launch_at, settings.admin_ids, bot_username)
    from hockey_bot.bot.humancheck import CheckGate

    check_gate = CheckGate(settings.admin_ids)
    from hockey_bot.bot.chatframes import ChatFrames
    from hockey_bot.bot.chattop import ChatCounter

    frames = ChatFrames(session_factory, bot_username)  # FACEOFF frames in group chats
    from hockey_bot.bot.chatwelcome import ChatWelcome

    welcome = ChatWelcome(bot_username)  # the greeting of newcomers in our chat
    for observer in (dp.message, dp.callback_query):
        observer.outer_middleware(LoggingMiddleware())
        observer.outer_middleware(frames)
        if observer is dp.message:
            observer.outer_middleware(welcome)
        if observer is dp.message:
            observer.outer_middleware(ChatCounter(session_factory, settings.admin_ids))
        observer.outer_middleware(user_mw)
        observer.outer_middleware(gate)
        observer.outer_middleware(check_gate)
    dp.callback_query.outer_middleware(ThrottleMiddleware(settings.callback_throttle_seconds))

    if settings.test_mode:  # tester commands of the test bot, never in production
        from hockey_bot.bot.handlers import testmode as test_handlers

        dp.include_router(test_handlers.router.build())
    # Manual seller privileges are disabled in public builds.
    dp.include_router(admin.build_router(settings.admin_ids))
    dp.include_router(legal.router.build())
    dp.include_router(halloween.router.build())
    dp.include_router(trick.router.build())
    dp.include_router(steampunk.router.build())
    dp.include_router(bashkortostan.router.build())
    dp.include_router(themes.router.build())
    dp.include_router(credits.router.build())
    dp.include_router(forge.router.build())
    dp.include_router(album.router.build())
    dp.include_router(clans.router.build())
    dp.include_router(neon.router.build())
    dp.include_router(creators.router.build())
    dp.include_router(make.router.build())  # a picture sent for FACEOFF MAKE, before the rest
    dp.include_router(common.router.build())
    dp.include_router(collection.router.build())
    dp.include_router(play.router.build())
    dp.include_router(predict.router.build())
    dp.include_router(tutorial.router.build())
    dp.include_router(sbc.router.build())
    dp.include_router(shop.router.build())
    from hockey_bot.bot.handlers import coinpacks as coinpack_handlers
    from hockey_bot.bot.handlers import hunt as hunt_handlers

    dp.include_router(hunt_handlers.router.build())
    from hockey_bot.bot.handlers import elite as elite_handlers

    dp.include_router(elite_handlers.router.build())


    dp.include_router(coinpack_handlers.router.build())
    dp.include_router(trades.router.build())
    dp.include_router(fallback_router())

    @dp.errors()
    async def on_error(event: ErrorEvent) -> bool:
        log.exception("handler error", exc_info=event.exception)
        await record_error(session_factory, "handler", event.exception)
        update = event.update
        try:
            if update.callback_query:
                await update.callback_query.answer(
                    "Что-то пошло не так. Попробуйте ещё раз.", show_alert=True
                )
            elif update.message:
                await update.message.answer("Что-то пошло не так. Попробуйте ещё раз: /menu")
        except Exception:
            pass
        return True

    return dp, runner, notifier
