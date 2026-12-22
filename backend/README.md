# Recolly — Backend

FastAPI API, WebSocket service, RQ worker and PostgreSQL/pgvector data layer for
Recolly.

## Requirements

- Python 3.12
- Docker + Docker Compose for local PostgreSQL 16 (pgvector) and Redis 7
- `make` (optional; commands are listed inline below)

## Local setup

From the repository root:

```bash
cp .env.example .env
make up
make install
make migrate
make dev
```

`make up` starts PostgreSQL on `localhost:5433` (database/user/password
`recolly`) and Redis on `localhost:6380`. The schema-owner URL is
`DATABASE_URL`; runtime API requests connect as the non-owner `recolly_app` role
via `APP_DATABASE_URL`, so PostgreSQL RLS is always enforced.

Without Docker, point `DATABASE_URL`, `APP_DATABASE_URL` and `REDIS_URL` at your
own PostgreSQL 16 + pgvector and Redis instances, then run:

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload --port 8000
```

Initialize new databases with `docker/postgres/init.sql` (or an equivalent
managed-provider script) so the `vector` extension, `recolly_app` role and
grants/default privileges exist before migrations.

## Configuration

All settings are Pydantic settings read from the environment and `.env` files
(`backend/.env` or repository-root `.env`). See `.env.example` for local values
and `.env.production.example` for production placeholders. Important settings:

- `DATABASE_URL` — schema-owner migration/bootstrap connection.
- `APP_DATABASE_URL` — non-owner runtime connection (subject to RLS).
- `REDIS_URL` — caching, rate limits, WebSocket fan-out and RQ jobs.
- `JWT_SECRET`, `ACCESS_TOKEN_MINUTES`, `REFRESH_TOKEN_DAYS`,
  `FRONTEND_ORIGIN`, `COOKIE_SECURE`.
- `KEK_MASTER_KEY` — base64 32-byte master key for the provider-key vault.
- `GEMINI_*`, `GROQ_*`, `EMBEDDING_DIM` — provider endpoints/models
  (`GROQ_TRANSCRIBE_MODEL` writes out voice notes; Gemini uses its chat model).
- `RUN_JOBS_INLINE` — `true` for local dev (background asyncio tasks);
  `false` in production so the API enqueues to RQ and the worker consumes.
- GitHub OAuth/App values (`GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`,
  `GITHUB_OAUTH_REDIRECT_URL`, `GITHUB_APP_ID`, `GITHUB_APP_SLUG`,
  `GITHUB_APP_PRIVATE_KEY`, `GITHUB_WEBHOOK_SECRET`, `GITHUB_API_BASE_URL`).
- `LOG_FORMAT` — `text` locally, `json` in production.
- `METRICS_ENABLED` — serves Prometheus-style text metrics at `GET /metrics`.

Production and staging startup fail closed when `JWT_SECRET` is weak or still a
placeholder, `KEK_MASTER_KEY` is missing/invalid, `RUN_JOBS_INLINE` is true or
`COOKIE_SECURE` is false.

## Worker

When `RUN_JOBS_INLINE=false`, run the RQ worker separately with the same
environment and image:

```bash
cd backend
.venv/bin/python -m app.workers.runner
```

The worker listens on the default RQ queue used by agent replies, channel
message memory indexing, asynchronous share indexing, decision proposal
generation/confirmed-decision indexing, PR review streaming and GitHub
repository indexing. Inline mode is only intended for local
development/tests; when it is enabled, message/share indexing runs as
in-process background tasks, PR reviews run inline, share indexing runs
synchronously so validation errors surface in the API response, and decision
proposals run synchronously in the request.

## API overview

- Health/metrics: `GET /health`, `GET /metrics`
- Auth: `POST /auth/signup`, `POST /auth/login`, `POST /auth/refresh`,
  `POST /auth/logout`, `GET /auth/me`, `GET /auth/github`,
  `GET /auth/github/callback`
- Provider keys: `POST/GET/DELETE /me/keys`
- Workspaces/invites/settings: `/workspaces`, `/workspaces/{id}/members`,
  `/workspaces/{id}/invites`, `/invites/{token}/accept`, owner-only
  `DELETE /workspaces/{id}` with full data cascade, and workspace settings via
  `PATCH /workspaces/{id}` or `PATCH /workspaces/{id}/settings`
  (`allowed_providers`, `allow_free_tier_keys`, `default_share_scope`).
- Workspace provider keys: owner/admin-only
  `POST/GET/DELETE /workspaces/{id}/keys`, used as shared fallback keys after
  each member's own keys and filtered by the workspace provider/free-tier
  settings.
- Channels/messages: `/workspaces/{id}/channels`, `/channels/{id}/...`,
  `/messages/{id}`, including thread replies via `thread_root_id`,
  `GET /channels/{id}/messages?thread_root_id=...`, and emoji reactions via
  `/channels/{id}/messages/{message_id}/reactions`.
- Unread/typing: `GET /channels/{id}/unread`, `GET /workspaces/{id}/unread`,
  `POST /channels/{id}/read`, plus WebSocket `typing` and `read.ack` frames
  (`read.ack` broadcasts user read receipts/subscriber reconciliation).
- Search/usage: `GET /workspaces/{id}/search?q=...` searches memory/vector
  results with keyword fallback across messages, decisions and repository
  documents; `GET /workspaces/{id}/usage?days=30` returns workspace/member
  request and token totals, with member scope limited to the caller.
- Decision log/onboarding: channel and workspace decision routes
  (`/channels/{id}/decisions`, `/channels/{id}/decisions/propose`,
  `.../confirm`; `/workspaces/{id}/decisions`), repository/channel onboarding
  summaries at `/channels/{id}/onboarding-summary` and
  `/repositories/{id}/onboarding-summary`, and commit/PR references extracted
  into `repo_ref` for traceable citations.
- Private chats/shares: `/workspaces/{id}/private-conversations`, private message
  routes, `DELETE /private-conversations/{id}`, and share/unshare routes.
- Realtime: `/ws` (JWT first-frame auth).
- GitHub: install URL/callback (syncs selected installation repositories when
  the App is configured), repository connect/list, open pull request listing,
  webhook receiver and PR review route; GitHub access is read-only.
- GitHub App setup: Setup URL `https://<api>/github/callback`, webhook URL
  `https://<api>/github/webhooks`, read-only Contents, Issues, Pull requests and Metadata,
  events Push, Pull request and Issues. `GITHUB_APP_SLUG` is the last part of the app's
  public link. After installing, the callback sends the admin back to `FRONTEND_ORIGIN`.
