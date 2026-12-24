"""Add comments, notifications, visibility, reports and blocks.

Revision ID: 20261224_0008
Revises: 20261218_0007
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261224_0008"
down_revision: str | None = "20261218_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "published_stories",
        sa.Column("visibility", sa.String(length=20), server_default="public", nullable=False),
    )
    op.create_index(
        "ix_published_stories_visibility", "published_stories", ["visibility"], unique=False
    )
    op.create_check_constraint(
        "ck_published_stories_visibility",
        "published_stories",
        "visibility IN ('public', 'private')",
    )

    op.create_table(
        "story_comments",
        sa.Column("id", sa.String(length=66), nullable=False),
        sa.Column("story_id", sa.String(length=66), nullable=False),
        sa.Column("user_id", sa.String(length=66), nullable=False),
        sa.Column("parent_comment_id", sa.String(length=66), nullable=True),
        sa.Column("content", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["parent_comment_id"], ["story_comments.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["story_id"], ["published_stories.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_story_comments_story_id", "story_comments", ["story_id"])
    op.create_index("ix_story_comments_user_id", "story_comments", ["user_id"])
    op.create_index("ix_story_comments_created_at", "story_comments", ["created_at"])

    op.create_table(
        "social_notifications",
        sa.Column("id", sa.String(length=66), nullable=False),
        sa.Column("user_id", sa.String(length=66), nullable=False),
        sa.Column("actor_id", sa.String(length=66), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("story_id", sa.String(length=66), nullable=False),
        sa.Column("story_title", sa.String(length=200), nullable=False),
        sa.Column("preview", sa.String(length=300), server_default="", nullable=False),
        sa.Column("comment_id", sa.String(length=66), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["comment_id"], ["story_comments.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["story_id"], ["published_stories.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_social_notifications_user_id", "social_notifications", ["user_id"])
    op.create_index("ix_social_notifications_actor_id", "social_notifications", ["actor_id"])
    op.create_index("ix_social_notifications_story_id", "social_notifications", ["story_id"])
    op.create_index("ix_social_notifications_created_at", "social_notifications", ["created_at"])

    op.create_table(
        "user_blocks",
        sa.Column("user_id", sa.String(length=66), nullable=False),
        sa.Column("blocked_user_id", sa.String(length=66), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["blocked_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "blocked_user_id"),
        sa.CheckConstraint("user_id <> blocked_user_id", name="ck_user_blocks_not_self"),
    )

    op.create_table(
        "story_reports",
        sa.Column("id", sa.String(length=66), nullable=False),
        sa.Column("story_id", sa.String(length=66), nullable=False),
        sa.Column("reporter_id", sa.String(length=66), nullable=False),
        sa.Column("reason", sa.String(length=30), nullable=False),
        sa.Column("details", sa.String(length=300), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["reporter_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["story_id"], ["published_stories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("story_id", "reporter_id", name="uq_story_reports_reporter"),
    )
    op.create_index("ix_story_reports_story_id", "story_reports", ["story_id"])
    op.create_index("ix_story_reports_reporter_id", "story_reports", ["reporter_id"])


def downgrade() -> None:
    op.drop_table("story_reports")
    op.drop_table("user_blocks")
    op.drop_table("social_notifications")
    op.drop_table("story_comments")
    op.drop_constraint("ck_published_stories_visibility", "published_stories", type_="check")
    op.drop_index("ix_published_stories_visibility", table_name="published_stories")
    op.drop_column("published_stories", "visibility")
