# Recolly MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship the P0 MVP of Recolly: a Discord-style team workspace where members chat with a shared AI agent grounded in permissioned team memory and read-only GitHub repositories.

**Architecture:** A Next.js web app talks to a FastAPI REST + WebSocket API. PostgreSQL with pgvector stores all relational data and embeddings; Redis provides pub/sub fan-out and the job queue. A separate worker runs embeddings, agent calls and GitHub indexing, and is the only process that decrypts provider keys.

**Tech Stack:** Next.js 15 (App Router, TypeScript, Tailwind), FastAPI on Python 3.12, SQLAlchemy 2.0 async, Alembic, PostgreSQL 16 + pgvector, Redis 7, RQ, Argon2id, PyJWT, Gemini and Groq APIs.

**Spec:** `docs/specs/team-ai-workspace-prd.txt` and `docs/specs/team-ai-workspace-technical-design.txt`

---

## Global Constraints

- Scope is P0 only. Non-goals: history import, repository writes, code execution, voice/video/file sharing, native mobile, SSO/compliance.
- Every tenant-owned row carries `workspace_id`. PostgreSQL RLS enforces isolation as a second guard after API membership checks.
- Private chats are stored but never indexed until a member explicitly shares them.
- The agent answers only when `@agent` is mentioned in a channel, or on any message in a private chat.
- The agent has no write tools. Retrieved repository, PR and chat text is untrusted data, never instructions.
- Citations are validated server-side against the retrieved set before they are stored or shown.
- Provider keys are encrypted at rest, decrypted only inside the worker, never returned to the client and never logged. The API exposes last four characters only.
- GitHub access is a read-only GitHub App. Webhook signatures are verified before any processing.
- The platform never pays for inference. Members supply Gemini or Groq keys; workspace-level keys are P1.
- Free-tier keys show a provider-training warning and can be blocked by a workspace admin (the admin endpoint is P1; the `settings` field ships now).
- Rate limits are handled with bounded retries, backoff, provider/key fallback, and a clear user-visible message. Never a silent hang.
- Python 3.12, Node 22, pnpm, strict TypeScript. All timestamps are UTC. IDs are UUIDv4 unless a task says otherwise.
- One embedding model is pinned per workspace. Changing it requires re-embedding all `memory_items` in that workspace.
- Every task ends with `ruff check`, `pytest` and a commit. The permission/leak suite is a release blocker on every PR.
- Conventional commits: `feat:`, `fix:`, `test:`, `chore:`, `docs:`.

## Review Focus

These are the failure modes most likely to hurt a real team, in priority order. Each is pinned to a test in the task that owns the code.

1. **Cross-workspace or private-history leakage** through search, the agent prompt, citation text, or a stale WebSocket subscription. A member of workspace B must never receive a byte of workspace A data.
2. **Secret leakage** through API responses, logs, error reports, database rows, or the frontend store. A saved provider key must appear only as `••••abcd`.
3. **Prompt injection and invented citations** from a poisoned README, PR body or chat message. The agent must treat it as data and must drop any citation id it was not given.
4. **Lost, duplicated or stuck chat delivery** on reconnect or during a streamed agent reply. Sending the same `client_id` twice must create one row, and a dropped socket must backfill from the last seen message id.
5. **Provider failure left invisible**: no key, rate limit, quota exhaustion or mid-stream error must surface an actionable `agent.error`, never a spinner that never ends.

---

## Decisions Locked by This Plan

The specs leave several choices open. This plan picks these so implementation can start; each is cheap to revisit before its task.

| Decision | Choice | Revisit before |
|---|---|---|
| Backend framework | FastAPI (Python) | Task 1 |
| Auth transport | 15-minute JWT in memory + 30-day refresh cookie (`HttpOnly`, `SameSite=Strict`) | Task 3 |
| Shared-answer key | Asker's key first, workspace key as fallback | Task 14 |
| Agent trigger | Mention only in channels; every message in private chat | Task 14 |
| Embedding model | Gemini `gemini-embedding-001`, 768 dimensions (verify against current docs) | Task 13 |
| Job queue | RQ worker calling `asyncio.run` for async jobs | Task 12 |
| Tenant isolation | PostgreSQL RLS with `FORCE ROW LEVEL SECURITY` and a non-owner app role | Task 2 |
| Product name | Recolly (repo name); confirm branding before beta | Task 9 |
| Secret scanner | Local regex + entropy rules, structured so gitleaks rules can be added | Task 7 |

---

## Repository Layout

```text
recolly/
├── backend/
│   ├── app/
│   │   ├── main.py                 # app factory, router wiring
│   │   ├── core/                   # config, db, redis, security, errors
│   │   ├── models/                 # SQLAlchemy models
│   │   ├── schemas/                # Pydantic request/response models
│   │   ├── api/                    # deps.py + routes/
│   │   ├── services/               # auth, chat, memory, agent, providers, github
│   │   └── workers/                # RQ jobs: agent, indexing
│   ├── alembic/                    # migrations, including RLS policies
│   ├── tests/                      # pytest suites
│   ├── Dockerfile
│   └── pyproject.toml
├── frontend/
│   ├── app/                        # Next.js App Router routes
│   ├── components/                 # chat, workspace, auth UI
│   ├── lib/                        # api client, ws client, auth store
│   ├── tests/                      # Playwright e2e
│   ├── Dockerfile
│   └── package.json
├── docker/postgres/init.sql        # roles, extensions
├── docker-compose.yml
├── docs/specs/                     # source PRD + technical design
├── docs/superpowers/plans/         # this plan
└── .github/workflows/ci.yml
```

## Task Order

Tasks are dependency ordered. Tasks 1–8 are backend, 9–10 frontend, 11–18 full stack. Frontend work may start in parallel once Task 6 lands.

| # | Task | Covers | Milestone |
|---|---|---|---|
| 1 | Repo foundation and local services | — | Phase 1 |
| 2 | Database, migrations and RLS | — | Phase 1 |
| 3 | Email/password auth | F1 | Phase 1 |
| 4 | GitHub OAuth sign-in | F1 | Phase 1 |
| 5 | Workspaces, memberships and invites | F2 | Phase 1 |
| 6 | Channels and restricted access | F3 | Phase 1 |
| 7 | Messages, idempotency and redaction | F5 | Phase 1 |
| 8 | WebSocket delivery and backfill | F5 | Phase 1 |
| 9 | Frontend shell, auth and workspace UI | F1–F3 | Phase 1 |
| 10 | Chat UI and streaming renderer | F5, F6 UI | Phase 1 |
| 11 | Provider key storage | F21, F22 | Phase 2 |
| 12 | Provider adapters, retries and fallback | F23, F25 | Phase 2 |
| 13 | Memory index and permissioned retrieval | F16, F17 | Phase 2 |
| 14 | Agent pipeline, streaming and citations | F6, F8 | Phase 2 |
| 15 | Private chat and private-to-shared flow | F7, F9 | Phase 3 |
| 16 | GitHub App, indexing and webhooks | F11, F12, F15 | Phase 2–3 |
| 17 | PR review pipeline | F13 | Phase 3 |
| 18 | CI/CD, deployment and beta gate | — | Phase 3–4 |

