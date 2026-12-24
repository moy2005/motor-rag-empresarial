# Motor RAG Empresarial: plan de desarrollo

Plataforma privada de búsqueda semántica y chat sobre documentos internos, con permisos por departamento y citas verificables (Proyecto 1 del documento de propuestas).

Fecha del plan: 14 de diciembre de 2026.

**Contenido**

1. Producto y alcance
2. Correcciones a la propuesta original
3. Arquitectura
4. Base de datos y normalización
5. Pipelines de ingesta y consulta
6. Patrones y reglas de código
7. Seguridad, privacidad y ofuscación
8. Diseño de interfaz
9. Calidad: pruebas, evaluación y métricas
10. Fases
11. Skills por fase
12. Riesgos y decisiones abiertas

---

## 1. Producto y alcance

**Problema.** Los empleados no encuentran respuestas en contratos, manuales y políticas. La búsqueda exacta falla con sinónimos, y subir los documentos a herramientas públicas los expone.

**Promesa.** Cada respuesta se apoya en documentos que la persona puede leer, y cada afirmación lleva a la página exacta de donde salió. Si la información no está, el sistema lo dice.

### Roles

El rol se asigna **por departamento**: alguien puede ser editor en Legal y lector en RH.

| Rol | Ámbito | Puede |
|---|---|---|
| Lector | Departamento | Consultar el chat y abrir documentos permitidos |
| Editor | Departamento | Lo anterior, más subir, versionar y reprocesar documentos |
| Responsable | Departamento | Lo anterior, más gestionar miembros, accesos y archivado |
| Administrador | Plataforma | Gestionar usuarios, departamentos y modelos. **No ve contenido por defecto** |
| Auditor | Plataforma | Consultar la bitácora, sin ver el contenido |

### Funciones

| Módulo | Incluye |
|---|---|
| Acceso | Inicio de sesión, invitaciones, recuperación de contraseña, 2FA (TOTP), sesiones activas |
| Organización | Departamentos, membresías, roles |
| Biblioteca | Carga múltiple, versiones, etiquetas, visibilidad, accesos con vencimiento, archivado, purga |
| Ingesta | PDF, DOCX y Markdown, OCR, progreso en vivo, reintento por etapa, diagnóstico de errores |
| Búsqueda | Resultados híbridos sin LLM, con filtros |
| Chat | Streaming, citas, visor con resaltado, historial, acotar a documentos, detener, regenerar, valorar |
| Administración | Uso, calidad, cobertura documental, preguntas sin respuesta, modelos |
| Auditoría | Bitácora inmutable con filtros y exportación |
| Evaluación | Preguntas de referencia, comparación de configuraciones |

**Fuera de la versión 1:** varias empresas en una instalación, SSO/SAML, app móvil nativa, conectores (Drive, SharePoint), edición de documentos, agentes que ejecuten acciones.

### Requisitos no funcionales

Son objetivos iniciales. Se confirman o ajustan con mediciones en las fases 6 y 9.

| Atributo | Objetivo |
|---|---|
| Fugas entre departamentos | 0 en toda la suite de autorización |
| Búsqueda híbrida (sin LLM) | p95 < 500 ms con 100,000 fragmentos |
| Primer token del chat | p95 < 3 s con Cloudflare y el servicio despierto |
| Ingesta | PDF de 100 páginas con texto en < 2 min |
| Accesibilidad | WCAG 2.2 AA |
| Arranque | `docker compose up --build`, con una clave gratuita de Cloudflare. Sin clave arranca con una IA simulada |
| **Costo** | **$0 al mes** hasta que haya uso real. Ningún servicio puede generar cargos automáticos |

---

## 2. Correcciones a la propuesta original

La propuesta es una buena base, pero estos puntos causarían problemas reales. Cada uno será un ADR (registro de decisión de arquitectura).

| Propuesta | Problema | Decisión |
|---|---|---|
| `VectorField(1536)` para todos los modelos | Los modelos tienen dimensiones distintas, y sus vectores no son comparables entre sí | `vector(1024)` fijo, tabla de embeddings ligada al modelo y reindexación para cambiarlo |
| `nomic-embed-text` | Su versión habitual está orientada al inglés | `bge-m3`: multilingüe y de 1024 dimensiones. `text-embedding-3-small` puede reducirse a 1024 |
| PyMuPDF | Licencia AGPL o comercial: limita distribuirlo como software cerrado | `pypdfium2` para texto y coordenadas; las tablas se reconocen con esas coordenadas (ADR 0024) |
| `WHERE department_id IN (...)` junto a HNSW | HNSW aplica el filtro **después** de recorrer el índice y puede devolver muy pocos resultados | Iterative scan de pgvector ≥ 0.8, con recall medido por perfil de permisos |
| `on_delete=CASCADE` en departamento | Borrar un departamento borraría todos sus documentos | `PROTECT` y archivado |
| `auth.User` directo | Cambiarlo después de migrar es muy costoso | Usuario propio desde la primera migración |
| Estado dentro de `Document` | Mezcla el documento con el proceso y pierde el historial | Tablas de versiones, trabajos y etapas |
| Un solo nivel de permiso | No contempla compartir ni restringir | Visibilidad, accesos explícitos y roles |
| "Archivo y página" para todo | DOCX y Markdown no tienen páginas fijas | DOCX se convierte a PDF canónico; Markdown se cita por sección |
| 4 semanas | No alcanza para un producto completo con pruebas | 11 fases, con una demo útil al cerrar la fase 7 |

---

## 3. Arquitectura

### Estilo

**Monolito modular con puertos y adaptadores en los bordes.** Un equipo pequeño no gana nada con microservicios, y la ingesta ya escala por separado como proceso worker. Los límites entre módulos se verifican en CI con `import-linter`.

```mermaid
flowchart LR
  U[Navegador<br/>HTML + HTMX] -->|HTTPS| N[Nginx]
  N --> W[Django<br/>páginas y API]
  N -->|WebSocket| A[Django Channels<br/>progreso y streaming]
  W --> P[(PostgreSQL<br/>+ pgvector)]
  A --> P
  W -->|tareas| R[(Redis)]
  R --> C1[Worker: extracción y OCR]
  R --> C2[Worker: embeddings]
  B[Celery Beat] --> R
  C1 --> P
  C2 --> P
  C1 --> S[(Almacén de archivos)]
  W --> S
  C2 --> M[Cloudflare Workers AI]
  A --> M
  C1 -->|progreso| R
  R --> A
```

### Tecnologías

Versiones comprobadas en PyPI y npm el 14/12/2026; se fijan con lockfile en la fase 1.

