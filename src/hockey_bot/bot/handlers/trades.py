"""Trade rooms: invite by Telegram ID -> accept -> both add cards and chat -> both confirm
(the swap happens) or someone closes the room."""

from __future__ import annotations

import logging
import zlib
from datetime import UTC, datetime
from html import escape

from aiogram import F
from aiogram.filters import Command, CommandObject, Filter
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select

from hockey_bot.bot import keyboards, texts
from hockey_bot.bot.callbacks import MenuCb, TradeCb
from hockey_bot.bot.presentation import edit_screen, show
from hockey_bot.bot.routes import RouteTable
from hockey_bot.db.models import User
from hockey_bot.game import economy, trades
from hockey_bot.game.errors import GameError

router = RouteTable("trades")
log = logging.getLogger(__name__)
ICON = ("cards", "🃏")


def _rules() -> str:
    return (
        f"До {economy.TRADE_MAX_CARDS} карточек с каждой стороны — можно несколько за одну. "
        "К картам можно добавить монеты или отдать монеты за карту — без комиссии "
        "(монеты на монеты не меняются). "
        "Сумму монет можно указать самостоятельно. "
        "Для передачи монет нужно сыграть минимум 50 матчей и провести в игре не менее 7 дней. "
        "Любые карточки можно обменивать сразу после получения, в том числе карточки из состава. "
        "При успешном обмене карточка автоматически убирается из состава. "
        "Уровень и опыт переходят вместе с карточкой, очки карты обнуляются."
    )


# the room message each player has open: (trade, user) -> (chat, message); a change by one
# side redraws the other side's screen, so nobody confirms a trade they no longer see
ROOMS: dict[tuple[int, int], tuple[int, int]] = {}
ROOM_PAGES: dict[tuple[int, int], int] = {}
_COIN_PROMPTS: dict[int, int] = {}
_PINGED: set[tuple[int, int]] = set()


def version(r) -> int:
    """Checksum of every card in the trade: «confirm» works only for the trade on the screen."""
    mine = ",".join(str(c.id) for c in sorted(r.mine, key=lambda c: c.id))
    theirs = ",".join(str(c.id) for c in sorted(r.theirs, key=lambda c: c.id))
    ids = sorted([f"{mine}+{r.my_coins}", f"{theirs}+{r.their_coins}"])
    return zlib.crc32("|".join(ids).encode()) or 1


def _list(cards: list, coins: int = 0) -> str:
    lines = [f"• {texts.card_line(c)}" for c in cards]
    if coins:
        lines.append(texts.icon("coin", "🪙") + f"<b>{coins} монет</b>")
    return "\n".join(lines) or "• пока ничего"


def _ready(flag: bool) -> str:
    return "✅ подтвердил" if flag else "не подтвердил"


async def _notify(bot, user: User, text: str, markup=None) -> None:
    try:
        await bot.send_message(user.tg_id, texts.icon(*ICON) + text, reply_markup=markup)
    except Exception:
        log.warning("trade notify failed", exc_info=True)


def _open_kb(trade_id: int):
    return keyboards.InlineKeyboardMarkup(
        inline_keyboard=[
            [keyboards._btn("Открыть обмен", TradeCb(action="open", trade_id=trade_id))]
        ]
    )


# --- tab --------------------------------------------------------------------------------------


def _tab_text(rows) -> str:
    labels = {
        "answer": "вас приглашают — ответьте",
        "confirm": "партнёр подтвердил — ваш ход",
        "room": "идёт обмен",
        "waiting": "ждём ответа на приглашение",
    }
    lines = [texts.icon(*ICON) + "<b>Обмены</b>", ""]
    if not rows:
        lines.append("Активных обменов нет.")
    for r in rows:
        lines.append(f"• {escape(r.partner)}: ваши {r.mine} ↔ его {r.theirs} — {labels[r.state]}")
    lines += [
        "",
        "<b>Как обменяться</b>",
        "1. Нажмите «Ссылка для обмена» и отправьте её другу. Он открывает ссылку — "
        "обмен сразу открыт у вас обоих.",
        "   (Или «Новый обмен» → Telegram ID друга из его профиля.)",
        "2. Каждый отмечает кнопками свои карточки, которые отдаёт.",
        "3. Договоритесь в чате обмена (кнопка «Чат»).",
        "4. Оба нажимают «Подтвердить» — карточки меняются сразу.",
        "",
        _rules(),
    ]
    return "\n".join(lines)


