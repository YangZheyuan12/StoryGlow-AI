"""Add model configuration, selection, and run tracking tables.

Revision ID: 20261216_0006
Revises: 20261212_0005
Create Date: 2026-12-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261216_0006"
down_revision: str | None = "20261212_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("is_admin", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )

    op.create_table(
        "user_model_configs",
        sa.Column("id", sa.String(length=66), nullable=False),
        sa.Column("user_id", sa.String(length=66), nullable=False),
        sa.Column("display_name", sa.String(length=80), nullable=False),
        sa.Column("base_url", sa.String(length=500), nullable=False),
        sa.Column("api_key_ciphertext", sa.Text(), nullable=False),
        sa.Column("api_key_hint", sa.String(length=20), nullable=True),
        sa.Column("model_name", sa.String(length=120), nullable=False),
        sa.Column(
            "api_format",
            sa.String(length=40),
            server_default=sa.text("'openai_chat_completions'"),
            nullable=False,
        ),
        sa.Column("json_mode", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), server_default=sa.text("60"), nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "timeout_seconds BETWEEN 10 AND 180",
            name="ck_user_model_configs_timeout_seconds",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "display_name", name="uq_user_model_configs_display_name"
        ),
    )
    op.create_index(
        "ix_user_model_configs_user_id", "user_model_configs", ["user_id"], unique=False
    )
    op.create_index(
        "uq_user_model_configs_default_per_user",
        "user_model_configs",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("is_default"),
    )

    op.add_column(
        "conversations", sa.Column("model_config_id", sa.String(length=66), nullable=True)
    )
    op.create_foreign_key(
        "fk_conversations_model_config_id",
        "conversations",
        "user_model_configs",
        ["model_config_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_conversations_model_config_id",
        "conversations",
        ["model_config_id"],
        unique=False,
    )

    op.create_table(
        "model_runs",
        sa.Column("id", sa.String(length=66), nullable=False),
        sa.Column("user_id", sa.String(length=66), nullable=False),
        sa.Column("conversation_id", sa.String(length=66), nullable=False),
        sa.Column("workflow_run_id", sa.String(length=66), nullable=True),
        sa.Column("request_id", sa.String(length=36), nullable=True),
        sa.Column("task", sa.String(length=60), nullable=False),
        sa.Column("model_config_id", sa.String(length=66), nullable=True),
        sa.Column("model_name", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("provider_request_id", sa.String(length=200), nullable=True),
        sa.Column(
            "request_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column(
            "response_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "prompt_tokens IS NULL OR prompt_tokens >= 0",
            name="ck_model_runs_prompt_tokens",
        ),
        sa.CheckConstraint(
            "completion_tokens IS NULL OR completion_tokens >= 0",
            name="ck_model_runs_completion_tokens",
        ),
        sa.CheckConstraint(
            "total_tokens IS NULL OR total_tokens >= 0",
            name="ck_model_runs_total_tokens",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["conversations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["workflow_run_id"], ["workflow_runs.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["model_config_id"], ["user_model_configs.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workflow_run_id"),
    )
    for column in (
        "conversation_id",
        "created_at",
        "model_config_id",
        "request_id",
        "status",
        "task",
        "user_id",
    ):
        op.create_index(f"ix_model_runs_{column}", "model_runs", [column], unique=False)


def downgrade() -> None:
    op.drop_table("model_runs")
    op.drop_index("ix_conversations_model_config_id", table_name="conversations")
    op.drop_constraint(
        "fk_conversations_model_config_id", "conversations", type_="foreignkey"
    )
    op.drop_column("conversations", "model_config_id")
    op.drop_table("user_model_configs")
    op.drop_column("users", "is_admin")