| Capa | Elección | Motivo |
|---|---|---|
| Lenguaje | Python 3.13 en contenedor | Mejor compatibilidad de librerías que 3.14, instalada en el equipo |
| Backend | Django 5.2 LTS, DRF 3.18 | LTS con soporte hasta abril de 2028. Django 6.1 existe, pero no es LTS |
| Base de datos | PostgreSQL 17 + pgvector 1.0 (imagen `pgvector/pgvector:pg17`) | Datos, vectores y texto completo en una sola transacción |
| Colas | Celery 5.x + Redis | Ingesta fuera de la petición HTTP |
| Tiempo real | Channels 4 | Progreso y streaming |
| Interfaz | Plantillas de Django + HTMX | Todo el HTML se genera en Python. HTMX actualiza partes de la página sin escribir JavaScript |
| Componentes | django-cotton | Botones, tablas y campos reutilizables como plantillas |
| Estilos | CSS propio con tokens, capas y anidamiento | Sin compilación ni descargas (ADR 0012) |
| Visor | Páginas convertidas a imagen con `pypdfium2` | El resaltado es HTML colocado con las coordenadas de `chunk_region`. No hace falta pdf.js |
| Gráficas | SVG generado en el servidor | Sin librería de gráficas en el navegador |
| API externa | DRF + drf-spectacular | Integraciones de terceros. La interfaz no depende de ella |
| IA | Cloudflare Workers AI: LLM + `bge-m3` | La misma IA en desarrollo y en línea, sin costo. El LLM se elige midiendo en la fase 6, empezando por `gpt-oss-20b` (provisional) y Gemma 4 26B |
| Dependencias | `uv` | Un solo gestor y un solo lockfile |

### Interfaz en Python

- Cada vista devuelve la página completa o, si la petición viene de HTMX, solo el fragmento que cambia. Ambas usan la misma plantilla y el mismo caso de uso.
- El streaming del chat y el progreso de ingesta llegan por WebSocket como fragmentos HTML creados en Channels.
- Formularios, validación, permisos y textos viven solo en Django. No hay estado ni reglas duplicadas en el navegador.
- Menús, diálogos y desplegables usan elementos nativos (`dialog`, `popover`, `details`).
- **JavaScript propio:** un archivo pequeño, sin compilación, para lo que HTML no resuelve: mantener el desplazamiento durante el streaming, devolver el foco y atajos de teclado. Meta: menos de 150 líneas. HTMX se aloja en el propio proyecto.
- Navegación, formularios y biblioteca funcionan también sin JavaScript. El chat en vivo sí lo necesita.

### Módulos

| Módulo | Responsabilidad | Puede depender de |
|---|---|---|
| `shared` | Tipos base, errores, reloj, identificadores | Ninguno |
| `audit` | Bitácora | `shared` |
| `identity` | Usuarios, sesiones, 2FA | `shared`, `audit` |
| `access` | Departamentos, membresías y **política de lectura** | `identity` |
| `library` | Documentos, versiones, archivos, accesos | `access` |
| `ingestion` | Extracción, fragmentación, embeddings | `library`, `ai` |
| `ai` | Puertos y adaptadores de modelos | `shared` |
| `retrieval` | Búsqueda híbrida autorizada | `access`, `library`, `ingestion`, `ai` |
| `chat` | Conversaciones, generación, citas | `retrieval`, `ai` |
| `evaluation` | Calidad del RAG | `retrieval`, `chat`; para cargar el corpus ficticio, las API de `identity`, `access` y `library` |

`insights` (paneles) solo lee de los demás módulos. Ninguno depende de él.

### Estructura del repositorio

```text
motor-rag-empresarial/
├── config/settings/{base,local,test,production}.py
├── src/motor_rag/
│   ├── shared/
│   └── <modulo>/
│       ├── domain/          # reglas puras, sin Django
│       ├── application/     # casos de uso, puertos, DTO
│       ├── infrastructure/  # models, migrations, adaptadores, tareas
│       ├── interface/
│       │   ├── web/         # vistas, formularios y templates/
│       │   ├── api/         # serializers y endpoints DRF
│       │   └── ws/          # consumers
│       └── api.py           # única entrada para otros módulos
├── ui/
│   ├── templates/           # base, layouts y cotton/ (componentes)
│   └── static/              # css/ (tokens y componentes), HTMX, fuentes, iconos y app.js
├── tests/{unit,integration,authorization,contract,e2e}/
├── evals/            # corpus ficticio y preguntas de referencia
├── infra/            # Dockerfiles, compose, nginx, backups
├── docs/{adr,arquitectura,operacion}/
├── PRODUCT.md  DESIGN.md  CLAUDE.md  README.md
└── .github/workflows/
```

Un módulo simple, como `audit`, no necesita las cuatro capas. Se crean cuando hay lógica que separar.

### Publicación sin costo

Se publica con `git push` a GitHub. Límites consultados el 14/12/2026; se vuelven a comprobar en las fases 0 y 10.

| Pieza | En tu equipo | En internet | Límite gratuito |
|---|---|---|---|
| Aplicación | Docker | Render, plan gratuito | Se duerme tras 15 min sin visitas y tarda cerca de 1 min en despertar |
| Base de datos y vectores | PostgreSQL | Neon, plan gratuito | 1 GB. La base gratuita de Render no sirve: caduca a los 30 días |
| IA | Cloudflare Workers AI | Cloudflare Workers AI | 10,000 neuronas al día entre ambos ambientes: unas 70 a 100 preguntas según el modelo (estimado). Al agotarse, falla sin cobrar |
| Tareas en segundo plano | Workers de Celery | El mismo worker, dentro del mismo contenedor que la web (ADR 0039) | Render no ofrece workers gratuitos |
| Archivos | Disco local | Cloudinary, 10 MB por archivo (ADR 0040) | Render borra su disco al dormirse |

**Consecuencias de diseño**

- El software está **completo** en línea; lo limitado es el alojamiento gratuito: archivos pequeños, cuota diaria por usuario y unos 20,000 fragmentos como máximo (estimación, por medir). La meta de 100,000 se prueba en local.
- OCR y conversión de DOCX se hacen en local mientras el alojamiento sea gratuito.
- Cada trabajo se guarda en la base y puede reanudarse si el servicio se duerme a la mitad.
- Agotar la cuota de IA muestra un aviso claro. La búsqueda léxica sigue funcionando.
- Local y en línea usan el mismo `bge-m3`: los documentos procesados en local sirven en línea sin reindexar.
- La evaluación completa (100 preguntas) puede gastar casi toda la cuota de un día: se ejecuta a propósito, nunca en CI.
- Mientras se use el plan gratuito, solo documentos ficticios o no confidenciales: las preguntas y fragmentos pasan por Cloudflare.

