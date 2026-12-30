# Crear los roles de la base sin superusuario

Docta usa cuatro roles (ADR 0010, 0015 y 0019). En Docker y en CI se crean solos al iniciar una base nueva, con `infra/postgres/init/01-roles.sh`. Para Neon, lo hace todo `docker compose run --rm preparar-neon` ([publicar.md](publicar.md)). Este documento explica qué hace, por si usas otra base que no da superusuario.

## Qué hace falta

- Un rol con `CREATEROLE`, `CREATEDB` y `BYPASSRLS`. En Neon, el dueño del proyecto (`neondb_owner`) los tiene, en proyectos creados después de agosto de 2023.
- PostgreSQL 16 o posterior.
- `psql`. En Windows puede usarse el de Docker: `docker compose exec db psql "<cadena de conexión>"`.

## Pasos

1. Como el dueño, en la base `postgres`, crea los roles y la base. Las contraseñas se escriben en la terminal y no quedan en el repositorio:

   ```powershell
   psql "<cadena del dueño, base postgres>" -v migrator_pw=... -v app_pw=... -v worker_pw=... -f infra/postgres/init/roles.psql
   ```

2. Como el dueño, en la base `motor_rag`, instala las extensiones:

   ```powershell
   psql "<cadena del dueño, base motor_rag>" -c "CREATE EXTENSION vector" -c "CREATE EXTENSION unaccent" -c "CREATE EXTENSION pg_trgm"
   ```

3. Como `motor_migrator`, en la base `motor_rag`, da los permisos:

   ```powershell
   psql "<cadena de motor_migrator, base motor_rag>" -f infra/postgres/init/database.psql
   ```

4. Corre las migraciones con `motor_migrator`.

## Comprobar

```sql
SELECT rolname, rolsuper, rolbypassrls, rolcanlogin FROM pg_roles WHERE rolname LIKE 'motor_%';
```

Ninguno es superusuario. `motor_worker` y `motor_search` omiten RLS y `motor_search` no puede iniciar sesión.

La aplicación nunca usa al dueño del proyecto: ese rol omite RLS.
