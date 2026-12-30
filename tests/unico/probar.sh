#!/usr/bin/env bash
# Enciende la imagen que se publica (ADR 0039) con 512 MB, como en Render gratis: procesa los
# documentos de ejemplo y revisa qué pasa cuando se cae cada parte. Usa contenedores y una base
# propios, y los borra al terminar. Uso: bash tests/unico/probar.sh [imagen]
set -Eeuo pipefail
export MSYS_NO_PATHCONV=1  # Git Bash en Windows cambia las rutas de los contenedores

IMAGE=${1:-docta-unico}
NAME=docta-prueba-unico-$$
DB=$NAME-db
REPO=$(cd "$(dirname "$0")/../.." && { pwd -W 2>/dev/null || pwd; })
url() { echo "postgres://motor_$1:clave_falsa@$DB:5432/motor_rag"; }

cleanup() {
  local code=$?
  [ "$code" -eq 0 ] || { echo "FALLÓ. Últimas líneas del contenedor:"; docker logs --tail 40 "$NAME"; } 2>&1
  docker rm -fv "$NAME" "$DB" >/dev/null 2>&1 || true
  docker network rm "$NAME" >/dev/null 2>&1 || true
  docker volume rm "$NAME" >/dev/null 2>&1 || true
}
trap cleanup EXIT

pass() { echo "ok  $*"; }
fail() { echo "MAL $*" >&2; exit 1; }
sql() { docker exec "$DB" psql -U postgres -d motor_rag -AtXqc "$1"; }
# until_true <segundos> <qué se espera> <comando…>
until_true() {
  local limit=$((SECONDS + $1)) what=$2; shift 2
  until "$@" >/dev/null 2>&1; do
    [ "$SECONDS" -lt "$limit" ] || fail "no pasó a tiempo: $what"
    sleep 1
  done
}
health() {
  docker exec "$NAME" python -c "
import urllib.request as r
q = r.Request('http://127.0.0.1:10000/health/ready', headers={'Host': 'docta.test', 'X-Forwarded-Proto': 'https'})
b = r.urlopen(q, timeout=5).read().decode(); print(b); assert '\"status\": \"ok\"' in b"
}
worker_answers() {
  docker exec -e REDIS_URL=redis://127.0.0.1:6379/0 "$NAME" \
    env DJANGO_ALLOWED_HOSTS=docta.test celery -A config inspect ping --timeout 3
}
all_indexed() { [ "$(sql "SELECT count(*) FILTER (WHERE stage = 'indexed') = 40 FROM ingestion_job")" = t ]; }
pid_of() {
  docker exec "$NAME" python -c "
import pathlib, sys
for p in pathlib.Path('/proc').glob('[0-9]*/cmdline'):
    a = p.read_bytes().split(b'\0')
    if any(x.endswith(b'/$1') or x.startswith(b'$1') for x in a[:2]): print(p.parent.name); sys.exit()
sys.exit(1)"
}
crash() { docker exec "$NAME" bash -c "kill -KILL $(pid_of "$1")"; }
exit_code() { docker inspect "$NAME" --format '{{.State.ExitCode}}'; }
stopped() { [ "$(docker inspect "$NAME" --format '{{.State.Running}}')" = false ]; }
start() {
  docker start "$NAME" >/dev/null
  until_true 90 "la web enciende" health
}

if docker run --rm "$IMAGE" >/dev/null 2>&1; then fail "encendió sin WORKER_DATABASE_URL"; fi
pass "sin la conexión del worker no enciende"

docker network create "$NAME" >/dev/null
docker run -d --name "$DB" --network "$NAME" -v "$REPO/infra/postgres/init:/docker-entrypoint-initdb.d:ro" \
  -e POSTGRES_PASSWORD=clave_falsa -e MOTOR_MIGRATOR_PASSWORD=clave_falsa \
  -e MOTOR_APP_PASSWORD=clave_falsa -e MOTOR_WORKER_PASSWORD=clave_falsa \
  pgvector/pgvector:pg17 >/dev/null
until_true 60 "la base enciende" docker exec "$DB" pg_isready -h 127.0.0.1 -U postgres -d motor_rag

