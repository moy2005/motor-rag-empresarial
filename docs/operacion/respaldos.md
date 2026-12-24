# Respaldar y restaurar

Docta hace un respaldo cifrado al día con la base y los documentos. Las decisiones están en el [ADR 0038](../adr/0038-respaldos.md).

## Encenderlos (una sola vez)

1. Crea la clave. El comando la escribe en `.env` sin mostrarla, y no hace nada si ya hay una:

   ```powershell
   if (Select-String -Path .env -Pattern '^BACKUP_KEY=.' -Quiet) { 'Ya hay una clave' } else { $b = New-Object byte[] 30; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b); Add-Content .env "`nBACKUP_KEY=$([Convert]::ToBase64String($b))"; 'Clave creada' }
   ```

2. Guarda la clave en tu gestor de contraseñas. Abre el archivo y copia lo que sigue a `BACKUP_KEY=`. **Sin ella, un respaldo no se puede abrir.** Si `.env` tiene `DJANGO_SECRET_KEY`, guárdala también: descifra la verificación en dos pasos.

   ```powershell
   notepad .env
   ```

3. Enciende el servicio. El primer respaldo se hace enseguida:

   ```powershell
   docker compose up -d respaldos
   ```

4. Comprueba que terminó en **Gestión → Operación**, o con:

   ```powershell
   docker compose logs respaldos
   ```

Estos pasos son para la instalación local; los de la versión en línea llegan en la fase 10. Los respaldos quedan en `respaldos/`, dentro del proyecto y fuera de Git. **Están en el mismo disco que los datos:** eso protege de un error, no de un disco dañado o un robo. Copia la carpeta a una memoria USB o a la nube de vez en cuando (va cifrada), o apunta `BACKUP_DIR` a otro disco en `.env`, por ejemplo `BACKUP_DIR=E:/respaldos-docta`.

## Uso

| Para | Comando |
|---|---|
| Respaldar ahora | `docker compose run --rm respaldos respaldar` |
| Ver los que hay | `docker compose run --rm respaldos listar` |
| Revisar uno completo | `docker compose run --rm respaldos verificar <nombre>` |
| Ensayar una restauración | `docker compose run --rm respaldos ensayar <nombre>` |

Sin nombre, `verificar` y `ensayar` usan el más reciente. El ensayo usa una base temporal y no toca nada: conviene hacerlo una vez al mes.

Opciones de `.env`: `BACKUP_HOUR` (3), `BACKUP_KEEP_DAYS` (7), `BACKUP_KEEP_WEEKS` (4), `BACKUP_TIMEZONE` (`America/Mexico_City`).

## Restaurar

1. Si es otra computadora: descarga el proyecto, crea `.env` con la misma `BACKUP_KEY` (y `DJANGO_SECRET_KEY`, si había) y copia tus respaldos a la carpeta `respaldos/`.
2. Detén lo que usa la base y enciende solo la base:

   ```powershell
   docker compose stop web worker beat respaldos
   ```

   ```powershell
   docker compose up -d --wait db
   ```

3. Elige uno y restáuralo:

   ```powershell
   docker compose run --rm respaldos listar
   ```

   ```powershell
   docker compose run --rm restaurar <nombre>
   ```

4. Enciende todo. Las migraciones que falten se aplican solas:

   ```powershell
   docker compose up -d
   ```

5. Entra (todas las sesiones se cierran) y revisa. Si alguien eliminó documentos después de ese respaldo, vuelve a eliminarlos.
6. La base anterior sigue ahí con el nombre que mostró el comando. Cuando todo esté bien, bórrala:

   ```powershell
   docker compose exec db dropdb -U postgres <motor_rag_anterior_…>
   ```

## Sin Docta

Con `gpg`, `pg_restore` 17 y `tar`, en cualquier computadora. `gpg` pide la clave:

```sh
gpg --decrypt base.dump.gpg > base.dump
gpg --decrypt archivos.tar.gpg | tar -x
```

Cada documento se llama como su huella SHA-256; su nombre original está en la tabla `document_version`.

## Ensayo del 2026-12-22

Se simuló perderlo todo: base nueva y vacía, sin documentos, en un proyecto aparte.

| Datos | Respaldo | Tamaño | Restauración |
|---|---|---|---|
| Los de desarrollo: 49 documentos, 50 archivos | 8 s | 39 MB | De 6 a 15 s, más 9 s de crear la base |
| 20,000 fragmentos en 2,000 documentos, sin archivos | 16 s | 105 MB | 69 s, casi todo rehacer el índice de vectores |

Después de restaurar se comparó con el original: mismas cantidades en las tablas principales, y mismas funciones, permisos y políticas. La aplicación entró, mostró la biblioteca y descargó un documento. Con 100,000 fragmentos no se midió.

El tiempo no incluye instalar Docker ni descargar las imágenes en una computadora nueva.

`tests/respaldos/probar.sh` repite el recorrido con datos falsos en cada pull request, incluidas una clave equivocada, un byte cambiado y un archivo dañado:

```powershell
docker compose --profile test run --rm respaldos-tests
```