**Paso a pago, cuando haya uso real**

Se cambia configuración, no código. Orden sugerido:

1. Aplicación de Render siempre encendida.
2. Worker de Celery y Redis propios: habilitan OCR, DOCX y archivos grandes en línea.
3. Base de datos con más espacio y respaldos automáticos.
4. Más cuota de IA, o un proveedor con condiciones de privacidad adecuadas para documentos confidenciales.

Los precios se revisan en ese momento y ningún servicio se contrata sin aprobación.

---

## 4. Base de datos y normalización

### Modelo entidad-relación

```mermaid
erDiagram
  USER ||--o{ MEMBERSHIP : tiene
  DEPARTMENT ||--o{ MEMBERSHIP : agrupa
  DEPARTMENT ||--o{ DOCUMENT : posee
  DOCUMENT ||--o{ DOCUMENT_GRANT : comparte
  DOCUMENT ||--o{ DOCUMENT_TAG : clasifica
  TAG ||--o{ DOCUMENT_TAG : etiqueta
  DOCUMENT ||--|{ DOCUMENT_VERSION : versiona
  FILE_BLOB ||--o{ DOCUMENT_VERSION : respalda
  DOCUMENT_VERSION ||--o{ INGESTION_JOB : procesa
  INGESTION_JOB ||--o{ INGESTION_STAGE_RUN : detalla
  DOCUMENT_VERSION ||--o{ PAGE : contiene
  DOCUMENT_VERSION ||--o{ CHUNK : fragmenta
  CHUNKING_PROFILE ||--o{ CHUNK : configura
  CHUNK ||--o{ CHUNK_REGION : ubica
  PAGE ||--o{ CHUNK_REGION : aloja
  CHUNK ||--o{ CHUNK_EMBEDDING : vectoriza
  EMBEDDING_MODEL ||--o{ CHUNK_EMBEDDING : genera
  USER ||--o{ CONVERSATION : inicia
  CONVERSATION ||--o{ MESSAGE : contiene
  MESSAGE ||--o| RETRIEVAL_RUN : busca
  RETRIEVAL_RUN ||--o{ RETRIEVAL_HIT : obtiene
  CHUNK ||--o{ RETRIEVAL_HIT : aparece
  MESSAGE ||--o| GENERATION_RUN : produce
  MESSAGE ||--o{ CITATION : sustenta
  CHUNK ||--o{ CITATION : fundamenta
  MESSAGE ||--o| FEEDBACK : recibe
  MESSAGE ||--o{ MESSAGE_DEPARTMENT : limita
  DEPARTMENT ||--o{ MESSAGE_DEPARTMENT : acota
  USER ||--o{ SEARCH_FEEDBACK : opina
```

### Tablas principales

| Tabla | Columnas clave | Restricciones |
|---|---|---|
| `user` | email, full_name, is_active, platform_role | Email único sin distinguir mayúsculas |
| `department` | name, slug, archived_at | Nombre y slug únicos |
| `membership` | user, department, role | Único (user, department); CHECK de rol |
| `document` | title, department, visibility, created_by, archived_at | Departamento `PROTECT`; CHECK de visibilidad |
| `document_grant` | document, department o user, granted_by, expires_at | CHECK: exactamente un destinatario |
| `file_blob` | sha256, storage_key, size_bytes, mime_type | sha256 único |
| `document_version` | document, file_blob, version_number, original_filename, is_active, uploaded_by | Único (document, version_number); índice único parcial: una activa por documento |
| `ingestion_job` | version, status, requested_by, started_at, finished_at, error_code | Índice único parcial: un trabajo en curso por versión |
| `ingestion_stage_run` | job, stage, attempt, status, tiempos, error_code | Único (job, stage, attempt) |
| `page` | version, page_number, text, width, height, extraction_method | Único (version, page_number) |
| `chunking_profile` | strategy, max_tokens, overlap_tokens, tokenizer | Combinación única; overlap < max |
| `chunk` | version, profile, chunk_index, content, heading_path, token_count, content_tsv | Único (version, profile, chunk_index) |
| `chunk_region` | chunk, page, region_index, x0, y0, x1, y1 | Coordenadas normalizadas de 0 a 1 |
| `embedding_model` | provider, name, dimensions, is_active | Único (provider, name) |
| `chunk_embedding` | chunk, embedding_model, embedding vector(1024) | Único (chunk, embedding_model) |
| `conversation` | user, title, created_at, archived_at | Índice (user, created_at) |
| `message` | conversation, sequence, role, content, status, mode, reply_to, search_text | Único (conversation, sequence) |
| `retrieval_run` | message, embedding_model, signals | Uno por respuesta extractiva (ADR 0025) |
| `retrieval_hit` | run, chunk, vector_rank, lexical_rank, fused_score, in_prompt | Único (run, chunk) |
| `ai_call` | user_id, purpose, model, reserved, neurons, tokens | Una fila por llamada; el gasto del día se suma (ADR 0023) |
| `generation_run` | message, call, prompt, finish_reason, first_text_ms, duration_ms | Uno por respuesta escrita; el prompt tiene versión en el código (ADR 0023) |
| `citation` | message, marker, chunk | Único (message, marker) |
| `feedback` | message, helpful, reason, comment | Uno por respuesta; motivo solo si no sirvió |
| `message_department` | message, department | Único (message, department); sin filas: todos (ADR 0025) |
| `search_feedback` | user, helpful, embedding_model, signals, created_at | Sin la pregunta (ADR 0025) |
| `eval_dataset`, `eval_case`, `eval_run`, `eval_result` | Preguntas, fuentes esperadas y resultados | Único (run, case) |
| `audit_event` | actor, action, object_type, object_id, metadata, ip, created_at | Solo inserción |

Las claves que salen en URL o API son UUIDv7. Las tablas internas de mucho volumen usan `bigint`.

### Cómo se cumple la normalización

| Forma | Qué exige | Aplicación aquí |
|---|---|---|
| **1FN** | Valores atómicos, sin grupos repetidos | Etiquetas, accesos y regiones son filas, no listas ni JSON |
| **2FN** | Nada depende de solo parte de una clave | El rol depende de (usuario, departamento); el nombre del departamento vive solo en `department` |
| **3FN** | Nada depende de una columna que no es clave | `size_bytes` y `mime_type` dependen del hash, por eso existe `file_blob`. El precio depende del modelo y la fecha. `feedback` no guarda usuario porque se deduce de la conversación |
| **FNBC** | Todo determinante es clave candidata | Se comprueba tabla por tabla en la fase 1, con sus dependencias funcionales en `docs/arquitectura/datos.md` |

