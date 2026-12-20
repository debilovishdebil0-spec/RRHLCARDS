"""Telegram screens: native buttons, disposable in-memory image uploads.

A new picture is the slow part: Telegram takes 0.4 s to 17 s to take an upload, a known
picture (its file_id) about 0.2 s. So a screen goes out in two steps: at once the loading screen
(«Загружаю экран», a known picture per theme) with the new caption and buttons (the caption
already holds the whole text), then the screen's picture from a per-message queue (`_picture`).
The queue uploads only the latest screen wanted for that message, so a slow upload never lands
over a newer screen, and the player can press on meanwhile.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from collections import OrderedDict
from dataclasses import dataclass

from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.types import BufferedInputFile, CallbackQuery, InputMediaPhoto, Message

from hockey_bot.bot.rendering import placeholder, render, rich_caption, theme

log = logging.getLogger(__name__)


_FILE_IDS: OrderedDict[str, str] = OrderedDict()
_FILE_IDS_MAX = 4000

PHOTO_VISUALS = frozenset({
    "menu",
    "shop",
    "collection",
    "lineup",
    "candidates",
    "card",
    "pack_preview",
    "packs",
    "offer",
    "rival",
})

def screen_key(text: str, visual: str, cards) -> str:
    """Same caption + screen + cards -> same picture, so Telegram's file_id can be reused."""
    parts = [visual, text, theme() or ""]
    for item in cards or ():
        card = item[1] if isinstance(item, tuple) else item
        slot = item[0] if isinstance(item, tuple) else ""
        fields = (getattr(card, f, "-") for f in ("template_id", "level", "xp"))
        parts.append(slot + ":" + ":".join(map(str, fields)))
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def _remember(key: str | None, sent) -> None:
    photo = getattr(sent, "photo", None)
    if key and photo:
        _FILE_IDS[key] = photo[-1].file_id
        _FILE_IDS.move_to_end(key)
        while len(_FILE_IDS) > _FILE_IDS_MAX:
            _FILE_IDS.popitem(last=False)


@dataclass(frozen=True, slots=True)
class _Want:
    key: str
    text: str
    visual: str
    cards: object
    cap: str
    mode: str | None
    markup: object


_PENDING: dict[tuple[int, int], _Want] = {}  # message -> the latest screen its picture shows
_WORKERS: dict[tuple[int, int], asyncio.Task] = {}
# theme -> file_id of its plain frame: a new screen message goes out with it at once. Kept in
# AppSetting «screen:frames» (file_ids never expire), so the frame is uploaded once per theme.
_FRAMES: dict[str, str] = {}
FRAMES_KEY = "screen:frames:v2"  # v2: the loading screen instead of a plain frame
_store = None  # session factory, set by configure()


async def configure(session_factory) -> None:
    """Load the known frames at start; new ones are saved when learned."""
    global _store
    from hockey_bot.db.models import AppSetting

    _store = session_factory
    try:
        async with session_factory() as session:
            row = await session.get(AppSetting, FRAMES_KEY)
        _FRAMES.update((row.value or {}) if row is not None else {})
    except Exception:
        log.warning("screen frames not loaded", exc_info=True)


async def _save_frames() -> None:
    if _store is None:
        return
    from sqlalchemy.dialects.postgresql import insert

    from hockey_bot.db.models import AppSetting

    try:
        async with _store() as session, session.begin():
            stmt = insert(AppSetting).values(key=FRAMES_KEY, value=dict(_FRAMES))
            await session.execute(
                stmt.on_conflict_do_update(
                    index_elements=[AppSetting.key], set_={"value": stmt.excluded.value}
                )
            )
    except Exception:
        log.warning("screen frames not saved", exc_info=True)


async def send_fast(bot, chat_id: int, text: str, markup, visual: str, cards=None, *, silent=False):
    """A new screen message in two steps: the theme's frame with the caption and the buttons at
    once, the picture from the queue. Returns the message, or None when Telegram refused it."""
    started = time.perf_counter()
    code = theme() or ""
    frame = _FRAMES.get(code)
    media = frame or BufferedInputFile(await asyncio.to_thread(placeholder), filename="frame.jpg")
    cap, mode = rich_caption(text)
    try:
        sent = await bot.send_photo(
            chat_id,
            media,
            caption=cap,
            parse_mode=mode,
            reply_markup=markup,
            disable_notification=silent,
        )
    except TelegramBadRequest:
        if frame:
            _FRAMES.pop(code, None)
        return None
    if not isinstance(sent, Message):
        return None
    if frame is None and sent.photo:
        _FRAMES[code] = sent.photo[-1].file_id
        asyncio.create_task(_save_frames())
    _queue(
        bot,
        chat_id,
        sent.message_id,
        _Want(screen_key(text, visual, cards), text, visual, cards, cap, mode, markup),
    )
    log.info(
        "screen shown",
        extra={
            "screen": visual,
            "cached": frame is not None,
            "render_ms": 0,
            "send_ms": round((time.perf_counter() - started) * 1000),
        },
    )
    return sent