docker create --name "$NAME" --network "$NAME" -v "$NAME:/app/media" --memory 512m --memory-swap 512m \
  -e DJANGO_SECRET_KEY="$(head -c 48 /dev/urandom | base64 | tr -d '\n')" \
  -e RENDER_EXTERNAL_HOSTNAME=docta.test \
  -e DATABASE_URL="$(url app)" -e WORKER_DATABASE_URL="$(url worker)" \
  -e AI_PROVIDER=fake -e PORT=10000 "$IMAGE" >/dev/null
docker run --rm --network "$NAME" -e DATABASE_URL="$(url migrator)" \
  -e DJANGO_SECRET_KEY=solo-para-migrar-000000000000000000000000000000000000000000 \
  -e DJANGO_ALLOWED_HOSTS=docta.test -e DJANGO_CSRF_TRUSTED_ORIGINS=https://docta.test \
  "$IMAGE" python manage.py migrate --noinput >/dev/null
# Como en línea (ADR 0043): los documentos de la demo se cargan desde otra computadora, con la
# conexión de la web y sin llegar a la cola. La recuperación los encuentra al encender.
docker run --rm --network "$NAME" -v "$NAME:/app/media" -e DATABASE_URL="$(url app)" \
  -e DJANGO_SECRET_KEY=solo-para-cargar-00000000000000000000000000000000000000000 \
  -e DJANGO_ALLOWED_HOSTS=docta.test -e DEMO_ENABLED=true -e AI_PROVIDER=fake \
  "$IMAGE" python manage.py cargar_corpus --demo >/dev/null
sql "UPDATE ingestion_job SET updated_at = now() - interval '1 hour'"
pass "carga los documentos de la demo desde fuera"
start
pass "enciende y responde: $(health)"

until_true 60 "el worker contesta" worker_answers
until_true 180 "los 40 documentos quedan listos" all_indexed
logs=$(docker logs "$NAME" 2>&1)
[[ $logs != *"El worker terminó"* ]] || fail "el worker murió: ¿falta memoria?"
peak=$(docker exec "$NAME" sh -c 'cat /sys/fs/cgroup/memory.peak 2>/dev/null || echo 0')
pass "procesa 40 documentos; pico de memoria: $((peak / 1024 / 1024)) MB de 512"
for task in ingestion.recover ingestion.refill_vectors chat.purge_expired; do
  [[ $logs == *"$task"*succeeded* ]] || fail "$task no corrió al encender"
done
pass "lo periódico corre al encender"
docker exec "$NAME" bash -c '! tr "\0" "\n" < /proc/'"$(pid_of uvicorn)"'/environ | grep -q motor_worker' \
  || fail "la web recibió la conexión del worker"
pass "la web no recibe la conexión del worker"

docker exec -e REDIS_URL=redis://127.0.0.1:6379/0 -e DJANGO_ALLOWED_HOSTS=docta.test "$NAME" \
  python manage.py shell -c "
from motor_rag.identity.interface.deps import mailer
mailer.send('ana@docta.test', 'invitation', {'full_name': 'Ana', 'url': 'https://docta.test/x/'})" >/dev/null
mail_task() { docker logs "$NAME" 2>&1 | grep -q "identity.send_email.*succeeded"; }
until_true 30 "el worker manda el correo" mail_task
logs=$(docker logs "$NAME" 2>&1)
[[ $logs == *email_discarded* && $logs != *ana@docta.test* ]] || fail "el correo no pasó por el worker, o quedó en los registros"
pass "el worker manda los correos y no registra la dirección"

crash celery
health >/dev/null || fail "la web cayó con el worker"
until_true 60 "el worker vuelve" worker_answers
pass "si muere el worker, la web sigue y el worker vuelve"

for part in valkey-server uvicorn; do
  crash "$part"
  until_true 40 "el contenedor termina" stopped
  [ "$(exit_code)" -ne 0 ] || fail "terminó sin error al morir $part"
  start
  pass "si muere $part, termina todo con error y al volver a encender funciona"
done

until_true 60 "el worker contesta" worker_answers
before=$SECONDS
docker stop --time 30 "$NAME" >/dev/null
[ "$(exit_code)" -eq 0 ] || fail "no se apagó en orden (código $(exit_code))"
pass "se apaga en orden en $((SECONDS - before)) s"
