"""All user-facing Russian texts. HTML parse mode; user-provided strings are escaped."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from html import escape

from hockey_bot.db.models import Match, User
from hockey_bot.game import economy
from hockey_bot.game.cards import OwnedCard
from hockey_bot.game.career import is_open as career_open
from hockey_bot.game.career import rank_of as career_rank
from hockey_bot.game.events import FINAL_REWARD_TEXT, EventView
from hockey_bot.game.stats import HistoryRow
from hockey_bot.game.users import SIDE_NAMES
from hockey_bot.sim.engine import ABILITY_CODES, REGULATION_SEGMENTS, SEGMENT_MINUTES
from hockey_bot.sim.ratings import team_ratings
from hockey_bot.sim.types import Lineup, MatchState, Side, SimEvent

TACTIC_NAMES = {"pressure": "Давление", "balance": "Баланс", "defense": "Оборона"}
SLOT_NAMES = {
    "LW": "Левый нап.",
    "C": "Центр",
    "RW": "Правый нап.",
    "LD": "Левый защ.",
    "RD": "Правый защ.",
    "G": "Вратарь",
}
STAT_SHORT = {"SKT": "СКР", "SHT": "БРС", "PAS": "ПАС", "HND": "ДРБ", "DEF": "ЗАЩ", "PHY": "СИЛ"}


def name(user: User | None) -> str:
    return escape(user.display_name if user else "Игрок")


def heart() -> str:
    """The 🩷 of «Элита FACEOFF» (premium emoji «heart» of data/ui_emoji.json when it is set)."""
    from hockey_bot.game.realsources import tg_emoji

    return tg_emoji("heart", "🩷")


def neon_match_line(h: dict) -> str:
    """The line of «Neon Coast: Большой куш» under a match result."""
    from hockey_bot.game.neon import stars_line

    if h.get("arrested"):
        line = f"Neon Coast: арест! Сгорело {h['arrested']} грязного кэша, розыск снят"
    elif h.get("cash"):
        line = f"Neon Coast: +{h['cash']} грязного кэша · розыск {stars_line(h['stars'])}"
    else:
        line = "Neon Coast: погоня сорвалась, розыск снят"
    if h.get("contracts"):
        line += f" · контракты: {', '.join(h['contracts'])} (+{h['contract_cash']} чистого)"
    return line


def icon(name: str, fallback: str) -> str:
    """Premium emoji (falls back to a normal one) in front of a screen title."""
    from hockey_bot.game.realsources import tg_emoji

    return tg_emoji(name, fallback) + " "


WELCOME = (
    icon("play", "🏒") + "<b>FACEOFF</b>\n\n"
    "Соберите звено НХЛ и КХЛ. Играйте против других тренеров и выбирайте тактику по ходу матча. Матч — около минуты.\n\n"
    "Сначала выберите сторону: НХЛ или КХЛ. Вы получите 6 карточек и 300 монет. "
    "Выбор определяет вашу команду в событии First Line. Сменить сторону нельзя."
)

HELP = (
    icon("help", "❓") + "<b>Как играть</b>\n\n"
    "• Звено — 6 карточек: LW, C, RW, LD, RD и вратарь.\n"
    "• Матч — 4 отрезка по ~15 секунд (по 15 игровых минут). Перед каждым отрезком вы и "
    "соперник тайно выбираете тактику. Выбор соперника виден только после расчёта.\n"
    "• Давление бьёт Баланс, Баланс бьёт Оборону, Оборона ловит "
    "Давление на контратаках. Давление сильнее утомляет звено.\n"
    "• Не успели выбрать — останется прошлая тактика (в первом отрезке — Баланс).\n"
    "• Иногда бот просит пройти короткую проверку (провести шайбу в ворота) — так мы "
    "защищаем рейтинг и награды от автокликеров.\n"
    "• Если живой соперник долго не находится, матч может сыграть соперник под управлением "
    "компьютера — награды те же.\n"
    "• Удаления дают большинство. Проигрывая в концовке, команда без Обороны снимает "
    "вратаря. Ничья — овертайм 3 на 3, затем буллиты.\n"
    "• Сила звена зависит от характеристик, позиций, сыгранности (одноклубники) и усталости.\n"
    "• Карточки звена получают опыт в каждом матче. Улучшение требует опыта и монет.\n"
    "• Очки карт: каждая карточка звена набирает свои очки в рейтинговых матчах (до "
    f"{economy.TROPHY_MAX}). Чем больше очков у карточки, тем меньше даёт победа и тем "
    "больше отнимает поражение. Ваши очки — сумма очков всех карточек. После каждого "
    f"сезона FACEOFF Pass карточки теряют {int(economy.TROPHY_RESET_SHARE * 100)} % очков, "
    "а вы получаете за них монеты.\n"
    "• Обмены (вкладка «Обмены»): пригласите игрока по Telegram ID, после принятия вы оба "
    "добавляете карточки, обсуждаете в чате и подтверждаете; можно несколько за одну. "
    f"Карточку можно отдать через {economy.TRADE_MIN_MATCHES} матчей после получения.\n"
    f"• Каждая из первых {economy.TROPHIES_PER_DAY} побед дня приносит трофей: от монет до "
    "редких карточек First Line и Team of the Week.\n"
    "• Team of the Week: лучшие игроки недели по победам над людьми получают карточку TOTW.\n"
    "• Магазин: карты на выбор за монеты. Вы сами выбираете игрока, случайных карт нет.\n"
    "• Сборки: сдайте ненужные карты по условию и получите карту получше (/sbc).\n"
    f"• Первые {economy.DAILY_BONUS_MATCHES} матчей дня дают x2 монет и опыта (сброс в 00:00 МСК).\n\n"
    f"За первые {economy.FREE_PACK_AFTER_MATCHES} завершённых матча — 3 карты на выбор бесплатно.\n"
    "Матчи с другом по ссылке — товарищеские: очки карт не меняются, монет вдвое меньше."
)


def bar(value: float, length: int = 5) -> str:
    filled = max(0, min(length, round(value * length)))
    return "▰" * filled + "▱" * (length - filled)


def pos_key(position: str) -> str:
    """Premium emoji of a position: goalie mask, defence shield, forward stick and puck."""
    if position == "G":
        return "goalie"
    if position in ("LD", "RD", "D"):
        return "defense"
    return "forward"


def pos_icon(position: str) -> str:
    fallback = {"goalie": "🥅", "defense": "🛡", "forward": "🏒"}[pos_key(position)]
    return icon(pos_key(position), fallback)


def card_line(card: OwnedCard) -> str:
    level = f" +{card.level}" if card.level else ""
    return pos_icon(card.position) + (
        f"<b>{escape(card.short_name)}</b> · {card.position} · OVR <b>{card.ovr}</b>{level} · "
        f"{escape(card.club_ru)}"
    )


def hyper_note(card: OwnedCard, spec: dict, matches_played: int | None) -> str:
    """The growth and the HYPER step of a HYPER card on its screen."""
    from hockey_bot.game import hyper

    ability = f"«{spec['ability_title']}»: {spec['ability_text']}"
    if card.hyper_ready:
        return icon("challenge", "⚡") + f"<b>HYPER</b> · способность {ability}."
    if card.level >= economy.HYPER_MAX_LEVEL:
        return (
            icon("challenge", "⚡")
            + f"Карта на максимуме. <b>HYPER</b> за {spec['price']} монет: +2 OVR "
            + f"и способность {ability}."
        )
    left = hyper.matches_to_next(card, matches_played or 0)
    tail = f" До +{card.level + 1}: {left} матч." if left is not None and matches_played else ""
    return (
        icon("challenge", "⚡")
        + "Растёт сама с каждым матчем: до +5 — по +1 за 25 матчей, дальше +1 за 100, до "
        + f"+{economy.HYPER_MAX_LEVEL}.{tail} Потом — <b>HYPER</b>: +2 OVR и способность {ability}."
    )


def live_note(card: OwnedCard) -> str:
    """What the level of a LIVE card means, on its screen."""
    what = "победы" if card.position == "G" else "очки"
    return (
        icon("play", "🔴")
        + f"<b>LIVE</b> · форма +{card.level}: {what} реального игрока за последние "
        + f"{economy.LIVE_FORM_GAMES} матчей, до +{economy.LIVE_MAX_FORM}. "
        + "Обновляется сама после его игр — вверх и вниз, улучшить нельзя."
    )


def card_details(
    card: OwnedCard,
    in_lineup: bool,
    trade_note: str | None = None,
    matches_played: int | None = None,
) -> str:
    stats = " · ".join(f"{STAT_SHORT[k]} {v}" for k, v in card.stats.items())
    lines = [
        f"🃏 <b>{escape(card.name)}</b>",
        f"{card.collection_name} · {SIDE_NAMES.get(card.league, card.league)} · {escape(card.club_ru)}",
        pos_icon(card.position)
        + f"Позиция: {card.position} · OVR <b>{card.ovr}</b> · "
        + ("HYPER" if card.hyper_ready else f"уровень +{card.level} из +{card.max_level}"),
        stats,
    ]
    spec = economy.HYPER_CARDS.get(card.template_id)
    if spec:
        lines.append(hyper_note(card, spec, matches_played))
    if card.is_live:
        lines.append(live_note(card))
    win, loss = economy.trophy_band(card.trophies)
    lines.append(
        f"Очки карты: <b>{card.trophies}</b> из {economy.TROPHY_MAX} · победа +{win} · поражение −{loss}"
    )
    if card.xp_needed is not None:
        from hockey_bot.game.cards import upgrade_cost

        cost = upgrade_cost(card.level)
        lines.append(
            f"Опыт: {card.xp} из {card.xp_needed} до +{card.level + 1} · улучшение {cost} монет"
        )
    if trade_note:
        lines.append(f"Обмен: {trade_note}")
    if in_lineup:
        lines.append("В составе")
    return "\n".join(lines)


def lineup_text(lineup: dict[str, OwnedCard], strength: float | None) -> str:
    lines = [icon("lineup", "🧩") + "<b>Ваше звено</b>", ""]
    for slot, title in SLOT_NAMES.items():
        card = lineup.get(slot)
        if card is None:
            lines.append(f"{slot} · {title}: — пусто —")
            continue
        warn = (
            ""
            if card.position in (slot, "D" if slot in ("LD", "RD") else "")
            else " не своя позиция"
        )
        lines.append(f"{slot} · {card_line(card)}{warn}")
    lines.append("")
    lines.append(f"Сила звена: <b>{strength}</b>" if strength else "Состав неполный.")
    lines.append("Нажмите на позицию, чтобы заменить игрока.")
    return "\n".join(lines)


def profile_text(user: User, rank: int | None, cards: int, packs: int, cups: int = 0) -> str:
    side = SIDE_NAMES.get(user.side or "", "не выбрана")
    return "\n".join(
        [
            icon("profile", "👤") + f"<b>{name(user)}</b>",
            f"Сторона: <b>{side}</b>",
            f"Telegram ID: <code>{user.tg_id}</code>",
            f"Очки карт: <b>{cups}</b>" + (f" · место #{rank}" if rank else ""),
            *(
                [
                    f"Путь в Зал славы: <b>{_n(user.career_points or 0)}</b> · "
                    f"{career_rank(user.career_points or 0)}"
                ]
                if career_open()
                else []
            ),
            f"Матчи: {user.matches_played} · В: {user.wins} · ПОТ: {user.ot_losses} · П: {user.losses}",
            f"Шайбы: {user.goals_for} – {user.goals_against}",
            f"Монеты: <b>{user.coins}</b>",
            f"Карточки: {cards} · Карты к выбору: {packs}",
        ]
    )


def leaderboard_text(
    rows: list[tuple[User, int]],
    me: User,
    my_rank: int | None,
    my_cups: int = 0,
    title: str = "Таблица лидеров",
) -> str:
    if not rows:
        return icon("top", "🏆") + f"<b>{title}</b>\n\nПока здесь никого нет."
    medals = {}
    lines = [icon("top", "🏆") + f"<b>{title}</b>", ""]
    for i, (u, cups) in enumerate(rows, 1):
        side = SIDE_NAMES.get(u.side or "", "")
        you = " ← вы" if u.id == me.id else ""
        lines.append(
            f"{medals.get(i, f'{i}.')} {name(u)} ({side}) — <b>{cups}</b> · {u.wins} побед{you}"
        )
    if my_rank and my_rank > len(rows):
        lines += ["", f"Ваше место: #{my_rank} · очки {my_cups}"]
    return "\n".join(lines)


def history_text(rows: list[HistoryRow]) -> str:
    if not rows:
        return icon("history", "🕘") + "<b>История</b>\n\nМатчей пока нет."
    lines = [icon("history", "🕘") + "<b>Последние матчи</b>", ""]
    for r in rows:
        if r.status == "cancelled":
            lines.append(f"#{r.match_id} · vs {escape(r.opponent_name)} · отменён")
            continue
        res = "Победа" if r.won else "Поражение"
        extra = {"OT": " ОТ", "SO": " Б"}.get(r.decided_in or "", "")
        mode = {"friendly": " · товарищ.", "boss": " · босс", "trick": " · Trick"}.get(
            r.mode, f" · {r.rating_delta:+d}"
        )
        lines.append(
            f"#{r.match_id} · {res} {r.my_score}:{r.opp_score}{extra} · vs {escape(r.opponent_name)}{mode}"
        )
    return "\n".join(lines)


def event_text(view: EventView, my_side: str | None, standings: dict | None = None) -> str:
    if standings:  # fair score: points per active player of each league
        nhl, khl = round(standings["NHL"][2]), round(standings["KHL"][2])
    else:
        nhl, khl = view.side_points["NHL"], view.side_points["KHL"]
    total = max(1, nhl + khl)
    left = view.ends_at - datetime.now(UTC)
    days = max(0, left.days)
    hours = max(0, left.seconds // 3600)
    lines = [
        icon("event", "🚩") + f"<b>{escape(view.title)}</b>",
        f"До конца: {days} д {hours} ч",
        "",
        f"НХЛ <b>{nhl}</b>  {bar(nhl / total, 10)}  <b>{khl}</b> КХЛ ",
        f"Ваш вклад ({SIDE_NAMES.get(my_side or '', '—')}): <b>{view.my_points}</b> очк.",
        "Счёт лиг — очки на одного активного игрока, поэтому важен вклад каждого.",
        "",
        "<b>Личные задания</b>",
    ]
    for t in view.tasks:
        mark = "Выполнено ·" if t.done else "—"
        lines.append(
            f"{mark} {t.task.title} — {t.progress}/{t.task.target} · +{t.task.coins} монет, +{t.task.points} очк."
        )
    lines += [
        "",
        f"Все задания — {FINAL_REWARD_TEXT}." + (" Получено!" if view.final_granted else ""),
    ]
    lines += ["", "<b>Награды за очки события</b>"]
    for need, kind, value in economy.EVENT_MILESTONES:
        done = view.my_points >= need
        mark = "Выполнено ·" if done else "—"
        lines.append(
            f"{mark} Набери {need} очков — {min(view.my_points, need)}/{need} · "
            f"{_reward_name(kind, value)}"
        )
    lines += [
        "",
        f"Итог события (от 100 очков): лига-победитель — {economy.EVENT_WIN_SIDE_CARDS} карточек "
        f"(каждую выбираете сами в «Магазине») и 1000 монет, вторая — {economy.EVENT_LOSE_SIDE_CARDS} "
        "карточек и 500 монет. За 1000+ очков сверху: победителям карта "
        "First Line и 1000 монет, второй лиге карточка и 500 монет. Трое лучших в каждой "
        "лиге — ещё карта Team of the Week и 1000 монет.",
        "Очки: победа 10, поражение в ОТ/Б 5, поражение 3.",
    ]
    return "\n".join(lines)


def _reward_name(kind: str, value) -> str:
    if kind == "coins":
        return f"{value} монет"
    if kind == "pack":
        return "карта на выбор" if value == "single" else "3 карты на выбор"
    return "карта First Line"


# --- match board ------------------------------------------------------------------------------


def _clock(minute: float) -> str:
    mm = int(minute)
    ss = int(round((minute - mm) * 60))
    if ss == 60:
        mm, ss = mm + 1, 0
    return f"{mm:02d}:{ss:02d}"


def event_line(e: SimEvent, me: Side, names: dict[Side, str]) -> str:
    who = escape(e.player or "")
    team = "вы" if e.side is me else "соперник"
    if e.kind == "goal":
        assists = f" ({escape(', '.join(e.assists))})" if e.assists else ""
        tag = {
            "PP": " в большинстве",
            "SH": " в меньшинстве",
            "EN": " в пустые ворота",
            "3x3": " в овертайме",
            "6x5": " 6 на 5",
        }.get(e.strength or "", "")
        score = f" — {e.score[0]}:{e.score[1]}" if e.score else ""
        return f"{_clock(e.minute)} Гол{tag}. {who}{assists} ({team}){score}"
    if e.kind == "penalty":
        return f"{_clock(e.minute)} Удаление: {who} ({team}), 2 мин"
    if e.kind == "goalie_pulled":
        return (
            f"{_clock(e.minute)} {names[e.side] if e.side else ''}: вратарь заменён шестым полевым"
        )
    if e.kind == "save":
        return f"{_clock(e.minute)} Сейв. {who} ({team})"
    if e.kind in ("shootout_goal", "shootout_miss"):
        res = "забил" if e.kind == "shootout_goal" else "не забил"
        return f"Буллит: {who} ({team}) {res}"
    return ""


_SAVE = (
    "{g} на месте, шайба в ловушке",
    "{g} отбивает щитком!",
    "{g} накрывает шайбу",
    "сейв! {g} спасает",
    "{g} ловит без проблем",
)
_MISS = ("мимо ворот", "выше перекладины", "шайба уходит за борт", "прошла в сантиметрах от штанги")
_BLOCK = ("бросок заблокирован", "защитник ложится под шайбу", "шайба попадает в ноги")
_HIT = (
    "{p} ({t}) впечатывает {x} в борт",
    "жёсткий силовой: {p} ({t}) сносит {x}",
    "{p} ({t}) отбирает шайбу у {x} в углу",
)
_CHANCE = (
    "Опасный момент {w}! {p} чуть-чуть не дотянулся",
    "Суматоха {w}! {p} не успевает добить",
    "{p} выходит один на один {w}… и теряет шайбу!",
)
_FACEOFF = (
    "Вбрасывание выигрывает {p} ({t}), игра пошла!",
    "{p} ({t}) выигрывает вбрасывание, атака!",
)


def _pick(options: tuple[str, ...], e: SimEvent) -> str:
    return options[int(e.minute * 1000) % len(options)]


def _broadcast_line(e: SimEvent, me: Side) -> str:
    """Commentary between the real events, from the player's point of view."""
    who = escape(e.player or "")
    ours = e.side is me
    team = "вы" if ours else "соперник"
    t = _clock(e.minute)
    if e.kind == "c_faceoff":
        return f"{t} " + _pick(_FACEOFF, e).format(p=who, t=team)
    if e.kind == "c_shot":
        goalie = escape(e.assists[0]) if e.assists else "вратарь"
        if e.strength == "post":
            tail = "ШТАНГА! Звон на всю арену"
        else:
            options = {"save": _SAVE, "miss": _MISS, "block": _BLOCK}.get(e.strength or "", _MISS)
            tail = _pick(options, e).format(g=goalie)
        return f"{t} Бросок {who} ({team}) — {tail}"
    if e.kind == "c_hit":
        target = escape(e.assists[0]) if e.assists else "соперника"
        return f"{t} " + _pick(_HIT, e).format(p=who, t=team, x=target)
    if e.kind == "c_chance":
        where = "у ворот соперника" if ours else "у ваших ворот"
        return f"{t} " + _pick(_CHANCE, e).format(p=who, w=where)
    return ""


