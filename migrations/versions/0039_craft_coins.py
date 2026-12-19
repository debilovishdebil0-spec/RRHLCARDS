"""Add craft coins currency to users.

Revision ID: 0039
Revises: 0038
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "craft_coins",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.create_check_constraint(
        "craft_coins_non_negative",
        "users",
        "craft_coins >= 0",
    )


def downgrade() -> None:
    op.drop_constraint(
        "craft_coins_non_negative",
        "users",
        type_="check",
    )
    op.drop_column("users", "craft_coins")
