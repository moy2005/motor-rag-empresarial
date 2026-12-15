#!/bin/sh
# Roles separados (ADR 0010):
# - motor_migrator: dueño de las tablas; ejecuta migraciones y pruebas.
# - motor_app: lo usa la aplicación; no es dueño ni puede omitir RLS.
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v migrator_pw="$MOTOR_MIGRATOR_PASSWORD" -v app_pw="$MOTOR_APP_PASSWORD" <<'SQL'
CREATE ROLE motor_migrator LOGIN CREATEDB PASSWORD :'migrator_pw';
CREATE ROLE motor_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'app_pw';
CREATE DATABASE motor_rag OWNER motor_migrator;
SQL

# Las extensiones van también en template1 para que las bases de prueba las hereden.
for db in template1 motor_rag; do
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$db" <<'SQL'
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
SQL
done

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname motor_rag <<'SQL'
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO motor_app;
ALTER DEFAULT PRIVILEGES FOR ROLE motor_migrator IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO motor_app;
ALTER DEFAULT PRIVILEGES FOR ROLE motor_migrator IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO motor_app;
SQL