async def _picture(bot, chat_id: int, message_id: int) -> None:
    """Put the latest wanted picture on a message, one upload at a time."""
    mk = (chat_id, message_id)
    try:
        while (want := _PENDING.get(mk)) is not None:
            started = time.perf_counter()
            media = _FILE_IDS.get(want.key)
            if media is None:
                data = await render(want.text, want.visual, want.cards)
                if not data:
                    break
                media = BufferedInputFile(data, filename="nhl-revival.jpg")
            if _PENDING.get(mk) is not want:  # a newer screen came while drawing
                continue
            try:
                sent = await bot.edit_message_media(
                    chat_id=chat_id,
                    message_id=message_id,
                    media=InputMediaPhoto(media=media, caption=want.cap, parse_mode=want.mode),
                    reply_markup=want.markup,
                )
                _remember(want.key, sent)
            except TelegramRetryAfter as exc:  # flood control: wait, then the latest screen
                await asyncio.sleep(exc.retry_after)
                continue
            except TelegramBadRequest as exc:
                if "not modified" not in str(exc):
                    log.warning("screen picture rejected", extra={"screen": want.visual})
                    if "not found" in str(exc) or "can't be edited" in str(exc):
                        break
            except Exception:
                log.warning("screen picture failed", exc_info=True)
                break
            finally:
                if isinstance(media, BufferedInputFile):
                    media.data = b""
            log.info(
                "screen picture",
                extra={
                    "screen": want.visual,
                    "cached": isinstance(media, str),
                    "duration_ms": round((time.perf_counter() - started) * 1000),
                },
            )
            if _PENDING.get(mk) is want:
                break
    finally:
        _PENDING.pop(mk, None)
        _WORKERS.pop(mk, None)


def _queue(bot, chat_id: int, message_id: int, want: _Want) -> None:
    mk = (chat_id, message_id)
    _PENDING[mk] = want
    if mk not in _WORKERS:
        _WORKERS[mk] = asyncio.create_task(
            _picture(bot, chat_id, message_id), name="screen-picture"
        )


async def loading(bot, chat_id: int, message_id: int, want: _Want) -> bool:
    """Step one of a screen on an open message: the loading screen (a picture Telegram already
    has) with the new text and buttons, then the screen's own picture from the queue. False when
    the message cannot be edited (the caller sends the screen another way)."""
    code = theme() or ""
    frame = _FRAMES.get(code)
    media = frame or BufferedInputFile(await asyncio.to_thread(placeholder), filename="frame.jpg")
    try:
        sent = await bot.edit_message_media(
            chat_id=chat_id,
            message_id=message_id,
            media=InputMediaPhoto(media=media, caption=want.cap, parse_mode=want.mode),
            reply_markup=want.markup,
        )
    except TelegramBadRequest as exc:
        if "not modified" not in str(exc):
            if frame and "file" in str(exc).lower():
                _FRAMES.pop(code, None)
            return False
        sent = None
    if frame is None and isinstance(sent, Message) and sent.photo:
        _FRAMES[code] = sent.photo[-1].file_id
        asyncio.create_task(_save_frames())
    _queue(bot, chat_id, message_id, want)
    return True


async def _caption_first(message: Message, want: _Want) -> bool:
    started = time.perf_counter()
    if not await loading(message.bot, message.chat.id, message.message_id, want):
        return False
    log.info(
        "screen shown",
        extra={
            "screen": want.visual,
            "cached": False,
            "render_ms": 0,
            "send_ms": round((time.perf_counter() - started) * 1000),
        },
    )
    return True


async def _drop(message: Message) -> None:
    try:
        await message.delete()
    except Exception:
        pass  # an old/removed message does not prevent navigation


async def show(target, text, markup=None, *, visual="screen", cards=None):
    """Show a screen; Telegram flood control is logged and told to the player, not raised."""
    try:
        return await _show(target, text, markup, visual=visual, cards=cards)
    except TelegramRetryAfter as exc:
        log.warning("telegram flood control", extra={"retry_after": exc.retry_after})
        if isinstance(target, CallbackQuery):
            try:
                await target.answer(f"Telegram просит подождать {exc.retry_after} с", show_alert=False)
            except Exception:
                pass
        return None


