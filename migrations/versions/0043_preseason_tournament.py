"""Add RRHL preseason tournament and free predictions."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "preseason_matches",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("home_name", sa.String(length=64), nullable=False),
        sa.Column("away_name", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default="open",
            nullable=False,
        ),
        sa.Column("winner", sa.String(length=4), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "settled_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.CheckConstraint(
            "status IN ('open', 'settled')",
            name="preseason_match_status",
        ),
        sa.CheckConstraint(
            "winner IS NULL OR winner IN ('home', 'away')",
            name="preseason_match_winner",
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "preseason_picks",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("match_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("pick", sa.String(length=4), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "pick IN ('home', 'away')",
            name="preseason_pick_side",
        ),
        sa.ForeignKeyConstraint(
            ["match_id"],
            ["preseason_matches.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "match_id",
            "user_id",
            name="uq_preseason_pick_user_match",
        ),
    )

    op.create_index(
        "ix_preseason_picks_user",
        "preseason_picks",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_preseason_picks_user",
        table_name="preseason_picks",
    )
    op.drop_table("preseason_picks")
    op.drop_table("preseason_matches")