def live_event(e: SimEvent, me: Side, names: dict[Side, str]) -> str:
    """One live match message per event, from the player's point of view."""
    mine = e.side is me
    if e.kind == "goal":
        tag = {
            "PP": " в большинстве",
            "SH": " в меньшинстве",
            "EN": " в пустые ворота",
            "3x3": " в овертайме",
            "6x5": " 6 на 5",
        }.get(e.strength or "", "")
        assists = f" ({escape(', '.join(e.assists))})" if e.assists else ""
        score = ""
        if e.score:
            a, b = (e.score[0], e.score[1]) if me is Side.HOME else (e.score[1], e.score[0])
            score = f" · <b>{a}:{b}</b>"
        head = "<b>ГОЛ!</b>" if mine else "Гол соперника"
        return (
            icon("play", "🏒")
            + f"{head}{tag} · {_clock(e.minute)} · {escape(e.player or '')}{assists}{score}"
        )
    if e.kind == "penalty":
        return icon("history", "⏱") + event_line(e, me, names)
    if e.kind.startswith("c_"):
        return _broadcast_line(e, me)
    if e.kind == "shootout_goal":
        return icon("play", "🏒") + event_line(e, me, names)
    return event_line(e, me, names)


LIVE_FEED_LINES = 12  # the last lines of a segment's live feed message


def live_feed(segment: int, lines: list[str]) -> str:
    """The «Эфир» message of a segment: its broadcast lines, penalties and saves, edited in place."""
    title = _segment_title(segment).split(" · ")[0]
    shown = lines[-LIVE_FEED_LINES:]
    return "\n".join([icon("history", "⏱") + f"<b>Эфир · {title}</b>", *shown])


def _segment_title(index: int) -> str:
    if index < REGULATION_SEGMENTS:
        start = index * SEGMENT_MINUTES
        return f"Отрезок {index + 1}/{REGULATION_SEGMENTS} · {start}–{start + SEGMENT_MINUTES} мин"
    return "Овертайм 3 на 3 · до первой шайбы"


