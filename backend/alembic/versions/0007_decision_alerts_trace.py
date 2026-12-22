"""decision alerts, and how each agent answer was made

Revision ID: 0007_decision_alerts_trace
Revises: 0006_membership_feedback_retry
Create Date: 2026-12-22
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007_decision_alerts_trace"
down_revision: str | None = "0006_membership_feedback_retry"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

WS = "NULLIF(current_setting('app.workspace_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("ALTER TABLE messages ADD COLUMN trace jsonb")
    op.execute("ALTER TABLE private_messages ADD COLUMN trace jsonb")
    op.execute(
        """
        CREATE TABLE decision_alerts (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            message_id uuid NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
            decision_id uuid NOT NULL REFERENCES decisions(id) ON DELETE CASCADE,
            reason text NOT NULL,
            dismissed_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_decision_alert_message UNIQUE (message_id)
        )
        """
    )
    op.execute("CREATE INDEX ix_decision_alerts_workspace_id ON decision_alerts(workspace_id)")
    op.execute("CREATE INDEX ix_decision_alerts_decision_id ON decision_alerts(decision_id)")
    op.execute("ALTER TABLE decision_alerts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE decision_alerts FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY decision_alerts_tenant ON decision_alerts FOR ALL "
        f"USING (workspace_id = {WS}) WITH CHECK (workspace_id = {WS})"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON decision_alerts TO recolly_app")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS decision_alerts CASCADE")
    op.execute("ALTER TABLE private_messages DROP COLUMN trace")
    op.execute("ALTER TABLE messages DROP COLUMN trace")
