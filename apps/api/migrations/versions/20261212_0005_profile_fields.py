"""Add occupation and city to user profiles.

Revision ID: 20261212_0005
Revises: 20261211_0004
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261212_0005"
down_revision: str | None = "20261211_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("occupation", sa.String(length=40), nullable=True))
    op.add_column("users", sa.Column("city", sa.String(length=40), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "city")
    op.drop_column("users", "occupation")