async def _tab(target, sf, user: User) -> None:
    async with sf() as session:
        rows = await trades.my_trades(session, user.id, datetime.now(UTC))
    await show(target, _tab_text(rows), keyboards.trades_list(rows), visual="trades")


@router.message(Command("trades"))
async def cmd_trades(message: Message, sf, user: User) -> None:
    await _tab(message, sf, user)


@router.callback_query(MenuCb.filter(F.action == "trades"))
async def on_trades(query: CallbackQuery, sf, user: User) -> None:
    await query.answer()
    await _tab(query, sf, user)


@router.callback_query(TradeCb.filter(F.action == "new"))
async def on_new(query: CallbackQuery, sf, user: User) -> None:
    async with sf() as session, session.begin():
        await trades.prompt(session, user.id, datetime.now(UTC))
    await query.answer()
    await show(
        query,
        texts.icon(*ICON)
        + "<b>Новый обмен</b>\n\nПришлите сообщением <b>Telegram ID</b> игрока, с которым "
        "хотите поменяться — он есть у него в профиле. Например: <code>12345</code>\n\n"
        "Проще: вернитесь в «Обмены» и нажмите «Ссылка для обмена» — другу не нужно искать ID.",
        keyboards.trade_back(),
        visual=None,
    )


# --- room -------------------------------------------------------------------------------------


