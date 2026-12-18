#!/bin/sh
# Roles separados (ADR 0010):
# - motor_migrator: dueño de las tablas; ejecuta migraciones y pruebas.
# - motor_app: lo usa la aplicación; no es dueño ni puede omitir RLS.
# - motor_worker: lo usa el worker de ingesta; omite RLS y solo tiene los permisos que le dan
#   las migraciones (ADR 0015). motor_migrator es miembro para que las pruebas usen ese camino.
# - motor_search: sin inicio de sesión; es dueño de las funciones de búsqueda que aplican la
#   regla de lectura por su cuenta y así pueden usar los índices (ADR 0019).
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v migrator_pw="$MOTOR_MIGRATOR_PASSWORD" -v app_pw="$MOTOR_APP_PASSWORD" \
  -v worker_pw="$MOTOR_WORKER_PASSWORD" <<'SQL'
CREATE ROLE motor_migrator LOGIN CREATEDB PASSWORD :'migrator_pw';
CREATE ROLE motor_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'app_pw';
CREATE ROLE motor_worker LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE BYPASSRLS PASSWORD :'worker_pw';
GRANT motor_worker TO motor_migrator;
CREATE ROLE motor_search NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE BYPASSRLS;
GRANT motor_search TO motor_migrator;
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
GRANT USAGE ON SCHEMA public TO motor_app, motor_worker, motor_search;
ALTER DEFAULT PRIVILEGES FOR ROLE motor_migrator IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO motor_app;
ALTER DEFAULT PRIVILEGES FOR ROLE motor_migrator IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO motor_app;
SQL
