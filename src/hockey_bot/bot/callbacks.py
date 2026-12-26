"""Callback data. Every button carries only ids; ownership is re-checked on the server."""

from __future__ import annotations

from aiogram.filters.callback_data import CallbackData


class MenuCb(CallbackData, prefix="m"):
    action: str


class SideCb(CallbackData, prefix="side"):
    side: str
    token: str = ""


class SlotCb(CallbackData, prefix="slot"):
    slot: str
    page: int = 0


class PickCb(CallbackData, prefix="pick"):
    slot: str
    card_id: int

class RemoveSlotCb(CallbackData, prefix="rm"):
    slot: str
    card_id: int

class CardsCb(CallbackData, prefix="cards"):
    page: int = 0


class TradeCb(CallbackData, prefix="tr"):
    action: str  # new | link | open | accept | give | page | remove | coins_input | coins | ready | unready | chat | unchat | close
    trade_id: int = 0
    card_id: int = 0
    page: int = 0


class CardCb(CallbackData, prefix="card"):
    card_id: int
    action: str  # view | upg | hyper | sell | sellok | craft | craftok
    level: int = 0


class PackCb(CallbackData, prefix="pack"):
    action: str  # preview | buy | caphit
    pack_id: int = 0
    key: str = ""
    kind: str = "standard"  # standard | single


class TacticCb(CallbackData, prefix="t"):
    match_id: int
    stage: int
    tactic: str  # p | b | d, or x: switch the HYPER ability on


class ChallengeCb(CallbackData, prefix="ch"):
    token: str


class AdminCb(CallbackData, prefix="adm"):
    action: str
    ref: int = 0


class PredCb(CallbackData, prefix="pr"):
    action: str  # pick | page | vs
    match_id: int = 0
    pick: str = ""
    page: int = 0


class PreseasonCb(CallbackData, prefix="ps"):
    action: str  # open | pick | back
    match_id: int = 0
    side: str = ""


class ShopCb(CallbackData, prefix="sh"):
    action: str  # pass | plus | plus_buy


class ChooseCb(CallbackData, prefix="cp"):
    """A card choice: list (filter + page), view one card, take it."""

    action: str  # list | view | take
    pid: int  # the pack row (not `pack`: CallbackData has a pack() method)
    slot: str = ""
    page: int = 0
    idx: int = -1
    h: str = ""  # first chars of the template id hash: the list did not change under the button


class SbcCb(CallbackData, prefix="sbc"):
    action: str  # list | tlist (transfers) | view | done
    code: str = ""
    h: str = ""


class CrCb(CallbackData, prefix="cr"):
    """Creators section: hub, creator pages, panel, tournaments and giveaways.

    `ref` is the id of the object (creator, tournament, giveaway, application); `val` carries the
    wizard state (size|rule, prize|count). Every action re-checks the owner and state on the server.
    """

    action: str
    ref: int = 0
    val: str = ""


class CPackCb(CallbackData, prefix="cpk"):
    """Packs for coins with chances: buy one (`key` is a one-time token: a double press never
    charges twice)."""

    action: str  # buy
    kind: str = ""
    key: str = ""


class EliteCb(CallbackData, prefix="elite"):
    """«Элита FACEOFF»: check (the avatar), daily, buy (`code` of ELITE_SHOP), goal (`n`)."""

    action: str
    code: str = ""
    n: int = 0


class HuntCb(CallbackData, prefix="hunt"):
    """«Охота за элитой»: claim a reached step (`step` = its number of tokens)."""

    action: str  # claim
    step: int = 0