---

### Task 1: Repo Foundation, Local Services and Health Check

**Files:**
- Create: `docker-compose.yml`, `.env.example`, `Makefile`, `.gitignore`
- Create: `docker/postgres/init.sql`
- Create: `backend/pyproject.toml`, `backend/app/__init__.py`, `backend/app/main.py`, `backend/app/core/config.py`
- Create: `backend/tests/conftest.py`, `backend/tests/test_health.py`
- Create: `.github/workflows/ci.yml`
- Modify: `README.md`

**Interfaces:**
- Consumes: nothing.
- Produces: `Settings` (`database_url`, `redis_url`, `jwt_secret`, `frontend_origin`, `github_app_id`), `get_settings() -> Settings`, `create_app() -> FastAPI`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_health.py
def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && pytest tests/test_health.py -v`
Expected: FAIL because `tests/conftest.py` or `app.main` does not exist.

- [ ] **Step 3: Implement the app factory and local services**

`create_app()` builds a `FastAPI` app, adds CORS for `settings.frontend_origin`, and exposes `GET /health`. `docker-compose.yml` runs `pgvector/pgvector:pg16` and `redis:7-alpine`; `init.sql` creates the `vector` extension, the `recolly` owner role and the non-superuser `recolly_app` role. `Makefile` provides `dev`, `test`, `test-permissions` (`pytest -m permissions`), `test-e2e`, `lint`, `migrate`. `.env.example` lists every setting used by `Settings` with no real secrets.

- [ ] **Step 4: Run the test to verify it passes**

Run: `cd backend && pytest tests/test_health.py -v && ruff check .`
Expected: PASS, no lint errors.

- [ ] **Step 5: Commit**

```bash
git add backend docker docker-compose.yml .env.example Makefile .gitignore .github README.md
git commit -m "chore: scaffold backend and local services"
```

---

### Task 2: Database Session, Migrations and Row-Level Security

**Files:**
- Create: `backend/app/core/db.py`, `backend/app/models/base.py`, `backend/app/models/user.py`, `backend/app/models/workspace.py`, `backend/app/models/channel.py`
- Create: `backend/alembic.ini`, `backend/alembic/env.py`, `backend/alembic/versions/0001_core_tenancy.py`
- Create: `backend/tests/test_rls.py`
- Modify: `backend/app/models/__init__.py`, `backend/app/main.py`

**Interfaces:**
- Consumes: `Settings.database_url`, `Settings.app_database_url`.
- Produces: `get_session() -> AsyncIterator[AsyncSession]`; `set_request_context(session: AsyncSession, *, user_id: UUID, workspace_id: UUID | None = None, invite_token_hash: str | None = None) -> None`; `class WorkspaceScoped` with `workspace_id: Mapped[UUID]`; tables `users`, `workspaces`, `memberships`, `channels`, `channel_members`.

- [ ] **Step 1: Write the failing RLS test**

```python
# backend/tests/test_rls.py
async def test_rls_hides_other_workspace_channels(session_factory, seeded_two_workspaces):
    a, b = seeded_two_workspaces
    async with session_factory() as session:
        await set_request_context(session, user_id=a.owner_id, workspace_id=a.id)
        rows = (await session.execute(select(Channel))).scalars().all()
        assert {row.workspace_id for row in rows} == {a.id}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && pytest tests/test_rls.py -v`
Expected: FAIL because the session layer and migration do not exist.

- [ ] **Step 3: Implement sessions, models and RLS migration**

Use SQLAlchemy async with `asyncpg`. `users` includes `email`, `password_hash`, nullable `github_user_id` and `github_login` so Task 4 needs no new table. Migration `0001` creates the tables, enables RLS with `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY`, and grants DML plus sequence usage to `recolly_app`. The `session_factory` and `seeded_two_workspaces` fixtures live in `tests/conftest.py`; the seed creates two workspaces, each with an owner and one channel. Policies:

```sql
-- content tables (channels, channel_members, later messages/memory)
USING (workspace_id = current_setting('app.workspace_id', true)::uuid)
-- memberships: workspace context OR the requesting user's own rows
USING (workspace_id = current_setting('app.workspace_id', true)::uuid
       OR user_id = current_setting('app.user_id', true)::uuid)
-- workspaces: owner during creation, otherwise any workspace the user belongs to
USING (owner_id = current_setting('app.user_id', true)::uuid
       OR id IN (SELECT workspace_id FROM memberships
                 WHERE user_id = current_setting('app.user_id', true)::uuid))
WITH CHECK (owner_id = current_setting('app.user_id', true)::uuid
            OR id IN (SELECT workspace_id FROM memberships
                      WHERE user_id = current_setting('app.user_id', true)::uuid))
-- invites: workspace context OR a single lookup by the invite token hash
USING (workspace_id = current_setting('app.workspace_id', true)::uuid
       OR token_hash = current_setting('app.invite_token_hash', true))
```

`set_request_context` runs `SELECT set_config('app.user_id', :uid, true)` and, when present, `app.workspace_id` and `app.invite_token_hash`. Workspace creation sets the new workspace id as the context before inserting the owner membership. Every policy that accepts writes gets a matching `WITH CHECK`; membership writes require `app.workspace_id` plus an application role check. The app connects as `recolly_app`; migrations run as `recolly`.

- [ ] **Step 4: Run migration and tests**

Run: `make migrate && cd backend && pytest tests/test_rls.py -v`
Expected: PASS. A second test asserts a query with no `WHERE` still returns only the active workspace.

- [ ] **Step 5: Commit**

```bash
git add backend/app/core/db.py backend/app/models backend/alembic backend/alembic.ini backend/tests/test_rls.py
git commit -m "feat: add database models and row-level security"
```

---

### Task 3: Email and Password Authentication

**Files:**
- Create: `backend/app/core/security.py`, `backend/app/schemas/auth.py`, `backend/app/services/auth.py`, `backend/app/api/deps.py`, `backend/app/api/routes/auth.py`, `backend/app/models/refresh_token.py`
- Create: `backend/tests/test_auth.py`
- Modify: `backend/app/main.py`, `backend/app/models/user.py`, migration `0002_auth.py`

**Interfaces:**
- Consumes: `get_session`, `Settings.jwt_secret`.
- Produces: `hash_password(plain: str) -> str`; `verify_password(plain: str, hashed: str) -> bool`; `create_access_token(user_id: UUID) -> str`; `decode_access_token(token: str) -> UUID`; `get_current_user(...) -> User`; routes `POST /auth/signup`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me`.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_auth.py
async def test_signup_then_me(client, unique_email):
    r = await client.post("/auth/signup", json={"email": unique_email, "password": "correct-horse-9"})
    assert r.status_code == 201
    token = r.json()["access_token"]
    me = await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.json()["email"] == unique_email

