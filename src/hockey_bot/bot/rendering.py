"""Monochrome Telegram covers. No disk writes, Telegram calls or database access.

An image is a cover, not a copy of the caption: it shows the few facts that matter on a
screen (score, rating, cards). The caption keeps the full text, so a parse miss only costs
the cover its detail and falls back to a clean list layout.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from contextvars import ContextVar
from datetime import UTC, datetime
from functools import lru_cache
from html import unescape
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter, ImageFont, ImageOps

from hockey_bot.paths import project_root

log = logging.getLogger(__name__)

WIDTH = 1080
PAD = 72
# One neutral scale, no accent colour. Contrast on BG: INK 18.6:1, SECONDARY 7.6:1.
BG = "#0b0b0c"
SURFACE = "#161618"
LINE = "#2c2c2e"
STRONG_LINE = "#48484a"
INK = "#f5f5f7"
SECONDARY = "#a1a1a6"
# Compatibility aliases for older imports.
PANEL, MUTED, ACCENT = SURFACE, SECONDARY, INK

FONTS = Path(__file__).parent / "assets"
FACES = {
    "regular": "Inter-Regular.ttf",
    "medium": "Inter-Medium.ttf",
    "semibold": "Inter-SemiBold.ttf",
    "bold": "InterDisplay-Bold.ttf",
    "num": "InterDisplay-Bold.ttf",  # digits and punctuation only
}
_slots = asyncio.Semaphore(2)
_SYMBOLS = re.compile("[\u2600-\u27bf\U0001f000-\U0001faff\ufe0f\u200d]")


def plain(text: str) -> str:
    return unescape(re.sub(r"<[^>]*>", "", text))


def clean(text: str) -> str:
    """Drop emoji the text face cannot draw (they stay in the caption)."""
    return _SYMBOLS.sub("", text).strip()


def caption(text: str) -> str:
    """Bound in UTF-16 units, without splitting HTML or a Unicode code point."""
    value = plain(text)
    if len(value.encode("utf-16-le")) <= 2048:
        return value
    # Preserve decisions and rewards at the end of a live board.
    head = value.splitlines()[0].encode("utf-16-le")[:240].decode("utf-16-le", errors="ignore")
    tail = value.encode("utf-16-le")[-1700:].decode("utf-16-le", errors="ignore")
    tail = tail.partition("\n")[2] or tail
    return head + "\n…\n" + tail


def rich_caption(text: str) -> tuple[str, str | None]:
    """HTML caption (bold, premium emoji) when it fits Telegram's 1024 visible characters;
    otherwise the bounded plain caption."""
    if len(plain(text).encode("utf-16-le")) <= 2048:
        return text, "HTML"
    return caption(text), None


@lru_cache(maxsize=256)
def font(size: int, bold: bool = False, weight: str | None = None):
    return ImageFont.truetype(str(FONTS / FACES[weight or ("bold" if bold else "regular")]), size)


def asset_name(template_id: str, level: int) -> str:
    return hashlib.sha256(f"{template_id}:{level}".encode()).hexdigest() + ".jpg"


def wrap(
    value: str, size: int, width: int, bold: bool = False, weight: str | None = None
) -> list[str]:
    """Measure glyphs, including long unbroken names; never shrink body type."""
    face = font(size, bold, weight)
    result = []
    for paragraph in value.splitlines() or [""]:
        line = ""
        for char in paragraph:
            if line and face.getlength(line + char) > width:
                split = line.rfind(" ")
                if split > len(line) // 2:
                    result.append(line[:split])
                    line = line[split + 1 :] + char
                else:
                    result.append(line)
                    line = char
            else:
                line += char
        result.append(line.rstrip())
    return result


def label(draw, xy, text, size=28, color=INK, bold=False, weight=None, anchor="la"):
    draw.text(xy, text, font=font(size, bold, weight), fill=color, anchor=anchor)


def number(draw, xy, value, size, color=INK, anchor="la"):
    draw.text(xy, str(value), font=font(size, weight="num"), fill=color, anchor=anchor)


def eyebrow(draw, xy, text, color=SECONDARY, anchor="l"):
    """Small uppercase label with tracking; anchor l / m / r on the x position."""
    face, value, tracking = font(21, weight="semibold"), clean(text).upper(), 2.5
    total = sum(face.getlength(c) for c in value) + tracking * max(0, len(value) - 1)
    x, y = xy
    x -= {"l": 0, "m": total / 2, "r": total}[anchor]
    for char in value:
        draw.text((x, y), char, font=face, fill=color)
        x += face.getlength(char) + tracking


# --- currency logos: an icon in front of every amount, with the currency named ---------------
CURRENCIES = {  # code: (one, few, many)
    "coins": ("монета", "монеты", "монет"),
    "credits": ("кредит", "кредита", "кредитов"),
    "candles": ("свеча", "свечи", "свечей"),
    "gears": ("шестерёнка", "шестерёнки", "шестерёнок"),
    "blueprints": ("чертёж", "чертежа", "чертежей"),
}


def plural(n: int, forms: tuple[str, str, str]) -> str:
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    return forms[1] if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else forms[2]


@lru_cache(maxsize=64)
def currency_icon(code: str, size: int) -> Image.Image:
    path = FONTS / "currency" / f"{code}.png"
    if not path.is_file():
        icon = Image.new("RGBA", (size, size))
        draw = ImageDraw.Draw(icon)
        draw.ellipse((1, 1, size - 2, size - 2), outline=INK, width=max(1, size // 14))
        draw.text(
            (size // 2, size // 2),
            code[:1].upper(),
            font=font(max(8, size // 2), bold=True),
            fill=INK,
            anchor="mm",
        )
        return icon
    with Image.open(path) as im:
        return im.convert("RGBA").resize((size, size), Image.LANCZOS)


def paste_icon(image: Image.Image, code: str, xy: tuple[int, int], size: int) -> None:
    icon_img = currency_icon(code, size)
    if image.mode == "RGBA":
        image.alpha_composite(icon_img, xy)
    else:
        image.paste(icon_img, xy, icon_img)


def money(
    image: Image.Image,
    xy: tuple[float, float],
    code: str,
    amount,
    size: int = 30,
    color: str = INK,
    weight: str | None = "semibold",
    anchor: str = "lm",
    word: bool = True,
) -> int:
    """Logo + «1340 кредитов». anchor lm / rm / mm on the vertical middle. Returns the width."""
    value = str(amount)
    digits = re.sub(r"\D", "", value)
    text = value + (" " + plural(int(digits), CURRENCIES[code]) if word and digits else "")
    face = font(size, weight=weight)
    icon_size = round(size * 1.35)
    gap = round(size * 0.3)
    width = icon_size + gap + round(face.getlength(text))
    x, y = xy
    x0 = x - width if anchor == "rm" else (x - width / 2 if anchor == "mm" else x)
    paste_icon(image, code, (round(x0), round(y - icon_size / 2)), icon_size)
    ImageDraw.Draw(image).text((x0 + icon_size + gap, y), text, font=face, fill=color, anchor="lm")
    return width


def faceoff(draw, cx, cy, r):
    """Quiet signature: a centre-ice circle drawn in hairline."""
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=LINE, width=3)
    draw.ellipse((cx - 9, cy - 9, cx + 9, cy + 9), fill=LINE)


def hairline(draw, y, x0=PAD, x1=WIDTH - PAD):
    draw.line((x0, y, x1, y), fill=LINE, width=2)


def header(image, title, subtitle="FACEOFF", size=60) -> int:
    """Eyebrow + title; returns the y where content may start."""
    draw = ImageDraw.Draw(image)
    eyebrow(draw, (PAD, 64), subtitle)
    rows = wrap(clean(title), size, WIDTH - 2 * PAD, weight="bold")
    for i, line in enumerate(rows):
        label(draw, (PAD, 104 + i * (size + 12)), line, size, weight="bold")
    return 104 + len(rows) * (size + 12) + 28


def canvas(height: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", (WIDTH, int(height)), BG)
    return image, ImageDraw.Draw(image)


# --- Themes: the player's chosen decorations over every screen --------------------------------
THEME_OVERRIDE: str | None = None  # "" = never, a code = always (previews and tests)
CURRENT_THEME: ContextVar[str | None] = ContextVar("current_theme", default=None)


def theme(now: datetime | None = None) -> str | None:
    """Theme of the player this screen is drawn for (set by the user middleware / notifier)."""
    if THEME_OVERRIDE is not None:
        return THEME_OVERRIDE or None
    return CURRENT_THEME.get()


THEME_ASSETS = {"halloween": ("halloween", "hw", "Хэллоуин в FACEOFF", "#7dff9b")}
THEME_ASSETS["steampunk"] = ("steampunk_theme", "sp", "Стимпанк в FACEOFF", "#c9a85a")
# art: scripts/render_bs_theme.cjs (shapes of the Card Studio collection)
THEME_ASSETS["bashkortostan"] = ("bashkortostan_theme", "bs", "Башкортостан в FACEOFF", "#f2c230")
# art: scripts/render_creator_theme.py (the creator mark of the Creators collection)
THEME_ASSETS["creator"] = ("creator_theme", "cr", "Официальный креатор FACEOFF", "#4ade80")
# art: scripts/render_valhalla_theme.py (runes and ravens of the Card Studio template Valhalla)
THEME_ASSETS["valhalla"] = ("valhalla_theme", "va", "Вальхалла · FACEOFF Pass+", "#7fd4ff")
# art: scripts/render_staff_theme.py (the gold geometry of the Card Studio template Staff · Seraph)
THEME_ASSETS["staff"] = ("staff_theme", "st", "Команда FACEOFF", "#f5c542")
# art: scripts/render_elite_theme.py (hearts and sparkles of the Card Studio template Pink Elite)
THEME_ASSETS["elite"] = ("elite_theme", "el", "Элита FACEOFF", "#ff4fa3")


@lru_cache(maxsize=8)
def _deco(name: str, code: str = "halloween") -> Image.Image:
    folder, prefix, *_ = THEME_ASSETS[code]
    with Image.open(FONTS / folder / f"{prefix}_{name}.png") as src:
        return src.convert("RGBA")


def dress(image: Image.Image, code: str = "halloween") -> Image.Image:
    """Corner art (behind the content) in the top-right corner, a themed strip below."""
    folder, prefix, *_ = THEME_ASSETS[code]
    if not (FONTS / folder / f"{prefix}_ground.png").is_file():
        return image
    ground, web, bats = _deco("ground", code), _deco("web", code), _deco("bats", code)
    strip = 150
    out = Image.new("RGBA", (image.width, image.height + strip), BG)
    out.paste(image.convert("RGBA"), (0, 0))
    out.alpha_composite(ground, (0, out.height - ground.height))
    # Web and bats sit behind the content: they only show on the bare page background.
    free = image.convert("L").point(lambda v: 255 if v <= 16 else 0)
    for layer, (x, y) in (
        (web, (out.width - web.width, 0)),
        (bats, (out.width - web.width - bats.width + 150, 6)),
    ):
        layer = layer.copy()
        alpha = layer.getchannel("A")
        hole = free.crop((x, y, x + layer.width, y + layer.height))
        layer.putalpha(ImageChops.multiply(alpha, hole))
        out.alpha_composite(layer, (x, y))
    draw = ImageDraw.Draw(out)
    _, _, caption_text, color = THEME_ASSETS[code]
    eyebrow(draw, (PAD, out.height - 58), caption_text, color=color)
    image.close()
    return out.convert("RGB")


def encode(image: Image.Image, themed: bool = True) -> bytes:
    code = theme() if themed else None
    if code in THEME_ASSETS:
        image = dress(image, code)
    try:
        with BytesIO() as stream:
            # 4:2:0 and no optimize pass: ~35 % smaller uploads, 3x faster encode; the
            # monochrome UI has no chroma detail to lose.
            image.save(stream, format="JPEG", quality=86, subsampling=2)
            return stream.getvalue()
    finally:
        image.close()


def placeholder() -> bytes:
    """The loading screen of the current theme: shown with the new text and buttons while the
    screen's own picture uploads (bot/presentation.py), so the player sees why he waits."""
    image = Image.new("RGB", (WIDTH, 480), BG)
    draw = ImageDraw.Draw(image)
    eyebrow(draw, (PAD, 70), "FACEOFF")
    label(draw, (PAD, 196), "Загружаю экран", 64, INK, weight="bold", anchor="lm")
    label(
        draw,
        (PAD, 262),
        "Текст и кнопки ниже уже новые — можно жать дальше.",
        30,
        SECONDARY,
        anchor="lm",
    )
    # a puck sliding along a progress line
    y = 360
    draw.rounded_rectangle((PAD, y - 4, WIDTH - PAD, y + 4), 4, fill=LINE)
    done = PAD + (WIDTH - 2 * PAD) * 0.62
    draw.rounded_rectangle((PAD, y - 4, done, y + 4), 4, fill=INK)
    draw.ellipse((done - 22, y - 22, done + 22, y + 22), fill=INK)
    draw.ellipse((done - 14, y - 14, done + 14, y + 14), fill=SURFACE)
    for i in range(3):  # three dots: «loading»
        x = PAD + 6 + i * 26
        draw.ellipse((x - 6, 420 - 6, x + 6, 420 + 6), fill=INK if i < 2 else STRONG_LINE)
    return encode(image)


def _lines(text: str) -> list[str]:
    return [clean(line) for line in plain(text).splitlines()]


def _find(lines: list[str], pattern: str) -> re.Match | None:
    for line in lines:
        found = re.search(pattern, line)
        if found:
            return found
    return None


# --- generic ----------------------------------------------------------------------------------


def render_list(text: str, subtitle: str = "FACEOFF") -> bytes:
    lines = _lines(text)
    title = lines[0] if lines and lines[0] else "FACEOFF"
    rows: list[tuple[str, list[str]]] = []
    for line in lines[1:]:
        if not line:
            rows.append(("gap", []))
            continue
        bullet = line.startswith("•")
        rows.append(
            ("bullet" if bullet else "line", wrap(line.lstrip("• "), 30, WIDTH - 2 * PAD - 36))
        )
    probe = Image.new("RGB", (WIDTH, 10))
    y = header(probe, title, subtitle)
    probe.close()
    height = y + sum(24 if kind == "gap" else len(r) * 42 + 18 for kind, r in rows) + PAD
    image, draw = canvas(max(480, height))
    y = header(image, title, subtitle)
    for kind, rows_ in rows:
        if kind == "gap":
            y += 24
            continue
        x = PAD + (36 if kind == "bullet" else 0)
        if kind == "bullet":
            draw.ellipse((PAD + 6, y + 15, PAD + 16, y + 25), fill=SECONDARY)
        for i, row in enumerate(rows_):
            label(draw, (x, y + i * 42), row, 30)
        y += len(rows_) * 42 + 18
    return encode(image)


def render_summary(text: str, kind: str = "summary") -> bytes:
    screen = SCREENS.get(kind)
    if screen is not None:
        try:
            return screen(text)
        except (AttributeError, IndexError, KeyError, ValueError):
            log.warning("cover layout fell back to list", extra={"screen": kind})
    return render_list(text)


# --- menu, welcome, challenge -----------------------------------------------------------------




def render_menu(text: str) -> bytes:
    background_path = FONTS / "menu_background.png"

    with Image.open(background_path) as source:
        image = ImageOps.fit(
            source.convert("RGB"),
            (WIDTH, 720),
            method=Image.LANCZOS,
        )

    return encode(image)