- Repository reading saves its progress, so a restart continues where it stopped. Admins can
  start it again with `POST /workspaces/{id}/repositories/{repository_id}/index`. Without a
  Gemini key the code is still found by keyword.
- PR review runs inline in development/tests and is queued to the RQ worker when
  `RUN_JOBS_INLINE=false`, streaming `message.delta` and `message.completed`
  events into the requesting channel.

- Channel membership: `POST /channels/{id}/join` and `/leave`. Public channels are readable
  by the whole workspace, but posting, sharing and PR reviews need membership.
- Agent answers: `POST /messages/{id}/retry` for failed ones, `PUT /messages/{id}/feedback`
  with `{"rating": "up" | "down" | null}`, and `key_used` on the message.
- `GET /workspaces/{id}/keys/shared` tells members which providers they can fall back to.
- `POST /auth/github/link` starts linking GitHub to the signed-in account.
- For the web app: `GET /channels/{id}/messages?latest=true` and `?before=<id>` page
  back from the newest message, `GET /auth/github?redirect=true` goes straight to
  GitHub, and `POST /private-conversations/{id}/share/preview` shows the redacted text.

- Decision alerts: after a message is posted or edited, the worker compares it with confirmed
  decisions from the same or public channels, and sends `message.alert` if it goes against one.
  `DELETE /messages/{id}/alert` dismisses it, and the workspace setting `decision_alerts` turns
  the check off. Only messages that share words or meaning with a decision cost an AI request.
- Explanations: `GET /messages/{id}/explanation` and `GET /private-messages/{id}/explanation`
  list what an answer was based on. An answer in a channel only uses memory that everyone in
  that channel may read, never the asker's private chats or other restricted channels.
- Catch-up: `POST /channels/{id}/catch-up?days=7` and `POST /repositories/{id}/catch-up`. Without
  an AI key they return plain facts (`written_by_ai: false`).
- `GET /workspaces/{id}/memory-map` returns the nodes and links the caller may see.
- Voice notes: `POST /workspaces/{id}/transcriptions` takes a WAV file (8 MB at most) as the
  request body and returns `{"text": ...}`. The audio is not stored.
- Migration `0007` adds the alert table and the saved explanation of each answer.

## Tests and gates

Tests require PostgreSQL + pgvector and Redis, and run Alembic migrations against
the test database. From the repository root:

```bash
make lint                 # ruff check
make test                 # full backend suite
make test-permissions     # pytest -m permissions (release blocker)
make test-injection       # prompt-injection red-team suite
make verify               # lint + unit/integration + permissions + injection
make smoke                # smoke-test a running API (use --base-url for remote)
```

Useful direct commands:

```bash
cd backend
.venv/bin/ruff check app tests
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest -q -m permissions
.venv/bin/python -m pytest -q tests/test_agent_injection.py
```

The permission suite covers RLS isolation, hidden restricted channels, private
conversations, share/unshare cleanup, cross-workspace writes and key ownership.
It must stay green on every pull request.

## Project structure

```text
backend/
├── alembic/                 # migrations (core tenancy, memory, repository index)
├── app/
│   ├── api/                 # FastAPI routes, WebSocket, dependencies
│   ├── core/                # config, DB/RLS helpers, Redis, logging, metrics
│   ├── models/              # SQLAlchemy models
│   ├── schemas/             # Pydantic request/response schemas
│   ├── services/            # auth, memory, agent, providers, GitHub, sharing
│   └── workers/             # RQ queue helpers, worker runner, sync wrappers
├── tests/                   # pytest suite including permission/leak tests
├── Dockerfile
├── pyproject.toml
└── README.md
```

## Deployment and operations

See [`../docs/runbooks/deploy.md`](../docs/runbooks/deploy.md) and
[`../docs/runbooks/backup-restore.md`](../docs/runbooks/backup-restore.md).
Production runs migrations as a separate release step before rolling `api` and
`worker`; the beta gate requires a green permission/leak suite and completed
restore drill.
