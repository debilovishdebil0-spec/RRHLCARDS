"""Economy constants in one place, so balance changes do not touch game logic.

Balance target (economy v2, see docs/ECONOMY.md and scripts/economy_sim.py): a player who plays
1.5 hours a day (~33 matches) reaches a line of six 70+ cards at +2/+3 right at the end of the
14-day event. Coins are always slightly short; card XP sets the pace of upgrades.
"""

from __future__ import annotations

from datetime import UTC, datetime

STARTING_COINS = 300
# The first win of a new player: a known bonus once (shown after the promo card and the match).
# Only for a match with a rating (not a friendly, not a boss fight), for players who joined after
# the bonus appeared or whose very first win this is.
FIRST_WIN_REWARD: tuple[tuple[str, object], ...] = (("coins", 500), ("pack", "pick72"))
FIRST_WIN_SINCE = "2026-10-14T17:00:00+00:00"

# Tutorial: 5 steps, each one a real action; the reward of a step is claimed once it is done.
# (code, reward kind, value). Offered to players who joined after TUTORIAL_SINCE or have played
# fewer than TUTORIAL_MAX_MATCHES matches; anyone can skip it.
TUTORIAL_STEPS: tuple[tuple[str, str, object], ...] = (
    ("match", "coins", 100),
    ("gift", "coins", 100),
    ("lineup", "coins", 150),
    ("sbc", "coins", 150),
    ("upgrade", "pack", "pick74"),
)
TUTORIAL_SINCE = "2026-10-14T17:00:00+00:00"
TUTORIAL_MAX_MATCHES = 10
STARTER_MAX_OVR = 67  # starter line: one card per position, base OVR <= this value

# Match rewards (coins)
COINS_WIN = 35
COINS_OT_LOSS = 20
COINS_LOSS = 15
COINS_PER_GOAL = 2
COINS_GOALS_CAP = 3
FRIENDLY_MULTIPLIER = 0.5

# Daily bonus: the first N rewarded matches of a day give x2 coins and x2 card XP.
# The day starts at midnight Moscow time. There is no hard daily cap on rewards.
DAILY_BONUS_MATCHES = 5
DAILY_BONUS_MULTIPLIER = 2
DAILY_RESET_UTC_OFFSET_HOURS = 3

# Card XP: every card in the line gets XP for a rewarded match.
XP_PER_MATCH = 1
XP_PER_WIN = 1

# Event "First Line: NHL vs KHL" points per match
EVENT_POINTS_WIN = 10
EVENT_POINTS_OT_LOSS = 5
EVENT_POINTS_LOSS = 3

# Rating
ELO_K = 32
START_RATING = 1000

# Matchmaking: pairs by hidden rating. Allowed gap = base + per second of waiting (the longer of
# the two waits); newcomers meet newcomers first. A bot of the player's strength comes after
# BOT_AFTER_SECONDS (20–32 s) if nobody fits.
MM_BASE_WINDOW = 100
MM_WINDOW_PER_SECOND = 15
MM_NEWBIE_MATCHES = 20
MM_TIER_RELAX_SECONDS = 45

# Cards are never random: a «pack» is a right to choose cards yourself (the payment provider
# allows no chance mechanics). type -> (title, picks, collection, max base OVR or None)
PICKS: dict[str, tuple[str, int, str, int | None]] = {
    "single": ("Карта на выбор · до 69", 1, "default", 69),
    "standard": ("3 карты на выбор · до 70", 3, "default", 70),
    "pick72": ("Карта на выбор · до 72", 1, "default", 72),
    "pick73": ("Карта на выбор · до 73", 1, "default", 73),
    "pick74": ("Карта на выбор · до 74", 1, "default", 74),
    "pick75": ("Карта на выбор · до 75", 1, "default", 75),
    "bye5": ("Bye Bye Pack · 5 карт до 74", 5, "default", 74),
    "totw2": ("Team of the Week · Week 02 на выбор", 1, "totw", None),
    "totw3": ("Team of the Week · Week 03 на выбор", 1, "totw", None),
    "totw4": ("Team of the Week · Week 04 на выбор", 1, "totw", None),
    "totw5": ("Team of the Week · Week 05 на выбор", 1, "totw", None),
    "totw6": ("Team of the Week · Week 06 на выбор", 1, "totw", None),
    "totm10": ("Team of the Month · Октябрь на выбор", 1, "totm", None),
    "choice_common": ("Обычный пак · 65–69 на выбор", 1, "default", 69),
    "choice_rare": ("Редкий пак · 70–74 на выбор", 1, "default", 74),
    "choice_elite": ("Элитный пак · 75–85 на выбор", 1, "default", 85),
    "choice_new_year": ("Новогодний пак · карточка на выбор", 1, "new_year", None),
}

COIN_CHOICE_PACKS = (
    "choice_common",
    "choice_rare",
    "choice_elite",
    "choice_new_year",
)

PICK_MIN_OVR = {
    "choice_common": 65,
    "choice_rare": 70,
    "choice_elite": 75,
}

# choices limited to the cards whose template id ends with this (one TOTW week of the collection)
PICK_ID_SUFFIX = {
    "totw2": "_W02",
    "totw3": "_W03",
    "totw4": "_W04",
    "totw5": "_W05",
    "totw6": "_W06",
    "totm10": "_OCT",
}
# Cards taken out of choices and rewards (kept in the catalog for players who already have them):
# McDavid was TOTW in Week 01, Week 03 has Reinhart instead.
RETIRED_TEMPLATES: frozenset[str] = frozenset()
# Coin promo in the shop: one card of a TOTW week to choose, at most `limit` per player.
TOTW_PROMO = {
    "kind": "totw6",
    "week": "06",
    "week_ru": "шестой недели",
    "price": 5_000,
    "limit": 2,
    "sale": ("2026-11-08T21:00:00+00:00", "2026-11-15T21:00:00+00:00"),  # 09.11 – 15.11 MSK
}
# Team of the Month (collection «totm», OVR 81-83): the best of a month in each league, drawn in
# «Team of the Month · Platinum». Sold the whole next month, one card per player; also the top-3
# of the month by ranked wins, the monthly SBC «Команда месяца» and a small chance in Elite packs.
TOTM_PROMO = {
    "kind": "totm10",
    "week": "Октябрь",  # the label of the button and the screen line (a month here)
    "week_ru": "октября",
    "price": 15_000,
    "limit": 1,
    "sale": ("2026-11-01T21:00:00+00:00", "2026-11-30T21:00:00+00:00"),  # 02.11 – 30.11 MSK
}


def promos() -> tuple[dict, ...]:
    """The shop promos for coins: one card of a TOTW week / the TOTM month to choose."""
    return (TOTW_PROMO, TOTM_PROMO)


# coin shop: type -> price
# Prices of 12.10 (real players play ~3-10 matches a day, not 33): a choice up to 75 is ~4 days of
# 10 matches, a TOTW promo card ~5 days. See docs/ECONOMY.md «Prices of 12.10».
SHOP_PRICES = {
    "single": 250,
    "standard": 600,
    "pick72": 1200,
    "pick74": 2500,
    "pick75": 4000,

    "choice_common": 500,
    "choice_rare": 1500,
    "choice_elite": 3000,
    "choice_new_year": 450,
}
STANDARD_PACK_PRICE = SHOP_PRICES["standard"]
SINGLE_PACK_PRICE = SHOP_PRICES["single"]
FREE_PACK_AFTER_MATCHES = 3
# free choices of usual cards: up to the weakest card of the line + 1, but never above this
FREE_PICK_SOFT_CAP = 72

# Card upgrades: index = current level. Both coins and accumulated card XP are required.
UPGRADE_COSTS = (250, 450, 700, 1100, 1600)
UPGRADE_XP = (30, 90, 180, 320, 520)  # card XP in total for +1..+5 (about 2 weeks to +5)
MAX_LEVEL = 5


QUICK_SELL_PRICES = {
    **dict.fromkeys(range(65, 70), 25),
    **dict.fromkeys(range(70, 75), 50),
    75: 150,
    76: 150,
    77: 150,
    78: 200,
    79: 350,
    80: 500,
    81: 700,
    82: 1200,
    83: 1500,
    84: 2500,
    85: 4000,
    86: 5000,
    87: 7000,
    88: 8000,
    89: 10000,
    90: 15000,
}


def quick_sell_price(base_ovr: int, level: int) -> int:
    ovr = min(99, base_ovr + level)
    return QUICK_SELL_PRICES.get(ovr, 0)


# Daily trophies: each of the first TROPHIES_PER_DAY rewarded wins of the day gives a trophy.
# No chance: the N-th win of the day always gives the same thing. (code, title, kind, value)
TROPHIES_PER_DAY = 6
TROPHY_LADDER: tuple[tuple[str, str, str, object], ...] = (
    ("rare", "Редкий", "coins", 70),
    ("rare", "Редкий", "coins", 80),
    ("super_rare", "Сверхредкий", "pack", "single"),
    ("rare", "Редкий", "coins", 90),
    ("super_rare", "Сверхредкий", "pack", "single"),
    ("epic", "Эпический", "pack", "standard"),
    ("rare", "Редкий", "coins", 100),  # 7th and 8th: RRHL Cards+ only
    ("mythic", "Мифический", "card", "first_line"),
)

# Team of the Week: the top players by ranked wins of the past week (Mon 00:00 MSK) get a card.
TOTW_TOP_PLAYERS = 3
TOTW_MIN_WINS = 10
# Team of the Month: the top of a calendar month (MSK) by ranked wins against people.
TOTM_TOP_PLAYERS = 3
TOTM_MIN_WINS = 30

# Prediction Pass: free predictions on real NHL/KHL games (winner incl. OT/shootout).
PREDICTION_CORRECT = 2
PREDICTION_WRONG = -3
PREDICTION_WINDOW_HOURS = 36
# A Prediction Pass season lasts two RRHL Cards Pass seasons (56 days). (code, start, end) in UTC.
PREDICTION_SEASONS: tuple[tuple[str, str, str], ...] = (
    ("pp1", "2026-10-03T21:00:00+00:00", "2026-11-28T21:00:00+00:00"),
)
PREDICTION_SEASON_DAYS = 56
# (points needed, reward kind, value). Reached levels are kept even if points drop later.
# ~11 real games a day: at 65 % accuracy a player who predicts most games gets ~150 points.
PASS_LEVELS: tuple[tuple[int, str, object], ...] = (  # a Prediction Pass card every 2 levels
    (20, "coins", 200),
    (40, "card", "prediction_pass"),
    (60, "pack", "single"),
    (80, "card", "prediction_pass"),
    (100, "coins", 400),
    (120, "card", "prediction_pass"),
    (140, "pack", "standard"),
    (160, "card", "prediction_pass"),
    (180, "coins", 500),
    (200, "card", "prediction_pass"),
)


# --- RRHL Cards Pass (free track) and RRHL Cards Pass+ (track of RRHL Cards+ members) ---
# (code, title, start, end) in UTC. Season 1 «Первый лёд»: 05.10 00:00 MSK - 01.11 10:00 MSK.
# Season 2 «Вальхалла»: 01.11 10:00 MSK - 01.12 00:00 MSK (rules in PASS_RULES below).
NHL_PASS_SEASONS: tuple[tuple[str, str, str, str], ...] = (
    ("s1", "Первый лёд", "2026-10-04T21:00:00+00:00", "2026-11-01T07:00:00+00:00"),
    ("s2", "Вальхалла", "2026-11-01T07:00:00+00:00", "2026-11-30T21:00:00+00:00"),
)
SEASON_COLLECTION = {"s1": "first_ice", "s2": "valhalla"}
# 800 since 12.10 (was 1400): at 10 matches a day RRHL Cards Pass+ reaches level 30 in the season,
# the free track ~21; quests give most pass XP, matches the rest
PASS_LEVEL_XP = 800
PASS_MAX_LEVEL = 30
PASS_XP_MATCH = 10
PASS_XP_WIN = 10
PASS_XP_TROPHY = 15
PASS_XP_PREDICTION = 5  # per correct prediction


