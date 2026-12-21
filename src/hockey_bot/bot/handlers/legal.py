"""Documents (terms, privacy, prices) and the support ticket flow."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from html import escape

from aiogram import F
from aiogram.filters import Command, CommandStart, Filter
from aiogram.types import CallbackQuery, Message

from hockey_bot.bot import keyboards, legal, texts
from hockey_bot.bot.callbacks import MenuCb
from hockey_bot.bot.routes import RouteTable
from hockey_bot.db.models import User
from hockey_bot.game import support
from hockey_bot.game.errors import GameError

log = logging.getLogger(__name__)
router = RouteTable("legal")

DOCS = ("terms", "privacy", "prices")
SUPPORT_PROMPT = (
    texts.icon("help", "💬") + "<b>Поддержка RRHL Cards</b>\n\n"
    "Опишите вопрос одним сообщением — его получит администратор, ответ придёт сюда.\n"
    "Вопрос об оплате: укажите дату, сумму и способ оплаты. Не присылайте номер карты, "
    "CVC, пароли и коды из SMS.\n\nОтмена — /cancel"
)


def _now() -> datetime:
    return datetime.now(UTC)


async def _send_doc(message: Message, key: str, settings) -> None:
    await message.answer(
        legal.as_telegram(key),
        reply_markup=keyboards.documents(settings.public_url, current=key),
        disable_web_page_preview=True,
    )


async def _support_start(message: Message, sf, user: User) -> None:
    async with sf() as session, session.begin():
        await support.start(session, user.id, _now())
    await message.answer(SUPPORT_PROMPT, reply_markup=keyboards.support_cancel())


@router.message(CommandStart(deep_link=True, magic=F.args.in_({"support", "paysupport"})))
async def start_support(message: Message, sf, user: User) -> None:
    await _support_start(message, sf, user)


@router.message(CommandStart(deep_link=True, magic=F.args.in_(set(DOCS))))
async def start_doc(message: Message, command, settings) -> None:
    await _send_doc(message, command.args, settings)


@router.message(Command("terms", "privacy", "prices"))
async def cmd_doc(message: Message, settings) -> None:
    key = (message.text or "/terms").split()[0].lstrip("/").split("@")[0]
    await _send_doc(message, key, settings)


@router.message(Command("docs"))
async def cmd_docs(message: Message, settings) -> None:
    await message.answer(texts.DOCS_TEXT, reply_markup=keyboards.documents(settings.public_url))


@router.callback_query(MenuCb.filter(F.action == "docs"))
async def on_docs(query: CallbackQuery, settings) -> None:
    await query.answer()
    await query.message.answer(
        texts.DOCS_TEXT, reply_markup=keyboards.documents(settings.public_url)
    )


@router.callback_query(MenuCb.filter(F.action.in_({f"doc_{k}" for k in DOCS})))
async def on_doc(query: CallbackQuery, callback_data: MenuCb, settings) -> None:
    await query.answer()
    await _send_doc(query.message, callback_data.action[4:], settings)


@router.message(Command("support", "paysupport"))
async def cmd_support(message: Message, sf, user: User) -> None:
    await _support_start(message, sf, user)


@router.callback_query(MenuCb.filter(F.action == "support"))
async def on_support(query: CallbackQuery, sf, user: User) -> None:
    await query.answer()
    await _support_start(query.message, sf, user)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, sf, user: User) -> None:
    async with sf() as session, session.begin():
        cancelled = await support.cancel(session, user.id)
    text = "Обращение отменено." if cancelled else "Нечего отменять."
    await message.answer(text, reply_markup=keyboards.main_menu())


@router.callback_query(MenuCb.filter(F.action == "support_cancel"))
async def on_support_cancel(query: CallbackQuery, sf, user: User) -> None:
    async with sf() as session, session.begin():
        await support.cancel(session, user.id)
    await query.answer("Обращение отменено")


class SupportText(Filter):
    """The first text message after /support (within support.PROMPT_MINUTES)."""

    async def __call__(self, message: Message, sf=None, user: User | None = None) -> bool:
        if user is None or sf is None or not message.text or message.text.startswith("/"):
            return False
        async with sf() as session:
            return await support.waiting(session, user.id, _now())


@router.message(F.text, SupportText())
async def on_support_text(message: Message, sf, user: User, settings) -> None:
    try:
        async with sf() as session, session.begin():
            ticket = await support.submit(session, user.id, message.text or "")
            me = await session.get(User, user.id)
    except GameError as exc:
        await message.answer(exc.message)
        return
    username = f"@{message.from_user.username}" if message.from_user.username else "—"
    note = (
        f"<b>Обращение №{ticket.id}</b>\n"
        f"От: {texts.name(me)} ({username}), tg <code>{me.tg_id}</code>\n\n"
        f"{escape(ticket.text)}\n\nОтветить: <code>/reply {ticket.id} </code>текст"
    )
    for admin_id in settings.admin_ids:
        try:
            await message.bot.send_message(admin_id, note)
        except Exception:
            log.warning("ticket notify failed", extra={"admin": admin_id})
    await message.answer(
        f"Обращение №{ticket.id} отправлено. Ответ придёт в этот чат.",
        reply_markup=keyboards.main_menu(),
    )