def render_launch(text: str) -> bytes:
    lines = _lines(text)
    left = _find(lines, r"^До старта: (\d+) ч (\d+) мин")
    image, draw = canvas(900)
    faceoff(draw, WIDTH - 90, 150, 230)
    eyebrow(draw, (PAD, 64), "FACEOFF")
    label(draw, (PAD, 112), "Скоро старт", 68, weight="bold")
    label(draw, (PAD, 200), "5 октября · 00:00 МСК", 32, SECONDARY)
    hairline(draw, 300)
    eyebrow(draw, (PAD, 350), "До старта")
    hours, minutes = (left.group(1), left.group(2)) if left else ("0", "00")
    for i, (value, unit) in enumerate(((hours, "часов"), (minutes, "минут"))):
        x = PAD + i * (WIDTH - 2 * PAD) // 2
        number(draw, (x, 400), value.zfill(2), 200)
        label(draw, (x + 6, 640), unit, 30, SECONDARY)
    hairline(draw, 720)
    label(draw, (PAD, 770), "Бот пришлёт сообщение в момент старта", 30, SECONDARY)
    return encode(image)


def render_welcome(text: str) -> bytes:
    image, draw = canvas(820)
    faceoff(draw, WIDTH - 90, 150, 230)
    eyebrow(draw, (PAD, 64), "FACEOFF")
    for i, row in enumerate(("Соберите звено.", "Играйте за минуту.")):
        label(draw, (PAD, 112 + i * 80), row, 68, weight="bold")
    label(draw, (PAD, 290), "6 карточек и 300 монет на старт", 30, SECONDARY)
    top, bottom = 400, 690
    draw.rounded_rectangle((PAD, top, WIDTH - PAD, bottom), 28, outline=LINE, width=2)
    draw.line((WIDTH // 2, top + 30, WIDTH // 2, bottom - 30), fill=LINE, width=2)
    for i, (league, full) in enumerate(
        (("НХЛ", "Национальная лига"), ("КХЛ", "Континентальная лига"))
    ):
        cx = PAD + (WIDTH - 2 * PAD) * (1 + 2 * i) // 4
        label(draw, (cx, top + 120), league, 104, weight="bold", anchor="mm")
        label(draw, (cx, top + 222), full, 26, SECONDARY, anchor="mm")
    label(draw, (WIDTH // 2, 750), "Сторону выбирают один раз", 26, SECONDARY, anchor="mm")
    return encode(image)


def render_challenge(text: str) -> bytes:
    lines = _lines(text)
    name = lines[0].replace(" вызывает вас на товарищеский матч.", "")
    image, draw = canvas(640)
    faceoff(draw, WIDTH - 90, 150, 230)
    eyebrow(draw, (PAD, 64), "Товарищеский матч")
    rows = wrap(name, 72, WIDTH - 2 * PAD - 120, weight="bold")[:2]
    for i, row in enumerate(rows):
        label(draw, (PAD, 112 + i * 84), row, 72, weight="bold")
    y = 112 + len(rows) * 84 + 8
    label(draw, (PAD, y), "вызывает вас на матч", 40, SECONDARY)
    hairline(draw, 520)
    label(draw, (PAD, 556), "1 минута · очки карт не меняются", 28, SECONDARY)
    return encode(image)


# --- profile, leaderboard, history ------------------------------------------------------------


def render_profile(text: str) -> bytes:
    lines = _lines(text)
    name = lines[0]
    side = _find(lines, r"^Сторона: (.+)$").group(1)
    rating = _find(lines, r"^Очки карт: (\d+)")
    place = _find(lines, r"место #(\d+)")
    games = _find(lines, r"^Матчи: (\d+) · В: (\d+) · ПОТ: (\d+) · П: (\d+)")
    goals = _find(lines, r"^Шайбы: (\d+) – (\d+)")
    coins = _find(lines, r"^Монеты: (\d+)")
    owned = _find(lines, r"^Карточки: (\d+) · Карты к выбору: (\d+)")
    image, draw = canvas(1000)
    faceoff(draw, WIDTH - 90, 150, 230)
    member = any(line.startswith("FACEOFF+: активна") for line in lines)
    eyebrow(draw, (PAD, 64), f"Профиль · {side}" + (" · FACEOFF+" if member else ""))
    rows = wrap(name, 68, WIDTH - 2 * PAD - 120, weight="bold")[:2]
    for i, row in enumerate(rows):
        label(draw, (PAD, 112 + i * 80), row, 68, weight="bold")
    tiles = [
        ("Очки карт", rating.group(1), f"место #{place.group(1)}" if place else "без места"),
        (
            "Матчи",
            games.group(1),
            f"{games.group(2)} В · {games.group(3)} ПОТ · {games.group(4)} П",
        ),
        ("Шайбы", f"{goals.group(1)}–{goals.group(2)}", "забито – пропущено"),
        ("Монеты", coins.group(1), "на карты"),
    ]
    half = (WIDTH - 2 * PAD) // 2
    top = 330
    for i, (title, value, note) in enumerate(tiles):
        col, row = i % 2, i // 2
        x = PAD + col * (half + 40) - (0 if col == 0 else 40) + (40 if col else 0)
        y = top + row * 270
        if col == 0:
            hairline(draw, y)
        eyebrow(draw, (x, y + 40), title)
        number(draw, (x, y + 86), value, 76)
        label(draw, (x, y + 192), note, 26, SECONDARY)
    draw.line((PAD + half, top + 30, PAD + half, top + 510), fill=LINE, width=2)
    hairline(draw, top + 540)
    if owned:
        label(
            draw,
            (PAD, top + 580),
            f"Карточки · {owned.group(1)}    Карты к выбору · {owned.group(2)}",
            28,
            SECONDARY,
        )
    return encode(image)


_TOP_ROW = re.compile(r"^(\d+)\. (.*) \(([^()]*)\) — (\d+) · (\d+) побед( ← вы)?$")


def render_top(text: str) -> bytes:
    lines = _lines(text)
    rows = [m for m in (_TOP_ROW.match(line) for line in lines) if m]
    if not rows:
        return render_list(text)
    footer = _find(lines, r"^Ваше место: #(\d+) · очки (\d+)")
    row_h = 104
    image, draw = canvas(250 + len(rows) * row_h + (110 if footer else 0) + 40)
    title = clean(lines[0]) if lines else "Таблица лидеров"
    y = header(image, title, "Рейтинги")
    for m in rows:
        rank, name, side, rating, wins, you = m.groups()
        if you:
            draw.rounded_rectangle(
                (PAD - 24, y + 6, WIDTH - PAD + 24, y + row_h - 6), 20, fill=SURFACE
            )
        number(draw, (PAD, y + row_h // 2), rank, 34, INK if int(rank) <= 3 else SECONDARY, "lm")
        name_row = wrap(name, 34, 560, weight="medium")[0]
        label(draw, (PAD + 92, y + 22), name_row + (" · вы" if you else ""), 34, weight="medium")
        label(draw, (PAD + 92, y + 64), f"{side} · {wins} побед", 24, SECONDARY)
        number(draw, (WIDTH - PAD, y + row_h // 2), rating, 40, anchor="rm")
        if not you:
            hairline(draw, y + row_h)
        y += row_h
    if footer:
        label(
            draw,
            (PAD, y + 50),
            f"Ваше место #{footer.group(1)} · очки {footer.group(2)}",
            28,
            SECONDARY,
        )
    return encode(image)


_HISTORY_ROW = re.compile(
    r"^#(\d+) · (Победа|Поражение) (\d+):(\d+)( ОТ| Б)? · vs (.*?) · (товарищ\.|[+-]\d+)$"
)
_CANCELLED_ROW = re.compile(r"^#(\d+) · vs (.*) · отменён$")


def render_history(text: str) -> bytes:
    lines = _lines(text)
    rows = [line for line in lines if _HISTORY_ROW.match(line) or _CANCELLED_ROW.match(line)]
    if not rows:
        return render_list(text)
    row_h = 112
    image, draw = canvas(250 + len(rows) * row_h + 40)
    y = header(image, "История", "Последние матчи")
    for line in rows:
        cy = y + row_h // 2
        m = _HISTORY_ROW.match(line)
        if m:
            _, result, mine, theirs, extra, opponent, delta = m.groups()
            won = result == "Победа"
            box = (PAD, cy - 28, PAD + 56, cy + 28)
            if won:
                draw.ellipse(box, fill=INK)
            else:
                draw.ellipse(box, outline=STRONG_LINE, width=3)
            label(
                draw,
                (PAD + 28, cy),
                "В" if won else "П",
                26,
                BG if won else SECONDARY,
                weight="semibold",
                anchor="mm",
            )
            number(draw, (PAD + 92, cy), f"{mine}:{theirs}", 40, anchor="lm")
            if extra:
                after = PAD + 92 + font(40, weight="num").getlength(f"{mine}:{theirs}") + 14
                label(
                    draw, (after, cy), extra.strip(), 24, SECONDARY, weight="semibold", anchor="lm"
                )
            label(draw, (PAD + 320, cy), "vs " + wrap(opponent, 32, 380)[0], 32, anchor="lm")
            friendly = delta.startswith("товарищ")
            label(
                draw,
                (WIDTH - PAD, cy),
                "товарищ." if friendly else delta,
                26 if friendly else 32,
                SECONDARY if friendly or delta.startswith("-") else INK,
                weight="semibold",
                anchor="rm",
            )
        else:
            m = _CANCELLED_ROW.match(line)
            draw.ellipse((PAD, cy - 28, PAD + 56, cy + 28), outline=LINE, width=3)
            label(draw, (PAD + 28, cy), "—", 26, SECONDARY, anchor="mm")
            label(
                draw,
                (PAD + 92, cy),
                f"vs {wrap(m.group(2), 32, 560)[0]} · отменён",
                32,
                SECONDARY,
                anchor="lm",
            )
        hairline(draw, y + row_h)
        y += row_h
    return encode(image)


# --- event, rules, packs ----------------------------------------------------------------------


def _check(draw, x, y, done):
    box = (x, y, x + 40, y + 40)
    if done:
        draw.rounded_rectangle(box, 10, fill=INK)
        draw.line((x + 10, y + 21, x + 17, y + 28, x + 30, y + 13), fill=BG, width=4, joint="curve")
    else:
        draw.rounded_rectangle(box, 10, outline=STRONG_LINE, width=3)


def render_event(text: str) -> bytes:
    lines = _lines(text)
    title = lines[0]
    left = _find(lines, r"^До конца: (.+)$")
    score = _find(lines, r"^НХЛ (\d+) .* (\d+) КХЛ")
    mine = _find(lines, r"^Ваш вклад \((.*?)\): (\d+)")
    tasks = []
    for line in lines:
        m = re.match(r"^(Выполнено ·|—) (.*) — (\d+)/(\d+) · (.*)$", line)
        if m:
            tasks.append((m.group(1) != "—", m.group(2), f"{m.group(3)}/{m.group(4)}", m.group(5)))
    nhl, khl = int(score.group(1)), int(score.group(2))
    probe = Image.new("RGB", (WIDTH, 10))
    top = header(probe, title, "Событие" + (f" · до конца {left.group(1)}" if left else ""))
    probe.close()
    image, draw = canvas(top + 330 + len(tasks) * 112 + PAD)
    y = header(image, title, "Событие" + (f" · до конца {left.group(1)}" if left else ""))
    eyebrow(draw, (PAD, y + 10), "НХЛ")
    eyebrow(draw, (WIDTH - PAD, y + 10), "КХЛ", anchor="r")
    number(draw, (PAD, y + 48), nhl, 84)
    number(draw, (WIDTH - PAD, y + 48), khl, 84, anchor="ra")
    bar_y, span = y + 170, WIDTH - 2 * PAD
    split = PAD + round(span * nhl / max(1, nhl + khl))
    draw.rounded_rectangle((PAD, bar_y, WIDTH - PAD, bar_y + 12), 6, fill=STRONG_LINE)
    if nhl:
        draw.rounded_rectangle((PAD, bar_y, max(PAD + 12, split), bar_y + 12), 6, fill=INK)
    if mine:
        label(
            draw,
            (PAD, bar_y + 40),
            f"Ваш вклад за {mine.group(1)} · {mine.group(2)} очк.",
            28,
            SECONDARY,
        )
    y = bar_y + 120
    if tasks:
        eyebrow(draw, (PAD, y), "Личные задания")
        y += 44
    for done, task, progress, reward in tasks:
        hairline(draw, y)
        _check(draw, PAD, y + 28, done)
        label(
            draw,
            (PAD + 64, y + 22),
            wrap(task, 30, 640, weight="medium")[0],
            30,
            INK if not done else SECONDARY,
            weight="medium",
        )
        label(draw, (PAD + 64, y + 64), reward, 24, SECONDARY)
        number(draw, (WIDTH - PAD, y + 48), progress, 30, SECONDARY if done else INK, anchor="rm")
        y += 112
    return encode(image)


def _arrow(draw, start, end, inset=0):
    (x0, y0), (x1, y1) = start, end
    length = max(1.0, ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5)
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    a = (x0 + ux * inset, y0 + uy * inset)
    b = (x1 - ux * inset, y1 - uy * inset)
    draw.line((*a, *b), fill=SECONDARY, width=3)
    px, py = -uy, ux
    draw.polygon(
        [
            b,
            (b[0] - ux * 20 + px * 10, b[1] - uy * 20 + py * 10),
            (b[0] - ux * 20 - px * 10, b[1] - uy * 20 - py * 10),
        ],
        fill=SECONDARY,
    )


def render_help(text: str) -> bytes:
    image, draw = canvas(1120)
    y = header(image, "Как играть", "Правила")
    eyebrow(draw, (PAD, y), "Тактики: кто кого бьёт")
    nodes = {
        "Давление": (WIDTH // 2, y + 120),
        "Баланс": (WIDTH - PAD - 170, y + 400),
        "Оборона": (PAD + 170, y + 400),
    }
    for a, b in (("Давление", "Баланс"), ("Баланс", "Оборона"), ("Оборона", "Давление")):
        _arrow(draw, nodes[a], nodes[b], inset=110)
    for name, (cx, cy) in nodes.items():
        w = font(34, weight="semibold").getlength(name) / 2 + 40
        draw.rounded_rectangle(
            (cx - w, cy - 42, cx + w, cy + 42), 42, fill=SURFACE, outline=LINE, width=2
        )
        label(draw, (cx, cy), name, 34, weight="semibold", anchor="mm")
    y += 520
    facts = (
        ("Звено", "6 карточек: 3 нападающих, 2 защитника, вратарь"),
        ("Матч", "4 отрезка по 15 секунд, тактика выбирается тайно"),
        ("Ничья", "овертайм 3 на 3, затем буллиты"),
    )
    for title, value in facts:
        hairline(draw, y)
        eyebrow(draw, (PAD, y + 34), title)
        label(draw, (PAD + 190, y + 28), value, 28)
        y += 100
    return encode(image)

def render_packs(text: str) -> bytes:
    """The shop: cards waiting to be chosen and the price list. No chance anywhere."""
    lines = _lines(text)
    count = _find(lines, r"Карт к выбору: (\d+)")
    coins = _find(lines, r"Баланс: (\d+)")
    offers = [
        m.groups()
        for m in (
            re.match(r"^(.+ на выбор.*): (\d+) монет$", ln)
            for ln in lines
        )
        if m
    ]

    waiting = int(count.group(1)) if count else 0

    image, draw = canvas(1000)

    eyebrow(draw, (PAD, 64), "Магазин")
    label(draw, (PAD, 104), "Карты на выбор", 60, weight="bold")

    number(draw, (PAD, 210), waiting, 110)

    label(
        draw,
        (PAD + font(110, weight="num").getlength(str(waiting)) + 24, 290),
        "ждут выбора" if waiting else "выбирать нечего",
        32,
        SECONDARY,
    )

    y = 380

    for name, price in offers[:4]:
        hairline(draw, y)
        label(draw, (PAD, y + 50), name, 30, weight="semibold", anchor="lm")
        money(image, (WIDTH - PAD, y + 50), "coins", price, 28, SECONDARY, None, "rm")
        y += 100

    hairline(draw, y)

    label(
        draw,
        (PAD, y + 40),
        "Вы сами выбираете игрока и видите карту до того, как взять",
        26,
        SECONDARY,
    )

    if coins:
        label(draw, (PAD, y + 90), "Баланс", 28, SECONDARY, anchor="lm")
        money(image, (PAD + 120, y + 90), "coins", coins.group(1), 28)

    return encode(image.crop((0, 0, WIDTH, y + 150)))
def render_pack_preview(text: str) -> bytes:
    lines = _lines(text)

    title = _find(lines, r"^Пак: (.+)$")
    picks = _find(lines, r"^Количество карточек на выбор: (\d+)$")
    price = _find(lines, r"^Цена: (\d+) монет$")
    balance = _find(lines, r"^Баланс: (\d+) монет$")

    image, draw = canvas(920)

    eyebrow(draw, (PAD, 64), "Предпросмотр пака")

    # Изображение упаковки
    draw.rounded_rectangle(
        (PAD + 170, 150, WIDTH - PAD - 170, 620),
        radius=36,
        fill=SURFACE,
        outline=STRONG_LINE,
        width=4,
    )

    draw.rounded_rectangle(
        (WIDTH // 2 - 115, 210, WIDTH // 2 + 115, 470),
        radius=30,
        fill=BG,
        outline=LINE,
        width=5,
    )

    draw.ellipse(
        (WIDTH // 2 - 65, 265, WIDTH // 2 + 65, 395),
        outline=INK,
        width=9,
    )

    label(
        draw,
        (WIDTH // 2, 435),
        "FACEOFF",
        34,
        weight="bold",
        anchor="mm",
    )

    pack_title = title.group(1) if title else "Пак на выбор"

    label(
        draw,
        (PAD, 680),
        pack_title,
        40,
        weight="bold",
    )

    if picks:
        label(
            draw,
            (PAD, 745),
            f"Карточек на выбор: {picks.group(1)}",
            28,
            SECONDARY,
        )

    if price:
        money(
            image,
            (WIDTH - PAD, 745),
            "coins",
            price.group(1),
            30,
            SECONDARY,
            None,
            "rm",
        )

    if balance:
        label(
            draw,
            (PAD, 820),
            f"Баланс: {balance.group(1)} монет",
            25,
            SECONDARY,
        )

    return encode(image)


def render_community(total: int, headline: str, until: str) -> bytes:
    """Community event card in the same kit as every other screen (no accent colour)."""
    from hockey_bot.game import community

    goal = community.goal()
    reached = community.reached(total)
    steps = community.steps()
    image, draw = canvas(620 + len(steps) * 96 + 40)
    faceoff(draw, WIDTH - 90, 150, 230)
    eyebrow(draw, (PAD, 64), f"Ивент чата · {community.title()} · по {until}")
    label(draw, (PAD, 104), headline, 60, weight="bold")
    number(draw, (PAD, 210), f"{min(total, goal):,}".replace(",", " "), 120)
    label(draw, (PAD, 350), f"из {goal:,} сообщений в чате".replace(",", " "), 30, SECONDARY)
    hairline(draw, 420)
    eyebrow(draw, (PAD, 456), "Шкала")
    x0, x1 = PAD, WIDTH - PAD
    draw.rounded_rectangle((x0, 506, x1, 516), 5, fill=LINE)
    frac = min(1.0, total / goal) if goal else 1.0
    if frac > 0:
        draw.rounded_rectangle((x0, 506, x0 + max(10, (x1 - x0) * frac), 516), 5, fill=INK)
    for need, _ in steps[:-1]:
        tx = x0 + (x1 - x0) * need / goal
        draw.rectangle((tx - 2, 500, tx + 2, 522), fill=BG)
    y = 560
    for i, (need, rewards) in enumerate(steps):
        hairline(draw, y)
        done = i in reached
        _check(draw, PAD, y + 26, done)
        color = INK if done else SECONDARY
        label(draw, (PAD + 64, y + 14), f"{need:,}".replace(",", " "), 32, color, weight="bold")
        label(draw, (PAD + 64, y + 56), community.reward_text(rewards), 24, color)
        y += 96
    return encode(image)


def render_predict(text: str) -> bytes:
    lines = _lines(text)
    until = _find(lines, r"до (\d\d\.\d\d)")
    head = _find(lines, r"Очки: (-?\d+) · уровень (\d+)/(\d+)")
    acc = _find(lines, r"^Верно (\d+) из (\d+) · ждут результата:? (\d+)")
    nxt = _find(lines, r"^Следующий уровень: (\d+) очков — (.+)$")
    end = until.group(1) if until else ""
    points, level, total = int(head.group(1)), int(head.group(2)), int(head.group(3))
    image, draw = canvas(760)
    faceoff(draw, WIDTH - 90, 150, 230)
    eyebrow(draw, (PAD, 64), f"Prediction Pass · до {end}")
    label(draw, (PAD, 104), "Прогнозы", 60, weight="bold")
    number(draw, (PAD, 210), points, 120)
    note = "очков"
    if acc:
        note += f" · верно {acc.group(1)} из {acc.group(2)} · ждут результата {acc.group(3)}"
    label(draw, (PAD, 350), note, 30, SECONDARY)
    hairline(draw, 420)
    eyebrow(draw, (PAD, 456), "Уровни")
    gap = 14
    w = (WIDTH - 2 * PAD - (total - 1) * gap) / total
    from hockey_bot.game.economy import PASS_LEVELS

    for i in range(total):
        x0 = PAD + i * (w + gap)
        draw.rounded_rectangle((x0, 506, x0 + w, 516), 5, fill=INK if i < level else LINE)
        need = PASS_LEVELS[i][0] if i < len(PASS_LEVELS) else ""
        label(draw, (x0, 538), f"{need}", 26, INK if i < level else SECONDARY, weight="medium")
    if nxt:
        hairline(draw, 610)
        label(draw, (PAD, 646), f"Дальше: {nxt.group(1)} очков — {nxt.group(2)}", 30)
    else:
        hairline(draw, 610)
        label(draw, (PAD, 646), "Все уровни сезона открыты", 30)
    return encode(image)


_QUEST_ROW = re.compile(r"^(Выполнено ·|—) (.*) — (\d+)/(\d+) · (.*)$")


def render_quests(text: str) -> bytes:
    lines = _lines(text)
    sections: list[tuple[str, str, list]] = []
    for line in lines[1:]:
        row = _QUEST_ROW.match(line)
        if row:
            if sections:
                sections[-1][2].append(row.groups())
        elif line and not line.startswith("Квесты дают"):
            name, _, timer = line.partition(" · обновятся через ")
            sections.append((name, timer, []))
    sections = [s for s in sections if s[2]]
    if not sections:
        return render_list(text)
    height = 200 + sum(80 + len(rows) * 108 for _, _, rows in sections) + 40
    image, draw = canvas(height)
    y = header(image, "Квесты", "Опыт FACEOFF Pass и монеты")
    for name, timer, rows in sections:
        eyebrow(draw, (PAD, y + 20), name)
        if timer:
            label(draw, (WIDTH - PAD, y + 14), timer, 24, SECONDARY, anchor="ra")
        y += 64
        for done, title, have, need, reward in rows:
            hairline(draw, y)
            _check(draw, PAD, y + 24, done != "—")
            label(
                draw,
                (PAD + 64, y + 16),
                wrap(title, 30, 620, weight="medium")[0],
                30,
                SECONDARY if done != "—" else INK,
                weight="medium",
            )
            label(draw, (PAD + 64, y + 58), reward, 24, SECONDARY)
            label(
                draw,
                (WIDTH - PAD, y + 20),
                f"{have}/{need}",
                28,
                INK if done == "—" else SECONDARY,
                weight="semibold",
                anchor="ra",
            )
            x0, x1 = WIDTH - PAD - 160, WIDTH - PAD
            draw.rounded_rectangle((x0, y + 68, x1, y + 74), 3, fill=LINE)
            share = min(1, int(have) / max(1, int(need)))
            draw.rounded_rectangle(
                (x0, y + 68, x0 + max(6, (x1 - x0) * share), y + 74), 3, fill=INK
            )
            y += 108
        y += 16
    return encode(image)


def _lock(draw, x, y, color=SECONDARY):
    draw.rounded_rectangle((x, y + 10, x + 22, y + 28), 4, fill=color)
    draw.arc((x + 3, y, x + 19, y + 18), 180, 360, fill=color, width=3)


CLAIM_GREEN = "#30d158"


def _claim_pill(draw, lines, y: int = 200) -> None:
    """«Награды ждут: N»: a green pill in the top-right corner of the screen."""
    waiting = _find(lines, r"^Награды ждут: (\d+)")
    if not waiting:
        return
    text = f"Забрать · {waiting.group(1)}"
    face = font(30, weight="semibold")
    w = face.getlength(text) + 56
    box = (WIDTH - PAD - w, y, WIDTH - PAD, y + 60)
    draw.rounded_rectangle(box, 30, fill=CLAIM_GREEN)
    draw.text((box[0] + w / 2, y + 30), text, font=face, fill=BG, anchor="mm")


def render_pass(text: str) -> bytes:
    lines = _lines(text)
    head = _find(lines, r"«(.+)»")
    info = _find(lines, r"^До (\d\d\.\d\d) · уровень (\d+)/(\d+) · (\d+)/(\d+) опыта")
    if head is None or info is None:
        return render_list(text, "FACEOFF Pass")
    member = any(
        line.startswith(("FACEOFF Pass+ активен", "FACEOFF Pass+ открыт")) for line in lines
    )
    rows = [m.groups() for m in (re.match(r"^(\d+) · (.+) \| (.+)$", line) for line in lines) if m]
    end, level, top, have, need = info.groups()
    number_match = _find(lines, r"Сезон (\d+)")
    season_no = number_match.group(1) if number_match else "1"
    image, draw = canvas(1600)
    eyebrow(draw, (PAD, 64), f"FACEOFF Pass · Сезон {season_no} · до {end}")
    label(draw, (PAD, 104), head.group(1), 60, weight="bold")
    number(draw, (PAD, 200), level, 120)
    label(
        draw,
        (PAD + font(120, weight="num").getlength(level) + 20, 290),
        f"/ {top}",
        34,
        SECONDARY,
    )
    label(draw, (WIDTH - PAD, 290), f"{have} / {need} опыта", 28, SECONDARY, anchor="ra")
    _claim_pill(draw, lines)
    bar_y = 350
    draw.rounded_rectangle((PAD, bar_y, WIDTH - PAD, bar_y + 10), 5, fill=LINE)
    share = int(have) / max(1, int(need))
    draw.rounded_rectangle(
        (PAD, bar_y, PAD + max(10, (WIDTH - 2 * PAD) * share), bar_y + 10), 5, fill=INK
    )
    y = 420
    col2 = WIDTH // 2 + 20
    eyebrow(draw, (PAD + 90, y), "Бесплатно")
    eyebrow(draw, (col2, y), "FACEOFF Pass+")
    if not member:
        _lock(draw, col2 + 250, y - 6)
    y += 44
    for lvl, free, plus in rows[:5]:
        hairline(draw, y)
        number(draw, (PAD, y + 50), lvl, 34, SECONDARY, "lm")
        label(draw, (PAD + 90, y + 50), free, 28, anchor="lm")
        label(draw, (col2, y + 50), plus, 28, INK if member else SECONDARY, anchor="lm")
        y += 100
    hairline(draw, y)
    # the exclusives of the paid track, so the player sees what he plays for
    from hockey_bot.game import economy

    eyebrow(draw, (PAD, y + 34), "Эксклюзивы FACEOFF Pass+ · только на этой дорожке", "#e8c46a")
    tw, gap = 250, 30
    x0 = (WIDTH - 3 * tw - 2 * gap) // 2
    for i, (lvl, tid) in enumerate(sorted(economy.pass_plus_cards(f"s{season_no}").items())):
        card = _card_image(tid, tw)
        if card is None:
            continue
        x = x0 + i * (tw + gap)
        if not member:
            veil = Image.new("RGBA", card.size, (11, 11, 12, 110))
            card.alpha_composite(veil)
        image.paste(card, (x, y + 80), card)
        label(
            draw,
            (x + tw // 2, y + 80 + card.height + 30),
            f"уровень {lvl}",
            26,
            INK,
            weight="semibold",
            anchor="mm",
        )
    y += 80 + round(tw * 1.4) + 70
    return encode(image.crop((0, 0, WIDTH, y + 10)))


def render_plus(text: str) -> bytes:
    lines = _lines(text)
    active = _find(lines, r"^Активна до (\d\d\.\d\d)")
    price = _find(lines, r"^(\d+) ₽ за (\d+) дней")
    value = _find(lines, r"больше ([\d ]+) монет в месяц")
    perks = [line[2:] for line in lines if line.startswith("• ")]
    rows = [wrap(p, 28, WIDTH - 2 * PAD - 52)[:2] for p in perks]
    image, draw = canvas(470 + sum(len(r) * 38 + 26 for r in rows) + 200)
    faceoff(draw, WIDTH - 90, 150, 230)
    eyebrow(draw, (PAD, 64), "Подписка")
    number(draw, (PAD, 104), "RRHL+", 110)
    sub = (
        f"активна до {active.group(1)}"
        if active
        else (f"{price.group(1)} ₽ за {price.group(2)} дней" if price else "")
    )
    label(draw, (PAD, 236), sub, 32, SECONDARY)
    y = 300
    if value:
        draw.rounded_rectangle(
            (PAD, y, WIDTH - PAD, y + 110), 24, fill="#1f1a0c", outline="#ffcf5a", width=2
        )
        eyebrow(draw, (PAD + 30, y + 30), "Выгода в месяц", "#ffcf5a")
        label(draw, (PAD + 30, y + 58), f"больше {value.group(1)} монет", 38, INK, weight="bold")
        y += 150
    for row in rows:
        draw.line(
            (PAD, y + 22, PAD + 9, y + 31, PAD + 26, y + 12), fill=INK, width=4, joint="curve"
        )
        for i, part in enumerate(row):
            label(draw, (PAD + 52, y + 22 + i * 38), part, 28, anchor="lm")
        y += len(row) * 38 + 26
    if not active:
        y += 20
        draw.rounded_rectangle((PAD, y, WIDTH - PAD, y + 76), 38, outline=STRONG_LINE, width=2)
        label(
            draw,
            (WIDTH // 2, y + 38),
            "Доступно позже",
            30,
            SECONDARY,
            weight="semibold",
            anchor="mm",
        )
        y += 76
    return encode(image.crop((0, 0, WIDTH, y + 50)))


# --- match ------------------------------------------------------------------------------------


def _team(value: str) -> tuple[str, str]:
    m = re.match(r"^(.*) \(([^()]*)\)$", value.strip())
    return (m.group(1), m.group(2)) if m else (value.strip(), "")


def _bars(draw, x, y, filled, total=5, anchor="l"):
    w, gap = 26, 6
    span = total * w + (total - 1) * gap
    x0 = x - span if anchor == "r" else x
    for i in range(total):
        fill = INK if i < filled else LINE
        draw.rounded_rectangle(
            (x0 + i * (w + gap), y - 5, x0 + i * (w + gap) + w, y + 5), 3, fill=fill
        )


def render_match(text: str) -> bytes:
    lines = _lines(text)
    title = lines[0]
    score = re.match(r"^(.*?)  (\d+) : (\d+)  (.*)$", lines[1] if len(lines) > 1 else "")
    if score is None:
        return render_list(text)
    left, home, away, right = score.groups()
    teams = [_team(left), _team(right)]
    names = [wrap(t[0], 34, 330, weight="semibold") for t in teams]
    stats = []
    shots = _find(lines, r"^Броски: (\d+) – (\d+) · Большинство: (\S+) – (\S+)")
    if shots:
        stats += [
            ("Броски", shots.group(1), shots.group(2)),
            ("Большинство", shots.group(3), shots.group(4)),
        ]
    power = _find(lines, r"^Сила звена: (\S+) – (\S+)")
    if power:
        stats.append(("Сила звена", power.group(1), power.group(2)))
    tired = _find(lines, r"^Усталость: вы (\S+) · соперник (\S+)")
    events, status, mode = [], [], None
    for line in lines[2:]:
        if line == "События":
            mode = "events"
        elif not line:
            mode = "status" if mode == "events" or mode is None else mode
        elif mode == "events":
            events.append(line)
        elif mode == "status" and not line.startswith(("Броски", "Усталость", "Сила звена")):
            status.append(line)
    segment = _find(status, r"Отрезок (\d)/(\d)")
    overtime = _find(status, r"^Овертайм")
    finished = bool(_find(status, r"^(Победа|Поражение)"))

    names_h = max(map(len, names)) * 44
    height = 120 + max(170, names_h + 50) + 90 + (len(stats) + bool(tired)) * 76
    height += (70 + len(events) * 52) if events else 0
    status_rows = [
        wrap(line, 30 if i else 34, WIDTH - 2 * PAD - 64) for i, line in enumerate(status)
    ]
    height += (sum(len(r) for r in status_rows) * 46 + 80) if status else 0
    image, draw = canvas(height + 40)
    eyebrow(draw, (PAD, 64), title)

    top = 120
    for i, (rows, (_, side)) in enumerate(zip(names, teams, strict=True)):
        x, anchor = (PAD, "la") if i == 0 else (WIDTH - PAD, "ra")
        for j, row in enumerate(rows):
            label(draw, (x, top + j * 44), row, 34, weight="semibold", anchor=anchor)
        if side:
            label(draw, (x, top + len(rows) * 44 + 6), side, 24, SECONDARY, anchor=anchor)
    number(draw, (WIDTH // 2, top + 64), f"{home}:{away}", 128, anchor="mm")
    y = top + max(170, names_h + 50)

    # Four regulation segments; current one in grey, finished ones in white.
    total = int(segment.group(2)) if segment else 4
    current = int(segment.group(1)) if segment else (total + 1 if (overtime or finished) else 0)
    gap = 12
    w = (WIDTH - 2 * PAD - (total - 1) * gap) / total
    for i in range(total):
        fill = INK if i + 1 < current or finished else (SECONDARY if i + 1 == current else LINE)
        x0 = PAD + i * (w + gap)
        draw.rounded_rectangle((x0, y, x0 + w, y + 8), 4, fill=fill)
    if overtime:
        label(draw, (WIDTH // 2, y + 40), "Овертайм 3 на 3", 24, SECONDARY, anchor="mm")
    y += 70

    for name, a, b in stats:
        number(draw, (PAD, y + 30), a, 30, anchor="lm")
        label(draw, (WIDTH // 2, y + 30), name, 26, SECONDARY, anchor="mm")
        number(draw, (WIDTH - PAD, y + 30), b, 30, anchor="rm")
        hairline(draw, y + 66)
        y += 76
    if tired:
        _bars(draw, PAD, y + 30, tired.group(1).count("▰"))
        label(draw, (WIDTH // 2, y + 30), "Усталость", 26, SECONDARY, anchor="mm")
        _bars(draw, WIDTH - PAD, y + 30, tired.group(2).count("▰"), anchor="r")
        hairline(draw, y + 66)
        y += 76

    if events:
        eyebrow(draw, (PAD, y + 28), "События")
        y += 70
        for line in events:
            clock = re.match(r"^(\d\d:\d\d) (.*)$", line)
            when, what = (clock.group(1), clock.group(2)) if clock else ("", line)
            label(draw, (PAD, y), when, 26, SECONDARY, weight="medium")
            goal = what.startswith("Гол")
            label(
                draw,
                (PAD + 110, y),
                wrap(what, 28, WIDTH - 2 * PAD - 110)[0],
                28,
                weight="medium" if goal else "regular",
            )
            y += 52

    if status:
        y += 20
        box_h = sum(len(r) for r in status_rows) * 46 + 48
        draw.rounded_rectangle((PAD - 24, y, WIDTH - PAD + 24, y + box_h), 24, fill=SURFACE)
        ty = y + 26
        for i, rows in enumerate(status_rows):
            for row in rows:
                label(
                    draw,
                    (PAD + 8, ty),
                    row,
                    34 if i == 0 else 28,
                    INK if i == 0 else SECONDARY,
                    weight="semibold" if i == 0 else "regular",
                )
                ty += 46
    return encode(image)


# --- cards ------------------------------------------------------------------------------------


# Соответствие ID карточек и названий JPG-файлов.
CARD_IMAGE_KEYS = {
    "1": "Алиса",
    "2": "Барсик",
    "3": "Виталя",
    "4": "Вкут",
    "5": "Воевод",
    "6": "Глаз",
    "7": "Гусь",
    "8": "Елен",
    "9": "ИванСух",
    "10": "Илья",
    "11": "Инвизикс",
    "12": "Каралик",
    "13": "Китаец",
    "14": "Коваль",
    "15": "Красоткин",
    "16": "Крош",
    "17": "Кузнецов",
    "18": "Лейн",
    "19": "Марат",
    "20": "Матеус",
    "21": "Немос",
    "22": "Оскар",
    "23": "Пантера",
    "24": "Ребо",
    "25": "Редакт",
    "26": "Рон",
    "27": "Руслан",
    "28": "Санти",
    "29": "Сисибой",
    "30": "Скакндал",
    "31": "Сохат",
    "32": "Стивен",
    "33": "ТарТар",
    "34": "Тимур",
    "35": "Точка",
    "36": "Фома",
    "37": "Фрикмен",
    "38": "Фундук",
    "39": "Хых",
    "40": "Чмочник",
    "41": "Ягр",
    "42": "Винзукс",
    "43": "Авгес",
}

CARD_EXACT_IMAGES = {
    "44": "Воевод0У.png",
    "45": "Елен0Б.png",
    "46": "Китаец0Р.png",
    "47": "Коваль0У.png",
    "48": "Матейс0Б.png",
    "49": "Милтон0.png",
    "50": "Немос0Р.png",
    "51": "Санж0К.png",
    "52": "Санти0Р.png",
    "53": "Сисибой0Б.png",
    "54": "Стивен0Р.png",
    "55": "Фундук0Л.png",
    "56": "Алиса0Н.png",
    "57": "Барсик0Н.png",
    "58": "Винзукс0Н.png",
    "59": "Вкут0Н.png",
    "60": "Елен0Н.png",
    "61": "Йили0Н.png",
    "62": "Китаец0НК.png",
    "63": "Коваль0НК.png",
    "64": "Красоткин0Н.png",
    "65": "Максим0НК.png",
    "66": "Мурад0Н.png",
    "67": "Немос0НК.png",
    "68": "Редакт0Н.png",
    "69": "Рон0Н.png",
    "70": "ТарТар0Н.png",
    "71": "Феденька0Н.png",
}

def card_asset_name(template_id: str, level: int) -> str:
    """Find a custom JPG or PNG for the card and its upgrade level."""

    exact_name = CARD_EXACT_IMAGES.get(str(template_id))

    if exact_name:
        path = project_root() / "data" / "season_cards" / exact_name

        if path.is_file():
            return exact_name

    image_key = CARD_IMAGE_KEYS.get(str(template_id))

    if image_key:
        levels = [level]

        if level > 0:
            levels.append(0)

        for current_level in levels:
            for extension in ("jpg", "png"):
                name = f"{image_key}{current_level}.{extension}"

                for folder in ("render_cards", "season_cards"):
                    path = project_root() / "data" / folder / name

                    if path.is_file():
                        return name

        for extension in ("jpg", "png"):
            name = f"{image_key}.{extension}"

            for folder in ("render_cards", "season_cards"):
                path = project_root() / "data" / folder / name

                if path.is_file():
                    return name

    return asset_name(template_id, level)


def card_picture(template_id: str, level: int) -> bytes | None:
    """The card's own picture file at a level, or None if it is not shipped."""
    name = card_asset_name(template_id, level)

    for folder in ("render_cards", "season_cards"):
        path = project_root() / "data" / folder / name
        if path.is_file():
            return path.read_bytes()

    return None


@lru_cache(maxsize=128)
def _tile_bytes(name: str, width: int, height: int) -> tuple[bytes, tuple[int, int]] | None:
    """A card picture decoded and fitted once (raw RGB): screens reuse it instead of decoding
    the JPEG again on every render (a lineup of 280x392 tiles: about 2 MB for six cards;
    128 tiles stay under 90 MB even at the largest tile size)."""
    path = project_root() / "data" / "render_cards" / name
    if not path.is_file():  # season collections ship their images in the repository
        path = project_root() / "data" / "season_cards" / name
    try:
        with Image.open(path) as source:
            source.draft("RGB", (width, height))  # JPEG: decode at a reduced scale
            tile = ImageOps.pad(source.convert("RGB"), (width, height), color=BG)
    except (OSError, ValueError):
        return None
    try:
        return tile.tobytes(), tile.size
    finally:
        tile.close()


def card_tile(card, width: int, height: int) -> Image.Image:
    cached = _tile_bytes(card_asset_name(card.template_id, card.level), width, height)
    try:
        if cached is None:
            raise OSError("no picture")
        tile = Image.frombytes("RGB", cached[1], cached[0])
        if getattr(card, "gear", ""):
            _wear(tile, card.gear)
        return tile
    except (OSError, ValueError):
        image = Image.new("RGB", (width, height), SURFACE)
        draw = ImageDraw.Draw(image)
        number(draw, (20, 22), card.ovr, 48)
        label(draw, (20, 90), card.position, 22, SECONDARY, weight="semibold")
        for i, line in enumerate(wrap(card.name, 24, width - 40)[:3]):
            label(draw, (20, 130 + i * 32), line, 24, weight="medium")
        label(draw, (20, height - 44), f"{card.league} · +{card.level}", 22, SECONDARY)
        return image


STAT_NAMES = {"SKT": "СКР", "SHT": "БРС", "PAS": "ПАС", "HND": "ДРБ", "DEF": "ЗАЩ", "PHY": "СИЛ"}


def _render_card(text: str, card) -> bytes:
    lines = _lines(text)
    image, draw = canvas(880)
    eyebrow(draw, (PAD, 64), getattr(card, "collection_name", "") or "Карточка")
    tile_w, tile_h = 400, 560
    with card_tile(card, tile_w, tile_h) as tile:
        image.paste(tile, (PAD, 120))
    x, width = PAD + tile_w + 56, WIDTH - PAD - (PAD + tile_w + 56)
    rows = wrap(card.name, 44, width, weight="bold")[:2]
    for i, row in enumerate(rows):
        label(draw, (x, 116 + i * 54), row, 44, weight="bold")
    y = 116 + len(rows) * 54 + 6
    club = getattr(card, "club_ru", "")
    label(draw, (x, y), f"{card.position} · {club}" if club else card.position, 26, SECONDARY)
    y += 70
    number(draw, (x, y), card.ovr, 72)
    label(
        draw,
        (x + font(72, weight="num").getlength(str(card.ovr)) + 18, y + 6),
        "OVR",
        24,
        SECONDARY,
        weight="semibold",
    )
    label(
        draw,
        (x + font(72, weight="num").getlength(str(card.ovr)) + 18, y + 38),
        f"уровень +{card.level} · очки {getattr(card, 'trophies', 0)}",
        24,
        SECONDARY,
    )
    y += 120
    for key, value in list(getattr(card, "stats", {}).items())[:6]:
        label(draw, (x, y), STAT_NAMES.get(key, key), 22, SECONDARY, weight="semibold", anchor="lm")
        bar_x0, bar_x1 = x + 76, x + width - 56
        draw.rounded_rectangle((bar_x0, y - 3, bar_x1, y + 3), 3, fill=LINE)
        draw.rounded_rectangle(
            (bar_x0, y - 3, bar_x0 + (bar_x1 - bar_x0) * min(99, value) / 99, y + 3), 3, fill=INK
        )
        label(draw, (x + width, y), str(value), 24, weight="medium", anchor="rm")
        y += 46
    xp = next(
        (
            re.match(r"^Опыт: (\d+) из (\d+) до \+(\d)", line)
            for line in lines
            if line.startswith("Опыт:")
        ),
        None,
    )
    if xp:
        have, need, nxt = int(xp.group(1)), int(xp.group(2)), xp.group(3)
        y += 14
        label(draw, (x, y), f"Опыт до +{nxt}", 22, SECONDARY, weight="semibold", anchor="lm")
        label(draw, (x + width, y), f"{min(have, need)} / {need}", 24, weight="medium", anchor="rm")
        y += 30
        draw.rounded_rectangle((x, y - 3, x + width, y + 3), 3, fill=LINE)
        draw.rounded_rectangle((x, y - 3, x + width * min(1, have / need), y + 3), 3, fill=INK)
    footer = next((line for line in lines if line.startswith("Продать")), None) or (
        "В составе" if "В составе" in lines else None
    )
    if footer:
        hairline(draw, 770)
        label(draw, (PAD, 800), footer, 28, SECONDARY)
    return encode(image)


def _render_lineup(text: str, cards: list, title: str = "Состав", subtitle: str = "Звено") -> bytes:
    probe = Image.new("RGB", (WIDTH, 10))
    y = header(probe, title, subtitle)
    probe.close()
    image, draw = canvas(y + 10 + 1450 + 150)
    y = header(image, title, subtitle)
    tile_w, tile_h = 280, 392
    rink_top = y + 10
    draw.rounded_rectangle((28, rink_top, WIDTH - 28, rink_top + 1450), 170, outline=LINE, width=3)
    row_y = [rink_top + 90, rink_top + 90 + tile_h + 80, rink_top + 90 + 2 * (tile_h + 80)]
    for line_y in (row_y[1] - 40, row_y[2] - 40):
        draw.line((30, line_y, WIDTH - 30, line_y), fill=LINE, width=3)
    positions = [
        (60, row_y[0]),
        (400, row_y[0]),
        (740, row_y[0]),
        (230, row_y[1]),
        (570, row_y[1]),
        (400, row_y[2]),
    ]
    for (slot, card), (x, ty) in zip(cards, positions, strict=True):
        eyebrow(draw, (x + tile_w // 2, ty - 34), slot, anchor="m")
        if card is not None:
            with card_tile(card, tile_w, tile_h) as tile:
                image.paste(tile, (x, ty))
        else:
            draw.rounded_rectangle(
                (x, ty, x + tile_w, ty + tile_h), 22, fill=SURFACE, outline=LINE, width=2
            )
            cx, cy = x + tile_w // 2, ty + tile_h // 2
            draw.line((cx - 18, cy - 20, cx + 18, cy - 20), fill=SECONDARY, width=3)
            draw.line((cx, cy - 38, cx, cy - 2), fill=SECONDARY, width=3)
            label(draw, (cx, cy + 34), "Свободно", 26, SECONDARY, anchor="mm")
    strength = re.search(r"Сила звена: ([\d.,]+)", plain(text))
    base = rink_top + 1450 + 60
    if strength:
        label(draw, (PAD, base + 20), "Сила звена", 30, SECONDARY, anchor="lm")
        number(draw, (WIDTH - PAD, base + 20), strength.group(1), 52, anchor="rm")
    else:
        label(draw, (PAD, base + 20), "Состав неполный", 30, SECONDARY, anchor="lm")
    return encode(image)


def _friends_word(n: int) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} друг"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return f"{n} друга"
    return f"{n} друзей"


def _render_referral(text: str, cards: list) -> bytes:
    lines = _lines(text)
    friends = _find(lines, r"^Друзей в игре: (\d+)")
    have = int(friends.group(1)) if friends else 0
    rows = [m.groups() for m in (re.match(r"^([✓·]) (\d+) — (.+)$", ln) for ln in lines) if m]
    top = max((int(n) for _, n, _ in rows), default=30)
    image, draw = canvas(1470)
    eyebrow(draw, (PAD, 64), "Реферальный пасс")
    label(draw, (PAD, 104), "Позови друзей", 60, weight="bold")
    number(draw, (PAD, 200), str(have), 120)
    label(
        draw,
        (PAD + font(120, weight="num").getlength(str(have)) + 20, 290),
        f"/ {top} друзей",
        34,
        SECONDARY,
    )
    bar_y = 350
    draw.rounded_rectangle((PAD, bar_y, WIDTH - PAD, bar_y + 10), 5, fill=LINE)
    draw.rounded_rectangle(
        (PAD, bar_y, PAD + max(10, (WIDTH - 2 * PAD) * min(1, have / top)), bar_y + 10),
        5,
        fill=INK,
    )
    tile_w, gap = 400, 60
    tile_h = round(tile_w * 1.4)
    x0 = (WIDTH - 2 * tile_w - gap) // 2
    for i, (card, need) in enumerate(zip(cards[:2], (10, top), strict=False)):
        x = x0 + i * (tile_w + gap)
        with card_tile(card, tile_w, tile_h) as tile:
            image.paste(tile, (x, 410))
        label(
            draw,
            (x + tile_w // 2, 410 + tile_h + 22),
            _friends_word(need),
            30,
            weight="bold",
            anchor="ma",
        )
        if i == 1:  # the final level also gives a month of FACEOFF+
            pill = "+ FACEOFF+ на 30 дней"
            w = font(28, weight="bold").getlength(pill) + 48
            cx, py = x + tile_w // 2, 410 + tile_h + 72
            draw.rounded_rectangle((cx - w / 2, py, cx + w / 2, py + 52), 26, fill=INK)
            label(draw, (cx, py + 26), pill, 28, BG, weight="bold", anchor="mm")
    y = 410 + tile_h + 160
    upcoming = [r for r in rows if r[0] == "·"][:3] or rows[-3:]
    for _mark, need, title in upcoming:
        hairline(draw, y)
        number(draw, (PAD, y + 45), need, 34, SECONDARY, "lm")
        label(draw, (PAD + 110, y + 45), clean(title)[:44], 28, anchor="lm")
        y += 90
    return encode(image)


def render_cards(text: str, cards: list, kind: str) -> bytes:
    if kind == "referral":
        return _render_referral(text, cards)
    if kind == "lineup":
        return _render_lineup(text, cards)
    if kind == "rival":  # the opponent's line before a match (bot/notifier.match_started)
        rival = re.search(r"Соперник: (.+)", plain(text))
        who = clean(rival.group(1))[:40] if rival else "Соперник"
        return _render_lineup(text, cards, "Состав соперника", who)
    if kind == "career":
        return _render_career(text, cards)
    if kind == "shop":
        return render_shop(text, cards)
    if kind == "credits":
        return render_credits(text, cards)
    if not cards:
        return render_list(text + "\nКарточек пока нет.")
    if kind == "card":
        return _render_card(text, cards[0])
    lines = _lines(text)
    first = lines[0] if lines else "Коллекция"
    if kind == "sp_craft":
        return _render_sp_craft(text, cards)
    extras = [
        ln for ln in lines if re.match(r"^(Чертёж|Снаряжение: |Повтор: |Чертежи и снаряжение)", ln)
    ]
    if kind == "pack":
        n = len(cards)
        word = "карточка" if n == 1 else ("карточки" if 2 <= n <= 4 else "карточек")
        title, subtitle = "Новые карты", f"{n} {word} в коллекции"
    elif kind == "trade":
        title, subtitle = "Обмен", "Карточки"
    elif kind == "collection":
        title = "Коллекция"
        subtitle = (
            first.replace("Коллекция · ", "") if first.startswith("Коллекция") else "Карточки"
        )
    else:
        title, subtitle = first, "Выбор игрока"
    columns = min(3, len(cards))
    gap = 24
    tile_w = 520 if columns == 1 else (WIDTH - 2 * 60 - (columns - 1) * gap) // columns
    tile_h = round(tile_w * 1.4)
    rows = (len(cards) + columns - 1) // columns
    probe = Image.new("RGB", (WIDTH, 10))
    top = header(probe, title, subtitle)
    probe.close()
    image, draw = canvas(top + rows * (tile_h + gap) + 40 + (130 * len(extras)))
    header(image, title, subtitle)
    for i, card in enumerate(cards):
        x = (WIDTH - tile_w) // 2 if columns == 1 else 60 + (i % columns) * (tile_w + gap)
        y = top + (i // columns) * (tile_h + gap)
        with card_tile(card, tile_w, tile_h) as tile:
            image.paste(tile, (x, y))
    y = top + rows * (tile_h + gap) + 10
    for extra in extras:  # Steampunk pack, slot 1
        hairline(draw, y)
        _sp_extra(image, draw, y + 20, extra)
        y += 130
    return encode(image)


def _sp_extra(image, draw, y, extra: str) -> None:
    from hockey_bot.game import economy

    names = {v[0]: k for k, v in economy.SP_GEAR.items()}
    m = re.search(r"(?:Снаряжение|Повтор): (.+?)(?: · (Сталь|Латунь|Золото))?(?: \(|$| →)", extra)
    code = names.get(m.group(1)) if m else None
    if code:
        badge = gear_badge(code, SP_TIERS.get(m.group(2) or "", 1), 96)
        if badge is not None:
            image.paste(badge, (PAD, y), badge)
    else:
        _cog(draw, PAD + 48, y + 48, 44, BRASS)
    eyebrow(draw, (PAD + 130, y + 18), "Стимпанк", BRASS)
    label(draw, (PAD + 130, y + 50), extra, 32, INK, weight="semibold")


def _render_sp_craft(text: str, cards: list) -> bytes:
    from hockey_bot.game import economy

    lines = _lines(text)
    done = {ln.split(":")[0] for ln in lines if ln.endswith("собрана")}
    have = _find(lines, r"^У вас: чертежи (\d+) · шестерёнки (\d+)")
    image, draw = canvas(1000)
    _cog(draw, WIDTH - 110, 150, 210, BRASS_DIM)
    eyebrow(draw, (PAD, 64), "Steampunk · крафт", BRASS)
    label(draw, (PAD, 104), "Крафт", 68, weight="bold")
    if have:
        w = money(image, (PAD, 205), "blueprints", have.group(1), 30, SECONDARY, None)
        money(image, (PAD + w + 40, 205), "gears", have.group(2), 30, SECONDARY, None)
    gap, tile_w = 24, (WIDTH - 2 * 60 - 2 * 24) // 3
    tile_h = round(tile_w * 1.4)
    top = 270
    for i, card in enumerate(cards[:3]):
        x = 60 + i * (tile_w + gap)
        with card_tile(card, tile_w, tile_h) as tile:
            image.paste(tile, (x, top))
        tid, bp, gears, name = economy.SP_CRAFT[i]
        ready = name in done
        cx = x + tile_w // 2
        money(image, (cx, top + tile_h + 40), "blueprints", bp, 26, anchor="mm")
        money(image, (cx, top + tile_h + 82), "gears", gears, 24, SECONDARY, None, "mm")
        if ready:
            label(
                draw, (cx, top + tile_h + 120), "Собрана", 26, BRASS, weight="semibold", anchor="mm"
            )
    return encode(image.crop((0, 0, WIDTH, top + tile_h + 160)))


# --- Halloween «Haunted Ice» ----------------------------------------------------------------------

HW_GREEN = "#7dff9b"
HW_DARK = "#06120b"
HW_ART = {
    "Призрачный вратарь": "ghost",
    "Ведьмина тройка": "witches",
    "Всадник без шлема": "horseman",
    "Король Тумана": "king",
}


def _hw_art(boss: str) -> Image.Image:
    name = HW_ART.get(boss, "ghost")
    try:
        with Image.open(project_root() / "data" / "halloween" / f"{name}.jpg") as src:
            return src.convert("RGB").resize((WIDTH, 760))
    except OSError:
        return Image.new("RGB", (WIDTH, 760), "#0b2a1b")


def _hw_top(image: Image.Image, boss: str, eyebrow_text: str, ovr: str | None) -> int:
    """Title band on top, the boss art below it fading into the page. Returns the art bottom."""
    top = 200
    art = _hw_art(boss)
    shade = Image.new("L", (WIDTH, 760), 0)
    sd = ImageDraw.Draw(shade)
    for y in range(760):  # soft edge into the title band and a fade into the page below
        upper = max(0.0, 1 - y / 120) * 255
        lower = max(0.0, (y - 540) / 220) * 255
        sd.line((0, y, WIDTH, y), fill=int(min(255, upper + lower)))
    image.paste(Image.new("RGB", (WIDTH, top + 40), HW_DARK), (0, 0))
    image.paste(art, (0, top))
    image.paste(Image.new("RGB", (WIDTH, 760), HW_DARK), (0, top), shade)
    art.close()
    draw = ImageDraw.Draw(image)
    eyebrow(draw, (PAD, 64), eyebrow_text, color=HW_GREEN)
    rows = wrap(clean(boss), 60, WIDTH - 2 * PAD - 200, weight="bold")
    for i, line in enumerate(rows[:2]):
        label(draw, (PAD, 98 + i * 70), line, 60, weight="bold")
    if ovr:
        box = (WIDTH - PAD - 160, 52, WIDTH - PAD, 192)
        draw.rounded_rectangle(box, 24, outline=HW_GREEN, width=3)
        number(draw, (WIDTH - PAD - 80, 72), ovr, 52, HW_GREEN, anchor="ma")
        eyebrow(draw, (WIDTH - PAD - 80, 160), "OVR", color=HW_GREEN, anchor="m")
    return top + 640


def _hw_bar(draw, y, done, total, color, title, right):
    eyebrow(draw, (PAD, y), title, color=SECONDARY)
    label(draw, (WIDTH - PAD, y - 8), right, 30, INK, weight="semibold", anchor="ra")
    draw.rounded_rectangle((PAD, y + 34, WIDTH - PAD, y + 62), 14, fill="#1b2a21")
    if total > 0 and done > 0:
        x1 = PAD + max(28, round((WIDTH - 2 * PAD) * min(1, done / total)))
        draw.rounded_rectangle((PAD, y + 34, x1, y + 62), 14, fill=color)


def _num(text: str) -> int:
    return int(re.sub(r"\D", "", text) or 0)


def render_halloween(text: str) -> bytes:
    lines = _lines(text)
    act = _find(lines, r"^Акт (\S+) «(.+)» · до (.+)$")
    boss = _find(lines, r"^Босс: (.+) · команда OVR (\d+)$")
    hp = _find(lines, r"^Здоровье босса: ([\d ]+) из ([\d ]+)")
    killed = any(line.startswith("Босс повержен") for line in lines)
    mine = _find(lines, r"^Ваш урон в акте: ([\d ]+)")
    candles = _find(lines, r"^Свечи: ([\d ]+)")
    nxt = _find(lines, r"^Следующая награда: ([\d ]+) свечей — (.+)$")
    fights = _find(lines, r"^Боёв с боссом сегодня: осталось (\d+) из (\d+)")
    chest = _find(lines, r"^Сундук: (.+)$")
    final = _find(lines, r"^Ночь Мёртвых: (.+)$")
    name = boss.group(1) if boss else "Призрачный вратарь"
    image, draw = canvas(1700)
    eyebrow_text = (
        f"Хэллоуин · Акт {act.group(1)} · {act.group(2)} · до {act.group(3)}"
        if act
        else "Хэллоуин · Haunted Ice"
    )
    y = _hw_top(image, name, eyebrow_text, boss.group(2) if boss else None)
    draw = ImageDraw.Draw(image)
    if hp:
        left, total = _num(hp.group(1)), _num(hp.group(2))
        right = "ПОВЕРЖЕН" if killed else f"{left:,} / {total:,}".replace(",", " ")
        _hw_bar(
            draw, y, 0 if killed else left, total, "#ff4a64", "Здоровье босса · весь сервер", right
        )
        y += 110
    if final:
        draw.rounded_rectangle((PAD - 12, y, WIDTH - PAD + 12, y + 80), 22, fill="#2a0b14")
        label(
            draw,
            (WIDTH // 2, y + 40),
            "Ночь Мёртвых: " + final.group(1),
            30,
            "#ff9bb0",
            weight="semibold",
            anchor="mm",
        )
        y += 110
    tiles = [
        ("Свечи", candles.group(1) if candles else "0"),
        ("Ваш урон", mine.group(1) if mine else "0"),
        ("Боёв сегодня", f"{fights.group(1)}/{fights.group(2)}" if fights else "—"),
    ]
    tw = (WIDTH - 2 * PAD - 2 * 24) // 3
    for i, (title, value) in enumerate(tiles):
        x = PAD + i * (tw + 24)
        draw.rounded_rectangle((x, y, x + tw, y + 170), 26, fill=SURFACE)
        eyebrow(draw, (x + 28, y + 40), title)
        shift = 0
        if i == 0:
            paste_icon(image, "candles", (x + 20, y + 74), 64)
            shift = 70
        number(
            draw, (x + 28 + shift, y + 76), value.replace(" ", ""), 56, HW_GREEN if i == 0 else INK
        )
    y += 210
    if nxt and candles:
        need, have = _num(nxt.group(1)), _num(candles.group(1))
        _hw_bar(draw, y, have, need, HW_GREEN, f"Трек · {need} свечей", nxt.group(2))
        y += 110
    if chest:
        ready = chest.group(1).startswith("готов")
        draw.rounded_rectangle(
            (PAD - 12, y, WIDTH - PAD + 12, y + 92), 24, fill="#11261a" if ready else SURFACE
        )
        label(
            draw,
            (WIDTH // 2, y + 46),
            "Сундук «Кошелёк или жизнь»: " + chest.group(1),
            30,
            HW_GREEN if ready else SECONDARY,
            weight="semibold",
            anchor="mm",
        )
        y += 120
    return encode(image.crop((0, 0, WIDTH, y + 20)), themed=False)


def render_hw_boss(text: str) -> bytes:
    lines = _lines(text)
    boss = _find(lines, r"^Босс: (.+) · команда OVR (\d+)$")
    name = boss.group(1) if boss else "Призрачный вратарь"
    image, draw = canvas(1000)
    y = _hw_top(image, name, "Хэллоуин · бой с боссом", boss.group(2) if boss else None)
    draw = ImageDraw.Draw(image)
    label(
        draw,
        (WIDTH // 2, y + 40),
        "Свечи ×2 · каждый гол — урон боссу",
        34,
        HW_GREEN,
        weight="semibold",
        anchor="mm",
    )
    return encode(image, themed=False)


# --- «Путь в Зал славы» -----------------------------------------------------------------------------

PLAT = "#cfe3f1"
PLAT_DIM = "#3a5568"


def _render_career(text: str, cards: list) -> bytes:
    lines = _lines(text)
    pts = _find(lines, r"^Карьерные очки: ([\d ]+)")
    rank = _find(lines, r"^Ранг: (.+?)(?: · место #(\d+))?$")
    steps = _find(lines, r"^Шаги: (\d+) из (\d+)")
    nxt = _find(lines, r"^Следующий шаг: ([\d ]+) — (.+)$")
    prev = _find(lines, r"^Прошлый шаг: ([\d ]+)")
    got = [ln for ln in lines if ln.startswith("Путь в Зал славы · ")]
    reached = [
        ln.startswith("Получено · ") for ln in lines if re.match(r"^(Получено · |— )[\d ]+:", ln)
    ]
    points = int(re.sub(r"\D", "", pts.group(1))) if pts else 0
    tile_w, gap = 288, 24
    tile_h = round(tile_w * 1.4)
    rows = (len(cards) + 2) // 3 if cards else 0
    image, draw = canvas(760 + rows * (tile_h + 60) + len(got) * 44 + 80)
    for y in range(0, 420, 3):  # platinum glow on top
        k = 1 - y / 420
        draw.line((0, y, WIDTH, y), fill=(int(11 + 30 * k), int(11 + 44 * k), int(12 + 56 * k)))
    eyebrow(draw, (PAD, 64), "Путь в Зал славы", color=PLAT)
    _claim_pill(draw, lines, 30)
    number(draw, (PAD, 100), f"{points:,}".replace(",", " "), 96, INK)
    label(draw, (PAD, 220), "карьерных очков", 30, SECONDARY)
    if rank:
        r = rank.group(1)
        w = int(font(30, weight="semibold").getlength(r)) + 56
        draw.rounded_rectangle((WIDTH - PAD - w, 110, WIDTH - PAD, 168), 29, outline=PLAT, width=3)
        label(draw, (WIDTH - PAD - w // 2, 139), r, 30, PLAT, weight="semibold", anchor="mm")
        if rank.group(2):
            label(draw, (WIDTH - PAD, 196), f"место #{rank.group(2)}", 26, SECONDARY, anchor="ra")
    y = 290
    if nxt:
        need = int(re.sub(r"\D", "", nxt.group(1)))
        low = int(re.sub(r"\D", "", prev.group(1))) if prev else 0
        eyebrow(draw, (PAD, y), f"Следующий шаг · {nxt.group(1)}", color=SECONDARY)
        label(draw, (WIDTH - PAD, y - 8), nxt.group(2), 28, INK, weight="semibold", anchor="ra")
        draw.rounded_rectangle((PAD, y + 34, WIDTH - PAD, y + 64), 15, fill=PLAT_DIM)
        frac = (points - low) / max(1, need - low)
        x1 = PAD + max(30, round((WIDTH - 2 * PAD) * min(1, max(0, frac))))
        draw.rounded_rectangle((PAD, y + 34, x1, y + 64), 15, fill=PLAT)
    else:
        label(draw, (PAD, y + 20), "Путь пройден — вы в Зале славы", 36, PLAT, weight="bold")
    if steps:
        label(
            draw,
            (PAD, y + 90),
            f"Шагов пройдено: {steps.group(1)} из {steps.group(2)}",
            26,
            SECONDARY,
        )
    y += 150
    for line in got:
        label(draw, (PAD, y), clean(line.replace("Путь в Зал славы · ", "")), 26, PLAT)
        y += 44
    if cards:
        eyebrow(draw, (PAD, y + 10), "Эксклюзивы Зала славы · не обмениваются")
        y += 50
        for i, card in enumerate(cards):
            x = PAD - 12 + (i % 3) * (tile_w + gap)
            ty = y + (i // 3) * (tile_h + 60)
            with card_tile(card, tile_w, tile_h) as tile:
                if i < len(reached) and not reached[i]:
                    tile = Image.blend(tile.convert("RGB"), Image.new("RGB", tile.size, BG), 0.55)
                image.paste(tile, (x, ty))
            step = [ln for ln in lines if re.match(r"^(Получено · |— )[\d ]+:", ln)]
            if i < len(step):
                need_txt = re.match(r"^(?:Получено · |— )([\d ]+):", step[i]).group(1)
                done = i < len(reached) and reached[i]
                label(
                    draw,
                    (x + tile_w // 2, ty + tile_h + 26),
                    ("получено · " if done else "") + need_txt,
                    24,
                    PLAT if done else SECONDARY,
                    weight="semibold",
                    anchor="mm",
                )
        y += rows * (tile_h + 60)
    return encode(image.crop((0, 0, WIDTH, y + 30)))


# --- Steampunk ------------------------------------------------------------------------------
BRASS = "#c9a85a"
BRASS_DIM = "#4a3f26"
TIER_FILES = {1: "steel", 2: "brass", 3: "gold"}
SP_TIERS = {"Сталь": 1, "Латунь": 2, "Золото": 3}


@lru_cache(maxsize=64)
def gear_badge(code: str, tier: int, size: int) -> Image.Image | None:
    """Round equipment badge (RGBA); tier 0 = not owned (dimmed steel)."""
    path = FONTS / "steampunk" / f"{code}-{TIER_FILES.get(tier, 'steel')}.png"
    try:
        with Image.open(path) as src:
            badge = src.convert("RGBA").resize((size, size), Image.LANCZOS)
    except OSError:
        return None
    if tier == 0:
        alpha = badge.getchannel("A").point(lambda v: v * 30 // 100)
        badge = ImageOps.grayscale(badge).convert("RGBA")
        badge.putalpha(alpha)
    return badge


def _wear(image: Image.Image, gear: str) -> None:
    """Worn equipment on a card picture: one badge on the right edge of the photo."""
    code, _, tier = gear.partition(":")
    size = round(image.width * 0.2)
    badge = gear_badge(code, int(tier or 1), size)
    if badge is not None:
        base = image.convert("RGBA")
        base.alpha_composite(
            badge, (image.width - size - round(image.width * 0.03), round(image.height * 0.44))
        )
        image.paste(base.convert("RGB"))


def _cog(draw, cx, cy, r, color, teeth=10, width=3):
    """Hairline cog: the event's quiet signature (like the faceoff circle)."""
    import math

    pts = []
    for i in range(teeth * 4):
        a = 2 * math.pi * i / (teeth * 4)
        rad = r if i % 4 in (1, 2) else r * 0.82
        pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
    draw.line(pts + [pts[0]], fill=color, width=width, joint="curve")
    draw.ellipse(
        (cx - r * 0.3, cy - r * 0.3, cx + r * 0.3, cy + r * 0.3), outline=color, width=width
    )


def render_steampunk(text: str) -> bytes:
    lines = _lines(text)
    until = _find(lines, r"до (\d\d\.\d\d)")
    image, draw = canvas(1000)
    _cog(draw, WIDTH - 110, 150, 210, BRASS_DIM)
    bundle = _find(lines, r"^Цена: (\d+) ₽")
    soon = _find(lines, r"^Ивент начнётся (\d\d\.\d\d)")
    title = "Ранний доступ" if bundle else "Стимпанк"
    eyebrow(draw, (PAD, 64), "Steampunk" + (f" · до {until.group(1)}" if until else ""), BRASS)
    label(draw, (PAD, 112), title, 68, weight="bold")
    top = 300
    hairline(draw, top)
    if bundle or soon:
        from hockey_bot.game import economy

        tiles = [
            ("Карты", str(economy.SP_BUNDLE_PICKS + 1), "2 на выбор и эксклюзив"),
            (
                "Шестерёнки",
                str(economy.SP_BUNDLE_GEARS),
                f"и {economy.SP_BUNDLE_BLUEPRINTS} чертежа",
            ),
        ]
        half = (WIDTH - 2 * PAD) // 2
        for i, (name, value, note) in enumerate(tiles):
            x = PAD + i * (half + 40)
            eyebrow(draw, (x, top + 40), name)
            number(draw, (x, top + 86), value, 96)
            label(draw, (x, top + 210), note, 26, SECONDARY)
        draw.line((PAD + half, top + 30, PAD + half, top + 250), fill=LINE, width=2)
        hairline(draw, top + 280)
        price = bundle.group(1) if bundle else str(economy.SP_BUNDLE_PRICE_RUB)
        number(draw, (PAD, top + 330), price, 76, BRASS)
        width = font(76, weight="num").getlength(price)
        label(draw, (PAD + width + 18, top + 344), "₽", 64, BRASS, weight="bold")
        note = (f"Ивент с {soon.group(1)} · " if soon else "") + "оформление «Стимпанк» в наборе"
        label(draw, (PAD, top + 440), note, 28, SECONDARY)
        return encode(image.crop((0, 0, WIDTH, top + 520)))
    wallet = _find(lines, r"^Шестерёнки: (\d+) · Чертежи: (\d+)")
    today = _find(lines, r"^Матчи с шестерёнками сегодня: (\d+)/(\d+)")
    gear = _find(lines, r"^Снаряжение: (\d+) из (\d+) · надето (\d+) из (\d+)")
    craft = _find(lines, r"^Крафт: (\d+) из (\d+)")
    half = (WIDTH - 2 * PAD) // 2
    tiles = [
        ("Шестерёнки", wallet.group(1) if wallet else "0", "магазин, улучшения, крафт"),
        ("Чертежи", wallet.group(2) if wallet else "0", "магазин и 6-й трофей дня"),
    ]
    for i, (name, value, note) in enumerate(tiles):
        x = PAD + i * (half + 40)
        eyebrow(draw, (x, top + 40), name, BRASS if i == 0 else SECONDARY)
        paste_icon(image, ("gears", "blueprints")[i], (x, top + 92), 96)
        number(draw, (x + 112, top + 86), value, 96)
        label(draw, (x, top + 210), note, 26, SECONDARY)
    draw.line((PAD + half, top + 30, PAD + half, top + 250), fill=LINE, width=2)
    y = top + 290
    hairline(draw, y)
    done, total = (int(today.group(1)), int(today.group(2))) if today else (0, 25)
    eyebrow(draw, (PAD, y + 40), "Матчи с шестерёнками сегодня")
    label(draw, (WIDTH - PAD, y + 32), f"{done}/{total}", 30, INK, weight="semibold", anchor="ra")
    draw.rounded_rectangle((PAD, y + 80, WIDTH - PAD, y + 104), 12, fill=SURFACE)
    if done:
        x1 = PAD + max(24, round((WIDTH - 2 * PAD) * min(1, done / total)))
        draw.rounded_rectangle((PAD, y + 80, x1, y + 104), 12, fill=BRASS)
    y += 150
    hairline(draw, y)
    rows = [
        (
            "Снаряжение",
            f"{gear.group(1)}/{gear.group(2)}" if gear else "0/6",
            f"надето {gear.group(3)} из {gear.group(4)}" if gear else "",
        ),
        ("Крафт", f"{craft.group(1)}/{craft.group(2)}" if craft else "0/3", "карты 77, 78 и 80"),
    ]
    for i, (name, value, note) in enumerate(rows):
        x = PAD + i * (half + 40)
        eyebrow(draw, (x, y + 40), name)
        number(draw, (x, y + 84), value, 64)
        label(draw, (x, y + 170), note, 26, SECONDARY)
    draw.line((PAD + half, y + 30, PAD + half, y + 210), fill=LINE, width=2)
    return encode(image.crop((0, 0, WIDTH, y + 240)))


def render_sp_gear(text: str) -> bytes:
    """Six pieces as badges: owned ones in their tier colour, missing ones dimmed."""
    from hockey_bot.game import economy

    lines = _lines(text)
    owned: dict[str, tuple[int, str]] = {}
    names = {v[0]: k for k, v in economy.SP_GEAR.items()}
    for line in lines:
        m = re.match(r"^(.+?) · (Сталь|Латунь|Золото): (.+?)(?: · надето: (.+))?$", line)
        if m and m.group(1) in names:
            owned[names[m.group(1)]] = (SP_TIERS[m.group(2)], m.group(4) or "")
    single = _find(lines, r"^Эффект: (.+)$")
    image, draw = canvas(1200)
    _cog(draw, WIDTH - 110, 150, 210, BRASS_DIM)
    eyebrow(draw, (PAD, 64), "Steampunk · снаряжение", BRASS)
    if single and len(owned) <= 1:
        head = lines[0]
        m = re.match(r"^(.+?) · (Сталь|Латунь|Золото)$", head)
        code = names.get(m.group(1)) if m else None
        tier = SP_TIERS.get(m.group(2), 1) if m else 1
        label(draw, (PAD, 112), m.group(1) if m else head, 60, weight="bold")
        label(draw, (PAD, 190), m.group(2) if m else "", 30, BRASS, weight="semibold")
        badge = gear_badge(code, tier, 360) if code else None
        y = 280
        if badge is not None:
            image.paste(badge, ((WIDTH - 360) // 2, y), badge)
        y += 400
        hairline(draw, y)
        for i, line in enumerate(wrap(single.group(1), 34, WIDTH - 2 * PAD)[:2]):
            label(draw, (PAD, y + 40 + i * 46), line, 34, INK, weight="semibold")
        worn = _find(lines, r"^Надето: (.+)$")
        label(
            draw, (PAD, y + 140), f"Надето: {worn.group(1)}" if worn else "Не надето", 28, SECONDARY
        )
        return encode(image.crop((0, 0, WIDTH, y + 210)))
    label(draw, (PAD, 112), "Снаряжение", 68, weight="bold")
    size, gap = 250, 40
    x0 = (WIDTH - 3 * size - 2 * gap) // 2
    y0 = 280
    for i, code in enumerate(economy.SP_GEAR):
        col, row = i % 3, i // 3
        x, y = x0 + col * (size + gap), y0 + row * (size + 150)
        tier, card = owned.get(code, (0, ""))
        badge = gear_badge(code, tier, size)
        if badge is not None:
            image.paste(badge, (x, y), badge)
        name = economy.SP_GEAR[code][0]
        label(
            draw,
            (x + size // 2, y + size + 30),
            name,
            24,
            INK if tier else SECONDARY,
            weight="semibold",
            anchor="mm",
        )
        sub = (economy.SP_TIER_NAMES[tier] + (f" · {card}" if card else "")) if tier else "нет"
        label(
            draw, (x + size // 2, y + size + 64), sub, 22, BRASS if card else SECONDARY, anchor="mm"
        )
    return encode(image.crop((0, 0, WIDTH, y0 + 2 * (size + 150) + 10)))


# --- «Оформление» -----------------------------------------------------------------------------
@lru_cache(maxsize=4)
def _theme_sample(code: str) -> Image.Image:
    """A small sample screen in a theme (for the themes screen)."""
    image, draw = canvas(760)
    eyebrow(draw, (PAD, 64), "Профиль · НХЛ")
    label(draw, (PAD, 112), "Ваш профиль", 68, weight="bold")
    for i, (title, value) in enumerate((("Очки карт", "640"), ("Матчи", "128"))):
        x = PAD + i * 480
        hairline(draw, 330)
        eyebrow(draw, (x, 370), title)
        number(draw, (x, 416), value, 76)
    hairline(draw, 560)
    if code in THEME_ASSETS:
        image = dress(image, code)
    w = 450
    return image.resize((w, round(image.height * w / image.width)), Image.LANCZOS)


def render_bashkortostan(text: str) -> bytes:
    """Event «Земля Салавата»: wins to Marat Khusnutdinov, his card, the Bashkortostan dressing."""
    from hockey_bot.game import economy

    lines = _lines(text)
    wins = _find(lines, r"^Победы: (\d+) из (\d+)")
    until = _find(lines, r"до (\d\d\.\d\d)")
    done, need = (int(wins.group(1)), int(wins.group(2))) if wins else (0, economy.BS_EVENT_WINS)
    claimed = any("уже в вашей коллекции" in ln for ln in lines)
    ready = any(ln.startswith("Цель выполнена") for ln in lines)
    over = any(ln.startswith("Ивент закончился") for ln in lines)
    gold, top = "#f2c230", 300
    image, draw = canvas(1040)  # the corner and the strip come from dress() below
    eyebrow(draw, (PAD, 64), "Ивент" + (f" · до {until.group(1)}" if until else ""), gold)
    label(draw, (PAD, 104), economy.BS_EVENT_TITLE, 68, weight="bold")
    label(draw, (PAD, 196), "Марат Хуснутдинов за победы в боте", 30, SECONDARY)
    card = _card_image(economy.BS_EVENT_CARD, 330)
    if card is not None:
        _paste_rot(image, card, WIDTH - PAD - 175, top + 250, -6)
    draw = ImageDraw.Draw(image)
    eyebrow(draw, (PAD, top + 40), "Победы")
    number(draw, (PAD, top + 84), done, 150, gold if done >= need else INK)
    width = font(150, weight="num").getlength(str(done))
    number(draw, (PAD + width + 16, top + 160), f"/ {need}", 64, SECONDARY)
    status = (
        "Карта в коллекции"
        if claimed
        else "Можно забрать"
        if ready
        else "Ивент закончился"
        if over
        else f"Осталось {need - done}"
    )
    label(draw, (PAD, top + 280), status, 40, "#30d158" if claimed or ready else INK, weight="bold")
    label(draw, (PAD, top + 336), "OVR 77 · C · Бостон", 28, SECONDARY)
    bar = top + 500
    _hw_bar(draw, bar, done, need, gold, "Прогресс", f"{done} из {need}")
    hairline(draw, bar + 110)
    label(
        draw,
        (PAD, bar + 140),
        f"Набор «{economy.BS_BUNDLE_TITLE}» · {economy.BS_BUNDLE_PRICE_RUB} ₽",
        30,
        INK,
        weight="semibold",
    )
    label(
        draw, (PAD, bar + 186), "Василевский и Жаровский с огнём, оформление, монеты", 26, SECONDARY
    )
    return encode(dress(image, "bashkortostan"), themed=False)


def render_themes(text: str) -> bytes:
    from hockey_bot.game import themes as th

    lines = _lines(text)
    current = _find(lines, r"^Сейчас: (.+)$")
    # two samples per row, as many rows as themes need
    sample_h, row_h = _theme_sample("halloween").height, _theme_sample("halloween").height + 150
    rows = (len(th.THEMES) + 1) // 2
    image, draw = canvas(230 + rows * row_h)
    eyebrow(draw, (PAD, 64), "Оформление")
    label(draw, (PAD, 104), "Вид всех экранов", 60, weight="bold")
    x0 = PAD
    for i, (code, (name, _, _)) in enumerate(th.THEMES.items()):
        sample = _theme_sample(code)
        x, y0 = x0 + i % 2 * (sample.width + 36), 230 + i // 2 * row_h
        image.paste(sample, (x, y0))
        draw.rounded_rectangle(
            (x - 2, y0 - 2, x + sample.width + 2, y0 + sample.height + 2), 18, outline=LINE, width=3
        )
        own = any(ln.startswith(name + ":") and "Есть" in ln for ln in lines)
        on = current is not None and current.group(1) == name
        label(draw, (x, y0 + sample.height + 30), name, 34, weight="bold")
        note = "включено" if on else ("есть" if own else "в наборе")
        color = "#30d158" if on else (INK if own else SECONDARY)
        label(draw, (x, y0 + sample.height + 78), note, 26, color, weight="semibold")
    bottom = 230 + (rows - 1) * row_h + sample_h + 130
    return encode(image.crop((0, 0, WIDTH, bottom)), themed=False)


SCREENS = {
    "match": render_match,
    "menu": render_menu,
    "welcome": render_welcome,
    "launch": render_launch,
    "challenge": render_challenge,
    "profile": render_profile,
    "top": render_top,
    "history": render_history,
    "event": render_event,
    "help": render_help,
    "packs": render_packs,
    "pack_preview": render_pack_preview,
    "predict": render_predict,
    "pass": render_pass,
    "plus": render_plus,
    "quests": render_quests,
    "halloween": render_halloween,
    "hw_boss": render_hw_boss,
    "steampunk": render_steampunk,
    "sp_gear": render_sp_gear,
    "themes": render_themes,
    "bashkortostan": render_bashkortostan,
}


async def render(text: str, kind: str, cards: list | None = None) -> bytes | None:
    """Bound CPU/memory work; a failed render must never block playing."""
    try:
        async with _slots:
            if cards is not None:
                return await asyncio.to_thread(render_cards, text, cards, kind)
            return await asyncio.to_thread(render_summary, text, kind)
    except Exception:
        log.exception("render failed", extra={"screen": kind})
        return None


# --- shop and offers (Brawl Stars style) -------------------------------------------------------
OFFER_STYLE = {
    "hw_bundle": ("#06140c", "#0f3a22", "#ff8a1f", "#7dff9b", "Хэллоуин", "halloween"),
    "sp_bundle": ("#06122a", "#103567", "#ffcf5a", "#c9a85a", "Стимпанк", "steampunk"),
    "bs_bundle": ("#071a33", "#0b3a26", "#f2c230", "#a9c8ea", "Земля Салавата", "bashkortostan"),
    "cap_hit": ("#0d1a12", "#24452f", "#ffcf5a", "#fff4c4", "Cap Hit", None),
    "plus": ("#141006", "#3a2c0a", "#ffcf5a", "#ffe9a8", "FACEOFF+", None),
    "pass_plus": ("#0a1230", "#1d2f6b", "#7fb2ff", "#cfe0ff", "FACEOFF Pass+", None),
    "pass_boost": ("#0c0718", "#26164a", "#f2c14e", "#d9c8ff", "Pass+ · Рывок", "valhalla"),
    "starter": ("#12052a", "#3b0f63", "#ff5cc8", "#e9c9ff", "Стартовый набор", None),
    "gs_pack": ("#04142b", "#0b3d6e", "#2fd8ff", "#bff4ff", "Global Series", None),
}


def _gradient(w: int, h: int, top: str, bottom: str) -> Image.Image:
    a, b = ImageColor.getrgb(top), ImageColor.getrgb(bottom)
    img = Image.new("RGB", (w, h), top)
    d = ImageDraw.Draw(img)
    for y in range(h):
        k = y / max(1, h - 1)
        d.line((0, y, w, y), fill=tuple(round(a[i] + (b[i] - a[i]) * k) for i in range(3)))
    return img


def _glow(img: Image.Image, cx: int, cy: int, r: int, color: str, alpha: int = 150) -> None:
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse(
        (cx - r, cy - r, cx + r, cy + r), fill=(*ImageColor.getrgb(color), alpha)
    )
    layer = layer.filter(ImageFilter.GaussianBlur(r // 3))
    base = img.convert("RGBA")
    base.alpha_composite(layer)
    img.paste(base.convert("RGB"))


def _card_image(template_id: str | None, w: int) -> Image.Image | None:
    if not template_id:
        return None
    path = project_root() / "data" / "season_cards" / asset_name(template_id, 0)
    try:
        with Image.open(path) as src:
            return src.convert("RGBA").resize((w, round(w * 1.4)), Image.LANCZOS)
    except OSError:
        return None


def _card_back(w: int, accent: str, mark: str = "?") -> Image.Image:
    h = round(w * 1.4)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, w - 1, h - 1), 22, fill="#101216", outline=accent, width=5)
    d.rounded_rectangle((14, 14, w - 15, h - 15), 16, outline="#2c2c2e", width=2)
    d.text(
        (w // 2, h // 2), mark, font=font(round(w * 0.5), weight="bold"), fill=accent, anchor="mm"
    )
    return img


def _paste_rot(img: Image.Image, part: Image.Image, cx: int, cy: int, angle: float) -> None:
    rot = part.rotate(angle, expand=True, resample=Image.BICUBIC)
    shadow = Image.new("RGBA", rot.size, (0, 0, 0, 0))
    shadow.putalpha(rot.getchannel("A").point(lambda v: v * 120 // 255))
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    base = img.convert("RGBA")
    base.alpha_composite(shadow, (cx - rot.width // 2 + 10, cy - rot.height // 2 + 22))
    base.alpha_composite(rot, (cx - rot.width // 2, cy - rot.height // 2))
    img.paste(base.convert("RGB"))


def _offer_items(code: str) -> list[tuple[str, str, str]]:
    """(big value, label, icon) for the offer tiles."""
    from hockey_bot.game import economy

    if code == "hw_bundle":
        return [
            ("2", "карты Haunted Ice на выбор", "cards"),
            ("78", "Маршан · эксклюзив с огнём", "fire"),
            ("1", "оформление «Хэллоуин»", "theme"),
            (str(economy.HW_BUNDLE_CANDLES), "свечей для трека", "candle"),
        ]
    if code == "sp_bundle":
        return [
            ("2", "стимпанк-карты на выбор", "cards"),
            ("81", "Мамин · эксклюзив с огнём", "fire"),
            ("1", "оформление «Стимпанк»", "theme"),
            (
                str(economy.SP_BUNDLE_GEARS),
                f"шестерёнок и {economy.SP_BUNDLE_BLUEPRINTS} чертежа",
                "gear",
            ),
        ]
    if code == "bs_bundle":
        return [
            ("78", "Василевский · эксклюзив", "fire"),
            ("77", "Жаровский · эксклюзив", "fire"),
            ("1", "оформление «Башкортостан»", "theme"),
            (str(economy.BS_BUNDLE_COINS), "монет", "coin"),
        ]
    if code == "cap_hit":
        return [("1", "любая карта Cap Hit на выбор", "cards")]
    if code == "starter":
        return [
            ("79", "Капризов TOTS · эксклюзив", "fire"),
            ("1", "карта TOTW на выбор", "cards"),
            ("1", economy.COIN_PACKS[economy.STARTER_PACK]["title"].lower(), "cards"),
            (str(economy.STARTER_COINS), "монет", "coin"),
        ]
    if code == "gs_pack":
        return [
            ("83", "Ахо · эксклюзив", "fire"),
            ("82", "Свечников · эксклюзив", "fire"),
            ("82", "Кочетков · эксклюзив", "fire"),
            ("1", "карта в паке, без повторов", "cards"),
        ]
    if code == "pass_boost":
        return [
            (f"+{economy.PASS_BOOST_LEVELS}", "уровней пасса сразу", "fire"),
            ("3", "эксклюзива сезона", "fire"),
            ("13", "карт на выбор: TOTW и до 75", "cards"),
            ("1", "оформление «Вальхалла»", "theme"),
        ]
    if code == "pass_plus":
        return [
            ("3", "эксклюзива сезона", "fire"),
            ("4", "карты TOTW на выбор", "cards"),
            ("9", "карт на выбор до 75", "cards"),
            ("1", "оформление «Вальхалла»", "theme"),
        ]
    return [
        (f"{economy.PLUS_MONTHLY_COINS}", "монет сразу", "coin"),
        (f"{economy.PLUS_DAILY_COINS}", "монет каждый день", "coin"),
        ("16", "карт в Pass+ за сезон", "cards"),
        (f"−{round(economy.PLUS_SHOP_DISCOUNT * 100)}%", "на карты в магазине", "fire"),
    ]


def _icon(draw, x: int, y: int, kind: str, color: str) -> None:
    """Small flat icons for offer tiles (64 px)."""
    if kind == "cards":
        draw.rounded_rectangle((x + 8, y + 4, x + 44, y + 54), 6, outline=color, width=4)
        draw.rounded_rectangle(
            (x + 22, y + 10, x + 58, y + 60), 6, fill="#101216", outline=color, width=4
        )
    elif kind == "fire":
        draw.polygon(
            [(x + 32, y), (x + 54, y + 34), (x + 46, y + 62), (x + 18, y + 62), (x + 10, y + 34)],
            fill="#ff3d00",
        )
        draw.polygon(
            [
                (x + 32, y + 20),
                (x + 44, y + 42),
                (x + 38, y + 62),
                (x + 26, y + 62),
                (x + 20, y + 42),
            ],
            fill="#ffd23f",
        )
    elif kind == "theme":
        draw.rounded_rectangle((x + 4, y + 8, x + 60, y + 56), 8, outline=color, width=4)
        draw.line((x + 4, y + 22, x + 60, y + 22), fill=color, width=4)
        draw.ellipse((x + 40, y + 30, x + 54, y + 44), fill=color)
    elif kind in ("candle", "gear", "coin", "credit", "blueprint"):
        code = {"candle": "candles", "gear": "gears", "coin": "coins"}.get(kind, kind + "s")
        paste_icon(draw._image, code, (x, y), 64)


def offer_art(code: str, size: tuple[int, int] = (1080, 1240)) -> Image.Image:
    """The sales picture of a paid offer: what is inside, laid out like a Brawl Stars offer."""
    from hockey_bot.game import economy

    w, h = size
    top, bottom, accent, soft, name, theme_code = OFFER_STYLE.get(code, OFFER_STYLE["plus"])
    img = _gradient(w, h, bottom, top)
    _glow(img, w // 2, round(h * 0.36), round(w * 0.42), accent, 90)
    draw = ImageDraw.Draw(img)
    early = code == "sp_bundle"
    eyebrow(draw, (PAD, 64), "Ранний доступ" if early else "Акция", accent)
    label(draw, (PAD, 100), name, 76, weight="bold")
    # the stage: cards to choose behind, the exclusive (or main) card in front
    cy = round(h * 0.37)
    exclusive = {
        "hw_bundle": economy.HW_BUNDLE_EXCLUSIVE,
        "sp_bundle": economy.SP_BUNDLE_EXCLUSIVE,
        "bs_bundle": economy.BS_BUNDLE_EXCLUSIVES[0],
        "plus": economy.current_pass_cards()[-1],
        "pass_plus": economy.current_pass_cards()[-1],
        "pass_boost": economy.current_pass_cards()[-1],
        "starter": economy.STARTER_EXCLUSIVE,
        "gs_pack": economy.GS_CARDS[0],
    }.get(code)
    if code == "bs_bundle":  # two exclusives side by side, nothing hidden
        for template_id, dx, angle in zip(
            economy.BS_BUNDLE_EXCLUSIVES, (-170, 170), (7, -7), strict=True
        ):
            two = _card_image(template_id, 320)
            if two is not None:
                _paste_rot(img, two, w // 2 + dx, cy + 10, angle)
    elif code in (
        "hw_bundle",
        "sp_bundle",
        "cap_hit",
        "plus",
        "pass_plus",
        "pass_boost",
        "starter",
        "gs_pack",
    ):
        back = _card_back(220, soft)
        left_c, right_c = back, back
        if code == "gs_pack":  # the other two cards of the pack instead of hidden ones
            left_c = _card_image(economy.GS_CARDS[1], 220) or back
            right_c = _card_image(economy.GS_CARDS[2], 220) or back
        if code in (
            "plus",
            "pass_plus",
            "pass_boost",
        ):  # the two other exclusives of Pass+ instead of hidden cards
            first, second, _ = economy.current_pass_cards()
            left_c = _card_image(first, 220) or back
            right_c = _card_image(second, 220) or back
        _paste_rot(img, left_c, w // 2 - 250, cy + 30, 12)
        _paste_rot(img, right_c, w // 2 + 250, cy + 30, -12)
    card = _card_image(exclusive, 330)
    if code == "bs_bundle":  # both cards are already on the stage
        pass
    elif card is not None:
        _paste_rot(img, card, w // 2, cy, 0)
    elif code == "plus":
        draw = ImageDraw.Draw(img)
        number(draw, (w // 2, cy - 60), "+", 300, accent, anchor="mm")
    else:
        _paste_rot(img, _card_back(300, accent, "CH"), w // 2, cy, 0)
    draw = ImageDraw.Draw(img)
    # ribbon «только здесь» on the exclusive
    if exclusive:
        draw.rounded_rectangle((w // 2 + 60, cy - 270, w // 2 + 320, cy - 214), 28, fill=accent)
        label(
            draw,
            (w // 2 + 190, cy - 242),
            "В PASS+" if code == "plus" else "ТОЛЬКО ЗДЕСЬ",
            26,
            "#140600",
            weight="bold",
            anchor="mm",
        )
    # what is inside: tiles
    items = _offer_items(code)
    y = round(h * 0.66)
    cols = 2
    tw = (w - 2 * PAD - 24) // cols
    th = 118
    for i, (big, text_, icon_kind) in enumerate(items):
        x = PAD + (i % cols) * (tw + 24)
        yy = y + (i // cols) * (th + 18)
        draw.rounded_rectangle((x, yy, x + tw, yy + th), 22, fill="#0b0b0c", outline=soft, width=2)
        _icon(draw, x + 22, yy + 27, icon_kind, soft)
        if re.fullmatch(r"[\d −%+]+", big):
            number(draw, (x + 104, yy + 18), big.replace("−", "-"), 44, INK)
        else:
            label(draw, (x + 104, yy + 18), big, 40, INK, weight="bold")
        for j, part in enumerate(wrap(text_, 22, tw - 120)[:2]):
            label(draw, (x + 104, yy + 70 + j * 26), part, 22, SECONDARY)
    rows = (len(items) + cols - 1) // cols
    y = y + rows * (th + 18) + 10
    price = {
        "hw_bundle": economy.HW_BUNDLE_PRICE_RUB,
        "sp_bundle": economy.SP_BUNDLE_PRICE_RUB,
        "bs_bundle": economy.BS_BUNDLE_PRICE_RUB,
        "pass_plus": economy.PASS_PLUS_PRICE_RUB,
        "pass_boost": economy.PASS_BOOST_PRICE_RUB,
        "starter": economy.STARTER_PRICE_RUB,
        "gs_pack": economy.GS_PACK_PRICE_RUB,
        "cap_hit": economy.CAP_HIT_PACK_PRICE_RUB,
    }.get(code, economy.PLUS_PRICE_RUB)
    draw.rounded_rectangle((w - PAD - 330, y, w - PAD, y + 96), 48, fill=accent)
    pw = font(54, weight="num").getlength(str(price))
    number(draw, (w - PAD - 165 - (pw + 50) / 2, y + 22), price, 54, "#140600")
    label(
        draw,
        (w - PAD - 165 + (pw - 50) / 2 + 12, y + 48),
        "₽",
        50,
        "#140600",
        weight="bold",
        anchor="lm",
    )
    until = {
        "hw_bundle": economy.HW_BUNDLE_SALE[1],
        "sp_bundle": economy.SP_BUNDLE_SALE[1],
        "bs_bundle": economy.BS_BUNDLE_SALE[1],
        "cap_hit": economy.CAP_HIT_PACK_SALE[1],
    }.get(code)
    if until:
        end = datetime.fromisoformat(until)
        from datetime import timedelta as _td

        label(
            draw,
            (PAD, y + 30),
            f"до {(end + _td(hours=3) - _td(seconds=1)):%d.%m}",
            34,
            soft,
            weight="semibold",
        )
    elif code == "pass_plus":
        label(draw, (PAD, y + 30), "на весь сезон, без автопродления", 28, soft, weight="semibold")
    elif code == "starter":
        label(draw, (PAD, y + 30), "только первая покупка", 28, soft, weight="semibold")
    elif code == "gs_pack":
        label(draw, (PAD, y + 30), "1 из 3 карт, без повторов", 28, soft, weight="semibold")
    else:
        label(draw, (PAD, y + 30), "30 дней, без автопродления", 28, soft, weight="semibold")
    return img.crop((0, 0, w, min(h, y + 140)))


def offer_banner(code: str, w: int, h: int = 300) -> Image.Image:
    """Wide banner of an offer for the shop: card on the left, what's inside, the price."""
    from hockey_bot.game import economy

    top, bottom, accent, soft, name, _ = OFFER_STYLE.get(code, OFFER_STYLE["plus"])
    img = _gradient(w, h, bottom, top)
    _glow(img, 150, h // 2, 180, accent, 90)
    exclusive = {
        "hw_bundle": economy.HW_BUNDLE_EXCLUSIVE,
        "sp_bundle": economy.SP_BUNDLE_EXCLUSIVE,
        "plus": economy.current_pass_cards()[-1],
        "pass_plus": economy.current_pass_cards()[-1],
        "pass_boost": economy.current_pass_cards()[-1],
        "starter": economy.STARTER_EXCLUSIVE,
        "gs_pack": economy.GS_CARDS[0],
    }.get(code)
    card = _card_image(exclusive, 170)
    if code == "bs_bundle":  # both exclusives, fanned
        for template_id, dx, angle in zip(
            economy.BS_BUNDLE_EXCLUSIVES, (-42, 42), (9, -5), strict=True
        ):
            two = _card_image(template_id, 140)
            if two is not None:
                _paste_rot(img, two, 150 + dx, h // 2 + 6, angle)
    elif card is not None:
        _paste_rot(img, card, 150, h // 2 + 6, 6)
    elif code == "plus":
        number(ImageDraw.Draw(img), (150, h // 2), "+", 200, accent, anchor="mm")
    else:
        _paste_rot(img, _card_back(150, accent, "CH"), 150, h // 2, 6)
    draw = ImageDraw.Draw(img)
    early = code == "sp_bundle"
    eyebrow(draw, (300, 34), "Ранний доступ" if early else "Акция", accent)
    label(draw, (300, 62), name, 46, weight="bold")
    for i, (big, text_, _) in enumerate(_offer_items(code)[:4]):
        label(draw, (300, 132 + i * 34), f"{big} · {text_}", 24, soft)
    price = {
        "hw_bundle": economy.HW_BUNDLE_PRICE_RUB,
        "sp_bundle": economy.SP_BUNDLE_PRICE_RUB,
        "bs_bundle": economy.BS_BUNDLE_PRICE_RUB,
        "pass_plus": economy.PASS_PLUS_PRICE_RUB,
        "pass_boost": economy.PASS_BOOST_PRICE_RUB,
        "starter": economy.STARTER_PRICE_RUB,
        "gs_pack": economy.GS_PACK_PRICE_RUB,
        "cap_hit": economy.CAP_HIT_PACK_PRICE_RUB,
    }.get(code, economy.PLUS_PRICE_RUB)
    draw.rounded_rectangle((w - 230, h - 92, w - 26, h - 26), 33, fill=accent)
    label(draw, (w - 128, h - 59), f"{price} ₽", 34, "#140600", weight="bold", anchor="mm")
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), 26, fill=255)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out


def render_offer(text: str) -> bytes:
    code = _find(_lines(text), r"^Акция: (\w+)")
    return encode(offer_art(code.group(1) if code else "plus"))


def render_shop(text: str, cards: list) -> bytes:
    """Brawl Stars style shop: gift and bonus, offers as banners, daily cards with prices."""
    lines = _lines(text)
    reset = _find(lines, r"обновится через (.+)$")
    coins = _find(lines, r"^Баланс: (\d+)")
    gift = any("Подарок дня: готов" in ln for ln in lines)
    plus_line = _find(lines, r"^FACEOFF\+: (.+)$")
    daily = [
        m.groups() for m in (re.match(r"^\d+\.\s.+ · (\d+) монет\S*(.*)$", ln) for ln in lines) if m
    ]
    waiting = _find(lines, r"^Карт к выбору: (\d+)")
    from hockey_bot.game import shop as shop_mod

    codes = [o.code for o in shop_mod.offers(datetime.now(UTC))]
    tile_w = 228 if len(cards) > 3 else 300
    tile_h = round(tile_w * 1.4)
    banner_h = 300
    height = 300 + len(codes) * (banner_h + 24) + 90 + tile_h + 140 + (90 if waiting else 0)
    image, draw = canvas(height)
    eyebrow(draw, (PAD, 64), "Магазин" + (f" · обновится через {reset.group(1)}" if reset else ""))
    label(draw, (PAD, 104), "Магазин", 64, weight="bold")
    if coins:
        money(image, (WIDTH - PAD, 140), "coins", coins.group(1), 34, anchor="rm")
    # gift + plus tiles
    y = 210
    half = (WIDTH - 2 * PAD - 24) // 2
    for i, (title, state, on) in enumerate(
        [
            ("Подарок дня", "готов" if gift else "завтра", gift),
            (
                "FACEOFF+",
                (plus_line.group(1) if plus_line else "подписка"),
                bool(plus_line and "готов" in plus_line.group(1)),
            ),
        ]
    ):
        x = PAD + i * (half + 24)
        draw.rounded_rectangle(
            (x, y, x + half, y + 70), 20, fill="#16181d", outline="#30d158" if on else LINE, width=3
        )
        label(draw, (x + 24, y + 35), title, 28, INK, weight="semibold", anchor="lm")
        label(draw, (x + half - 24, y + 35), state, 24, "#30d158" if on else SECONDARY, anchor="rm")
    y += 100
    for code in codes:
        banner = offer_banner(code, WIDTH - 2 * PAD, banner_h)
        image.paste(banner, (PAD, y), banner)
        y += banner_h + 24
    draw = ImageDraw.Draw(image)
    eyebrow(draw, (PAD, y + 20), "Карты дня · одинаковые для всех")
    y += 70
    gap = 20
    total = len(cards) * tile_w + (len(cards) - 1) * gap
    x0 = (WIDTH - total) // 2
    for i, card in enumerate(cards):
        x = x0 + i * (tile_w + gap)
        with card_tile(card, tile_w, tile_h) as tile:
            image.paste(tile, (x, y))
        price, rest = daily[i] if i < len(daily) else ("", "")
        sold = "куплено" in rest
        if sold:
            veil = Image.new("RGBA", (tile_w, tile_h), (11, 11, 12, 170))
            base = image.convert("RGBA")
            base.alpha_composite(veil, (x, y))
            image.paste(base.convert("RGB"))
            draw = ImageDraw.Draw(image)
            label(
                draw,
                (x + tile_w // 2, y + tile_h // 2),
                "КУПЛЕНО",
                30,
                INK,
                weight="bold",
                anchor="mm",
            )
        draw = ImageDraw.Draw(image)
        pill = "#ffcf5a" if "FACEOFF+" in rest else INK
        draw.rounded_rectangle(
            (x + 10, y + tile_h + 14, x + tile_w - 10, y + tile_h + 64), 25, fill=pill
        )
        if price:
            money(image, (x + tile_w // 2, y + tile_h + 39), "coins", price, 24, BG, anchor="mm")
    y += tile_h + 100
    if waiting:
        hairline(draw, y)
        label(
            draw,
            (PAD, y + 44),
            f"Карт к выбору: {waiting.group(1)}",
            30,
            "#30d158",
            weight="semibold",
            anchor="lm",
        )
        y += 90
    return encode(image.crop((0, 0, WIDTH, y + 20)))


SCREENS["offer"] = render_offer


# --- credits (Brawl Stars style road) ----------------------------------------------------------
TOTS_VIOLET = "#b44dff"
TOTS_PINK = "#ff4fd8"


def render_credits(text: str, cards: list) -> bytes:
    """Balance, the chosen card with a progress bar, then every card of the road with its price."""
    lines = _lines(text)
    have = _find(lines, r"^Кредиты: (\d+)")
    goal = _find(lines, r"^Цель: (.+) (\d+) · (\d+)/(\d+)$")
    road = [m.groups() for m in (re.match(r"^Карта: (.+) (\d+) · (.+)$", ln) for ln in lines) if m]
    small_w, gap = (WIDTH - 2 * PAD - 2 * 24) // 3, 24
    small_h = round(small_w * 1.4)
    big_w = 380
    big_h = round(big_w * 1.4)
    rest = cards[1:] if goal else cards
    rows = (len(rest) + 2) // 3
    top = 230
    height = top + (big_h + 70 if goal else 120) + 70 + rows * (small_h + 100) + 40
    image, draw = canvas(height)
    eyebrow(draw, (PAD, 64), "TOTS Rebirth · команда сезона", TOTS_VIOLET)
    label(draw, (PAD, 104), "Кредиты", 64, weight="bold")
    if have:
        money(image, (WIDTH - PAD, 150), "credits", have.group(1), 40, weight="bold", anchor="rm")
    y = top
    if goal and cards:
        with card_tile(cards[0], big_w, big_h) as tile:
            image.paste(tile, (PAD, y))
        x = PAD + big_w + 48
        eyebrow(draw, (x, y + 30), "Цель", TOTS_PINK)
        label(draw, (x, y + 66), goal.group(1), 40, weight="bold")
        label(draw, (x, y + 122), f"OVR {goal.group(2)}", 28, SECONDARY)
        done, need = int(goal.group(3)), int(goal.group(4))
        bar_w, by = WIDTH - PAD - x, y + 200
        draw.rounded_rectangle((x, by, x + bar_w, by + 34), 17, fill="#1e1530")
        fill = max(34, round(bar_w * min(1, done / need)))
        draw.rounded_rectangle((x, by, x + fill, by + 34), 17, fill=TOTS_VIOLET)
        money(image, (x, by + 80), "credits", f"{done} / {need}", 34, word=False)
        ready = done >= need
        label(
            draw,
            (x, by + 112),
            "Можно забрать" if ready else f"Осталось {need - done}",
            28,
            "#30d158" if ready else SECONDARY,
            weight="semibold",
        )
        y += big_h + 70
    else:
        label(draw, (PAD, y + 10), "Выберите карту, на которую копить", 34, INK, weight="semibold")
        y += 120
    road_head = _find(lines, r"^Дорога: (\d+) из (\d+) карт · страница (\d+)/(\d+)")
    eyebrow(
        draw,
        (PAD, y),
        f"Дорога кредитов · {road_head.group(1)} из {road_head.group(2)} · "
        f"стр. {road_head.group(3)}/{road_head.group(4)}"
        if road_head
        else "Дорога кредитов",
    )
    y += 50
    info = {f"{n} {o}": state for n, o, state in road}
    for i, card in enumerate(rest):
        x = PAD + (i % 3) * (small_w + gap)
        ty = y + (i // 3) * (small_h + 100)
        with card_tile(card, small_w, small_h) as tile:
            image.paste(tile, (x, ty))
        from hockey_bot.game.credits import name as card_name

        state = info.get(f"{card_name(card.last_name)} {card.base_ovr}", "")
        own = state == "есть"
        if own:
            label(
                draw,
                (x + small_w // 2, ty + small_h + 40),
                "Есть",
                26,
                "#30d158",
                weight="semibold",
                anchor="mm",
            )
        else:
            money(
                image,
                (x + small_w // 2, ty + small_h + 40),
                "credits",
                state.split()[0],
                26,
                anchor="mm",
            )
    return encode(image.crop((0, 0, WIDTH, height)))


# --- «Сборки» (squad building challenges) --------------------------------------------------------
_SBC_HEAD = re.compile(r"^(.+?) · (один раз|каждый день|каждую неделю)$")


def render_sbc(text: str) -> bytes:
    lines = [ln.strip() for ln in _lines(text)]
    rows = []
    for i, line in enumerate(lines):
        head = _SBC_HEAD.match(line)
        if head and i + 2 < len(lines):
            cond, _, reward = lines[i + 1].partition(" → ")
            title = re.sub(r"^[^\wЁё]+", "", head.group(1))
            rows.append((title, head.group(2), cond, reward, lines[i + 2]))
    if not rows:
        return render_list(text)
    image, draw = canvas(230 + len(rows) * 132 + 40)
    y = header(image, "Сборки", "Сдайте ненужные карты — получите сильную")
    for title, repeat, cond, reward, state in rows:
        done, ready = state.startswith("сделано"), state.startswith("можно")
        hairline(draw, y)
        _check(draw, PAD, y + 28, done)
        label(
            draw,
            (PAD + 64, y + 16),
            f"{title} · {repeat}",
            30,
            SECONDARY if done else INK,
            weight="medium",
        )
        label(draw, (PAD + 64, y + 58), wrap(cond, 24, 640)[0], 24, SECONDARY)
        label(
            draw,
            (PAD + 64, y + 90),
            wrap("→ " + reward, 24, 640)[0],
            24,
            SECONDARY if done else INK,
        )
        if ready:
            face = font(26, weight="semibold")
            w = face.getlength("Собрать") + 44
            box = (WIDTH - PAD - w, y + 30, WIDTH - PAD, y + 82)
            draw.rounded_rectangle(box, 26, fill=CLAIM_GREEN)
            draw.text((box[0] + w / 2, y + 56), "Собрать", font=face, fill=BG, anchor="mm")
        elif done:
            label(
                draw,
                (WIDTH - PAD, y + 40),
                state.replace("сделано · ", ""),
                22,
                SECONDARY,
                anchor="ra",
            )
        y += 132
    return encode(image)


SCREENS["sbc"] = render_sbc


# The creators section and the admin screens draw their covers in their own modules and
# register them here.
from hockey_bot.bot import rendering_admin, rendering_creators  # noqa: E402,F401