def match_board(
    match: Match,
    me: Side,
    users: dict[Side, User | None],
    events: list[SimEvent],
    my_decision: str | None,
    opponent_ready: bool,
    now: datetime,
) -> str:
    names = {s: name(users[s]) for s in Side}
    sides = {s: SIDE_NAMES.get(users[s].side or "", "") if users[s] else "" for s in Side}
    state = MatchState.from_dict(match.state)
    home_score, away_score = state.home.score, state.away.score
    shots = (state.home.shots, state.away.shots)
    if match.phase == "playback" and match.playback:
        pb = match.playback
        before = pb["before"]
        revealed = pb["events"][: pb.get("revealed", 0)]
        goals = [e for e in revealed if e["kind"] == "goal"]
        home_score, away_score = (
            tuple(goals[-1]["score"]) if goals else (before["home_score"], before["away_score"])
        )
        frac = pb.get("revealed", 0) / max(1, len(pb["events"]))
        shots = (
            before["home_shots"] + round((state.home.shots - before["home_shots"]) * frac),
            before["away_shots"] + round((state.away.shots - before["away_shots"]) * frac),
        )
    if match.status == "finished":
        home_score, away_score = match.home_score, match.away_score
    my, opp = me, me.other
    score = {Side.HOME: home_score, Side.AWAY: away_score}
    my_shots = shots[0] if me is Side.HOME else shots[1]
    opp_shots = shots[1] if me is Side.HOME else shots[0]
    mode = {
        "friendly": "товарищеский",
        "boss": "бой с боссом",
        "trick": "Trick с призраками",
        "tournament": "турнирный",
    }.get(match.mode, "рейтинговый")
    my_team, opp_team = state.team(my), state.team(opp)
    lineups = {
        Side.HOME: Lineup.from_list(match.home_lineup),
        Side.AWAY: Lineup.from_list(match.away_lineup),
    }

    lines = [
        f"<b>Матч #{match.id}</b> · {mode}",
        f"<b>{names[my]}</b> ({sides[my]})  <b>{score[my]} : {score[opp]}</b>  {names[opp]} ({sides[opp]})",
        f"Броски: {my_shots} – {opp_shots} · Большинство: {my_team.pp_goals}/{my_team.pp_opportunities}"
        f" – {opp_team.pp_goals}/{opp_team.pp_opportunities}",
        f"Усталость: вы {bar(my_team.fatigue / 0.5)} · соперник {bar(opp_team.fatigue / 0.5)}",
        f"Сила звена: {team_ratings(lineups[my]).line_strength} – {team_ratings(lineups[opp]).line_strength}",
    ]
    visible = [line for line in (event_line(e, me, names) for e in events) if line]
    if visible:
        lines += ["", "<b>События</b>"] + visible[-3:]

    lines.append("")
    if match.status == "cancelled":
        lines.append(f"{escape(match.cancel_reason or 'Матч отменён.')} Награды не начисляются.")
    elif match.status == "finished":
        lines += _final_block(match, me)
    elif match.phase == "decide":
        left = max(0, int((match.phase_deadline - now).total_seconds() + 0.5))
        lines.append(f"<b>{_segment_title(match.segment_index)}</b>")
        lines.append(f"Выберите тактику (осталось ~{left} с).")
        mine = TACTIC_NAMES[my_decision] if my_decision else "ещё не выбрана"
        theirs = "готов" if opponent_ready else "выбирает"
        lines.append(f"Ваш выбор: {mine} · Соперник: {theirs}")
    elif match.phase == "playback":
        pb = match.playback
        t_my = TACTIC_NAMES[pb["tactics"][my.value]]
        t_opp = TACTIC_NAMES[pb["tactics"][opp.value]]
        auto = " (авто)" if pb["sources"].get(my.value) == "timeout" else ""
        lines.append(f"<b>{_segment_title(pb['segment_index'])}</b>")
        lines.append(f"Тактики: вы {t_my}{auto} — соперник {t_opp}")
        for side in pb.get("abilities", []):
            who = "у вас" if side == my.value else "у соперника"
            code = next((c for c in lineups[Side(side)].gear if c in ABILITY_CODES), "")
            lines.append(icon("challenge", "⚡") + f"HYPER {who}: «{economy.ability_title(code)}»")
    if match.status == "active" and match.phase == "decide":
        used = (match.abilities or {}).get(my.value)
        if used == match.segment_index:
            lines.append(icon("challenge", "⚡") + "HYPER включён на этот период.")
    return "\n".join(lines)


def _final_block(match: Match, me: Side) -> list[str]:
    info = (match.rewards or {}).get(me.value, {})
    won = info.get("won", False)
    how = {"OT": " в овертайме", "SO": " по буллитам"}.get(match.decided_in or "", "")
    lines = [("<b>Победа" if won else "<b>Поражение") + how + ".</b>"]
    rewards = []
    if info.get("coins"):
        rewards.append(f"+{info['coins']} монет")
    cups = info.get("trophies")
    if cups:
        rewards.append(f"очки карт {cups['delta']:+d}")
    if info.get("event_points"):
        rewards.append(f"+{info['event_points']} очк. для своей лиги")
    hw = info.get("halloween") or {}
    if hw.get("candles"):
        rewards.append(f"+{hw['candles']} свечей")
    if info.get("xp"):
        rewards.append(f"+{info['xp']} опыта карточкам звена")
    if rewards:
        lines.append(icon("coin", "🪙") + "Награда: " + ", ".join(rewards))
    if info.get("career") and career_open():
        lines.append(f"Путь в Зал славы: +{info['career']} карьерных очков")
    if cups and cups.get("cards"):
        lines.append(
            icon("trophy", "🏆")
            + "Очки карт: "
            + " · ".join(f"{escape(n)} {d:+d}" for n, d, _ in cups["cards"])
            + f" · всего {cups['total']}"
        )
    left = info.get("bonus_left")
    if left is not None:
        lines.append(
            f"Дневной бонус x2: осталось матчей {left}"
            if left
            else "Дневной бонус x2 на сегодня исчерпан"
        )
    for task in info.get("tasks", []):
        lines.append(f"Задание выполнено: {escape(task)}")
    if hw.get("damage"):
        lines.append(
            f"Хэллоуин: урон боссу {hw['damage']}" + (" · бой с боссом" if hw.get("boss") else "")
        )
    if hw.get("killed"):
        lines.append("Ваш удар добил босса акта! До конца акта свечи ×1,5.")
    trick_line = trick_match_line(info.get("trick") or {})
    if trick_line:
        lines.append(trick_line)
    if info.get("elite"):
        lines.append(f"Элита FACEOFF: +{info['elite']} {heart()}")
    heist = info.get("neon")
    if heist:
        lines.append(neon_match_line(heist))
    if info.get("clan"):
        lines.append(f"Клан: +{info['clan']} " + ("очко" if info["clan"] == 1 else "очка"))
    trophy = info.get("trophy")
    if trophy:
        lines.append(
            f"Трофей дня {trophy['number']}/{trophy.get('of', economy.TROPHIES_PER_DAY)} · "
            f"<b>{trophy['title']}</b>: "
            f"{escape(trophy['text'])}"
        )
    sp = info.get("steampunk")
    if sp is not None:
        lines.append(
            f"Стимпанк: +{sp['gears']} шестерёнок · осталось матчей с шестерёнками {sp['left']}"
            if sp["gears"]
            else "Стимпанк: лимит 25 матчей с шестерёнками на сегодня исчерпан"
        )
    pass_info = info.get("pass") or {}
    if pass_info.get("xp"):
        lines.append(f"FACEOFF Pass: +{pass_info['xp']} опыта")
    for text in [
        *pass_info.get("rewards", []),
        *info.get("quests", []),
        *info.get("event_rewards", []),
        *info.get("halloween_rewards", []),
        *info.get("career_rewards", []),
        *_ach_summary(info.get("achievements", [])),
    ]:
        lines.append(escape(text))
    if info.get("final_card"):
        lines.append(f"Награда за все задания: {escape(info['final_card'])}")
    if info.get("first_win"):
        lines.append("Бонус за первую победу: " + escape(", ".join(info["first_win"])))
    if info.get("free_pack"):
        lines.append("Получено: 3 карты на выбор. Выбрать: «Магазин».")
    if info.get("referral"):
        lines.append(f"Подарок за приглашение: {escape(info['referral'])}")
    if info.get("limited"):
        lines.append(f"Без наград: {escape(info['limited'])}.")
    return lines


def pack_opened(
    cards: list[OwnedCard], guaranteed_id: int | None = None, extras: tuple[str, ...] = ()
) -> str:
    lines = [icon("packs", "📦") + "<b>Новые карты</b>", ""]
    lines += [escape(t) for t in extras]
    for card in sorted(cards, key=lambda c: -c.ovr):
        lines.append(card_line(card))
    lines += ["", "Карточки добавлены в коллекцию."]
    return "\n".join(lines)


def _club_icon(league: str, code: str) -> str:
    """Club logo as a premium emoji in text (nothing if the club has no logo emoji)."""
    from hockey_bot.game.realsources import club_emoji_id

    emoji_id = club_emoji_id(league, code)
    return f'<tg-emoji emoji-id="{emoji_id}">🏒</tg-emoji> ' if emoji_id else ""


def predict_text(view, rows, page: int, pages: int) -> str:
    from datetime import timedelta

    days = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
    season_end = (view.season.ends_at + timedelta(hours=3)).strftime("%d.%m")
    lines = [
        icon("predict", "🔮") + f"<b>Прогнозы</b> · Prediction Pass до {season_end}",
        "",
        f"Очки: <b>{view.points}</b> · уровень {view.level}/{len(view.levels)}",
        f"Верно {view.correct} из {view.settled} · ждут результата {view.pending}",
    ]
    if view.next_points is not None:
        reward = next(t for need, t in view.levels if need == view.next_points)
        lines.append(f"Следующий уровень: {view.next_points} очков — {reward}")
    lines += [
        "",
        f"Угадал победителя +{economy.PREDICTION_CORRECT}, ошибся "
        f"−{abs(economy.PREDICTION_WRONG)}, пропуск — 0. Овертайм и буллиты считаются.",
    ]
    if not rows:
        lines += [
            "",
            "Ближайших матчей пока нет. Расписание и результаты обновляются каждые 5 минут.",
        ]
    day = None
    for match, pick in rows:
        local = match.starts_at + timedelta(hours=3)
        if local.date() != day:
            day = local.date()
            lines += ["", f"<b>{days[local.weekday()]}, {local:%d.%m}</b>"]
        home, away = escape(match.home_name), escape(match.away_name)
        if pick == "home":
            home = f"<b>{home}</b>"
        elif pick == "away":
            away = f"<b>{away}</b>"
        home = _club_icon(match.league, match.home_code) + home
        away = _club_icon(match.league, match.away_code) + away
        mark = icon("check", "✅") if pick else icon("dot", "⚪")
        lines.append(f"{mark}{local:%H:%M} {match.league} · {home} — {away}")
    if pages > 1:
        lines += ["", f"Стр. {page + 1}/{pages} · выбор — кнопками ниже"]
    else:
        lines += ["", "Выбор — кнопками ниже"]
    return "\n".join(lines)


