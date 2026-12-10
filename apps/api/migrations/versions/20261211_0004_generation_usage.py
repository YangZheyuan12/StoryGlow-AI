"""Record free draft generations per device.

Revision ID: 20261211_0004
Revises: 20261210_0003
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261211_0004"
down_revision: str | None = "20261210_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # No foreign keys on purpose: usage must survive account or conversation deletion,
    # otherwise delete-and-re-register would hand out a fresh free allowance.
    op.create_table(
        "generation_usage",
        sa.Column("conversation_id", sa.String(length=66), nullable=False),
        sa.Column("device_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=66), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("conversation_id"),
    )
    op.create_index("ix_generation_usage_device_id", "generation_usage", ["device_id"])
    op.create_index("ix_generation_usage_user_id", "generation_usage", ["user_id"])


def downgrade() -> None:
    op.drop_table("generation_usage")
