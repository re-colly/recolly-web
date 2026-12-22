"""repository lookup and ignore patterns

Revision ID: 0003_repository_index
Revises: 0002_memory
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_repository_index"
down_revision: str | None = "0002_memory"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE repositories ADD COLUMN ignore_patterns jsonb NOT NULL DEFAULT '[]'::jsonb"
    )
    op.execute(
        """
        CREATE TABLE repository_workspaces (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            repository_id uuid NOT NULL UNIQUE REFERENCES repositories(id) ON DELETE CASCADE,
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_repository_workspaces_workspace_id ON repository_workspaces(workspace_id)"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON repository_workspaces TO recolly_app"
    )


def downgrade() -> None:
    op.execute(sa.text("DROP TABLE IF EXISTS repository_workspaces CASCADE"))
    op.execute(sa.text("ALTER TABLE repositories DROP COLUMN IF EXISTS ignore_patterns"))
