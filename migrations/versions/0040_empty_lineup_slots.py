"""Allow empty positions in a lineup."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "lineup_slots",
        "user_card_id",
        existing_type=sa.BigInteger(),
        existing_nullable=False,
        nullable=True,
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM lineup_slots WHERE user_card_id IS NULL"
    )
    op.alter_column(
        "lineup_slots",
        "user_card_id",
        existing_type=sa.BigInteger(),
        existing_nullable=True,
        nullable=False,
    )
