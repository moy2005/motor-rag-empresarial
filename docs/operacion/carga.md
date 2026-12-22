# Pruebas de velocidad

Las metas del plan: una búsqueda tarda menos de **500 ms (p95)** con 100,000 fragmentos, el primer texto del chat menos de **3 s (p95)** y un PDF de 100 páginas queda listo en menos de **2 minutos**. La búsqueda, las pantallas y el PDF se miden en una base aparte, `motor_rag_carga`, con datos sintéticos. Nunca toca `motor_rag` ni corre en CI.

## Qué genera

`infra/postgres/carga/generar.sql`, como superusuario:

- 4 personas (`carga-uno`, `carga-cinco`, `carga-acceso` y un dueño) y 20 departamentos.
- 2,000 documentos: 60 % de departamento, 25 % de toda la organización y 15 % restringidos, 40 de ellos compartidos con `carga-acceso`.
- 100,000 fragmentos de 60 a 120 palabras, con un vocabulario de 5,000 palabras y frecuencias como las de un texto real (Zipf). Uno de cada 50 lleva un código.
- Una página por cada dos fragmentos y el rectángulo de cada uno, como en un PDF.
- Un vector por fragmento, cerca del centro de su documento, y el índice HNSW.

`actividad.sql` agrega un año de uso para medir las pantallas: 500 personas, 200,000 eventos en la bitácora, 50,000 llamadas a la IA, 10,000 conversaciones y un trabajo de ingesta por documento.

La búsqueda y las pantallas se miden con la IA simulada (sin cuota ni red). Por eso el script renombra el modelo de los vectores a `fake/palabras-1024`.

## Comandos

Crear la base (borra la anterior si existe):

```powershell
Get-Content infra/postgres/carga/crear.sql | docker compose exec -T db psql -v ON_ERROR_STOP=1 -U postgres -d postgres
```

Migrar:

```powershell
docker compose --profile test run --rm -e DJANGO_SETTINGS_MODULE=config.settings.local tests sh -c 'DATABASE_URL="${DATABASE_URL%/*}/motor_rag_carga" python manage.py migrate'
```

Generar los datos (unos 8 minutos y 2.6 GB; casi todo es el índice de vectores). No corras otra cosa pesada al mismo tiempo:

```powershell
Get-Content infra/postgres/carga/generar.sql | docker compose exec -T db psql -v ON_ERROR_STOP=1 -U postgres -d motor_rag_carga
```

```powershell
Get-Content infra/postgres/carga/actividad.sql | docker compose exec -T db psql -v ON_ERROR_STOP=1 -U postgres -d motor_rag_carga
```

Medir la búsqueda, conectado como la aplicación (`motor_app`, con RLS):

```powershell
docker compose --profile test run --rm -e DJANGO_SETTINGS_MODULE=config.settings.local -e AI_PROVIDER=fake tests sh -c 'DATABASE_URL="postgres://motor_app:${MOTOR_APP_PASSWORD:-motor_app_local}@db:5432/motor_rag_carga" python manage.py medir_busqueda'
```

`medir_busqueda` hace 60 búsquedas por persona (`--preguntas`), con preguntas de oficina armadas con una semilla fija (`--semilla`), después de 5 de calentamiento. Imprime p50, p95 y máximo por persona y en total. Corre la medición dos veces: la primera, con la caché de la base fría, da tiempos más altos.

Medir las pantallas: el mismo comando con `medir_pantallas` en vez de `medir_busqueda`. Con `--sql` muestra la consulta más lenta de cada una.

Medir un PDF de 100 páginas con Cloudflare y el extractor de verdad (unas 100 neuronas):

```powershell
docker compose exec -e LIBRARY_STORAGE_DIR=/tmp/carga web sh -c 'DATABASE_URL="postgres://motor_migrator:${MOTOR_MIGRATOR_PASSWORD:-motor_migrator_local}@db:5432/motor_rag_carga" python manage.py medir_ingesta'
```

Medir el chat con Cloudflare, sobre el corpus ficticio de la base de desarrollo (unas 800 neuronas; no guarda conversaciones):

```powershell
docker compose exec web python manage.py medir_chat
```

Borrar la base al terminar:

```powershell
docker compose exec db psql -U postgres -c "DROP DATABASE motor_rag_carga"
```

## Búsqueda

| Fecha | Cambio | p50 | p95 |
|---|---|---|---|
| 2026-12-16 | Políticas con `library_document_readable` | 8.7 s | 18 s |
| 2026-12-16 | Políticas como expresión y sin JIT | 657 ms | 1.6 s |
| 2026-12-16 | Funciones de búsqueda que usan sus índices | 258 ms | 336 ms |
| 2026-12-21 | Repetida en la fase 9, sin cambios | 370 ms | 516 ms |
| 2026-12-21 | Permisos de los vectores revisados uno por uno | **172 ms** | **246 ms** |

La última fila es la más lenta de tres corridas con la caché caliente. Con la caché fría, la primera corrida dio 584 ms. Detalle en los ADR [0019](../adr/0019-velocidad-de-busqueda.md) y [0036](../adr/0036-velocidad-fase-9.md).

## Pantallas, documentos y chat

Medido el 2026-12-21, en la computadora de desarrollo.

| Qué | Resultado | Meta |
|---|---|---|
| Pantallas (15), p95 | 14 en menos de 240 ms; «Operación», 1.05 s | 500 ms |
| PDF de 100 páginas con texto, con Cloudflare | 13 s (8.6 s son los vectores) | 2 min |
| Primer texto escrito del chat, p95 de 30 preguntas | 1.9 s y 0.6 s en dos corridas (p50 0.6 s) | 3 s |
| Frases de los documentos, p95 de 30 preguntas | 5.5 s con tandas seguidas y 5.4 s a la vez (p50 1.9 y 1.8 s) | sin meta |
| JavaScript total, comprimido | 22 KB | 40 KB |

- **«Operación» tarda 1 segundo a propósito:** pregunta a los workers y espera a que contesten todos.
- **Las frases son lo primero que se ve al preguntar**, y las más lentas pasan de 5 s. Casi todo es la espera a Cloudflare, así que pedir las tandas a la vez casi no cambió el total.
- **El primer texto** cuenta desde que se pide la respuesta escrita, con su botón, hasta que llega el primer pedazo del modelo, con la búsqueda incluida. No cuenta la red entre el navegador y Docta.
- **El PDF** es sintético, de unas 320 palabras por página y sin escanear.
- **En línea será distinto:** el plan gratuito de Render tiene mucho menos procesador y memoria. Se mide en la fase 10.