# RRHL Cards Pass+ (comes with RRHL Cards+): exclusive cards of the season, only on this track
PASS_PLUS_CARDS = {
    10: "pass_plus:CUSTOM_001",  # 77
    20: "pass_plus:CUSTOM_002",  # 78
    30: "pass_plus:CUSTOM_003",  # 80, the card of the season
}


PASS_PLUS_PICK_LEVELS = (3, 6, 8, 12, 14, 17, 19, 22, 24, 28)  # a card up to 75, 10 a season
PASS_PLUS_TOTW_LEVELS = (1, 5, 15, 25)  # level 1: a TOTW card right after buying RRHL Cards+


# --- Season 2 «Вальхалла»: the reworked pass --------------------------------------------------
# Fast first levels and a long tail: a usual player (3 matches a day) reaches ~18 instead of 8,
# 10 a day reaches 30 near the end, the most active get bonus levels instead of nothing.
# Rules of a season not listed here: flat PASS_LEVEL_XP, 30 levels, no runes (season 1).
PASS_RULES: dict[str, dict] = {
    "s2": {
        "curve": (400,) * 10 + (800,) * 10 + (1400,) * 10,  # XP of each level 1..30
        "bonus_xp": 2000,  # a bonus level after 30, no limit
        "first_win_xp": 100,  # the first rewarded win of a Moscow day
        "final_days": 7,  # the last week of the season: pass XP x final_mult
        "final_mult": 1.5,
        "runes": {"free": 10, "plus": 20, "bonus": 30},  # runes of the Forge per level
    },
}
VALHALLA_PASS_CARDS = {  # Pass+ exclusives of season 2 (collection valhalla_pass)
    1: "valhalla_pass:CUSTOM_004",  # 77, right after buying
    12: "valhalla_pass:CUSTOM_005",  # 78
    30: "valhalla_pass:CUSTOM_006",  # 80, the card of the season
}
VALHALLA_PLUS_TOTW = (2, 8, 16, 22)
VALHALLA_PLUS_PICKS = (4, 6, 10, 14, 18, 20, 24, 26, 28)  # a card up to 75
VALHALLA_FREE = {  # free track, the rest of the levels: 150 coins
    1: ("coins", 300),
    5: ("pack", "standard"),
    10: ("pack", "pick72"),
    15: ("pack", "pick74"),
    20: ("pack", "pick74"),
    25: ("pack", "pick75"),
    30: ("card", "valhalla"),  # a Valhalla card the player chooses
}
VALHALLA_THEME = "valhalla"  # the interface theme, Pass+ level 1 (only there)
VALHALLA_LEGEND = "valhalla_legend:CUSTOM_007"  # 82, the legend of the Forge

# «Кузня» (game/forge.py): the shop of season 2. Runes come with pass levels (free 10, Pass+ 20,
# a bonus level 30 a track) and burn at the end of the season; some goods also sell for coins,
# so coins saved over weeks have a use. A season's runes (model of docs/ECONOMY.md): a usual
# player ~180 (free) / ~540 (Pass+), 10 matches a day ~330 / ~1000, the most active ~600 / ~1500.
# code: (title, runes, coins or None, limit a season, reward kind, value)
FORGE_ITEMS: dict[str, tuple[str, int, int | None, int, str, object]] = {
    "legend": ("Легенда Вальхаллы · Барков 82", 900, None, 1, "template", (VALHALLA_LEGEND, 0)),
    "valhalla": ("Карта Вальхаллы на выбор · 76", 150, 5000, 5, "card", "valhalla"),
    "pick74": ("Карта на выбор до 74", 80, None, 5, "pack", "pick74"),
    "lineup": ("+500 опыта карточкам звена", 40, 800, 10, "lineup_xp", 500),
}


def pass_plus_cards(season: str) -> dict[int, str]:
    """Exclusive cards of the paid track by level."""
    return VALHALLA_PASS_CARDS if season == "s2" else PASS_PLUS_CARDS


def current_pass_cards(now: datetime | None = None) -> list[str]:
    """Exclusives of the Pass+ track of the season running now (the last one between seasons),
    by level: the card of the season is the last."""
    now = now or datetime.now(UTC)
    code = NHL_PASS_SEASONS[-1][0]
    for c, _title, start, end in NHL_PASS_SEASONS:
        if datetime.fromisoformat(start) <= now < datetime.fromisoformat(end):
            code = c
    cards = pass_plus_cards(code)
    return [cards[level] for level in sorted(cards)]


def pass_rewards(track: str, level: int, season: str = "s1") -> list[tuple[str, object]]:
    """Every reward of a pass level of a season (bonus levels are > PASS_MAX_LEVEL)."""
    rules = PASS_RULES.get(season)
    if rules is None:
        return [pass_reward(track, level)] if level <= PASS_MAX_LEVEL else []
    runes = rules["runes"]
    if level > PASS_MAX_LEVEL:
        if track == "free":
            return [("coins", 300), ("runes", runes["bonus"])]
        return [("pack", "pick72"), ("runes", runes["bonus"])]
    if track == "free":
        return [VALHALLA_FREE.get(level, ("coins", 150)), ("runes", runes["free"])]
    if level in VALHALLA_PASS_CARDS:
        out: list[tuple[str, object]] = [("template", (VALHALLA_PASS_CARDS[level], 0))]
        if level == 1:
            out.append(("theme", VALHALLA_THEME))
    elif level in VALHALLA_PLUS_TOTW:
        out = [("card", "totw")]
    elif level in VALHALLA_PLUS_PICKS:
        out = [("pack", "pick75")]
    else:
        out = [("lineup_xp", 300)]
    return [*out, ("runes", runes["plus"])]


def pass_reward(track: str, level: int) -> tuple[str, object]:
    """Reward of a season 1 pass level. Pass+ (paid) gives 17 cards a season: 10 cards up to
    75, TOTW at 1/5/15/25, exclusives 77/78/80 at 10/20/30."""
    if track == "free":
        if level == PASS_MAX_LEVEL:
            return "card", "season"
        if level % 5 == 0:
            return "pack", "standard"
        return "coins", 120
    if level in PASS_PLUS_CARDS:
        return "template", (PASS_PLUS_CARDS[level], 0)
    if level in PASS_PLUS_TOTW_LEVELS:
        return "card", "totw"
    if level in PASS_PLUS_PICK_LEVELS:
        return "pack", "pick75"  # a card the player chooses himself from the full list
    # no coins on the paid track (it is sold for money): card XP for the line instead
    return "lineup_xp", 300


# --- RRHL Cards+ subscription (like GTA+): every part of the game a little better -----------------
PLUS_PRICE_RUB = 1000

# Public launch: before it everyone except admins sees a countdown (5 October 00:00 MSK).
LAUNCH_AT = "off"

# --- Trophies (like Brawl Stars): earned by every card of the line separately -----------------
# Only rewarded ranked matches change trophies. The higher a card is, the less a win gives and
# the more a loss takes. (from trophies, win, loss); an OT/shootout loss takes half.
TROPHY_MAX = 1000
TROPHY_BANDS: tuple[tuple[int, int, int], ...] = (
    (0, 10, 0),
    (50, 10, 1),
    (100, 9, 2),
    (200, 9, 3),
    (300, 8, 4),
    (400, 8, 5),
    (500, 7, 6),
    (600, 6, 7),
    (700, 5, 8),
    (800, 4, 9),
    (900, 3, 10),
)
# Card trophies are preserved between seasons.
TROPHY_RESET_SHARE = 0.0
TROPHY_RESET_COINS_PER_TROPHY = 0


def trophy_band(trophies: int) -> tuple[int, int]:
    """(win gain, loss) for a card with this many trophies."""
    win, loss = TROPHY_BANDS[0][1:]
    for start, band_win, band_loss in TROPHY_BANDS:
        if trophies >= start:
            win, loss = band_win, band_loss
    return win, loss


def trophy_delta(trophies: int, won: bool, overtime: bool = False) -> int:
    win, loss = trophy_band(trophies)
    if won:
        return min(win, TROPHY_MAX - trophies)
    lost = loss // 2 if overtime else loss
    return -min(lost, trophies)


# --- Card trades (several for several, to a Telegram ID) ------------------------------------
# A card can be traded after its owner has played TRADE_MIN_MATCHES matches since getting it;
# the new owner waits again. Card points reset to 0 on a trade, level and XP stay.
TRADE_MIN_MATCHES = 0
TRADE_MAX_CARDS = 5  # per side: e.g. five mid cards for one top card
TRADE_OFFER_HOURS = 24
TRADE_LOCKED_COLLECTIONS = (
    "global_series",
    "nhl_make",
    "steampunk_craft",
    "pass_plus",
    "tots",
    "tots_exclusive",
    "haunted_ice_exclusive",
    "steampunk_exclusive",
    "bashkortostan_exclusive",
    "bashkortostan",
    "promo",
    "creator",
    "newsmaker",
    "hyper",
    "collab",
    "live",
    "staff",
    "halloween_king",
    "valhalla",
    "valhalla_pass",
    "valhalla_legend",
    "chat_boost",
    "elite",
    "elite_pick",
    "elite_gold",
    "elite_crown",
    "neon_crown",
    "neon_wanted",
    "neon_map",
    "neon_loading",
    "neon_drive",
    "neon_sunset",
    "album",
    "career",
    "achievements",
)  # personal rewards: referral pass, contributors
# Event collections that cannot be traded while their event runs (UTC end; tradable after it).
HALLOWEEN_EVENT_END = "2026-11-01T21:00:00+00:00"  # 02.11 00:00 MSK
TRADE_LOCKED_UNTIL: dict[str, str] = {
    "haunted_ice": HALLOWEEN_EVENT_END,
    "haunted_ice_legend": HALLOWEEN_EVENT_END,
}
# Card rewards from these collections never repeat a card the player already has.
NO_DUPLICATE_COLLECTIONS = ("haunted_ice", "valhalla", "elite_pick")

