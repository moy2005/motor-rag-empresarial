# Modelo de datos: dependencias funcionales

Revisión de normalización de cada tabla del [plan](../../PLAN.md#4-base-de-datos-y-normalización). Notación: `A → B` significa que A determina B. Se revisa al crear la migración de cada tabla.

**Criterio de FNBC:** en cada tabla, todo determinante de una dependencia no trivial es clave candidata.

## Identidad y acceso

| Tabla | Claves candidatas | Dependencias | Forma | Nota |
|---|---|---|---|---|
| `identity_user` | `id`; `lower(email)` | `id → email, full_name, platform_role, is_active, password, date_joined` | FNBC | Las dos claves se determinan mutuamente |
| `identity_session` | `session_key`; `public_id` | `session_key → session_data, expire_date, user, created_at, ip, user_agent` | FNBC | `public_id` identifica la sesión en la interfaz |
| `identity_invitation` | `id`; `token_hash`; `lower(email)` pendiente (parcial) | `id → email, full_name, platform_role, invited_by, expires_at, accepted_at, revoked_at` | FNBC | CHECK: aceptada o revocada, no ambas |
| `identity_totp_device` | `id`; `user` | `user → secret, confirmed_at, last_used_step` | FNBC | `last_used_step` impide reutilizar un código |
| `identity_backup_code` | `id`; `(user, code_hash)` | `id → used_at` | FNBC | Solo el hash del código |
| `identity_visit` | `user` | `user → role, ends_at, questions` | FNBC | Solo la tienen las cuentas temporales de la demo (ADR 0042) |
| `department` | `id`; `lower(name)`; `slug` | `id → name, slug, created_at, archived_at` | FNBC | `slug` se deriva de `name` al crear, pero después es independiente |
| `membership` | `id`; `(user, department)` | `(user, department) → id, role, created_at` | FNBC | El nombre del departamento no se repite aquí (2FN) |

## Biblioteca

| Tabla | Claves candidatas | Dependencias | Forma | Nota |
|---|---|---|---|---|
| `document` | `id` | `id → title, department, visibility, created_by, archived_at` | FNBC | El estado no se guarda: se deriva de los trabajos |
| `document_grant` | `id`; `(document, department)` y `(document, user)` parciales | `id → document, destinatario, granted_by, expires_at` | FNBC | CHECK: exactamente un destinatario |
| `file_blob` | `id`; `sha256` | `sha256 → storage_key, size_bytes, mime_type, page_count, version_count` | 3FN con desnormalización controlada | Tipo y páginas dependen del contenido, no de la versión. `version_count` se deriva de `document_version`: ver abajo |
| `document_version` | `id`; `(document, version_number)` | `id → document, file_blob, version_number, original_filename, is_active, status, status_detail, uploaded_by` | FNBC | "Una activa por documento" es un índice único parcial, no una columna en `document`. Solo una versión `ready` puede estar activa (restricción `CHECK`) |
| `tag`, `document_tag` | `id`; `lower(name)` / `(document, tag)` | `id → name` | FNBC | Etiquetas como filas (1FN) |

## Ingesta

| Tabla | Claves candidatas | Dependencias | Forma | Nota |
|---|---|---|---|---|
| `ingestion_job` | `id` | `id → version, stage, attempts, error_code, pages_done, pages_total, lease_until, requested_by, tiempos` | FNBC | Un trabajo abierto por versión: índice único parcial. `lease_until` es el plazo del intento en curso (ADR 0015) |
| `ingestion_stage_run` | `id`; `(job, stage, attempt)` | `(job, stage, attempt) → status, tiempos, error_code` | FNBC | Pendiente: llega con el reintento por etapa (PR 5 de la fase 5). Mientras, el trabajo guarda su etapa y sus intentos |
| `page` | `id`; `(version, page_number)` | `(version, page_number) → text, width, height, extraction_method, needs_ocr, boxes` | 3FN con desnormalización controlada | `needs_ocr` depende de `text` y `boxes` es una lista. Ver abajo |
| `chunking_profile` | `id`; `(strategy, max_tokens, overlap_tokens, tokenizer)` | `id → parámetros` | FNBC | Hoy uno: `structure-v1`, 500 tokens con 75 de solapamiento, tokenizador `bge-m3@5617a9f`. Otro perfil genera fragmentos aparte, no pisa los existentes |
| `chunk` | `id`; `(version, profile, chunk_index)` | `id → content, heading_path, token_count, content_hash` | 3FN con desnormalización controlada | `token_count` y `content_hash` dependen de `content`. Ver abajo. `content_tsv` llega con la búsqueda híbrida (fase 6) |
| `chunk_region` | `id`; `(chunk, region_index)` | `(chunk, region_index) → page, x0, y0, x1, y1` | FNBC | Una zona por página que toca el fragmento (1FN). Markdown y Word no tienen zonas hasta el PR 4 |
| `embedding_model` | `id`; `(provider, name)` | `id → provider, name, dimensions, is_active` | FNBC | Un solo activo (índice único parcial). bge-m3 se registra en la migración ([ADR 0016](../adr/0016-vectores-y-cache.md)) |
| `chunk_embedding` | `id`; `(chunk, embedding_model)` | `(chunk, embedding_model) → embedding` | FNBC | Las dimensiones dependen del modelo, no se repiten. Índice HNSW parcial por modelo. Se borra con su fragmento |

## Chat y evaluación

| Tabla | Claves candidatas | Dependencias | Forma | Nota |
|---|---|---|---|---|
| `conversation` | `id` | `id → user, title, created_at, archived_at` | FNBC | |
| `message` | `id`; `(conversation, sequence)` | `id → role, content, status, mode, reply_to, search_text` | FNBC | El usuario se deduce de la conversación. `status`, `mode` y `reply_to` (la pregunta que responde) solo en respuestas; `search_text` (la pregunta de seguimiento, completa) solo en preguntas (CHECK). Una pregunta puede tener varias respuestas escritas |
| `retrieval_run` | `message` | `message → embedding_model, signals` | FNBC | Solo respuestas extractivas. `signals` es JSONB histórico: números de esa búsqueda, sin texto. `embedding_model` es «proveedor/nombre», como en la neurona ([ADR 0025](../adr/0025-opiniones-y-alcance.md)) |
| `retrieval_hit` | `id`; `(run, chunk)` | `(run, chunk) → vector_rank, lexical_rank, fused_score, in_prompt` | FNBC | Pendiente: aún no se necesita |
| `ai_call` | `id` | `id → user_id, purpose, model, created_at, reserved, neurons, input_tokens, output_tokens` | FNBC | Una fila por llamada al modelo de chat, sin contenido. El gasto del día se suma, no se guarda ([ADR 0023](../adr/0023-respuesta-escrita.md)). `user_id` sin llave foránea: el gasto no cambia si la persona se da de baja |
| `generation_run` | `message`; `call` | `message → call, prompt, finish_reason, first_text_ms, duration_ms` | FNBC | Solo respuestas escritas. Modelo y tokens están en `ai_call`. `prompt` es el nombre de las instrucciones, que viven en el código y no cambian (ADR 0023) |
| `citation` | `id`; `(message, marker)` | `(message, marker) → chunk, start, end, score` | FNBC | La frase es `chunk.content[start:end]`: se calcula, no se copia, y el fragmento no cambia (ADR 0021). `chunk` en NULL si se borró su versión |
| `feedback` | `message` | `message → helpful, reason, comment` | FNBC | Sin `user`: se deduce del mensaje (3FN). Motivo y comentario solo si no sirvió (CHECK) |
| `message_department` | `id`; `(message, department)` | solo la clave | FNBC | Dónde se limitó una pregunta; sin filas, en todos (1FN) |
| `search_feedback` | `id` | `id → user, helpful, embedding_model, signals, created_at` | FNBC | La búsqueda no tiene mensaje: por eso lleva `user`. No guarda la pregunta |
| `eval_*` | por tabla | | FNBC | |
| `audit_event` | `id` | `id → actor_id, action, object_type, object_id, metadata, ip, created_at` | FNBC | Solo inserción: un trigger rechaza UPDATE y DELETE para cualquier rol. `actor_id` sin llave foránea para que el evento sobreviva a la baja de la persona. `metadata` solo admite valores simples y nunca secretos ni contenido |

## Desnormalizaciones aceptadas

| Dato | Depende de | Por qué se guarda | Qué evita la inconsistencia |
|---|---|---|---|
| `chunk.content_tsv` | `content` | Índice de texto completo | Columna generada por PostgreSQL |
| `chunk.token_count` | `content` + tokenizador del perfil | No retokenizar al armar el prompt | El fragmento es inmutable |
| `chunk.content_hash` | `content` | Reutilizar el vector de un texto idéntico y ahorrar cuota ([ADR 0016](../adr/0016-vectores-y-cache.md)) | Restricción `CHECK` con `sha256(content)` |
| `*.parameters`, `*.metadata` (JSONB) | Configuración del momento | Historial que no se consulta por campo | Esquema Pydantic versionado |

Cualquier desnormalización nueva requiere un ADR y una prueba que demuestre que no se desincroniza.

### `page.needs_ocr` y `page.boxes`

- `needs_ocr` se deriva del texto (menos de 20 caracteres visibles en un PDF). Se guarda para que el OCR (PR 4) busque las páginas pendientes con un índice, sin volver a contar.
- `boxes` guarda las cajas de texto de la página como una lista JSON `[texto, x0, y0, x1, y1]`. Rompe la 1FN a propósito: se escribe y se lee siempre completa, por página, y nunca se consulta caja por caja. La tabla normalizada es `chunk_region` (PR 2), que ubica cada fragmento con sus coordenadas.

### `file_blob.version_count`

Cuenta cuántas versiones usan un archivo, de cualquier departamento. Se deriva de `document_version`, así que rompe 3FN a propósito: RLS oculta las versiones de otros departamentos y contarlas desde la aplicación daría menos de las reales, con el riesgo de borrar un archivo que alguien más usa. Un trigger (`library_count_blob_use`) lo mantiene en cada alta, baja o cambio de versión; la aplicación nunca lo escribe. La purga borra un archivo solo cuando llega a cero.