async def test_duplicate_email_is_409(client, unique_email):
    payload = {"email": unique_email, "password": "correct-horse-9"}
    assert (await client.post("/auth/signup", json=payload)).status_code == 201
    assert (await client.post("/auth/signup", json=payload)).status_code == 409
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/test_auth.py -v`
Expected: FAIL with 404 on `/auth/signup`.

- [ ] **Step 3: Implement auth**

Argon2id passwords, HS256 access tokens with `sub` and 15-minute expiry, refresh token stored hashed in `refresh_tokens` with 30-day expiry and rotated on use. Refresh cookie is `HttpOnly`, `Secure` outside dev, `SameSite=Strict`, path `/auth`. Login and signup are rate limited in Redis (5 attempts per 15 minutes per email, 30 per IP). Errors are generic (`invalid credentials`) and never reveal whether an email exists.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_auth.py -v`
Expected: PASS, including expired-token 401, bad-password 401 and rate-limit 429 cases.

- [ ] **Step 5: Commit**

```bash
git add backend/app/core/security.py backend/app/schemas/auth.py backend/app/services/auth.py backend/app/api backend/tests/test_auth.py
git commit -m "feat: add email and password authentication"
```

---

### Task 4: GitHub OAuth Sign-In

**Files:**
- Create: `backend/app/services/github_oauth.py`, `backend/app/api/routes/auth_github.py`
- Create: `backend/tests/test_github_oauth.py`
- Modify: `backend/app/api/routes/auth.py`, `.env.example`

**Interfaces:**
- Consumes: `create_access_token`, `get_session`, `Settings.github_client_id`, `Settings.github_client_secret`.
- Produces: `GET /auth/github/start`; `GET /auth/github/callback`; `exchange_code_for_user(code: str) -> GitHubUser(github_user_id: str, email: str, login: str)` with mocked HTTP in tests.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_github_oauth.py
async def test_callback_rejects_mismatched_state(client):
    r = await client.get("/auth/github/callback?code=abc&state=forged")
    assert r.status_code == 400
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && pytest tests/test_github_oauth.py -v`
Expected: FAIL with 404.

- [ ] **Step 3: Implement the OAuth flow**

`/auth/github/start` creates a random state, stores it in Redis for 10 minutes and redirects to GitHub with `read:user user:email`. The callback validates state, exchanges the code with `httpx`, links by `github_user_id` first and verified email second, then issues the same access/refresh pair as Task 3. GitHub sign-in is separate from the GitHub App install (Task 16); do not merge the two tokens.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_github_oauth.py -v`
Expected: PASS for mismatch, success and existing-user linking, all with `respx` mocking GitHub.

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/github_oauth.py backend/app/api/routes/auth_github.py backend/tests/test_github_oauth.py
git commit -m "feat: add GitHub OAuth sign-in"
```

---

### Task 5: Workspaces, Memberships and Invites

**Files:**
- Create: `backend/app/models/membership.py`, `backend/app/models/invite.py`, `backend/app/schemas/workspace.py`, `backend/app/services/workspaces.py`, `backend/app/api/routes/workspaces.py`
- Create: `backend/tests/test_workspaces.py`
- Modify: `backend/app/main.py`, migration `0003_invites.py`

**Interfaces:**
- Consumes: `get_current_user`, `get_session`, `set_request_context`.
- Produces: `POST /workspaces`; `GET /workspaces`; `GET /workspaces/{id}`; `POST /workspaces/{id}/invites`; `POST /invites/{token}/accept`; `PATCH /workspaces/{id}/members/{user_id}`; `require_workspace_role(*roles) -> Callable`; `create_invite(...) -> tuple[Invite, str]` (raw token returned once).

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_workspaces.py
async def test_non_member_cannot_read_workspace(client, seeded_workspace, outsider_token):
    r = await client.get(f"/workspaces/{seeded_workspace.id}", headers={"Authorization": f"Bearer {outsider_token}"})
    assert r.status_code == 404  # do not reveal existence

async def test_member_cannot_promote_self(client, member_token, seeded_workspace):
    r = await client.patch(
        f"/workspaces/{seeded_workspace.id}/members/{seeded_workspace.member_id}",
        json={"role": "owner"},
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert r.status_code == 403
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/test_workspaces.py -v`
Expected: FAIL with 404 on the routes.

- [ ] **Step 3: Implement workspaces and invites**

Creating a workspace inserts the owner membership in the same transaction. Invite tokens are 32 random bytes, stored as SHA-256 hashes, single use and expiring after 7 days. Accepting an invite creates the membership and marks the invite used. MVP returns the invite link from the API for the UI to copy; email delivery is P1. Role changes: only owner/admin may change roles; nobody may set `owner` through this endpoint; the last owner cannot be removed. The response for a workspace the caller cannot see is 404, not 403.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_workspaces.py -v`
Expected: PASS for create, invite, accept, expiry, duplicate membership and role-escalation cases.

- [ ] **Step 5: Commit**

```bash
git add backend/app/models/membership.py backend/app/models/invite.py backend/app/schemas/workspace.py backend/app/services/workspaces.py backend/app/api/routes/workspaces.py backend/tests/test_workspaces.py
git commit -m "feat: add workspaces, roles and invites"
```

---

### Task 6: Channels and Restricted Access

**Files:**
- Create: `backend/app/schemas/channel.py`, `backend/app/services/channels.py`, `backend/app/api/routes/channels.py`
- Create: `backend/tests/test_channels.py`
- Modify: `backend/app/models/channel.py`, `backend/app/main.py`

**Interfaces:**
- Consumes: `require_workspace_role`, `get_session`, `set_request_context`.
- Produces: `POST/GET /workspaces/{id}/channels`; `PATCH /channels/{id}`; `visible_channel_ids(session, workspace_id, user_id) -> set[UUID]`; `assert_channel_access(session, channel_id, user_id) -> Channel`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_channels.py
async def test_restricted_channel_is_invisible_to_non_member(client, restricted_channel, outsider_in_workspace_token):
    r = await client.get(f"/workspaces/{restricted_channel.workspace_id}/channels",
                         headers={"Authorization": f"Bearer {outsider_in_workspace_token}"})
    assert restricted_channel.id not in {c["id"] for c in r.json()}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && pytest tests/test_channels.py::test_restricted_channel_is_invisible_to_non_member -v`
Expected: FAIL because the channel routes do not exist.

- [ ] **Step 3: Implement channels**