**Datos que se calculan, no se guardan:** número de páginas, estado de un documento (último trabajo), costo de una respuesta, versión vigente (índice parcial).

**Desnormalizaciones aceptadas:**

| Dato | Motivo | Protección |
|---|---|---|
| `content_tsv` | Búsqueda de texto | Columna generada por PostgreSQL: no puede desincronizarse |
| `token_count` | Evita volver a tokenizar al armar el prompt | El fragmento es inmutable |
| `parameters`, `metadata` (JSONB) | Estructura variable que solo se consulta como historial | Esquema Pydantic versionado |

`department_id` **no** se copia a `chunk`. Solo se haría si las mediciones de la fase 6 lo justifican, con un ADR y un trigger.

### Índices

- HNSW parcial con `vector_cosine_ops`, uno por modelo de embeddings activo.
- GIN sobre `content_tsv`, con una configuración de búsqueda propia: español, sin acentos.
- GIN trigram sobre título y contenido, para códigos como `MX-409`.
- B-tree en las claves foráneas que filtran, y compuestos para listados paginados por cursor.

### Migraciones

Expandir, migrar datos y luego contraer. Los índices grandes se crean con `CONCURRENTLY`. CI falla si falta una migración.

---

## 5. Pipelines

### Ingesta

```mermaid
stateDiagram-v2
  [*] --> En_cola
  En_cola --> Validando
  Validando --> Extrayendo
  Extrayendo --> OCR: páginas sin texto
  OCR --> Fragmentando
  Extrayendo --> Fragmentando
  Fragmentando --> Vectorizando
  Vectorizando --> Publicando
  Publicando --> Indexado
  Validando --> Fallido
  Extrayendo --> Fallido
  Vectorizando --> Fallido
  Fallido --> En_cola: reintento
  Indexado --> [*]
```

1. **Validar:** tipo real del archivo (no la extensión), tamaño, páginas, cifrado, bombas ZIP en DOCX y antivirus.
2. **Extraer:** texto, coordenadas y tablas por página. DOCX pasa antes por LibreOffice sin interfaz.
3. **OCR:** solo en páginas casi sin texto, con Tesseract en español.
4. **Limpiar:** quitar encabezados y pies repetidos, unir palabras cortadas por guion.
5. **Fragmentar:** por título, párrafo y oración; unos 500 tokens con 75 de solapamiento. Las tablas no se parten por la mitad y repiten su encabezado.
6. **Vectorizar:** por lotes, omitiendo los fragmentos que ya tienen vector.
7. **Publicar:** activar la versión nueva en una sola transacción. La anterior sigue respondiendo hasta ese momento.

**Resiliencia**

- Cada etapa es idempotente: repetirla no duplica datos.
- Las tareas se despachan con `transaction.on_commit`. Una tarea periódica recupera los trabajos detenidos.
- Error transitorio (red, 429, 503): reintento exponencial con variación aleatoria. Error permanente (archivo corrupto): fallo inmediato con una explicación útil.
- Colas separadas, para que un OCR largo no bloquee los embeddings.

### Consulta

1. Autenticar, aplicar el límite de uso y guardar la pregunta.
2. Si es una pregunta de seguimiento, reescribirla como pregunta independiente.
3. Calcular el **alcance autorizado** de la persona.
4. Ejecutar la búsqueda vectorial y la léxica, ambas dentro de ese alcance.
5. Fusionar con Reciprocal Rank Fusion (`k = 60`) y diversificar por documento.
6. Si la evidencia es insuficiente, responder que no se encontró, **sin llamar al LLM**.
7. Armar el prompt con los fragmentos delimitados y numerados.
8. Transmitir la respuesta y validar que cada marcador corresponda a un fragmento enviado.
9. Guardar citas, métricas y trazas.

Consulta autorizada, simplificada:

```sql
SET LOCAL hnsw.iterative_scan = strict_order;

WITH allowed AS (
  SELECT v.id
  FROM document d
  JOIN document_version v ON v.document_id = d.id AND v.is_active
  WHERE d.archived_at IS NULL
    AND ( d.visibility = 'ORGANIZATION'
       OR (d.visibility = 'DEPARTMENT' AND d.department_id = ANY(:departments))
       OR EXISTS (SELECT 1 FROM document_grant g
                  WHERE g.document_id = d.id
                    AND (g.user_id = :user OR g.department_id = ANY(:departments))
                    AND (g.expires_at IS NULL OR g.expires_at > now())) )
),
semantic AS (
  SELECT id, row_number() OVER (ORDER BY distance) AS pos
  FROM ( SELECT c.id, e.embedding <=> :query_vector AS distance
         FROM chunk_embedding e JOIN chunk c ON c.id = e.chunk_id
         WHERE e.embedding_model_id = :model
           AND c.version_id IN (SELECT id FROM allowed)
         ORDER BY distance LIMIT 50 ) s
),
lexical AS (
  SELECT id, row_number() OVER (ORDER BY score DESC) AS pos
  FROM ( SELECT c.id, ts_rank_cd(c.content_tsv, q) AS score
         FROM chunk c, websearch_to_tsquery('es_motor_rag', :query_text) q
         WHERE c.content_tsv @@ q
           AND c.version_id IN (SELECT id FROM allowed)
         ORDER BY score DESC LIMIT 50 ) l
)
SELECT id, COALESCE(1.0/(60 + s.pos), 0) + COALESCE(1.0/(60 + l.pos), 0) AS rrf
FROM semantic s FULL JOIN lexical l USING (id)
ORDER BY rrf DESC
LIMIT 12;
```

**Detalles que suelen olvidarse**

- **Permiso revocado:** al abrir una conversación antigua se vuelve a comprobar el acceso. Si una fuente ya no está permitida, se oculta la respuesta completa, no solo la cita.
- **Historial enviado al LLM:** tampoco incluye mensajes cuyas fuentes ya no están autorizadas.
- **Caché:** la clave incluye el alcance de permisos. Nunca se comparte una respuesta entre personas con alcances distintos.
- **Desconexión:** la generación se cancela y el mensaje parcial queda como "interrumpido".
- **Reranker:** solo se incorpora si mejora las métricas lo suficiente para justificar su latencia.

---

## 6. Patrones y reglas de código

### Patrones, solo donde resuelven algo

