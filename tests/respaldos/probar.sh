#!/bin/bash
# Prueba infra/respaldos/respaldos.sh de principio a fin con una base y una carpeta propias.
# Necesita pg_dump 17, gpg y un superusuario (PG*). La estructura se copia de motor_rag, ya
# migrada; sus datos no se tocan. Uso: docker compose --profile test run --rm respaldos-tests
set -Eeuo pipefail
shopt -s inherit_errexit

SCRIPT=${SCRIPT:-$(dirname "$0")/../../infra/respaldos/respaldos.sh}
ROOT=$(mktemp -d)
export BACKUP_DATABASE=prueba_respaldos_$$
export BACKUP_ROOT=$ROOT/respaldos BACKUP_FILES=$ROOT/archivos BACKUP_STATUS=$ROOT/estado.json
export BACKUP_KEY=clave-falsa-solo-para-esta-prueba
SECRET="Texto que no debe verse en un respaldo"

databases() { psql -d postgres -AtXc "SELECT datname FROM pg_database WHERE datname LIKE '$1' ORDER BY 1"; }
cleanup() {
  local code=$?
  for db in $(databases "$BACKUP_DATABASE%"); do
    dropdb --if-exists --force "$db"
  done
  rm -rf "$ROOT"
  [ "$code" -eq 0 ] || echo "FALLÓ" >&2
}
trap cleanup EXIT

