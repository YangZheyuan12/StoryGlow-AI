"""Persist the question slot associated with each answer.

Revision ID: 20261208_0002
Revises: 20261202_0001
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261208_0002"
down_revision: str | None = "20261202_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "conversations",
        sa.Column(
            "profile",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )
    op.add_column(
        "conversations",
        sa.Column(
            "answer_slots",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.execute(
        """
        UPDATE conversations AS conversation
        SET answer_slots = COALESCE(
            (
                SELECT jsonb_agg(
                    CASE answer.ordinality
                        WHEN 1 THEN 'event'
                        WHEN 2 THEN 'action'
                        WHEN 3 THEN 'result'
                        ELSE 'feeling'
                    END
                    ORDER BY answer.ordinality
                )
                FROM jsonb_array_elements(conversation.answers)
                    WITH ORDINALITY AS answer(value, ordinality)
            ),
            '[]'::jsonb
        )
        WHERE jsonb_array_length(conversation.answers) > 0
        """
    )
    op.add_column(
        "conversations",
        sa.Column(
            "skipped_slots",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "conversations",
        sa.Column(
            "messages",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("conversations", "messages")
    op.drop_column("conversations", "skipped_slots")
    op.drop_column("conversations", "answer_slots")
    op.drop_column("conversations", "profile")