# --- Referral pass: rewards for friends who joined by your link and played ------------------
# A friend counts after REFERRAL_QUALIFY_MATCHES rewarded ranked matches (friendlies do not
# count, so alt accounts playing each other are not enough); the friend then gets a pack too.
REFERRAL_QUALIFY_MATCHES = 5
REFERRAL_FRIEND_REWARD: tuple[str, object] = ("pack", "standard")
REFERRAL_JOIN_WINDOW_HOURS = 24  # only a fresh account can be attached to an inviter
MCKENNA = "nhl_make:CUSTOM_008"
MAGGIO = "nhl_make:CUSTOM_009"
AHO = "nhl_make:CUSTOM_010"
# Cards for helping develop the bot: Telegram id of the giver -> the card he hands out
# (level 0, once per recipient). Nobody else can obtain these cards.
CONTRIBUTOR_CARD_GIVERS: dict[int, str] = {}
GEEKIE = "nhl_make:CUSTOM_011"
MOROZOV = "nhl_make:CUSTOM_012"
# kind -> (title, @username or -100id, card). Empty chat = this reward is hidden.
# The bot must be an admin of the channel and a member of the chat to check membership.
SOCIAL_CARDS: dict[str, tuple[str, str, str]] = {
    "channel": ("Канал RRHL Cards", "", GEEKIE),
    "chat": ("Чат RRHL Cards", "", MOROZOV),
}
SOCIAL_PING_DAYS = 5
# --- Community events: the whole chat collects messages, every player of the bot gets each
# reached step (also players who join later, during the grace days). One event at a time.
# `key` prefixes every grant and setting of an event, so steps of two events never collide.
COMMUNITY_GAP_SECONDS = 0  # no cooldown: every message counts, only exact repeats do not
COMMUNITY_EVENTS: tuple[dict, ...] = (
    {
        # Bye Bye Packs: the last packs of the old kind, 07.10 00:00 - 08.10 00:00 MSK
        "key": "community:bye",
        "title": "Bye Bye Packs",
        "start": "2026-10-06T21:00:00+00:00",
        "end": "2026-10-07T21:00:00+00:00",
        "grace": 3,
        "card": None,
        "steps": (
            (2_000, (("coins", 500),)),
            (4_000, (("pack", "pick72"),)),
            (6_000, (("pack", "standard"),)),
            (8_000, (("card", "first_line"), ("coins", 1000))),
            (10_000, (("pack", "bye5"),)),
        ),
    },
    {
        # 50 000 messages: from 01.11 15:00 MSK (started at once by the owner; the start post and
        # the DMs go out with the deploy) until 16.11 00:00 MSK. Eleven steps, the first ones
        # close, RRHL Cards+ early so everyone tries it.
        "key": "community",
        "title": "Буст чата",
        "start": "2026-11-01T12:00:00+00:00",
        "end": "2026-11-15T21:00:00+00:00",
        "grace": 7,
        # Kaprizov 81, untradable (scripts/build_chat_card.py); only to players with at least one
        # counted chat message during the event (game/community.py _give_card)
        "card": "chat_boost:CUSTOM_013",
        "card_label": "Капризов 81 (тем, кто писал в чате)",
        "steps": (
            (1_000, (("coins", 300),)),
            (2_500, (("plus", 3),)),
            (5_000, (("pack", "standard"),)),
            (7_500, (("coins", 1000),)),
            (10_000, (("pack", "pick72"),)),
            (15_000, (("card", "first_line"),)),
            (20_000, (("coins", 1500), ("plus", 3))),
            (25_000, (("card", "totw"),)),
            (30_000, (("pack", "pick74"),)),
            (40_000, (("pack", "standard"), ("coins", 2000))),
            (50_000, (("community_card", None), ("coins", 3000), ("plus", 7))),
        ),
    },
)
# «Топ дня»: counted matches per Moscow day (game/dayrace.py). A match counts when the bot pays
# its match reward (rewards.finalize_match `granted`), it is not a friendly one and it lasted at
# least RACE_MIN_MATCH_SECONDS. Ties: the one who reached the number first is higher.
# The top-3 get CHAT_TOP_REWARDS at 00:00 MSK (from RACE_MIN_MATCHES matches). Delivery of the
# leader notices (chat id, cooldowns, quiet hours, on/off) is in config.Settings (RACE_* env).
RACE_TOP_SIZE = 20
RACE_MIN_MATCHES = 3
RACE_MIN_MATCH_SECONDS = 20
RACE_TITLES = {1: "Железный человек", 2: "Марафонец", 3: "Без выходных"}
# The old message-based mechanics stay in the code behind these flags: the daily top by chat
# messages and the community events (Bye Bye Packs style) are off.
CHAT_MESSAGE_TOP = False
CHAT_MESSAGE_EVENTS = False
# Daily top-3 of our chat by messages (Moscow day, only with CHAT_MESSAGE_TOP). A message counts
# if it has 3+ characters (or media) and comes CHAT_TOP_GAP_SECONDS after the previous one.
CHAT_TOP_MIN_MESSAGES = 10
CHAT_TOP_GAP_SECONDS = 15
# place -> rewards (loot kinds)
CHAT_TOP_REWARDS: dict[int, tuple[tuple[str, object], ...]] = {
    1: (("pack", "standard"), ("coins", 300)),
    2: (("pack", "single"), ("coins", 200)),
    3: (("pack", "single"), ("coins", 100)),
}  # reminder to players without both cards: first one to everyone
# (friends, rewards). kinds: coins, pack, card (collection), template ((id, level)), plus (days)
REFERRAL_LEVELS: tuple[tuple[int, tuple[tuple[str, object], ...]], ...] = (
    (1, (("coins", 500),)),
    (2, (("pack", "standard"),)),
    (3, (("card", "first_line"),)),
    (5, (("card", "totw"), ("coins", 1000))),
    (7, (("plus", 7),)),
    (10, (("template", (MCKENNA, 2)),)),
    (13, (("card", "cap_hit"),)),
    (15, (("plus", 30),)),
    (18, (("pack", "cap_hit"),)),
    (21, (("card", "totw"), ("coins", 3000))),
    (25, (("pack", "cap_hit"), ("card", "cap_hit"))),
    (30, (("template", (MAGGIO, 5)), ("plus", 30), ("coins", 5000))),
)

# Paid Cap Hit card: the player chooses one Cap Hit card before paying (no chance involved).
# Payments are not connected yet («Доступно позже»).
CAP_HIT_PACK_PRICE_RUB = 250
CAP_HIT_PACK_SALE = ("2026-10-18T21:00:00+00:00", "2026-11-01T21:00:00+00:00")  # 19.10–02.11 MSK
PLUS_DAYS = 30
PLUS_MONTHLY_COINS = 5000
PLUS_COINS_MULTIPLIER = 1.5  # match coins
PLUS_CARD_XP_MULTIPLIER = 1.5
PLUS_PASS_XP_MULTIPLIER = 1.3
PLUS_DAILY_BONUS_MATCHES = 10  # instead of DAILY_BONUS_MATCHES
PLUS_TROPHIES_PER_DAY = 8  # instead of TROPHIES_PER_DAY
PLUS_SHOP_DISCOUNT = 0.2
PLUS_PREDICTION_SHIELDS_PER_DAY = 1  # first wrong pick of a day costs 0 points
PLUS_DAILY_COINS = 200  # RRHL Cards+ bonus in the shop, every day
PLUS_WEEKLY_PICK = "pick74"  # RRHL Cards+: every week a card of your choice up to 74


# --- Event «NHL vs KHL»: personal milestones and the side result ---------------------------
# (personal event points, reward kind, value). ~220 points a day at 1.5 hours of play.
EVENT_MILESTONES: tuple[tuple[int, str, object], ...] = (
    (200, "coins", 150),
    (600, "pack", "single"),
    (1200, "coins", 300),
    (2000, "pack", "standard"),
    (3000, "card", "first_line"),
)
EVENT_MIN_POINTS_FOR_SIDE_REWARD = 100
# Cards come one by one: each is its own «Одна карточка» pack (counts toward the 70+ guarantee).
EVENT_WIN_SIDE_CARDS = 10
EVENT_LOSE_SIDE_CARDS = 5
EVENT_WIN_SIDE_REWARD = (("pack", "single"),) * EVENT_WIN_SIDE_CARDS + (("coins", 1000),)
EVENT_LOSE_SIDE_REWARD = (("pack", "single"),) * EVENT_LOSE_SIDE_CARDS + (("coins", 500),)
# Active players (EVENT_ACTIVE_POINTS+ personal points) get a bonus on top of the side reward.
EVENT_ACTIVE_POINTS = 1000
EVENT_WIN_ACTIVE_BONUS = (("card", "first_line"), ("coins", 1000))
EVENT_LOSE_ACTIVE_BONUS = (("pack", "single"), ("coins", 500))
EVENT_TOP_PER_SIDE = 3  # best contributors of each side also get a TOTW card and coins
EVENT_TOP_REWARD = (("card", "totw"), ("coins", 1000))

CRAFT_SHOP_CARDS = (
    ("62", 1500),
    ("63", 5000),
    ("65", 5000),
    ("67", 3000),
)

CRAFT_COIN_REWARDS = {
    "обычная": 10,
    "редкая": 25,
    "мифическая": 35,
    "элитная": 50,
}


CRAFT_COIN_REWARDS = {
    **dict.fromkeys(range(65, 70), 5),
    **dict.fromkeys(range(70, 75), 10),
    75: 20,
    76: 20,
    77: 20,
    78: 35,
    79: 50,
    80: 75,
    81: 180,
    82: 220,
    83: 250,
    84: 400,
    85: 650,
    86: 800,
    87: 1000,
    88: 1350,
    89: 1600,
    90: 2000,
}


def craft_coin_reward(ovr: int) -> int:
    return CRAFT_COIN_REWARDS.get(ovr, 0)
# --- Quests (like Brawl Stars): random daily and weekly, fixed mega quests per season --------
# (code, title, metric, target, pass XP, coins)
DAILY_QUESTS: tuple[tuple[str, str, str, int, int, int], ...] = (
    ("d_play", "Сыграй {n} матчей", "matches", 5, 120, 40),
    ("d_win", "Одержи {n} победы", "wins", 3, 150, 50),
    ("d_goals", "Забей {n} голов", "goals", 8, 120, 40),
    ("d_shutout", "Выиграй всухую", "shutouts", 1, 200, 60),
    ("d_big", "Выиграй с разницей 3+", "big_wins", 1, 150, 50),
    ("d_ot", "Выиграй в ОТ или по буллитам", "ot_wins", 1, 180, 60),
    ("d_rival", "Победи {n} соперников из другой лиги", "rival_wins", 2, 150, 50),
    ("d_pick", "Сделай {n} прогноза на реальные матчи", "predictions", 3, 100, 30),
    ("d_correct", "Угадай {n} исхода реальных матчей", "correct_predictions", 2, 150, 50),
    ("d_trophy", "Получи {n} трофея дня", "trophies", 3, 120, 40),
    ("d_friendly", "Сыграй товарищеский матч с другом", "friendly_matches", 1, 150, 50),
    ("d_with", "Сыграй {n} матча с {player} в звене", "play_with", 3, 150, 50),
    ("d_scorer", "Забей {n} гола игроком {player}", "goals_by", 2, 180, 60),
)
WEEKLY_QUESTS: tuple[tuple[str, str, str, int, int, int], ...] = (
    ("w_play", "Сыграй {n} матчей", "matches", 40, 500, 150),
    ("w_win", "Одержи {n} побед", "wins", 20, 600, 200),
    ("w_goals", "Забей {n} голов", "goals", 60, 500, 150),
    ("w_shutout", "Выиграй {n} матча всухую", "shutouts", 3, 600, 200),
    ("w_rival", "Победи {n} соперников из другой лиги", "rival_wins", 10, 500, 150),
    ("w_correct", "Угадай {n} исходов реальных матчей", "correct_predictions", 10, 500, 150),
    ("w_upgrade", "Улучши карточки {n} раза", "upgrades", 3, 400, 100),
    ("w_packs", "Возьми {n} карты в магазине", "packs", 3, 400, 100),
    ("w_trophy", "Получи {n} трофеев дня", "trophies", 20, 500, 150),
    ("w_ot", "Выиграй {n} матча в ОТ или по буллитам", "ot_wins", 3, 500, 150),
    ("w_friendly", "Выиграй {n} товарищеских матча", "friendly_wins", 3, 500, 150),
    ("w_with", "Одержи {n} побед с {player} в звене", "wins_with", 10, 600, 200),
    ("w_scorer", "Забей {n} голов игроком {player}", "goals_by", 8, 600, 200),
)
# Metrics bound to one player (a card template the user owns).
PLAYER_QUEST_METRICS = ("play_with", "wins_with", "goals_by")
# Mega quests: the whole RRHL Cards Pass season.
# (code, title, metric, target, pass XP, reward kind, value)
MEGA_QUESTS: tuple[tuple[str, str, str, int, int, str, object], ...] = (
    ("m_wins", "Одержи {n} побед за сезон", "wins", 150, 2000, "card", "totw"),
    # predictions are closed: the second mega quest is about overtime and shootout wins
    (
        "m_ot",
        "Выиграй {n} матчей в ОТ или по буллитам за сезон",
        "ot_wins",
        25,
        1500,
        "pack",
        "standard",
    ),
    ("m_goals", "Забей {n} голов за сезон", "goals", 400, 1500, "card", "first_line"),
)
DAILY_QUEST_COUNT = 3
WEEKLY_QUEST_COUNT = 5
PLUS_DAILY_QUEST_COUNT = 4  # RRHL Cards+: one more daily quest


