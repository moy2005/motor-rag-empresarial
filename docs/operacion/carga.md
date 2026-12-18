# Prueba de velocidad con 100,000 fragmentos

La meta del plan: una búsqueda tarda menos de **500 ms (p95)** con 100,000 fragmentos. Se mide en una base aparte, `motor_rag_carga`, con datos sintéticos. Nunca toca `motor_rag` ni corre en CI.

## Qué genera

`infra/postgres/carga/generar.sql`, como superusuario:

- 4 personas (`carga-uno`, `carga-cinco`, `carga-acceso` y un dueño) y 20 departamentos.
- 2,000 documentos: 60 % de departamento, 25 % de toda la organización y 15 % restringidos, 40 de ellos compartidos con `carga-acceso`.
- 100,000 fragmentos de 60 a 120 palabras, con un vocabulario de 5,000 palabras y frecuencias como las de un texto real (Zipf). Uno de cada 50 lleva un código.
- Un vector por fragmento, cerca del centro de su documento, y el índice HNSW.

La medición usa la IA simulada (sin cuota ni red). Por eso el script renombra el modelo de los vectores a `fake/palabras-1024`.

## Comandos

Crear la base (borra la anterior si existe):

```powershell
Get-Content infra/postgres/carga/crear.sql | docker compose exec -T db psql -v ON_ERROR_STOP=1 -U postgres -d postgres
```

Migrar:

```powershell
docker compose --profile test run --rm -e DJANGO_SETTINGS_MODULE=config.settings.local tests sh -c 'DATABASE_URL="${DATABASE_URL%/*}/motor_rag_carga" python manage.py migrate'
```

Generar los datos (unos 15 minutos y 1.7 GB):

```powershell
Get-Content infra/postgres/carga/generar.sql | docker compose exec -T db psql -v ON_ERROR_STOP=1 -U postgres -d motor_rag_carga
```

Medir, conectado como la aplicación (`motor_app`, con RLS):

```powershell
docker compose --profile test run --rm -e DJANGO_SETTINGS_MODULE=config.settings.local -e AI_PROVIDER=fake tests sh -c 'DATABASE_URL="postgres://motor_app:${MOTOR_APP_PASSWORD:-motor_app_local}@db:5432/motor_rag_carga" python manage.py medir_busqueda'
```

`medir_busqueda` hace 60 búsquedas por persona (`--preguntas`), con preguntas de oficina armadas con una semilla fija (`--semilla`), después de 5 de calentamiento. Imprime p50, p95 y máximo por persona y en total. Corre la medición dos veces: la primera, con la caché de la base fría, da tiempos más altos.

Borrar la base al terminar:

```powershell
docker compose exec db psql -U postgres -c "DROP DATABASE motor_rag_carga"
```

## Resultados

| Fecha | Cambio | p50 | p95 |
|---|---|---|---|
| 2026-12-16 | Políticas con `library_document_readable` | 8.7 s | 18 s |
| 2026-12-16 | Políticas como expresión y sin JIT | 657 ms | 1.6 s |
| 2026-12-16 | Funciones de búsqueda que usan sus índices | **258 ms** | **336 ms** |

Detalle en el [ADR 0019](../adr/0019-velocidad-de-busqueda.md).
