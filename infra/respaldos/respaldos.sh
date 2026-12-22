#!/bin/bash
# Respaldos cifrados de Docta y su restauración (ADR 0038, docs/operacion/respaldos.md).
#
#   programar             espera y respalda una vez al día; es lo que corre el servicio
#   respaldar             hace uno ahora, lo comprueba y borra los viejos
#   listar                muestra los que hay
#   verificar [nombre]    lo descifra completo y revisa cada archivo
#   ensayar   [nombre]    lo restaura en una base temporal, mide el tiempo y la borra
#   restaurar <nombre>    lo pone en lugar de la base actual, que se conserva con otro nombre
#
# Sin nombre, se usa el más reciente. Cada respaldo es una carpeta con la base (pg_dump) y los
# documentos (tar), cifrados con gpg (AES-256): se abren con herramientas comunes, sin Docta.
set -Eeuo pipefail
shopt -s inherit_errexit
umask 077

DB=${BACKUP_DATABASE:-motor_rag}
KEY=${BACKUP_KEY:-}
HOUR=${BACKUP_HOUR:-3}
KEEP_DAYS=${BACKUP_KEEP_DAYS:-7}
KEEP_WEEKS=${BACKUP_KEEP_WEEKS:-4}
BACKUPS=${BACKUP_ROOT:-/respaldos}
FILES=${BACKUP_FILES:-/archivos}
STATUS=${BACKUP_STATUS:-/estado/respaldos.json}
APP_USER=10001:10001  # el usuario de la aplicación (Dockerfile)
MIN_KEY=24
SPARE_KB=$((1024 * 1024))  # siempre queda al menos 1 GB libre en el disco
NAME_PATTERN='docta-20[0-9][0-9]-[0-1][0-9]-[0-3][0-9]_[0-2][0-9][0-5][0-9][0-5][0-9]'

WORK=$(mktemp -d)
export GNUPGHOME=$WORK/gnupg
mkdir "$GNUPGHOME"
PARTIAL=
SCRATCH_DB=
STEP=
STARTED=$(date +%s)

say() { echo "$(date +%H:%M:%S) $*"; }
die() { echo "Error: $*" >&2; exit 1; }

cleanup() {
  local code=$?
  trap - EXIT
  set +e
  [ -z "$PARTIAL" ] || rm -rf "$PARTIAL"
  [ -z "$SCRATCH_DB" ] || dropdb --if-exists --force "$SCRATCH_DB"
  if [ "$code" -ne 0 ] && [ -n "$STEP" ]; then
    write_status "$STEP"
    echo "El respaldo falló. No se borró ninguno anterior." >&2
  fi
  gpgconf --kill all 2>/dev/null
  rm -rf "$WORK"
  exit "$code"
}
trap cleanup EXIT
trap 'exit 143' INT TERM

# --- Cifrado ------------------------------------------------------------------------------

# La clave entra por un descriptor: no aparece en la lista de procesos ni en el disco.
crypt() {
  gpg --batch --quiet --no-symkey-cache --pinentry-mode loopback --passphrase-fd 3 "$@" 3<<<"$KEY"
}
# `cat` lee y escribe en bloques grandes; gpg, en trozos de pocos KB, que en una carpeta de
# Windows montada en Docker tardan diez veces más.
seal() {
  crypt --symmetric --cipher-algo AES256 --s2k-digest-algo SHA512 --s2k-count 65011712 \
    --compress-algo none | cat > "$1"
}
unseal() { cat "$1" | crypt --decrypt; }

has_key() { [ "${#KEY}" -ge "$MIN_KEY" ]; }
need_key() {
  has_key || die "falta BACKUP_KEY en .env, de al menos $MIN_KEY caracteres (docs/operacion/respaldos.md)."
}

# --- Lista --------------------------------------------------------------------------------

# Del más reciente al más antiguo. Solo carpetas terminadas: las que están a medias son ocultas.
names() {
  find "$BACKUPS" -mindepth 1 -maxdepth 1 -type d -name "$NAME_PATTERN" -printf '%f\n' | sort -r
}
newest() { names | sed -n 1p; }
taken_at() { date -d "${1:6:10} ${1:17:2}:${1:19:2}:${1:21:2}" "+${2:-%s}"; }
field() { sed -n "s/^  \"$2\": \([0-9]*\),\{0,1\}\$/\1/p" "$BACKUPS/$1/resumen.json"; }
size_kb() { du -sk "$1" | cut -f1; }

