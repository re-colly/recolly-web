"""reactions, read state and decision log

Revision ID: 0004_p1_features
Revises: 0003_repository_index
Create Date: 2026-12-18
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004_p1_features"
down_revision: str | None = "0003_repository_index"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

WS = "NULLIF(current_setting('app.workspace_id', true), '')::uuid"


def _tenant_policy(table: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {table}_tenant ON {table} FOR ALL "
        f"USING (workspace_id = {WS}) WITH CHECK (workspace_id = {WS})"
    )


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE message_reactions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            message_id uuid NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            emoji varchar(32) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_reaction_message_user_emoji UNIQUE (message_id, user_id, emoji)
        )
        """
    )
    op.execute("CREATE INDEX ix_message_reactions_workspace_id ON message_reactions(workspace_id)")
    op.execute("CREATE INDEX ix_message_reactions_message_id ON message_reactions(message_id)")
    op.execute(
        "CREATE INDEX ix_message_reactions_message ON message_reactions(message_id, created_at)"
    )

    op.execute(
        """
        CREATE TABLE channel_reads (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            channel_id uuid NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            last_read_message_id uuid REFERENCES messages(id) ON DELETE SET NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_channel_read_channel_user UNIQUE (channel_id, user_id)
        )
        """
    )
    op.execute("CREATE INDEX ix_channel_reads_workspace_id ON channel_reads(workspace_id)")
    op.execute("CREATE INDEX ix_channel_reads_channel_id ON channel_reads(channel_id)")
    op.execute("CREATE INDEX ix_channel_reads_user_id ON channel_reads(user_id)")

    op.execute(
        """
        CREATE TABLE decisions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            channel_id uuid NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
            title varchar(200) NOT NULL,
            summary text NOT NULL,
            status varchar(16) NOT NULL DEFAULT 'proposed'
                CHECK (status IN ('pending', 'proposed', 'confirmed')),
            proposed_by uuid REFERENCES users(id) ON DELETE SET NULL,
            confirmed_by uuid REFERENCES users(id) ON DELETE SET NULL,
            source_message_ids jsonb NOT NULL DEFAULT '[]'::jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            confirmed_at timestamptz
        )
        """
    )
    op.execute("CREATE INDEX ix_decisions_workspace_id ON decisions(workspace_id)")
    op.execute("CREATE INDEX ix_decisions_channel_id ON decisions(channel_id)")
    op.execute("CREATE INDEX ix_decisions_channel_created ON decisions(channel_id, created_at)")

    for table in ["message_reactions", "channel_reads", "decisions"]:
        _tenant_policy(table)
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO recolly_app")


def downgrade() -> None:
    for table in ["decisions", "channel_reads", "message_reactions"]:
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
