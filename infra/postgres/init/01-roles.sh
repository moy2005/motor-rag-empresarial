#!/bin/sh
# Prepara PostgreSQL para Docta (ADR 0010). Lo corre Docker al crear el volumen y CI antes de
# las pruebas. Solo las extensiones necesitan superusuario; los roles y la base se crean como
# lo haría el dueño de un proyecto en Neon, que no lo es (docs/operacion/roles.md).
set -eu

DIR=$(dirname "$0")
# Docker carga este archivo con `source`: ahí $0 no es este script.
[ -f "$DIR/roles.psql" ] || DIR=/docker-entrypoint-initdb.d

# Las extensiones van en template1 para que la base del proyecto y las de prueba las hereden.
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname template1 <<'SQL'
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
SQL

# Un administrador sin superusuario, con los permisos del dueño de un proyecto en Neon.
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -c "CREATE ROLE docta_admin NOLOGIN NOSUPERUSER CREATEROLE CREATEDB BYPASSRLS"

psql --username "$POSTGRES_USER" --dbname postgres \
  -v migrator_pw="$MOTOR_MIGRATOR_PASSWORD" -v app_pw="$MOTOR_APP_PASSWORD" \
  -v worker_pw="$MOTOR_WORKER_PASSWORD" \
  -c "SET ROLE docta_admin" -f "$DIR/roles.psql"

psql --username "$POSTGRES_USER" --dbname motor_rag \
  -c "SET ROLE motor_migrator" -f "$DIR/database.psql"