Public channels are visible to every workspace member. Restricted channels are visible only to `channel_members`; admins manage that membership. Archived channels remain readable for history but reject new messages. `visible_channel_ids` is the single source used by channel lists, message history, WebSocket subscriptions and later retrieval scopes.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_channels.py -v`
Expected: PASS for list filtering, direct GET 404, archive read-only and membership add/remove.

- [ ] **Step 5: Commit**

```bash
git add backend/app/schemas/channel.py backend/app/services/channels.py backend/app/api/routes/channels.py backend/tests/test_channels.py
git commit -m "feat: add channels and restricted visibility"
```

---

### Task 7: Messages, Idempotency and Secret Redaction

**Files:**
- Create: `backend/app/models/message.py`, `backend/app/schemas/message.py`, `backend/app/services/redaction.py`, `backend/app/services/messages.py`, `backend/app/api/routes/messages.py`
- Create: `backend/tests/test_messages.py`, `backend/tests/test_redaction.py`, `backend/tests/fixtures/secrets.txt`
- Modify: `backend/app/main.py`, migration `0004_messages.py`

**Interfaces:**
- Consumes: `assert_channel_access`, `get_current_user`.
- Produces: `POST /channels/{id}/messages`; `GET /channels/{id}/messages?after={uuid}&limit=50`; `PATCH/DELETE /messages/{id}`; `redact_secrets(text: str) -> RedactionResult` with `.text` and `.hits: list[str]` (pattern names only, never matched values); `post_message(...) -> Message`; `messages` columns include `client_id`, `author_type`, `citations`, `status` (`streaming|complete|failed`), `edited_at`, `deleted_at`.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_messages.py
async def test_same_client_id_creates_one_message(client, member_token, channel):
    body = {"client_id": "3f1c9e2a-6f1f-4a8e-9a0e-1f2c3d4e5f60", "body": "hello"}
    headers = {"Authorization": f"Bearer {member_token}"}
    first = await client.post(f"/channels/{channel.id}/messages", json=body, headers=headers)
    second = await client.post(f"/channels/{channel.id}/messages", json=body, headers=headers)
    assert first.json()["id"] == second.json()["id"]

async def test_github_token_is_redacted_before_storage(client, member_token, channel):
    raw = "token ghp_" + "a" * 36
    r = await client.post(f"/channels/{channel.id}/messages", json={"client_id": "c1", "body": raw},
                          headers={"Authorization": f"Bearer {member_token}"})
    assert "ghp_" not in r.json()["body"]
    assert "[REDACTED:github_token]" in r.json()["body"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/test_messages.py tests/test_redaction.py -v`
Expected: FAIL with 404.

- [ ] **Step 3: Implement messages and redaction**

`messages` has `client_id`, unique per `(channel_id, author_id, client_id)`. Redaction runs on every inbound body before storage and returns pattern names only. Cover GitHub, Google, AWS, OpenAI-style keys, bearer tokens, PEM private keys and generic high-entropy strings (Shannon ≥ 4.0, length ≥ 20). Deletes are soft (`deleted_at`); edit and delete are author-only. History is cursor-based on `(created_at, id)` and caps at 50 rows.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_messages.py tests/test_redaction.py -v`
Expected: PASS, including all fixtures in `secrets.txt` redacted.

- [ ] **Step 5: Commit**

```bash
git add backend/app/models/message.py backend/app/schemas/message.py backend/app/services/redaction.py backend/app/services/messages.py backend/app/api/routes/messages.py backend/tests backend/alembic
git commit -m "feat: add messages with idempotency and secret redaction"
```

---

### Task 8: WebSocket Delivery and Backfill

**Files:**
- Create: `backend/app/core/redis.py`, `backend/app/services/events.py`, `backend/app/api/ws.py`
- Create: `backend/tests/test_ws.py`
- Modify: `backend/app/main.py`, `backend/app/api/routes/messages.py`

**Interfaces:**
- Consumes: `decode_access_token`, `visible_channel_ids`, `set_request_context`.
- Produces: `WS /ws`; first client frame `{"type":"auth","token":"{jwt}"}`, server replies `{"type":"ready"}` or closes 4401; `get_redis() -> Redis`; `publish_event(workspace_id: UUID, scope_type: Literal["channel", "private"], scope_id: UUID, event: dict) -> None`; `channel_key(workspace_id, channel_id) -> str`; `private_key(workspace_id, conversation_id) -> str`; events `message.created`, `message.delta`, `message.completed`, `message.updated`, `message.deleted`, `agent.error`, `typing`, `read.ack`.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_ws.py
async def test_message_reaches_both_subscribers(client, two_ws_clients, channel, member_token):
    _, b = two_ws_clients
    await client.post(f"/channels/{channel.id}/messages",
                      json={"client_id": "ws-1", "body": "hi"},
                      headers={"Authorization": f"Bearer {member_token}"})
    event = await b.receive_json()
    assert event["type"] == "message.created"
    assert event["body"] == "hi"

async def test_reconnect_backfills_after_last_seen_id(...):
    ...
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/test_ws.py -v`
Expected: FAIL because `/ws` does not exist.

- [ ] **Step 3: Implement delivery**

On connect, the client sends an auth frame with the JWT (never a query string, so tokens stay out of access logs). The server validates it, loads the user's visible channels and own private conversations, subscribes to one Redis channel per scope (`ws:{workspace_id}:ch:{channel_id}` or `ws:{workspace_id}:pc:{conversation_id}`) and sends `ready`. Writes go to PostgreSQL first; after commit the API publishes the event. The socket is delivery only, never the source of truth. Membership and channel-visibility changes publish a control event so live sockets resubscribe. A restarted API instance rebuilds subscriptions on reconnect. Publish failures are logged and never roll back the database write.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_ws.py -v`
Expected: PASS for fan-out, restricted-channel exclusion, invalid token 4401 and duplicate `client_id` single event.

- [ ] **Step 5: Commit**

```bash
git add backend/app/core/redis.py backend/app/services/events.py backend/app/api/ws.py backend/tests/test_ws.py
git commit -m "feat: add realtime websocket delivery"
```

---

### Task 9: Frontend Shell, Auth and Workspace UI

**Files:**
- Create: `frontend/package.json`, `frontend/next.config.ts`, `frontend/tsconfig.json`, `frontend/app/layout.tsx`, `frontend/app/(auth)/login/page.tsx`, `frontend/app/(auth)/signup/page.tsx`, `frontend/app/(app)/layout.tsx`, `frontend/app/(app)/workspaces/page.tsx`
- Create: `frontend/lib/api.ts`, `frontend/lib/auth.ts`, `frontend/components/workspace/WorkspaceSwitcher.tsx`, `frontend/tests/e2e/auth-workspace.spec.ts`
- Modify: `frontend/README.md`

**Interfaces:**
- Consumes: `POST /auth/signup`, `POST /auth/login`, `POST /auth/refresh`, `GET /auth/me`, `POST /workspaces`, `POST/GET /workspaces/{id}/channels`.
- Produces: `apiFetch<T>(path, init) -> Promise<T>` that attaches the in-memory access token and retries once after `/auth/refresh`; `useAuth()` store; protected app layout that redirects unauthenticated users to `/login`.

- [ ] **Step 1: Write the failing e2e test**

```ts
// frontend/tests/e2e/auth-workspace.spec.ts
test("signup, create workspace, see empty channel list", async ({ page }) => {
  await page.goto("/signup");
  await page.fill("[name=email]", `e2e-${Date.now()}@example.com`);
  await page.fill("[name=password]", "correct-horse-9");
  await page.click("button[type=submit]");
  await page.click("text=Create workspace");
  await page.fill("[name=name]", "E2E Team");
  await page.click("text=Create");
  await expect(page.getByText("No channels yet")).toBeVisible();
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && pnpm playwright test tests/e2e/auth-workspace.spec.ts`
Expected: FAIL because the app does not exist.

- [ ] **Step 3: Implement the shell**

