"""user display name

Revision ID: 0005_display_name
Revises: 0004_p1_features
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005_display_name"
down_revision: str | None = "0004_p1_features"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("display_name", sa.String(80), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "display_name")