PLUS_PERKS = (
    f"{economy.PLUS_MONTHLY_COINS} монет сразу при покупке",
    f"{economy.PLUS_DAILY_COINS} монет каждый день в магазине",
    "Каждую неделю карта на выбор до 74 (любой игрок из полного списка)",
    "4-я карта дня в магазине: только для FACEOFF+",
    f"−{round(economy.PLUS_SHOP_DISCOUNT * 100)}% на все карты в магазине",
    f"+{round((economy.PLUS_COINS_MULTIPLIER - 1) * 100)}% монет за матчи",
    f"+{round((economy.PLUS_CARD_XP_MULTIPLIER - 1) * 100)}% опыта карточкам",
    f"Бонус x2 на {economy.PLUS_DAILY_BONUS_MATCHES} матчей в день вместо "
    f"{economy.DAILY_BONUS_MATCHES}",
    f"{economy.PLUS_TROPHIES_PER_DAY} трофеев дня вместо {economy.TROPHIES_PER_DAY}: "
    "7-й даёт 100 монет, 8-й карту First Line на выбор",
    "FACEOFF Pass+: 17 карт за сезон, TOTW уже на 1-м уровне, эксклюзивы Бёзер 77, Хинц 78, Таварес 80",
    f"+{round((economy.PLUS_PASS_XP_MULTIPLIER - 1) * 100)}% опыта FACEOFF Pass",
    "4 ежедневных квеста вместо 3",
    "Значок FACEOFF+ в профиле",
)
PLUS_VALUE = (
    economy.PLUS_MONTHLY_COINS
    + economy.PLUS_DAILY_COINS * economy.PLUS_DAYS
    + 4 * economy.SHOP_PRICES[economy.PLUS_WEEKLY_PICK]
)


def _date(value) -> str:
    from datetime import timedelta

    return (value + timedelta(hours=3)).strftime("%d.%m")


DOCS_TEXT = (
    "<b>Цены и документы FACEOFF</b>\n\n"
    "• Цены — что платное и сколько стоит\n"
    "• Пользовательское соглашение — правила, оплата и возвраты\n"
    "• Политика конфиденциальности — какие данные мы храним\n\n"
    "Вопросы и проблемы с оплатой — /support"
)


def plus_text(until) -> str:
    status = (
        f"Активна до {_date(until)}"
        if until
        else f"{economy.PLUS_PRICE_RUB} ₽ за {economy.PLUS_DAYS} дней, без автопродления · "
        "Доступно позже"
    )
    value = f"{PLUS_VALUE:,}".replace(",", " ")
    lines = [
        icon("plus", "🌟") + "<b>FACEOFF+</b>",
        status,
        "",
        f"<b>Только монетами и картами это больше {value} монет в месяц.</b>",
        "",
        "Что даёт подписка:",
    ]
    lines += [f"• {perk}" for perk in PLUS_PERKS]
    return "\n".join(lines)


CLAIM_PLACES = {
    "pass": "FACEOFF Pass: новый уровень",
    "career": "Путь в Зал славы: новый шаг",
    "ach": "Ачивки: новые достижения",
}


def claims_notice(claims) -> str:
    """Short message after a match: what was reached and where to take it."""
    lines = [icon("packs", "🎁") + "<b>Награды ждут</b>", ""]
    lines += [CLAIM_PLACES[c] for c in claims if c in CLAIM_PLACES]
    lines += ["", "Зайдите по кнопке ниже и нажмите «Забрать награды»."]
    return "\n".join(lines)


def _claim_lines(got: list[str] | None, pending: int) -> list[str]:
    out: list[str] = []
    if got:
        out += ["<b>Получено:</b>", *(escape(t) for t in got), ""]
    if pending:
        out += [f"<b>Награды ждут: {pending}.</b> Нажмите «Забрать награды».", ""]
    return out


def pass_text(view, got: list[str] | None = None) -> str:
    if view.season is None:
        return icon("pass", "🎟") + "<b>FACEOFF Pass</b>\n\nНовый сезон скоро начнётся."
    s = view.season
    top = economy.PASS_MAX_LEVEL
    lines = [
        icon("pass", "🎟") + f"<b>FACEOFF Pass · Сезон {s.number} «{escape(s.title)}»</b>",
        f"До {_date(s.ends_at)} · уровень {min(view.level, top)}/{top} · "
        f"{view.in_level}/{view.need} опыта",
        (
            (
                "FACEOFF Pass+ открыт"
                + (f" · FACEOFF+ до {_date(view.plus_until)}" if view.plus_until else "")
            )
            if view.is_plus
            else f"FACEOFF Pass+ — {economy.PASS_PLUS_PRICE_RUB} ₽ за сезон или с FACEOFF+"
        ),
        "",
        *_claim_lines(got, view.pending),
        "Следующие уровни · бесплатно | FACEOFF Pass+:",
    ]
    for level, free, plus in view.upcoming:
        lines.append(f"{level} · {free} | {plus}")
    if not view.has_rules:  # season 1
        lines += [
            "",
            f"Опыт пасса: матч +{economy.PASS_XP_MATCH}, победа +{economy.PASS_XP_WIN}, "
            f"трофей +{economy.PASS_XP_TROPHY}.",
            "FACEOFF Pass+: 17 карт за сезон. 10 карт на выбор до 75, на 1/5/15/25 карта "
            "TOTW, на 10/20/30 эксклюзивы Бёзер 77, Хинц 78 и Таварес 80; на остальных "
            "уровнях — опыт карточкам звена. Все награды видны заранее, ничего случайного.",
        ]
        return "\n".join(lines)
    rules = economy.PASS_RULES[s.code]
    if view.level > top:
        lines.insert(3, f"Бонусных уровней: {view.level - top}")
    burn = _date(s.ends_at)
    lines += [
        "",
        icon("gift", "🎁") + f"Руны Кузни: <b>{view.runes}</b> · сгорают {burn}",
        f"Опыт пасса: матч +{economy.PASS_XP_MATCH}, победа +{economy.PASS_XP_WIN}, "
        f"трофей +{economy.PASS_XP_TROPHY}, первая победа дня +{rules['first_win_xp']}.",
        (
            f"Финишная неделя: опыт ×{rules['final_mult']:g}!"
            if view.final_week
            else f"Последние {rules['final_days']} дней сезона — опыт ×{rules['final_mult']:g}."
        ),
        "Первые уровни быстрые, после 30-го — бонусные уровни без лимита.",
        "FACEOFF Pass+: эксклюзивы Петтерссон 77 (сразу), Далин 78 (ур. 12) и Рантанен 80 "
        "(ур. 30), оформление «Вальхалла», 4 карты TOTW и 9 карт до 75 на выбор, руны ×3. "
        "Все награды видны заранее, ничего случайного.",
    ]
    return "\n".join(lines)


def starter_offer_text() -> str:
    from hockey_bot.game import coinpacks

    pack = economy.COIN_PACKS[economy.STARTER_PACK]
    return (
        icon("gift", "🎁")
        + f"<b>{economy.STARTER_TITLE} · {economy.STARTER_PRICE_RUB} ₽</b>\n\n"
        + "Только для первой покупки — один раз на аккаунт:\n"
        + "• <b>Кирилл Капризов</b>, TOTS Rebirth, OVR 79 — огненный эксклюзив, есть "
        + "только в этом наборе\n"
        + "• карта Team of the Week на выбор\n"
        + f"• {pack['title']}: {pack['cards']} карты, шансы — {coinpacks.odds_text(economy.STARTER_PACK)}\n"
        + f"• {economy.STARTER_COINS} монет\n\n"
        + "Денежные покупки отключены."
    )


def gs_pack_offer_text() -> str:
    return (
        icon("event", "🌍")
        + f"<b>{economy.GS_PACK_TITLE} · {economy.GS_PACK_PRICE_RUB} ₽</b>\n\n"
        + "Global Series · Finland 2026 — матчи НХЛ в Хельсинки. Три огненных эксклюзива "
        + "«Каролины», их нет ни в одном другом паке:\n"
        + "• <b>Себастьян Ахо</b>, C, OVR 83\n"
        + "• <b>Андрей Свечников</b>, RW, OVR 82\n"
        + "• <b>Пётр Кочетков</b>, G, OVR 82\n\n"
        + "В паке — одна из трёх карт, которой у вас ещё нет: шансы равные, повторов не "
        + "бывает. Три пака — вся коллекция. Карты нельзя обменять.\n\n"
        + "Денежные покупки отключены."
    )


def pass_plus_offer_text() -> str:
    from hockey_bot.game import nhlpass

    season = nhlpass.season_at(datetime.now(UTC))
    if season is not None and season.code == "s1":
        return (
            icon("pass", "🎟")
            + f"<b>FACEOFF Pass+ · {economy.PASS_PLUS_PRICE_RUB} ₽ за сезон</b>\n\n"
            + "Платная линия пасса текущего сезона, без подписки FACEOFF+:\n"
            + "• эксклюзивы Бёзер 77, Хинц 78 и Таварес 80 (уровни 10/20/30)\n"
            + "• 4 карты Team of the Week на выбор (уровни 1/5/15/25)\n"
            + "• 10 карт на выбор до 75\n"
            + "• опыт карточкам звена на остальных уровнях\n\n"
            + "Все награды видны заранее, ничего случайного, без монет. Уже набранные уровни "
            + "можно забрать сразу после покупки.\n\n"
            + "Денежные покупки отключены."
        )
    return (
        icon("pass", "🎟")
        + f"<b>FACEOFF Pass+ · {economy.PASS_PLUS_PRICE_RUB} ₽ за сезон</b>\n\n"
        + "Платная линия пасса сезона «Вальхалла», без подписки FACEOFF+:\n"
        + "• Элиас Петтерссон 77 и оформление «Вальхалла» — сразу после покупки\n"
        + "• эксклюзивы Расмус Далин 78 (уровень 12) и Микко Рантанен 80 (уровень 30)\n"
        + "• 4 карты Team of the Week на выбор и 9 карт на выбор до 75\n"
        + "• руны Кузни ×3: хватит на легенду Баркова 82\n"
        + "• карта на выбор до 72 за каждый бонусный уровень после 30-го\n\n"
        + "Все награды видны заранее, ничего случайного, без монет. Уже набранные уровни "
        + "можно забрать сразу после покупки.\n\n"
        + "Денежные покупки отключены."
    )


def pass_boost_offer_text() -> str:
    return (
        icon("pass", "🎟")
        + f"<b>FACEOFF Pass+ «Рывок» · {economy.PASS_BOOST_PRICE_RUB} ₽ за сезон</b>\n\n"
        + "Всё, что даёт FACEOFF Pass+, и сразу +"
        + f"{economy.PASS_BOOST_LEVELS} уровней пасса от того, где вы сейчас.\n"
        + "• Петтерссон 77 и оформление «Вальхалла» сразу, Далин 78 ближе на 10 уровней\n"
        + "• награды этих уровней на обеих дорожках и их руны — сразу в «Пассе»\n"
        + "• игрок с 3 матчами в день доходит примерно до 21-го уровня вместо 18-го\n\n"
        + "Денежные покупки отключены."
    )