# --- Halloween event «Haunted Ice: Туман над ареной» (18.10–02.11) --------------------------------
# The whole server fights one boss per act: every goal deals 1 damage, a win over the boss team 5.
HW_CODE = "haunted_ice_2026"
HW_TITLE = "Haunted Ice: Туман над ареной"
HW_START = "2026-10-18T00:00:00+00:00"  # 18.10 03:00 MSK, right after NHL vs KHL
# (act, name, boss, ends at UTC, boss team OVR)
HW_ACTS: tuple[tuple[int, str, str, str, int], ...] = (
    (1, "Туман", "Призрачный вратарь", "2026-10-23T00:00:00+00:00", 72),
    (2, "Ведьмин лёд", "Ведьмина тройка", "2026-10-28T00:00:00+00:00", 75),
    (3, "Всадник", "Всадник без шлема", HALLOWEEN_EVENT_END, 78),
)
# Final night 31.10 (MSK): the Fog King, double candles, damage leaderboard.
HW_FINAL = ("2026-10-30T21:00:00+00:00", "2026-10-31T21:00:00+00:00")
HW_FINAL_BOSS, HW_FINAL_OVR = "Король Тумана", 80
HW_BOSS_ART = {1: "ghost", 2: "witches", 3: "horseman", 4: "king"}
HW_BOSS_FIGHTS_PER_DAY = 10
HW_HP_PER_PLAYER = 350  # boss HP = this × players active in the 3 days before the act
HW_HP_MIN = 3000
HW_DAMAGE_WIN = 5  # extra damage for beating the boss team
HW_MIN_DAMAGE = 30  # to share the act reward
HW_BOSS_MULT = 2  # candles in boss fights
HW_FINAL_MULT = 2  # candles on the final night
HW_RAGE_MULT = 1.5  # candles after the act boss is down, until the act ends
# single cards for the act: (boss killed, boss escaped); cards come one by one
HW_ACT_CARDS = {1: (3, 1), 2: (5, 2), 3: (8, 4)}
# personal track by candles earned (not spent)
HW_TRACK: tuple[tuple[int, str, object], ...] = (
    (150, "coins", 150),
    (400, "pack", "single"),
    (700, "coins", 300),
    (1000, "card", "haunted_ice"),
    (1400, "coins", 400),
    (1800, "pack", "standard"),
    (2300, "coins", 500),
    (2800, "card", "haunted_ice"),
    (3400, "pack", "standard"),
    (4200, "card", "haunted_ice"),
)
# daily free chest «Кошелёк или жизнь»: a calendar, day N of the event always gives the same
HW_CHEST: tuple[tuple[str, object], ...] = (
    ("coins", 100),
    ("candles", 30),
    ("coins", 120),
    ("pack", "single"),
    ("coins", 150),
    ("candles", 40),
    ("card", "haunted_ice"),  # day 7
    ("coins", 120),
    ("candles", 40),
    ("pack", "single"),
    ("coins", 150),
    ("candles", 50),
    ("coins", 200),
    ("card", "haunted_ice"),  # day 14
    ("pack", "standard"),
)
HW_FINAL_TOP_LEGEND = 10  # Hellebuyck 79
HW_FINAL_TOP_CARD = 100  # places 11–100: a Haunted Ice card
HW_FINAL_WIN_COINS = 300  # everyone who beat the Fog King at least once
HW_LEGEND_TEMPLATE = "haunted_ice_legend:CUSTOM_014"
# Halloween early access, on sale a week before the start: 2 Haunted Ice cards the player chooses,
# an exclusive card (only in this bundle), the Halloween theme and candles. Nothing random.
HW_BUNDLE_PRICE_RUB = 480  # was 800; the same cut as «Земля Салавата» (500 → 300)
HW_BUNDLE_SALE = ("2026-10-10T21:00:00+00:00", HALLOWEEN_EVENT_END)  # 11.10 00:00 MSK – 02.11
HW_BUNDLE_PICKS = 2
HW_BUNDLE_EXCLUSIVE: str | None = (
    "haunted_ice_exclusive:CUSTOM_015"  # only in this bundle
)
HW_BUNDLE_CANDLES = 500


# --- «Путь в Зал славы»: career points = every card point ever won (never lost) --------------
# Hidden until the release (06.10 14:30 МСК); points keep counting before it, rewards wait.
CAREER_START = "2026-10-06T11:30:00+00:00"
CAREER_RANKS: tuple[tuple[int, str], ...] = (
    (0, "Дворовый лёд"),
    (2_000, "Юниор"),
    (5_000, "Фарм-клуб"),
    (15_000, "Основа"),
    (30_000, "Капитан"),
    (50_000, "Звезда"),
    (80_000, "Легенда"),
    (100_000, "Зал славы"),
)
# (career points, kind, value): coins | singles (cards one by one) | pack (3-card packs) |
# totw | exclusive (career card template id, untradable)
CAREER_STEPS: tuple[tuple[int, str, object], ...] = (
    (500, "coins", 100),
    (1_000, "singles", 1),
    (1_500, "coins", 150),
    (2_000, "singles", 1),
    (3_000, "coins", 200),
    (4_000, "pack", 1),
    (5_000, "exclusive", "career:CUSTOM_016"),
    (6_000, "coins", 250),
    (7_500, "singles", 2),
    (9_000, "coins", 300),
    (10_000, "pack", 1),
    (12_500, "totw", 1),
    (15_000, "exclusive", "career:CUSTOM_017"),
    (17_500, "coins", 400),
    (20_000, "singles", 3),
    (22_500, "coins", 500),
    (25_000, "pack", 1),
    (30_000, "exclusive", "career:CUSTOM_018"),
    (35_000, "coins", 600),
    (40_000, "totw", 1),
    (45_000, "pack", 1),
    (50_000, "exclusive", "career:CUSTOM_019"),
    (57_500, "coins", 800),
    (65_000, "singles", 5),
    (72_500, "pack", 2),
    (80_000, "exclusive", "career:CUSTOM_020"),
    (87_500, "coins", 1000),
    (95_000, "totw", 1),
    (100_000, "exclusive", "career:CUSTOM_021"),
)


# --- Event «Steampunk» 16.11–30.11: gears, blueprints, equipment, craft --------------------------
SP_START = "2026-11-15T21:00:00+00:00"  # 16.11 00:00 MSK
SP_END = "2026-11-30T21:00:00+00:00"  # 01.12 00:00 MSK: gears, blueprints and equipment burn
SP_GEARS_WIN, SP_GEARS_LOSS = 5, 2
SP_GEAR_MATCHES_PER_DAY = 25  # only the first 25 rewarded matches of a Moscow day give gears
# gear shop (fixed prices, nothing random)
SP_BLUEPRINT_PRICE = 40
SP_CARD_PRICE = 120  # a Steampunk card the player chooses
SP_GEAR_PRICE = 30  # a chosen piece of equipment, steel
SP_UPGRADE_COST = {1: 40, 2: 80}  # gears: steel → brass → gold
SP_GEAR_SLOTS = 2  # pieces worn at once, each on its own card of the line
SP_MYTHIC_BLUEPRINTS = 1  # extra blueprint with the 6th daily trophy during the event
SP_TIER_NAMES = {1: "Сталь", 2: "Латунь", 3: "Золото"}
# code: (name, effect text, values per tier)
SP_GEAR: dict[str, tuple[str, str, tuple[float, float, float]]] = {
    "steam_shot": ("Паровой бросок", "гол в большинстве +{}%", (3, 5, 7)),
    "brass_pads": ("Латунные щитки", "пропущенные в меньшинстве −{}%", (3, 5, 7)),
    "pressure_valve": ("Клапан давления", "усталость при прессинге −{}%", (15, 25, 35)),
    "clockwork": ("Часовой механизм", "катание +{} в 3 и 4 отрезке", (2, 3, 4)),
    "boiler_mask": ("Маска-котёл", "вратарь +{} в овертайме и буллитах", (2, 3, 4)),
    "lucky_gear": ("Шестерня удачи", "шестерёнки за матч +{}%", (10, 15, 25)),
}
SP_CRAFT: tuple[tuple[str, int, int, str], ...] = (  # template, blueprints, gears, name
    ("steampunk_craft:CUSTOM_022", 5, 100, "Чарли Макэвой · 77"),
    ("steampunk_craft:CUSTOM_023", 7, 160, "Денис Гурьянов · 78"),
    ("steampunk_craft:CUSTOM_024", 10, 250, "Мэттью Ткачук · 80"),
)
# «Ранний доступ»: 2 Steampunk cards the player chooses, an exclusive card (only in this bundle),
# the Steampunk theme, gears and blueprints. Nothing random.
SP_BUNDLE_PRICE_RUB = 800
SP_BUNDLE_SALE = ("2026-11-08T21:00:00+00:00", SP_END)  # 09.11 00:00 MSK (a week early) – end
SP_BUNDLE_POST_AT = "2026-11-09T09:00:00+00:00"  # 09.11 12:00 MSK: the early access post + video
SP_START_POST_AT = "2026-11-16T09:00:00+00:00"  # 16.11 12:00 MSK: the event post + guide video
SP_BUNDLE_PICKS = 2
SP_BUNDLE_EXCLUSIVE: str | None = "steampunk_exclusive:CUSTOM_025"  # only in this bundle
SP_BUNDLE_GEARS = 100
SP_BUNDLE_BLUEPRINTS = 3

# «Земля Салавата»: two exclusive fire cards (only in this bundle), the Bashkortostan theme and
# coins. Not tied to an event. Nothing random.
BS_BUNDLE_TITLE = "Земля Салавата"
BS_BUNDLE_PRICE_RUB = 300  # was 500
BS_BUNDLE_SALE = ("2026-10-11T21:00:00+00:00", "2026-11-30T21:00:00+00:00")  # 12.10 – 30.11 MSK
BS_BUNDLE_EXCLUSIVES: tuple[str, ...] = (
    "bashkortostan_exclusive:CUSTOM_026",
    "bashkortostan_exclusive:CUSTOM_027",
)
BS_BUNDLE_COINS = 5000
# Event «Земля Салавата»: Marat Khusnutdinov 77 for 25 rewarded wins (any mode that pays a match
# reward) between the dates; claimed once on the event screen.
BS_EVENT_TITLE = "Земля Салавата"
BS_EVENT_START = "2026-10-10T21:00:00+00:00"  # 11.10 00:00 MSK
BS_EVENT_END = BS_BUNDLE_SALE[1]  # 01.12 00:00 MSK
BS_EVENT_WINS = 25
BS_EVENT_CARD = "bashkortostan:CUSTOM_028"
# the only Telegram account that may give the bundle by hand (/bs_bundle), admin or not
BS_BUNDLE_GIVER_TG_ID = 0

