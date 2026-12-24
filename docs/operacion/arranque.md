# Arrancar el proyecto

Requisitos: Docker Desktop en ejecución y [uv](https://docs.astral.sh/uv/) para las herramientas de calidad.

## Encender todo

La primera vez, descarga el tokenizador de bge-m3 (17 MB, de Hugging Face). El script usa una versión fija del modelo y comprueba su huella SHA-256; el archivo queda en `var/models/`, fuera de Git. Si ya está, no hace nada.

```powershell
uv run python scripts/fetch_tokenizer.py
```

```powershell
docker compose up --build
```

Levanta PostgreSQL con pgvector, Valkey, Mailpit, las migraciones, la aplicación, el worker y beat. Funciona sin `.env`; las claves de Cloudflare hacen falta para usar la IA, también para procesar documentos. Sin ellas, `AI_PROVIDER=fake` en `.env` usa vectores simulados: sirve para probar el flujo, no para buscar en serio.

| Qué | Dónde |
|---|---|
| Aplicación | <http://localhost:8000> |
| Salud | <http://localhost:8000/health/ready> |
| Correos de prueba (Mailpit) | <http://localhost:8025> |
| PostgreSQL | `localhost:5434`, base `motor_rag` |

## Antivirus (opcional)

ClamAV revisa cada archivo antes de guardarlo ([ADR 0034](../adr/0034-antivirus-opcional.md)). No viene encendido: pide de 1 a 2 GB de memoria y baja sus firmas de internet.

1. Enciéndelo. La primera vez baja la imagen (unos 200 MB) y tarda unos minutos en cargar las firmas:

   ```powershell
   docker compose --profile antivirus up -d clamav
   ```

2. Espera a que `docker compose ps clamav` diga `healthy`.
3. Agrega `CLAMAV_ADDRESS=clamav:3310` a `.env` y reinicia la web con `docker compose up -d web`.

Desde entonces, si el antivirus se apaga o no responde, Docta no guarda ningún archivo: avisa a quien sube que lo intente más tarde. Para quitarlo, borra la línea de `.env`, reinicia la web y apágalo con `docker compose --profile antivirus stop clamav`.

En línea no hay antivirus: ClamAV no cabe en el plan gratuito de Render.

## Respaldos

Se hace uno cifrado al día si `.env` tiene `BACKUP_KEY`. Cómo encenderlos, ensayarlos y restaurar: [respaldos.md](respaldos.md).

## Primera cuenta

Nadie crea su propia cuenta: se entra por invitación. Para la primera administradora:

```powershell
docker compose run --rm web python manage.py invitar tu-correo@ejemplo.test "Tu Nombre" --rol admin
```

El correo llega a Mailpit; abre el enlace y elige una contraseña.

Después, desde el menú de la cuenta:

| Pantalla | Quién la ve | Para qué |
|---|---|---|
| Personas | Administración | Invitar, desactivar, reactivar y cambiar el rol de plataforma |
| Departamentos | Administración y responsables | Crear, renombrar y archivar; agregar miembros con su rol |
| Bitácora | Administración y auditoría | Consultar con filtros y exportar a CSV |

Apagar: `docker compose down`. Borrar también los datos: `docker compose down -v`; antes, haz un [respaldo](respaldos.md).

## Datos de ejemplo

Una empresa ficticia con 40 documentos, la misma que usa la evaluación (ver `evals/README.md`):

```powershell
docker compose run --rm web python manage.py cargar_corpus
```

## Volver a procesar

Cuando mejora la lectura de archivos, los documentos publicados conservan el texto anterior hasta que se vuelven a procesar. Siguen disponibles mientras tanto:

```powershell
docker compose restart worker
```

```powershell
docker compose exec worker python manage.py reprocesar
```

Por defecto toma PDF y Word; `--tipo` elige otros. Solo gasta cuota de IA en el texto que cambió.

## Pruebas

```powershell
docker compose run --rm tests
```

Word y OCR con LibreOffice y Tesseract reales, en la imagen del extractor y sin red:

```powershell
docker compose --profile test run --rm extractor-tests
```

Recorrido completo en un navegador: subir, preguntar y abrir la cita, con accesibilidad en cada pantalla. La primera vez descarga Chromium:

```powershell
docker compose --profile test run --rm e2e
```

Incluye 29 pantallas con datos extremos (`tests/e2e/extremes.py`): palabras de 150 letras, otros alfabetos, HTML pegado, 130 documentos, 125 personas. Cada una se mide a 1440, 768, 375 y 320 px, en claro u oscuro: nada se sale, se corta ni se encima, ninguna palabra corta se parte y axe no encuentra problemas de WCAG 2.2 AA (a 320 px no se corre axe). Para guardar además una foto de cada una en `var/pantallas/`:

```powershell
docker compose --profile test run --rm -e PANTALLAS=var/pantallas -e COMPLETAS=1 e2e pytest tests/e2e/test_extremes.py -p no:cacheprovider
```

## Calidad, igual que en CI

```powershell
uv sync
```

```powershell
uv run ruff check .
```

```powershell
uv run ruff format --check .
```

```powershell
uv run mypy src config tests scripts
```

```powershell
uv run lint-imports
```

Revisión automática antes de cada commit, una sola vez:

```powershell
uv run pre-commit install
```

## Base de datos

| Rol | Uso |
|---|---|
| `motor_migrator` | Dueño de las tablas. Migraciones y pruebas |
| `motor_app` | La aplicación. Lee y escribe, pero no cambia la estructura ni omite RLS |
| `motor_worker` | El worker de ingesta. Omite RLS, con permisos tabla por tabla ([ADR 0015](../adr/0015-ingesta-y-rol-del-worker.md)) |
| `motor_search` | Sin inicio de sesión. Dueño de las funciones de búsqueda por palabras y por código, que aplican la regla de lectura por su cuenta ([ADR 0019](../adr/0019-velocidad-de-busqueda.md)) |
| `postgres` | Solo para crear roles y extensiones al iniciar el contenedor |

Los roles se crean en `infra/postgres/init/01-roles.sh` la primera vez que arranca el volumen. Para recrearlos hay que borrar el volumen.

Si tu volumen es anterior a la fase 5, crea el rol del worker una vez, antes de migrar:

```powershell
docker compose exec db psql -U postgres -c "CREATE ROLE motor_worker LOGIN BYPASSRLS PASSWORD 'motor_worker_local'; GRANT motor_worker TO motor_migrator;" -c "GRANT USAGE ON SCHEMA public TO motor_worker;" -d motor_rag
```

Si tu volumen es anterior a la fase 6 (PR 4), crea el rol de búsqueda una vez, antes de migrar:

```powershell
docker compose exec db psql -U postgres -c "CREATE ROLE motor_search NOLOGIN BYPASSRLS; GRANT motor_search TO motor_migrator;" -c "GRANT USAGE ON SCHEMA public TO motor_search;" -d motor_rag
```

## La imagen que se publica

En línea, todo corre en un contenedor ([ADR 0039](../adr/0039-un-solo-contenedor.md)). Para construirla y probarla con el tope de memoria de Render (tarda unos 3 minutos; usa una base propia y la borra):

```powershell
docker build --target single -t docta-unico .
```

```powershell
& "C:\Program Files\Git\bin\bash.exe" tests/unico/probar.sh docta-unico
```

## Changelog

```powershell
uvx git-cliff -o CHANGELOG.md
```
