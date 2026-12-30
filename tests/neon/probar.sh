#!/usr/bin/env bash
# Prueba infra/neon/preparar.sh contra un PostgreSQL que imita a Neon: el dueño no es
# superusuario y las extensiones las puede instalar él. Luego migra con la imagen que se publica.
# Usa contenedores propios y los borra. Uso: bash tests/neon/probar.sh [imagen]
set -Eeuo pipefail
export MSYS_NO_PATHCONV=1

IMAGE=${1:-docta-unico}
NAME=docta-prueba-neon-$$
REPO=$(cd "$(dirname "$0")/../.." && { pwd -W 2>/dev/null || pwd; })
trap 'docker rm -fv "$NAME" >/dev/null 2>&1; docker network rm "$NAME" >/dev/null 2>&1' EXIT
pass() { echo "ok  $*"; }
fail() { echo "MAL $*" >&2; exit 1; }

docker network create "$NAME" >/dev/null
docker run -d --name "$NAME" --network "$NAME" --network-alias ep-prueba.neon.test \
  -v "$REPO:/repo:ro" -e POSTGRES_PASSWORD=clave_falsa pgvector/pgvector:pg17 >/dev/null
for _ in $(seq 60); do
  docker exec "$NAME" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1 && break
  sleep 1
done
docker exec "$NAME" bash -c '
  echo "trusted = true" >> /usr/share/postgresql/17/extension/vector.control
  mkdir /salida
  psql -U postgres -v ON_ERROR_STOP=1 -Xq \
    -c "CREATE ROLE neondb_owner LOGIN NOSUPERUSER CREATEROLE CREATEDB BYPASSRLS PASSWORD '"'clave_falsa'"'" \
    -c "CREATE DATABASE neondb OWNER neondb_owner"'

# prepare [variables…]: corre el guion como lo hace compose, con la conexión que da Neon.
prepare() {
  docker exec -e OUT=/salida \
    -e NEON_URL="postgresql://neondb_owner:clave_falsa@ep-prueba-pooler.neon.test/neondb?connect_timeout=10" \
    -e CLOUDFLARE_ACCOUNT_ID=x -e CLOUDFLARE_API_TOKEN=x -e CLOUDINARY_CLOUD_NAME=x \
    -e CLOUDINARY_API_KEY=1 -e CLOUDINARY_API_SECRET=x -e BREVO_API_KEY=xkeysib-x \
    -e BREVO_FROM_EMAIL=a@docta.test -e BREVO_FROM_NAME="Docta en línea" "$@" \
    "$NAME" bash /repo/infra/neon/preparar.sh 2>&1
}
value() { docker exec "$NAME" sed -n "s/^$1=//p" "/salida/$2"; }
enters() { docker exec "$NAME" psql "$1" -AtXqc "SELECT 1" >/dev/null 2>&1; }

if output=$(prepare -e BREVO_API_KEY=); then fail "siguió sin BREVO_API_KEY"; fi
[[ $output == *BREVO_API_KEY* ]] || fail "no dijo qué variable falta"
if prepare -e NEON_URL=postgresql://sin-clave.neon.test/neondb >/dev/null; then fail "aceptó una conexión incompleta"; fi
[ "$(docker exec "$NAME" psql -U postgres -AtXqc "SELECT count(*) FROM pg_roles WHERE rolname LIKE 'motor%'")" = 0 ] \
  || fail "cambió la base antes de revisar"
pass "sin lo necesario, avisa y no cambia nada"

output=$(prepare) || fail "$output"
app=$(value DATABASE_URL .env.render) key=$(value DJANGO_SECRET_KEY .env.render)
[[ $output != *clave_falsa* && $output != *"$app"* && $output != *"$key"* ]] || fail "mostró una contraseña"
[[ $app == *@ep-prueba.neon.test/motor_rag?connect_timeout=10 ]] || fail "no usa la conexión directa"
enters "$app" || fail "motor_app no puede entrar"
[ "$(value BREVO_FROM_NAME .env.render)" = "Docta en línea" ] || fail "perdió un valor del .env"
docker exec "$NAME" grep -q motor_migrator /salida/.env.render && fail "Render recibiría la conexión que migra"
pass "crea roles, base, extensiones y archivos, sin mostrar contraseñas"

production() {
  docker run --rm --network "$NAME" -e DATABASE_URL="$1" -e DJANGO_SECRET_KEY="$key" \
    -e DJANGO_ALLOWED_HOSTS=docta.test "$IMAGE" python manage.py "${@:2}"
}
production "$(value MIGRATOR_DATABASE_URL .env.github)" migrate --noinput >/dev/null || fail "no migra"
production "$app" migrate --check >/dev/null || fail "quedaron migraciones"
pass "la imagen que se publica migra con esa conexión"

if prepare >/dev/null; then fail "cambió las contraseñas sin preguntar"; fi
enters "$app" || fail "cambió la contraseña sin permiso"
prepare -e CONFIRMAR=cambiar >/dev/null || fail "no se puede repetir"
if enters "$app"; then fail "la contraseña anterior sigue sirviendo"; fi
enters "$(value DATABASE_URL .env.render)" || fail "la contraseña nueva no sirve"
[ "$(value DJANGO_SECRET_KEY .env.render)" = "$key" ] || fail "cambió la clave de Django"
pass "al repetirlo pregunta, cambia las contraseñas y conserva la clave de las sesiones"