def _left(until) -> str:
    seconds = max(0, int((until - datetime.now(UTC)).total_seconds()))
    days, rest = divmod(seconds, 86400)
    return f"{days} д {rest // 3600} ч" if days else f"{rest // 3600} ч {rest % 3600 // 60} мин"


def quests_text(view) -> str:
    from hockey_bot.game import quests as q

    def block(title, items, ends):
        out = [f"<b>{title}</b>" + (f" · обновятся через {_left(ends)}" if ends else "")]
        for quest in items:
            mark = "Выполнено ·" if quest.completed_at else "—"
            out.append(
                f"{mark} {escape(q.title(quest))} — {quest.progress}/{quest.target} · "
                f"{q.reward_text(quest)}"
            )
        return out

    lines = [icon("trophy", "🎯") + "<b>Квесты</b>", ""]
    lines += block("Ежедневные", view.daily, view.daily_ends) + [""]
    lines += block("Недельные", view.weekly, view.weekly_ends)
    if view.mega:
        lines += [""] + block("Мега-квесты сезона", view.mega, None)
    lines += [
        "",
        "Квесты дают опыт FACEOFF Pass и монеты. С FACEOFF+ — 4 ежедневных квеста вместо 3.",
    ]
    return "\n".join(lines)


def referral_text(view) -> str:
    lines = [
        icon("challenge", "🤝") + "<b>Позови друзей</b>",
        f"Друзей в игре: {view.friends} · ждут {economy.REFERRAL_QUALIFY_MATCHES} матчей: "
        f"{view.pending}",
    ]
    if view.next_need is not None:
        lines.append(f"До следующей награды: {view.next_need - view.friends}")
    final = economy.REFERRAL_LEVELS[-1][0]
    lines += [
        "",
        f"За {final} друзей — Мэтью Маджио +5 (OVR 83) <b>и FACEOFF+ на 30 дней</b>, "
        "за 10 — Гэвин Маккенна +2.",
    ]
    lines += [
        "",
        "Друг засчитывается, когда сыграет "
        f"{economy.REFERRAL_QUALIFY_MATCHES} рейтинговых матчей с людьми (не с компьютером). Он тоже получает "
        "3 карты на выбор.",
        "",
        "<b>Награды</b>",
    ]
    for need, title, done in view.levels:
        lines.append(f"{'✓' if done else '·'} {need} — {escape(title)}")
    if view.invited_by and not view.my_qualified:
        lines += [
            "",
            f"Вас пригласил {escape(view.invited_by)}: сыграйте "
            f"{economy.REFERRAL_QUALIFY_MATCHES - view.my_matches} рейтинговых матчей с людьми "
            "и получите 3 карты на выбор.",
        ]
    lines += ["", f"Ваша ссылка:\n{view.link}"]
    return "\n".join(lines)


def invited_line(inviter: str) -> str:
    return (
        f"\n\nВас пригласил <b>{escape(inviter)}</b>. Сыграйте "
        f"{economy.REFERRAL_QUALIFY_MATCHES} рейтинговых матчей с людьми — получите 3 карты на выбор."
    )


# --- Halloween «Haunted Ice» -----------------------------------------------------------------------

_ROMAN = {1: "I", 2: "II", 3: "III"}


