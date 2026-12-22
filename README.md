# Recolly

Recolly is a team AI workspace: a Discord-style chat where a dev team talks to a
shared AI agent, keeps private chats, and connects GitHub repositories for
read-only indexing and PR review. The agent answers with permission-checked team
memory and validated citations.

## Repository

- [`frontend/`](frontend/) — Next.js web app (deployed on Vercel, root directory `frontend`)
- [`backend/`](backend/) — FastAPI API, WebSocket service, RQ worker and tests
- [`docs/specs/`](docs/specs/) — product requirements and technical design
- [`docs/superpowers/plans/`](docs/superpowers/plans/) — implementation plan
- [`docs/runbooks/`](docs/runbooks/) — deploy and backup/restore runbooks
- [`scripts/smoke_test.py`](scripts/smoke_test.py) — post-deploy health check

The frontend runs on an in-memory mock API by default. See
[`frontend/README.md`](frontend/README.md) to point it at a real backend.

## Quick start

Prerequisites: Docker with Compose, Python 3.12, and `make`.

```bash
cp .env.example .env
make up                 # PostgreSQL 16 + pgvector on :5433, Redis on :6380
make install            # creates backend/.venv and installs the package + dev tools
make migrate            # runs Alembic migrations as the schema owner
make dev                # FastAPI on http://localhost:8000
```

Verify the API:

```bash
curl http://localhost:8000/health
python3 scripts/smoke_test.py --base-url http://localhost:8000
```

For production/staging configuration, use `.env.production.example` and the
[deploy runbook](docs/runbooks/deploy.md). Managed PostgreSQL must support the
`vector` extension.

To run the web app, in a second terminal:

```bash
cd frontend
npm install
npm run dev             # http://localhost:3000
```

## What is implemented in the backend

- Email/password auth with 15-minute JWT access tokens, rotating 30-day
  `HttpOnly` refresh cookies and rate limiting, plus GitHub OAuth sign-in.
- Workspaces, memberships, invites, role management and last-owner protection,
  plus workspace settings (allowed providers, free-tier key policy, default
  sharing scope) and owner/admin workspace-level provider key administration.
- Public and restricted channels, channel membership, archive and messaging with
  idempotency, cursor history, thread replies, author-only edit/delete, emoji
  reactions, per-channel unread/read tracking and cascading
  workspace/private-conversation deletion.
- WebSocket delivery with first-frame JWT auth and Redis fan-out, excluding
  channels the user cannot see, including typing and read.ack events.
- Decision log proposals with async worker generation, confirmation and memory
  indexing; workspace search with keyword fallback; usage dashboard by member,
  provider and request type; and deterministic channel/repository onboarding
  summaries.
- Per-user provider key vault (AES-GCM), key validation, masking and Gemini/Groq
  streaming adapters with retries and fallback.
- Permissioned memory: chunked and embedded channel messages, shares and GitHub
  documents using `gemini-embedding-001` (768 dimensions), with hybrid vector +
  keyword RRF retrieval, model pinning, and commit/PR reference extraction in
  `repo_ref` for traceable citations.
- Agent streaming pipeline with asker-key-first selection, untrusted-source
  prompt wrapping, citation validation, usage records and error events.
- Private conversations that stay unindexed until shared; sharing copies
  redacted messages into a target channel/workspace and unsharing removes the
  copies and share-sourced memory.
- Read-only GitHub App integration: signed webhooks, install/repository linking
  (auto-syncing selected installation repositories when the App is configured),
  open PR listing, exclusions/redaction/indexing and streamed PR reviews that run
  in the worker when jobs are not inline.
- PostgreSQL RLS with `FORCE ROW LEVEL SECURITY` and a non-owner application
  role. The permission/leak suite is a release blocker.
- Structured logs with request/user/workspace correlation IDs and a secret
  scrubber; Prometheus-style `/metrics` for HTTP request counts/latency, agent
  latency, provider errors, rate limits, queue depth and retrieval hit rate.

## Verification

```bash
make lint                 # ruff
make test                 # full backend test suite
make test-permissions     # permission/leak suite (release blocker)
make test-injection       # prompt-injection red-team tests
make verify               # lint + all test gates
make smoke                # against a running API (BASE_URL via smoke args if needed)
```

These gates cover the backend only. Frontend checks are not in CI yet.

## Deployment

CI is defined in [`.github/workflows/ci.yml`](.github/workflows/ci.yml) and runs
the backend tests, the permission/leak suite and a backend image build. Follow
[`docs/runbooks/deploy.md`](docs/runbooks/deploy.md) for a release (migrations
run as a separate step before API/worker rollout) and
[`docs/runbooks/backup-restore.md`](docs/runbooks/backup-restore.md) for the
required restore drill before closed beta.
