"""Start, side choice, main menu, profile, rating, history, event, rules."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
import random

from sqlalchemy import select
from html import escape

from aiogram import F
from aiogram.filters import Command, CommandObject, CommandStart, Filter
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hockey_bot.bot import keyboards, texts
from hockey_bot.bot.callbacks import MenuCb
from hockey_bot.bot.presentation import show
from hockey_bot.bot.routes import RouteTable
from hockey_bot.db.models import Creator, RewardGrant, User
from hockey_bot.game import (
    cards,
    coinpacks,
    contrib,
    creators,
    giveaways,
    nextstep,
    packs,
    promos,
    plus,
    referrals,
    stats,
    tournaments,
    trophies,
    users,
)
from hockey_bot.game.errors import GameError
from hockey_bot.game.ledger import grant_once, lock_user
from hockey_bot.game.events import event_view, get_active_event, side_standings
from hockey_bot.game.matchmaking import get_challenge

router = RouteTable("common")

class PromoCodeInput(Filter):
    """Accept ordinary text only after the player pressed «Промокоды»."""

    async def __call__(self, message: Message, sf=None, user: User | None = None):
        if (
            user is None
            or sf is None
            or not message.text
            or message.text.startswith("/")
        ):
            return False

        async with sf() as session:
            pending = await session.scalar(
                select(User.promo_prompt_at).where(User.id == user.id)
            )

        return pending is not None


def main_menu_text(user: User, cups: int = 0, hint: str | None = None) -> str:
    side = users.SIDE_NAMES.get(user.side or "", "—")
    text = (
        texts.icon("play", "🏒")
        + f"<b>Главное меню</b>\n\n{texts.name(user)} · {side} · очки {cups} · "
        f"{user.coins} монет"
    )
    if hint:
        text += "\n\n" + texts.icon("help", "👉") + f"<b>Сейчас:</b> {hint}"
    return text


async def challenge_prompt(
    message: Message, sf: async_sessionmaker[AsyncSession], token: str
) -> None:
    async with sf() as session:
        challenge = await get_challenge(session, token)
        creator = await session.get(User, challenge.creator_id) if challenge else None
    if challenge is None or creator is None or challenge.status != "open":
        await message.answer(
            "Этот вызов уже недействителен.", reply_markup=keyboards.back_to_menu()
        )
        return
    await show(
        message,
        f"<b>{texts.name(creator)}</b> вызывает вас на товарищеский матч.",
        keyboards.accept_challenge(token),
        visual="challenge",
    )


@router.message(CommandStart())
async def cmd_start(
    message: Message, command: CommandObject, user: User, sf, bot_username: str = ""
) -> None:
    payload = (command.args or "").strip()
    token = payload[3:] if payload.startswith("ch_") else ""
    inviter_id = referrals.parse(payload)
    invited_by = None
    if inviter_id is not None:
        async with sf() as session, session.begin():
            fresh = await session.get(User, user.id)
            if fresh is not None and await referrals.attach(
                session, fresh, inviter_id, datetime.now(UTC)
            ):
                inviter = await session.get(User, inviter_id)
                invited_by = inviter.display_name if inviter else None
    creator_id = creators.parse(payload)
    creator_handle = None
    if creator_id is not None:
        async with sf() as session, session.begin():
            fresh = await session.get(User, user.id, with_for_update=True)
            if fresh is not None and await creators.attach_via_link(session, fresh, creator_id):
                creator = await session.get(Creator, creator_id)
                creator_handle = creator.handle if creator else None
    if user.side is None:
        # Preserve the existing schema, but give everyone the same starter pool.
        async with sf() as session, session.begin():
            fresh = await session.get(User, user.id, with_for_update=True)
            if fresh.side is None:
                await users.choose_side(session, user.id, "NHL")
            user = fresh
        welcome = "Стартовое звено готово. Нажмите «Состав», чтобы посмотреть карты."
        if invited_by:
            welcome += texts.invited_line(invited_by)
        if creator_handle:
            welcome += f"\nВы в команде {escape(creator_handle)}."
        from aiogram.types import ReplyKeyboardRemove

        await message.answer(welcome, reply_markup=ReplyKeyboardRemove())
    if token:
        await challenge_prompt(message, sf, token)
        return
    if payload.startswith("tr_"):
        from hockey_bot.bot.handlers.trades import open_by_link

        await open_by_link(message, sf, user, payload[3:])
        return
    from hockey_bot.bot.handlers import creators as creator_screens

    if creator_id is not None:
        await creator_screens.show_page(message, sf, user, creator_id)
        return
    if tournaments.parse(payload) is not None:
        await creator_screens.show_tournament(
            message, sf, user, tournaments.parse(payload), bot_username
        )
        return
    from hockey_bot.game import clans as clan_service

    clan_code = clan_service.parse(payload)
    if clan_code is not None:
        from hockey_bot.bot.handlers.clans import open_by_link as open_clan

        await open_clan(message, sf, user, clan_code)
        return
    if payload == "make":
        from hockey_bot.bot.handlers.make import open_screen

        await open_screen(message, sf, user)
        return
    if payload == "neon":
        from hockey_bot.bot.handlers.neon import open_screen as open_neon

        await open_neon(message, sf, user)
        return
    if payload == "elite":
        from hockey_bot.bot.handlers.elite import open_screen as open_elite

        await open_elite(message, sf, user)
        return
    if payload == "trick":
        from hockey_bot.bot.handlers.trick import cmd_trick

        await cmd_trick(message, sf, user)
        return
    if giveaways.parse(payload) is not None:
        await creator_screens.show_giveaway(
            message, sf, user, giveaways.parse(payload), bot_username
        )
        return
    await show(message, await _menu_text(sf, user), await _menu_kb(sf, user), visual="menu")


async def _menu_kb(sf, user: User):
    return keyboards.main_menu()
    from hockey_bot.bot.handlers.tutorial import menu_label

    return keyboards.main_menu(await menu_label(sf, user))


async def _menu_text(sf, user: User) -> str:
    async with sf() as session:
        fresh = await session.get(User, user.id)
        cups = await trophies.total(session, user.id)
        hint = await nextstep.hint(session, fresh or user, datetime.now(UTC))
    return main_menu_text(fresh or user, cups, hint)


@router.message(Command("menu"))
async def cmd_menu(message: Message, sf, user: User) -> None:
    async with sf() as session, session.begin():
        fresh = await lock_user(session, user.id)
        fresh.promo_prompt_at = None
    await show(message, await _menu_text(sf, user), await _menu_kb(sf, user), visual="menu")


@router.callback_query(MenuCb.filter(F.action == "main"))
async def on_menu(query: CallbackQuery, sf, user: User) -> None:
    await query.answer()

    async with sf() as session, session.begin():
        fresh = await lock_user(session, user.id)
        fresh.promo_prompt_at = None

    await show(
        query,
        await _menu_text(sf, user),
        await _menu_kb(sf, user),
        visual="menu",
    )

@router.callback_query(MenuCb.filter(F.action == "promos"))
async def on_promos(query: CallbackQuery, sf, user: User) -> None:
    async with sf() as session, session.begin():
        fresh = await lock_user(session, user.id)
        fresh.promo_prompt_at = datetime.now(UTC)

    await query.answer()

    await show(
        query,
        "🎟️ <b>Промокоды</b>\n\nВведите промокод:",
        keyboards.promo_input(),
        visual=None,
    )


@router.callback_query(MenuCb.filter(F.action == "promo_cancel"))
async def on_promo_cancel(query: CallbackQuery, sf, user: User) -> None:
    async with sf() as session, session.begin():
        fresh = await lock_user(session, user.id)
        fresh.promo_prompt_at = None

    await query.answer("Ввод отменён")

    await show(
        query,
        await _menu_text(sf, user),
        await _menu_kb(sf, user),
        visual="menu",
    )


@router.message(F.text, PromoCodeInput())
async def on_promo_code(message: Message, sf, user: User) -> None:
    code = (message.text or "").strip()

    try:
        async with sf() as session, session.begin():
            reward = await promos.redeem(
                session,
                user.id,
                code,
            )

    except GameError as exc:
        await show(
            message,
            f"❌ {exc.message}\n\nВведите другой промокод:",
            keyboards.promo_input(),
            visual=None,
        )
        return

    await show(
        message,
        "✅ <b>Промокод успешно активирован!</b>\n\n"
        f"Вам начислено: <b>{reward} монет</b>.\n"
        "Награда уже добавлена на ваш баланс.",
        keyboards.back_to_menu(),
        visual=None,
    )


@router.callback_query(MenuCb.filter(F.action == "daily_card"))
async def on_daily_card(query: CallbackQuery, sf, user: User) -> None:
    await query.answer()

    now = datetime.now(UTC)
    card = None
    cooldown_text = None
    unavailable_text = None

    async with sf() as session, session.begin():
        # Блокируем игрока, чтобы два нажатия одновременно
        # не могли выдать две карточки.
        await lock_user(session, user.id)

        # Ищем последнее получение ежедневной карты.
        last_claim = await session.scalar(
            select(RewardGrant.created_at)
            .where(
                RewardGrant.user_id == user.id,
                RewardGrant.source_key.like("daily_card:%"),
            )
            .order_by(RewardGrant.created_at.desc())
            .limit(1)
        )

        # Повторное получение доступно через 5 часов.
        if last_claim is not None:
            available_at = last_claim + timedelta(hours=5)

            if now < available_at:
                seconds = max(
                    1,
                    int((available_at - now).total_seconds() + 0.999),
                )
                hours, rest = divmod(seconds, 3600)
                minutes, seconds = divmod(rest, 60)

                cooldown_text = (
                    "🎁 <b>Ежедневный дроп пока недоступен.</b>\n\n"
                    "Следующая карта будет доступна через:\n"
                    f"<b>{hours} ч {minutes} мин {seconds} сек</b>"
                )

        if cooldown_text is None:
            rng = random.SystemRandom()

            # Вероятности ежедневного дропа.
            chances = {
                "common": 45,
                "rare": 40,
                "mythic": 13,
                "elite": 2,
            }

            point = rng.random() * 100
            selected_tier = None

            for tier, chance in chances.items():
                point -= chance

                if point < 0:
                    selected_tier = tier
                    break

            # Берём карточки выбранной редкости из каталога.
            available = await coinpacks.pool(session, selected_tier)

            if not available:
                unavailable_text = (
                    "Карточки этой редкости пока недоступны. "
                    "Попробуйте получить дроп позже."
                )
            else:
                template = rng.choice(available)

                # Отмечаем получение, чтобы повторное нажатие
                # не могло выдать вторую карту.
                key = f"daily_card:{int(now.timestamp() * 1_000_000)}"

                if await grant_once(
                    session,
                    user.id,
                    key,
                    {"tier": selected_tier},
                ):
                    card = await cards.add_card(
                        session,
                        user.id,
                        template.id,
                        source="daily_card",
                    )

    if cooldown_text is not None:
        await show(
            query,
            cooldown_text,
            keyboards.back_to_menu(),
            visual=None,
        )
        return

    if unavailable_text is not None:
        await show(
            query,
            unavailable_text,
            keyboards.back_to_menu(),
            visual=None,
        )
        return

    if card is None:
        await show(
            query,
            "Не удалось получить карту. Попробуйте ещё раз.",
            keyboards.back_to_menu(),
            visual=None,
        )
        return

    # Текстовое сообщение вместо картинки при открытии дропа.
    opening_message = await query.message.answer(
        "🎁 <b>ДРОП ОТКРЫВАЕТСЯ...</b>\n\n"
        "🔒 Проверяем содержимое дропа...\n\n"
        "Совсем скоро ты узнаешь, какая карточка тебе досталась!",
        parse_mode="HTML",
    )

    await asyncio.sleep(5)

    # Удаляем только временное сообщение об открытии.
    if opening_message is not None:
        try:
            await opening_message.delete()
        except Exception:
            pass

    # Показываем результат с изображением выпавшей карточки.
    result_text = (
        "🎁 <b>Ежедневный дроп открыт!</b>\n\n"
        f"{texts.card_line(card)}\n\n"
        "Карточка добавлена в вашу коллекцию.\n"
        "Следующий дроп можно получить через 5 часов."
    )

    await show(
        query,
        result_text,
        keyboards.back_to_menu(),
        visual="card",
        cards=[card],
    )


# Sections of the main menu: everything that is not played every day, one line on each button.
SECTIONS = {
    "play_more": (
        texts.icon("challenge", "⚔️")
        + "<b>Играть ещё</b>\n\n"
        + "• <b>Вызвать друга</b> — товарищеский матч по ссылке.\n"
        + "• <b>Путь в Зал славы</b> — карьера с наградами.\n"
        + "• <b>Турниры</b> — турниры RRHL Cards.\n"
        + "• <b>События</b> — всё, что идёт сейчас.\n"
        + "• <b>История матчей</b> — ваши последние игры.",
        keyboards.play_more,
    ),
    "tasks": (
        texts.icon("trophy", "🏆")
        + "<b>Задания</b>\n\n"
        + "• <b>Квесты</b> — на день, неделю и сезон: монеты и опыт Pass.\n"
        + "• <b>Ачивки</b> — награды за достижения.",
        keyboards.tasks_menu,
    ),
    "more": (
        texts.icon("help", "❓")
        + "<b>Ещё</b>\n\n"
        + "Профиль и обмены карточек.",
        keyboards.more_menu,
    ),
}


@router.callback_query(MenuCb.filter(F.action.in_(set(SECTIONS))))
async def on_section(query: CallbackQuery, callback_data: MenuCb) -> None:
    await query.answer()
    text, markup = SECTIONS[callback_data.action]
    await show(query, text, markup())


async def _friends(sf, user: User, bot_username: str):
    async with sf() as session:
        fresh = await session.get(User, user.id)
        view = await referrals.view(session, fresh or user, bot_username)
        heroes = await referrals.hero_cards(session)
    return texts.referral_text(view), keyboards.friends(view.link), heroes


@router.message(Command("give_aho"))
async def cmd_give_aho(message: Message, command: CommandObject, sf) -> None:
    """Only the contributor-card giver: /give_aho <telegram id>."""
    giver = message.from_user.id if message.from_user else 0
    if contrib.card_of(giver) is None:
        return
    try:
        async with sf() as session, session.begin():
            target, card = await contrib.give(session, giver, command.args or "")
    except GameError as exc:
        await message.answer(exc.message)
        return
    await message.answer(
        f"Готово: {texts.name(target)} получил {texts.card_line(card)} за участие в развитии бота."
    )
    gift = (
        texts.icon("cards", "🎁") + "<b>Подарок за участие в развитии бота</b>\n\n"
        f"{texts.card_line(card)}\nКарточка уже в вашей коллекции."
    )
    try:
        from aiogram.types import BufferedInputFile

        from hockey_bot.bot.rendering import render, rich_caption

        image = await render(gift, "card", [card])
        if image:
            await message.bot.send_photo(
                target.tg_id,
                BufferedInputFile(image, filename="card.jpg"),
                caption=rich_caption(gift)[0],
                parse_mode=rich_caption(gift)[1],
            )
        else:
            await message.bot.send_message(target.tg_id, gift)
    except Exception:
        await message.answer("Карточка выдана, но уведомить игрока не получилось.")


@router.message(Command("friends"))
async def cmd_friends(message: Message, sf, user: User, bot_username: str) -> None:
    text, markup, heroes = await _friends(sf, user, bot_username)
    await show(message, text, markup, visual="referral", cards=heroes)


@router.callback_query(MenuCb.filter(F.action == "friends"))
async def on_friends(query: CallbackQuery, sf, user: User, bot_username: str) -> None:
    await query.answer()
    text, markup, heroes = await _friends(sf, user, bot_username)
    await show(query, text, markup, visual="referral", cards=heroes)


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await show(message, texts.HELP, keyboards.back_to_menu(), visual="help")


@router.callback_query(MenuCb.filter(F.action == "help"))
async def on_help(query: CallbackQuery) -> None:
    await query.answer()
    await show(query, texts.HELP, keyboards.back_to_menu())


async def _profile_text(sf, user: User) -> str:
    async with sf() as session:
        fresh = await session.get(User, user.id)
        rank = await stats.rank_of(session, fresh)
        n_cards = await cards.count_cards(session, user.id)
        n_packs = sum(packs.left(p) for p in await packs.list_unopened(session, user.id))
        until = await plus.active_until(session, user.id, datetime.now(UTC))
        cups = await trophies.total(session, user.id)
        from hockey_bot.game import album

        shown = album.is_open(datetime.now(UTC))
        done, total = await album.summary(session, user.id) if shown else (0, 0)
    text = texts.profile_text(fresh, rank, n_cards, n_packs, cups)
    if shown:
        text += f"\nАльбом: <b>{done}</b> из {total} страниц"
    if until:
        text += f"\nRRHL+: активна до {texts._date(until)}"
    return text


async def _profile_kb(sf, user: User):
    async with sf() as session:
        fresh = await session.get(User, user.id)
    return keyboards.profile(fresh.race_notify if fresh else True)


@router.message(Command("profile"))
async def cmd_profile(message: Message, sf, user: User) -> None:
    kb = await _profile_kb(sf, user)
    await show(message, await _profile_text(sf, user), kb, visual="profile")


@router.callback_query(MenuCb.filter(F.action == "profile"))
async def on_profile(query: CallbackQuery, sf, user: User) -> None:
    await query.answer()
    kb = await _profile_kb(sf, user)
    await show(query, await _profile_text(sf, user), kb, visual="profile")


@router.callback_query(MenuCb.filter(F.action.in_({"race_toggle", "race_off"})))
async def on_race_notices(query: CallbackQuery, callback_data: MenuCb, sf, user: User) -> None:
    """«Уведомления о топе» in the profile; «Не присылать» under a notice."""
    from hockey_bot.game import dayrace

    async with sf() as session, session.begin():
        fresh = await session.get(User, user.id, with_for_update=True)
        if callback_data.action == "race_off":
            fresh.race_notify = False
            on = False
        else:
            on = await dayrace.toggle_notices(session, user.id)
    await query.answer(
        "Уведомления о топе дня включены" if on else "Больше не пришлём уведомления о топе дня"
    )
    if callback_data.action == "race_toggle":
        await show(query, await _profile_text(sf, user), keyboards.profile(on), visual="profile")


async def _day_top_text(sf, user: User) -> str:
    from hockey_bot.bot import dayrace as race_bot
    from hockey_bot.game import dayrace

    day = dayrace.day_of(datetime.now(UTC))
    async with sf() as session:
        rows = await dayrace.standings(session, day)
        me = await dayrace.place_of(session, day, user.id)
    return race_bot.board_text(day, rows, me)


@router.message(Command("daytop"))
async def cmd_day_top(message: Message, sf, user: User) -> None:
    await show(message, await _day_top_text(sf, user), keyboards.tops("top_day"), visual="list")


@router.callback_query(MenuCb.filter(F.action == "top_day"))
async def on_day_top(query: CallbackQuery, sf, user: User) -> None:
    await query.answer()
    await show(query, await _day_top_text(sf, user), keyboards.tops("top_day"), visual="list")


async def _top_text(sf, user: User) -> str:
    async with sf() as session:
        fresh = await session.get(User, user.id)
        rows = await stats.leaderboard(session, 10)
        rank = await stats.rank_of(session, fresh)
        cups = await trophies.total(session, user.id)
    return texts.leaderboard_text(rows, fresh, rank, cups)


@router.message(Command("top"))
async def cmd_top(message: Message, sf, user: User) -> None:
    await show(message, await _top_text(sf, user), keyboards.tops("top"), visual="top")


@router.callback_query(MenuCb.filter(F.action == "top"))
async def on_top(query: CallbackQuery, sf, user: User) -> None:
    await query.answer()
    await show(query, await _top_text(sf, user), keyboards.tops("top"), visual="top")


async def _career_top_text(sf, user: User) -> str:
    from hockey_bot.game import career

    async with sf() as session:
        fresh = await session.get(User, user.id)
        rows = await career.leaderboard(session, 10)
        place = await career.place(session, fresh)
    return texts.career_top_text(rows, fresh, place)


@router.callback_query(MenuCb.filter(F.action == "top_career"))
async def on_top_career(query: CallbackQuery, sf, user: User) -> None:
    from hockey_bot.game import career

    if not career.is_open():
        await query.answer("Скоро!", show_alert=True)
        return
    await query.answer()
    await show(query, await _career_top_text(sf, user), keyboards.tops("top_career"), visual="top")


async def _career(
    target,
    sf,
    user: User,
    claim: bool = False,
) -> None:
    from hockey_bot.game import career

    if not career.is_open():
        if isinstance(target, CallbackQuery):
            await target.answer("Скоро!", show_alert=True)
        else:
            await target.answer("Скоро!")
        return

    async with sf() as session, session.begin():
        fresh = await session.get(
            User,
            user.id,
            with_for_update=claim,
        )

        if claim:
            got, errors = await career.claim(session, fresh)
        else:
            got, errors = [], []

        view = await career.view(session, fresh)
        tiles = await career.exclusive_cards(session)

    if isinstance(target, CallbackQuery):
        if claim:
            if got and errors:
                answer = "Часть наград получена"
            elif got:
                answer = "Награды получены"
            elif errors:
                answer = "Не удалось выдать некоторые награды"
            else:
                answer = "Нечего забирать"

            await target.answer(answer)
        else:
            await target.answer()

    await show(
        target,
        texts.career_text(view, got, errors),
        keyboards.career(view.pending),
        visual="career",
        cards=tiles,
    )


@router.message(Command("career"))
async def cmd_career(message: Message, sf, user: User) -> None:
    await _career(message, sf, user)


@router.callback_query(MenuCb.filter(F.action == "career"))
async def on_career(query: CallbackQuery, sf, user: User) -> None:
    await _career(query, sf, user)


@router.callback_query(MenuCb.filter(F.action == "career_claim"))
async def on_career_claim(query: CallbackQuery, sf, user: User) -> None:
    await _career(query, sf, user, claim=True)


async def _history_text(sf, user: User) -> str:
    async with sf() as session:
        rows = await stats.history(session, user.id, 10)
    return texts.history_text(rows)


@router.message(Command("history"))
async def cmd_history(message: Message, sf, user: User) -> None:
    await show(message, await _history_text(sf, user), keyboards.back_to_menu(), visual="history")


@router.callback_query(MenuCb.filter(F.action == "history"))
async def on_history(query: CallbackQuery, sf, user: User) -> None:
    await query.answer()
    await show(query, await _history_text(sf, user), keyboards.back_to_menu(), visual="history")


async def _event_text(sf, user: User) -> str:
    async with sf() as session:
        event = await get_active_event(session)
        if event is None:
            return "Событие сейчас не проводится."
        view = await event_view(session, user.id, event)
        standings = await side_standings(session, event.code)
    return texts.event_text(view, user.side, standings)


@router.message(Command("event"))
async def cmd_event(message: Message, sf, user: User) -> None:
    await show(message, await _event_text(sf, user), keyboards.back_to_menu(), visual="event")


@router.callback_query(MenuCb.filter(F.action == "event"))
async def on_event(query: CallbackQuery, sf, user: User) -> None:
    await query.answer()
    await show(query, await _event_text(sf, user), keyboards.back_to_menu(), visual="event")


async def _ach(target, sf, user: User, cat: str | None = None, claim: bool = False) -> None:
    from hockey_bot.game import achievements

    if not achievements.is_open():
        if isinstance(target, CallbackQuery):
            await target.answer("Скоро!", show_alert=True)
        else:
            await target.answer("Скоро!")
        return
    async with sf() as session, session.begin():
        fresh = await session.get(User, user.id, with_for_update=claim)
        new = await achievements.check(session, fresh)
        got = await achievements.claim(session, fresh) if claim else []
        rows, _ = await achievements.view(session, user.id)
        waiting = sum(map(len, await achievements.pending(session, user.id)))
    if isinstance(target, CallbackQuery):
        await target.answer(("Награды получены" if got else "Нечего забирать") if claim else None)
    if cat:
        await show(
            target,
            texts.achievements_cat_text(rows, cat),
            keyboards.achievements_back(),
            visual=None,
        )
    else:
        await show(
            target,
            texts.achievements_text(rows, new, waiting, got),
            keyboards.achievements(waiting),
        )


@router.message(Command("ach"))
async def cmd_ach(message: Message, sf, user: User) -> None:
    await _ach(message, sf, user)


@router.callback_query(MenuCb.filter(F.action == "ach"))
async def on_ach(query: CallbackQuery, sf, user: User) -> None:
    await _ach(query, sf, user)


@router.callback_query(MenuCb.filter(F.action == "achclaim"))
async def on_ach_claim(query: CallbackQuery, sf, user: User) -> None:
    await _ach(query, sf, user, claim=True)


@router.callback_query(MenuCb.filter(F.action.startswith("ach_")))
async def on_ach_cat(query: CallbackQuery, callback_data: MenuCb, sf, user: User) -> None:
    cat = callback_data.action[4:]
    from hockey_bot.game.achievements import CATEGORIES

    if cat not in CATEGORIES:
        await query.answer()
        return
    await _ach(query, sf, user, cat)


async def _social(target, sf, user: User, note: str = "") -> None:
    from hockey_bot.game import social

    async with sf() as session:
        done = await social.claimed(session, user.id)
    await show(target, texts.social_text(done, note), keyboards.social(done), visual=None)


@router.message(Command("bonus"))
async def cmd_social(message: Message, sf, user: User) -> None:
    await _social(message, sf, user)


@router.callback_query(MenuCb.filter(F.action == "social"))
async def on_social(query: CallbackQuery, sf, user: User) -> None:
    await query.answer()
    await _social(query, sf, user)


@router.callback_query(MenuCb.filter(F.action == "social_check"))
async def on_social_check(query: CallbackQuery, sf, user: User) -> None:
    from hockey_bot.game import social

    got, missing = [], []
    for kind, (title, chat, _card) in social.active().items():
        try:
            member = await query.bot.get_chat_member(chat, user.tg_id)
            ok = member.status in social.MEMBER_STATUSES or bool(
                getattr(member, "is_member", False)
            )
        except Exception:
            ok = False
        if not ok:
            missing.append(title)
            continue
        async with sf() as session, session.begin():
            fresh = await session.get(User, user.id)
            card = await social.claim(session, fresh, kind)
        if card is not None:
            got.append(texts.card_line(card))
    if got:
        await query.answer("Карта в коллекции!")
    elif missing:
        await query.answer("Не вижу подписки: " + ", ".join(missing), show_alert=True)
    else:
        await query.answer("Всё уже получено.")
    note = ("Получено: " + "; ".join(got)) if got else ""
    await _social(query, sf, user, note)


async def _community(target, sf, user: User) -> None:
    from hockey_bot.game import community, economy

    now = datetime.now(UTC)
    if not community.is_visible(now):
        soon = f"Ивент чата начнётся {community.start(now) + community.MSK:%d.%m}."
        if isinstance(target, CallbackQuery):
            await target.answer(soon, show_alert=True)
        else:
            await target.answer(soon)
        return
    async with sf() as session:
        view = await community.view(session, user.tg_id, now)
    if isinstance(target, CallbackQuery):
        await target.answer()
    await show(
        target,
        texts.community_text(view, economy.SOCIAL_CARDS["chat"][1]),
        keyboards.community(),
        visual=None,
    )


@router.message(Command("community"))
async def cmd_community(message: Message, sf, user: User) -> None:
    await _community(message, sf, user)


@router.callback_query(MenuCb.filter(F.action == "community"))
async def on_community(query: CallbackQuery, sf, user: User) -> None:
    await _community(query, sf, user)
