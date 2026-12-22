"""core tenancy, auth, chat, keys, private chat and github tables

Revision ID: 0001_core_tenancy
Revises:
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_core_tenancy"
down_revision: str | None = None
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

WS = "NULLIF(current_setting('app.workspace_id', true), '')::uuid"
UID = "NULLIF(current_setting('app.user_id', true), '')::uuid"
INVITE = "current_setting('app.invite_token_hash', true)"
REFRESH = "current_setting('app.refresh_token_hash', true)"


def _tenant_policy(table: str, using: str, check: str | None = None) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {table}_tenant ON {table} FOR ALL USING ({using}) "
        f"WITH CHECK ({check or using})"
    )


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.execute(
        """
        CREATE TABLE users (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            email varchar(320) NOT NULL UNIQUE,
            password_hash varchar(255),
            github_user_id varchar(64) UNIQUE,
            github_login varchar(255),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE workspaces (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            name varchar(120) NOT NULL,
            owner_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            settings jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE memberships (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role varchar(20) NOT NULL DEFAULT 'member'
                CHECK (role IN ('owner', 'admin', 'member')),
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_membership_workspace_user UNIQUE (workspace_id, user_id)
        )
        """
    )
    op.execute("CREATE INDEX ix_memberships_user_id ON memberships(user_id)")
    op.execute(
        """
        CREATE TABLE channels (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            name varchar(80) NOT NULL,
            visibility varchar(20) NOT NULL DEFAULT 'public'
                CHECK (visibility IN ('public', 'restricted')),
            created_by uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            archived_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_channel_workspace_name UNIQUE (workspace_id, name)
        )
        """
    )
    op.execute("CREATE INDEX ix_channels_workspace_id ON channels(workspace_id)")
    op.execute(
        """
        CREATE TABLE channel_members (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            channel_id uuid NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            CONSTRAINT uq_channel_member UNIQUE (channel_id, user_id)
        )
        """
    )
    op.execute("CREATE INDEX ix_channel_members_workspace_id ON channel_members(workspace_id)")
    op.execute("CREATE INDEX ix_channel_members_channel_id ON channel_members(channel_id)")
    op.execute("CREATE INDEX ix_channel_members_user_id ON channel_members(user_id)")
    op.execute(
        """
        CREATE TABLE invites (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            email varchar(320),
            token_hash varchar(64) NOT NULL UNIQUE,
            role varchar(20) NOT NULL DEFAULT 'member'
                CHECK (role IN ('admin', 'member')),
            created_by uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            expires_at timestamptz NOT NULL,
            used_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX ix_invites_workspace_id ON invites(workspace_id)")
    op.execute(
        """
        CREATE TABLE refresh_tokens (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            token_hash varchar(64) NOT NULL UNIQUE,
            expires_at timestamptz NOT NULL,
            revoked_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX ix_refresh_tokens_user_id ON refresh_tokens(user_id)")
    op.execute(
        """
        CREATE TABLE messages (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            channel_id uuid NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
            thread_root_id uuid REFERENCES messages(id) ON DELETE CASCADE,
            author_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            author_type varchar(16) NOT NULL DEFAULT 'user'
                CHECK (author_type IN ('user', 'agent')),
            client_id varchar(100),
            body text NOT NULL,
            citations jsonb NOT NULL DEFAULT '[]'::jsonb,
            status varchar(16) NOT NULL DEFAULT 'complete'
                CHECK (status IN ('streaming', 'complete', 'failed')),
            edited_at timestamptz,
            deleted_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_message_idempotency UNIQUE (channel_id, author_id, client_id)
        )
        """
    )
    op.execute("CREATE INDEX ix_messages_workspace_id ON messages(workspace_id)")
    op.execute("CREATE INDEX ix_messages_channel_id ON messages(channel_id)")
    op.execute("CREATE INDEX ix_messages_channel_created ON messages(channel_id, created_at, id)")
    op.execute(
        """
        CREATE TABLE provider_keys (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid REFERENCES workspaces(id) ON DELETE CASCADE,
            owner_type varchar(16) NOT NULL DEFAULT 'user'
                CHECK (owner_type IN ('user', 'workspace')),
            owner_id uuid NOT NULL,
            provider varchar(20) NOT NULL CHECK (provider IN ('gemini', 'groq')),
            tier varchar(20) NOT NULL DEFAULT 'free'
                CHECK (tier IN ('free', 'paid')),
            ciphertext bytea NOT NULL,
            key_version integer NOT NULL DEFAULT 1,
            last4 varchar(4) NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX ix_provider_keys_owner ON provider_keys(owner_type, owner_id)")
    op.execute("CREATE INDEX ix_provider_keys_workspace_id ON provider_keys(workspace_id)")
    op.execute(
        """
        CREATE TABLE private_conversations (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            title varchar(200),
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX ix_private_conversations_workspace_id ON private_conversations(workspace_id)")
    op.execute("CREATE INDEX ix_private_conversations_user_id ON private_conversations(user_id)")
    op.execute(
        """
        CREATE TABLE private_messages (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            conversation_id uuid NOT NULL REFERENCES private_conversations(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role varchar(16) NOT NULL CHECK (role IN ('user', 'assistant')),
            body text NOT NULL,
            citations jsonb NOT NULL DEFAULT '[]'::jsonb,
            status varchar(16) NOT NULL DEFAULT 'complete'
                CHECK (status IN ('streaming', 'complete', 'failed')),
            edited_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX ix_private_messages_workspace_id ON private_messages(workspace_id)")
    op.execute("CREATE INDEX ix_private_messages_conversation_id ON private_messages(conversation_id)")
    op.execute("CREATE INDEX ix_private_messages_user_id ON private_messages(user_id)")
    op.execute(
        "CREATE INDEX ix_private_messages_conversation_created "
        "ON private_messages(conversation_id, created_at, id)"
    )
    op.execute(
        """
        CREATE TABLE shares (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            source_conversation_id uuid NOT NULL
                REFERENCES private_conversations(id) ON DELETE CASCADE,
            source_message_ids jsonb NOT NULL DEFAULT '[]'::jsonb,
            copied_message_ids jsonb NOT NULL DEFAULT '[]'::jsonb,
            target_scope_type varchar(20) NOT NULL
                CHECK (target_scope_type IN ('channel', 'workspace')),
            target_scope_id uuid NOT NULL,
            shared_by uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX ix_shares_workspace_id ON shares(workspace_id)")
    op.execute("CREATE INDEX ix_shares_source_conversation_id ON shares(source_conversation_id)")
    op.execute(
        """
        CREATE TABLE usage_records (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            user_id uuid REFERENCES users(id) ON DELETE SET NULL,
            provider varchar(20) NOT NULL,
            request_type varchar(20) NOT NULL,
            input_tokens integer NOT NULL DEFAULT 0,
            output_tokens integer NOT NULL DEFAULT 0,
            model varchar(100),
            error text,
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX ix_usage_workspace_created ON usage_records(workspace_id, created_at)")
    op.execute(
        """
        CREATE TABLE github_installations (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            installation_id bigint NOT NULL UNIQUE,
            account_login varchar(255),
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE repositories (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            github_repo_id bigint NOT NULL,
            installation_id bigint NOT NULL,
            full_name varchar(255) NOT NULL,
            default_branch varchar(120) NOT NULL DEFAULT 'main',
            last_indexed_sha varchar(64),
            status varchar(20) NOT NULL DEFAULT 'connected',
            created_by uuid REFERENCES users(id) ON DELETE SET NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_repository_workspace_repo UNIQUE (workspace_id, github_repo_id)
        )
        """
    )
    op.execute("CREATE INDEX ix_repositories_workspace_id ON repositories(workspace_id)")
    op.execute(
        """
        CREATE TABLE repo_documents (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            workspace_id uuid NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            repository_id uuid NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
            kind varchar(20) NOT NULL,
            path varchar(1024) NOT NULL,
            sha varchar(64) NOT NULL,
            content_hash varchar(64) NOT NULL,
            content text NOT NULL,
            metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
            indexed_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_repo_document_identity UNIQUE (repository_id, kind, path, sha)
        )
        """
    )
    op.execute("CREATE INDEX ix_repo_documents_workspace_id ON repo_documents(workspace_id)")
    op.execute("CREATE INDEX ix_repo_documents_repository_id ON repo_documents(repository_id)")

    _tenant_policy(
        "workspaces",
        f"owner_id = {UID} OR id IN (SELECT workspace_id FROM memberships WHERE user_id = {UID})",
    )
    _tenant_policy("memberships", f"workspace_id = {WS} OR user_id = {UID}", f"workspace_id = {WS}")
    _tenant_policy(
        "channels",
        f"workspace_id = {WS} OR workspace_id IN "
        f"(SELECT workspace_id FROM memberships WHERE user_id = {UID})",
        f"workspace_id = {WS}",
    )
    _tenant_policy("channel_members", f"workspace_id = {WS}")
    _tenant_policy("invites", f"workspace_id = {WS} OR token_hash = {INVITE}")
    _tenant_policy("refresh_tokens", f"user_id = {UID} OR token_hash = {REFRESH}", f"user_id = {UID}")
    _tenant_policy(
        "messages",
        f"workspace_id = {WS} OR (author_id = {UID} AND workspace_id IN "
        f"(SELECT workspace_id FROM memberships WHERE user_id = {UID}))",
        f"workspace_id = {WS}",
    )
    _tenant_policy(
        "provider_keys",
        f"(owner_type = 'user' AND owner_id = {UID}) OR "
        f"(owner_type = 'workspace' AND workspace_id = {WS})",
    )
    _tenant_policy(
        "private_conversations",
        f"user_id = {UID} AND ({WS} IS NULL OR workspace_id = {WS})",
    )
    _tenant_policy(
        "private_messages",
        f"user_id = {UID} AND ({WS} IS NULL OR workspace_id = {WS})",
    )
    _tenant_policy("shares", f"workspace_id = {WS} OR shared_by = {UID}")
    _tenant_policy("usage_records", f"workspace_id = {WS}")
    _tenant_policy("repositories", f"workspace_id = {WS}")
    _tenant_policy("repo_documents", f"workspace_id = {WS}")

    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO recolly_app"
    )
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO recolly_app")


def downgrade() -> None:
    for table in [
        "repo_documents",
        "repositories",
        "github_installations",
        "usage_records",
        "shares",
        "private_messages",
        "private_conversations",
        "provider_keys",
        "messages",
        "refresh_tokens",
        "invites",
        "channel_members",
        "channels",
        "memberships",
        "workspaces",
        "users",
    ]:
        op.execute(sa.text(f"DROP TABLE IF EXISTS {table} CASCADE"))