| Patrón | Dónde | Qué resuelve |
|---|---|---|
| Adapter + puerto | `LLMProvider`, `EmbeddingProvider`, `FileStorage` | Cambiar Cloudflare por otro proveedor sin tocar casos de uso |
| Strategy | Extractores por formato, fragmentadores | Agregar un formato sin modificar el pipeline |
| Registry | Registro de extractores y proveedores | Elegir la implementación desde configuración |
| Pipeline | Etapas de ingesta | Reintentar y medir cada etapa |
| State Machine | Trabajo de ingesta, mensaje | Impedir transiciones inválidas |
| Policy | `DocumentAccessPolicy` | **Una sola** definición de quién lee qué |
| Use Case | `application/` | Lógica fuera de vistas, tareas y modelos |
| Query Object | Búsqueda híbrida | SQL complejo aislado y probado |
| Circuit Breaker | Clientes de IA | No insistir contra un proveedor caído |
| Composition Root | Arranque | Inyección por constructor, sin framework adicional |

**Evitar:** repositorio genérico sobre el ORM, Event Sourcing, microservicios, interfaces con una sola implementación previsible y lógica de negocio en signals.

### Reglas

- Vistas, consumers y tareas solo traducen: validan, llaman al caso de uso y responden.
- Dominio sin Django. Entradas y salidas de los casos de uso tipadas con dataclasses inmutables.
- Pydantic en los bordes externos (modelos de IA, configuración), formularios de Django en la web y serializers en la API.
- Las plantillas solo presentan: sin consultas ni decisiones de permisos.
- Errores de dominio propios, traducidos en un solo lugar a Problem Details (RFC 9457) con código estable en la API, y a mensajes claros en la web.
- API en `/api/v1`, paginación por cursor e `Idempotency-Key` en cargas.
- Código en inglés; interfaz y documentación en español, con los textos en catálogos de traducción.
- Comentarios que explican el porqué.

**Herramientas:** Ruff, mypy estricto con django-stubs, import-linter, djLint, django-upgrade, pre-commit, Conventional Commits, SemVer con una versión por fase y revisión en cada PR (`CONTRIBUTING.md`).

---

## 7. Seguridad, privacidad y ofuscación

### Autorización en dos barreras

1. **Aplicación:** toda lectura pasa por `DocumentAccessPolicy`.
2. **PostgreSQL:** Row-Level Security en documentos, versiones, páginas y fragmentos. El usuario se fija con `SET LOCAL` dentro de la transacción.

La aplicación usa un rol que **no** es dueño de las tablas, porque el dueño omite RLS por defecto. Migraciones y workers tienen roles propios.

### Amenazas

| Amenaza | Defensa |
|---|---|
| Fuga entre departamentos | Dos barreras y una matriz de pruebas rol × visibilidad × ruta |
| IDOR | Respuesta 404 idéntica para "no existe" y "sin permiso" |
| Inyección de prompt en un documento | Contenido delimitado como datos, LLM sin herramientas, sin HTML ni imágenes remotas en la salida |
| Archivo malicioso | Extracción en contenedor sin red, sin root, con límites de CPU, memoria y tiempo |
| Robo de sesión | Cookie `HttpOnly`, `Secure`, `SameSite`; CSRF; sin tokens en `localStorage` |
| WebSocket ajeno | Validación de `Origin` y permisos al conectar y en cada mensaje |
| XSS | Autoescape de plantillas, Markdown saneado en el servidor, CSP estricta y HTMX sin `eval` |
| Fuga por caché del navegador | `Vary: HX-Request` en vistas con fragmentos y `no-store` en contenido y páginas de documentos |
| Fuerza bruta y abuso | Argon2, 2FA, límites por usuario e IP, cuotas de tokens |
| Duplicado revelador | La deduplicación nunca avisa que el archivo existe en otro departamento |
| Dependencias | Lockfiles, `pip-audit`, Trivy, Gitleaks, SBOM |

**Privacidad:** avisar que las preguntas se envían a un proveedor externo, permitir bloquearlo por departamento, definir retención de conversaciones y hacer que la purga alcance archivo, páginas, fragmentos, vectores y cachés.

### Ofuscación: qué sirve y qué no

La ofuscación dificulta la copia; **no es un control de seguridad**. En una aplicación web, el código Python nunca sale del servidor, así que ofuscarlo ahí solo complica la depuración.

| Capa | Medida | Cuándo |
|---|---|---|
| Interfaz | Nada que ofuscar: el navegador solo recibe HTML, CSS y un JavaScript mínimo sin lógica de negocio | Siempre |
| Interfaz | Minificar CSS y JavaScript, con nombres de archivo por hash y sin comentarios internos en el HTML | Siempre |
| Documentos | El visor entrega imágenes por página, autorizadas una a una. El original solo sale si hay permiso de descarga | Siempre |
| Identificadores | UUIDv7 en vez de consecutivos | Siempre |
| Errores | Mensaje genérico con código de seguimiento; detalle solo en logs | Siempre |
| Logs | Enmascarar correos, tokens, preguntas y contenido | Siempre |
| Datos de demo | Corpus ficticio, sin documentos reales | Siempre |
| Secretos | Nunca en la imagen ni en el repositorio: inyección al ejecutar | Siempre |
| Backend | Compilar módulos propios sensibles con Nuitka o Cython | Solo al instalar en servidores del cliente |
| Licencia | Archivo firmado con Ed25519, verificado al arrancar | Solo en esa edición |

Para el portafolio el repositorio debe ser **legible**: ofuscarlo anularía su propósito. La edición compilada se genera en CI desde el mismo código, como artefacto aparte (fase 10, opcional).

---

## 8. Diseño de interfaz

Trabajado con la skill `impeccable` en modo *Operate*: interfaces donde la persona está haciendo una tarea. Es una **propuesta de partida**; la entrevista de producto, la exploración de alternativas y tu aprobación ocurren en la fase 2 y quedan en `PRODUCT.md` y `DESIGN.md`.

### Dirección elegida: Gaceta institucional, versión clara

Elegida en la fase 2 (14/12/2026) y ajustada tras la primera revisión: se conserva el carácter de gaceta (papel, filetes, doble filete bajo los títulos, densidad real) y se quita lo que confundía (rótulos en mayúsculas condensadas, localizaciones como "Cap. III · Art. 14" en primer plano, serif antigua).

- **Interacción distintiva:** al activar una cita, el visor salta a la página y el pasaje se marca con marcatextos chartreuse; la fuente queda como "Abierta" y después "Revisada".
- **Regla de color:** el chartreuse significa *evidencia* y **nada más**; la única excepción es el logotipo. La barra lateral es grafito; los botones principales, tinta.
- **Marca:** nombre visible **Docta**; logotipo en minúsculas subrayado con marcatextos e icono con una «d» sobre un cuadro chartreuse (`DESIGN.md`).
- **Claridad:** textos en frase normal, fuentes con título del documento primero y "Página 14 · Artículo 14 · Departamento" después, navegación con iconos y "Nueva pregunta" siempre visible.

### Paleta: grafito y chartreuse