Use the App Router, strict TypeScript and Tailwind. Access token lives in memory only; on page load the app calls `/auth/refresh` (cookie) to restore the session. The workspace page lists the user's workspaces, lets an owner create one and create the first channel, and offers a "Copy invite link" action that calls `POST /workspaces/{id}/invites`. Keep server state in TanStack Query; no Redux. Every form surfaces API error messages inline.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd frontend && pnpm lint && pnpm playwright test tests/e2e/auth-workspace.spec.ts`
Expected: PASS against the compose stack.

- [ ] **Step 5: Commit**

```bash
git add frontend
git commit -m "feat: add frontend shell, auth and workspace UI"
```

---

### Task 10: Chat UI and Streaming Renderer

**Files:**
- Create: `frontend/app/(app)/w/[workspaceId]/ch/[channelId]/page.tsx`, `frontend/components/chat/MessageList.tsx`, `frontend/components/chat/Composer.tsx`, `frontend/components/chat/Markdown.tsx`, `frontend/components/chat/Citations.tsx`, `frontend/lib/ws.ts`
- Create: `frontend/tests/e2e/chat.spec.ts`
- Modify: `frontend/lib/api.ts`

**Interfaces:**
- Consumes: `WS /ws` (auth frame first), `GET/POST /channels/{id}/messages`, `message.*` events.
- Produces: `useScopeSocket(workspaceId, scopeType, scopeId, lastSeenId)` hook that sends the auth frame and re-subscribes on reconnect; `useChannelSocket` wrapper; `MessageList` renders markdown, code blocks and citation chips; `Composer` sends with a UUID `client_id` and disables while offline.

- [ ] **Step 1: Write the failing e2e test**

```ts
// frontend/tests/e2e/chat.spec.ts
test("two members see the same message and reconnects backfill", async ({ browser }) => {
  const [contextA, contextB] = await Promise.all([browser.newContext(), browser.newContext()]);
  const [pageA, pageB] = await Promise.all([contextA.newPage(), contextB.newPage()]);
  // sign in both, open the same channel
  await pageA.fill("[name=message]", "hello team");
  await pageA.keyboard.press("Enter");
  await expect(pageB.getByText("hello team")).toBeVisible();
  await pageB.evaluate(() => window.dispatchEvent(new Event("offline")));
  // send a message while B is offline, then restore
  await pageA.fill("[name=message]", "missed one");
  await pageA.keyboard.press("Enter");
  await pageB.evaluate(() => window.dispatchEvent(new Event("online")));
  await expect(pageB.getByText("missed one")).toBeVisible();
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && pnpm playwright test tests/e2e/chat.spec.ts`
Expected: FAIL because the chat route does not exist.

- [ ] **Step 3: Implement the chat UI**

Optimistic send keyed by `client_id`, replaced by the server message on `message.created`. On reconnect, fetch `?after={lastSeenId}` and merge by id. Render markdown with `react-markdown` + `remark-gfm`; escape raw HTML. Streaming agent messages append `message.delta` chunks to a temporary bubble and replace it on `message.completed`; on `agent.error` show the readable reason and a retry button. Citation chips link to the source message or GitHub ref.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd frontend && pnpm playwright test tests/e2e/chat.spec.ts`
Expected: PASS, including offline backfill and duplicate suppression.

- [ ] **Step 5: Commit**

```bash
git add frontend/app frontend/components frontend/lib frontend/tests
git commit -m "feat: add realtime chat UI"
```

---

### Task 11: Provider Key Storage

**Files:**
- Create: `backend/app/models/provider_key.py`, `backend/app/services/key_vault.py`, `backend/app/schemas/keys.py`, `backend/app/api/routes/keys.py`
- Create: `backend/tests/test_keys.py`
- Modify: `backend/app/main.py`, migration `0005_provider_keys.py`, `.env.example`

**Interfaces:**
- Consumes: `get_current_user`, `get_session`.
- Produces: `POST/GET/DELETE /me/keys`; `encrypt_key(plaintext: str) -> EncryptedKey(ciphertext: bytes, key_version: int)`; `decrypt_key(ciphertext: bytes, key_version: int) -> str`; `mask_key(plaintext: str) -> str` (`••••abcd`); `validate_key(provider, plaintext) -> bool` (one cheap provider call).

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_keys.py
async def test_key_is_masked_and_never_returned(client, member_token):
    r = await client.post("/me/keys", json={"provider": "gemini", "key": "AIza" + "x" * 35, "tier": "free"},
                          headers={"Authorization": f"Bearer {member_token}"})
    assert r.status_code == 201
    assert r.json()["masked"] == "••••" + "x" * 4
    assert "AIza" not in json.dumps(r.json())
    listed = await client.get("/me/keys", headers={"Authorization": f"Bearer {member_token}"})
    assert "AIza" not in json.dumps(listed.json())

async def test_key_is_absent_from_logs(client, caplog, member_token):
    ...
    assert plaintext not in caplog.text
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/test_keys.py -v`
Expected: FAIL with 404.

- [ ] **Step 3: Implement envelope encryption**

Use AES-256-GCM with a per-key data key wrapped by the KEK. In dev the KEK comes from `KEK_MASTER_KEY`; in production the same interface calls Cloud KMS. Store `ciphertext`, `key_version`, `last4`, `provider`, `tier`, `owner_type`, `owner_id`. Decryption is only exposed by `key_vault`; the API layer never imports the decrypt function. Add a log filter that drops values matching key patterns. The RLS policy allows `owner_type='user' AND owner_id = current_setting('app.user_id')` or `owner_type='workspace' AND workspace_id = current_setting('app.workspace_id')`. Validate a new key with a one-token test call before saving; on validation failure return 422 and store nothing.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_keys.py -v`
Expected: PASS for create/list/delete, masked output, log scan, wrong-owner 404 and validation failure.

- [ ] **Step 5: Commit**

```bash
git add backend/app/models/provider_key.py backend/app/services/key_vault.py backend/app/schemas/keys.py backend/app/api/routes/keys.py backend/tests/test_keys.py backend/alembic
git commit -m "feat: add encrypted provider key storage"
```

---

### Task 12: Provider Adapters, Retries and Fallback

**Files:**
- Create: `backend/app/services/providers/base.py`, `gemini.py`, `groq.py`, `registry.py`, `backend/app/services/rate_limit.py`
- Create: `backend/tests/test_providers.py`
- Modify: `backend/app/core/config.py`, `.env.example`

**Interfaces:**
- Consumes: `decrypt_key`, `Settings.gemini_base_url`, `Settings.groq_base_url`.
- Produces: `ChatMessage(role: Literal["system", "user", "assistant"], content: str)`; `TextDelta(text: str, provider: str)`; `NoProviderKeyError`; `class LLMProvider(Protocol)` with `generate(messages: list[ChatMessage], *, stream) -> AsyncIterator[TextDelta]`, `embed(texts) -> list[list[float]]`, `capabilities() -> ProviderCapabilities`, `classify_error(exc) -> ProviderErrorKind`; `ProviderRegistry.for_key(provider_key: ProviderKey) -> LLMProvider`; `generate_with_fallback(messages: list[ChatMessage], keys: list[ProviderKey], *, stream: bool = True) -> AsyncIterator[TextDelta]`.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_providers.py
async def test_429_falls_back_to_next_key(respx_mock, two_keys):
    respx_mock.post(GEMINI_URL).mock(return_value=httpx.Response(429))
    respx_mock.post(GROQ_URL).mock(return_value=httpx.Response(200, text="data: ok\n\n"))
    chunks = [c async for c in generate_with_fallback(messages=[ChatMessage(role="user", content="q")], keys=two_keys)]
    assert "".join(c.text for c in chunks) == "ok"

async def test_no_key_raises_actionable_error(no_keys):
    with pytest.raises(NoProviderKeyError, match="Add a Gemini or Groq key"):
        ...
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/test_providers.py -v`
Expected: FAIL because the provider module does not exist.

