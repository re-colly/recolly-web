-- Runs only on first database initialisation.
CREATE EXTENSION IF NOT EXISTS vector;

DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'recolly_app') THEN
    CREATE ROLE recolly_app LOGIN PASSWORD 'recolly_app';
  END IF;
END
$$;

GRANT CONNECT ON DATABASE recolly TO recolly_app;
GRANT USAGE ON SCHEMA public TO recolly_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO recolly_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO recolly_app;
