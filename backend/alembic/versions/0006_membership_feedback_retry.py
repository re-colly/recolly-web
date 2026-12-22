"""channel membership for everyone, answer ratings, retry and key details

Revision ID: 0006_membership_feedback_retry
Revises: 0005_display_name
Create Date: 2026-12-22
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006_membership_feedback_retry"
down_revision: str | None = "0005_display_name"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

WS = "NULLIF(current_setting('app.workspace_id', true), '')::uuid"
BACKFILL_TABLES = ("channels", "memberships", "channel_members")


def upgrade() -> None:
    op.execute(
        "ALTER TABLE messages ADD COLUMN trigger_message_id uuid "
        "REFERENCES messages(id) ON DELETE SET NULL"
    )
    op.execute("ALTER TABLE messages ADD COLUMN key_used jsonb")

    op.execute(
        """
        CREATE TABLE message_feedback (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            message_id uuid NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            rating varchar(8) NOT NULL CHECK (rating IN ('up', 'down')),
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_feedback_message_user UNIQUE (message_id, user_id)
        )
        """
    )
    op.execute("CREATE INDEX ix_message_feedback_workspace_id ON message_feedback(workspace_id)")
    op.execute("ALTER TABLE message_feedback ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE message_feedback FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY message_feedback_tenant ON message_feedback FOR ALL "
        f"USING (workspace_id = {WS}) WITH CHECK (workspace_id = {WS})"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON message_feedback TO recolly_app")

    # Until now everyone was in every public channel, so keep them there. FORCE is
    # lifted because it would hide these rows from a schema owner who isn't a superuser.
    for table in BACKFILL_TABLES:
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        INSERT INTO channel_members (id, workspace_id, channel_id, user_id)
        SELECT gen_random_uuid(), c.workspace_id, c.id, m.user_id
        FROM channels c JOIN memberships m ON m.workspace_id = c.workspace_id
        WHERE c.visibility = 'public'
        ON CONFLICT (channel_id, user_id) DO NOTHING
        """
    )
    for table in BACKFILL_TABLES:
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS message_feedback CASCADE")
    op.execute("ALTER TABLE messages DROP COLUMN key_used")
    op.execute("ALTER TABLE messages DROP COLUMN trigger_message_id")
