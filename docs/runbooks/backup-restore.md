# Backup and Restore Runbook

PostgreSQL is the source of truth. Redis only holds ephemeral sessions, rate
limits, WebSocket fan-out and RQ jobs; do not rely on Redis backups for
durability.

## Backup policy

- Enable the managed PostgreSQL provider's automated daily backups with
  point-in-time recovery where available.
- In addition, take a daily logical dump and copy it offsite (object storage in
  a different failure domain), encrypted at rest:

  ```bash
  export DATABASE_URL_ADMIN="postgresql://recolly:...@db.example.com:5432/recolly"
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  pg_dump --format=custom --no-owner --dbname="$DATABASE_URL_ADMIN" \
    --file="recolly-${stamp}.dump"
  ```

- Retain at least 7 daily, 4 weekly and 12 monthly backups. Restrict access and
  record retention/expiry checks.
- Back up staging and production separately.
- Verify the dump is non-empty and readable (`pg_restore --list`) before
  uploading. Run a restore drill at least monthly and before any risky release.

## Restore procedure

1. Stop `api` and `worker` (or point them at a maintenance page):

   ```bash
   docker compose -f docker-compose.prod.yml stop api worker
   ```

2. Create a fresh target database owned by the schema-owner role (never restore
   over the live database without a verified backup and an explicit incident
   decision). The target PostgreSQL must have pgvector installed:

   ```bash
   export TARGET_URL="postgresql://recolly:...@db.example.com:5432/recolly_restore"
   createdb --dbname="postgresql://recolly:...@db.example.com:5432/postgres" recolly_restore
   psql "$TARGET_URL" -c "CREATE EXTENSION IF NOT EXISTS vector;"
   ```

3. Restore the custom-format dump:

   ```bash
   pg_restore --exit-on-error --no-owner --role=recolly \
     --dbname="$TARGET_URL" recolly-YYYYMMDDTHHMMSSZ.dump
   ```

4. Re-apply database roles and grants from `docker/postgres/init.sql` if the
   restore target is a new cluster:

   ```bash
   psql "$TARGET_URL" -f docker/postgres/init.sql
   ```

   Ensure `recolly_app` exists and still has `CONNECT`, schema usage and table
   DML privileges, and that the RLS policies remain present.

5. Verify the restore before switching traffic:

   ```sql
   SELECT extversion FROM pg_extension WHERE extname = 'vector';
   SELECT relname, relrowsecurity, relforcerowsecurity
     FROM pg_class
    WHERE relname IN ('channels', 'messages', 'memory_items', 'repositories')
    ORDER BY relname;
   SELECT count(*) FROM workspaces;
   SELECT count(*) FROM messages;
   SELECT count(*) FROM memory_items;
   ```

   Run the application migrations only if the backup predates the deployed
   schema (`alembic current` / `alembic upgrade head` on the restore database
   using the schema-owner URL).

6. Point `DATABASE_URL` and `APP_DATABASE_URL` at the restored database, then
   start `api` and `worker` and run:

   ```bash
   python3 scripts/smoke_test.py --base-url "https://api.example.com"
   ```

7. Verify tenant isolation against the restored data: as `recolly_app` without
   `app.user_id`/`app.workspace_id` set, tenant tables must return zero rows;
   with one workspace's context set, only that workspace's rows are returned.
   Confirm that a private conversation is not visible to another user and is
   not indexed as shared memory unless it was shared.

## Restore drill record

Complete this record for the beta gate and after significant schema changes.

| Field | Value |
| --- | --- |
| Drill date (UTC) | |
| Environment restored | |
| Backup file / snapshot id | |
| Backup timestamp | |
| Restore target | |
| pgvector version | |
| Row counts checked | workspaces / messages / memory_items |
| RLS + role checks passed | yes / no |
| Smoke test passed | yes / no |
| Permission/leak suite passed on same commit | yes / no |
| Time to restore | |
| Issues found / follow-ups | |
| Reviewer | |

The beta does not start until a drill has been completed and this record (or
the equivalent ticket) is linked from the release checklist.