async def _room_content(target, sf, user: User, trade_id: int):
    """Build the current trade room screen."""

    async with sf() as session:
        r = await trades.room(session, trade_id, user.id)
        mine_all = await trades.tradable_cards(session, r.me)

    name = texts.name(r.other)
    t = r.trade

    if t.status == "invited" and r.i_invited:
        text = (
            texts.icon(*ICON)
            + f"<b>Обмен с {name}</b>\n\nПриглашение отправлено — ждём, когда {name} примет "
            "его. После этого вы оба сможете добавлять карточки."
        )

        if target is not None:
            await show(target, text, keyboards.trade_waiting(t.id), visual=None)

        return None

    if t.status == "invited":
        text = (
            texts.icon(*ICON)
            + f"<b>{name} приглашает вас обменяться карточками</b>\n\n"
            "Примите приглашение — откроется обмен: вы оба добавите карточки, сможете "
            "обсудить всё в чате и подтвердить.\n\n"
            + _rules()
        )

        if target is not None:
            await show(target, text, keyboards.trade_invite(t.id), visual=None)

        return None

    if t.status not in trades.ACTIVE:
        if target is not None:
            await _tab(target, sf, user)

        return None

    async with sf() as session:
        chatting = (await session.get(User, user.id)).chat_trade_id == t.id

    lines = [
        texts.icon(*ICON) + f"<b>Обмен с {name}</b>",
        "",
        f"<b>Вы отдаёте</b> ({len(r.mine)}/{economy.TRADE_MAX_CARDS}) · {_ready(r.my_ready)}",
        _list(r.mine, r.my_coins),
        "",
        f"<b>{name} отдаёт</b> ({len(r.theirs)}/{economy.TRADE_MAX_CARDS}) · "
        f"{_ready(r.their_ready)}",
        _list(r.theirs, r.their_coins),
    ]

    if r.chat:
        lines += ["", "<b>Чат</b>"] + [
            f"{escape(author)}: {escape(line)}"
            for author, line in r.chat
        ]

    lines += [
        "",
        "Отмечайте свои карточки кнопками ниже. "
        "Чтобы увидеть остальные карточки, переключайте страницы.",
        "Обмен пройдёт, когда подтвердят оба; любое изменение предложения снимает подтверждения.",
    ]

    if chatting:
        lines.append(
            "Вы в чате обмена: просто пишите сообщения, они уйдут партнёру."
        )

    chosen = {c.id for c in r.mine}

    cards = list({c.id: c for c in mine_all + r.mine}.values())

    cards.sort(
        key=lambda c: (-c.ovr, c.last_name, c.id)
    )

    page_key = (trade_id, user.id)

    total_pages = max(1, (len(cards) + 9) // 10)

    page = ROOM_PAGES.get(page_key, 0)
    page = max(0, min(page, total_pages - 1))

    ROOM_PAGES[page_key] = page

    return (
        "\n".join(lines),
        keyboards.trade_room(
            t.id,
            cards,
            chosen,
            r.my_ready,
            chatting,
            version(r),
            r.my_coins,
            page,
        ),
        (r.mine + r.theirs)[:10],
    )


async def _room_screen(target, sf, user: User, trade_id: int) -> None:
    content = await _room_content(target, sf, user, trade_id)
    if content is None:
        return
    text, markup, cards = content
    sent = await show(target, text, markup, visual="trade", cards=cards)
    if isinstance(sent, Message):
        ROOMS[(trade_id, user.id)] = (sent.chat.id, sent.message_id)
        _PINGED.discard((trade_id, user.id))


async def refresh_partner(bot, sf, other: User, trade_id: int, note: str) -> None:
    """Redraw the partner's open room; without one, ping them once with a button."""
    where = ROOMS.get((trade_id, other.id))
    if where is not None:
        content = await _room_content(None, sf, other, trade_id)
        if content is not None:
            text, markup, cards = content
            if await edit_screen(
                bot, where[0], where[1], text, markup, visual="trade", cards=cards
            ):
                return
        ROOMS.pop((trade_id, other.id), None)
    if (trade_id, other.id) not in _PINGED:
        _PINGED.add((trade_id, other.id))
        await _notify(bot, other, note, _open_kb(trade_id))


async def _invite(message: Message, sf, user: User, raw: str) -> None:
    raw = raw.strip()
    if not raw.isdigit():
        await message.answer("Пришлите Telegram ID числом, например: /trade 12345")
        return
    try:
        async with sf() as session, session.begin():
            trade, target, created = await trades.invite(
                session, user.id, int(raw), datetime.now(UTC)
            )
            me = await session.get(User, user.id)
    except GameError as exc:
        await message.answer(exc.message, reply_markup=keyboards.trade_back())
        return
    await _room_screen(message, sf, user, trade.id)
    if created:
        await _notify(
            message.bot,
            target,
            f"<b>{texts.name(me)} приглашает вас обменяться карточками</b>",
            keyboards.trade_invite(trade.id),
        )


@router.message(Command("trade"))
async def cmd_trade(message: Message, command: CommandObject, sf, user: User) -> None:
    await _invite(message, sf, user, command.args or "")


class TradeText(Filter):
    """Text in trade chat, coin input, or Telegram ID after «Новый обмен»."""

    async def __call__(
        self,
        message: Message,
        sf=None,
        user: User | None = None,
    ):
        if user is None or sf is None or not message.text or message.text.startswith("/"):
            return False

        coin_trade_id = _COIN_PROMPTS.get(user.id)

        if coin_trade_id is not None:
            return {
                "chat_trade_id": None,
                "trade_coin_id": coin_trade_id,
            }

        now = datetime.now(UTC)

        async with sf() as session:
            trade = await trades.chat_trade(session, user.id, now)

            if trade is not None:
                return {
                    "chat_trade_id": trade.id,
                    "trade_coin_id": None,
                }

            if (
                message.text.strip().isdigit()
                and await trades.waits_for_id(session, user.id, now)
            ):
                return {
                    "chat_trade_id": None,
                    "trade_coin_id": None,
                }

        return False


@router.message(F.text, TradeText())
async def on_trade_text(
    message: Message,
    sf,
    user: User,
    chat_trade_id: int | None,
    trade_coin_id: int | None = None,
) -> None:

    if trade_coin_id is not None:
        entered = (message.text or "").strip()

        if entered.casefold() in {"отмена", "cancel"}:
            _COIN_PROMPTS.pop(user.id, None)
            await message.answer("Ввод суммы отменён.")
            return

        raw = entered.replace(" ", "").replace("\u00a0", "")

        if not raw.isdigit() or len(raw) > 10:
            await message.answer(
                "Введите целое положительное число монет. "
                "Для отмены напишите «отмена»."
            )
            return

        amount = int(raw)

        if amount <= 0:
            await message.answer(
                "Сумма должна быть больше нуля. "
                "Чтобы убрать монеты из обмена, используйте кнопку «Убрать монеты»."
            )
            return

        now = datetime.now(UTC)

        try:
            async with sf() as session:
                before = await trades.room(
                    session,
                    trade_coin_id,
                    user.id,
                )

            async with sf() as session, session.begin():
                amount = await trades.set_coins(
                    session,
                    user.id,
                    trade_coin_id,
                    amount,
                    now,
                )

        except GameError as exc:
            _COIN_PROMPTS.pop(user.id, None)
            await message.answer(exc.message)
            return

        _COIN_PROMPTS.pop(user.id, None)

        await message.answer(
            f"✅ В обмен добавлено <b>{amount}</b> монет."
        )

        await _room_screen(
            message,
            sf,
            user,
            trade_coin_id,
        )

        await refresh_partner(
            message.bot,
            sf,
            before.other,
            trade_coin_id,
            f"{texts.name(before.me)} изменил сумму монет в обмене.",
        )

        return

    if chat_trade_id is None:
        await _invite(
            message,
            sf,
            user,
            message.text or "",
        )
        return

    try:
        async with sf() as session, session.begin():
            trade, other = await trades.say(
                session,
                user.id,
                chat_trade_id,
                message.text or "",
                datetime.now(UTC),
            )

            me = await session.get(User, user.id)

    except GameError as exc:
        await message.answer(exc.message)
        return

    await _notify(
        message.bot,
        other,
        f"💬 <b>{texts.name(me)}</b> (обмен): "
        f"{escape((message.text or '')[:500])}",
        keyboards.trade_chat_reply(trade.id),
    )

    await message.answer(
        "Отправлено.",
        reply_markup=keyboards.trade_chat_sent(trade.id),
    )


@router.message(F.text, TradeText())
async def on_trade_text(message: Message, sf, user: User, chat_trade_id: int | None) -> None:
    if chat_trade_id is None:
        await _invite(message, sf, user, message.text or "")
        return
    try:
        async with sf() as session, session.begin():
            trade, other = await trades.say(
                session, user.id, chat_trade_id, message.text or "", datetime.now(UTC)
            )
            me = await session.get(User, user.id)
    except GameError as exc:
        await message.answer(exc.message)
        return
    await _notify(
        message.bot,
        other,
        f"💬 <b>{texts.name(me)}</b> (обмен): {escape((message.text or '')[:500])}",
        keyboards.trade_chat_reply(trade.id),
    )
    await message.answer("Отправлено.", reply_markup=keyboards.trade_chat_sent(trade.id))


@router.callback_query(TradeCb.filter(F.action == "open"))
async def on_open(query: CallbackQuery, callback_data: TradeCb, sf, user: User) -> None:
    try:
        async with sf() as session:
            await trades.room(session, callback_data.trade_id, user.id)
    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return
    await query.answer()
    await _room_screen(query, sf, user, callback_data.trade_id)


@router.callback_query(TradeCb.filter(F.action == "accept"))
async def on_accept(query: CallbackQuery, callback_data: TradeCb, sf, user: User) -> None:
    try:
        async with sf() as session, session.begin():
            trade = await trades.respond(
                session, user.id, callback_data.trade_id, True, datetime.now(UTC)
            )
            owner = await session.get(User, trade.from_user_id)
            me = await session.get(User, user.id)
    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return
    await query.answer("Обмен открыт")
    await _room_screen(query, sf, user, trade.id)
    await _notify(
        query.bot,
        owner,
        f"{texts.name(me)} принял приглашение — добавляйте карточки.",
        _open_kb(trade.id),
    )

@router.callback_query(TradeCb.filter(F.action == "page"))
async def on_trade_page(
    query: CallbackQuery,
    callback_data: TradeCb,
    sf,
    user: User,
) -> None:
    try:
        async with sf() as session:
            await trades.room(
                session,
                callback_data.trade_id,
                user.id,
            )

    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return

    ROOM_PAGES[(callback_data.trade_id, user.id)] = max(
        0,
        callback_data.page,
    )

    await query.answer()

    await _room_screen(
        query,
        sf,
        user,
        callback_data.trade_id,
    )

@router.callback_query(TradeCb.filter(F.action == "give"))
async def on_give(query: CallbackQuery, callback_data: TradeCb, sf, user: User) -> None:
    now = datetime.now(UTC)
    try:
        async with sf() as session:
            before = await trades.room(session, callback_data.trade_id, user.id)
        async with sf() as session, session.begin():
            added = await trades.toggle(
                session, user.id, callback_data.trade_id, callback_data.card_id, now
            )
    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return
    await query.answer("Добавлено" if added else "Убрано")
    await _room_screen(query, sf, user, callback_data.trade_id)
    if before.their_ready:
        await _notify(
            query.bot,
            before.other,
            f"{texts.name(before.me)} изменил карточки, подтверждения сняты.",
            _open_kb(callback_data.trade_id),
        )
    await refresh_partner(
        query.bot,
        sf,
        before.other,
        callback_data.trade_id,
        f"{texts.name(before.me)} изменил карточки в обмене.",
    )

@router.callback_query(TradeCb.filter(F.action == "remove"))
async def on_remove(query: CallbackQuery, callback_data: TradeCb, sf, user: User) -> None:
    now = datetime.now(UTC)

    try:
        async with sf() as session:
            before = await trades.room(session, callback_data.trade_id, user.id)

        async with sf() as session, session.begin():
            removed = await trades.remove_card(
                session,
                user.id,
                callback_data.trade_id,
                callback_data.card_id,
                now,
            )

    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return

    if not removed:
        await query.answer("Эта карточка уже убрана.")
        await _room_screen(query, sf, user, callback_data.trade_id)
        return

    await query.answer("Карточка убрана из обмена!")
    await _room_screen(query, sf, user, callback_data.trade_id)

    if before.their_ready:
        await _notify(
            query.bot,
            before.other,
            f"{texts.name(before.me)} изменил карточки, подтверждения сняты.",
            _open_kb(callback_data.trade_id),
        )

    await refresh_partner(
        query.bot,
        sf,
        before.other,
        callback_data.trade_id,
        f"{texts.name(before.me)} изменил карточки в обмене.",
    )

@router.callback_query(TradeCb.filter(F.action == "coins_input"))
async def on_coins_input(
    query: CallbackQuery,
    callback_data: TradeCb,
    sf,
    user: User,
) -> None:
    try:
        async with sf() as session:
            r = await trades.room(
                session,
                callback_data.trade_id,
                user.id,
            )

        if r.trade.status != "open":
            raise GameError("Сначала игрок должен принять приглашение.")

    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return

    _COIN_PROMPTS[user.id] = callback_data.trade_id

    await query.answer("Ожидаю сумму")

    if isinstance(query.message, Message):
        await query.message.answer(
            "🪙 <b>Укажите сумму монет</b>\n\n"
            "Отправьте следующим сообщением целое число монет, "
            "которое хотите добавить в обмен.\n\n"
            "Эта сумма заменит предыдущую, если вы уже добавляли монеты.\n\n"
            "Для отмены напишите: <code>отмена</code>"
        )


@router.callback_query(TradeCb.filter(F.action == "coins"))
async def on_coins(
    query: CallbackQuery,
    callback_data: TradeCb,
    sf,
    user: User,
) -> None:
    now = datetime.now(UTC)

    try:
        async with sf() as session:
            before = await trades.room(
                session,
                callback_data.trade_id,
                user.id,
            )

        async with sf() as session, session.begin():
            await trades.set_coins(
                session,
                user.id,
                callback_data.trade_id,
                0,
                now,
            )

    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return

    _COIN_PROMPTS.pop(user.id, None)

    await query.answer("Монеты убраны из обмена")

    await _room_screen(
        query,
        sf,
        user,
        callback_data.trade_id,
    )

    await refresh_partner(
        query.bot,
        sf,
        before.other,
        callback_data.trade_id,
        f"{texts.name(before.me)} убрал монеты из обмена.",
    )

@router.callback_query(TradeCb.filter(F.action.in_({"ready", "unready"})))
async def on_ready(query: CallbackQuery, callback_data: TradeCb, sf, user: User) -> None:
    ready = callback_data.action == "ready"
    try:
        async with sf() as session:
            r = await trades.room(session, callback_data.trade_id, user.id)
        if ready and callback_data.card_id != version(r):
            await query.answer(
                "Карточки в обмене изменились. Проверьте их и подтвердите ещё раз.",
                show_alert=True,
            )
            await _room_screen(query, sf, user, callback_data.trade_id)
            return
        async with sf() as session, session.begin():
            trade = await trades.set_ready(
                session, user.id, callback_data.trade_id, ready, datetime.now(UTC)
            )
    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return
    if trade.status == "done":
        _COIN_PROMPTS.pop(user.id, None)
        _COIN_PROMPTS.pop(r.other.id, None)

        ROOM_PAGES.pop((trade.id, user.id), None)
        ROOM_PAGES.pop((trade.id, r.other.id), None)
        await query.answer("Обмен состоялся")
        await show(
            query,
            texts.icon(*ICON)
            + f"<b>Обмен состоялся</b>\n\nВы получили:\n{_list(r.theirs, r.their_coins)}",
            keyboards.trade_back(),
            visual="trade",
            cards=r.theirs,
        )
        await _notify(
            query.bot,
            r.other,
            f"<b>Обмен состоялся</b> — с {texts.name(r.me)}\n\n"
            f"Вы получили:\n{_list(r.mine, r.my_coins)}",
            keyboards.trade_back(),
        )
        return
    await query.answer("Подтверждено" if ready else "Подтверждение снято")
    await _room_screen(query, sf, user, trade.id)
    await refresh_partner(
        query.bot,
        sf,
        r.other,
        trade.id,
        f"{texts.name(r.me)} {'подтвердил' if ready else 'снял подтверждение'} в обмене.",
    )
    if ready:
        await _notify(
            query.bot,
            r.other,
            f"{texts.name(r.me)} подтвердил обмен — проверьте карточки и подтвердите.",
            _open_kb(trade.id),
        )


@router.callback_query(TradeCb.filter(F.action == "chat"))
async def on_chat(query: CallbackQuery, callback_data: TradeCb, sf, user: User) -> None:
    try:
        async with sf() as session, session.begin():
            await trades.enter_chat(session, user.id, callback_data.trade_id, datetime.now(UTC))
    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return
    await query.answer("Чат открыт")
    if isinstance(query.message, Message):
        await query.message.answer(
            "💬 Пишите сообщение — оно уйдёт партнёру по обмену. Команды и кнопки работают "
            "как обычно.",
            reply_markup=keyboards.trade_chat_sent(callback_data.trade_id),
        )


@router.callback_query(TradeCb.filter(F.action == "unchat"))
async def on_unchat(query: CallbackQuery, callback_data: TradeCb, sf, user: User) -> None:
    async with sf() as session, session.begin():
        await trades.leave_chat(session, user.id)
    await query.answer("Вы вышли из чата")
    await _room_screen(query, sf, user, callback_data.trade_id)


@router.callback_query(TradeCb.filter(F.action == "close"))
async def on_close(query: CallbackQuery, callback_data: TradeCb, sf, user: User) -> None:
    try:
        async with sf() as session:
            r = await trades.room(session, callback_data.trade_id, user.id)
        async with sf() as session, session.begin():
            await trades.close(session, user.id, callback_data.trade_id, datetime.now(UTC))
    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return
    _COIN_PROMPTS.pop(user.id, None)
    _COIN_PROMPTS.pop(r.other.id, None)

    ROOM_PAGES.pop((callback_data.trade_id, user.id), None)
    ROOM_PAGES.pop((callback_data.trade_id, r.other.id), None)
    await query.answer("Обмен закрыт")
    await _tab(query, sf, user)
    await _notify(query.bot, r.other, f"{texts.name(r.me)} закрыл обмен.", keyboards.trade_back())


# --- invite link ------------------------------------------------------------------------------


def trade_link(bot_username: str, tg_id: int) -> str:
    return f"https://t.me/{bot_username}?start=tr_{tg_id}"


@router.callback_query(TradeCb.filter(F.action == "link"))
async def on_link(query: CallbackQuery, user: User, bot_username: str) -> None:
    link = trade_link(bot_username, user.tg_id)
    await query.answer()
    await show(
        query,
        texts.icon(*ICON) + "<b>Ссылка для обмена</b>\n\n"
        f"{link}\n\n"
        "Отправьте её другу. Когда он откроет ссылку, обмен с вами откроется сразу — "
        "останется отметить карточки и подтвердить. Ссылка постоянная, её можно "
        "кидать в чаты.",
        keyboards.trade_share(link),
        visual=None,
    )


async def open_by_link(message: Message, sf, user: User, raw: str) -> None:
    """A player opened someone's trade link: open the room right away for both."""
    if not raw.isdigit():
        await message.answer("Ссылка для обмена повреждена.")
        return
    now = datetime.now(UTC)
    try:
        async with sf() as session, session.begin():
            inviter = await session.scalar(select(User).where(User.tg_id == int(raw)))
            if inviter is None:
                raise GameError("Этот игрок ещё не запускал бота.")
            trade, _, created = await trades.invite(session, inviter.id, user.tg_id, now)
            if trade.status == "invited":  # the link itself is the inviter's consent
                await trades.respond(session, trade.to_user_id, trade.id, True, now)
            me = await session.get(User, user.id)
    except GameError as exc:
        await message.answer(exc.message, reply_markup=keyboards.trade_back())
        return
    await _room_screen(message, sf, user, trade.id)
    await _notify(
        message.bot,
        inviter,
        f"<b>{texts.name(me)} открыл вашу ссылку — обмен начат.</b> Отметьте свои карточки.",
        _open_kb(trade.id),
    )
