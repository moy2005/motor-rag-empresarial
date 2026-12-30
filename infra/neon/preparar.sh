#!/usr/bin/env bash
# Prepara la base de Docta en Neon (ADR 0043): roles, base, extensiones y permisos. Pide la
# conexión del dueño sin mostrarla ni guardarla, inventa las contraseñas y deja dos archivos que
# git ignora: `.env.render`, para pegar en Render, y `.env.github`, con la conexión que migra.
#
# Si la base ya existe, cambia las contraseñas y escribe los archivos otra vez.
# Uso: docker compose run --rm preparar-neon
set -euo pipefail
umask 077

SQL=${SQL:-/repo/infra/postgres/init}
OUT=${OUT:-/repo}
export PGCONNECT_TIMEOUT=20

fail() { echo "MAL $*" >&2; exit 1; }
ok() { echo "ok  $*"; }

# Antes de tocar nada: lo que Render va a necesitar del `.env` de esta computadora.
from_env=(CLOUDFLARE_ACCOUNT_ID CLOUDFLARE_API_TOKEN
  CLOUDINARY_CLOUD_NAME CLOUDINARY_API_KEY CLOUDINARY_API_SECRET
  BREVO_API_KEY BREVO_FROM_EMAIL BREVO_FROM_NAME)
missing=()
for name in "${from_env[@]}"; do [ -n "${!name:-}" ] || missing+=("$name"); done
[ ${#missing[@]} -eq 0 ] || fail "faltan en .env: ${missing[*]}. No se cambió nada."

url=${NEON_URL:-}
if [ -z "$url" ]; then
  echo "Pega la conexión que da Neon (empieza con postgresql://) y pulsa Enter."
  read -rsp "No se verá al pegarla: " url
  echo
fi
url=$(tr -d "[:space:]'\"" <<<"${url#psql }")
[[ $url =~ ^postgres(ql)?://[^:@/]+:[^@/]+@([^/@?]+)/[^?]+(\?.*)?$ ]] \
  || fail "eso no parece una conexión completa. Cópiala con «Show password» activado."
# La directa: el intermediario de Neon (-pooler) no guarda lo que RLS necesita en la sesión.
host=${BASH_REMATCH[2]/-pooler./.}
params=${BASH_REMATCH[3]}
owner=${url%%@*}
connection() { echo "$1@$host/$2$params"; }
owner_sql() { psql "$(connection "$owner" "$1")" -v ON_ERROR_STOP=1 -AtXq "${@:2}"; }

current=$(owner_sql postgres -c "SELECT current_database()") || fail "Neon no aceptó la conexión."
[ "$current" = postgres ] || fail "respuesta inesperada de la base"
ok "Neon acepta la conexión"

secret() { head -c "$1" /dev/urandom | od -An -vtx1 | tr -d ' \n'; }
migrator_pw=$(secret 24) app_pw=$(secret 24) worker_pw=$(secret 24)
passwords=(-v migrator_pw="$migrator_pw" -v app_pw="$app_pw" -v worker_pw="$worker_pw")

roles=$(owner_sql postgres -c "SELECT count(*) FROM pg_roles WHERE rolname LIKE 'motor\_%'")
base=$(owner_sql postgres -c "SELECT count(*) FROM pg_database WHERE datname = 'motor_rag'")
if [ "$roles" = 0 ] && [ "$base" = 0 ]; then
  owner_sql postgres "${passwords[@]}" -f "$SQL/roles.psql"
  ok "roles y base creados"
elif [ "$roles" = 4 ] && [ "$base" = 1 ]; then
  echo "La base ya existe. Si sigues, cambian sus contraseñas y Docta deja de funcionar hasta que"
  echo "actualices Render y GitHub con los archivos nuevos."
  answer=${CONFIRMAR:-}
  [ -n "$answer" ] || read -rp "Escribe «cambiar» para seguir: " answer || true
  [ "$answer" = cambiar ] || fail "no se cambió nada."
  owner_sql postgres "${passwords[@]}" <<'PSQL'
ALTER ROLE motor_migrator PASSWORD :'migrator_pw';
ALTER ROLE motor_app PASSWORD :'app_pw';
ALTER ROLE motor_worker PASSWORD :'worker_pw';
PSQL
  ok "la base ya existía: contraseñas nuevas"
else
  fail "la base quedó a medias. Si está vacía, borra el proyecto en Neon, crea otro y repite."
fi

owner_sql motor_rag -c "SET client_min_messages = warning" \
  -c "CREATE EXTENSION IF NOT EXISTS vector" -c "CREATE EXTENSION IF NOT EXISTS unaccent" \
  -c "CREATE EXTENSION IF NOT EXISTS pg_trgm"
ok "extensiones"

migrator=$(connection "postgres://motor_migrator:$migrator_pw" motor_rag)
app=$(connection "postgres://motor_app:$app_pw" motor_rag)
worker=$(connection "postgres://motor_worker:$worker_pw" motor_rag)
psql "$migrator" -v ON_ERROR_STOP=1 -Xq -f "$SQL/database.psql"
for each in "$migrator" "$app" "$worker"; do
  psql "$each" -v ON_ERROR_STOP=1 -AtXqc "SELECT 1" >/dev/null || fail "un rol no puede entrar"
done
flags=$(psql "$app" -AtXqc "SELECT rolsuper OR rolbypassrls OR rolcreaterole FROM pg_roles WHERE rolname = current_user")
[ "$flags" = f ] || fail "motor_app tiene permisos de más"
ok "permisos: la aplicación no puede omitir los permisos de lectura"

# La misma clave si ya había: una nueva cerraría las sesiones y los enlaces enviados.
key=$(sed -n 's/^DJANGO_SECRET_KEY=//p' "$OUT/.env.render" 2>/dev/null || true)
{
  echo "DJANGO_SECRET_KEY=${key:-$(secret 48)}"
  echo "DATABASE_URL=$app"
  echo "WORKER_DATABASE_URL=$worker"
  echo "LIBRARY_STORAGE=cloudinary"
  echo "DEMO_ENABLED=true"
  for name in "${from_env[@]}"; do echo "$name=${!name}"; done
} >"$OUT/.env.render.nuevo"
mv "$OUT/.env.render.nuevo" "$OUT/.env.render"
echo "MIGRATOR_DATABASE_URL=$migrator" >"$OUT/.env.github"
ok "listo: .env.render y .env.github. Son contraseñas: no los compartas ni los subas"
