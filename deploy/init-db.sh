#!/bin/sh
set -eu
# Runs only when the PostgreSQL data directory is empty. App and owner are NOT superusers.
psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --set=ON_ERROR_STOP=1   --set=owner_password="$PG_OWNER_PASSWORD" --set=app_password="$PG_APP_PASSWORD" <<'SQL'
CREATE ROLE atlas_owner LOGIN PASSWORD :'owner_password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE ROLE atlas_app LOGIN PASSWORD :'app_password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
ALTER DATABASE talent_atlas OWNER TO atlas_owner;
REVOKE ALL ON DATABASE talent_atlas FROM PUBLIC;
GRANT CONNECT ON DATABASE talent_atlas TO atlas_owner, atlas_app;
ALTER SCHEMA public OWNER TO atlas_owner;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO atlas_app;
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
ALTER DEFAULT PRIVILEGES FOR ROLE atlas_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO atlas_app;
ALTER DEFAULT PRIVILEGES FOR ROLE atlas_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO atlas_app;
SQL