Valores en `ui/static/css/tokens.css`; el contraste lo comprueba `tests/unit/test_design_tokens.py`.

| Rol | Claro | Oscuro |
|---|---|---|
| Barra lateral | `#151515` | `#0A0A0A` |
| Texto en barra | `#F2F2EE` / `#ADADA6` | `#EDEDE8` / `#A3A39C` |
| Fondo (papel) | `#F4F4F0` | `#121212` |
| Superficie (hoja) | `#FFFFFF` | `#1A1A1A` |
| Panel | `#EBEBE5` | `#222222` |
| Filete | `#D6D6CE` | `#353535` |
| Borde de control | `#85857D` | `#7C7C76` |
| Tinta | `#151515` | `#EDEDE8` |
| Tinta secundaria | `#57574F` | `#A8A8A0` |
| Citas | `#151515` | `#E3F56C` |
| **Evidencia (marcatextos)** | `#E6F57A` | `#4A5212` |
| Éxito | `#2A6B3B` | `#7FC491` |
| Advertencia | `#8F4A00` | `#E9A660` |
| Error | `#A8261F` | `#F2958C` |
| Información | `#285F6E` | `#86C3D1` |

El tema sigue al del sistema hasta que la persona elige uno. El oscuro se compone aparte, no se invierte. Los estados siempre llevan icono y texto, además de color.

### Tipografía y forma

- **Onest** para toda la interfaz y la lectura, alojada en el propio proyecto.
- Escala fija en rem: 12, 14, 16, 17, 22 y 28 px. Respuestas a 17 px con 62 caracteres por línea.
- Espaciado en base 4. Radios de 6 px en controles y 8 px en paneles. Sombras solo en elementos flotantes.
- Iconos propios en SVG, con un solo grosor de trazo.
- Movimiento de 150 a 220 ms, solo para comunicar cambios de estado, y respetando `prefers-reduced-motion`.

### Pantallas

| Pantalla | Contenido principal |
|---|---|
| Acceso | Inicio, invitación, recuperación, 2FA |
| Chat | Historial, conversación y visor de evidencia |
| Búsqueda | Fragmentos con filtros, sin esperar al LLM |
| Biblioteca | Tabla filtrable, estado, acciones por lote, carga |
| Documento | Visor, versiones, accesos, historial de procesamiento |
| Departamento | Miembros, roles, documentos |
| Calidad | Preguntas sin respuesta, valoraciones, evaluaciones |
| Operación | Trabajos, colas, modelos, consumo |
| Auditoría | Bitácora filtrable y exportable |
| Cuenta | Perfil, seguridad, sesiones, tema |

```text
Chat en escritorio
┌────────────┬──────────────────────────────┬───────────────────────────┐
│ Historial  │ ¿Cuántos días de vacaciones  │ Política_RH_2026.pdf      │
│            │ corresponden al 3er año?     │ Página 14 de 32           │
│ Hoy        │                              │                           │
│  Vacaciones│ Corresponden 16 días [1].    │   ...                     │
│  Viáticos  │ Se solicitan con 15 días de  │   ▒▒ pasaje citado ▒▒     │
│            │ anticipación [2].            │   ...                     │
│ Ayer       │                              │                           │
│  Contrato  │ Fuentes                      │                           │
│            │ [1] Política_RH, pág. 14     │                           │
│            │ [2] Manual_RH, pág. 6        │ Anterior      Siguiente   │
│            ├──────────────────────────────┤                           │
│            │ Buscar en: RH, General       │                           │
│            │ Escribe tu pregunta  [Enviar]│                           │
└────────────┴──────────────────────────────┴───────────────────────────┘
```

En tableta el historial se contrae. En móvil la evidencia ocupa una hoja completa, con regreso a la misma posición de lectura.

### Estados obligatorios

Cada pantalla define carga, vacío, error, sin permiso y contenido extremo. El chat agrega: buscando, escribiendo, interrumpida, sin evidencia, fuente revocada, modelo no disponible y límite alcanzado.

Los textos dicen qué pasó y qué hacer: "Este PDF está protegido con contraseña. Quítala y vuelve a subirlo", no "Error al procesar".

### Accesibilidad

Flujo completo con teclado, foco visible y conservado tras cada actualización de HTMX, vista de texto equivalente para las páginas mostradas como imagen, citas como enlaces con nombre descriptivo, streaming anunciado por bloques y no token por token, y áreas táctiles de al menos 44 px en móvil.

---

## 9. Calidad

### Pruebas

| Tipo | Cubre | Herramienta |
|---|---|---|
| Unitarias | Fragmentación, RRF, transiciones, políticas | pytest, Hypothesis |
| Integración | ORM, SQL, RLS, índices en PostgreSQL real | pytest-django |
| **Autorización** | Matriz rol × visibilidad × acceso × ruta | pytest parametrizado |
| Contrato | Adaptadores de IA, OpenAPI | respx, Schemathesis |
| Fallos | Proveedor caído, PDF corrupto, worker interrumpido | pytest |
| Interfaz | Plantillas, fragmentos HTMX y estados | pytest-django |
| Extremo a extremo | Subir, indexar, preguntar y abrir la cita | Playwright para Python, axe |
| Carga | Búsqueda, chat, ingesta | k6 |

Cobertura mínima de 80 % en dominio y aplicación, y 100 % de ramas en políticas de acceso. Ninguna prueba de CI llama a un modelo real: se usan adaptadores deterministas.

### Evaluación del RAG

Sin esto, "funciona bien" es solo una impresión. Se crea un corpus ficticio de unos 40 documentos con 100 preguntas: directas, con sinónimos, con códigos, de varias fuentes, **sin respuesta** y **sin permiso**.

| Métrica | Objetivo inicial |
|---|---|
| Recall@10 (la fuente correcta aparece) | ≥ 0.90 |
| MRR | ≥ 0.70 |
| Citas que respaldan la afirmación | ≥ 0.90 |
| Abstención correcta | ≥ 0.90 en el chat. En la búsqueda solo avisa, sin falsas alarmas: 0.40 en la fase 6 ([ADR 0020](docs/adr/0020-neurona-de-abstencion.md)) |
| Fugas de contenido no autorizado | 0 |

Todo cambio de fragmentación, modelo o prompt se compara contra la línea base. La fidelidad se revisa a mano en una muestra, además de usar un LLM como juez.

### Observabilidad

Logs JSON con identificador de petición de extremo a extremo, trazas OpenTelemetry (HTTP, Celery, SQL, IA), métricas Prometheus y tableros Grafana. Alertas por cola creciente, tasa de fallos, latencia y disco. Grafana va en un perfil opcional de Compose para no consumir memoria durante el desarrollo.

