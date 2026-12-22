# Deploy Runbook

Recolly deploys as two long-running backend processes (`api` and `worker`) against
managed PostgreSQL 16 with pgvector and managed Redis. The frontend deploys
separately on Vercel;
staging and production backend environments must still be separate.

## Environments

| Environment | Compose project (`-p`) | Env file | Data stores |
| --- | --- | --- | --- |
| Staging | `recolly-staging` | `.env.staging` | Dedicated staging Postgres/Redis |
| Production | `recolly-prod` | `.env.production` | Dedicated production Postgres/Redis |

- Never reuse a Redis instance, PostgreSQL database, JWT secret, KEK or GitHub
  App credentials between staging and production.
- Start from `.env.production.example`; keep filled-in env files on the deploy
  host or in the platform secret manager, never in git.
- Verify that the managed PostgreSQL provider has the `vector` extension
  available for the chosen plan before the first deploy:

  ```sql
  CREATE EXTENSION IF NOT EXISTS vector;
  SELECT extversion FROM pg_extension WHERE extname = 'vector';
  ```

- The database bootstrapping role owns the schema (`DATABASE_URL`). API and
  worker runtime traffic uses the non-owner `recolly_app` role
  (`APP_DATABASE_URL`). Keep `FORCE ROW LEVEL SECURITY` enabled; do not run the
  API as the schema owner.
- Ensure the bootstrap SQL from `docker/postgres/init.sql` has been applied by
  the database administrator (creates `vector` and grants `recolly_app` its
  privileges/default privileges). Managed providers may require adjusting role
  creation and extension permissions through their console.

## Build and release

CI runs on every pull request:

1. `backend` job: migrations, ruff, full pytest suite.
2. `permissions` job: the permission/leak suite (`pytest -m permissions`) and is
   a required release blocker. Never skip or make it optional.
3. `build` job: builds `backend/Dockerfile` after both test jobs pass.
4. `Deploy Staging` workflow: started manually, pushes the immutable
   image and runs the staging migration + rollout using the `staging` environment
   secrets described below.

For a release, start `.github/workflows/deploy-staging.yml` manually from the
Actions tab (`workflow_dispatch`) after `CI` is green on `main`. It builds and
pushes an immutable `ghcr.io/<repo>/recolly-backend:<commit-sha>` image, then
runs the migration step and rolls `api` + `worker` on the staging host. Configure
the `staging` GitHub environment secrets `STAGING_HOST`, `STAGING_USER`,
`STAGING_SSH_KEY`, `STAGING_KNOWN_HOSTS` and `STAGING_DEPLOY_DIR` (the directory
containing `docker-compose.prod.yml` and `.env.staging`). Production promotion
uses the same immutable image and runbook manually.

Equivalent manual release build:

```bash
SHA=$(git rev-parse --short HEAD)
IMAGE="ghcr.io/<org>/recolly-backend:$SHA"
docker build -t "$IMAGE" backend
docker push "$IMAGE"
```

The deploy host uses the same image for both `api` and `worker`:

```bash
export RECOLLY_IMAGE="ghcr.io/<org>/recolly-backend:$SHA"
export ENV_FILE=.env.staging   # or .env.production
export COMPOSE_PROJECT=recolly-staging  # or recolly-prod
docker compose -p "$COMPOSE_PROJECT" -f docker-compose.prod.yml pull api worker migrate
```

## Migration step

Run migrations as a separate release step before rolling the API or worker.
Take or verify a recent backup first (see `backup-restore.md`).

```bash
export RECOLLY_IMAGE="ghcr.io/<org>/recolly-backend:$SHA"
export ENV_FILE=.env.staging   # or .env.production
export COMPOSE_PROJECT=recolly-staging  # or recolly-prod
docker compose -p "$COMPOSE_PROJECT" -f docker-compose.prod.yml --profile release run --rm migrate
```

The migrate container runs `alembic upgrade head` with `DATABASE_URL` (schema
owner). It exits before the new application containers start. If the migration
fails, stop the release and do not roll the API.

## Roll out

```bash
export RECOLLY_IMAGE="ghcr.io/<org>/recolly-backend:$SHA"
export ENV_FILE=.env.staging   # or .env.production
export COMPOSE_PROJECT=recolly-staging  # or recolly-prod
docker compose -p "$COMPOSE_PROJECT" -f docker-compose.prod.yml up -d api worker
```

Production compose forces `ENVIRONMENT=production`, `COOKIE_SECURE=true`,
`LOG_FORMAT=json` and `RUN_JOBS_INLINE=false`. The standalone worker consumes
RQ jobs from the default queue; the API must not run indexing/agent jobs inline
in production.

Check the deployment:

```bash
python3 scripts/smoke_test.py --base-url "https://api.staging.example.com"
curl -fsS "https://api.staging.example.com/metrics" | head
docker compose -p "$COMPOSE_PROJECT" -f docker-compose.prod.yml ps
docker compose -p "$COMPOSE_PROJECT" -f docker-compose.prod.yml logs --tail=100 api worker
```

Verify:

- `/health` returns `{"status":"ok"}` within the container start period.
- `/metrics` shows request metrics and `recolly_index_queue_depth`; worker logs
  show it connected to Redis.
- Logs are JSON lines containing `request_id`, `user_id` and `workspace_id` and
  do not contain provider keys or secrets.
- A test workspace can sign in, chat with the agent and receive a streamed
  reply; a private chat is absent from shared search results.
- The permission/leak CI job for the deployed commit is green.

## Rollback

1. Roll back `api` and `worker` together to the previous immutable image tag.
2. Prefer forward-fix migrations. Destructive schema rollbacks require a tested
   backup restore (`backup-restore.md`); do not run `alembic downgrade` in
   production without a restore plan.
3. Re-run the smoke test and check error/queue metrics.

## Beta gate

Closed beta does not start until:

- `permissions` CI is green on the deployed commit.
- The injection red-team suite (`tests/test_agent_injection.py`) is green.
- The restore drill in `backup-restore.md` has been completed and signed off.
- Staging and production have separate credentials and data stores.