# --- Transfers (collection «transfers»): a card for every real transfer of the 26/27 window -----
# «Трансферная сборка»: hand in TRANSFER_SBC_COUNT usual cards of the player's old club and get
# his Transfers card, once. (template id, name in Russian, old club as in the default cards,
# old club in Russian)
TRANSFER_SBC_COUNT = 3
TRANSFER_SBC: tuple[tuple[str, str, str, str], ...] = ()
# One Transfers card in the shop for every player, once. The card is fixed for each player and
# shown before taking it (nothing is drawn at the moment of taking). 12.10 18:00 – 26.10 MSK.
TRANSFER_GIFT = ("2026-10-12T15:00:00+00:00", "2026-10-26T21:00:00+00:00")

# --- «Неделя подарков»: a gift in the shop every Moscow day of the week, the same for everyone and
# known in advance. A day's gift can be taken only on its day. Starts 13.10 12:00 MSK (the post to
# every player goes out at the same moment), ends 20.10 00:00 MSK.
# --- Promo (collection «promo»): a card per blogger, given by his promo code -----------------
# Link t.me/<bot>?start=p_<CODE> or /promo <CODE>. Every code: one blogger card (level 0), once
# per account, at most `limit` activations in total, optional end (UTC ISO). Codes are upper case
# latin letters and digits. code -> {"card": template id, "blogger": "@handle", "limit": n, "until"}
PROMO_CODES: dict[str, dict] = {}

GIFT_WEEK_START = "2026-10-13T09:00:00+00:00"
GIFT_WEEK_FIRST_DAY = "2026-10-13"  # Moscow date of day 1
GIFT_WEEK: tuple[tuple[str, object], ...] = (
    ("coins", 1000),
    ("pack", "standard"),
    ("pack", "pick74"),
    ("pass_xp", 300),
    ("coins", 1500),
    ("pack", "pick75"),
    ("card", "totw"),
)
# until payments are on, «Купить» opens a chat with the seller with this text typed in
BS_BUNDLE_SELLER = ""
BS_BUNDLE_SELLER_TEXT = "Привет. Хочу купить башкирский бандл!"
# RRHL Cards Pass+ alone (without RRHL Cards+), for the current pass season; sold by hand like the
# bundles until the provider is on, given with /give_pass. Nothing random and no coins in it.
PASS_PLUS_PRICE_RUB = 500
# «Рывок» (seasons with PASS_RULES): RRHL Cards Pass+ and PASS_BOOST_LEVELS levels at once, by the
# season's curve from where the player is, once a season. Sold by hand like Pass+.
PASS_BOOST_PRICE_RUB = 799
PASS_BOOST_LEVELS = 10
PASS_S2_POST_AT = "2026-11-01T07:00:00+00:00"  # 01.11 10:00 MSK: the post at the start
# what «Купить» types in the chat with the seller, per offer sold by hand
SELLER_TEXTS = {
    "bs_bundle": BS_BUNDLE_SELLER_TEXT,
    "hw_bundle": "Привет. Хочу купить «Набор Хэллоуина»!",
    "pass_plus": "Привет. Хочу купить RRHL Cards Pass+!",
    "pass_boost": "Привет. Хочу купить RRHL Cards Pass+ «Рывок»!",
    "starter": "Привет. Хочу купить «Стартовый набор»!",
    "gs_pack": "Привет. Хочу купить «Пак Global Series»!",
    "sp_bundle": "Привет. Хочу купить «Стимпанк · Ранний доступ»!",
}
# «Стартовый набор»: the first purchase only (an account that has bought nothing yet), once.
# Sold by hand like the bundles, given with /starter: the fire exclusive, a TOTW card to choose,
# an Elite pack with chances (opened at once, its odds are shown) and coins.
STARTER_TITLE = "Стартовый набор"
STARTER_PRICE_RUB = 199
STARTER_SALE_START = "2026-10-19T21:00:00+00:00"  # 20.10 00:00 MSK, no end
STARTER_POST_AT = "2026-10-20T09:00:00+00:00"  # the launch post, 20.10 12:00 MSK
STARTER_EXCLUSIVE = "tots_exclusive:CUSTOM_013"  # TOTS Rebirth 79, only here
STARTER_TOTW = ("card", "totw")  # a Team of the Week card to choose
STARTER_PACK = "elite"  # a pack with chances of COIN_PACKS
STARTER_COINS = 2000
# grant keys of what was bought for money: such an account is no longer a first buyer
PAID_GRANT_PREFIXES = (
    "bs:bundle:",
    "hw:bundle:",
    "sp:bundle:",
    "passplus:",
    "starter:",
    "gspack:",
)
# «Пак Global Series» (game/gseries.py): one random card of the three the player lacks, sold by
# hand, given with /gs_pack. The cards are exclusive: only in this pack, untradable.
GS_COLLECTION = "global_series"
GS_PACK_TITLE = "Пак Global Series"
GS_PACK_PRICE_RUB = 150
GS_PACK_SALE_START = "2026-11-14T00:00:00+00:00"  # no end
GS_PACK_POST_AT = "2026-11-15T08:30:00+00:00"  # the launch post, 15.11 11:30 MSK
GS_CARDS = (
    "global_series:CUSTOM_010",  # 83
    "global_series:CUSTOM_029",  # 82
    "global_series:CUSTOM_030",  # 82
)


# --- Shop (like Brawl Stars): daily cards, a free daily gift, paid offers -----------------------
# Daily cards: the same 3 cards for everyone, shown before buying, new at 00:00 MSK; RRHL Cards+
# adds a 4th. (min base OVR, max base OVR) per slot.
# Three daily cards: low, medium and high OVR.
SHOP_DAILY_SLOTS: tuple[tuple[int, int], ...] = (
    (65, 72),
    (73, 78),
    (79, 85),
)

# Exact base prices by the card's final OVR.
SHOP_CARD_PRICE = {
    **dict.fromkeys(range(65, 70), 700),
    **dict.fromkeys(range(70, 73), 1300),
    **dict.fromkeys(range(73, 76), 1700),
    **dict.fromkeys(range(76, 79), 2100),
    79: 2500,
    80: 2700,
    81: 3000,
    82: 4000,
    83: 5000,
    84: 7000,
    85: 10000,
}
# free daily gift: a calendar, nothing random. The same gift for everyone on a Moscow day,
# shown before taking it; the week repeats. (kind, value) by weekday, Monday first.
DAILY_GIFT: tuple[tuple[str, object], ...] = (
    ("coins", 100),
    ("coins", 150),
    ("pass_xp", 150),
    ("pack", "single"),
    ("coins", 200),
    ("pass_xp", 200),
    ("pack", "standard"),
)


# Paid offers (early access, Cap Hit, RRHL Cards+ banner) stay hidden until the payment provider
# is connected; the bundles can still be given by admins (/hw_bundle, /sp_bundle, /bs_bundle).
PAYMENTS_ON = False


# --- Credits (like Brawl Stars): earned by playing, spent on a card the player picks himself ------
# Never sold for money and nothing random: a fixed price for a card the player sees in advance.
# credits come only from the road to the Hall of Fame and from card upgrades
CREDITS_UPGRADE = (20, 40, 60, 90, 140)  # for reaching +1 .. +5


def career_credits(need: int) -> int:
    """Credits for a step of the road to the Hall of Fame (more for the far steps)."""
    return 100 if need <= 10_000 else (150 if need <= 50_000 else 250)


CREDIT_PRICES = {72: 500, 73: 600, 74: 750, 75: 900, 76: 1200, 77: 1600, 78: 2000}
# the road: 30 cards from cheap to dear (each card once). TOTS Rebirth is only here: the
# 24 others are a taste of the collection, not a way to collect all of it
CREDIT_ROAD = (
    "default:CUSTOM_031",
    "default:CUSTOM_032",
    "default:CUSTOM_033",
    "default:CUSTOM_034",
    "default:CUSTOM_035",
    "default:CUSTOM_036",
    "default:CUSTOM_037",
    "default:CUSTOM_038",
    "default:CUSTOM_039",
    "default:CUSTOM_007",
    "default:CUSTOM_040",
    "default:CUSTOM_041",
    "default:CUSTOM_042",
    "default:CUSTOM_006",
    "totw:CUSTOM_043",
    "totw:CUSTOM_044",
    "totw:CUSTOM_045",
    "default:CUSTOM_046",
    "totw:CUSTOM_047",
    "prediction_pass:CUSTOM_048",
    "totw:CUSTOM_049",
    "tots:CUSTOM_050",
    "totw:CUSTOM_051",
    "tots:CUSTOM_052",
    "tots:CUSTOM_026",
    "prediction_pass:CUSTOM_053",
    "prediction_pass:CUSTOM_054",
    "tots:CUSTOM_055",
    "tots:CUSTOM_056",
    "tots:CUSTOM_057",
)


# --- Squad building challenges «Сборки» (game/sbc.py): hand in usual cards, get a known reward ---
# Nothing random: conditions, reward and the exact cards are shown before confirming.
# repeat: once | daily | weekly (Moscow time; a week starts on Monday).
SBC: tuple[dict, ...] = (
    {
        "code": "first",
        "title": "Первая сборка",
        "repeat": "once",
        "count": 3,
        "rewards": (("pack", "pick75"), ("coins", 200)),
    },
    {
        "code": "daily",
        "title": "Сборка дня",
        "repeat": "daily",
        "count": 5,
        "rewards": (("pack", "pick75"),),
    },
    {
        "code": "club",
        "title": "Клубная тройка",
        "repeat": "daily",
        "count": 3,
        "same_club": True,
        "min_each": 70,
        "rewards": (("pack", "pick75"), ("coins", 300)),
    },
    {
        "code": "nhl",
        "title": "Звено НХЛ",
        "repeat": "weekly",
        "count": 6,
        "league": "NHL",
        "min_avg": 72,
        "rewards": (("card", "totw"),),
    },
    {
        "code": "khl",
        "title": "Звено КХЛ",
        "repeat": "weekly",
        "count": 6,
        "league": "KHL",
        "min_avg": 72,
        "rewards": (("card", "totw"),),
    },
    {
        "code": "line",
        "title": "Полное звено",
        "repeat": "weekly",
        "count": 6,
        "positions": ("LW", "C", "RW", "LD", "RD", "G"),
        "min_avg": 73,
        "rewards": (("card", "first_ice"),),
    },
    {
        "code": "live",
        "title": "LIVE-форма",
        "repeat": "weekly",
        "count": 5,
        "min_avg": 72,
        "rewards": (("card", "live"),),
    },
    {
        "code": "totm",
        "title": "Команда месяца",
        "repeat": "monthly",
        "count": 6,
        "positions": ("LW", "C", "RW", "LD", "RD", "G"),
        "min_avg": 74,
        "rewards": (("card", "totm"),),
    },
    {
        "code": "vets",
        "title": "Ветераны",
        "repeat": "weekly",
        "count": 4,
        "min_each": 74,
        "rewards": (("card", "prediction_pass"),),
    },
    {
        "code": "elite",
        "title": "Элита",
        "repeat": "once",
        "count": 8,
        "min_avg": 74,
        "rewards": (("card", "prediction_pass"), ("coins", 1000)),
    },
    {
        "code": "legend",
        "title": "Легенда",
        "repeat": "once",
        "count": 10,
        "min_each": 75,
        "rewards": (("card", "prediction_pass"), ("card", "prediction_pass"), ("coins", 2000)),
    },
)