pick() {
  local name=${1:-$(newest)}
  [ -n "$name" ] || die "no hay respaldos en la carpeta."
  # El nombre se compara con la lista: nunca se arma una ruta con lo que se escribió.
  names | grep -Fxq -- "$name" || die "no existe el respaldo «$name». Usa «listar»."
  echo "$name"
}

# Lo que muestra Gestión > Operación. Sin nombres de documentos ni rutas.
write_status() {
  local error=$1 last count bytes=0 missing=0 taken=null
  last=$(newest)
  count=$(names | wc -l)
  if [ -n "$last" ]; then
    taken="\"$(taken_at "$last" %Y-%m-%dT%H:%M:%S%:z)\""
    bytes=$(($(size_kb "$BACKUPS/$last") * 1024))
    missing=$(field "$last" missing)
  fi
  mkdir -p "$(dirname "$STATUS")"
  cat > "$STATUS.parcial" <<JSON
{
  "checked_at": "$(date +%Y-%m-%dT%H:%M:%S%:z)",
  "error": "$error",
  "last_backup": $taken,
  "bytes": $bytes,
  "missing": ${missing:-0},
  "copies": $count
}
JSON
  chmod 644 "$STATUS.parcial"
  mv "$STATUS.parcial" "$STATUS"
}

# --- Respaldar ----------------------------------------------------------------------------

check_space() {
  local last needed free
  last=$(newest)
  needed=$SPARE_KB
  [ -z "$last" ] || needed=$((needed + $(size_kb "$BACKUPS/$last") * 3 / 2))
  free=$(df -Pk "$BACKUPS" | awk 'NR == 2 { print $4 }')
  [ "$free" -ge "$needed" ] ||
    die "quedan $((free / 1024)) MB libres y hacen falta $((needed / 1024)) MB."
}

backup() {
  local name kept missing
  need_key
  STEP=space
  mkdir -p "$BACKUPS"
  # Restos de un respaldo interrumpido, de hace más de 12 horas.
  find "$BACKUPS" -mindepth 1 -maxdepth 1 -type d -name ".$NAME_PATTERN.parcial" -mmin +720 \
    -exec rm -rf {} +
  check_space

  name=docta-$(date +%Y-%m-%d_%H%M%S)
  PARTIAL=$BACKUPS/.$name.parcial
  mkdir "$PARTIAL"

  STEP=database
  # Sin las sesiones: al restaurar, nadie queda dentro con una sesión que ya había cerrado.
  pg_dump --format=custom --compress=zstd:6 --dbname="$DB" \
    --exclude-table-data=public.django_session --exclude-table-data=public.identity_session |
    seal "$PARTIAL/base.dump.gpg"

  STEP=files
  # La lista sale de la base, después de copiarla: lo que se suba mientras tanto sobra, no falta.
  psql --dbname="$DB" -AtXc "SELECT storage_key FROM file_blob ORDER BY 1" \
    > "$WORK/expected"
  : > "$WORK/present"
  while IFS= read -r path; do
    if [ -f "$FILES/$path" ]; then echo "$path" >> "$WORK/present"; fi
  done < "$WORK/expected"
  kept=$(wc -l < "$WORK/present")
  missing=$(($(wc -l < "$WORK/expected") - kept))
  tar --create --directory="$FILES" --verbatim-files-from --files-from="$WORK/present" |
    seal "$PARTIAL/archivos.tar.gpg"
  cat > "$PARTIAL/resumen.json" <<JSON
{
  "files": $kept,
  "missing": $missing
}
JSON

  STEP=verify
  verify "$PARTIAL"
  mv "$PARTIAL" "$BACKUPS/$name"
  PARTIAL=

  STEP=rotate
  rotate
  write_status ""
  STEP=
  say "Respaldo $name listo: $(du -sh "$BACKUPS/$name" | cut -f1), $kept archivos, $(($(date +%s) - STARTED)) s."
  [ "$missing" -eq 0 ] || say "Aviso: $missing archivos de la base no están en el almacén."
}