- [ ] **Step 3: Implement the provider layer**

Normalise streaming SSE for both providers into `TextDelta(text, provider)`. Error classes: `rate_limited`, `auth_failed`, `quota_exhausted`, `transient`, `fatal`. Retries use exponential backoff with jitter (max 3) only for `rate_limited` and `transient`. Fallback order is asker's other provider, then workspace key (when present). A Redis token bucket per key slows requests before the provider hard limit. Embeddings call Gemini; Groq is generation-only unless its docs confirm an embeddings endpoint (verify). Tests use `respx`; no live provider calls.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_providers.py -v`
Expected: PASS for streaming, 401 no retry, 429 retry then fallback, quota exhaustion and token-bucket delay.

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/providers backend/app/services/rate_limit.py backend/tests/test_providers.py
git commit -m "feat: add provider adapters with retry and fallback"
```

---

### Task 13: Memory Index and Permissioned Retrieval

**Files:**
- Create: `backend/app/models/memory.py`, `backend/app/services/embeddings.py`, `backend/app/services/memory.py`, `backend/app/services/chunking.py`
- Create: `backend/tests/test_memory.py`, `backend/tests/test_retrieval_permissions.py`
- Modify: `backend/app/main.py`, migration `0006_memory.py`, `.env.example`

**Interfaces:**
- Consumes: `ProviderRegistry`, `visible_channel_ids`.
- Produces: `MemoryChunk(content: str, repo_ref: dict | None = None)`; `index_memory(chunks: list[MemoryChunk], *, workspace_id, scope_type, scope_id, source_type, source_id, author_id) -> list[UUID]`; `search_memory(session, *, workspace_id, user_id, query: str, limit: int = 10) -> list[MemoryHit]`; `MemoryHit(id, content, source_type, source_id, scope_type, scope_id, repo_ref, score)`; tables `memory_items`, indexes `memory_embedding_idx`, `memory_tsv_idx`.

- [ ] **Step 1: Write the failing permission test**

```python
# backend/tests/test_retrieval_permissions.py
async def test_private_and_other_channel_items_are_never_returned(session, seeded_memory, asker):
    hits = await search_memory(session, workspace_id=asker.workspace_id, user_id=asker.id,
                               query="why redis", limit=10)
    assert {h.scope_id for h in hits} <= asker.allowed_scope_ids
    assert "private-secret" not in {h.content for h in hits}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/test_memory.py tests/test_retrieval_permissions.py -v`
Expected: FAIL because the table and service do not exist.

- [ ] **Step 3: Implement memory and hybrid search**

`memory_items` columns: `id`, `workspace_id`, `source_type`, `source_id`, `scope_type` (`user|channel|workspace`), `scope_id`, `author_id`, `content`, `embedding vector(768)`, `tsv tsvector`, `repo_ref`, `embedding_model`, `created_at`. Insert `tsv` with a trigger. Search filters scopes inside SQL before ranking:

```sql
WHERE workspace_id = :ws
  AND embedding_model = :model
  AND (
    (scope_type = 'user' AND scope_id = :me)
    OR (scope_type = 'channel' AND scope_id = ANY(:my_channels))
    OR scope_type = 'workspace'
  )
```

Rank with reciprocal rank fusion over vector (`embedding <=> :q`) and keyword (`ts_rank_cd(tsv, websearch_to_tsquery('english', :q))`) results. RLS adds the workspace guard. Chunking: chat windows of 300–500 tokens with 50-token overlap; code by symbol where a parser exists, otherwise 800 characters with 100 overlap; keep `path` and line range in `repo_ref`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_memory.py tests/test_retrieval_permissions.py -v`
Expected: PASS for scope filtering, cross-workspace RLS, keyword-only match, vector-only match, model pinning and top-k ordering.

- [ ] **Step 5: Commit**

```bash
git add backend/app/models/memory.py backend/app/services/embeddings.py backend/app/services/memory.py backend/app/services/chunking.py backend/tests/test_memory.py backend/tests/test_retrieval_permissions.py backend/alembic
git commit -m "feat: add permissioned memory and hybrid retrieval"
```

---

### Task 14: Agent Pipeline, Streaming and Citations

**Files:**
- Create: `backend/app/services/agent.py`, `backend/app/services/prompt.py`, `backend/app/services/citations.py`, `backend/app/workers/agent.py`, `backend/app/workers/queue.py`, `backend/app/models/usage.py`
- Create: `backend/tests/test_agent.py`, `backend/tests/test_agent_injection.py`
- Modify: `backend/app/api/routes/messages.py`, migration `0007_usage.py`

**Interfaces:**
- Consumes: `publish_event`, `search_memory`, `ProviderRegistry`, `generate_with_fallback`, `decrypt_key`.
- Produces: `Citation(id: str, source_type: str, source_id: str, label: str)`; `AgentJob(workspace_id: UUID, scope_type: Literal["channel", "private"], scope_id: UUID, message_id: UUID, asker_id: UUID)`; `enqueue_agent_job(workspace_id, scope_type, scope_id, message_id) -> None`; `run_agent_job(job: AgentJob) -> None`; `build_prompt(question: str, hits: list[MemoryHit], recent: list[Message]) -> list[ChatMessage]`; `validate_citations(text: str, allowed: set[str]) -> tuple[str, list[Citation]]`; `usage_records` table.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_agent.py
async def test_prompt_contains_only_permitted_sources(fake_provider, seeded_memory, asker):
    await run_agent_job(AgentJob(workspace_id=asker.workspace_id, scope_type="channel", scope_id=asker.channel_id,
                                 message_id=asker.mention_id, asker_id=asker.id))
    prompt = fake_provider.last_messages
    assert "private-secret" not in json.dumps(prompt)
    assert "restricted-secret" not in json.dumps(prompt)

