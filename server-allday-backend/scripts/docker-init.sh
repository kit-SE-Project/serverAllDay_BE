#!/bin/sh
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv owner_password DB_MIGRATION_PASSWORD
\getenv app_password DB_PASSWORD
\getenv worker_password DB_WORKER_PASSWORD
CREATE ROLE capdi_owner LOGIN PASSWORD :'owner_password';
CREATE ROLE capdi_app LOGIN PASSWORD :'app_password';
CREATE ROLE capdi_worker LOGIN PASSWORD :'worker_password';
CREATE DATABASE capdi_dev OWNER capdi_owner;
REVOKE CONNECT ON DATABASE capdi_dev FROM PUBLIC;
GRANT CONNECT ON DATABASE capdi_dev TO capdi_owner,capdi_app,capdi_worker;
\connect capdi_dev
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO capdi_app,capdi_worker;
ALTER DEFAULT PRIVILEGES FOR ROLE capdi_owner IN SCHEMA public GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO capdi_app,capdi_worker;
ALTER DEFAULT PRIVILEGES FOR ROLE capdi_owner IN SCHEMA public GRANT USAGE,SELECT ON SEQUENCES TO capdi_app,capdi_worker;
SQL
