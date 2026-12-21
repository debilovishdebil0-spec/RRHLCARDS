"""Lineup, collection, card upgrades/quick sell and packs."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from html import escape

from aiogram import F
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select

from hockey_bot.bot import keyboards, texts
from hockey_bot.bot.callbacks import CardCb, CardsCb, ChooseCb, MenuCb, PackCb, PickCb, RemoveSlotCb, SlotCb
from hockey_bot.bot.presentation import show
from hockey_bot.bot.routes import RouteTable
from hockey_bot.db.models import CardTemplate, LineupSlot, User
from hockey_bot.game import cards, craft, economy, packs, quests, trades
from hockey_bot.game.errors import GameError

log = logging.getLogger(__name__)

router = RouteTable("collection")
PER_PAGE = 6


async def _need_side(target, user: User) -> bool:
    if user.side is None:
        if isinstance(target, CallbackQuery):
            await target.answer("Сначала выберите сторону: /start", show_alert=True)
        else:
            await target.answer("Сначала выберите сторону: /start")
        return True
    return False


async def _lineup_screen(sf, user_id: int):
    async with sf() as session, session.begin():
        await cards.repair_lineup(session, user_id)
        lineup = await cards.get_lineup(session, user_id)

    return (
        texts.lineup_text(lineup, cards.lineup_strength(lineup)),
        keyboards.lineup(lineup),
        [(slot, lineup.get(slot)) for slot in texts.SLOT_NAMES],
    )


@router.message(Command("lineup"))
async def cmd_lineup(message: Message, sf, user: User) -> None:
    if await _need_side(message, user):
        return
    text, markup, lineup = await _lineup_screen(sf, user.id)
    await show(message, text, markup, visual="lineup", cards=lineup)


@router.callback_query(MenuCb.filter(F.action == "lineup"))
async def on_lineup(query: CallbackQuery, sf, user: User) -> None:
    if await _need_side(query, user):
        return
    await query.answer()
    text, markup, lineup = await _lineup_screen(sf, user.id)
    await show(query, text, markup, visual="lineup", cards=lineup)


@router.callback_query(SlotCb.filter())
async def on_slot(query: CallbackQuery, callback_data: SlotCb, sf, user: User) -> None:
    slot, page = callback_data.slot, max(0, callback_data.page)

    async with sf() as session, session.begin():
        await cards.repair_lineup(session, user.id)

        current = (await cards.get_lineup(session, user.id)).get(slot)

        items, total = await cards.list_cards(
            session, user.id, page * PER_PAGE, PER_PAGE, for_slot=slot
        )

    await query.answer()
    title = texts.SLOT_NAMES.get(slot, slot)
    text = f"<b>{slot} · {title}</b>\nВыберите игрока. Подходящие позиции — в начале списка."

    await show(
        query,
        text,
        keyboards.slot_candidates(
            slot, items, page, total, PER_PAGE, current.id if current else None
        ),
        visual="candidates",
        cards=items,
    )

@router.callback_query(RemoveSlotCb.filter())
async def on_remove_slot(
    query: CallbackQuery,
    callback_data: RemoveSlotCb,
    sf,
    user: User,
) -> None:
    try:
        async with sf() as session, session.begin():
            await cards.remove_from_slot(
                session,
                user.id,
                callback_data.slot,
                callback_data.card_id,
            )
    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return

    await query.answer("Карточка снята с позиции")

    text, markup, lineup = await _lineup_screen(sf, user.id)
    await show(query, text, markup, visual="lineup", cards=lineup)

@router.callback_query(PickCb.filter())
async def on_pick(query: CallbackQuery, callback_data: PickCb, sf, user: User) -> None:
    try:
        async with sf() as session, session.begin():
            await cards.set_slot(session, user.id, callback_data.slot, callback_data.card_id)
    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return
    await query.answer("Состав обновлён")
    text, markup, lineup = await _lineup_screen(sf, user.id)
    await show(query, text, markup, visual="lineup", cards=lineup)


async def _cards_screen(sf, user_id: int, page: int):
    async with sf() as session:
        items, total = await cards.list_cards(session, user_id, page * PER_PAGE, PER_PAGE)
    pages = max(1, (total + PER_PAGE - 1) // PER_PAGE)
    text = (
        texts.icon("cards", "🃏")
        + f"<b>Коллекция</b> · {total} карточек · стр. {page + 1}/{pages}\nВыберите карточку."
    )
    return text, keyboards.cards_page(items, page, total, PER_PAGE), items


@router.message(Command("cards"))
async def cmd_cards(message: Message, sf, user: User) -> None:
    text, markup, items = await _cards_screen(sf, user.id, 0)
    await show(message, text, markup, visual="collection", cards=items)


@router.callback_query(CardsCb.filter())
async def on_cards(query: CallbackQuery, callback_data: CardsCb, sf, user: User) -> None:
    await query.answer()
    text, markup, items = await _cards_screen(sf, user.id, max(0, callback_data.page))
    await show(query, text, markup, visual="collection", cards=items)

@router.callback_query(MenuCb.filter(F.action == "sell_duplicates"))
async def on_sell_duplicates(
    query: CallbackQuery,
    sf,
    user: User,
) -> None:
    try:
        async with sf() as session, session.begin():
            count, coins = await cards.sell_duplicates(
                session,
                user.id,
            )

    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return

    await query.answer(
        f"Продано карточек: {count}. Получено {coins} монет.",
        show_alert=True,
    )

    text, markup, items = await _cards_screen(sf, user.id, 0)

    await show(
        query,
        text,
        markup,
        visual="collection",
        cards=items,
    )


async def _in_lineup(session, card_id: int) -> bool:
    return (
        await session.scalar(select(LineupSlot).where(LineupSlot.user_card_id == card_id))
        is not None
    )


@router.callback_query(CardCb.filter())
async def on_card(query: CallbackQuery, callback_data: CardCb, sf, user: User) -> None:
    action = callback_data.action

    try:
        if action == "upg":
            async with sf() as session, session.begin():
                card = await cards.upgrade_card(
                    session, user.id, callback_data.card_id, callback_data.level
                )
                await quests.track(session, user, datetime.now(UTC), {"upgrades": 1})
            await query.answer(f"Карточка улучшена до +{card.level}")

        elif action == "hyper":
            from hockey_bot.game import hyper

            async with sf() as session, session.begin():
                card = await hyper.hypercharge(session, user.id, callback_data.card_id)
            await query.answer(
                f"{card.short_name} теперь HYPER · {card.ovr} OVR",
                show_alert=True,
            )

        elif action == "sellok":
            async with sf() as session, session.begin():
                price = await cards.quick_sell(
                    session, user.id, callback_data.card_id
                )

            await query.answer(f"Продано за {price} монет")
            text, markup, items = await _cards_screen(sf, user.id, 0)
            await show(query, text, markup, visual="collection", cards=items)
            return

        elif action == "craftok":
            async with sf() as session, session.begin():
                reward = await craft.exchange_card(
                    session,
                    user.id,
                    callback_data.card_id,
                )

            await query.answer(f"Получено {reward} крафт-коинов")
            text, markup, items = await _cards_screen(sf, user.id, 0)
            await show(query, text, markup, visual="collection", cards=items)
            return

        async with sf() as session:
            card = await cards.get_card(
                session, user.id, callback_data.card_id
            )
            in_lineup = await _in_lineup(session, card.id)
            owner = await session.get(User, user.id)

        reason = trades.lock_reason(
            card, (owner or user).matches_played
        )
        trade_note = reason or (
            "уберите из состава" if in_lineup else "доступен"
        )
        can_trade = reason is None and not in_lineup

    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return

    if action == "top":
        from hockey_bot.game import career

        if not career.is_open():
            await query.answer("Скоро!", show_alert=True)
            return

        await query.answer()

        async with sf() as session:
            rows = await career.card_leaderboard(
                session, card.template_id, 10
            )
            me = await session.get(User, user.id)

        await show(
            query,
            texts.card_top_text(
                f"{card.name} · {card.ovr}", rows, me
            ),
            keyboards.InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        keyboards._btn(
                            "К карточке",
                            CardCb(card_id=card.id, action="view"),
                        )
                    ],
                    [
                        keyboards._btn(
                            "Рейтинги",
                            MenuCb(action="top"),
                            "top",
                        )
                    ],
                ]
            ),
            visual="top",
        )
        return

    if action in ("sell", "craft"):
        reward = economy.craft_coin_reward(card.base_ovr)

        if card.collection != "default" or in_lineup:
            await query.answer(
                "Эту карточку нельзя продать или обменять.",
                show_alert=True,
            )
            return

        if action == "craft" and reward <= 0:
            await query.answer(
                "Карточку этой редкости нельзя обменять.",
                show_alert=True,
            )
            return

        await query.answer()

        async with sf() as session:
            needed = await quests.quests_with_card(
                session,
                user.id,
                card.template_id,
                datetime.now(UTC),
            )

        warning = ""

        if needed:
            names = "; ".join(quests.title(q) for q in needed)
            warning = (
                f"\nЭтот игрок нужен для квеста: {names}. "
                "После продажи или обмена квест заменится другим, "
                "прогресс сбросится."
            )

        if action == "sell":
            await show(
                query,
                texts.card_details(card, in_lineup)
                + warning
                + "\n\nПродать эту карточку?",
                keyboards.confirm_sell(card),
                visual="card",
                cards=[card],
            )
        else:
            await show(
                query,
                texts.card_details(card, in_lineup)
                + warning
                + f"\n\nОбменять карточку на {reward} крафт-коинов?",
                keyboards.confirm_craft_exchange(card, reward),
                visual="card",
                cards=[card],
            )
        return

    if action == "view":
        await query.answer()

    await show(
        query,
        texts.card_details(
            card,
            in_lineup,
            trade_note,
            (owner or user).matches_played,
        ),
        keyboards.card_actions(card, in_lineup, can_trade),
        visual="card",
        cards=[card],
    )

SHOP_CHOICE_ROWS = 8


def shop_choice_rows(unopened) -> list[tuple[int, str]]:
    """One button per kind of choice (the oldest one of it), «×N» when there are more: a new kind
    is never hidden behind many choices of one kind."""
    first: dict[str, int] = {}
    count: dict[str, int] = {}
    for p in unopened:
        first.setdefault(p.pack_type, p.id)
        count[p.pack_type] = count.get(p.pack_type, 0) + 1
    rows = []
    for pack_type, pack_id in first.items():
        n = count[pack_type]
        rows.append((pack_id, packs.pack_name(pack_type) + (f" ×{n}" if n > 1 else "")))
    return rows[:SHOP_CHOICE_ROWS]


async def _shop(sf, user_id: int, note: str = ""):
    """The shop: gift, FACEOFF+ bonus, offers, daily cards, cards waiting to be chosen."""
    from hockey_bot.game import shop

    now = datetime.now(UTC)
    # every free reward is taken on opening: no row of «забрать» buttons
    try:
        async with sf() as session, session.begin():
            fresh = await session.get(User, user_id, with_for_update=True)
            collected = await shop.collect_free(session, fresh, now)
    except Exception:
        log.warning("shop autocollect failed", exc_info=True)
        collected = []
    if collected:
        auto = (
            texts.icon("gift", "🎁")
            + "<b>Собрано автоматически</b>\n"
            + "\n".join(f"• {escape(line)}" for line in collected)
        )
        note = auto + ("\n\n" + note if note else "")
    async with sf() as session:
        user = await session.get(User, user_id)
        view = await shop.view(session, user, now)
        unopened = await packs.list_unopened(session, user_id)
    tiles = [
    _tile(offer.template, offer.level)
    for offer in view.cards
    ]
    rows = shop_choice_rows(unopened)
    text = texts.shop_text(view, sum(packs.left(p) for p in unopened), now)
    if note:
        text = note + "\n\n" + text
    return text, keyboards.shop(view, rows), tiles


async def _packs_screen(sf, user_id: int):
    text, markup, _ = await _shop(sf, user_id)
    return text, markup


async def _show_shop(target, sf, user: User, note: str = "") -> None:
    text, markup, tiles = await _shop(sf, user.id, note)
    await show(target, text, markup, visual="shop", cards=tiles)


@router.message(Command("packs", "shop"))
async def cmd_packs(message: Message, sf, user: User) -> None:
    await _show_shop(message, sf, user)


@router.callback_query(MenuCb.filter(F.action == "packs"))
async def on_packs(query: CallbackQuery, sf, user: User) -> None:
    await query.answer()
    await _show_shop(query, sf, user)


@router.callback_query(MenuCb.filter(F.action == "shop_gift"))
async def on_gift(query: CallbackQuery, sf, user: User) -> None:
    from hockey_bot.game import shop

    try:
        async with sf() as session, session.begin():
            fresh = await session.get(User, user.id, with_for_update=True)
            got = await shop.daily_gift(session, fresh, datetime.now(UTC))
    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return
    await query.answer(f"Подарок: {got}", show_alert=True)
    await _show_shop(query, sf, user, f"Подарок дня: {got}")


@router.callback_query(MenuCb.filter(F.action == "shop_gw"))
async def on_gift_week(query: CallbackQuery, sf, user: User) -> None:
    from hockey_bot.game import giftweek

    try:
        async with sf() as session, session.begin():
            fresh = await session.get(User, user.id, with_for_update=True)
            got = await giftweek.claim(session, fresh, datetime.now(UTC))
    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return
    await query.answer(f"Неделя подарков: {got}", show_alert=True)
    await _show_shop(query, sf, user, f"Неделя подарков: {got}")


@router.callback_query(MenuCb.filter(F.action == "shop_trf"))
async def on_transfer_gift(query: CallbackQuery, sf, user: User) -> None:
    from hockey_bot.game import transfers

    try:
        async with sf() as session, session.begin():
            fresh = await session.get(User, user.id, with_for_update=True)
            got = await transfers.claim_gift(session, fresh, datetime.now(UTC))
    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return
    await query.answer(f"Подарок Transfers: {got}", show_alert=True)
    await _show_shop(query, sf, user, f"Подарок Transfers: {got}")


@router.callback_query(MenuCb.filter(F.action.startswith("shop_hy")))
async def on_hyper_take(query: CallbackQuery, callback_data: MenuCb, sf, user: User) -> None:
    from hockey_bot.game import hyper

    ids = list(economy.HYPER_CARDS)
    index = callback_data.action.removeprefix("shop_hy")
    if not index.isdigit() or int(index) >= len(ids):
        await query.answer("Карта недоступна.", show_alert=True)
        return
    try:
        async with sf() as session, session.begin():
            card = await hyper.take(session, user.id, ids[int(index)])
    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return
    await query.answer(f"{card.name} · {card.ovr} — в коллекции", show_alert=True)
    await show(
        query,
        texts.card_details(card, False, None, user.matches_played),
        keyboards.card_actions(card, False),
        visual="card",
        cards=[card],
    )


@router.callback_query(MenuCb.filter(F.action == "shop_live"))
async def on_live_take(query: CallbackQuery, sf, user: User) -> None:
    from hockey_bot.game import live

    try:
        async with sf() as session, session.begin():
            card = await live.take_free(session, user.id)
    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return
    await query.answer(f"{card.name} · {card.ovr} — в коллекции", show_alert=True)
    await show(
        query,
        texts.card_details(card, False, None, user.matches_played),
        keyboards.card_actions(card, False),
        visual="card",
        cards=[card],
    )


@router.callback_query(MenuCb.filter(F.action == "shop_plus"))
async def on_plus_bonus(query: CallbackQuery, sf, user: User) -> None:
    from hockey_bot.game import shop

    try:
        async with sf() as session, session.begin():
            fresh = await session.get(User, user.id, with_for_update=True)
            got = await shop.plus_bonus(session, fresh, datetime.now(UTC))
    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return
    await query.answer("Бонус FACEOFF+ получен")
    await _show_shop(query, sf, user, "FACEOFF+: " + "; ".join(got))


@router.callback_query(MenuCb.filter(F.action == "sday_live"))
@router.callback_query(MenuCb.filter(F.action.startswith("sday_live_ok_")))
async def on_live_daily(
    query: CallbackQuery,
    callback_data: MenuCb,
    sf,
    user: User,
) -> None:
    from hockey_bot.game import live, sales

    action = callback_data.action
    now = datetime.now(UTC)

    if action == "sday_live":
        async with sf() as session:
            fresh = await session.get(User, user.id)
            template = await live.daily(session, now)

            if template is None:
                await query.answer("Сегодня LIVE-карты нет.", show_alert=True)
                return

            price = sales.price(
                live.shop_price(template.base_ovr),
                "shop",
                now,
            )

        text = (
            "🏒 <b>Подтверждение покупки</b>\n\n"
            f"Карточка: <b>{escape(template.last_name.title())}</b>\n"
            f"OVR: {template.base_ovr}\n"
            f"Стоимость: <b>{price} монет</b>\n"
            f"Ваш баланс: <b>{fresh.coins} монет</b>\n\n"
            "Подтвердить покупку?"
        )

        await query.answer()
        await show(
            query,
            text,
            keyboards.live_daily_confirm(_hash(template.id)),
            visual="card",
            cards=[_tile(template)],
        )
        return

    expected_hash = action.removeprefix("sday_live_ok_")

    try:
        async with sf() as session, session.begin():
            template = await live.daily(session, now)

            if template is None or _hash(template.id) != expected_hash:
                raise GameError("LIVE-карта дня изменилась. Откройте магазин заново.")

            card, price = await live.buy_daily(
                session,
                user.id,
                now,
            )

    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return

    await query.answer("Карта куплена")
    await _show_shop(
        query,
        sf,
        user,
        f"Куплено: {card.name} · OVR {card.ovr} за {price} монет",
    )

@router.callback_query(MenuCb.filter(F.action.startswith("sday_")))
async def on_daily_card(
    query: CallbackQuery,
    callback_data: MenuCb,
    sf,
    user: User,
) -> None:
    from hockey_bot.game import shop

    action = callback_data.action
    now = datetime.now(UTC)

    # Второе нажатие — подтверждение покупки.
    if action.startswith("sday_ok_"):
        parts = action.split("_", 3)

        if len(parts) != 4:
            await query.answer("Кнопка устарела.", show_alert=True)
            return

        try:
            index = int(parts[2])
            expected_hash = parts[3]

            async with sf() as session, session.begin():
                fresh = await session.get(
                    User,
                    user.id,
                    with_for_update=True,
                )

                view = await shop.view(session, fresh, now)

                if (
                    not 0 <= index < len(view.cards)
                    or index in view.bought
                    or _hash(view.cards[index].template.id) != expected_hash
                ):
                    raise GameError(
                        "Эта карточка больше недоступна. Откройте магазин заново."
                    )

                card, price = await shop.buy_daily(
                    session,
                    fresh,
                    index,
                    now,
                )

                await quests.track(
                    session,
                    fresh,
                    now,
                    {"packs": 1},
                )

        except (GameError, ValueError) as exc:
            await query.answer(
                getattr(exc, "message", "Не получилось."),
                show_alert=True,
            )
            return

        await query.answer("Карта куплена")
        await _show_shop(
            query,
            sf,
            user,
            f"Куплено: {card.name} · OVR {card.ovr} за {price} монет",
        )
        return

    # Первое нажатие — только просмотр подтверждения.
    try:
        index = int(action.removeprefix("sday_"))

        async with sf() as session:
            fresh = await session.get(User, user.id)
            view = await shop.view(session, fresh, now)

        if not 0 <= index < len(view.cards) or index in view.bought:
            raise GameError("Эта карточка больше недоступна.")

        offer = view.cards[index]
        price = view.prices[index]
        template = offer.template

        text = (
            "🃏 <b>Подтверждение покупки</b>\n\n"
            f"Игрок: <b>{escape(template.first_name.title())} "
            f"{escape(template.last_name.title())}</b>\n"
            f"OVR: {offer.ovr}\n"
            f"Позиция: {template.position}\n"
            f"Стоимость: <b>{price} монет</b>\n"
            f"Ваш баланс: <b>{fresh.coins} монет</b>\n\n"
            "Подтвердить покупку?"
        )

    except (GameError, ValueError) as exc:
        await query.answer(
            getattr(exc, "message", "Не получилось."),
            show_alert=True,
        )
        return

    await query.answer()
    await show(
        query,
        text,
        keyboards.daily_card_confirm(index, _hash(template.id)),
        visual="card",
        cards=[_tile(template, offer.level)],
    )


@router.callback_query(MenuCb.filter(F.action == "shop_tiers"))
async def on_tiers(query: CallbackQuery, sf, user: User) -> None:
    async with sf() as session:
        fresh = await session.get(User, user.id)
        items = []

        for index, (template_id, price) in enumerate(economy.CRAFT_SHOP_CARDS):
            template = await session.get(CardTemplate, template_id)

            if template is not None and template.enabled:
                items.append((index, template, price))

    lines = [
        texts.icon("cards", "🃏") + "<b>Карточки за крафт коины</b>",
        "",
        "Выберите карточку, которую хотите приобрести.",
        f"Баланс: {fresh.craft_coins} крафт-коинов",
    ]

    if not items:
        lines.append("")
        lines.append("Сейчас в магазине нет доступных карточек.")

    await query.answer()

    await show(
        query,
        "\n".join(lines),
        keyboards.craft_shop(items),
        visual="packs",
        cards=[_tile(template) for _, template, _ in items],
    )

@router.callback_query(MenuCb.filter(F.action.startswith("cshop_")))
async def on_craft_shop_action(
    query: CallbackQuery,
    callback_data: MenuCb,
    sf,
    user: User,
) -> None:
    parts = callback_data.action.split("_")

    try:
        if len(parts) == 3 and parts[1] == "view":
            index = int(parts[2])

            if not 0 <= index < len(economy.CRAFT_SHOP_CARDS):
                raise GameError("Эта карточка больше не продаётся.")

            template_id, price = economy.CRAFT_SHOP_CARDS[index]

            async with sf() as session:
                template = await session.get(CardTemplate, template_id)
                fresh = await session.get(User, user.id)

            if template is None or not template.enabled:
                raise GameError("Карточка больше недоступна.")

            text = (
                texts.icon("cards", "🃏")
                + f"<b>{escape(template.first_name.title())} "
                + f"{escape(template.last_name.title())}</b>\n"
                + f"OVR: {template.base_ovr}\n"
                + f"Позиция: {template.position}\n"
                + f"Клуб: {escape(template.club_ru)}\n\n"
                + f"Цена: {price} крафт-коинов\n"
                + f"Ваш баланс: {fresh.craft_coins} крафт-коинов\n\n"
                + "Нажмите «Продолжить», чтобы перейти к подтверждению покупки."
            )

            await query.answer()
            await show(
                query,
                text,
                keyboards.craft_shop_preview(index, price),
                visual="card",
                cards=[_tile(template)],
            )
            return

        if len(parts) == 4 and parts[1] == "confirm":
            index = int(parts[2])
            action_key = parts[3]

            if not 0 <= index < len(economy.CRAFT_SHOP_CARDS):
                raise GameError("Эта карточка больше не продаётся.")

            template_id, price = economy.CRAFT_SHOP_CARDS[index]

            async with sf() as session:
                template = await session.get(CardTemplate, template_id)
                fresh = await session.get(User, user.id)

            if template is None or not template.enabled:
                raise GameError("Карточка больше недоступна.")

            text = (
                "🃏 <b>Подтверждение покупки</b>\n\n"
                f"Игрок: <b>{escape(template.first_name.title())} "
                f"{escape(template.last_name.title())}</b>\n"
                f"OVR: {template.base_ovr}\n"
                f"Позиция: {template.position}\n"
                f"Клуб: {escape(template.club_ru)}\n\n"
                f"Стоимость: <b>{price} крафт-коинов</b>\n"
                f"Ваш баланс: <b>{fresh.craft_coins} крафт-коинов</b>\n\n"
                "Подтвердить покупку?"
            )

            await query.answer()
            await show(
                query,
                text,
                keyboards.craft_shop_confirm(index, price, action_key),
                visual="card",
                cards=[_tile(template)],
            )
            return

        if len(parts) == 4 and parts[1] == "buy":
            index = int(parts[2])
            action_key = parts[3]

            async with sf() as session, session.begin():
                card, price = await craft.buy_shop_card(
                    session,
                    user.id,
                    index,
                    action_key,
                )

                fresh = await session.get(User, user.id)
                await quests.track(
                    session,
                    fresh,
                    datetime.now(UTC),
                    {"packs": 1},
                )

            await query.answer(
                f"Куплено за {price} крафт-коинов",
                show_alert=True,
            )

            await show(
                query,
                texts.card_details(card, False, None, user.matches_played),
                keyboards.card_actions(card, False),
                visual="card",
                cards=[card],
            )
            return

        raise GameError("Эта кнопка устарела. Откройте магазин заново.")

    except (GameError, ValueError, IndexError) as exc:
        await query.answer(
            getattr(exc, "message", "Не удалось выполнить действие."),
            show_alert=True,
        )

@router.callback_query(MenuCb.filter(F.action.startswith("offer_")))
async def on_offer(query: CallbackQuery, callback_data: MenuCb, sf, user: User) -> None:
    code = callback_data.action[6:]
    if code == "starter":  # the first purchase only: re-checked on every press
        from hockey_bot.game import starter

        async with sf() as session:
            ok = await starter.available(session, user.id, datetime.now(UTC))
        if not ok:
            await query.answer(
                f"«{economy.STARTER_TITLE}» — только для первой покупки, один раз на аккаунт.",
                show_alert=True,
            )
            return
    if code == "gs_pack":  # nothing to sell to a player with all three cards
        from hockey_bot.game import gseries

        async with sf() as session:
            ok = await gseries.available(session, user.id, datetime.now(UTC))
        if not ok:
            await query.answer("Все карты Global Series уже у вас.", show_alert=True)
            return
    await query.answer()
    await show(query, texts.offer_text(code), keyboards.offer(code), visual="offer")


@router.callback_query(MenuCb.filter(F.action.startswith("pay_")))
async def on_pay(query: CallbackQuery) -> None:
    await query.answer("Оплата будет доступна позже.", show_alert=True)


@router.callback_query(PackCb.filter())
async def on_pack(query: CallbackQuery, callback_data: PackCb, sf, user: User) -> None:
    if callback_data.action == "preview":
        kind = callback_data.kind

        if kind not in economy.SHOP_PRICES:
            await query.answer("Этот пак недоступен.", show_alert=True)
            return

        async with sf() as session:
            fresh = await session.get(User, user.id)

        from hockey_bot.game import sales

        title, picks_count, _, max_ovr = economy.PICKS[kind]
        price = sales.price(economy.SHOP_PRICES[kind], "shop")

        limit = (
            f"Максимальный рейтинг: {max_ovr}"
            if max_ovr is not None
            else "Ограничения по рейтингу нет."
        )

        lines = [
            texts.icon("packs", "🎁") + "<b>Предпросмотр пака</b>",
            "",
            f"Пак: {title}",
            f"Количество карточек на выбор: {picks_count}",
            limit,
            f"Цена: {price} монет",
            f"Баланс: {fresh.coins} монет",
            "",
            "После покупки вы сами выбираете карточки из доступного списка.",
        ]

        await query.answer()
        await show(
            query,
            "\n".join(lines),
            keyboards.pack_preview(kind),
            visual="pack_preview",
        )
        return

    if callback_data.action == "confirm":
        kind = callback_data.kind

        from hockey_bot.game import sales

        if kind in economy.SHOP_PRICES:
            price = sales.price(economy.SHOP_PRICES[kind], "shop")
        else:
            promo = next(
                (
                    item
                    for item in economy.promos()
                    if item["kind"] == kind
                ),
                None,
            )

            if promo is None:
                await query.answer("Этот пак больше недоступен.", show_alert=True)
                return

            price = sales.price(promo["price"], "shop")

        if kind not in economy.PICKS:
            await query.answer("Этот пак больше недоступен.", show_alert=True)
            return

        async with sf() as session:
            fresh = await session.get(User, user.id)

        title = economy.PICKS[kind][0]

        text = (
            "🎁 <b>Подтверждение покупки</b>\n\n"
            f"Пак: <b>{title}</b>\n"
            f"Стоимость: <b>{price} монет</b>\n"
            f"Ваш баланс: <b>{fresh.coins} монет</b>\n\n"
            "После покупки вы сможете выбрать карточку из этого пака.\n\n"
            "Подтвердить списание монет?"
        )

        await query.answer()
        await show(
            query,
            text,
            keyboards.pack_confirm(kind, callback_data.key),
            visual="pack_preview",
        )
        return

    if callback_data.action == "caphit":
        state = packs.cap_hit_sale_state(datetime.now(UTC))
        await query.answer(
            "Карта Cap Hit на выбор появится 19 октября."
            if state == "soon"
            else "Оплата будет доступна позже.",
            show_alert=True,
        )
        return

    if callback_data.action != "buy":
        await query.answer()
        return

    try:
        async with sf() as session, session.begin():
            pack_id = await packs.buy_pack_with_coins(
                session, user.id, callback_data.key, callback_data.kind
            )
            await quests.track(session, user, datetime.now(UTC), {"packs": 1})
    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return

    await query.answer("Куплено. Выберите карту")
    await _choose_screen(query, sf, user, pack_id, "", 0)


# --- choosing a card ---------------------------------------------------------------------------
def _hash(template_id: str) -> str:
    import hashlib

    return hashlib.sha1(template_id.encode()).hexdigest()[:8]


def _tile(tpl, level: int = 0):
    from hockey_bot.db.models import UserCard

    return cards._owned(
        UserCard(
            id=0,
            template_id=tpl.id,
            level=level,
            source="",
        ),
        tpl,
    )


async def _choose_screen(
    query: CallbackQuery, sf, user: User, pack_id, slot, page, note: str = ""
) -> None:
    try:
        async with sf() as session:
            pack = await packs.get_pack(session, user.id, pack_id)
            pool = await packs.eligible(session, user.id, pack, slot or None)
            title, *_ = packs.spec(pack.pack_type)
            left = packs.left(pack)
            full = packs.full_list(pack)
    except GameError as exc:
        await query.answer(exc.message, show_alert=True)
        return
    pages = max(1, (len(pool) + PER_PAGE - 1) // PER_PAGE)
    page = max(0, min(page, pages - 1))
    shown = pool[page * PER_PAGE : (page + 1) * PER_PAGE]
    lines = ([note, ""] if note else []) + [
        texts.icon("cards", "🃏") + f"<b>{title}</b>",
        f"Осталось взять: {left}"
        + (f" · позиция: {slot or 'все'} · стр. {page + 1}/{pages}" if full else ""),
        "",
        "Нажмите на игрока, чтобы посмотреть карту и взять её."
        if full
        else "Три карты на выбор: возьмите одну.",
    ]
    if not shown:
        lines.append("На этой позиции подходящих карт нет.")
    rows = [
        (page * PER_PAGE + i, _hash(t.id), f"{t.base_ovr} · {t.last_name.title()} · {t.position}")
        for i, t in enumerate(shown)
    ]
    await show(
        query,
        "\n".join(lines),
        keyboards.choose(pack_id, slot, page, pages, rows, full),
        visual="candidates",
        cards=[_tile(t) for t in shown],
    )


@router.callback_query(ChooseCb.filter())
async def on_choose(query: CallbackQuery, callback_data: ChooseCb, sf, user: User) -> None:
    cb = callback_data
    if cb.action == "list":
        await query.answer()
        await _choose_screen(query, sf, user, cb.pid, cb.slot, cb.page)
        return
    async with sf() as session, session.begin():
        try:
            pack = await packs.get_pack(session, user.id, cb.pid, lock=cb.action == "take")
            pool = await packs.eligible(session, user.id, pack, cb.slot or None)
            tpl = pool[cb.idx] if 0 <= cb.idx < len(pool) else None
            if tpl is None or _hash(tpl.id) != cb.h:
                raise GameError("Список изменился, откройте его заново.")
            if cb.action == "take":
                card, left = await packs.pick(session, user.id, cb.pid, tpl.id)
        except GameError as exc:
            await query.answer(exc.message, show_alert=True)
            return
    if cb.action == "view":
        await query.answer()
        await show(
            query,
            texts.icon("cards", "🃏") + f"<b>{tpl.first_name.title()} {tpl.last_name.title()}</b>"
            f"\nOVR {tpl.base_ovr} · {tpl.position} · {tpl.club_ru}\n\nВзять эту карту?",
            keyboards.choose_card(cb.pid, cb.slot, cb.page, cb.idx, cb.h),
            visual="card",
            cards=[_tile(tpl)],
        )
        return
    await query.answer("Карта ваша")
    note = f"В коллекции: {card.name} · OVR {card.ovr}"

    if left > 0:
        await _choose_screen(query, sf, user, cb.pid, cb.slot, cb.page, note)
        return

    await show(
        query,
        "Все карточки из пака выбраны.\n\n"
        + texts.card_details(card, False, None, user.matches_played),
        keyboards.pack_done(),
        visual="card",
        cards=[card],
    )