# Descifra todo. gpg detecta cualquier cambio, y cada documento se llama como su huella SHA-256.
verify() {
  local dir=$1 good expected
  unseal "$dir/base.dump.gpg" | { pg_restore --file=/dev/null && cat > /dev/null; }
  # Un documento dañado se nombra en el registro: solo su huella.
  good=$(unseal "$dir/archivos.tar.gpg" | tar --extract --to-command='
    hash=$(sha256sum | cut -d" " -f1)
    if [ "$hash" = "$(basename "$TAR_FILENAME")" ]; then echo ok
    else echo "Dañado: $TAR_FILENAME" >&2; fi' | wc -l)
  expected=$(sed -n 's/^  "files": \([0-9]*\),$/\1/p' "$dir/resumen.json")
  [ "$good" = "$expected" ] || die "se esperaban $expected archivos íntegros y hay $good."
}

# Se conserva el más reciente de cada uno de los últimos días y de cada una de las últimas
# semanas con respaldo. Cuenta días con respaldo, no fechas: apagar la computadora un mes no
# borra nada.
rotate() {
  local name day week days=" " weeks=" " n_days=0 n_weeks=0 keep
  while IFS= read -r name; do
    day=${name:6:10}
    week=$(date -d "$day" +%G-%V)
    keep=no
    if [[ $days != *" $day "* ]] && [ "$n_days" -lt "$KEEP_DAYS" ]; then
      days+="$day " n_days=$((n_days + 1)) keep=yes
    fi
    if [[ $weeks != *" $week "* ]] && [ "$n_weeks" -lt "$KEEP_WEEKS" ]; then
      weeks+="$week " n_weeks=$((n_weeks + 1)) keep=yes
    fi
    if [ "$keep" = no ]; then
      rm -rf "${BACKUPS:?}/$name"
      say "Borrado por antigüedad: $name"
    fi
  done < <(names)
}

# --- Restaurar ----------------------------------------------------------------------------

sql() { psql --dbname="$1" -v ON_ERROR_STOP=1 -AtXqc "$2"; }

# Descifra a $WORK, dentro del contenedor, y llena una base nueva. pg_restore necesita un
# archivo, no una tubería, para trabajar en paralelo.
load_into() {
  local name=$1 target=$2
  unseal "$BACKUPS/$name/base.dump.gpg" > "$WORK/base.dump"
  createdb --owner=motor_migrator --template=template0 "$target"
  pg_restore --dbname="$target" --jobs=4 --exit-on-error "$WORK/base.dump"
  rm "$WORK/base.dump"
  sql "$target" "ANALYZE"
}

check_files() {
  local target=$1 root=$2 absent=0 path
  sql "$target" "SELECT storage_key FROM file_blob" > "$WORK/needed"
  while IFS= read -r path; do
    [ -f "$root/$path" ] || absent=$((absent + 1))
  done < "$WORK/needed"
  echo "$absent"
}

rehearse() {
  local name absent t0 t1 t2
  need_key
  name=$(pick "${1:-}")
  say "Ensayo con $name. La base y los documentos actuales no se tocan."
  t0=$(date +%s%N)
  SCRATCH_DB=${DB}_ensayo_$(date +%s)
  load_into "$name" "$SCRATCH_DB"
  t1=$(date +%s%N)
  mkdir "$WORK/archivos"
  verify "$BACKUPS/$name"
  unseal "$BACKUPS/$name/archivos.tar.gpg" | tar --extract --directory="$WORK/archivos"
  absent=$(check_files "$SCRATCH_DB" "$WORK/archivos")
  t2=$(date +%s%N)
  say "Base: $(((t1 - t0) / 1000000)) ms. Documentos: $(((t2 - t1) / 1000000)) ms."
  sql "$SCRATCH_DB" "SELECT 'Personas: ' || (SELECT count(*) FROM identity_user)
    || '. Documentos: ' || (SELECT count(*) FROM document)
    || '. Fragmentos: ' || (SELECT count(*) FROM chunk)
    || '. Conversaciones: ' || (SELECT count(*) FROM conversation) || '.'"
  [ "$absent" -eq "$(field "$name" missing)" ] || die "faltan $absent archivos que la base menciona."
  say "El respaldo $name se puede restaurar."
}

restore() {
  local name=${1:-} fresh stamp busy previous
  need_key
  [ -n "$name" ] || die "escribe qué respaldo restaurar. Usa «listar»."
  name=$(pick "$name")
  [ -w "$FILES" ] || die "el almacén es de solo lectura: usa el servicio «restaurar»."
  in_use() {
    sql postgres "SELECT count(*) FROM pg_stat_activity WHERE datname = '$DB' AND pid <> pg_backend_pid()"
  }
  busy=$(in_use)
  [ "$busy" -eq 0 ] || die "Docta está en uso ($busy conexiones). Detén web, worker, beat y respaldos."

  stamp=$(date +%Y%m%d_%H%M%S)
  fresh=${DB}_nueva_$stamp
  previous=${DB}_anterior_$stamp
  say "Restaurando $name..."
  verify "$BACKUPS/$name"
  SCRATCH_DB=$fresh
  load_into "$name" "$fresh"
  # Solo agrega o repone: los documentos posteriores al respaldo no se borran.
  # La aplicación los tiene que poder leer, y borrar cuando venza su plazo.
  unseal "$BACKUPS/$name/archivos.tar.gpg" |
    (umask 022 && tar --extract --directory="$FILES" --no-same-owner)
  chown -R "$APP_USER" "$FILES"

  busy=$(in_use)
  [ "$busy" -eq 0 ] || die "alguien se conectó durante la restauración. No se cambió la base."
  # Las dos en una transacción: no hay un momento sin base ni con dos.
  psql --dbname=postgres -v ON_ERROR_STOP=1 -Xq --single-transaction \
    -c "ALTER DATABASE \"$DB\" RENAME TO \"$previous\"" \
    -c "ALTER DATABASE \"$fresh\" RENAME TO \"$DB\""
  SCRATCH_DB=
  say "Listo en $(($(date +%s) - STARTED)) s. La base anterior quedó como $previous."
  [ "$(check_files "$DB" "$FILES")" -eq 0 ] || say "Aviso: faltan archivos que la base menciona."
}

# --- Horario ------------------------------------------------------------------------------

# Toca si no hay uno desde la última vez que dieron las BACKUP_HOUR. Así, si la computadora
# estaba apagada a esa hora, se hace al encenderla.
is_due() {
  local last slot
  last=$(newest)
  [ -n "$last" ] || return 0
  slot=$(date -d "today $HOUR:00" +%s)
  [ "$(date +%s)" -ge "$slot" ] || slot=$(date -d "yesterday $HOUR:00" +%s)
  [ "$(taken_at "$last")" -lt "$slot" ]
}

schedule() {
  mkdir -p "$BACKUPS"
  if ! has_key; then
    write_status key
    say "Respaldos apagados: falta BACKUP_KEY en .env (docs/operacion/respaldos.md)."
    return
  fi
  say "Respaldos a las $HOUR:00. Se conservan $KEEP_DAYS días y $KEEP_WEEKS semanas."
  while true; do
    if ! is_due; then
      sleep 300 & wait $!
    # En otro proceso: una falla no detiene el horario.
    elif ! bash "$0" respaldar; then
      say "Se intentará de nuevo en una hora."
      sleep 3600 & wait $!
    fi
  done
}

case "${1:-}" in
  programar) schedule ;;
  respaldar) backup ;;
  listar)
    while IFS= read -r name; do
      echo "$name  $(du -sh "$BACKUPS/$name" | cut -f1)  $(field "$name" files) archivos"
    done < <(names) ;;
  verificar)
    need_key
    name=$(pick "${2:-}")
    verify "$BACKUPS/$name"
    say "El respaldo $name está completo." ;;
  ensayar) rehearse "${2:-}" ;;
  restaurar) restore "${2:-}" ;;
  *) sed -n '4,11p' "$0" | sed 's/^# \{0,3\}//'; exit 2 ;;
esac
