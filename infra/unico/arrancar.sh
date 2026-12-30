#!/usr/bin/env bash
# Docta completa en un contenedor (ADR 0039): Valkey, el worker con sus tareas periódicas y la
# web. Para alojamientos que dan un solo servicio, como Render gratis.
#
# Si la web o Valkey terminan, termina todo y el alojamiento lo vuelve a encender. Si termina el
# worker, se enciende otra vez sin tocar la web: lo que hacía lo retoma la recuperación.
set -uo pipefail

if [ -z "${WORKER_DATABASE_URL:-}" ]; then
  echo "Falta WORKER_DATABASE_URL: la conexión de motor_worker." >&2
  exit 1
fi
# Render dice cuál es la dirección del servicio: no hay que copiarla en tres variables.
if [ -n "${RENDER_EXTERNAL_HOSTNAME:-}" ]; then
  export DJANGO_ALLOWED_HOSTS=${DJANGO_ALLOWED_HOSTS:-$RENDER_EXTERNAL_HOSTNAME}
  export DJANGO_CSRF_TRUSTED_ORIGINS=${DJANGO_CSRF_TRUSTED_ORIGINS:-https://$RENDER_EXTERNAL_HOSTNAME}
  export SITE_URL=${SITE_URL:-https://$RENDER_EXTERNAL_HOSTNAME}
fi
# La web no recibe la conexión del worker, que omite RLS (ADR 0015).
worker_url=$WORKER_DATABASE_URL
unset WORKER_DATABASE_URL
export REDIS_URL=redis://127.0.0.1:6379/0
# Menos memoria reservada por hilo: el tope es de 512 MB para todo.
export MALLOC_ARENA_MAX=2
port=${PORT:-8000}

valkey-server --bind 127.0.0.1 --port 6379 --save "" --appendonly no --dir /tmp \
  --maxmemory 32mb --maxmemory-policy noeviction --loglevel warning &
valkey=$!

# Primero la web: con tan poco procesador, encender los dos a la vez deja esperando a la persona.
# Un documento a la vez. Con hilos, el worker contesta a «Operación» aunque esté ocupado.
work() {
  local child
  trap 'kill -TERM "$child" 2>/dev/null; wait "$child"; exit 0' TERM
  until (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; do
    sleep 1 &
    child=$!
    wait "$child"
  done
  while true; do
    DATABASE_URL=$worker_url BEAT_IN_WORKER=true celery -A config worker --queues default,ingestion \
      --pool threads --concurrency 1 --without-gossip --without-mingle \
      --loglevel INFO &
    child=$!
    wait "$child"
    echo "El worker terminó (código $?). Se enciende otra vez en 5 s." >&2
    sleep 5 &
    child=$!
    wait "$child"
  done
}
work &
worker=$!

uvicorn config.asgi:application --host 0.0.0.0 --port "$port" \
  --no-proxy-headers --ws-max-size 65536 --lifespan off &
web=$!

stop() {
  trap '' TERM INT
  kill -TERM "$web" "$worker" 2>/dev/null
  wait "$web" "$worker"
  kill -TERM "$valkey" 2>/dev/null
  wait "$valkey"
}
trap 'stop; exit 0' TERM INT
wait -n "$valkey" "$web"
echo "Terminó la web o Valkey (código $?): se detiene todo." >&2
stop
exit 1