---

## 10. Fases

Estimación para **una persona con unas 15 horas por semana**. Es orientativa: ajústala al cerrar la fase 1 con tu ritmo real.

| Fase | Semanas | Acumulado |
|---|---|---|
| 0. Definición y entorno | 0.5 | 0.5 |
| 1. Cimientos | 1 | 1.5 |
| 2. Sistema de diseño | 1.5 | 3 |
| 3. Identidad y acceso | 1.5 | 4.5 |
| 4. Biblioteca | 1.5 | 6 |
| 5. Ingesta | 2.5 | 8.5 |
| 6. Búsqueda y evaluación | 2.5 | 11 |
| 7. Chat con evidencia | 2.5 | **13.5: demo completa** |
| 8. Administración y auditoría | 2 | 15.5 |
| 9. Endurecimiento | 2 | 17.5 |
| 10. Lanzamiento | 1 | 18.5 |

Una fase se cierra solo cuando cumple **todos** sus criterios, con CI en verde, documentación al día y sin defectos críticos abiertos.

### Fase 0. Definición y entorno

- Instalar Docker Desktop con WSL2: **Docker no está disponible en el equipo**. Celery tampoco tiene soporte oficial en Windows, así que los workers correrán en contenedores.
- Limitar la memoria de WSL2: hay 16 GB en total para Windows, Docker y el navegador.
- Validar alcance, glosario, historias de usuario y modelo de amenazas.
- Escribir los ADR iniciales: monolito modular, pgvector, modelo de embeddings, licencia del extractor, sesiones, tiempo real.

**Cierre:** `docker run hello-world` funciona, una llamada de prueba a Cloudflare responde y las decisiones abiertas de la sección 12 están resueltas.

### Fase 1. Cimientos

- Repositorio, estructura de módulos, configuración por entorno validada al arrancar.
- Compose: web, ASGI, workers, beat, PostgreSQL (puerto 5434) y Redis.
- Usuario propio en la primera migración y roles separados de base de datos.
- Documento de dependencias funcionales y esquema completo revisado.
- CI: lint, tipos, límites de módulos, pruebas, migraciones, secretos y dependencias.
- Logs estructurados, health checks, manejo central de errores, OpenAPI.
- `CLAUDE.md` con reglas y comandos del proyecto.

**Cierre:** un clon limpio arranca con un comando; un import prohibido y una migración faltante hacen fallar CI.

### Fase 2. Sistema de diseño

- Entrevista de producto y `PRODUCT.md`.
- Comparar direcciones visuales, elegir una y validar o reemplazar la paleta propuesta.
- Tokens, temas y componentes de plantilla con todos sus estados, en una página de catálogo interna.
- Prototipo navegable de Chat, Biblioteca y Documento con contenido realista.
- `DESIGN.md`.

**Cierre:** apruebas la dirección; los componentes pasan axe y funcionan con teclado; las tres pantallas se sostienen en 375, 768 y 1440 px.

### Fase 3. Identidad y acceso

- Inicio de sesión, invitación, recuperación, 2FA, sesiones.
- Departamentos, membresías, roles.
- `DocumentAccessPolicy` y base de RLS.
- Bitácora de auditoría y sus pantallas de gestión.

**Cierre:** matriz de permisos completa en verde; 2FA y cierre remoto de sesión funcionan; cada cambio de acceso queda auditado.

### Fase 4. Biblioteca

- Carga múltiple con progreso, validación y deduplicación discreta.
- Versiones, etiquetas, visibilidad, accesos con vencimiento, archivado y purga.
- Descarga autorizada, sin URL públicas.
- Listado con filtros y acciones por lote.

**Cierre:** se rechazan archivos con extensión falsa, cifrados o excesivos; un acceso vencido deja de funcionar al instante; nadie abre documentos ajenos por ninguna ruta.

### Fase 5. Ingesta

- Extractores de PDF, DOCX y Markdown; OCR; limpieza.
- Fragmentación con coordenadas y perfiles.
- Puertos de IA con adaptadores Cloudflare y simulado.
- Trabajos por etapa, reintentos, recuperación y progreso por WebSocket.
- Contenedor de extracción aislado.

**Cierre:** interrumpir un worker a mitad del proceso no pierde ni duplica datos; un archivo corrupto muestra su causa; una versión nueva se publica sin dejar el documento fuera de servicio.

### Fase 6. Búsqueda y evaluación

- Corpus y preguntas de referencia, **antes** de optimizar.
- Búsqueda vectorial, léxica y RRF con alcance autorizado.
- Pantalla de búsqueda.
- Pruebas de recall con alcances muy estrechos.
- Evaluación real con Cloudflare, nunca en CI. Por cada pregunta guarda el resultado y las **señales de la búsqueda**: parecido semántico, coincidencia de palabras y de códigos, acuerdo entre listas y distancia entre el primer y el segundo resultado. Son los datos de entrenamiento de la red propia.
- **Memoria de búsquedas:** el vector de una pregunta ya hecha se guarda y se reutiliza. Las búsquedas repetidas no gastan cuota.
- Comparar tamaños de fragmento, parámetros HNSW y modelos de Cloudflare. Decidir sobre `department_id` en `chunk`.
- **Reranker de Cloudflare** (`bge-reranker-base`), probado solo con los 10 mejores resultados. Se queda si mejora el MRR lo suficiente para justificar su gasto de cuota.
- **Red propia pequeña de abstención**, con su ADR. Se entrena fuera de la app con las señales de la evaluación y se valida con preguntas que no vio. La app solo carga sus pesos, de pocos KB y sin librerías pesadas, para que quepa en Render. Si los 100 ejemplos no alcanzan, empieza como un umbral calibrado.
- La pantalla dice «No encontré pasajes que respondan» cuando la red o el umbral lo indican.
- Confirmar el modelo del chat (hoy `gpt-oss-20b`, provisional según el ADR 0011).

**Cierre:** objetivos de recuperación y abstención cumplidos o ajustados con justificación; 0 fugas; la búsqueda por código exacto funciona; informe comparativo publicado con métricas y gasto de cuota de cada opción.

### Fase 7. Chat con evidencia

- Conversaciones, reescritura de preguntas, streaming, cancelación, regeneración.
- Prompt versionado, umbral de evidencia y validación de citas.
- Visor de páginas como imagen, sincronizado y con el pasaje resaltado.
- **Modo extractivo como normal:** marca la frase de los pasajes que mejor responde, con bge-m3, sin generar texto. La respuesta escrita con el modelo de chat queda como opción, con un contador diario para no agotar la cuota.
- Acotar la consulta, valorar respuestas, tratar fuentes revocadas.
- **«¿Te sirvió?»** también en la pantalla de búsqueda. Cada voto se guarda como ejemplo para volver a entrenar la red propia.
- Pruebas de inyección de prompt con documentos hostiles.