run() { bash "$SCRIPT" "$@" > "$ROOT/salida" 2>&1; }
ok() { run "$@" || { cat "$ROOT/salida"; echo "Debía funcionar: $*"; exit 1; }; }
fails() {
  local text=$1; shift
  if run "$@"; then echo "Debía fallar: $*"; exit 1; fi
  grep -q -- "$text" "$ROOT/salida" || { cat "$ROOT/salida"; echo "No dijo «$text»"; exit 1; }
}
same() { [ "$2" = "$3" ] || { cat "$ROOT/salida"; echo "$1: se esperaba «$2» y hay «$3»"; exit 1; }; }
pass() { echo "ok  $*"; }
db() { psql -d "$BACKUP_DATABASE" -v ON_ERROR_STOP=1 -AtXqc "$1"; }
copies() { find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -name 'docta-*' | wc -l; }
status() { grep -c "\"error\": \"$1\"" "$BACKUP_STATUS"; }
add_file() {
  local hash
  hash=$(printf '%s' "$1" | sha256sum | cut -d' ' -f1)
  mkdir -p "$BACKUP_FILES/${hash:0:2}"
  printf '%s' "$1" > "$BACKUP_FILES/${hash:0:2}/$hash"
  db "INSERT INTO file_blob (sha256, storage_key, size_bytes, mime_type, created_at, version_count)
      VALUES ('$hash', '${hash:0:2}/$hash', ${#1}, 'application/pdf', now(), 0)"
  echo "$BACKUP_FILES/${hash:0:2}/$hash"
}
damage() { printf 'X' | dd of="$1" bs=1 seek=$(($(stat -c %s "$1") / 2)) conv=notrunc status=none; }

mkdir -p "$BACKUP_FILES"
createdb --owner=motor_migrator --template=template0 "$BACKUP_DATABASE"
pg_dump --schema-only --format=custom motor_rag | pg_restore --exit-on-error -d "$BACKUP_DATABASE"
one=$(add_file "$SECRET")
two=$(add_file "Otro documento")
db "INSERT INTO django_session VALUES ('sesion-abierta', 'datos', now() + interval '1 day')"

BACKUP_KEY='' fails "falta BACKUP_KEY" respaldar
BACKUP_KEY=corta fails "falta BACKUP_KEY" respaldar
BACKUP_KEY='' ok programar
same "estado sin clave" 1 "$(status key)"
pass "sin clave no hay respaldo, y lo dice"

ok respaldar
name=$(ls "$BACKUP_ROOT")
same "estado" 1 "$(status '')"
ok verificar
ok ensayar
grep -q "se puede restaurar" "$ROOT/salida"
same "bases temporales" "" "$(databases "${BACKUP_DATABASE}_ensayo_%")"
pass "respalda, comprueba y ensaya sin dejar nada"

if grep -rqa -e "$SECRET" -e "file_blob" "$BACKUP_ROOT"; then echo "Hay texto sin cifrar"; exit 1; fi
if ps axo args 2>/dev/null | grep -v grep | grep -q "$BACKUP_KEY"; then echo "Clave visible"; exit 1; fi
BACKUP_KEY=otra-clave-que-no-es-la-correcta fails "" verificar
pass "nada queda sin cifrar y otra clave no lo abre"

for part in base.dump.gpg archivos.tar.gpg; do
  cp -r "$BACKUP_ROOT/$name" "$ROOT/original"
  damage "$BACKUP_ROOT/$name/$part"
  fails "" verificar
  fails "" ensayar
  rm -r "${BACKUP_ROOT:?}/$name"
  mv "$ROOT/original" "$BACKUP_ROOT/$name"
done
ok verificar
fails "no existe" verificar ../archivos
fails "no existe" verificar "docta-*"
pass "detecta un byte cambiado y rechaza nombres raros"

printf 'alterado' > "$two"
fails "Dañado" respaldar
same "copias tras una falla" 1 "$(copies)"
same "restos ocultos" "" "$(find "$BACKUP_ROOT" -name '.docta*')"
same "estado de la falla" 1 "$(status verify)"
printf 'Otro documento' > "$two"
pass "un documento dañado detiene el respaldo y conserva el anterior"

fails "" restaurar
# Después del respaldo: se borra un registro y un archivo, y se sube otro.
db "DELETE FROM file_blob WHERE storage_key LIKE '%$(basename "$one")'"
rm "$one"
three=$(add_file "Subido después del respaldo")
psql -d "$BACKUP_DATABASE" -Xqc "SELECT pg_sleep(60)" > /dev/null 2>&1 &
busy=$!
sleep 1
fails "está en uso" restaurar "$name"
kill "$busy"; wait "$busy" 2>/dev/null || true
psql -d postgres -AtXqc "SELECT pg_terminate_backend(pid) FROM pg_stat_activity
  WHERE datname = '$BACKUP_DATABASE'" > /dev/null
sleep 1
ok restaurar "$name"
same "registros" 2 "$(db 'SELECT count(*) FROM file_blob')"
same "contenido" "$SECRET" "$(cat "$one")"
same "dueño y permisos del archivo" "10001 644" "$(stat -c '%u %a' "$one")"
same "dueño y permisos de su carpeta" "10001 755" "$(stat -c '%u %a' "$(dirname "$one")")"
[ -f "$three" ] || { echo "Se borró un documento posterior"; exit 1; }
same "sesiones" 0 "$(db 'SELECT count(*) FROM django_session')"
same "dueño" motor_migrator "$(db "SELECT tableowner FROM pg_tables WHERE tablename = 'document'")"
same "RLS" t "$(db "SELECT relrowsecurity FROM pg_class WHERE relname = 'document'")"
same "permiso de la aplicación" t "$(db "SELECT has_table_privilege('motor_app', 'document', 'SELECT')")"
previous=$(databases "${BACKUP_DATABASE}_anterior_%")
same "registros de la base anterior" 2 "$(psql -d "$previous" -AtXc 'SELECT count(*) FROM file_blob')"
pass "restaura base, permisos y documentos, y conserva la base anterior"

rm "$two"
ok respaldar
grep -q "Aviso: 1 archivos" "$ROOT/salida"
ok ensayar
pass "un archivo que ya faltaba se avisa, y no impide respaldar"

rm -r "${BACKUP_ROOT:?}"/*
for back in $(seq 0 40); do
  day=$(date -d "2026-06-30 - $back days" +%Y-%m-%d)
  for hour in 030000 150000; do
    mkdir "$BACKUP_ROOT/docta-${day}_$hour"
    printf '{\n  "files": 0,\n  "missing": 0\n}\n' > "$BACKUP_ROOT/docta-${day}_$hour/resumen.json"
  done
done
mkdir "$BACKUP_ROOT/fotos"
ok respaldar
# Siete días: hoy y del 30 al 25 de junio. Cuatro semanas: la de hoy y las que terminan en el 30,
# el 28 y el 21; solo esta última agrega una copia. De cada día, la más tarde.
kept=$(find "$BACKUP_ROOT" -maxdepth 1 -name 'docta-2026-06*' -printf '%f\n' | sort | tr '\n' ' ')
echo "    $kept"
same "de junio" "docta-2026-06-21_150000 docta-2026-06-25_150000 docta-2026-06-26_150000 docta-2026-06-27_150000 docta-2026-06-28_150000 docta-2026-06-29_150000 docta-2026-06-30_150000 " "$kept"
[ -d "$BACKUP_ROOT/fotos" ] || { echo "Borró una carpeta ajena"; exit 1; }
pass "conserva 7 días y 4 semanas, y no toca otras carpetas"

before=$(copies)
timeout 4 bash "$SCRIPT" programar > "$ROOT/salida" 2>&1 || true
same "con uno reciente no hace otro" "$before" "$(copies)"
rm -r "$BACKUP_ROOT/docta-$(date +%Y)"-1* "$BACKUP_ROOT/docta-$(date +%Y-%m)"* 2>/dev/null || true
timeout 20 bash "$SCRIPT" programar > "$ROOT/salida" 2>&1 || true
grep -q "listo:" "$ROOT/salida" || { cat "$ROOT/salida"; echo "No recuperó el respaldo atrasado"; exit 1; }
pass "si se saltó la hora, lo hace al encender"
echo "Todo bien."