def _n(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def halloween_text(view) -> str:
    from datetime import timedelta

    from hockey_bot.game import halloween

    lines = [icon("event", "🎃") + f"<b>{economy.HW_TITLE}</b>"]
    if view.state == "soon":
        start = (halloween.START + timedelta(hours=3)).strftime("%d.%m %H:%M")
        lines += ["", f"Ивент начнётся {start} МСК — сразу после NHL vs KHL."]
        if halloween.bundle_state() == "on" and economy.PAYMENTS_ON:
            lines.append("Уже в продаже набор ивента: карты на выбор, эксклюзив и оформление.")
    elif view.state == "over":
        lines += ["", "Ивент завершён. Карты Haunted Ice теперь можно обменивать."]
    if view.act is not None:
        ends = (view.act.ends + timedelta(hours=3)).strftime("%d.%m")
        lines += [
            "",
            f"Акт {_ROMAN[view.act.number]} «{view.act.name}» · до {ends}",
            f"Босс: {view.boss} · команда OVR {view.boss_ovr}",
            f"Здоровье босса: {_n(max(0, view.hp - view.damage))} из {_n(view.hp)}",
        ]
        if view.killed:
            lines.append("Босс повержен! До конца акта свечи ×1,5.")
        lines.append(f"Ваш урон в акте: {_n(view.my_damage)}")
    if view.final:
        lines.append(
            "Ночь Мёртвых: свечи ×2, рейд на Короля Тумана"
            + (f" · вы {view.final_place}-й" if view.final_place else "")
        )
    lines.append(icon("candles", "🕯") + f"Свечи: {_n(view.candles)}")
    if view.next_need:
        lines.append(f"Следующая награда: {_n(view.next_need)} свечей — {view.next_reward}")
    else:
        lines.append("Трек свечей пройден полностью.")
    if view.state == "active":
        lines.append(
            f"Боёв с боссом сегодня: осталось {view.fights_left} из {economy.HW_BOSS_FIGHTS_PER_DAY}"
        )
        lines.append(
            "Сундук: готов — откройте!" if view.chest_ready else "Сундук: открыт, новый с 00:00 МСК"
        )
    lines += [
        "",
        "Весь сервер бьёт босса вместе: каждый гол — 1 урона, победа в бою с боссом — ещё 5. "
        f"Нанесите {economy.HW_MIN_DAMAGE}+ урона за акт, чтобы получить награду акта: "
        "3 / 5 / 8 карточек по одной, если босс повержен, и меньше, если ушёл.",
        "Свечи: победа 10, поражение в ОТ/Б 5, поражение 3; бой с боссом ×2. "
        "Карты Haunted Ice без повторов и не обмениваются до 02.11.",
        "31.10 — Ночь Мёртвых: топ-10 по урону получают Hellebuyck 79.",
    ]
    return "\n".join(lines)


def hw_boss_text(name: str, ovr: int) -> str:
    return (
        icon("event", "🎃") + f"<b>Бой с боссом</b>\nБосс: {name} · команда OVR {ovr}\n"
        "Свечи ×2, каждый гол — урон боссу. Табло матча появится ниже."
    )


# --- «Путь в Зал славы» -----------------------------------------------------------------------------


def career_text(view, new_rewards: list[str] | None = None) -> str:
    lines = [icon("trophy", "🏆") + "<b>Путь в Зал славы</b>", ""]
    lines += _claim_lines(new_rewards, view.pending)
    lines.append(f"Карьерные очки: {_n(view.points)}")
    lines.append(f"Ранг: {view.rank}" + (f" · место #{view.place}" if view.place else ""))
    lines.append(f"Шаги: {view.passed} из {view.total}")
    if view.next_need:
        lines.append(f"Следующий шаг: {_n(view.next_need)} — {view.next_reward}")
        lines.append(f"Прошлый шаг: {_n(view.prev_need)}")
    else:
        lines.append("Путь пройден полностью — вы в Зале славы!")
    lines += ["", "<b>Эксклюзивные карты (не обмениваются)</b>"]
    for need, card_name, reached in view.exclusives:
        lines.append(("Получено · " if reached else "— ") + f"{_n(need)}: {escape(card_name)}")
    lines += [
        "",
        "Карьерные очки — все очки, которые ваши карты выиграли в рейтинговых матчах. "
        "Поражения и сезонный срез их не отнимают.",
        "Совет: новая карта получает +10 за победу, прокачанная до 900 — только +3. "
        "Меняйте карты в составе — путь пойдёт в 3 раза быстрее.",
    ]
    return "\n".join(lines)


def card_top_text(card_name: str, rows, me: User) -> str:
    lines = [icon("top", "🏆") + f"<b>Топ по карте: {escape(card_name)}</b>", ""]
    if not rows:
        lines.append("Пока ни у кого нет очков на этой карте.")
    for i, (u, pts) in enumerate(rows, 1):
        side = SIDE_NAMES.get(u.side or "", "")
        you = " ← вы" if u.id == me.id else ""
        lines.append(f"{i}. {name(u)} ({side}) — <b>{pts}</b> · {u.wins} побед{you}")
    return "\n".join(lines)


def career_top_text(users, me: User, my_place: int | None) -> str:
    lines = [icon("top", "🏆") + "<b>Рейтинг карьеры</b>", ""]
    if not users:
        lines.append("Пока здесь никого нет.")
    for i, u in enumerate(users, 1):
        you = " ← вы" if u.id == me.id else ""
        lines.append(
            f"{i}. {name(u)} ({career_rank(u.career_points)}) — <b>{u.career_points}</b> · "
            f"{u.wins} побед{you}"
        )
    if my_place and my_place > len(users):
        lines += ["", f"Ваше место: #{my_place} · очки {me.career_points}"]
    return "\n".join(lines)


def achievements_text(
    rows, new: list[str] | None = None, pending: int = 0, taken: list[str] | None = None
) -> str:
    from hockey_bot.game.achievements import CATEGORIES

    done = [r for r in rows if r.done]
    lines = [
        "Ачивки",
        f"Получено: <b>{len(done)}</b> из {len(rows)}",
        "",
    ]
    for cat, title in CATEGORIES.items():
        got = sum(1 for r in done if r.ach.cat == cat)
        total = sum(1 for r in rows if r.ach.cat == cat)
        lines.append(f"{title}: {got}/{total}")
    lines += [
        "",
        "12 самых трудных ачивок дают необменную карту Stardust.",
        "За 10, 20 и 30 ачивок категории и за 30…150 всего — монеты и карты на выбор.",
        "Всё, что вы уже сделали раньше, засчитывается сразу.",
    ]
    if new:
        lines += ["", "Новое:", *(escape(t) for t in new)]
    claim = _claim_lines(taken, pending)
    if claim:
        lines += ["", *claim[:-1]]
    return "\n".join(lines)


def achievements_cat_text(rows, cat: str) -> str:
    from hockey_bot.game.achievements import CATEGORIES, TIER_ICON, reward_text

    mine = [r for r in rows if r.ach.cat == cat]
    lines = [f"<b>{CATEGORIES[cat]}</b> · {sum(r.done for r in mine)}/{len(mine)}", ""]
    for r in mine:
        a = r.ach
        icon_ = TIER_ICON.get(a.tier, "")
        if a.hidden and not r.done:
            lines.append(f"{icon_} ??? — скрытая ачивка")
            continue
        mark = "✅" if r.done else f"{r.value}/{a.need}"
        star = " ⭐ карта Stardust" if a.card else ""
        lines.append(f"{icon_} <b>{escape(a.name)}</b> — {escape(a.cond)} · {mark}{star}")
        if not r.done:
            lines.append(f"    награда: {reward_text(a)}")
    return "\n".join(lines)


def _ach_summary(lines: list[str]) -> list[str]:
    """Match result: one short line, the full list lives on the achievements screen."""
    import re

    names = [m.group(1) for t in lines if (m := re.search(r"«([^»]+)»", t)) and "Ачивка" in t]
    marks = sum(1 for t in lines if t.startswith("🏅"))
    if not names and not marks:
        return []
    shown = ", ".join(names[:3]) + (f" и ещё {len(names) - 3}" if len(names) > 3 else "")
    text = f"Новые ачивки: {shown}" if names else "Новая веха ачивок"
    if names and marks:
        text += " + веха"
    return [text + " — награды ждут в «Ачивках»"]


def social_text(done: set[str], note: str = "", reminder: bool = False) -> str:
    from hockey_bot.game import social

    names = {"channel": "Морган Гики", "chat": "Иван Морозов"}
    lines = [
        icon("cards", "🎁") + "<b>Наши соцсети</b>",
        "",
        "Подпишитесь и заберите эксклюзивные карты FACEOFF Make "
        "(OVR 73, MADE BY community, необменные):",
    ]
    for kind, (title, _chat, _card) in social.active().items():
        mark = "✅" if kind in done else "▫️"
        lines.append(f"{mark} {title} → {names.get(kind, 'карта')}")
    lines += ["", "Подпишитесь по кнопкам и нажмите «Я подписался»."]
    if reminder:
        lines += ["", "В канале — новости и анонсы, в чате — обмены и общение с игроками."]
    if note:
        lines += ["", escape(note)]
    return "\n".join(lines)


def _progress_bar(value: int, goal: int, width: int = 12) -> str:
    filled = min(width, int(width * value / goal)) if goal else width
    return "▰" * filled + "▱" * (width - filled)


def community_lines(total: int, reached_idx: list[int]) -> list[str]:
    from hockey_bot.game import community

    goal = community.goal()
    lines = [
        f"<b>{total:,} / {goal:,}</b> сообщений".replace(",", " "),
        _progress_bar(total, goal) + f" {min(100, total * 100 // goal)}%",
        "",
    ]
    for i, (need, rewards) in enumerate(community.steps()):
        mark = icon("check", "✅") if i in reached_idx else icon("dot", "⚪")
        lines.append(f"{mark}<b>{need:,}</b>".replace(",", " ") + f": {community.prose(rewards)}")
    return lines


def community_text(view, chat: str) -> str:
    from hockey_bot.game import community

    left = view.ends_at + timedelta(hours=3)
    lines = [
        icon("challenge", "🔥") + f"<b>Ивент чата · {escape(community.title())}</b>",
        "",
        f"Чат {escape(chat)} набирает {community.goal():,} сообщений. ".replace(",", " ")
        + "Награду каждой ступени получают все игроки бота.",
        "",
        *community_lines(view.total, view.reached),
        "",
        f"Ваших сообщений в счёте: {view.mine}",
        f"Идёт до {left:%d.%m %H:%M} МСК"
        if view.active
        else "Ивент закончился, открытые награды уже в коллекции.",
        "",
        "Считается каждое сообщение от двух символов, фото или стикер. Одинаковые подряд не считаются.",
    ]
    return "\n".join(lines)


# --- Steampunk ------------------------------------------------------------------------------
def _sp_date(value: str) -> str:
    return (datetime.fromisoformat(value) + timedelta(hours=3)).strftime("%d.%m")


def steampunk_text(view, now) -> str:
    from hockey_bot.game import steampunk as sp

    end = (sp.end() + timedelta(hours=3) - timedelta(seconds=1)).strftime("%d.%m")
    lines = [icon("event", "⚙") + f"<b>Стимпанк</b> · до {end}", ""]
    if not view.active:
        lines += [
            f"Ивент начнётся {_sp_date(economy.SP_START)}.",
            "Сейчас открыт ранний доступ: карты на выбор, эксклюзив и оформление.",
        ]
        return "\n".join(lines)
    worn = sum(1 for _, _, card in view.items if card)
    lines += [
        icon("gears", "⚙") + f"Шестерёнки: <b>{view.gears}</b> · Чертежи: <b>{view.blueprints}</b>",
        f"Матчи с шестерёнками сегодня: {view.today}/{economy.SP_GEAR_MATCHES_PER_DAY}",
        f"Победа +{economy.SP_GEARS_WIN}, поражение +{economy.SP_GEARS_LOSS}.",
        "",
        f"Снаряжение: {len(view.items)} из {len(economy.SP_GEAR)} · надето {worn} из "
        f"{economy.SP_GEAR_SLOTS}",
        f"Крафт: {len(view.crafted)} из {len(economy.SP_CRAFT)}",
        "",
        f"За шестерёнки: чертёж {economy.SP_BLUEPRINT_PRICE}, стимпанк-карта на выбор "
        f"{economy.SP_CARD_PRICE}, снаряжение {economy.SP_GEAR_PRICE}.",
        "Ещё один чертёж в день даёт 6-й трофей дня.",
        "В конце ивента шестерёнки, чертежи и снаряжение сгорают. Собранные карты остаются.",
    ]
    return "\n".join(lines)


def steampunk_gear_text(view) -> str:
    from hockey_bot.game import steampunk as sp

    lines = [icon("event", "⚙") + "<b>Снаряжение</b>", ""]
    owned = {code: (tier, card) for code, tier, card in view.items}
    for code in sp.GEAR_ORDER:
        if code in owned:
            tier, card = owned[code]
            where = f" · надето: {escape(card)}" if card else ""
            lines.append(f"<b>{sp.gear_title(code, tier)}</b>: {sp.gear_effect(code, tier)}{where}")
        else:
            lines.append(f"{sp.gear_name(code)}: нет")
    lines += [
        "",
        f"Надевается на карточку состава, работает на всё звено. Не больше "
        f"{economy.SP_GEAR_SLOTS} сразу, на одной карточке одно.",
        f"Улучшение: сталь → латунь {economy.SP_UPGRADE_COST[1]}, латунь → золото "
        f"{economy.SP_UPGRADE_COST[2]} шестерёнок. Новое снаряжение: {economy.SP_GEAR_PRICE}.",
    ]
    return "\n".join(lines)


def steampunk_item_text(code: str, tier: int, card: str | None) -> str:
    from hockey_bot.game import steampunk as sp

    lines = [icon("event", "⚙") + f"<b>{sp.gear_title(code, tier)}</b>", ""]
    lines.append(f"Эффект: {sp.gear_effect(code, tier)}")
    if tier < 3:
        lines.append(f"Следующий уровень: {sp.gear_effect(code, tier + 1)}")
    lines.append(f"Надето: {escape(card)}" if card else "Не надето")
    return "\n".join(lines)


def steampunk_craft_text(view) -> str:
    lines = [icon("event", "⚙") + "<b>Крафт</b>", ""]
    lines.append(
        icon("blueprints", "📘") + f"У вас: чертежи {view.blueprints} · шестерёнки {view.gears}"
    )
    lines.append("")
    for tid, bp, gears, name in economy.SP_CRAFT:
        done = " · собрана" if tid in view.crafted else ""
        lines.append(f"<b>{name}</b>: {bp} чертежей + {gears} шестерёнок{done}")
    lines += [
        "",
        "Каждую карту можно собрать один раз. Карты остаются после ивента и не обмениваются.",
    ]
    return "\n".join(lines)


def steampunk_bundle_text(state: str) -> str:
    lines = [
        icon("packs", "🎁") + "<b>Стимпанк · Ранний доступ</b>",
        "",
        f"{economy.SP_BUNDLE_PICKS} стимпанк-карты: выбираете сами.",
        "Эксклюзив: Максим Мамин, OVR 81, огненная карта только из этого набора.",
        "Оформление «Стимпанк» для всех экранов бота.",
        f"{economy.SP_BUNDLE_GEARS} шестерёнок и {economy.SP_BUNDLE_BLUEPRINTS} чертежа.",
        f"Цена: {economy.SP_BUNDLE_PRICE_RUB} ₽",
    ]
    if state == "soon":
        lines.append(f"В продаже с {_sp_date(economy.SP_BUNDLE_SALE[0])}.")
    elif state == "over":
        lines.append("Продажа закончилась.")
    return "\n".join(lines)


def bashkortostan_event_text(view) -> str:
    from hockey_bot.game import bashkortostan as bs

    last = bs.end() + timedelta(hours=3, seconds=-1)  # the event ends at 00:00 MSK
    lines = [
        icon("event", "🏒") + f"<b>Ивент «{economy.BS_EVENT_TITLE}»</b>",
        "",
        f"Марат Хуснутдинов, OVR 77, за {view.need} побед в боте.",
        f"Победы: {view.wins} из {view.need}",
    ]
    if view.claimed:
        lines.append("Карта Хуснутдинова уже в вашей коллекции.")
    elif view.ready:
        lines.append("Цель выполнена: заберите карту кнопкой ниже.")
    elif view.active:
        lines.append(f"Ивент до {last:%d.%m} включительно.")
    else:
        lines.append("Ивент закончился.")
    lines += [
        "",
        "Считаются победы, за которые бот начисляет награду за матч.",
        f"Набор «{economy.BS_BUNDLE_TITLE}»: Василевский и Жаровский с огнём, оформление "
        f"«Башкортостан» и {economy.BS_BUNDLE_COINS} монет за {economy.BS_BUNDLE_PRICE_RUB} ₽.",
    ]
    return "\n".join(lines)


def bashkortostan_bundle_text(state: str) -> str:
    lines = [
        icon("packs", "🎁") + f"<b>{economy.BS_BUNDLE_TITLE}</b>",
        "",
        "Эксклюзивы с огнём, только в этом наборе:",
        "Андрей Василевский, OVR 78, вратарь.",
        "Александр Жаровский, OVR 77.",
        "Оформление «Башкортостан» для всех экранов бота.",
        f"{economy.BS_BUNDLE_COINS} монет.",
        f"Цена: {economy.BS_BUNDLE_PRICE_RUB} ₽",
    ]
    if not economy.PAYMENTS_ON:
        lines.append(
            "Денежные покупки отключены."
        )
    if state == "soon":
        lines.append(f"В продаже с {_sp_date(economy.BS_BUNDLE_SALE[0])}.")
    elif state == "over":
        lines.append("Продажа закончилась.")
    else:
        # the sale ends at 00:00 MSK: the day before is the last one
        last = datetime.fromisoformat(economy.BS_BUNDLE_SALE[1]) + timedelta(hours=3, seconds=-1)
        lines.append(f"В продаже до {last:%d.%m} включительно.")
    return "\n".join(lines)


def halloween_bundle_text(state: str) -> str:
    lines = [
        icon("packs", "🎁") + "<b>Набор Хэллоуина</b>",
        "",
        f"{economy.HW_BUNDLE_PICKS} карты Haunted Ice: выбираете сами.",
        "Эксклюзив: Брэд Маршан, OVR 78, огненная карта только из этого набора.",
        "Оформление «Хэллоуин» для всех экранов бота.",
        f"{economy.HW_BUNDLE_CANDLES} свечей для личного трека.",
        f"Цена: {economy.HW_BUNDLE_PRICE_RUB} ₽",
    ]
    if state == "soon":
        lines.append(f"В продаже с {_sp_date(economy.HW_BUNDLE_SALE[0])}.")
    elif state == "over":
        lines.append("Продажа закончилась.")
    return "\n".join(lines)


def themes_text(have: list[str], current: str | None) -> str:
    from hockey_bot.game import themes as th

    lines = [icon("profile", "🎨") + "<b>Оформление</b>", ""]
    lines.append("Оформление меняет вид всех экранов бота только для вас.")
    now = th.THEMES[current][0] if current in th.THEMES else "обычное"
    lines.append(f"Сейчас: <b>{now}</b>")
    lines.append("")
    for code, (name, about, source) in th.THEMES.items():
        mark = "есть" if code in have else f"только в наборе «{source}»"
        # only the first letter: capitalize() would lowercase the bundle name
        lines.append(f"<b>{name}</b>: {about}. {mark[0].upper() + mark[1:]}.")
    lines += ["", "Нажмите «Превью», чтобы посмотреть оформление на своём профиле."]
    return "\n".join(lines)


# --- shop -----------------------------------------------------------------------------------
def _left_time(until) -> str:
    seconds = max(0, int((until - datetime.now(UTC)).total_seconds()))
    return f"{seconds // 3600} ч {seconds % 3600 // 60} мин"


def coins_word(n: int) -> str:
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return "монета"
    return "монеты" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "монет"


def _gift_title(day) -> str:
    from hockey_bot.game import shop

    return shop.gift_title(day)


def shop_text(view, waiting: int, now) -> str:
    from hockey_bot.game import credits

    lines = [
        icon("shop", "🛒") + "<b>Магазин</b> · обновится через " + _left_time(view.reset_at),
        "",
        icon("coin", "🪙") + f"Баланс: <b>{view.coins}</b> {coins_word(view.coins)}",
        icon("gift", "🎁")
        + "Подарок дня: "
        + (
            f"{_gift_title(view.day)}, заберите кнопкой ниже"
            if view.gift_ready
            else f"забран. Завтра: {_gift_title(view.day + timedelta(days=1))}"
        ),
    ]
    if view.gift_week:
        from hockey_bot.game import giftweek

        day, ready = view.gift_week
        total = len(economy.GIFT_WEEK)
        state = (
            f"{escape(giftweek.title(day))}, заберите кнопкой ниже"
            if ready
            else "забран"
            + (f". Завтра: {escape(giftweek.title(day + 1))}" if day + 1 < total else "")
        )
        lines.append(
            icon("gift", "🎁") + f"<b>Неделя подарков</b> · день {day + 1}/{total}: {state}"
        )
    if view.transfer_gift:
        lines.append(
            icon("gift", "🎁")
            + f"Подарок Transfers: карта <b>{escape(view.transfer_gift)}</b> — ваша, заберите "
            + "кнопкой ниже"
        )
    from hockey_bot.game import sales

    sale = sales.banner(now)
    if sale:
        lines.append(icon("plus", "🔥") + f"<b>{sale}</b>")
    if view.is_plus:
        lines.append("FACEOFF+: " + ("бонус дня готов" if view.plus_ready else "бонус дня забран"))
    if view.offers:
        lines += ["", "<b>Акции</b>"]
        for o in view.offers:
            until = f" до {_date(o.ends - timedelta(seconds=1))}" if o.ends else ""
            lines.append(f"Акция: {o.title}: {o.price_rub} ₽{until}")
    if view.promo_left is not None:
        promo = economy.TOTW_PROMO
        ends = datetime.fromisoformat(promo["sale"][1]) + timedelta(hours=3, seconds=-1)
        left = (
            f"осталось {view.promo_left} из {promo['limit']}"
            if view.promo_left
            else "вы уже купили максимум"
        )
        lines += [
            "",
            icon("trophy", "🏆") + f"<b>Team of the Week · Week {promo['week']}</b> за монеты",
            f"Любая карта {promo['week_ru']} на выбор: {promo['price']} "
            f"{coins_word(promo['price'])}, "
            f"не больше {promo['limit']} на игрока ({left}) · до {ends:%d.%m}",
        ]
    if getattr(view, "totm_left", None) is not None:
        totm = economy.TOTM_PROMO
        ends = datetime.fromisoformat(totm["sale"][1]) + timedelta(hours=3, seconds=-1)
        lines += [
            "",
            icon("trophy", "🏆") + f"<b>Team of the Month · {totm['week']}</b> за монеты",
            f"Любая карта {totm['week_ru']} на выбор (OVR 81–83): {totm['price']} "
            f"{coins_word(totm['price'])}, одна на игрока"
            + (" · вы уже купили" if not view.totm_left else "")
            + f" · до {ends:%d.%m}",
        ]
    if getattr(view, "live_daily", None):
        t, price, bought = view.live_daily
        done = " · куплено" if bought else ""
        lines += [
            "",
            icon("play", "🔴")
            + f"<b>LIVE-карта дня</b> · {escape(credits.name(t.last_name))} · {t.position} · "
            + f"OVR {t.base_ovr} + форма · {price} {coins_word(price)}{done}",
            "Её уровень — форма реального игрока за последние "
            + f"{economy.LIVE_FORM_GAMES} матчей.",
        ]
    lines += ["", "<b>Карты дня</b> · одинаковые для всех, видно до покупки"]
    for i, (offer, price) in enumerate(
        zip(view.cards, view.prices, strict=False)
    ):
        t = offer.template
        done = " · куплено" if i in view.bought else ""
        upgrade = f" · улучшение +{offer.level}" if offer.level else ""

        lines.append(
            f"{i + 1}. "
            + pos_icon(t.position)
            + f"<b>{escape(credits.name(t.last_name))}</b> · "
            + f"{t.position} · OVR <b>{offer.ovr}</b>{upgrade}"
            + f" · {escape(t.club_ru)} · {price} {coins_word(price)}{done}"
        )

    lines.append(
        f"{i + 1}. "
        + pos_icon(t.position)
        + f"<b>{escape(credits.name(t.last_name))}</b> · "
        + f"{t.position} · OVR <b>{offer.ovr}</b>{upgrade}"
        + f" · {escape(t.club_ru)} · {price} {coins_word(price)}{done}"
    )


def offer_text(code: str) -> str:
    from hockey_bot.game import bashkortostan, halloween, steampunk

    if code == "bs_bundle":
        return "Акция: bs_bundle\n" + bashkortostan_bundle_text(bashkortostan.bundle_state())
    if code == "hw_bundle":
        return "Акция: hw_bundle\n" + halloween_bundle_text(halloween.bundle_state())
    if code == "sp_bundle":
        return "Акция: sp_bundle\n" + steampunk_bundle_text(steampunk.bundle_state())
    if code == "pass_plus":
        return "Акция: pass_plus\n" + pass_plus_offer_text()
    if code == "pass_boost":
        return "Акция: pass_boost\n" + pass_boost_offer_text()
    if code == "starter":
        return "Акция: starter\n" + starter_offer_text()
    if code == "gs_pack":
        return "Акция: gs_pack\n" + gs_pack_offer_text()
    if code == "cap_hit":
        return (
            "Акция: cap_hit\n" + icon("plus", "💎") + "<b>Карта Cap Hit на выбор</b>\n\n"
            "Любая карта коллекции Cap Hit: выбираете сами из полного списка.\n"
            f"Цена: {economy.CAP_HIT_PACK_PRICE_RUB} ₽"
        )
    return "Акция: plus\n" + plus_text(None)


def credits_text(view) -> str:
    from hockey_bot.game import credits, economy

    lines = [
        icon("credits", "💜") + "<b>Кредиты</b>",
        "",
        icon("credits", "💜") + f"Кредиты: <b>{view.credits}</b>",
    ]
    if view.target is not None:
        t = view.target.template
        lines.append(
            f"Цель: {credits.name(t.first_name)} {credits.name(t.last_name)} {t.base_ovr} · "
            f"{min(view.credits, view.target.price)}/{view.target.price}"
        )
    else:
        lines.append("Цель: не выбрана. Выберите карту ниже, кредиты копятся на неё.")
    owned = sum(c.owned for c in view.road)
    lines += [
        "",
        f"Дорога: {owned} из {len(view.road)} карт · страница {view.page + 1}/{view.pages}",
    ]
    for _, c in view.shown:
        t = c.template
        state = "есть" if c.owned else f"{c.price} кредитов"
        lines.append(f"Карта: {credits.name(t.last_name)} {t.base_ovr} · {state}")
    lines += [
        "",
        "Как получить: шаги «Пути в Зал славы» (+100…250 за шаг) и прокачка карт "
        f"(+{economy.CREDITS_UPGRADE[0]} за +1 … +{economy.CREDITS_UPGRADE[-1]} за +5).",
        "Кредиты не продаются. Цель можно сменить, кредиты останутся.",
    ]
    return "\n".join(lines)


# --- tutorial ------------------------------------------------------------------------------------
TUTORIAL = {
    "match": (
        "Первый матч",
        "Нажмите «Найти соперника». Матч длится около минуты: 4 отрезка по 15 секунд. "
        "Перед каждым тайно выберите тактику: Давление бьёт Баланс, Баланс бьёт Оборону, "
        "Оборона ловит Давление на контратаках.",
    ),
    "gift": (
        "Подарок дня",
        "Каждый день в магазине ждёт бесплатный подарок: монеты, карты или опыт. Там же карты "
        "дня и карты на выбор за монеты — случайных карт нет, игрока выбираете вы.",
    ),
    "lineup": (
        "Новая карта в составе",
        "Сила звена — шесть карт. Поставьте в состав карту сильнее стартовой: за первые 3 матча "
        "дают 3 карты на выбор, за первую победу — ещё одну. «Состав» → позиция → карта. "
        "Одноклубники в звене играют сильнее.",
    ),
    "sbc": (
        "Сборка",
        "Лишние карты не пропадают: в «Сборках» сдайте их по условию и получите карту получше. "
        "Первая сборка — 3 любые карты, награда — карта на выбор до 75.",
    ),
    "upgrade": (
        "Улучшение карты",
        "Карты состава получают опыт в каждом матче. Когда опыта хватает, улучшите карту за "
        "монеты: +1 к рейтингу и всем характеристикам, до +5. «Коллекция» → карта → "
        "«Улучшить».",
    ),
}


def _tutorial_reward(kind: str, value) -> str:
    if kind == "coins":
        return f"{value} {coins_word(int(value))}"
    from hockey_bot.game.packs import pack_name

    return pack_name(str(value))


def tutorial_text(view, note: str = "") -> str:
    from hockey_bot.game import tutorial

    total = len(tutorial.STEPS)
    lines = [note, ""] if note else []
    if view is None or view.finished:
        return "\n".join(
            lines + [icon("trophy", "🏆") + "<b>Обучение пройдено!</b>", "", "Удачи на льду."]
        )
    title, how = TUTORIAL[view.code]
    _, kind, value = economy.TUTORIAL_STEPS[view.step]
    lines += [
        icon("help", "❓") + f"<b>Обучение · шаг {view.step + 1} из {total}</b>",
        "",
    ]
    for i, code in enumerate(tutorial.STEPS):
        mark = icon("check", "✅") if i < view.step else icon("dot", "▫️")
        name = f"<b>{TUTORIAL[code][0]}</b>" if i == view.step else TUTORIAL[code][0]
        lines.append(mark + name)
    lines += ["", f"<b>{title}</b>", how, ""]
    reward = _tutorial_reward(kind, value)
    if view.done:
        lines.append(icon("gift", "🎁") + f"Готово! Заберите награду: <b>{reward}</b>.")
    else:
        lines.append(icon("gift", "🎁") + f"Награда за шаг: {reward}.")
    lines.append("Обучение можно пропустить в любой момент.")
    return "\n".join(lines)


# --- admin: /stats -----------------------------------------------------------------------------

COIN_REASONS = {
    "match": "матчи",
    "reward": "награды",
    "giveaway": "розыгрыши",
    "quick_sell": "продажа карт",
    "event_task": "задания ивента",
    "nhl_plus": "FACEOFF+",
    "admin": "админ",
}
MATCH_MODES = {
    "ranked": "рейтинг",
    "friendly": "товарищ.",
    "tournament": "турниры",
    "boss": "боссы",
    "trick": "Trick",
}


def _n(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def admin_stats_text(report, days: int) -> str:
    since = report.since + timedelta(hours=economy.DAILY_RESET_UTC_OFFSET_HOURS)
    title = "сегодня" if days == 1 else f"за {days} дн."
    total = sum(report.matches.values())
    modes = " · ".join(
        f"{MATCH_MODES.get(mode, mode)} {_n(n)}" for mode, n in sorted(report.matches.items())
    )
    reasons = " · ".join(
        f"{COIN_REASONS.get(reason, reason)} {_n(total_)}" for reason, total_ in report.coin_reasons
    )
    t, g = report.tournaments, report.giveaways
    lines = [
        icon("top", "📊") + f"<b>Статистика · {title}</b>",
        f"с {since:%d.%m %H:%M} МСК",
        "",
        f"Игроков: {_n(report.players)} · новых: {_n(report.new)}",
        f"Заходили: {_n(report.active)} · играли: {_n(report.played)}",
        f"Матчей: {_n(total)}" + (f" ({modes})" if modes else ""),
        f"С ботами: {_n(report.vs_bots)} · отменено: {_n(report.cancelled)}",
        "",
        f"Монет выдано: {_n(report.coins_in)} · потрачено: {_n(report.coins_out)}",
    ]
    if reasons:
        lines.append(f"Откуда: {reasons}")
    lines += [
        "",
        f"Креаторов: {report.creators} · заявок ждут: {report.applications}",
        f"Турниры: идут {t.get('registration', 0) + t.get('checkin', 0) + t.get('running', 0)}"
        f" · завершено {t.get('finished', 0)} · отменено {t.get('cancelled', 0)}",
        f"Розыгрыши: идут {g.get('open', 0)} · подведено {g.get('drawn', 0)}",
    ]
    return "\n".join(lines)


SALE_TITLES = {
    "give_starter": "Стартовый набор",
    "give_gs_pack": "Пак Global Series",
    "give_bs_bundle": "Земля Салавата",
    "give_hw_bundle": "Набор Хэллоуина",
    "give_sp_bundle": "Стимпанк",
    "give_pass": "Pass+",
    "give_pass_boost": "Рывок",
}


def _pct(part: int, whole: int) -> str:
    return f"{round(100 * part / whole)} %" if whole else "—"


def admin_ad_text(report) -> str:
    """/ad: who came since a moment, what they did and paid; the payback if the cost is given."""
    since = report.since + timedelta(hours=economy.DAILY_RESET_UTC_OFFSET_HOURS)
    n = report.new
    organic = n - report.by_referral - report.by_promo
    lines = [
        icon("top", "📊") + "<b>Реклама · приток</b>",
        f"с {since:%d.%m %H:%M} МСК",
        "",
        f"Новых игроков: <b>{_n(n)}</b>",
        f"Без ссылки друга и промокода: {_n(max(organic, 0))}"
        f" · по ссылке друга: {_n(report.by_referral)} · по промокоду: {_n(report.by_promo)}",
        "",
        f"Выбрали лигу: {_n(report.chose_side)} ({_pct(report.chose_side, n)})",
        f"Сыграли матч: {_n(report.played)} ({_pct(report.played, n)})",
        f"Сыграли 3+: {_n(report.played3)} ({_pct(report.played3, n)})",
        f"Вернулись на следующий день: {_n(report.came_back)} ({_pct(report.came_back, n)})",
        "",
        f"Купили из новых: {_n(report.new_buyers)} · {_n(report.new_rub)} ₽",
    ]
    if report.new_stars:
        lines.append(f"Звёзд от новых: {_n(report.new_stars)}")
    if report.sales:
        sold = " · ".join(
            f"{SALE_TITLES.get(a, a)} {k} ({_n(rub)} ₽)" for a, k, rub in report.sales
        )
        total = sum(rub for _, _, rub in report.sales)
        lines += ["", f"Все продажи за это время: {_n(total)} ₽", sold]
    if report.stars:
        lines.append(f"Звёзд за это время: {_n(report.stars)}")
    if report.cost:
        lines += [
            "",
            f"Расход: {_n(report.cost)} ₽",
            f"Цена игрока: {_n(round(report.cost / n)) + ' ₽' if n else '—'}"
            f" · цена сыгравшего: {_n(round(report.cost / report.played)) + ' ₽' if report.played else '—'}",
            f"Окупилось продажами новым: {_pct(report.new_rub, report.cost)}",
        ]
    lines += [
        "",
        "<i>Продажи — по выдачам продавца, по сегодняшним ценам; Звёзды — по оплатам.</i>",
    ]
    return "\n".join(lines)


def admin_salavat_check_text(rows) -> str:
    """/salavat_check: the «Земля Салавата» wins and claim of the players found."""
    out = []
    for r in rows:
        u = r.user
        if r.claimed_at:
            state = f"забрал {r.claimed_at + timedelta(hours=3):%d.%m %H:%M} МСК"
        elif r.wins >= r.need:
            state = "может забрать: /salavat → кнопка"
        else:
            state = f"не хватает {r.need - r.wins} побед"
        card = "есть" if r.has_card else "нет"
        out.append(
            f"#{u.id} · tg {u.tg_id} · {escape(u.display_name)}\n"
            f"Победы в ивенте: {min(r.wins, r.need)}/{r.need}"
            + (f" (всего {r.wins})" if r.wins > r.need else "")
            + f" · {state}\nКарта Хуснутдинова в коллекции: {card}"
        )
    return "\n\n".join(out)


# --- «Trick or Treating» (31.10) ----------------------------------------------------------------

TRICK_RULES = (
    "Стуки дают матчи: победа над игроком +2, поражение +1, матч с ботом +1. "
    f"За дверью: Treat — конфеты, Trick — матч с призраками (без рейтинга), сюрприз — "
    f"мешок конфет и пак. Дом №{economy.TRICK_DOORS} — дом с привидениями. Прошёл улицу — "
    "открывается новая: призраки сильнее, конфет больше."
)


def _msk(at: datetime) -> str:
    return f"{at + timedelta(hours=3):%H:%M}"


def trick_text(view, now: datetime) -> str:
    from hockey_bot.game import trick

    head = icon("gift", "🎃") + "<b>Trick or Treating</b> · 31.10"
    if not view.active:
        when = (
            "Ивент завершён. Призы уже пришли победителям."
            if now >= trick.END
            else "Начнётся 31.10 в 00:00 МСК. У каждого будет своя улица из "
            f"{economy.TRICK_DOORS} домов и {economy.TRICK_START_KNOCKS} стука на старт."
        )
        return f"{head}\n\n{when}\n\n{TRICK_RULES}\n\n{trick_prizes_text()}"
    lines = [
        head,
        "",
        f"Улица <b>{view.street}</b> · дом <b>{view.door}</b> из {economy.TRICK_DOORS}",
        f"Стуков: <b>{view.knocks}</b> · конфет: <b>{view.candies}</b>"
        + (f" · место: <b>{view.place}</b>" if view.place else ""),
    ]
    if view.pending == "haunted":
        lines += [
            "",
            "Дом с привидениями! Сильные призраки и большой мешок конфет — сыграйте матч.",
        ]
    elif view.pending:
        lines += ["", "За дверью призраки! Сыграйте матч Trick, чтобы пройти дальше."]
    if view.witching:
        lines += ["", "Ведьмин час: все конфеты ×2!"]
    elif view.next_witching:
        lines += ["", f"Следующий ведьмин час (конфеты ×2): {_msk(view.next_witching)} МСК"]
    lines += ["", TRICK_RULES]
    return "\n".join(lines)


def trick_prizes_text() -> str:
    return (
        "Призы в 00:00 МСК: 1 место — эксклюзив «Король Хэллоуина» (Анже Копитар 79, один на "
        "сервер), 2–5 — карта Haunted Ice на выбор, 6–20 — 1000 монет. Каждому, кто пройдёт "
        "первую улицу, — пак сразу."
    )


def trick_knock_alert(got) -> str:
    return {
        "treat": f"Treat! +{got.candies} конфет",
        "surprise": f"Сюрприз! +{got.candies} конфет и пак",
        "trick": "Trick! Призраки зовут на матч",
        "haunted": "Дом с привидениями!",
    }[got.kind]


def trick_knock_text(got) -> str:
    door = f"Улица {got.street}, дом {got.door}: "
    if got.kind == "treat":
        text = icon("gift", "🍬") + door + f"<b>Treat!</b> +{got.candies} конфет."
    elif got.kind == "surprise":
        text = icon("packs", "🎁") + door + f"<b>Сюрприз!</b> +{got.candies} конфет."
    elif got.kind == "haunted":
        text = icon("challenge", "🏚") + door + "<b>дом с привидениями.</b> Победите призраков."
    else:
        text = icon("challenge", "👻") + door + "<b>Trick!</b> Призраки вызывают на матч."
    for line in got.extra:
        text += "\n" + escape(line)
    return text


def trick_fight_text() -> str:
    return (
        icon("play", "👻")
        + "<b>Trick: матч с призраками улицы</b>\n\nБез рейтинга. Победа — ×3 конфет, "
        "поражение — утешительная горсть. Табло — следующим сообщением."
    )


def trick_match_line(tr: dict) -> str | None:
    if tr.get("knocks"):
        n = tr["knocks"]
        return f"Trick or Treating: +{n} {'стук' if n == 1 else 'стука'}"
    if "candies" in tr:
        text = f"Trick or Treating: +{tr['candies']} конфет" + (
            " · дом с привидениями" if tr.get("haunted") else ""
        )
        return " · ".join([text, *map(escape, tr.get("extra") or [])])
    return None


def rival_text(opponent: User | None, strength: float | None) -> str:
    """The caption of the opponent's line shown before a match (bot/notifier.match_started)."""
    # no rating: a fill-in bot has none worth showing and must look like any other player
    lines = [
        icon("lineup", "👕") + "<b>Состав соперника</b>",
        f"Соперник: {name(opponent)}",
        f"Сила звена: <b>{strength:.1f}</b>" if strength else "Состав соперника неполный.",
        "",
        "Матч начинается — тактику выбирайте на табло ниже.",
    ]
    return "\n".join(lines)
