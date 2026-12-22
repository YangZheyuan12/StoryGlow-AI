"""Persist story likes and material favorites for the profile dashboard.

Revision ID: 20261218_0007
Revises: 20261216_0006
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261218_0007"
down_revision: str | None = "20261216_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "story_likes",
        sa.Column("story_id", sa.String(length=66), nullable=False),
        sa.Column("user_id", sa.String(length=66), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["story_id"], ["published_stories.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("story_id", "user_id"),
    )
    op.create_index("ix_story_likes_user_id", "story_likes", ["user_id"], unique=False)

    op.create_table(
        "material_favorites",
        sa.Column("user_id", sa.String(length=66), nullable=False),
        sa.Column("material_id", sa.String(length=80), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "material_id"),
    )


def downgrade() -> None:
    op.drop_table("material_favorites")
    op.drop_index("ix_story_likes_user_id", table_name="story_likes")
    op.drop_table("story_likes")