**Cierre:** el recorrido completo pasa en Playwright; las citas abren la página y región correctas; toda la batería de ataques conocida se resiste; se cumplen las metas de citas y abstención. **Aquí ya hay una demo presentable.**

### Fase 8. Administración y auditoría

- Paneles de uso, consumo, calidad y preguntas sin respuesta.
- Operación: trabajos, colas, modelos, reindexación.
- Auditoría con filtros y exportación protegida contra inyección de fórmulas en CSV.
- Políticas de retención y modelos permitidos por departamento.
- Neuronas de Cloudflare gastadas al día, por modelo.
- Volver a entrenar la red propia con los votos de «¿Te sirvió?». La nueva solo reemplaza a la anterior si mejora las métricas contra la línea base.

**Cierre:** cada gráfica responde una pregunta concreta; ningún panel revela contenido a quien no debe verlo; se cambia de modelo de embeddings sin interrumpir el servicio.

### Fase 9. Endurecimiento

- Auditoría de seguridad completa y corrección de hallazgos.
- Carga con 100,000 fragmentos, análisis de consultas lentas y presupuesto de peso por página (JavaScript total < 40 KB comprimido).
- Simulación de caídas de Redis, Cloudflare y PostgreSQL, y de cuota agotada: la búsqueda sigue por palabras y códigos, y la red propia decide con las señales que tenga.
- Backups automáticos y **restauración ensayada**.
- Revisión visual y de accesibilidad con datos extremos.

**Cierre:** sin hallazgos críticos ni altos; objetivos de la sección 1 medidos; restauración completa probada y cronometrada.

### Fase 10. Lanzamiento

- Imágenes mínimas, sin root y con versión; despliegue automático desde GitHub a Render, Neon y Workers AI en sus planes gratuitos; migración y reversión documentadas.
- Comprobar en Render que nadie puede inventar su IP con `CF-Connecting-IP` (ADR 0035), y mandar desde una tarea el correo para recuperar la contraseña (hallazgo B3 de la auditoría).
- Respaldos de la versión en línea con una tarea programada de GitHub Actions: la base de Neon y los documentos de Cloudinary, cifrados antes de guardarse porque el repositorio es público. Restauración ensayada y aviso si uno falla o no se hizo; GitHub puede retrasar las tareas programadas y las pausa tras 60 días sin actividad.
- Archivos estáticos minificados y con hash.
- Opcional: edición instalable compilada con Nuitka y licencia firmada.
- Datos de demo y usuarios por rol, para probar los permisos en minutos.
- README, diagramas, ADR, guía de operación, informe de evaluación, video de 90 segundos y página de presentación.

**Cierre:** alguien ajeno al proyecto lo instala solo con el README y comprueba que dos usuarios distintos reciben respuestas distintas.

---

## 11. Skills por fase

Todas están instaladas. Se usan en puntos concretos, no en cada cambio, para cuidar el consumo de tokens.

| Skill | Fase | Uso |
|---|---|---|
| `impeccable` (`init`, `shape`, `document`) | 2 | Producto, dirección visual, `DESIGN.md` |
| `impeccable` (`harden`, `audit`, `polish`) | 4, 7, 9 | Estados extremos, accesibilidad, acabado |
| `taste-skill` | 10 | **Solo** la página de presentación: está orientada a sitios de empresa, no a aplicaciones |
| `break-ui` | 4, 7 | Nombres largos, vacíos, cifras extremas |
| `animate` | 7 | Apertura de la evidencia |
| `mobile-native` | 7 | Chat y visor en teléfono |
| `dataviz` | 8 | Paneles |
| `code-review` | Cada PR relevante | Errores de lógica |
| `security-review` | 3, 4, 7 | Cambios sensibles |
| `security-audit` | 9 | Auditoría completa |

Usar `impeccable` **y** `taste-skill` sobre las mismas pantallas daría criterios en conflicto. La aplicación sigue a `impeccable`.

---

## 12. Riesgos y decisiones abiertas

### Riesgos

| Riesgo | Señal temprana | Respuesta |
|---|---|---|
| 16 GB de RAM insuficientes | Intercambio a disco con todo levantado | Perfiles de Compose y límite de memoria en WSL |
| Se agota la cuota diaria de IA | Errores de cuota durante el desarrollo | IA simulada en pruebas, memoria de búsquedas, modo extractivo como normal en el chat, reranker solo con pocos pasajes y evaluación por lotes pequeños. La respuesta escrita es lo que más gasta: unas 60 neuronas por pregunta |
| Cloudflare retira un modelo, como ocurrió con Qwen3 30B en noviembre de 2026 | Error 410 | Modelo definido por configuración, alternativa probada y evaluación antes de cambiar |
| Modelo débil en español o en citas | Fidelidad por debajo de la meta | Comparar modelos en la fase 6; proveedor externo opcional |
| RLS degrada la búsqueda | p95 fuera de objetivo | Optimizar la política; documentar cualquier excepción |
| PDF con columnas o tablas complejas | Fragmentos mezclados | Corpus con casos difíciles desde la fase 5 |
| Alcance creciente | Una fase supera 150 % de lo estimado | Recortar de la fase 8, nunca permisos ni evaluación |

### Decisiones tomadas

| Decisión | Resultado |
|---|---|
| Interfaz | **Python con plantillas de Django y HTMX.** React descartado. Un solo lenguaje, un solo despliegue y permisos en un único lugar |
| Publicación | **Render**, desde GitHub |
| Presupuesto | **$0 al inicio**, con planes gratuitos que se detienen al llegar al límite. Pago después, cuando haya uso real |
| IA | **Cloudflare Workers AI desde el desarrollo** (ADR 0011). Ollama queda como opción futura para instalaciones privadas |
| Publicación y costo | **Solo Render y Cloudflare en planes gratuitos.** Sin planes de pago ni servidor propio |
| Modelos | `bge-m3` para el significado, reranker de Cloudflare si la evaluación lo justifica, modelo de chat para la respuesta escrita y una **red propia pequeña** que corre dentro de la app y no gasta cuota |
| Propósito | Portafolio con repositorio **público**, preparado para una edición comercial |
| Dedicación | **15 horas por semana**, unas 18.5 semanas en total |
| Permisos | Visibilidad de organización, departamento o restringida. El administrador **no lee contenido** por su rol |
| Nombre | Proyecto: **Motor RAG Empresarial** (`motor-rag-empresarial`, paquete `motor_rag`). Nombre visible del producto: **Docta** |