# --- Sales: coin prices (cards of the day, choices for coins, upgrades) for a fixed period ------
# (start UTC, end UTC, percent off, title, scope). Scopes: shop (cards of the day and choices for
# coins) and upgrade. Nothing is sold for money here; RRHL Cards+ discount applies on top.
SALES: tuple[tuple[str, str, int, str, str], ...] = (
    ("2026-10-08T21:00:00+00:00", "2026-10-11T21:00:00+00:00", 30, "Скидки выходного дня", "shop"),
    (
        "2026-10-08T21:00:00+00:00",
        "2026-10-11T21:00:00+00:00",
        25,
        "Скидки выходного дня",
        "upgrade",
    ),
)

# --- Official creators (game/creators.py, tournaments.py, giveaways.py) --------------------------
# Prizes in these tables are paid by the game; a creator only picks from them. Rewards are
# (kind, value) pairs for loot.grant. The creator's exclusive card (Creators · Green) is never a
# prize: only the creator himself gets it, when an admin binds it (/creator_card). Giveaways can
# also be funded by the creator himself: his own coins or cards (GIVEAWAY_OWN_*), held by the bot
# from the creation until the draw.
CREATOR_APPLY_MIN_MATCHES = 10  # who may apply: a real player of the bot
CREATOR_APPLY_COOLDOWN_DAYS = 7  # after a declined application
CREATOR_APPLICATION_MAX_CHARS = 700

# Tournaments: single elimination, free entry, the bracket of 8, 16 or 32 players.
TOURNAMENT_SIZES = (8, 16, 32)
TOURNAMENT_MIN_PLAYERS = 4  # fewer confirmed at the start → the tournament is cancelled
TOURNAMENT_CHECKIN_MINUTES = 15  # check-in opens this long before the start
TOURNAMENT_ENTRY_MIN_MATCHES = 10  # anti multi-account: a played account
TOURNAMENT_ENTRY_MIN_AGE_DAYS = 2
TOURNAMENT_WALKOVER_MINUTES = 5  # a player busy in another match this long loses the game
TOURNAMENT_PER_WEEK = 3  # per creator, by start time within 7 days
TOURNAMENT_OPEN_AT_ONCE = 2  # per creator: not started yet or running
TOURNAMENT_START_CHOICES = (30, 60, 120, 180)  # minutes from now, plus the evening slots below
TOURNAMENT_EVENING_SLOTS_MSK = (19, 20, 21)  # today (or tomorrow if passed) at HH:00 MSK
TOURNAMENT_RULES = {
    "open": "Открытый: любое звено",
    "ovr75": "Звено до OVR 75: каждая карта не выше 75",
    "nhl": "Только НХЛ: все 6 карт из НХЛ",
    "khl": "Только КХЛ: все 6 карт из КХЛ",
}
TOURNAMENT_RULE_MAX_OVR = 75
# Prize table by the number of players who really started (not the planned size), so a small
# tournament never pays a big prize. Places: 1, 2, 3 (both semi-final losers), 5 (quarter-final
# losers), 9 (round of 16 losers). Every player who started also gets TOURNAMENT_PARTICIPATION.
TOURNAMENT_PRIZES: tuple[tuple[int, dict[int, tuple[tuple[str, object], ...]]], ...] = (
    (
        4,  # 4–7 players: a small cup
        {
            1: (("pack", "pick75"), ("coins", 1000)),
            2: (("pack", "pick74"), ("coins", 500)),
            3: (("coins", 300),),
        },
    ),
    (
        8,
        {
            1: (("card", "totw"), ("coins", 1500)),
            2: (("pack", "pick75"), ("coins", 800)),
            3: (("pack", "pick74"), ("coins", 400)),
        },
    ),
    (
        16,
        {
            1: (("card", "totw"), ("coins", 2500)),
            2: (("pack", "pick75"), ("coins", 1200)),
            3: (("pack", "pick75"), ("coins", 600)),
            5: (("pack", "pick74"), ("coins", 300)),
        },
    ),
    (
        32,
        {
            1: (("card", "totw"), ("pack", "pick75"), ("coins", 4000)),
            2: (("card", "totw"), ("coins", 2000)),
            3: (("pack", "pick75"), ("coins", 1000)),
            5: (("pack", "pick74"), ("coins", 500)),
            9: (("pack", "pick72"), ("coins", 250)),
        },
    ),
)
TOURNAMENT_PARTICIPATION = ("coins", 150)
TOURNAMENT_HOST_REWARD = ("coins", 500)  # the creator, for a tournament of 8+ that finished

# Giveaways: the creator picks a prize, the number of winners and the duration.
GIVEAWAY_PRIZES: dict[str, dict] = {
    "coins1000": {"title": "1000 монет", "reward": ("coins", 1000), "max_winners": 10},
    "pick74": {"title": "Карта на выбор до 74", "reward": ("pack", "pick74"), "max_winners": 5},
    "pick75": {"title": "Карта на выбор до 75", "reward": ("pack", "pick75"), "max_winners": 3},
    "totw": {"title": "Карта Team of the Week", "reward": ("card", "totw"), "max_winners": 1},
}
# Funded by the creator: «own_coins» (an amount per winner, taken from his balance at creation)
# and «own_cards» (1 to GIVEAWAY_OWN_CARDS_MAX of his tradable cards, one per winner). What is
# not won (fewer players than prizes, a cancel) goes back to him.
GIVEAWAY_OWN_COINS_CHOICES = (100, 300, 500, 1000, 3000)
GIVEAWAY_OWN_CARDS_MAX = 5
GIVEAWAY_OWN_TITLES = {"own_coins": "Монеты креатора", "own_cards": "Карты креатора"}
GIVEAWAY_WINNER_CHOICES = (1, 3, 5, 10)
GIVEAWAY_DURATIONS_HOURS = (1, 6, 24, 72)
GIVEAWAY_PER_WEEK = 2  # game-funded giveaways per creator, by creation time
GIVEAWAY_OPEN_AT_ONCE = 2  # open giveaways per creator, any funding
GIVEAWAY_ENTRY_MIN_MATCHES = 3  # and the account existed before the giveaway was created

# «Поддержи креатора»: every rewarded match of a supporter gives his creator points.
SUPPORT_POINTS_MATCH = 1
SUPPORT_POINTS_WIN = 2  # instead of SUPPORT_POINTS_MATCH for a win
SUPPORT_LOCK_DAYS = 7  # the supported creator can be changed once a week
# Month results (Moscow month), paid on the 1st: the creator accounts of the top 3 and every
# supporter of the winner who brought him at least SUPPORT_FAN_MIN_POINTS that month.
SUPPORT_MONTH_TOP: tuple[tuple[tuple[str, object], ...], ...] = (
    (("coins", 5000), ("card", "totw")),
    (("coins", 3000), ("pack", "pick75")),
    (("coins", 2000), ("pack", "pick74")),
)
SUPPORT_FAN_MIN_POINTS = 20
SUPPORT_FAN_REWARD = (("pack", "pick74"),)


# --- Packs for coins with chances (paid only with coins, never with rubles or Stars) -----------
# Every card of a pack is drawn by its own roll: first the tier by the pack's odds (shown to the
# player in full), then a card of that tier. Pools are the usual pack cards by base OVR (stand-ins
# until the pack series is drawn). Pity: a pack after PACK_PITY_EVERY - 1 packs in a row without
# an elite card always has one; the counter is shown in the shop.
PACK_TIERS: dict[str, tuple[str, str, int, int]] = {
    "common": ("обычная", "default", 65, 69),
    "rare": ("редкая", "default", 70, 74),
    "mythic": ("мифическая", "default", 75, 79),
    "elite": ("элитная", "default", 80, 85),
}

RANDOM_PACKS = {
    "common": {
        "title": "Обычный пак",
        "price": 500,
        "odds": {
            "common": 54,
            "rare": 40,
            "mythic": 4,
            "elite": 1,
            "new_year": 1,
        },
    },
    "rare": {
        "title": "Редкий пак",
        "price": 1200,
        "odds": {
            "rare": 77,
            "mythic": 15,
            "elite": 5,
            "new_year": 3,
        },
    },
    "elite": {
        "title": "Элитный пак",
        "price": 3500,
        "odds": {
            "mythic": 68,
            "elite": 25,
            "new_year": 7,
        },
    },
    "new_year": {
        "title": "Новогодний пак",
        "price": 300000,
        "odds": {
            "common": 95,
            "new_year": 5,
        },
    },
}
PACK_PITY_TIER = "elite"
PACK_PITY_EVERY = 10  # the 10th pack in a row without an elite (or better) card has one for sure


# --- Daily tournament of RRHL Cards (no creator): every day at 21:00 MSK, free --------------------
DAILY_TOURNAMENT_HOUR_MSK = 21
DAILY_TOURNAMENT_SIZE = 16
DAILY_TOURNAMENT_RULE = "open"
DAILY_TOURNAMENT_TITLE = "Вечерний кубок RRHL Cards"
DAILY_TOURNAMENT_REMIND_MINUTES = 10  # a reminder to every entrant before the start
# (min players who started, places -> rewards), like TOURNAMENT_PRIZES: a small cup pays little,
# so a few accounts cannot share the full prizes every evening
DAILY_TOURNAMENT_PRIZES: tuple[tuple[int, dict[int, tuple[tuple[str, object], ...]]], ...] = (
    (4, {1: (("coins", 600),), 2: (("coins", 300),)}),
    (8, {1: (("coins", 1000),), 2: (("coins", 600),), 3: (("coins", 300),)}),
    (
        12,
        {
            1: (("coins", 1500), ("pack", "pick74")),
            2: (("coins", 1000),),
            3: (("coins", 600),),
            5: (("coins", 300),),  # places 5–8
        },
    ),
)


