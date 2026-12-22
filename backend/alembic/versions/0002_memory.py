"""permissioned memory index

Revision ID: 0002_memory
Revises: 0001_core_tenancy
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_memory"
down_revision: str | None = "0001_core_tenancy"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

WS = "NULLIF(current_setting('app.workspace_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(
        """
        CREATE TABLE memory_items (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            source_type varchar(20) NOT NULL,
            source_id uuid NOT NULL,
            scope_type varchar(20) NOT NULL
                CHECK (scope_type IN ('user', 'channel', 'workspace')),
            scope_id uuid NOT NULL,
            author_id uuid,
            content text NOT NULL,
            embedding vector(768),
            tsv tsvector,
            repo_ref jsonb,
            embedding_model varchar(100) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX ix_memory_items_workspace_id ON memory_items(workspace_id)")
    op.execute("CREATE INDEX ix_memory_items_source_id ON memory_items(source_id)")
    op.execute("CREATE INDEX ix_memory_items_scope_id ON memory_items(scope_id)")
    op.execute(
        "CREATE INDEX memory_embedding_idx ON memory_items "
        "USING hnsw (embedding vector_cosine_ops)"
    )
    op.execute("CREATE INDEX memory_tsv_idx ON memory_items USING gin (tsv)")
    op.execute(
        """
        CREATE OR REPLACE FUNCTION memory_items_tsv_update() RETURNS trigger AS $$
        BEGIN
            NEW.tsv := to_tsvector('english', coalesce(NEW.content, ''));
            RETURN NEW;
        END
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER memory_items_tsv_trigger
        BEFORE INSERT OR UPDATE OF content ON memory_items
        FOR EACH ROW EXECUTE FUNCTION memory_items_tsv_update()
        """
    )
    op.execute("ALTER TABLE memory_items ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE memory_items FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY memory_items_tenant ON memory_items FOR ALL "
        f"USING (workspace_id = {WS}) WITH CHECK (workspace_id = {WS})"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON memory_items TO recolly_app"
    )


def downgrade() -> None:
    op.execute(sa.text("DROP TABLE IF EXISTS memory_items CASCADE"))
    op.execute(sa.text("DROP FUNCTION IF EXISTS memory_items_tsv_update() CASCADE"))
