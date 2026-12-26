"""Inline keyboards (Russian UI)."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from hockey_bot.bot.callbacks import (
    CardCb,
    CardsCb,
    ChallengeCb,
    CrCb,
    MenuCb,
    PackCb,
    PickCb,
    PreseasonCb,
    RemoveSlotCb,
    PredCb,
    ShopCb,
    SideCb,
    SlotCb,
    TacticCb,
    TradeCb,
)
from hockey_bot.game import economy
from hockey_bot.game.cards import OwnedCard
from hockey_bot.sim.types import SLOTS

TACTIC_LABELS = {"pressure": "Давление", "balance": "Баланс", "defense": "Оборона"}
TACTIC_CODES = {"p": "pressure", "b": "balance", "d": "defense"}


def _btn(text: str, cb, icon: str | None = None, style: str | None = None):
    """Inline button; `icon` is a key of data/ui_emoji.json, `style` primary|success|danger."""
    return InlineKeyboardButton(
        text=text, callback_data=cb.pack(), icon_custom_emoji_id=ui_emoji(icon), style=style
    )


def _social_on() -> bool:
    from hockey_bot.game import social

    return bool(social.active())


def _pos(position: str) -> str:
    """Icon key of a card position (goalie mask / defence shield / forward)."""
    from hockey_bot.bot.texts import pos_key

    return pos_key(position)


def _steampunk_btn(now) -> list:
    from hockey_bot.game import steampunk as sp

    if not sp.is_visible(now):
        return []
    return [
        _btn("Стимпанк", MenuCb(action="sp"), "event", "success" if sp.is_active(now) else None)
    ]


def _event_buttons(now, include_season: bool = True) -> list:
    """Buttons of the events running now, the most important first: Halloween (the main
    event: its button is the one on the main menu), the hunt, the chat event, Steampunk (the
    main event from 16.11, so before Salavat), Salavat, then the season NHL vs KHL event."""
    from hockey_bot.game import community, halloween, hunt

    found = []
    from hockey_bot.game import elite, neon, trick

    neon_btn = (
        [
            _btn(
                "Neon Coast",
                MenuCb(action="neon"),
                "event",
                "success" if neon.is_active(now) else None,
            )
        ]
        if neon.is_open(now)
        else []
    )
    # «Neon Coast» is the main menu button until Steampunk starts (16.11), then right after it
    neon_first = now < datetime.fromisoformat(economy.SP_START)
    if neon_first:
        found += neon_btn
    if elite.is_open(now):  # «Элита RRHL Cards» takes the main menu button for its 72 hours
        found.append(
            _btn(
                "Элита RRHL Cards",
                MenuCb(action="elite"),
                "event",
                "success" if elite.is_active(now) else None,
            )
        )
    if trick.is_active(now):  # the day of «Trick or Treating» takes the main menu button
        found.append(_btn("Trick or Treating", MenuCb(action="trick"), "gift", "success"))
    if halloween.bundle_state(now) != "soon" and now < halloween.END + timedelta(days=3):
        found.append(
            _btn(
                "Хэллоуин",
                MenuCb(action="hw"),
                "event",
                "success" if halloween.is_active(now) else None,
            )
        )
    if hunt.is_visible(now):
        found.append(
            _btn(
                "Охота за элитой",
                MenuCb(action="hunt"),
                "trophy",
                "success" if hunt.is_active(now) else None,
            )
        )
    if community.is_visible(now):
        found.append(
            _btn(
                "Ивент чата",
                MenuCb(action="community"),
                "challenge",
                "success" if community.is_active(now) else None,
            )
        )
    found += _steampunk_btn(now)
    if not neon_first:
        found += neon_btn
    found += _bashkortostan_btn(now)
    from hockey_bot.game import make

    if make.is_open(make.current(now), now):  # a design contest takes works
        found.append(_btn("RRHL MAKE", MenuCb(action="make"), "cards"))
    # an event that is running beats one that only shows its results
    found.sort(key=lambda b: b.style != "success")
    if include_season:
        found.append(_btn("NHL vs KHL", MenuCb(action="event"), "event"))
    return found


def main_menu() -> InlineKeyboardMarkup:
    """Main menu without tutorial, NHL vs KHL and extra-play shortcuts."""
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    events = _event_buttons(now, include_season=False)
    event = (
        events[0].model_copy(update={"style": events[0].style or "primary"})
        if events
        else None
    )

    rows = [
        [_btn("🎁Получить карту", MenuCb(action="daily_card"), "gift", "primary")],
        [_btn("⚔️Найти соперника", MenuCb(action="play"), "play", "success")],
        [
            _btn("📄Состав", MenuCb(action="lineup"), "lineup"),
            _btn("💎Коллекция", CardsCb(page=0), "cards"),
        ],
        [
            _btn("❗Задания", MenuCb(action="tasks"), "trophy"),
            _btn("🏪Магазин", MenuCb(action="packs"), "shop"),
        ],
        [_btn("🏒 Предикты", MenuCb(action="predict"), "event", "success")],
        *([[event]] if event is not None else []),
       [_btn("📊Рейтинги", MenuCb(action="top"), "top", "success")],
[
    _btn("👤Профиль", MenuCb(action="profile"), "profile"),
    _btn("💱Обмены", MenuCb(action="trades"), "cards"),
],
        [_btn("🎟️ Промокоды", MenuCb(action="promos"), "gift", "primary")],
    ]

    return InlineKeyboardMarkup(inline_keyboard=rows)

def play_more() -> InlineKeyboardMarkup:
    """«Играть ещё»: other ways to play, every event running now, the match history."""
    from datetime import UTC, datetime

    from hockey_bot.game import career

    now = datetime.now(UTC)
    rows = [
        [_btn("Вызвать друга", MenuCb(action="challenge"), "challenge")],
        *(
            [[_btn("Путь в Зал славы", MenuCb(action="career"), "trophy", "primary")]]
            if career.is_open(now)
            else []
        ),
        [_btn("Турниры", CrCb(action="tlist"), "challenge", "success")],
    ]
    from hockey_bot.game import clans

    if clans.is_open(now):
        rows.append([_btn("Кланы", MenuCb(action="clan"), "challenge", "primary")])
    rows += [[b] for b in _event_buttons(now)]  # event names are long: one per row
    rows += [
        [_btn("История матчей", MenuCb(action="history"), "history")],
        [_btn("Меню", MenuCb(action="main"))],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _album_open() -> bool:
    from hockey_bot.game import album

    return album.is_open(datetime.now(UTC))


def tasks_menu() -> InlineKeyboardMarkup:
    """«Задания»: quests, squad building challenges, achievements (after the road opens)."""
    from hockey_bot.game import achievements

    rows = [
        [_btn("Квесты", MenuCb(action="quests"), "trophy")],
        *([[_btn("Альбом", MenuCb(action="album"), "cards")]] if _album_open() else []),
        *([[_btn("Ачивки", MenuCb(action="ach"), "trophy")]] if achievements.is_open() else []),
        [_btn("Меню", MenuCb(action="main"))],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def more_menu() -> InlineKeyboardMarkup:
    """«Ещё»: profile and card trades."""
    rows = [
        [
            _btn("Профиль", MenuCb(action="profile"), "profile"),
            _btn("Обмены", MenuCb(action="trades"), "cards"),
        ],
        [_btn("Меню", MenuCb(action="main"))],
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


TUTORIAL_GO = {
    "match": ("Найти соперника", "play", "play"),
    "gift": ("Открыть магазин", "packs", "packs"),
    "lineup": ("Открыть состав", "lineup", "lineup"),
    "sbc": ("Открыть сборки", "sbc", "cards"),
}


def tutorial(view) -> InlineKeyboardMarkup:
    """The current step: claim its reward or go where it is done; skip; menu."""
    rows = []
    if view is not None and not view.finished:
        if view.done:
            rows.append([_btn("Забрать награду", MenuCb(action="tut_claim"), "gift", "success")])
        elif view.code == "upgrade":
            rows.append([_btn("Открыть коллекцию", CardsCb(page=0), "cards", "primary")])
        else:
            label, action, icon = TUTORIAL_GO[view.code]
            rows.append([_btn(label, MenuCb(action=action), icon, "primary")])
        rows.append(
            [
                _btn("Пропустить обучение", MenuCb(action="tut_skip")),
                _btn("Меню", MenuCb(action="main")),
            ]
        )
    else:
        rows.append([_btn("Меню", MenuCb(action="main"))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def promo_success(first_match: bool) -> InlineKeyboardMarkup:
    """After a promo card: straight to a match, the line, the menu."""
    play = "Сыграть первый матч" if first_match else "Найти соперника"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn(play, MenuCb(action="play"), "play", "success")],
            [
                _btn("Состав", MenuCb(action="lineup"), "lineup"),
                _btn("Меню", MenuCb(action="main")),
            ],
        ]
    )


def halloween(active: bool, chest_ready: bool, bundle: str = "over") -> InlineKeyboardMarkup:
    rows = []
    if bundle == "on":
        rows.append(
            [
                _btn(
                    f"Набор Хэллоуина · {economy.HW_BUNDLE_PRICE_RUB} ₽",
                    MenuCb(action="hw_bundle" if economy.PAYMENTS_ON else "offer_hw_bundle"),
                    "plus",
                    "primary",
                )
            ]
        )
    from hockey_bot.game import trick

    if trick.is_visible(datetime.now(UTC)):
        rows.append([_btn("Trick or Treating", MenuCb(action="trick"), "gift", "success")])
    if active:
        rows.append([_btn("Бой с боссом", MenuCb(action="hw_fight"), "play", "success")])
        if chest_ready:
            rows.append([_btn("Открыть сундук", MenuCb(action="hw_chest"), "packs", "primary")])
        rows.append([_btn("Рейтинг урона", MenuCb(action="hw_top"), "top")])
    rows.append([_btn("Обновить", MenuCb(action="hw")), _btn("Меню", MenuCb(action="main"))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def trick(view) -> InlineKeyboardMarkup:
    rows = []
    if view.active and view.pending:
        title = "Дом с привидениями: матч" if view.pending == "haunted" else "Матч с призраками"
        rows.append([_btn(title, MenuCb(action="trick_fight"), "play", "success")])
    elif view.active:
        rows.append(
            [
                _btn(
                    f"Постучаться · стуков {view.knocks}",
                    MenuCb(action="trick_knock"),
                    "gift",
                    "success",
                )
            ]
        )
        if view.knocks <= 0:
            rows.append([_btn("Найти соперника", MenuCb(action="play"), "play", "primary")])
    rows.append([_btn("Топ по конфетам", MenuCb(action="trick_top"), "top")])
    rows.append(
        [_btn("Хэллоуин", MenuCb(action="hw"), "event"), _btn("Меню", MenuCb(action="main"))]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def trick_back() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn("Trick or Treating", MenuCb(action="trick"), "event"),
                _btn("Меню", MenuCb(action="main")),
            ]
        ]
    )


DOC_TITLES = {"terms": "Соглашение", "privacy": "Конфиденциальность", "prices": "Цены"}
DOC_PAGES = {"terms": "agreement", "privacy": "privacy", "prices": "prices"}


def documents(public_url: str = "", current: str | None = None) -> InlineKeyboardMarkup:
    """Documents in the chat, plus web versions when the site address is configured."""
    rows = [
        [
            _btn(title, MenuCb(action=f"doc_{key}"))
            for key, title in DOC_TITLES.items()
            if key != current
        ]
    ]
    if public_url:
        base = public_url.rstrip("/")
        page = DOC_PAGES.get(current or "", "")
        rows.append([InlineKeyboardButton(text="Открыть на сайте", url=f"{base}/{page}")])
    rows.append([_btn("Поддержка", MenuCb(action="support")), _btn("Меню", MenuCb(action="main"))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def support_cancel() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_btn("Отмена", MenuCb(action="support_cancel"))]])


def ui_emoji(name: str | None) -> str | None:
    from hockey_bot.game.realsources import ui_emoji_id

    return ui_emoji_id(name) if name else None


def club_emoji(league: str, code: str) -> str | None:
    from hockey_bot.game.realsources import club_emoji_id

    return club_emoji_id(league, code)


def predictions(rows, page: int, pages: int) -> InlineKeyboardMarkup:
    """Two buttons per real game (home | away) with club logos as custom emoji."""
    kb = InlineKeyboardBuilder()
    for match, pick in rows:
        buttons = []
        for side, code, name in (
            ("home", match.home_code, match.home_name),
            ("away", match.away_code, match.away_name),
        ):
            buttons.append(
                InlineKeyboardButton(
                    text=name,
                    callback_data=PredCb(
                        action="pick", match_id=match.id, pick=side, page=page
                    ).pack(),
                    # the picked team shows our premium check instead of its logo
                    icon_custom_emoji_id=(
                        ui_emoji("check") if pick == side else club_emoji(match.league, code)
                    ),
                )
            )
        vs = InlineKeyboardButton(
            text="\u200b" if ui_emoji("vs") else "VS",  # icon-only: premium «VS»
            callback_data=PredCb(action="vs", match_id=match.id, page=page).pack(),
            icon_custom_emoji_id=ui_emoji("vs"),
        )
        kb.row(buttons[0], vs, buttons[1])
    nav = []
    if page > 0:
        nav.append(_btn("Назад", PredCb(action="page", page=page - 1)))
    if page + 1 < pages:
        nav.append(_btn("Дальше", PredCb(action="page", page=page + 1)))
    if nav:
        kb.row(*nav)
    kb.row(_btn("Меню", MenuCb(action="main")))
    return kb.as_markup()


def nhl_pass(is_plus: bool, pending: int = 0, forge: bool = False) -> InlineKeyboardMarkup:
    rows = _claim_btn(pending, "pass_claim") if pending else []
    if forge:  # the season shop of a season with runes
        rows.append([_btn("Кузня · руны сезона", MenuCb(action="forge"), "gift", "success")])
    rows += (
        []
        if is_plus
        else [
            [
                _btn(
                    f"RRHL Pass+ · {economy.PASS_PLUS_PRICE_RUB} ₽",
                    MenuCb(action="offer_pass_plus"),
                    "pass",
                    "primary",
                )
            ],
            *(
                [
                    [
                        _btn(
                            f"Pass+ «Рывок» +{economy.PASS_BOOST_LEVELS} уровней · "
                            f"{economy.PASS_BOOST_PRICE_RUB} ₽",
                            MenuCb(action="offer_pass_boost"),
                            "pass",
                        )
                    ]
                ]
                if forge
                else []
            ),
            [_btn("Или с подпиской RRHL+", ShopCb(action="plus"), "plus")],
        ]
    )
    rows.append([_btn("Меню", MenuCb(action="main"))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def nhl_plus(active: bool) -> InlineKeyboardMarkup:
    rows = []
    if not active:
        rows.append(
            [
                _btn(
                    f"Оформить за {economy.PLUS_PRICE_RUB} ₽ — доступно позже",
                    ShopCb(action="plus_buy"),
                    "plus",
                    "primary",
                )
            ]
        )
    rows.append([_btn("RRHL Pass", ShopCb(action="pass")), _btn("Меню", MenuCb(action="main"))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def launch() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[_btn("Обновить отсчёт", MenuCb(action="main"), "history")]]
    )


def profile(race_notify: bool) -> InlineKeyboardMarkup:
    state = "вкл" if race_notify else "выкл"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn(f"Уведомления о топе: {state}", MenuCb(action="race_toggle"))],
            [_btn("Меню", MenuCb(action="main"))],
        ]
    )


def back_to_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_btn("Меню", MenuCb(action="main"))]])

def promo_input() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("Отмена", MenuCb(action="promo_cancel"))],
        ]
    )

def choose_side(token: str = "") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn("Играть за НХЛ", SideCb(side="NHL", token=token)),
                _btn("Играть за КХЛ", SideCb(side="KHL", token=token)),
            ]
        ]
    )


def searching() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[_btn("Отменить поиск", MenuCb(action="cancel_queue"))]]
    )


CLAIM_BUTTONS = {
    "pass": ("Забрать: Пасс", "pass"),
    "career": ("Забрать: Путь", "career"),
    "ach": ("Забрать: Ачивки", "ach"),
}


def claim_row(claims) -> list:
    """Green buttons to the screens where rewards wait for «Забрать»."""
    return [
        _btn(CLAIM_BUTTONS[c][0], MenuCb(action=CLAIM_BUTTONS[c][1]), "packs", "success")
        for c in claims
        if c in CLAIM_BUTTONS
    ]


def after_match(claims=(), tournament_id: int | None = None) -> InlineKeyboardMarkup:
    rows = [[_btn("Ещё матч", MenuCb(action="play")), _btn("Меню", MenuCb(action="main"))]]
    if tournament_id is not None:  # a tournament match: back to its bracket, not a new search
        from hockey_bot.bot.callbacks import CrCb

        rows = [
            [_btn("Сетка турнира", CrCb(action="tbr", ref=tournament_id), "challenge", "primary")],
            [
                _btn("Турнир", CrCb(action="t", ref=tournament_id)),
                _btn("Меню", MenuCb(action="main")),
            ],
        ]
    if claim_row(claims):
        rows.insert(0, claim_row(claims))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def claims_notice(claims) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[claim_row(claims)])


def _claim_btn(count: int, action: str) -> list:
    return [[_btn(f"Забрать награды · {count}", MenuCb(action=action), "packs", "success")]]


def tactics(
    match_id: int, stage: int, side: str = "", ability: str | None = None
) -> InlineKeyboardMarkup:
    """Button order changes every segment, so tapping fixed screen spots does not work.
    `ability`: a HYPER ability the side can still switch on (once per match)."""
    import random

    items = list(TACTIC_CODES.items())
    random.Random(f"{match_id}:{stage}:{side}").shuffle(items)
    rows = [
        [
            _btn(TACTIC_LABELS[name], TacticCb(match_id=match_id, stage=stage, tactic=code))
            for code, name in items
        ]
    ]
    if ability:
        rows.append(
            [
                _btn(
                    f"HYPER: {economy.ability_title(ability)} · на этот период",
                    TacticCb(match_id=match_id, stage=stage, tactic="x"),
                    "challenge",
                    "primary",
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def human_check(url: str) -> InlineKeyboardMarkup:
    from aiogram.types import WebAppInfo

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Пройти проверку 🏒", web_app=WebAppInfo(url=url))],
        ]
    )


def lineup(lineup_cards: dict[str, OwnedCard]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for slot in SLOTS:
        card = lineup_cards.get(slot)
        label = f"{slot}: {card.short_name} {card.ovr}" if card else f"{slot}: — пусто —"
        kb.row(_btn(f"{label}", SlotCb(slot=slot, page=0), _pos(slot)))
    kb.row(_btn("Меню", MenuCb(action="main")))
    return kb.as_markup()


def slot_candidates(
    slot: str, cards: list[OwnedCard], page: int, total: int, per_page: int, current_id: int | None
) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()

    if current_id is not None:
        kb.row(
            _btn(
                "Снять с позиции",
                RemoveSlotCb(slot=slot, card_id=current_id),
                _pos(slot),
                "danger",
            )
        )

    for card in cards:
        mark = "В составе · " if card.id == current_id else ""
        kb.row(
            _btn(
                f"{mark}{card.short_name} · {card.position} · {card.ovr} · {card.collection_name}",
                PickCb(slot=slot, card_id=card.id),
                _pos(card.position),
            )
        )

    nav = []
    if page > 0:
        nav.append(_btn("Назад", SlotCb(slot=slot, page=page - 1)))
    if (page + 1) * per_page < total:
        nav.append(_btn("Далее", SlotCb(slot=slot, page=page + 1)))
    if nav:
        kb.row(*nav)

    kb.row(_btn("К составу", MenuCb(action="lineup")))
    return kb.as_markup()


def cards_page(
    cards: list[OwnedCard],
    page: int,
    total: int,
    per_page: int,
) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()

    for card in cards:
        if card.lineup_slot is not None:
            label = (
                f"⭐ В СОСТАВЕ · {card.lineup_slot} · "
                f"{card.position} {card.short_name} · {card.ovr}"
            )
        else:
            label = (
                f"{card.position} {card.short_name} · "
                f"{card.ovr} · {card.collection_name}"
            )

        kb.row(
            _btn(
                label,
                CardCb(
                    card_id=card.id,
                    action="view",
                ),
                _pos(card.position),
            )
        )

    nav = []

    if page > 0:
        nav.append(
            _btn(
                "Назад",
                CardsCb(page=page - 1),
            )
        )

    if (page + 1) * per_page < total:
        nav.append(
            _btn(
                "Далее",
                CardsCb(page=page + 1),
            )
        )

    if nav:
        kb.row(*nav)

    kb.row(
        _btn(
            "Продать все повторки",
            MenuCb(action="sell_duplicates"),
            "coins",
            "danger",
        )
    )

    kb.row(
        _btn(
            "Меню",
            MenuCb(action="main"),
        )
    )

    return kb.as_markup()


def card_actions(
    card: OwnedCard,
    in_lineup: bool,
    can_trade: bool = False,
) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()

    if can_trade:
        kb.row(
            _btn(
                "Обменять",
                MenuCb(action="trades"),
                "cards",
                "primary",
            )
        )

    spec = economy.HYPER_CARDS.get(card.template_id)

    if spec and card.level == economy.HYPER_MAX_LEVEL:
        kb.row(
            _btn(
                f"HYPER за {spec['price']} монет",
                CardCb(
                    card_id=card.id,
                    action="hyper",
                    level=card.level,
                ),
                "challenge",
                "primary",
            )
        )

    if (
        card.level < economy.MAX_LEVEL
        and not card.is_hyper
        and not card.is_live
        and card.position != "G"
        and card.ovr < 80
    ):
        from hockey_bot.game.cards import upgrade_cost

        cost = upgrade_cost(card.level)
        need = economy.UPGRADE_XP[card.level]

        label = (
            f"Улучшить до +{card.level + 1} за {cost} монет"
            if card.xp >= need
            else (
                f"До +{card.level + 1}: "
                f"опыт {card.xp}/{need}, {cost} монет"
            )
        )

        kb.row(
            _btn(
                label,
                CardCb(
                    card_id=card.id,
                    action="upg",
                    level=card.level,
                ),
            )
        )

    if card.collection == "default":
        price = economy.quick_sell_price(
            card.base_ovr,
            card.level,
        )

        if price > 0:
            kb.row(
                _btn(
                    f"Продать за {price} монет",
                    CardCb(
                        card_id=card.id,
                        action="sell",
                    ),
                )
            )

        reward = economy.craft_coin_reward(card.ovr)

        if reward > 0:
            kb.row(
                _btn(
                    f"Обменять на {reward} крафт-коинов",
                    CardCb(
                        card_id=card.id,
                        action="craft",
                    ),
                )
            )

    from hockey_bot.game import career

    bottom = [
        _btn(
            "Коллекция",
            CardsCb(page=0),
        ),
        _btn(
            "Состав",
            MenuCb(action="lineup"),
        ),
    ]

    if career.is_open():
        bottom.insert(
            0,
            _btn(
                "Топ по карте",
                CardCb(
                    card_id=card.id,
                    action="top",
                ),
                "top",
            ),
        )

    kb.row(*bottom)

    return kb.as_markup()


def confirm_sell(card: OwnedCard) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn("Да, продать", CardCb(card_id=card.id, action="sellok")),
                _btn("Нет", CardCb(card_id=card.id, action="view")),
            ]
        ]
    )

def confirm_craft_exchange(card: OwnedCard, reward: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn("Да, обменять", CardCb(card_id=card.id, action="craftok")),
                _btn("Нет", CardCb(card_id=card.id, action="view")),
            ]
        ]
    )

def packs(
    unopened: list[tuple[int, str]], can_buy: bool, cap_hit: str = "over"
) -> InlineKeyboardMarkup:
    """The shop: choices waiting to be used, then cards to choose bought for coins."""
    from hockey_bot.bot.callbacks import ChooseCb

    kb = InlineKeyboardBuilder()
    if can_buy:
        # one-time keys: a double press never charges twice
        for kind, price in economy.SHOP_PRICES.items():
            kb.row(
                _btn(
                    f"{economy.PICKS[kind][0]} · {_sale_price(price)} монет",
                    PackCb(action="confirm", key=secrets.token_hex(6), kind=kind),
                )
            )
        if cap_hit == "on":
            kb.row(
                _btn(
                    f"Карта Cap Hit на выбор · {economy.CAP_HIT_PACK_PRICE_RUB} ₽ · доступно позже",
                    PackCb(action="caphit"),
                    "plus",
                    "success",
                )
            )
        elif cap_hit == "soon":
            kb.row(_btn("Карта Cap Hit на выбор · с 19 октября", PackCb(action="caphit"), "plus"))
    kb.row(_btn("Меню", MenuCb(action="main")))
    return kb.as_markup()


def choose(
    pack_id: int, slot: str, page: int, pages: int, rows, filters_on: bool = True
) -> InlineKeyboardMarkup:
    """rows: (index in the filtered list, hash, label). Position filter, cards, pages."""
    from hockey_bot.bot.callbacks import ChooseCb

    kb = InlineKeyboardBuilder()
    filters = [("", "Все"), ("LW", "LW"), ("C", "C"), ("RW", "RW"), ("LD", "LD"), ("RD", "RD")]
    filters.append(("G", "G"))
    buttons = [
        _btn(("· " if s == slot else "") + name, ChooseCb(action="list", pid=pack_id, slot=s))
        for s, name in filters
    ]
    if filters_on:
        kb.row(*buttons[:4])
        kb.row(*buttons[4:])
    for idx, h, label in rows:
        kb.row(
            _btn(label, ChooseCb(action="view", pid=pack_id, slot=slot, page=page, idx=idx, h=h))
        )
    nav = []
    if page > 0:
        nav.append(_btn("‹", ChooseCb(action="list", pid=pack_id, slot=slot, page=page - 1)))
    if page + 1 < pages:
        nav.append(_btn("›", ChooseCb(action="list", pid=pack_id, slot=slot, page=page + 1)))
    if nav:
        kb.row(*nav)
    kb.row(_btn("Магазин", MenuCb(action="packs"), "packs"))
    return kb.as_markup()


def choose_card(pack_id: int, slot: str, page: int, idx: int, h: str) -> InlineKeyboardMarkup:
    from hockey_bot.bot.callbacks import ChooseCb

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn(
                    "Взять эту карту",
                    ChooseCb(action="take", pid=pack_id, slot=slot, page=page, idx=idx, h=h),
                    "cards",
                    "success",
                )
            ],
            [_btn("Назад", ChooseCb(action="list", pid=pack_id, slot=slot, page=page))],
        ]
    )


def social(done: set[str], menu: bool = True) -> InlineKeyboardMarkup:
    """Links to our channel and chat + «Я подписался» (checks both and gives the cards)."""
    from hockey_bot.game import social as soc

    links = [
        InlineKeyboardButton(text=("✓ " if kind in done else "") + title, url=soc.link(chat))
        for kind, (title, chat, _card) in soc.active().items()
    ]
    rows = [links]
    if len(done) < len(soc.active()):
        rows.append([_btn("Я подписался", MenuCb(action="social_check"), "cards", "success")])
    if menu:
        rows.append([_btn("Меню", MenuCb(action="main"))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def friends(link: str) -> InlineKeyboardMarkup:
    share = (
        "https://t.me/share/url?url="
        + quote(link)
        + "&text="
        + quote("Залетай в RRHL Cards — хоккейные карточки и матчи против тренеров!")
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Отправить приглашение", url=share)],
            *(
                [[_btn("Наши соцсети", MenuCb(action="social"), "challenge")]]
                if _social_on()
                else []
            ),
            [_btn("Меню", MenuCb(action="main"))],
        ]
    )


def trades_list(rows: list) -> InlineKeyboardMarkup:
    labels = {
        "answer": "ответьте на приглашение",
        "confirm": "ждёт вашего подтверждения",
        "room": "идёт обмен",
        "waiting": "ждём ответа",
    }
    kb = InlineKeyboardBuilder()
    kb.row(_btn("Ссылка для обмена", TradeCb(action="link"), "challenge", "success"))
    kb.row(_btn("Новый обмен по ID", TradeCb(action="new"), "cards"))
    for r in rows[:8]:
        kb.row(
            _btn(
                f"{r.partner} · {r.mine}↔{r.theirs} · {labels[r.state]}",
                TradeCb(action="open", trade_id=r.trade_id),
            )
        )
    kb.row(_btn("Меню", MenuCb(action="main")))
    return kb.as_markup()


def trade_back() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("К обменам", MenuCb(action="trades")), _btn("Меню", MenuCb(action="main"))]
        ]
    )


def trade_invite(trade_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn("Принять", TradeCb(action="accept", trade_id=trade_id), style="success"),
                _btn("Отказаться", TradeCb(action="close", trade_id=trade_id), style="danger"),
            ],
            [_btn("К обменам", MenuCb(action="trades"))],
        ]
    )


def trade_waiting(trade_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn(
                    "Отменить приглашение",
                    TradeCb(action="close", trade_id=trade_id),
                    style="danger",
                )
            ],
            [_btn("К обменам", MenuCb(action="trades"))],
        ]
    )


def trade_room(
    trade_id: int,
    cards: list,
    chosen: set[int],
    my_ready: bool,
    chatting: bool,
    version: int = 0,
    my_coins: int = 0,
    page: int = 0,
) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()

    if my_ready:
        kb.row(
            _btn(
                "Снять подтверждение",
                TradeCb(action="unready", trade_id=trade_id),
            )
        )
    else:
        kb.row(
            _btn(
                "Подтвердить обмен",
                TradeCb(
                    action="ready",
                    trade_id=trade_id,
                    card_id=version,
                ),
                style="success",
            )
        )

    ordered = sorted(
        cards,
        key=lambda c: (-c.ovr, c.last_name, c.id),
    )

    cards_per_page = 10
    total_pages = max(
        1,
        (len(ordered) + cards_per_page - 1) // cards_per_page,
    )

    page = max(0, min(page, total_pages - 1))

    start = page * cards_per_page
    end = start + cards_per_page

    for card in ordered[start:end]:
        mark = "✓ " if card.id in chosen else "+ "

        card_button = _btn(
            f"{mark}{card.short_name} · {card.position} · OVR {card.ovr}",
            TradeCb(
                action="give",
                trade_id=trade_id,
                card_id=card.id,
            ),
            _pos(card.position),
        )

        if card.id in chosen:
            kb.row(
                card_button,
                _btn(
                    "Убрать",
                    TradeCb(
                        action="remove",
                        trade_id=trade_id,
                        card_id=card.id,
                    ),
                    style="danger",
                ),
            )
        else:
            kb.row(card_button)

    if total_pages > 1:
        navigation = []

        if page > 0:
            navigation.append(
                _btn(
                    "◀ Назад",
                    TradeCb(
                        action="page",
                        trade_id=trade_id,
                        page=page - 1,
                    ),
                )
            )

        navigation.append(
            _btn(
                f"{page + 1}/{total_pages}",
                TradeCb(
                    action="page",
                    trade_id=trade_id,
                    page=page,
                ),
            )
        )

        if page < total_pages - 1:
            navigation.append(
                _btn(
                    "Вперёд ▶",
                    TradeCb(
                        action="page",
                        trade_id=trade_id,
                        page=page + 1,
                    ),
                )
            )

        kb.row(*navigation)

    kb.row(
        _btn(
            "Указать сумму монет",
            TradeCb(
                action="coins_input",
                trade_id=trade_id,
            ),
        )
    )

    if my_coins:
        kb.row(
            _btn(
                "Убрать монеты",
                TradeCb(
                    action="coins",
                    trade_id=trade_id,
                ),
                style="danger",
            )
        )

    kb.row(
        _btn("Выйти из чата", TradeCb(action="unchat", trade_id=trade_id))
        if chatting
        else _btn(
            "Написать в чат",
            TradeCb(action="chat", trade_id=trade_id),
            "challenge",
        )
    )

    kb.row(
        _btn(
            "Закрыть обмен",
            TradeCb(action="close", trade_id=trade_id),
            style="danger",
        ),
        _btn("К обменам", MenuCb(action="trades")),
    )

    return kb.as_markup()


def trade_chat_reply(trade_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn("Ответить", TradeCb(action="chat", trade_id=trade_id), "challenge"),
                _btn("Открыть обмен", TradeCb(action="open", trade_id=trade_id)),
            ]
        ]
    )


def trade_chat_sent(trade_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn("Открыть обмен", TradeCb(action="open", trade_id=trade_id)),
                _btn("Выйти из чата", TradeCb(action="unchat", trade_id=trade_id)),
            ]
        ]
    )


def challenge_share(link: str) -> InlineKeyboardMarkup:
    share = (
        "https://t.me/share/url?url="
        + quote(link)
        + "&text="
        + quote("Вызываю тебя на хоккейный матч!")
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Отправить другу", url=share)],
            [_btn("Меню", MenuCb(action="main"))],
        ]
    )


def accept_challenge(token: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("Принять вызов", ChallengeCb(token=token), "challenge", "success")],
            [_btn("Меню", MenuCb(action="main"))],
        ]
    )


def trade_share(link: str) -> InlineKeyboardMarkup:
    share = (
        "https://t.me/share/url?url="
        + quote(link)
        + "&text="
        + quote("Давай поменяемся карточками в RRHL Cards!")
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Отправить другу", url=share)],
            [_btn("К обменам", MenuCb(action="trades")), _btn("Меню", MenuCb(action="main"))],
        ]
    )


def tops(active: str) -> InlineKeyboardMarkup:
    from hockey_bot.game import career

    if not career.is_open():
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    _btn(("• " if a == active else "") + t, MenuCb(action=a))
                    for a, t in (("top", "Очки карт"), ("top_day", "Топ дня"))
                ],
                [_btn("Меню", MenuCb(action="main"))],
            ]
        )
    tabs = [("top", "Очки карт"), ("top_day", "Топ дня"), ("top_career", "Карьера")]
    return InlineKeyboardMarkup(
        inline_keyboard=[
    [_btn(("• " if a == active else "") + t, MenuCb(action=a)) for a, t in tabs],
    [_btn("Меню", MenuCb(action="main"))],
]
    )


def career(pending: int = 0) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            *(_claim_btn(pending, "career_claim") if pending else []),
            [_btn("Рейтинг карьеры", MenuCb(action="top_career"), "top")],
            [
                _btn("Состав", MenuCb(action="lineup"), "lineup"),
                _btn("Меню", MenuCb(action="main")),
            ],
        ]
    )


def achievements(pending: int = 0) -> InlineKeyboardMarkup:
    from hockey_bot.game.achievements import CATEGORIES

    items = [_btn(t, MenuCb(action=f"ach_{c}")) for c, t in CATEGORIES.items()]
    return InlineKeyboardMarkup(
        inline_keyboard=[
            *(_claim_btn(pending, "achclaim") if pending else []),
            items[0:2],
            items[2:4],
            items[4:6],
            [_btn("Меню", MenuCb(action="main"))],
        ]
    )


def achievements_back() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("Ачивки", MenuCb(action="ach"), "trophy"), _btn("Меню", MenuCb(action="main"))]
        ]
    )


def community(site: str = "") -> InlineKeyboardMarkup:
    from hockey_bot.game import economy

    url = "https://t.me/" + economy.SOCIAL_CARDS["chat"][1].lstrip("@")
    top = [InlineKeyboardButton(text="Зайти в чат", url=url)]
    if site:
        top.append(InlineKeyboardButton(text="Сайт RRHL Cards", url=site))
    return InlineKeyboardMarkup(
        inline_keyboard=[
            top,
            [
                _btn("Ивент чата", MenuCb(action="community"), "challenge"),
                _btn("Меню", MenuCb(action="main")),
            ],
        ]
    )


def community_post(site: str = "") -> InlineKeyboardMarkup | None:
    """Under the post in the chat and the channel: links only (callbacks work in private)."""
    row = [
        InlineKeyboardButton(
            text="Играть в боте", url=f"https://t.me/{getattr(economy, 'PUBLIC_BOT', '')}"
        )
    ]
    if site:
        row.append(InlineKeyboardButton(text="Сайт RRHL Cards", url=site))
    return InlineKeyboardMarkup(inline_keyboard=[row])


# --- Steampunk ------------------------------------------------------------------------------
def steampunk(active: bool, bundle: str) -> InlineKeyboardMarkup:
    rows = []
    if active:
        rows += [
            [
                _btn(
                    f"Чертёж · {economy.SP_BLUEPRINT_PRICE} шестерёнок",
                    MenuCb(action="sp_bp"),
                    "xp",
                    "success",
                ),
            ],
            [
                _btn(
                    f"Стимпанк-карта на выбор · {economy.SP_CARD_PRICE} шестерёнок",
                    MenuCb(action="sp_card"),
                    "cards",
                    "success",
                )
            ],
            [
                _btn("Снаряжение", MenuCb(action="sp_gear"), "lineup"),
                _btn("Крафт", MenuCb(action="sp_craft"), "cards"),
            ],
        ]
    if bundle == "on":  # sold by the seller (the offer screen) until payments are on
        rows.append(
            [
                _btn(
                    f"Ранний доступ · {economy.SP_BUNDLE_PRICE_RUB} ₽",
                    MenuCb(action="sp_bundle" if economy.PAYMENTS_ON else "offer_sp_bundle"),
                    "plus",
                    "primary",
                )
            ]
        )
    rows.append([_btn("Меню", MenuCb(action="main"))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def steampunk_gear(items) -> InlineKeyboardMarkup:
    from hockey_bot.game import steampunk as sp

    buttons = [
        _btn(sp.gear_title(code, tier), MenuCb(action=f"sp_g_{code}")) for code, tier, _ in items
    ]
    have = {code for code, _, _ in items}
    buttons += [
        _btn(
            f"Купить: {sp.gear_name(code)} · {economy.SP_GEAR_PRICE}",
            MenuCb(action=f"sp_buy_{code}"),
        )
        for code in sp.GEAR_ORDER
        if code not in have
    ]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    rows.append([_btn("Назад", MenuCb(action="sp")), _btn("Меню", MenuCb(action="main"))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def steampunk_item(code: str, tier: int, worn: bool) -> InlineKeyboardMarkup:
    rows = [[_btn("Надеть на карточку", MenuCb(action=f"sp_on_{code}"), "lineup", "success")]]
    if worn:
        rows[0].append(_btn("Снять", MenuCb(action=f"sp_off_{code}")))
    if tier < 3:
        rows.append(
            [
                _btn(
                    f"Улучшить · {economy.SP_UPGRADE_COST[tier]} шестерёнок",
                    MenuCb(action=f"sp_up_{code}"),
                    "xp",
                    "primary",
                )
            ]
        )
    rows.append([_btn("Назад", MenuCb(action="sp_gear"))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def steampunk_cards(code: str, lineup: dict) -> InlineKeyboardMarkup:
    """Choose the card of the line that wears the piece."""
    buttons = [
        _btn(f"{slot} · {card.short_name}", MenuCb(action=f"sp_w_{code}_{card.id}"))
        for slot, card in lineup.items()
    ]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    rows.append([_btn("Назад", MenuCb(action=f"sp_g_{code}"))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def steampunk_craft(crafted: set[str]) -> InlineKeyboardMarkup:
    rows = [
        [_btn(f"Собрать: {name}", MenuCb(action=f"sp_c_{i}"), "cards", "success")]
        for i, (tid, _, _, name) in enumerate(economy.SP_CRAFT)
        if tid not in crafted
    ]
    rows.append([_btn("Назад", MenuCb(action="sp")), _btn("Меню", MenuCb(action="main"))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def steampunk_bundle() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn(
                    f"Купить за {economy.SP_BUNDLE_PRICE_RUB} ₽ · доступно позже",
                    MenuCb(action="sp_buy"),
                    "plus",
                    "primary",
                )
            ],
            [_btn("Назад", MenuCb(action="sp"))],
        ]
    )


def halloween_bundle() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn(
                    f"Купить за {economy.HW_BUNDLE_PRICE_RUB} ₽ · доступно позже",
                    MenuCb(action="hw_buy"),
                    "plus",
                    "primary",
                )
            ],
            [_btn("Назад", MenuCb(action="hw"))],
        ]
    )


# --- themes ---------------------------------------------------------------------------------
def themes(have: list[str], current: str | None) -> InlineKeyboardMarkup:
    from hockey_bot.game import themes as th

    rows = []
    for code, (name, _, _) in th.THEMES.items():
        row = [_btn(f"Превью: {name}", MenuCb(action=f"theme_see_{code}"), "profile")]
        if code in have and code != current:
            row.append(_btn("Включить", MenuCb(action=f"theme_on_{code}"), "check", "success"))
        rows.append(row)
    if current:
        rows.append([_btn("Обычное оформление", MenuCb(action="theme_on_none"))])
    rows.append([_btn("Меню", MenuCb(action="main"))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def credits(view) -> InlineKeyboardMarkup:
    from hockey_bot.game import credits as cr

    kb = InlineKeyboardBuilder()
    if view.ready:
        t = view.target.template
        kb.row(
            _btn(
                f"Забрать {cr.name(t.last_name)} {t.base_ovr}",
                MenuCb(action="cr_claim"),
                "cards",
                "success",
            )
        )
    for i, c in view.shown:
        if c.owned:
            continue
        t = c.template
        on = view.target is not None and view.target.template.id == t.id
        kb.row(
            _btn(
                f"{'Цель: ' if on else ''}{cr.name(t.last_name)} {t.base_ovr} · {c.price}",
                MenuCb(action=f"cr_t_{i}"),
                "cards",
                "primary" if on else None,
            )
        )
    nav = []
    if view.page > 0:
        nav.append(_btn("◀", MenuCb(action=f"cr_p_{view.page - 1}")))
    nav.append(_btn(f"{view.page + 1}/{view.pages}", MenuCb(action=f"cr_p_{view.page}")))
    if view.page + 1 < view.pages:
        nav.append(_btn("▶", MenuCb(action=f"cr_p_{view.page + 1}")))
    kb.row(*nav)
    kb.row(_btn("Меню", MenuCb(action="main")))
    return kb.as_markup()


def credits_done() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("Кредиты", MenuCb(action="credits"), "trophy")],
            [_btn("Коллекция", CardsCb(page=0), "cards"), _btn("Меню", MenuCb(action="main"))],
        ]
    )


def theme_preview(code: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_btn("Назад", MenuCb(action="themes"))]])


# --- shop -----------------------------------------------------------------------------------
def shop(view, unopened: list[tuple[int, str]]) -> InlineKeyboardMarkup:
    from hockey_bot.bot.callbacks import ChooseCb

    kb = InlineKeyboardBuilder()

    kb.row(
        _btn(
            "Случайные паки",
            MenuCb(action="cpacks"),
            "packs",
            "success",
        )
    )

    kb.row(
        _btn(
            "Купить карточки",
            MenuCb(action="shop_tiers"),
            "packs",
            "success",
        )
    )
    if view.gift_ready:
        kb.row(_btn("Подарок дня: забрать", MenuCb(action="shop_gift"), "packs", "success"))
    if view.gift_week and view.gift_week[1]:
        kb.row(_btn("Неделя подарков: забрать", MenuCb(action="shop_gw"), "packs", "success"))
    if view.transfer_gift:
        kb.row(
            _btn(
                f"Подарок Transfers: {view.transfer_gift}",
                MenuCb(action="shop_trf"),
                "packs",
                "success",
            )
        )
    from datetime import UTC, datetime


    for i, title in view.hyper:
        kb.row(_btn(f"{title}: забрать", MenuCb(action=f"shop_hy{i}"), "challenge", "success"))
    if view.live_free:
        kb.row(
            _btn(f"LIVE: {view.live_free} бесплатно", MenuCb(action="shop_live"), "play", "success")
        )
    if view.plus_ready:
        kb.row(_btn("Бонус RRHL+: забрать", MenuCb(action="shop_plus"), "plus", "primary"))
    if view.promo_left:
        kind = economy.TOTW_PROMO["kind"]
        kb.row(
            _btn(
                f"TOTW Week {economy.TOTW_PROMO['week']} · "
                f"{_sale_price(economy.TOTW_PROMO['price'])} монет"
                f" · осталось {view.promo_left}",
                PackCb(action="confirm", key=secrets.token_hex(6), kind=kind),
                "trophy",
                "primary",
            )
        )
    if getattr(view, "totm_left", None):
        totm = economy.TOTM_PROMO
        kb.row(
            _btn(
                f"Team of the Month · {totm['week']} · {_sale_price(totm['price'])} монет",
                PackCb(action="buy", key=secrets.token_hex(6), kind=totm["kind"]),
                "trophy",
                "primary",
            )
        )
    live_daily = getattr(view, "live_daily", None)
    if live_daily and not live_daily[2]:
        t, price, _ = live_daily
        kb.row(
            _btn(
                f"LIVE · {t.last_name.title()} {t.base_ovr} · {price} монет",
                MenuCb(action="sday_live"),
                "play",
                "primary",
            )
        )
        
    for i, (offer, price) in enumerate(
        zip(view.cards, view.prices, strict=False)
    ):
        if i in view.bought:
            continue

        tpl = offer.template
        upgrade = f" · +{offer.level}" if offer.level else ""

        kb.row(
            _btn(
                f"{tpl.last_name.title()} · OVR {offer.ovr}{upgrade} · {price} монет",
                MenuCb(action=f"sday_{i}"),
                "cards",
            )
        )
    for pack_id, title in unopened:
        kb.row(
            _btn(
                f"Выбрать: {title}",
                ChooseCb(action="list", pid=pack_id),
                "cards",
                "success",
            )
        )

    kb.row(_btn("RRHL+", MenuCb(action="plus"), "plus", "primary"))
    kb.row(_btn("Меню", MenuCb(action="main")))

    return kb.as_markup()
    
def craft_shop(items) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()

    for index, template, price in items:
        label = (
            f"{template.base_ovr} OVR · "
            f"{template.last_name.title()[:18]} · "
            f"{price} кк"
        )
        kb.row(
            _btn(
                label,
                MenuCb(action=f"cshop_view_{index}"),
            )
        )

    kb.row(_btn("Вернуться в магазин", MenuCb(action="packs"), "packs"))
    return kb.as_markup()


def craft_shop_preview(index: int, price: int) -> InlineKeyboardMarkup:
    key = secrets.token_hex(5)

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn(
                    "Продолжить",
                    MenuCb(action=f"cshop_confirm_{index}_{key}"),
                    style="primary",
                )
            ],
            [
                _btn(
                    "Назад к карточкам",
                    MenuCb(action="shop_tiers"),
                )
            ],
        ]
    )


def craft_shop_confirm(
    index: int, price: int, action_key: str
) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn(
                    f"Подтвердить покупку · {price} крафт-коинов",
                    MenuCb(action=f"cshop_buy_{index}_{action_key}"),
                    style="success",
                )
            ],
            [
                _btn(
                    "Отмена",
                    MenuCb(action="shop_tiers"),
                )
            ],
        ]
    )


def daily_card_confirm(index: int, token: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn(
                    "Подтвердить покупку",
                    MenuCb(action=f"sday_ok_{index}_{token}"),
                    style="success",
                )
            ],
            [
                _btn("Отмена", MenuCb(action="packs"))
            ],
        ]
    )


def live_daily_confirm(token: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn(
                    "Подтвердить покупку",
                    MenuCb(action=f"sday_live_ok_{token}"),
                    style="success",
                )
            ],
            [
                _btn("Отмена", MenuCb(action="packs"))
            ],
        ]
    )
def _sale_price(price: int) -> str:
    from hockey_bot.game import sales

    now = sales.price(price, "shop")
    return f"{now} (было {price})" if now != price else str(now)


def shop_tiers() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()

    for kind, price in economy.SHOP_PRICES.items():
        kb.row(
            _btn(
                f"{economy.PICKS[kind][0]} · {_sale_price(price)} монет",
                PackCb(action="preview", kind=kind),
            )
        )

    kb.row(_btn("Магазин", MenuCb(action="packs"), "packs"))
    return kb.as_markup()


def pack_preview(kind: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn(
                    "Перейти к подтверждению",
                    PackCb(
                        action="confirm",
                        key=secrets.token_hex(6),
                        kind=kind,
                    ),
                    "packs",
                    "primary",
                )
            ],
            [
                _btn(
                    "Вернуться обратно",
                    MenuCb(action="shop_tiers"),
                )
            ],
        ]
    )


def pack_confirm(kind: str, key: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                _btn(
                    "Подтвердить покупку",
                    PackCb(action="buy", key=key, kind=kind),
                    "packs",
                    "success",
                )
            ],
            [
                _btn(
                    "Отмена",
                    MenuCb(action="packs"),
                )
            ],
        ]
    )


def pack_done() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("Вернуться в меню", MenuCb(action="main"))],
            [_btn("Вернуться в магазин", MenuCb(action="packs"), "packs")],
            [_btn("Перейти в инвентарь", CardsCb(page=0), "cards")],
        ]
    )


def bashkortostan(view) -> InlineKeyboardMarkup:
    from hockey_bot.game import bashkortostan as bs

    rows = []
    if view.ready:
        rows.append([_btn("Забрать Хуснутдинова", MenuCb(action="bs_claim"), "check", "success")])
    elif view.active and not view.claimed:
        rows.append([_btn("Найти соперника", MenuCb(action="play"), "play", "success")])
    if bs.bundle_state() == "on":
        rows.append(
            [
                _btn(
                    f"Набор · {economy.BS_BUNDLE_PRICE_RUB} ₽",
                    MenuCb(action="offer_bs_bundle"),
                    "plus",
                    "primary",
                )
            ]
        )
    rows.append([_btn("Меню", MenuCb(action="main"))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _bashkortostan_btn(now) -> list:
    from hockey_bot.game import bashkortostan as bs

    if not bs.is_active(now):
        return []
    return [_btn("Земля Салавата", MenuCb(action="bs"), "event", "success")]


def offer(code: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[_btn("Магазин", MenuCb(action="packs"), "packs")]]
    )


def sbc_list(rows, transfers: str | None = None, back: bool = False) -> InlineKeyboardMarkup:
    """rows: (code, label, ready). transfers: label of the button to the transfer challenges."""
    from hockey_bot.bot.callbacks import SbcCb

    kb = InlineKeyboardBuilder()
    for code, label, ready in rows:
        kb.row(_btn(label, SbcCb(action="view", code=code), "cards", "success" if ready else None))
    if transfers:
        kb.row(_btn(transfers, SbcCb(action="tlist"), "cards", "primary"))
    if back:
        kb.row(_btn("Все сборки", SbcCb(action="list")), _btn("Меню", MenuCb(action="main")))
    else:
        kb.row(_btn("Меню", MenuCb(action="main")))
    return kb.as_markup()


def sbc_detail(code: str, h: str | None, transfers: bool = False) -> InlineKeyboardMarkup:
    from hockey_bot.bot.callbacks import SbcCb

    kb = InlineKeyboardBuilder()
    if h:
        kb.row(_btn("Сдать эти карты", SbcCb(action="done", code=code, h=h), "cards", "success"))
    back = _btn("Трансферы", SbcCb(action="tlist")) if transfers else None
    kb.row(
        back or _btn("Все сборки", SbcCb(action="list")),
        _btn("Коллекция", CardsCb(page=0), "cards"),
    )
    return kb.as_markup()

def preseason_home(matches) -> InlineKeyboardMarkup:
    buttons = [
        _btn(
            f"Матч {match.id}",
            PreseasonCb(action="open", match_id=match.id),
            "event",
            "success",
        )
        for match, _pick in matches
    ]

    rows = [
        buttons[index:index + 2]
        for index in range(0, len(buttons), 2)
    ]

    rows.append(
        [_btn("Меню", MenuCb(action="main"))]
    )

    return InlineKeyboardMarkup(inline_keyboard=rows)


def preseason_match(
    match,
    current_pick: str | None,
    predictions_frozen: bool = False,
) -> InlineKeyboardMarkup:
    rows = []

    if match.status == "open" and not predictions_frozen:
        home_text = (
            f"✅ {match.home_name}"
            if current_pick == "home"
            else match.home_name
        )

        away_text = (
            f"✅ {match.away_name}"
            if current_pick == "away"
            else match.away_name
        )

        rows.append(
            [
                _btn(
                    home_text,
                    PreseasonCb(
                        action="pick",
                        match_id=match.id,
                        side="home",
                    ),
                    "event",
                    "success",
                ),
                _btn(
                    away_text,
                    PreseasonCb(
                        action="pick",
                        match_id=match.id,
                        side="away",
                    ),
                    "event",
                    "success",
                ),
            ]
        )

    rows.append(
        [
            _btn(
                "← К матчам",
                PreseasonCb(action="back"),
            ),
            _btn(
                "Меню",
                MenuCb(action="main"),
            ),
        ]
    )

    return InlineKeyboardMarkup(inline_keyboard=rows)