# --- Event «Охота за элитой»: tokens for playing, steps with free packs, top-10 ------------------
HUNT_TITLE = "Охота за элитой"
HUNT_START = "2026-10-19T16:00:00+00:00"  # 19.10 19:00 MSK, before the evening cup
HUNT_END = "2026-10-27T21:00:00+00:00"  # 28.10 00:00 MSK (7 days)
HUNT_POST_AT = HUNT_START  # the start post goes out at the start
HUNT_TOKENS_WIN = 1  # a rewarded ranked win
HUNT_TOKENS_CUP = 3  # played in «Вечерний кубок RRHL Cards»
HUNT_TOKENS_CUP_WIN = 10  # won it
# (tokens, reward kind, value): coins, or a free pack with chances (coin pack kind)
HUNT_STEPS: tuple[tuple[int, str, object], ...] = (
    (5, "coins", 300),
    (15, "coin_pack", "common"),
    (30, "coin_pack", "rare"),
    (50, "coin_pack", "elite"),
)
# --- Event «Элита RRHL Cards»: the pink avatar of the community, 72 hours ------------------------
# A player whose Telegram avatar is pink (game/elite.py pink_share) joins the elite: the start card
# at once, then 🩷 for matches and a daily check of the avatar. 🩷 are spent in the event shop;
# the shop and every claim re-check the avatar. Shared goals by the number of the elite give
# every elite player a reward; the top by earned 🩷 gets the cards of the top.
ELITE_TITLE = "Элита RRHL Cards"
ELITE_START = "2026-11-03T07:00:00+00:00"  # 03.11 10:00 MSK (started at once)
ELITE_END = "2026-11-06T07:00:00+00:00"  # 06.11 10:00 MSK (72 hours)
ELITE_LAST_POST_AT = "2026-11-06T05:00:00+00:00"  # 06.11 08:00 MSK: the last 2 hours
ELITE_SHOP_GRACE_HOURS = 24  # the shop and the goals stay open a day after the end
ELITE_POST_AT = ELITE_START
ELITE_PINK_SHARE = 0.12  # pink pixels of an avatar: the community one ≈20 %, plain photos ≤ 9 %
ELITE_HEARTS_PVP_WIN = 2
ELITE_HEARTS_PVP_LOSS = 1
ELITE_HEARTS_BOT = 1
ELITE_HEARTS_DAILY = 5  # «Отметиться»: once a Moscow day, with the avatar still pink
ELITE_START_CARD = "elite:CUSTOM_058"  # 74, at the entry
ELITE_GOAL_CARD = "elite_gold:CUSTOM_042"  # 80, the goal of 40 avatars
ELITE_TOP_CARD = "elite_crown:CUSTOM_057"  # 82, the one card of the top-1
ELITE_THEME = "elite"
# code: (title, price in 🩷, limit, reward kind, value)
ELITE_SHOP: dict[str, tuple[str, int, int, str, object]] = {
    "pick77": ("Карта Элиты 77 на выбор", 60, 1, "card", "elite_pick"),
    "pick75": ("Карта до 75 на выбор", 35, 2, "pack", "pick75"),
    "rare": ("Редкий пак", 20, 3, "coin_pack", "rare"),
    "coins": ("500 монет", 10, 5, "coins", 500),
    "xp": ("+500 опыта звену", 8, 10, "lineup_xp", 500),
}
# (players of the elite, reward kind, value, title): given to every elite player on the screen
ELITE_GOALS: tuple[tuple[int, str, object, str], ...] = (
    (10, "coins", 500, "500 монет"),
    (20, "coin_pack", "rare", "Редкий пак"),
    (30, "theme", ELITE_THEME, "оформление «Элита RRHL Cards»"),
    (40, "template", ELITE_GOAL_CARD, "Пастрняк 80 · Элита RRHL Cards"),
)
# place (and the places below it down to the next key): reward kind, value, title
ELITE_TOP: dict[int, tuple[str, object, str]] = {
    1: ("template", ELITE_TOP_CARD, "Макдэвид 82 · единственная на сервере"),
    2: ("card", "elite_pick", "карта Элиты 77 на выбор"),  # places 2–5
    6: ("coins", 1000, "1000 монет"),  # places 6–20
}
ELITE_TOP_SIZE = 20
# --- HYPER cards: an exclusive that grows with matches, then a super version for coins ---------
# Every player takes the exclusive card once for free. It starts at its base OVR and grows +1
# at the HYPER_LEVEL_MATCHES of its owner since he took it, up to +HYPER_MAX_LEVEL.
# At that level the owner can buy HYPER: +2 OVR more (level HYPER_LEVEL) and its ability (a
# team-wide match effect, sim gear code in sim/engine.py). Coins and card XP never upgrade it.
# The ability is a button in the match, once per match, for one period (sim/engine.py
# IRON_CAPTAIN_*): about +2.5 % wins, as much as +4 OVR on one card.
HYPER_MAX_LEVEL = 10  # growth by matches: 70 -> 80
# matches since taking the card for +1..+10: a quick start (+1 every 25 matches up to +5, about a
# week of play) to get the player hooked, then +1 every 100 matches
HYPER_LEVEL_MATCHES = (25, 50, 75, 100, 125, 225, 325, 425, 525, 625)
HYPER_LEVEL = 12  # HYPER: +2 OVR over the top level
HYPER_CARDS: dict[str, dict] = {
    "hyper:CUSTOM_059": {
        "title": "Панин · 1000 матчей в КХЛ",
        # a player at +10 earned about 35 000 coins on those 1000 matches; a TOTW card upgraded to
        # +5 costs about 9 000; HYPER gives +2 OVR and the ability (about +4 OVR more)
        "price": 15_000,
        "ability": "iron_captain",
        "ability_title": "Железный капитан",
        "ability_text": "раз за матч, на выбранный период: команда устаёт вдвое медленнее, "
        "а соперник на 25 % реже забивает в большинстве",
    },
}


def ability_title(code: str) -> str:
    """«Железный капитан» for "iron_captain" (the title of the HYPER card that has it)."""
    return next((c["ability_title"] for c in HYPER_CARDS.values() if c["ability"] == code), code)


# --- LIVE: cards that follow the real player (game/live.py) ------------------------------------
# The level of a LIVE card is the form of the real player: points in his last LIVE_FORM_GAMES
# games (wins for a goalie), up to +LIVE_MAX_FORM. It changes by itself both ways, coins and card
# XP never upgrade it. Every player takes LIVE_FREE once for free (the weakest card of the set).
LIVE_START = "2026-10-26T09:00:00+00:00"  # 26.10 12:00 MSK: shop, packs, SBC and the post
# the form syncs before the start, so the cards come out with a real form
LIVE_FORM_GAMES = 5
LIVE_MAX_FORM = 5
LIVE_SYNC_MINUTES = 60
LIVE_FREE = "live:CUSTOM_060"  # never in packs, the shop or SBC rewards' pools
# «LIVE карта дня» in the shop: one LIVE card a day, the same for everyone, once per player
LIVE_SHOP_PRICE = {72: 2500, 73: 3500, 74: 4500, 75: 6000}
# before LIVE_START the LIVE share of a pack goes back to the tier it was taken from
LIVE_PACK_FROM = {"common": "common", "rare": "common", "elite": "rare"}
# template -> (source, player id at the source, KHL team id at the source or 0): NHL ids from
# api-web.nhle.com, KHL ids and team ids from the KHL mobile API (khl.api.webcaster.pro)
LIVE_CARDS: dict[str, tuple[str, int, int]] = {}


# --- Partner contest «RRHL Cards»: subscribe to three channels, play, win a collab card -----
# A player joins once (subscriptions checked by the bot when he presses «Участвую», at least
# CONTEST min_matches played, new accounts welcome). Tickets: 1 + 1 for every matches_per_ticket
# matches played after joining, at most max_tickets. At the end the bot draws `winners` players
# by tickets (no one twice) and gives each the prize card once.
CONTEST: dict = {
    "code": "community",
    "title": "Розыгрыш RRHL Cards",
    "chats": (),
    # the bot must be an admin of every channel above before the start (getChatMember)
    "start": "2026-10-20T17:00:00+00:00",  # 20.10 20:00 MSK, with the post in our channel
    "end": "2026-10-25T09:00:00+00:00",  # 25.10 12:00 MSK
    "winners": 2,
    "prize": "collab:CUSTOM_061",
    "prize_title": "Награда турнира",
    "card_title": "Карта турнира",
    "partner_admin": "",  # gives the stick tape in Puck to the winners
    "min_matches": 3,
    "matches_per_ticket": 5,
    "max_tickets": 10,
}

HUNT_TOP = 10
HUNT_TOP_REWARD: tuple[str, object] = ("card", "totw")  # a Team of the Week card to choose
HUNT_TOP_REWARD_TITLE = "карта Team of the Week на выбор"


# Trades: card ↔ card or card ↔ coins (at least one card in a deal), no commission.
TRADE_MAX_COINS = 20_000  # one side at most
TRADE_COIN_STEPS = (100, 1000, 5000)  # buttons in the trade room
# who may pay coins in a trade: no fresh accounts pouring their coins into a main one
TRADE_COINS_MIN_MATCHES = 30
TRADE_COINS_MIN_DAYS = 2

# --- RRHL Cards team cards (collection «staff», Card Studio «Staff · Seraph») -----------------------
# A personal card of every team member: the player he chose, the role on a gold scroll. Its OVR
# follows the strongest card of the game: the best base OVR of every other collection minus the
# role's «below» (the Owner card is that maximum and comes fully upgraded). Stats are the OVR plus
# the role's shape (SKT, SHT, PAS, HND, DEF, PHY). scripts/build_staff_cards.py writes base_ovr and
# stats into data/catalog.json and renders the six levels; tests/test_staff.py fails when a stronger
# card is added without running it. The card goes once to the account with that Telegram id
# (staff.grant_due in the runner), cannot be traded or sold.
STAFF_ROLES: dict[str, dict] = {
    "owner": {"title": "OWNER", "below": 0, "level": 5, "shape": (2, 3, 1, 2, -3, -1)},
    "head_admin": {"title": "HEAD ADMIN", "below": 3, "level": 0, "shape": (0, -1, 2, 0, 1, -2)},
    "admin": {"title": "ADMIN", "below": 4, "level": 0, "shape": (-1, -4, -1, 0, 5, 3)},
    "recruiter": {"title": "RECRUITER", "below": 5, "level": 0, "shape": (5, -2, 2, 0, -4, -4)},
    "tester": {"title": "TESTER", "below": 5, "level": 0, "shape": (-2, 2, -1, 5, -3, -3)},
}
# template id -> (role, Telegram id of the member; None until known: nobody gets it yet)
STAFF_CARDS: dict[str, tuple[str, int | None]] = {}
STAFF_GRANT_EVERY_MINUTES = 10

# --- «Trick or Treating» (31.10 MSK, one day, inside Halloween) ----------------------------------
# Every player walks his own street of TRICK_DOORS houses. Knocks come from matches (people more
# than bots). Behind a door (decided by the server from player, street and door, so pressing again
# changes nothing): Treat — candies at once; Trick — a match against the street ghosts (no rating);
# a surprise — a bag of candies and a pack. The last house is haunted: a stronger ghost team and a
# big bag. After the last house a new street opens: stronger ghosts, more candies. Candies are the
# day's race (event_points under TRICK_CODE); prizes are paid once after the end.
TRICK_CODE = "trick_2026"
TRICK_TITLE = "Trick or Treating"
TRICK_START = "2026-10-30T21:00:00+00:00"  # 31.10 00:00 MSK
TRICK_END = "2026-10-31T21:00:00+00:00"  # 01.11 00:00 MSK
TRICK_POST_AT = "2026-10-30T16:00:00+00:00"  # 30.10 19:00 MSK: the post «завтра Trick or Treating»
TRICK_REMIND_AT = "2026-10-31T08:30:00+00:00"  # 31.10 11:30 MSK: «в 12:00 первый ведьмин час»
TRICK_START_KNOCKS = 3
TRICK_KNOCKS_PVP_WIN = 2
TRICK_KNOCKS_PVP_LOSS = 1
TRICK_KNOCKS_BOT = 1  # a match against a bot or a boss
TRICK_DOORS = 13
TRICK_ODDS: tuple[tuple[str, int], ...] = (("treat", 55), ("trick", 35), ("surprise", 10))
TRICK_CANDIES = {
    "treat": 10,
    "trick_win": 30,
    "trick_loss": 5,
    "surprise": 40,
    "haunted_win": 80,
    "haunted_loss": 15,
}
TRICK_STREET_BONUS = 0.25  # +25 % candies on every next street
TRICK_GHOST_OVR = 70.0  # the ghost line on street 1
TRICK_GHOST_STEP = 1.5  # stronger on every next street
TRICK_GHOST_HAUNTED = 3.0  # the haunted house on top of that
TRICK_GHOST_MAX = 82.0
TRICK_GHOST_NAME = "Призраки улицы"
TRICK_WITCHING_MSK = (12, 18, 23)  # «Ведьмин час»: candies x2 for TRICK_WITCHING_MINUTES
TRICK_WITCHING_MINUTES = 20
TRICK_WITCHING_MULT = 2
TRICK_SURPRISE_PACK = "single"
TRICK_STREET_PACK = "standard"  # everyone who walks the first street to the end
TRICK_KING = "halloween_king:CUSTOM_062"  # «Король Хэллоуина», one on the server
TRICK_PRIZES: tuple[tuple[int, int, str, object], ...] = (  # places from, to, reward
    (1, 1, "template", (TRICK_KING, 0)),
    (2, 5, "card", "haunted_ice"),
    (6, 20, "coins", 1000),
)
TRICK_CHAT_TOP = 5