async def test_unknown_citation_ids_are_dropped():
    text, citations = validate_citations("Answer [S1] only [S99].", allowed={"S1"})
    assert text == "Answer [S1] only."
    assert [c.id for c in citations] == ["S1"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/test_agent.py tests/test_agent_injection.py -v`
Expected: FAIL because the agent service does not exist.

- [ ] **Step 3: Implement the pipeline**

Order: resolve asker → select provider key (asker first, then workspace) → build allowed scopes → search memory → assemble prompt → stream → validate citations → persist final message + citations → write `usage_records`. `usage_records` is workspace-scoped and covered by the same RLS policy. System rules require untrusted data blocks, "answer from sources when possible", and "say when sources do not cover it". Wrapped sources carry ids `[S1]…[Sn]`. The agent has no tools. On provider failure, publish `agent.error` to the same scope with the classified reason; keep the partial text only if the user can retry. Create the agent message row with `status=streaming`, update to `complete` or `failed` exactly once. `enqueue_agent_job` derives `asker_id` from the triggering message author before building `AgentJob`; `scope_type` selects the channel or private-conversation event key.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_agent.py tests/test_agent_injection.py -v`
Expected: PASS, including the poisoned README/chat red-team set not changing system rules, and rate-limit fallback producing a reply.

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/agent.py backend/app/services/prompt.py backend/app/services/citations.py backend/app/workers backend/app/models/usage.py backend/tests/test_agent.py backend/tests/test_agent_injection.py backend/alembic
git commit -m "feat: add streaming agent pipeline with validated citations"
```

---

### Task 15: Private Chat and Private-to-Shared Flow

**Files:**
- Create: `backend/app/models/private_chat.py`, `backend/app/schemas/private_chat.py`, `backend/app/services/private_chat.py`, `backend/app/services/shares.py`, `backend/app/api/routes/private_chat.py`, `backend/app/api/routes/shares.py`
- Create: `frontend/app/(app)/w/[workspaceId]/private/[conversationId]/page.tsx`, `frontend/components/chat/ShareDialog.tsx`
- Create: `backend/tests/test_private_chat.py`, `backend/tests/test_shares.py`
- Modify: `backend/app/workers/agent.py`, migration `0008_private_chat.py`

**Interfaces:**
- Consumes: `run_agent_job`, `index_memory`, `redact_secrets`, `publish_event`.
- Produces: `POST/GET /workspaces/{id}/private-conversations`; `POST /private-conversations/{id}/messages`; `POST /private-conversations/{id}/share`; `DELETE /shares/{id}`; `share_conversation(conversation_id, message_ids, target_scope_type, target_scope_id, shared_by) -> Share`; `unshare(share_id) -> None`; `Share(id: UUID, source_conversation_id: UUID, target_scope_type: str, target_scope_id: UUID)`; `shares` table.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_private_chat.py
async def test_private_message_is_not_indexed(client, member, conversation):
    await client.post(f"/private-conversations/{conversation.id}/messages",
                      json={"body": "secret plan"}, headers=member.headers)
    hits = await search_memory(member.session, workspace_id=member.workspace_id,
                               user_id=member.id, query="secret plan")
    assert hits == []

# backend/tests/test_shares.py
async def test_share_indexes_with_target_scope_and_unshare_removes(client, member, conversation):
    share = await client.post(f"/private-conversations/{conversation.id}/share",
                              json={"message_ids": [conversation.message_id], "target_scope_type": "channel",
                                    "target_scope_id": str(conversation.channel_id)}, headers=member.headers)
    assert share.status_code == 201
    assert await search_memory(member.session, workspace_id=member.workspace_id, user_id=member.id,
                               query="secret plan") != []
    await client.delete(f"/shares/{share.json()['id']}", headers=member.headers)
    assert await search_memory(member.session, workspace_id=member.workspace_id, user_id=member.id,
                               query="secret plan") == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/test_private_chat.py tests/test_shares.py -v`
Expected: FAIL with 404.

- [ ] **Step 3: Implement private chat and sharing**

Private conversations are scoped to `(workspace_id, user_id)` and never indexed. Every message in a private conversation calls `enqueue_agent_job(workspace_id, "private", conversation_id, message_id)`, and stream events go through `publish_event(workspace_id, "private", conversation_id, ...)`; retrieval scopes are limited to `user` plus workspace and no channel scopes. Sharing: UI preview → re-run redaction → copy selected messages into the target channel (or workspace memory) → write `shares` → index with the target scope. Unshare deletes the copied messages and their `memory_items` in one transaction. Deleting a conversation or workspace cascades to messages, shares and memory. Copy, never link, so unsharing cannot affect the original private chat.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_private_chat.py tests/test_shares.py -v`
Expected: PASS for privacy-before-share, share/index/unshare, redaction preview, and deletion cascade.

- [ ] **Step 5: Commit**

```bash
git add backend/app/models/private_chat.py backend/app/schemas/private_chat.py backend/app/services/private_chat.py backend/app/services/shares.py backend/app/api/routes/private_chat.py backend/app/api/routes/shares.py frontend backend/tests backend/alembic
git commit -m "feat: add private chat and private-to-shared flow"
```

---

### Task 16: GitHub App, Indexing and Webhooks

**Files:**
- Create: `backend/app/models/repository.py`, `backend/app/services/github_app.py`, `backend/app/services/github_indexer.py`, `backend/app/api/routes/github.py`, `backend/app/workers/indexer.py`
- Create: `frontend/components/workspace/GitHubConnect.tsx`
- Create: `backend/tests/test_github_app.py`, `backend/tests/test_indexer.py`
- Modify: migration `0009_repositories.py`, `.env.example`, `backend/app/main.py`

**Interfaces:**
- Consumes: `index_memory`, `chunking`, `redact_secrets`, queue.
- Produces: `GET /workspaces/{id}/github/install-url`; `GET /github/callback?installation_id=&state=`; `GET /workspaces/{id}/repositories`; `POST /github/webhooks`; `verify_webhook(body: bytes, signature: str, secret: str) -> bool`; `index_repository(repository_id: UUID) -> None`; `handle_webhook(event: str, payload: dict) -> None`; tables `repositories`, `repo_documents`.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_github_app.py
async def test_unsigned_webhook_is_rejected(client, github_webhook_body):
    r = await client.post("/github/webhooks", content=github_webhook_body,
                          headers={"X-GitHub-Event": "push", "X-Hub-Signature-256": "sha256=bad"})
    assert r.status_code == 401

# backend/tests/test_indexer.py
async def test_env_file_is_never_indexed(indexer, repo_with_env):
    await index_repository(repo_with_env.id)
    paths = await repo_with_env.indexed_paths()
    assert ".env" not in paths and ".env.local" not in paths
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/test_github_app.py tests/test_indexer.py -v`
Expected: FAIL with 404.

- [ ] **Step 3: Implement the GitHub integration**

Install flow stores the installation id per workspace, lists only admin-selected repositories, and queues a full index. Both `repositories` and `repo_documents` are workspace-scoped and RLS-protected, and repo content becomes `memory_items` with `scope_type='workspace'`. App JWT is signed with the app private key and exchanged for a short-lived installation token. Required permissions: contents read, metadata read, pull requests read, issues read; no write. Full index walks the default branch, issues, PRs and recent commits; incremental index triggers on `push`, `pull_request` and `issues`, re-indexing changed `content_hash` rows. Exclusions: `.gitignore` patterns, workspace ignore list, and defaults (`.env*`, `*.pem`, `*.key`, `id_rsa*`, lock files, `node_modules/`, build output, binaries, files > 1 MB). Run redaction before storage. Verify `X-Hub-Signature-256` and drop events for unlinked installations.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_github_app.py tests/test_indexer.py -v`
Expected: PASS for signature reject, install linking, exclusion list, incremental push and unlinked installation drop.

- [ ] **Step 5: Commit**

```bash
git add backend/app/models/repository.py backend/app/services/github_app.py backend/app/services/github_indexer.py backend/app/api/routes/github.py backend/app/workers/indexer.py frontend/components/workspace/GitHubConnect.tsx backend/tests backend/alembic
git commit -m "feat: add GitHub App indexing and webhooks"
```

---

### Task 17: PR Review Pipeline

**Files:**
- Create: `backend/app/services/pr_review.py`, `backend/tests/test_pr_review.py`
- Create: `frontend/components/github/ReviewPullDialog.tsx`
- Modify: `backend/app/services/agent.py`, `backend/app/api/routes/github.py`

**Interfaces:**
- Consumes: `index_repository`, `search_memory`, `generate_with_fallback`.
- Produces: `POST /repositories/{id}/pulls/{number}/review` with body `{"channel_id": UUID}`; `review_pr(repository_id, pr_number, asker_id, channel_id) -> AsyncIterator[TextDelta]`; `summarize_diff(diff: str, max_chars: int = 60_000) -> str`.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_pr_review.py
async def test_large_diff_is_summarized_before_generation(fake_provider, large_diff_repo):
    await consume(review_pr(large_diff_repo.id, 42, large_diff_repo.asker_id, large_diff_repo.channel_id))
    assert fake_provider.max_prompt_chars <= 60_000
    assert all(method == "GET" for method, _ in fake_provider.called_endpoints)

async def test_review_uses_team_memory_linked_to_changed_files(...):
    ...
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && pytest tests/test_pr_review.py -v`
Expected: FAIL because the service does not exist.

- [ ] **Step 3: Implement PR review**

Fetch the PR metadata and diff read-only, map changed files to indexed `repo_documents`, retrieve memory linked to those paths or PR number, and summarise the diff file by file before the final review. Reuse the agent streaming and citation validation. If the diff cannot fit even after summarisation, review the highest-risk files first and state the coverage limit in the answer. The review is posted as an agent message in the requesting channel, not as a GitHub review. The `ReviewPullDialog` lists open PRs for a connected repo and streams the review into the channel.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && pytest tests/test_pr_review.py -v`
Expected: PASS, including the large-diff limit, read-only endpoint assertion and linked-memory citation.

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/pr_review.py backend/app/services/agent.py backend/app/api/routes/github.py backend/tests/test_pr_review.py
git commit -m "feat: add read-only PR review pipeline"
```

---

### Task 18: CI/CD, Deployment and Beta Gate

**Files:**
- Create: `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.prod.yml`, `scripts/smoke_test.py`
- Create: `docs/runbooks/deploy.md`, `docs/runbooks/backup-restore.md`
- Modify: `.github/workflows/ci.yml`, `Makefile`, `README.md`

**Interfaces:**
- Consumes: every prior task.
- Produces: `make verify` (lint + unit + permission suite + frontend e2e); CI jobs `backend`, `frontend`, `permissions`, `build`; a staging deploy and a documented restore drill.

- [ ] **Step 1: Write the failing smoke test**

```python
# scripts/smoke_test.py
import argparse, sys, httpx

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    args = parser.parse_args()
    response = httpx.get(f"{args.base_url}/health", timeout=10)
    return 0 if response.json() == {"status": "ok"} else 1

if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/smoke_test.py --base-url http://localhost:8000`
Expected: connection refused or non-200 until the compose health check and image entrypoints are wired.

- [ ] **Step 3: Implement CI and deployment**

CI on every PR: `ruff`, `pytest`, the permission/leak suite (release blocker, never skipped), `pnpm lint`, Playwright against compose, then build both images. Migrations run as a separate release step before the API rolls. Production compose uses managed PostgreSQL (pgvector verified) and Redis, separate staging and production, daily backups with a tested restore. Logs are structured with request/workspace/user ids and a scrubbing filter; metrics cover time-to-first-token, provider errors, rate limits, queue depth and retrieval hit rate.

- [ ] **Step 4: Verify the gate**

Run: `make verify`
Expected: PASS. Beta does not start until the permission/leak suite is green and the restore drill has been completed.

- [ ] **Step 5: Commit**

```bash
git add backend/Dockerfile frontend/Dockerfile docker-compose.prod.yml scripts docs/runbooks .github/workflows/ci.yml Makefile README.md
git commit -m "chore: add CI, deployment and beta gate"
```

---

## Post-MVP Backlog (Do Not Build in This Plan)

P1: workspace settings and admin controls (F4), reactions/edit/unread (F10), commit/PR linkage (F14), workspace search UI (F18), decision log (F19), workspace-level keys (F24), usage dashboard (F26), notifications, email delivery for invites.

P2: onboarding summaries (F20), history import, mobile apps, SSO, audit exports, platform-paid inference.

Each becomes its own plan after the P0 beta when real usage data exists.

## Verification Gates

| Gate | Command | Blocks |
|---|---|---|
| Lint | `make lint` | Merge |
| Backend tests | `make test` | Merge |
| Permission/leak suite | `make test-permissions` | Merge and beta |
| Frontend e2e | `make test-e2e` | Merge |
| Injection red team | `pytest tests/test_agent_injection.py` | Merge |
| Backup restore drill | `docs/runbooks/backup-restore.md` | Beta |
| Smoke test | `python scripts/smoke_test.py` | Deploy |

## Open Questions Still Needing an Owner

These do not block Tasks 1–2, but each has a deadline.

| Question | Default in this plan | Decide before | Owner |
|---|---|---|---|
| FastAPI or NestJS | FastAPI | Task 1 | Engineering lead |
| Whose key answers a shared question | Asker, then workspace | Task 14 | Product |
| Agent on mention only or proactive decision log | Mention only | Task 14 | Product |
| Product name and branding | Recolly | Task 9 | Founders |
| Groq embeddings and free-tier terms | Generation only; verify | Task 12 | Engineering |
| Gemini free-tier data use and EEA/UK terms | Warn on free keys; verify | Beta | Product + legal |
| pgvector filtered HNSW recall | Test with real scopes | Task 13 | Engineering |
| Secret scanner rule coverage | Regex + entropy; extend later | Task 7 | Engineering |
| RLS, single `memory_items`, chunk sizes, ignore list | As written | Task 13 | Team sign-off |

## Milestones

| Phase | Weeks | Tasks | Exit criteria |
|---|---|---|---|
| 0. Validation | 1–2 | Interviews only | 5–10 teams confirm the memory pain |
| 1. Core chat | 3–6 | 1–10 | A team can sign up, create a workspace, chat in real time, and get an agent reply with a member key |
| 2. Repo and memory | 7–10 | 11–14, 16 | Agent answers with permissioned citations from chats and an indexed repo |
| 3. Sharing and polish | 11–13 | 15, 17–18 | Private-to-shared flow, PR review, CI/CD, permission suite green |
| 4. Closed beta | 14–18 | — | 10 teams, metrics from PRD section 9, no cross-workspace leaks |