async def _show(target, text, markup=None, *, visual="screen", cards=None):
    message = target.message if isinstance(target, CallbackQuery) else target
    if not isinstance(message, Message):
        return
    if visual not in PHOTO_VISUALS:
        visual = None
        cards = None
    started = time.perf_counter()
    edit = isinstance(target, CallbackQuery)
    # Historical match boards stay intact, including boards sent before this update.
    previous = message.text or message.caption or ""
    if previous.startswith(("Матч #", "🏒 Матч #")):
        edit = False
    key = screen_key(text, visual, cards) if visual else None
    media = _FILE_IDS.get(key) if key else None
    if key and edit and message.photo and message.bot is not None:
        mk = (message.chat.id, message.message_id)
        # a new picture, or one is still uploading for this message: text and buttons first
        if media is None or mk in _WORKERS:
            cap, mode = rich_caption(text)
            if await _caption_first(message, _Want(key, text, visual, cards, cap, mode, markup)):
                return message
    if key and media is None and message.bot is not None and not (edit and message.photo):
        # a new message (or the open one is text): a frame with the text at once
        sent = await send_fast(message.bot, message.chat.id, text, markup, visual, cards)
        if sent is not None:
            if edit:  # the old text screen goes away, like the slow path did
                asyncio.create_task(_drop(message))
            return sent
    if media is None and visual:
        data = await render(text, visual, cards)
        media = BufferedInputFile(data, filename="nhl-revival.jpg") if data else None
    rendered = time.perf_counter()
    cap, mode = rich_caption(text)
    try:
        if media:
            if edit:
                try:
                    sent = await message.edit_media(
                        InputMediaPhoto(media=media, caption=cap, parse_mode=mode),
                        reply_markup=markup,
                    )
                    _remember(key, sent)
                    return sent if isinstance(sent, Message) else message
                except TelegramBadRequest as exc:
                    if "not modified" in str(exc):
                        return message
            try:
                sent = await message.answer_photo(
                    media, caption=cap, parse_mode=mode, reply_markup=markup
                )
                _remember(key, sent)
                return sent
            except TelegramBadRequest:
                _FILE_IDS.pop(key or "", None)
                log.warning("photo rejected; using text screen")
        if edit:
            try:
                if message.photo:
                    # Telegram cannot turn a photo back into a text message. Remove old
                    # controls, send the next text screen, then delete the obsolete photo.
                    await message.edit_reply_markup(reply_markup=None)
                else:
                    await message.edit_text(text, reply_markup=markup)
                    return message
            except TelegramBadRequest as exc:
                if "not modified" in str(exc):
                    return message
        sent = await message.answer(text, reply_markup=markup)
        if edit and message.photo:
            try:
                await message.delete()
            except TelegramBadRequest:
                pass  # an old/removed message does not prevent navigation
        return sent
    finally:
        # Only Telegram file ids are cached (strings); image bytes are released right away.
        if isinstance(media, BufferedInputFile):
            media.data = b""
        done = time.perf_counter()
        log.info(
            "screen shown",
            extra={
                "screen": visual,
                "cached": isinstance(media, str),
                "render_ms": round((rendered - started) * 1000),
                "send_ms": round((done - rendered) * 1000),
            },
        )


async def edit_screen(
    bot,
    chat_id: int,
    message_id: int,
    text,
    markup=None,
    *,
    visual,
    cards=None,
):
    """Update a text-only screen. Old photo screens are removed and replaced."""
    cap, mode = rich_caption(text)

    try:
        await bot.edit_message_text(
            text=cap,
            chat_id=chat_id,
            message_id=message_id,
            parse_mode=mode,
            reply_markup=markup,
        )
        return True

    except TelegramBadRequest as exc:
        if "not modified" in str(exc):
            return True

        try:
            await bot.delete_message(chat_id, message_id)
        except Exception:
            pass

        return False

async def send_screen(bot, chat_id: int, text, markup=None, *, visual, cards=None):
    """Send a new rendered screen to a chat (notices, admin cards). Falls back to plain text when
    the render or the photo fails. Returns the sent message, or None if the chat is closed."""
    from aiogram.exceptions import TelegramForbiddenError

    if visual not in PHOTO_VISUALS:
        visual = None
        cards = None

    data = await render(text, visual, cards) if visual else None
    cap, mode = rich_caption(text)
    try:
        if data:
            try:
                return await bot.send_photo(
                    chat_id,
                    BufferedInputFile(data, filename="nhl-revival.jpg"),
                    caption=cap,
                    parse_mode=mode,
                    reply_markup=markup,
                )
            except TelegramBadRequest:
                log.warning("photo rejected; using text screen")
        return await bot.send_message(chat_id, text, reply_markup=markup)
    except TelegramForbiddenError:
        return None  # the player blocked the bot
    finally:
        data = b""