# --- «Розыгрыш мишек» (31.10, inside Halloween) ---------------------------------------------
# Everyone who played at least BEARS["min_matches"] finished matches between start and end (a match
# against a bot or a boss counts) is in the draw automatically; after the end the bot draws
# BEARS["winners"] winners once (admins never win), tells them and posts the result to our channel.
# The prize is given by hand: the admins get the winners' Telegram ids.
BEARS: dict = {
    "code": "bears_2026",
    "title": "Розыгрыш хэллоуинских мишек",
    "start": TRICK_START,  # 31.10 00:00 MSK: today's matches count
    # 31.10 22:00 MSK, not midnight: the prize may be taken off the gift shop at 00:00
    "end": "2026-10-31T19:00:00+00:00",
    "post_at": "2026-10-31T07:00:00+00:00",  # 10:00 MSK
    "winners": 3,
    "min_matches": 1,
}

# --- RRHL Cards MAKE: design contests of the players (game/make.py) ------------------------------
# A player downloads the template, draws his version and sends the picture in the section; up to
# MAKE_MAX_WORKS works per player and contest (he can delete one to free a place). Admins see
# every work, take one down or pick the winner; the prize card is drawn by hand. Contests run one
# after another.
MAKE_MAX_WORKS = 5
MAKE_REVIEW_DAYS = 14  # after the end the section still shows the contest and its result
MAKE_INPUT_MINUTES = 15  # after «Отправить работу» the pictures are taken as works
MAKE_MAX_BYTES = 10 * 1024 * 1024  # a picture sent as a file: Telegram photos are up to 10 MB
MAKE_CONTESTS: tuple[dict, ...] = (
    {
        "key": "ny27",
        "title": "Новогодний шаблон",
        "task": "Переделайте шаблон карточки под новогоднюю тематику. ИИ разрешён.",
        "prize": "эксклюзивная карта в вашем шаблоне и 200 звёзд Telegram",
        "start": "2026-10-31T00:00:00+00:00",
        "end": "2026-11-10T16:00:00+00:00",  # closed early by the owner on 10.11 (winner picked)
        "result": "01.12",
        "template": "make/ny27_template.png",
    },
    {
        "key": "free1",
        "title": "Свободная тема",
        "task": (
            "Нарисуйте свой шаблон карточки RRHL Cards — дизайн самой карты, в который потом можно "
            "поставить любого игрока: фон, рамка, плашки, шрифты, детали. Тема — любая: "
            "киберпанк, ретро, аниме, граффити, космос, хоррор, клуб мечты — решайте сами. "
            "Обязательно оставьте места под OVR и позицию, фото игрока, имя и клуб и шесть "
            "характеристик — как на нашем шаблоне. Оцениваем идею, исполнение и то, чтобы любой "
            "игрок на вашем шаблоне смотрелся круто. ИИ разрешён."
        ),
        "prize": "300 звёзд Telegram",
        # every player with a work in the gallery at the end (not taken down) gets the coins once
        "participation_coins": 1000,
        "start": "2026-11-11T07:00:00+00:00",  # 11.11 10:00 MSK (started at once)
        "end": "2026-11-13T07:00:00+00:00",  # 13.11 10:00 MSK: two days
        "result": "13.11",
        "template": "make/ny27_template.png",
    },
)


# --- «Альбом» (game/album.py): a permanent book of the cards a player owns ------------------
# Pages: every club of the usual cards (6 cards each, NHL and KHL apart) and every collection in
# ALBUM_COLLECTIONS. A page is done while the player owns every enabled card of it; its reward
# is given once (source key album:<page>). Personal collections (achievements, career, staff,
# creators) and one-card collections stay out.
ALBUM_COLLECTIONS: tuple[str, ...] = (
    "totw",
    "totm",
    "live",
    "cap_hit",
    "transfers",
    "first_line",
    "first_ice",
    "haunted_ice",
    "steampunk",
    "steampunk_craft",
    "prediction_pass",
    "tots",
    "valhalla",
    "valhalla_pass",
    "pass_plus",
    "nhl_make",
)
ALBUM_CLUB_REWARD: tuple[str, object] = ("coins", 300)  # one club page (6 usual cards)
ALBUM_LEAGUE_REWARD: tuple[str, object] = ("pack", "pick74")  # every club of a league
ALBUM_COLLECTION_COINS_PER_CARD = 150  # a collection page: coins by its size, within the bounds
ALBUM_COLLECTION_COINS = (500, 3000)
# The exclusive cards of the album (collection «album», untradable; scripts/build_album_cards.py):
# (code, condition, title, card). Conditions: ("pages", n) pages done, ("league", "NHL"|"KHL") every
# club of the league, ("all", None) every page. Each card once (source key album:ms:<code>).
ALBUM_MILESTONES: tuple[tuple[str, tuple[str, object], str, str], ...] = (
    ("p10", ("pages", 10), "10 страниц", "album:CUSTOM_063"),
    ("p25", ("pages", 25), "25 страниц", "album:CUSTOM_064"),
    ("khl", ("league", "KHL"), "все клубы КХЛ", "album:CUSTOM_065"),
    ("nhl", ("league", "NHL"), "все клубы НХЛ", "album:CUSTOM_046"),
    ("all", ("all", None), "весь альбом", "album:CUSTOM_021"),
)

# --- Clans (game/clans.py) ---------------------------------------------------------------------
# A clan: up to CLAN_MAX_MEMBERS players, created for CLAN_CREATE_PRICE coins. Rewarded ranked and
# tournament matches of a member bring points to his clan during a clan season; a match against a
# member of the same clan brings nothing. After leaving a clan a player waits CLAN_REJOIN_HOURS
# before joining another; the last CLAN_FREEZE_HOURS of a season nobody joins (no last-minute
# hopping into the winner). At the end the places are paid once to every member who brought at
# least CLAN_MIN_POINTS to the clan in that season and is still in it.
CLAN_CREATE_PRICE = 2000
CLAN_MAX_MEMBERS = 20
CLAN_NAME_MIN = 3
CLAN_NAME_MAX = 20
CLAN_REJOIN_HOURS = 24
CLAN_FREEZE_HOURS = 24
CLAN_MIN_POINTS = 15  # a member's own points in the season to get the clan's reward
# points of one match: (won, opponent is a person) -> points
CLAN_POINTS = {(True, True): 3, (False, True): 1, (True, False): 1, (False, False): 0}
# (code, title, start, end) in UTC; the end is the moment of the results
CLAN_SEASONS: tuple[tuple[str, str, str, str], ...] = (
    ("ny27", "Новогодний кубок кланов", "2026-12-31T21:00:00+00:00", "2027-01-31T21:00:00+00:00"),
)
# Clans and «Альбом» come out with the New Year update: until then every screen, command, button
# and link of theirs says when they open (the code is in production, hidden).
NEW_YEAR_RELEASE = "2026-12-31T21:00:00+00:00"  # 01.01 00:00 MSK
CLANS_OPEN_AT = NEW_YEAR_RELEASE
ALBUM_OPEN_AT = NEW_YEAR_RELEASE
# (first place, last place, rewards of every counted member)
CLAN_PRIZES: tuple[tuple[int, int, tuple[tuple[str, object], ...]], ...] = (
    (1, 1, (("coins", 5000), ("card", "totw"), ("plus", 7))),
    (2, 3, (("coins", 3000), ("pack", "pick75"))),
    (4, 10, (("coins", 1500), ("pack", "pick74"))),
)
# every other clan with at least CLAN_SEASON_MIN_SCORE points: a small reward to its counted members
CLAN_SEASON_MIN_SCORE = 150
CLAN_TAKING_PART: tuple[tuple[str, object], ...] = (("coins", 500),)

# --- Event «Neon Coast: Большой куш» (game/neon.py) ----------------------------------------------
# A week of the wanted level. A rewarded ranked/tournament win brings «грязный» cash by the stars
# the player has (NEON_WIN_CASH[stars]) and +1 star (up to 5; a win against a bot lifts them to 3 at
# most). A loss with NEON_ARREST_STARS or more is an arrest: half of the unlaundered cash burns,
# the stars go to 0; a loss with fewer stars only resets them. «Отмыть» moves the cash to the
# clean balance (the shop) and to `laundered` (the top and the shared goal), the stars go to 0.
# Three daily contracts (one match each) pay clean cash at once. Calibrated on ~20 players a
# day: ~55 laundered a day each, ~13 500 the server in 12 days; the last shared goal on day ~8
# (by the end even with a third fewer players).
NEON_TITLE = "Neon Coast: Большой куш"
NEON_START = "2026-11-07T13:00:00+00:00"  # 07.11 16:00 MSK (started at once)
NEON_END = "2026-11-19T21:00:00+00:00"  # 20.11 00:00 MSK: the whole of 19.11 counts
NEON_SHOP_GRACE_HOURS = 24  # the shop, the goals and the cards stay open a day after the end
NEON_WIN_CASH = (10, 12, 15, 20, 25, 30)  # a win with 0..5 stars
NEON_MAX_STARS = 5
NEON_BOT_MAX_STARS = 3  # a win against a bot never lifts the stars above this
NEON_ARREST_STARS = 3
NEON_ARREST_SHARE = 0.5  # the share of the unlaundered cash an arrest burns
NEON_CONTRACT_CASH = 10
NEON_CONTRACTS_PER_DAY = 3
# code: (title, the check on one match). The day's three rotate through this list by the date.
NEON_CONTRACTS: dict[str, str] = {
    "win_pvp": "Обыграй живого игрока",
    "shutout": "Победа всухую",
    "big_win": "Победа с разницей 3+ шайбы",
    "goals5": "Забей 5+ шайб в матче",
    "ot_win": "Победа в овертайме или по буллитам",
    "any_win": "Любая победа",
}
NEON_MAP_CONTRACTS = 25  # contracts done in the event for the Mission Map card (~37 possible)
NEON_MAP_CARD = "neon_map:CUSTOM_010"
NEON_TOP_CARD = "neon_crown:CUSTOM_066"
NEON_MIN_LAUNDERED = 30  # a participant of the shared goals (about two wins)
# code: (title, price in clean cash, limit, reward kind, value)
NEON_SHOP: dict[str, tuple[str, int, int, str, object]] = {
    "sunset": ("Neon Coast · Sunset 81 на выбор", 250, 1, "card", "neon_sunset"),
    "drive": ("Neon Coast · Night Drive 81 на выбор", 400, 1, "card", "neon_drive"),
    "loading": ("Neon Coast · Loading Screen 82 на выбор", 600, 1, "card", "neon_loading"),
    "coins": ("300 монет", 40, 10, "coins", 300),
    "xp": ("+500 опыта звену", 30, 10, "lineup_xp", 500),
}
# the server's laundered cash: (need, reward kind, value, title)
NEON_GOALS: tuple[tuple[int, str, object, str], ...] = (
    (1000, "coins", 500, "500 монет"),
    (3500, "coin_pack", "rare", "Редкий пак"),
    (6500, "pack", "pick75", "карта до 75 на выбор"),
    (9000, "card", "neon_sunset", "Neon Coast · Sunset 81 на выбор"),
)
NEON_TOP: dict[int, tuple[str, object, str]] = {
    1: ("template", NEON_TOP_CARD, "Айкел 82 · единственная на сервере"),
    2: ("card", "neon_wanted", "Ткачак 82 (Wanted) на выбор"),  # places 2–3
    4: ("coins", 1000, "1000 монет"),  # places 4–10
}
NEON_TOP_SIZE = 10
