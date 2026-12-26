"""SQLAlchemy ORM models. Schema changes go through Alembic migrations in /migrations."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSONB, list[Any]: JSONB}


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("coins >= 0", name="coins_non_negative"),
        CheckConstraint("craft_coins >= 0", name="craft_coins_non_negative"),
        CheckConstraint("side IN ('NHL', 'KHL')", name="side_valid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tg_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    username: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    display_name: Mapped[str] = mapped_column(String(64), nullable=False)
    side: Mapped[str | None] = mapped_column(String(3))
    coins: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    craft_coins: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
        nullable=False,
    )
    rating: Mapped[int] = mapped_column(Integer, default=1000, server_default="1000")
    matches_played: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    wins: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    losses: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    ot_losses: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    goals_for: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    goals_against: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    active_match_id: Mapped[int | None] = mapped_column(BigInteger)
    is_banned: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # «Путь в Зал славы»: every card point ever won; never decreases
    career_points: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    is_bot: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    premium_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    referrer_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    referral_matches: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    referral_qualified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    referral_level: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    referral_notified: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    # trades: the trade whose chat gets this user's next text messages; «Новый обмен» pressed at
    chat_trade_id: Mapped[int | None] = mapped_column(BigInteger)
    trade_prompt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # support: the next text message within a few minutes becomes a ticket
    support_prompt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Promocode: ожидаем ввод кода после нажатия кнопки.
    promo_prompt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # anti-autoclicker: a human check is required when check_required_at > check_passed_at
    check_required_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    check_reason: Mapped[str | None] = mapped_column(String(64))
    check_passed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # interface theme the player chose among the ones he owns (None = the usual look)
    theme: Mapped[str | None] = mapped_column(String(32))
    # credits (earned by playing) and the road card they are saved for
    credits: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    # packs for coins: packs opened in a row without an elite card (the pity counter)
    pack_pity: Mapped[int] = mapped_column(
        SmallInteger, default=0, server_default="0", nullable=False
    )
    credit_target: Mapped[str | None] = mapped_column(String(64))
    check_fails: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    match_block_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # creators: the creator this player supports (changed at most once per SUPPORT_LOCK_DAYS)
    # and the creator whose link brought the account in
    support_creator_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "creators.id", ondelete="SET NULL", use_alter=True, name="fk_users_support_creator"
        )
    )
    support_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    came_via_creator_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "creators.id", ondelete="SET NULL", use_alter=True, name="fk_users_came_via_creator"
        )
    )
    # «Топ дня по матчам»: personal notices about a new leader (on by default) and the last one
    race_notify: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    race_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    clan_left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()
    last_seen_at: Mapped[datetime] = _now()


class CardTemplate(Base):
    __tablename__ = "card_templates"

    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    collection: Mapped[str] = mapped_column(String(32), index=True)
    league: Mapped[str] = mapped_column(String(3))
    club: Mapped[str] = mapped_column(String(64))
    club_ru: Mapped[str] = mapped_column(String(64))
    first_name: Mapped[str] = mapped_column(String(64))
    last_name: Mapped[str] = mapped_column(String(64))
    number: Mapped[int | None] = mapped_column(SmallInteger)
    position: Mapped[str] = mapped_column(String(2))
    base_ovr: Mapped[int] = mapped_column(SmallInteger)
    stats: Mapped[dict[str, Any]]
    has_photo: Mapped[bool] = mapped_column(Boolean, default=True)
    images: Mapped[dict[str, Any]]
    in_packs: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = _now()


class UserCard(Base):
    __tablename__ = "user_cards"
    __table_args__ = (
        CheckConstraint("level BETWEEN 0 AND 12", name="level_range"),  # HYPER: +12
        CheckConstraint("trophies BETWEEN 0 AND 1000", name="trophies_range"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    template_id: Mapped[str] = mapped_column(ForeignKey("card_templates.id"))
    level: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    xp: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    trophies: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    # owner's matches_played when the card arrived: a card is tradable 30 matches later
    acquired_matches: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    source: Mapped[str] = mapped_column(String(48))
    created_at: Mapped[datetime] = _now()


class LineupSlot(Base):
    __tablename__ = "lineup_slots"
    __table_args__ = (CheckConstraint("slot IN ('LW','C','RW','LD','RD','G')", name="slot_valid"),)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    slot: Mapped[str] = mapped_column(String(2), primary_key=True)
    user_card_id: Mapped[int | None] = mapped_column(
        ForeignKey("user_cards.id", ondelete="CASCADE"),
        unique=True,
        nullable=True,
    )


class CoinLedger(Base):
    """Every balance change. `source_key` makes rewards and purchases idempotent."""

    __tablename__ = "coin_ledger"
    __table_args__ = (UniqueConstraint("user_id", "source_key", name="uq_coin_ledger_source"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    delta: Mapped[int] = mapped_column(Integer)
    balance_after: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(48))
    source_key: Mapped[str | None] = mapped_column(String(160))
    created_at: Mapped[datetime] = _now()


class RewardGrant(Base):
    """Marker that a one-time reward was granted (starter line, free pack, task, match)."""

    __tablename__ = "reward_grants"
    __table_args__ = (UniqueConstraint("user_id", "source_key", name="uq_reward_grant"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    source_key: Mapped[str] = mapped_column(String(160))
    payload: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = _now()


class Pack(Base):
    __tablename__ = "packs"
    __table_args__ = (
        UniqueConstraint("user_id", "source_key", name="uq_pack_source"),
        CheckConstraint("status IN ('unopened','opened')", name="pack_status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    pack_type: Mapped[str] = mapped_column(String(32))
    source_key: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(16), default="unopened")
    contents: Mapped[list[Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _now()
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MatchmakingEntry(Base):
    __tablename__ = "mm_queue"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    rating: Mapped[int] = mapped_column(Integer)
    side: Mapped[str] = mapped_column(String(3))
    chat_id: Mapped[int] = mapped_column(BigInteger)
    message_id: Mapped[int | None] = mapped_column(Integer)
    joined_at: Mapped[datetime] = _now()


class Trade(Base):
    """Trade room: invite by Telegram ID -> accepted -> both add cards and chat -> both
    confirm (swap) or someone closes it."""

    __tablename__ = "trades"
    __table_args__ = (
        CheckConstraint(
            "status IN ('invited','open','proposed','done','declined','cancelled')",
            name="trade_status",
        ),
        CheckConstraint("from_coins >= 0 AND to_coins >= 0", name="trade_coins"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    token: Mapped[str] = mapped_column(String(32), unique=True)
    from_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    to_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(16), default="open")
    from_ready: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    to_ready: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # coins each side adds to its cards (card ↔ coins; no commission)
    from_coins: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    to_coins: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TradeMessage(Base):
    """Chat line inside a trade room."""

    __tablename__ = "trade_messages"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    trade_id: Mapped[int] = mapped_column(ForeignKey("trades.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    text: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = _now()


class TradeItem(Base):
    """A card on one side of a trade (user_id = whose side)."""

    __tablename__ = "trade_items"
    __table_args__ = (UniqueConstraint("trade_id", "card_id", name="uq_trade_item"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    trade_id: Mapped[int] = mapped_column(ForeignKey("trades.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    card_id: Mapped[int] = mapped_column(
        ForeignKey("user_cards.id", ondelete="CASCADE"), index=True
    )


class Challenge(Base):
    __tablename__ = "challenges"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    token: Mapped[str] = mapped_column(String(32), unique=True)
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(16), default="open")
    match_id: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Match(Base):
    __tablename__ = "matches"
    __table_args__ = (
        CheckConstraint("status IN ('active','finished','cancelled')", name="match_status"),
        CheckConstraint("phase IN ('decide','playback','done')", name="match_phase"),
        Index("ix_matches_due", "status", "phase_deadline"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    mode: Mapped[str] = mapped_column(String(16))  # ranked | friendly
    status: Mapped[str] = mapped_column(String(16), default="active")
    home_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    away_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    seed: Mapped[int] = mapped_column(BigInteger)
    engine_version: Mapped[str] = mapped_column(String(16))
    home_lineup: Mapped[list[Any]] = mapped_column(JSONB)
    away_lineup: Mapped[list[Any]] = mapped_column(JSONB)
    state: Mapped[dict[str, Any]]
    phase: Mapped[str] = mapped_column(String(16))
    stage: Mapped[int] = mapped_column(Integer, default=0)  # bumps on every phase change
    segment_index: Mapped[int] = mapped_column(SmallInteger, default=0)
    phase_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    slot_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    playback: Mapped[dict[str, Any]] = mapped_column(default=dict)
    recent_events: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    # HYPER abilities switched on: side -> segment index (once per match and side)
    abilities: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    home_chat_id: Mapped[int] = mapped_column(BigInteger)
    away_chat_id: Mapped[int] = mapped_column(BigInteger)
    home_message_id: Mapped[int | None] = mapped_column(Integer)
    away_message_id: Mapped[int | None] = mapped_column(Integer)
    home_score: Mapped[int] = mapped_column(SmallInteger, default=0)
    away_score: Mapped[int] = mapped_column(SmallInteger, default=0)
    winner_user_id: Mapped[int | None] = mapped_column(BigInteger)
    decided_in: Mapped[str | None] = mapped_column(String(3))
    home_rating_delta: Mapped[int] = mapped_column(Integer, default=0)
    away_rating_delta: Mapped[int] = mapped_column(Integer, default=0)
    rewards: Mapped[dict[str, Any]] = mapped_column(default=dict)
    cancel_reason: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = _now()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MatchDecision(Base):
    __tablename__ = "match_decisions"
    __table_args__ = (
        CheckConstraint("side IN ('home','away')", name="decision_side"),
        CheckConstraint("tactic IN ('pressure','balance','defense')", name="decision_tactic"),
    )

    match_id: Mapped[int] = mapped_column(
        ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True
    )
    segment_index: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    side: Mapped[str] = mapped_column(String(4), primary_key=True)
    tactic: Mapped[str] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(16))  # player | timeout
    reaction_ms: Mapped[int | None] = mapped_column(Integer)  # player decisions only
    created_at: Mapped[datetime] = _now()


class MatchSegment(Base):
    __tablename__ = "match_segments"

    match_id: Mapped[int] = mapped_column(
        ForeignKey("matches.id", ondelete="CASCADE"), primary_key=True
    )
    segment_index: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    home_tactic: Mapped[str] = mapped_column(String(16))
    away_tactic: Mapped[str] = mapped_column(String(16))
    events: Mapped[list[Any]] = mapped_column(JSONB)
    state_after: Mapped[dict[str, Any]]
    created_at: Mapped[datetime] = _now()


class GameEvent(Base):
    __tablename__ = "game_events"

    code: Mapped[str] = mapped_column(String(48), primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class EventPoints(Base):
    __tablename__ = "event_points"
    __table_args__ = (
        UniqueConstraint("event_code", "user_id", "source_key", name="uq_event_points_source"),
        Index("ix_event_points_side", "event_code", "side"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    event_code: Mapped[str] = mapped_column(ForeignKey("game_events.code"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    side: Mapped[str] = mapped_column(String(3))
    points: Mapped[int] = mapped_column(Integer)
    source_key: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = _now()


class EventDamage(Base):
    """Boss damage of event acts (Halloween): one row per match and player, idempotent."""

    __tablename__ = "event_damage"
    __table_args__ = (
        UniqueConstraint("event_code", "user_id", "source_key", name="uq_event_damage_source"),
        Index("ix_event_damage_act", "event_code", "act"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    event_code: Mapped[str] = mapped_column(ForeignKey("game_events.code"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    act: Mapped[int] = mapped_column(SmallInteger)
    damage: Mapped[int] = mapped_column(Integer)
    final: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    source_key: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = _now()


class EventTaskProgress(Base):
    __tablename__ = "event_task_progress"

    event_code: Mapped[str] = mapped_column(ForeignKey("game_events.code"), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    task_code: Mapped[str] = mapped_column(String(32), primary_key=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict[str, Any]]


class AdminAction(Base):
    __tablename__ = "admin_actions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    admin_tg_id: Mapped[int] = mapped_column(BigInteger)
    action: Mapped[str] = mapped_column(String(48))
    target_user_id: Mapped[int | None] = mapped_column(BigInteger)
    payload: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = _now()


class ErrorLog(Base):
    __tablename__ = "error_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    where: Mapped[str] = mapped_column(String(64))
    error_type: Mapped[str] = mapped_column(String(120))
    message: Mapped[str] = mapped_column(Text)
    context: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = _now()


class Broadcast(Base):
    __tablename__ = "broadcasts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    admin_tg_id: Mapped[int] = mapped_column(BigInteger)
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    sent: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _now()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --- Prepared for week 2: shop, Telegram Stars, premium, TOTW, Prediction Pass ---------------


class Product(Base):
    __tablename__ = "products"

    code: Mapped[str] = mapped_column(String(48), primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(24))  # pack | premium | pass
    price_coins: Mapped[int | None] = mapped_column(Integer)
    price_stars: Mapped[int | None] = mapped_column(Integer)
    payload: Mapped[dict[str, Any]] = mapped_column(default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)


class Purchase(Base):
    __tablename__ = "purchases"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_purchase_idempotency"),
        UniqueConstraint("provider_charge_id", name="uq_purchase_charge"),
        CheckConstraint("provider IN ('coins','stars')", name="purchase_provider"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    product_code: Mapped[str] = mapped_column(ForeignKey("products.code"))
    provider: Mapped[str] = mapped_column(String(16))
    amount: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))  # pending | paid | refunded | failed
    idempotency_key: Mapped[str] = mapped_column(String(96))
    provider_charge_id: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = _now()


class Subscription(Base):
    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    plan: Mapped[str] = mapped_column(String(32))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    purchase_id: Mapped[int | None] = mapped_column(ForeignKey("purchases.id"))


class TotwWeek(Base):
    __tablename__ = "totw_weeks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    card_ids: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    published: Mapped[bool] = mapped_column(Boolean, default=False)


# --- Prediction Pass: real NHL/KHL games ------------------------------------------------------


class RealMatch(Base):
    __tablename__ = "real_matches"
    __table_args__ = (
        UniqueConstraint("source", "external_id", name="uq_real_match_source"),
        CheckConstraint("winner IN ('home','away')", name="real_match_winner"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league: Mapped[str] = mapped_column(String(8))
    source: Mapped[str] = mapped_column(String(16))  # nhl | flashscore | manual
    external_id: Mapped[str] = mapped_column(String(32))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    home_code: Mapped[str] = mapped_column(String(8))
    away_code: Mapped[str] = mapped_column(String(8))
    home_name: Mapped[str] = mapped_column(String(64))
    away_name: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="scheduled")
    home_score: Mapped[int | None] = mapped_column(SmallInteger)
    away_score: Mapped[int | None] = mapped_column(SmallInteger)
    winner: Mapped[str | None] = mapped_column(String(4))
    manual: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = _now()


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (
        UniqueConstraint("user_id", "real_match_id", name="uq_prediction_user_match"),
        CheckConstraint("pick IN ('home','away')", name="prediction_pick"),
        Index("ix_predictions_user", "user_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    real_match_id: Mapped[int] = mapped_column(ForeignKey("real_matches.id", ondelete="CASCADE"))
    pick: Mapped[str] = mapped_column(String(4))
    points: Mapped[int | None] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = _now()

class PreseasonMatch(Base):
    __tablename__ = "preseason_matches"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'settled')",
            name="preseason_match_status",
        ),
        CheckConstraint(
            "winner IS NULL OR winner IN ('home', 'away')",
            name="preseason_match_winner",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    home_name: Mapped[str] = mapped_column(String(64))
    away_name: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(
        String(16),
        default="open",
        server_default="open",
    )
    winner: Mapped[str | None] = mapped_column(String(4))
    created_at: Mapped[datetime] = _now()
    settled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )


class PreseasonPick(Base):
    __tablename__ = "preseason_picks"
    __table_args__ = (
        UniqueConstraint(
            "match_id",
            "user_id",
            name="uq_preseason_pick_user_match",
        ),
        CheckConstraint(
            "pick IN ('home', 'away')",
            name="preseason_pick_side",
        ),
        Index("ix_preseason_picks_user", "user_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    match_id: Mapped[int] = mapped_column(
        ForeignKey("preseason_matches.id", ondelete="CASCADE")
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )
    pick: Mapped[str] = mapped_column(String(4))
    created_at: Mapped[datetime] = _now()

class PassProgress(Base):
    __tablename__ = "pass_progress"
    __table_args__ = (CheckConstraint("runes >= 0", name="pass_runes_non_negative"),)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    season: Mapped[str] = mapped_column(String(16), primary_key=True)
    xp: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # runes of the Forge (season shop, game/forge.py): earned with pass levels, burn at the end
    runes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    updated_at: Mapped[datetime] = _now()


class Quest(Base):
    __tablename__ = "quests"
    __table_args__ = (
        UniqueConstraint("user_id", "kind", "period", "code", name="uq_quest"),
        CheckConstraint("kind IN ('daily','weekly','mega')", name="quest_kind"),
        Index("ix_quests_user_period", "user_id", "period"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(8))
    period: Mapped[str] = mapped_column(String(16))
    code: Mapped[str] = mapped_column(String(24))
    metric: Mapped[str] = mapped_column(String(32))
    target: Mapped[int] = mapped_column(Integer)
    param: Mapped[str | None] = mapped_column(String(96))  # "template_id|Name" for player quests
    progress: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SupportTicket(Base):
    __tablename__ = "support_tickets"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(8), default="open", server_default="open")
    answer: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PartnerProgress(Base):
    """Last known progress of a player in the partner bot during a partner event."""

    __tablename__ = "partner_progress"

    event: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    partner_matches: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    done_sent: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    rewarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class HumanCheck(Base):
    """One «drag the puck» check; parameters are random per check, the token is single-use."""

    __tablename__ = "human_checks"

    token: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    params: Mapped[dict[str, Any]]
    attempts: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    created_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    passed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChatActivity(Base):
    """Counted messages of a Telegram user in our chat per Moscow day (daily top-3)."""

    __tablename__ = "chat_activity"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    tg_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), default="", server_default="")
    messages: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # community event: every message of 2+ characters, 3 s apart, no repeats
    raw: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class SteamWallet(Base):
    """Steampunk event: gears and blueprints of a player (they burn when the event ends)."""

    __tablename__ = "steam_wallet"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    gears: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    blueprints: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    day: Mapped[date | None] = mapped_column(Date, nullable=True)  # Moscow day of day_matches
    day_matches: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class SteamGear(Base):
    """A piece of Steampunk equipment; one per code and player, worn on a card or not."""

    __tablename__ = "steam_gear"
    __table_args__ = (UniqueConstraint("user_id", "code", name="uq_steam_gear"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(32))
    tier: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    user_card_id: Mapped[int | None] = mapped_column(
        ForeignKey("user_cards.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = _now()


# --- Official creators: applications, tournaments, giveaways, support -------------------------


class Creator(Base):
    """An official creator, approved by an admin. `card_template_id` is his exclusive card."""

    __tablename__ = "creators"
    __table_args__ = (CheckConstraint("status IN ('active','off')", name="creator_status"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(64))
    handle: Mapped[str] = mapped_column(String(64))  # @channel, shown on the card and posts
    channel_url: Mapped[str] = mapped_column(String(200))
    card_template_id: Mapped[str | None] = mapped_column(
        String(96), ForeignKey("card_templates.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(8), default="active", server_default="active")
    created_at: Mapped[datetime] = _now()


class CreatorApplication(Base):
    __tablename__ = "creator_applications"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','approved','declined')", name="creator_application_status"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(String(200))  # link to the channel, «t.me/…»
    subscribers: Mapped[int | None] = mapped_column(Integer)  # as the player stated it
    text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
    decided_by_tg: Mapped[int | None] = mapped_column(BigInteger)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()


class CreatorPoints(Base):
    """Support points a player brought his creator in a month («2026-10»)."""

    __tablename__ = "creator_points"

    creator_id: Mapped[int] = mapped_column(
        ForeignKey("creators.id", ondelete="CASCADE"), primary_key=True
    )
    month: Mapped[str] = mapped_column(String(7), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    points: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class Tournament(Base):
    __tablename__ = "tournaments"
    __table_args__ = (
        CheckConstraint(
            "status IN ('registration','checkin','running','finished','cancelled')",
            name="tournament_status",
        ),
        CheckConstraint("size IN (8, 16, 32)", name="tournament_size"),
        CheckConstraint("kind IN ('creator','daily')", name="tournament_kind"),
        CheckConstraint("(kind = 'daily') = (creator_id IS NULL)", name="tournament_owner"),
        Index("ix_tournaments_status", "status", "starts_at"),
        Index(
            "uq_tournaments_daily_start",
            "starts_at",
            unique=True,
            postgresql_where=text("kind = 'daily'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # creator: made by an official creator; daily: the FACEOFF evening cup (no creator)
    kind: Mapped[str] = mapped_column(String(12), default="creator", server_default="creator")
    creator_id: Mapped[int | None] = mapped_column(ForeignKey("creators.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(SmallInteger)
    rule: Mapped[str] = mapped_column(String(16))  # open | ovr75 | nhl | khl
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(
        String(16), default="registration", server_default="registration"
    )
    players: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    cancel_reason: Mapped[str | None] = mapped_column(String(200))
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TournamentEntry(Base):
    __tablename__ = "tournament_entries"

    tournament_id: Mapped[int] = mapped_column(
        ForeignKey("tournaments.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    seed: Mapped[int | None] = mapped_column(SmallInteger)  # 1 = the strongest
    lineup: Mapped[list[Any] | None] = mapped_column(JSONB)  # frozen at the check-in
    place: Mapped[int | None] = mapped_column(SmallInteger)  # 1, 2, 3 (3–4), 5 (5–8) ...
    created_at: Mapped[datetime] = _now()


class TournamentGame(Base):
    """One game of the bracket: round 1 is the first round, slot is the position in it."""

    __tablename__ = "tournament_games"
    __table_args__ = (
        UniqueConstraint("tournament_id", "round", "slot", name="uq_tournament_game"),
        CheckConstraint(
            "status IN ('waiting','ready','playing','done')", name="tournament_game_status"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tournament_id: Mapped[int] = mapped_column(
        ForeignKey("tournaments.id", ondelete="CASCADE"), index=True
    )
    round: Mapped[int] = mapped_column(SmallInteger)
    slot: Mapped[int] = mapped_column(SmallInteger)
    home_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    away_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(8), default="waiting", server_default="waiting")
    match_id: Mapped[int | None] = mapped_column(BigInteger, index=True)
    attempts: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    winner_user_id: Mapped[int | None] = mapped_column(BigInteger)
    score: Mapped[str | None] = mapped_column(String(16))  # «3:2 ОТ», «тех.» for a walkover


class Giveaway(Base):
    __tablename__ = "giveaways"
    __table_args__ = (
        CheckConstraint("status IN ('open','drawn','cancelled')", name="giveaway_status"),
        Index("ix_giveaways_status", "status", "ends_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    creator_id: Mapped[int] = mapped_column(ForeignKey("creators.id", ondelete="CASCADE"))
    prize: Mapped[str] = mapped_column(String(24))  # GIVEAWAY_PRIZES key, own_coins, own_cards
    prize_label: Mapped[str] = mapped_column(String(200))  # how the prize reads on every screen
    coins_each: Mapped[int | None] = mapped_column(Integer)  # own_coins: per winner
    card_ids: Mapped[list[Any] | None] = mapped_column(JSONB)  # own_cards: held by the bot
    winners: Mapped[int] = mapped_column(SmallInteger)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default="open", server_default="open")
    entries: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = _now()
    drawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GiveawayEntry(Base):
    __tablename__ = "giveaway_entries"

    giveaway_id: Mapped[int] = mapped_column(
        ForeignKey("giveaways.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    won: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    prize_text: Mapped[str | None] = mapped_column(String(160))
    created_at: Mapped[datetime] = _now()


class Notice(Base):
    """Outbox of personal messages from background work (tournaments, giveaways, creators).

    Written in the same transaction as the change it reports, sent by the runner afterwards,
    so a restart between the two loses nothing.
    """

    __tablename__ = "notices"
    __table_args__ = (Index("ix_notices_unsent", "sent_at", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = _now()
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --- «Топ дня по матчам»: counted matches per Moscow day and leader changes --------------------


class DailyMatches(Base):
    """Counted matches of a player on a Moscow day. `reached_at` is when he reached `matches`:
    of two players with the same number the one who got there first is higher."""

    __tablename__ = "daily_matches"
    __table_args__ = (Index("ix_daily_matches_rank", "day", "matches", "reached_at"),)

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    matches: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    reached_at: Mapped[datetime] = _now()


class RaceEvent(Base):
    """A new leader of the day. Written in the transaction of the match that made him (user ids
    without foreign keys: no lock on other players' rows there), sent by bot/dayrace.py."""

    __tablename__ = "race_events"
    __table_args__ = (Index("ix_race_events_pending", "dm_done_at", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    day: Mapped[date] = mapped_column(Date)
    leader_id: Mapped[int] = mapped_column(BigInteger)
    prev_leader_id: Mapped[int | None] = mapped_column(BigInteger)
    matches: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = _now()
    dm_done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TrickPlayer(Base):
    """«Trick or Treating»: a player's street, door and knocks (one row per player, upserted)."""

    __tablename__ = "trick_players"
    __table_args__ = (Index("ix_trick_players_match", "pending_match_id"),)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    street: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    door: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    knocks_earned: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    knocks_used: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    pending: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    pending_match_id: Mapped[int | None] = mapped_column(BigInteger)


class HuntTokens(Base):
    """«Охота за элитой»: tokens of a player (one row per player, upserted)."""

    __tablename__ = "hunt_tokens"
    __table_args__ = (Index("ix_hunt_tokens_rank", "tokens", "reached_at"),)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    reached_at: Mapped[datetime] = _now()  # when the current number was reached (ties)


class EliteMember(Base):
    """«Элита FACEOFF»: a player who joined with a pink avatar (one row per player).

    `hearts` is the balance of the shop, `earned` every 🩷 ever got (the top, ties by
    `reached_at`). `pink` is the result of the last avatar check at `checked_at`: the shared count
    and every claim use it. `daily_on` is the Moscow day of the last «Отметиться».
    """

    __tablename__ = "elite_members"
    __table_args__ = (
        CheckConstraint("hearts >= 0", name="elite_hearts_non_negative"),
        Index("ix_elite_members_rank", "earned", "reached_at"),
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    hearts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    earned: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    pink: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    joined_at: Mapped[datetime] = _now()
    checked_at: Mapped[datetime] = _now()
    reached_at: Mapped[datetime] = _now()
    daily_on: Mapped[date | None] = mapped_column(Date)


class MakeEntry(Base):
    """FACEOFF MAKE: a player's work in a design contest (up to MAKE_MAX_WORKS per player).

    `photo_id` is what the bot shows (a Telegram photo); `file_id` is what the player sent (the
    same photo, or the original file in full quality). Status: active, removed (taken down by an
    admin, keeps its place), winner, deleted (by the author, frees the place)."""

    __tablename__ = "make_entries"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'removed', 'winner', 'deleted')", name="make_status_valid"
        ),
        Index("ix_make_entries_contest", "contest", "status", "id"),
        Index("ix_make_entries_user", "contest", "user_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    contest: Mapped[str] = mapped_column(String(32), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    photo_id: Mapped[str] = mapped_column(Text, nullable=False)
    file_id: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active")
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class Clan(Base):
    """A clan of players (game/clans.py). `invite` is the code of its link; an open clan is also
    listed in «Найти клан». The name is unique without regard to case."""

    __tablename__ = "clans"
    __table_args__ = (Index("uq_clans_name", func.lower(text("name")), unique=True),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(24), nullable=False)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    invite: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = _now()


class ClanMember(Base):
    """A player in a clan (one clan per player). role: owner | member."""

    __tablename__ = "clan_members"
    __table_args__ = (Index("ix_clan_members_clan", "clan_id"),)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    clan_id: Mapped[int] = mapped_column(ForeignKey("clans.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(8), default="member", server_default="member")
    joined_at: Mapped[datetime] = _now()


class ClanPoints(Base):
    """Points a player brought to a clan in a clan season (rewarded matches). The clan's score is
    the sum of its rows; a player who leaves keeps his row with the old clan."""

    __tablename__ = "clan_points"
    __table_args__ = (
        Index("ix_clan_points_clan", "season", "clan_id"),
        CheckConstraint("points >= 0", name="clan_points_non_negative"),
    )

    season: Mapped[str] = mapped_column(String(16), primary_key=True)
    clan_id: Mapped[int] = mapped_column(
        ForeignKey("clans.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    points: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    updated_at: Mapped[datetime] = _now()


class NeonPlayer(Base):
    """«Neon Coast: Большой куш» (game/neon.py): one row per player of the event.

    `dirty` is cash not laundered yet (an arrest burns half), `clean` the balance of the shop,
    `laundered` every laundered cash (the top, ties by `reached_at`, and the shared goal).
    `contracts_day` / `contracts_done` are today's contracts (codes done), `contracts_total` all
    of them in the event."""

    __tablename__ = "neon_players"
    __table_args__ = (
        CheckConstraint(
            "dirty >= 0 AND clean >= 0 AND laundered >= 0", name="neon_cash_non_negative"
        ),
        CheckConstraint("stars BETWEEN 0 AND 5", name="neon_stars_range"),
        Index("ix_neon_players_rank", "laundered", "reached_at"),
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    stars: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    dirty: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    clean: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    laundered: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    arrests: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    contracts_day: Mapped[date | None] = mapped_column(Date)
    contracts_done: Mapped[list[Any]] = mapped_column(default=list, server_default="[]")
    contracts_total: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    reached_at: Mapped[datetime] = _now()

class PromoCode(Base):
    """Промокод с ограниченным количеством активаций."""

    __tablename__ = "promo_codes"
    __table_args__ = (
        UniqueConstraint("code", name="uq_promo_codes_code"),
        CheckConstraint("coins > 0", name="promo_coins_positive"),
        CheckConstraint(
            "max_uses > 0 AND uses >= 0 AND uses <= max_uses",
            name="promo_uses_range",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    code: Mapped[str] = mapped_column(String(24), nullable=False)
    coins: Mapped[int] = mapped_column(Integer, nullable=False)
    max_uses: Mapped[int] = mapped_column(Integer, nullable=False)
    uses: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_by: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = _now()


class PromoActivation(Base):
    """Не позволяет одному игроку активировать один промокод повторно."""

    __tablename__ = "promo_activations"
    __table_args__ = (
        Index("ix_promo_activations_user", "user_id"),
    )

    promo_id: Mapped[int] = mapped_column(
        ForeignKey("promo_codes.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    activated_at: Mapped[datetime] = _now()
