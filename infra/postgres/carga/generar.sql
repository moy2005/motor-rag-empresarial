-- Datos sintéticos para medir la búsqueda: 100,000 fragmentos en 2,000 documentos de 20
-- departamentos, con permisos mezclados. Se ejecuta como superusuario (omite RLS al escribir)
-- en motor_rag_carga, ya migrada. Nada de esto es real; las contraseñas no sirven para entrar.
--
-- Personas para medir (todas con rol de lector):
--   carga-uno@carga.test     un departamento: lee el suyo y lo de toda la organización
--   carga-cinco@carga.test   cinco departamentos
--   carga-acceso@carga.test  un departamento y 40 documentos restringidos compartidos
\set ON_ERROR_STOP on
\set departamentos 20
\set documentos 2000
\set fragmentos 100000

-- Sin trabajadores en paralelo: usarían memoria compartida, y Docker solo da 64 MB.
SET maintenance_work_mem = '1GB';
SET max_parallel_maintenance_workers = 0;
SET work_mem = '256MB';
BEGIN;

INSERT INTO identity_user (id, password, is_superuser, email, full_name, platform_role,
                           is_active, is_staff, date_joined)
SELECT gen_random_uuid(), '!', false, e, 'Persona de carga', 'member', true, false, now()
FROM unnest(ARRAY['carga-sube@carga.test', 'carga-uno@carga.test',
                  'carga-cinco@carga.test', 'carga-acceso@carga.test']) e;

INSERT INTO department (id, name, slug, created_at, writing_allowed)
SELECT gen_random_uuid(), 'Departamento ' || n, 'carga-' || n, now(), true
FROM generate_series(1, :departamentos) n;

-- Quien sube es responsable en todos; los demás son lectores.
INSERT INTO membership (id, role, created_at, department_id, user_id)
SELECT gen_random_uuid(), 'manager', now(), d.id, u.id
FROM department d, identity_user u WHERE u.email = 'carga-sube@carga.test';
INSERT INTO membership (id, role, created_at, department_id, user_id)
SELECT gen_random_uuid(), 'reader', now(), d.id, u.id
FROM department d JOIN identity_user u ON
  (u.email IN ('carga-uno@carga.test', 'carga-acceso@carga.test') AND d.slug = 'carga-1')
  OR (u.email = 'carga-cinco@carga.test' AND d.slug IN ('carga-1', 'carga-2', 'carga-3',
                                                        'carga-4', 'carga-5'));

INSERT INTO file_blob (sha256, storage_key, size_bytes, mime_type, created_at, version_count)
VALUES (repeat('0', 64), 'carga/sintetico.pdf', 1, 'application/pdf', now(), 0);

-- 60 % del departamento, 25 % de toda la organización y 15 % restringidos.
CREATE TEMP TABLE carga_doc AS
SELECT n, gen_random_uuid() AS id,
       (SELECT id FROM department WHERE slug = 'carga-' || (1 + n % :departamentos)) AS department_id,
       CASE WHEN n % 20 < 12 THEN 'department' WHEN n % 20 < 17 THEN 'organization'
            ELSE 'restricted' END AS visibility
FROM generate_series(1, :documentos) n;

INSERT INTO document (id, title, visibility, created_at, created_by_id, department_id)
SELECT d.id, 'Documento sintético ' || d.n, d.visibility, now(), u.id, d.department_id
FROM carga_doc d, identity_user u WHERE u.email = 'carga-sube@carga.test';

INSERT INTO document_version (id, version_number, original_filename, is_active, created_at,
                              document_id, uploaded_by_id, file_blob_id, status, status_detail)
SELECT gen_random_uuid(), 1, 'sintetico.pdf', true, now(), d.id, u.id,
       (SELECT id FROM file_blob LIMIT 1), 'ready', ''
FROM carga_doc d, identity_user u WHERE u.email = 'carga-sube@carga.test';

-- Restringidos: quien sube los puede leer (como al subir de verdad) y 40 se comparten.
INSERT INTO document_grant (id, created_at, document_id, granted_by_id, user_id)
SELECT gen_random_uuid(), now(), d.id, u.id, u.id
FROM carga_doc d, identity_user u
WHERE d.visibility = 'restricted' AND u.email = 'carga-sube@carga.test';
INSERT INTO document_grant (id, created_at, document_id, granted_by_id, user_id)
SELECT gen_random_uuid(), now(), d.id, s.id, a.id
FROM (SELECT * FROM carga_doc WHERE visibility = 'restricted' ORDER BY n LIMIT 40) d,
     identity_user s, identity_user a
WHERE s.email = 'carga-sube@carga.test' AND a.email = 'carga-acceso@carga.test';

INSERT INTO chunking_profile (id, strategy, max_tokens, overlap_tokens, tokenizer, created_at)
VALUES (gen_random_uuid(), 'carga', 500, 75, 'sintetico', now());

-- Texto: 60 a 120 palabras de un vocabulario de 5,000 con frecuencia tipo Zipf (la de rango
-- k aparece con probabilidad proporcional a 1/k), como en un texto real: pocas palabras muy
-- comunes y muchas raras. Las palabras de las preguntas de medir_busqueda quedan entre los
-- rangos 60 y 1,800: las más comunes salen en cerca de 1 de cada 6 fragmentos.
-- 1 de cada 50 fragmentos lleva un código.
CREATE TEMP TABLE carga_vocabulario AS
WITH reales AS (
  SELECT 60 * n AS k, w
  FROM unnest(string_to_array(
    'días vacaciones política procedimiento contrato formato presupuesto trimestre '
    'auditoría factura proveedor nómina viáticos contraseña servidor finiquito antigüedad '
    'cláusula sanción capacitación desempeño respaldo incidente corresponden código '
    'reglamento solicitud autorización empleado gerencia',
    ' ')) WITH ORDINALITY AS u(w, n)
)
SELECT k, coalesce(r.w, 'termino' || k) AS w
FROM generate_series(1, 5000) k LEFT JOIN reales r USING (k);

CREATE TEMP TABLE carga_texto AS
SELECT g,
       string_agg(v.w, ' ') ||
       CASE WHEN g % 50 = 0 THEN ' código INC-' || (1000 + g % 9000) ELSE '' END AS content
FROM (SELECT g, floor(power(5000, random()))::int AS k
      FROM generate_series(1, :fragmentos) g, generate_series(1, 60 + (g % 61))) sorteo
JOIN carga_vocabulario v USING (k)
GROUP BY g;

INSERT INTO chunk (id, chunk_index, content, heading_path, token_count, version_id,
                   profile_id, content_hash)
SELECT gen_random_uuid(), (t.g - 1) / :documentos, t.content, '["Sección sintética"]',
       array_length(string_to_array(t.content, ' '), 1), v.id,
       (SELECT id FROM chunking_profile WHERE strategy = 'carga'),
       encode(sha256(convert_to(t.content, 'UTF8')), 'hex')
FROM carga_texto t
JOIN carga_doc d ON d.n = 1 + (t.g - 1) % :documentos
JOIN document_version v ON v.document_id = d.id;

-- Dos fragmentos por página, cada uno con el rectángulo donde está, como en un PDF real.
INSERT INTO page (id, version_id, page_number, text, width, height, extraction_method, needs_ocr,
                  boxes)
SELECT gen_random_uuid(), version_id, 1 + chunk_index / 2, string_agg(content, ' '), 612, 792,
       'pdf-text', false, '[]'
FROM chunk GROUP BY version_id, 1 + chunk_index / 2;
INSERT INTO chunk_region (id, region_index, chunk_id, page_id, x0, y0, x1, y1)
SELECT gen_random_uuid(), 0, c.id, p.id, 0.1, 0.1, 0.9, 0.5
FROM chunk c JOIN page p ON p.version_id = c.version_id AND p.page_number = 1 + c.chunk_index / 2;

-- Vectores con estructura: cada documento tiene un centro y sus fragmentos quedan cerca.
-- Así HNSW trabaja como con texto real, no con ruido uniforme. El ruido sale de una lista de
-- 2,000 vectores: sumar dos vectores es mucho más rápido que sortear 1,024 números cada vez.
CREATE TEMP TABLE carga_centro AS
SELECT d.id AS document_id,
       (SELECT array_agg(random() - 0.5) FROM generate_series(1, 1024 + d.n * 0))::vector AS c
FROM carga_doc d;
CREATE TEMP TABLE carga_ruido AS
SELECT n, (SELECT array_agg((random() - 0.5) * 0.4) FROM generate_series(1, 1024 + n * 0))::vector AS r
FROM generate_series(0, 1999) n;

DROP INDEX chunk_embedding_bge_m3_hnsw;
INSERT INTO chunk_embedding (id, embedding, created_at, chunk_id, embedding_model_id)
SELECT gen_random_uuid(), m.c + x.r, now(), c.id, e.id
FROM (SELECT id, version_id, row_number() OVER () % 2000 AS n FROM chunk) c
JOIN carga_ruido x ON x.n = c.n
JOIN document_version v ON v.id = c.version_id
JOIN carga_centro m ON m.document_id = v.document_id
CROSS JOIN (SELECT id FROM embedding_model WHERE name = '@cf/baai/bge-m3') e;
COMMIT;

-- Fuera de la transacción: el índice igual al de la migración 0006, y estadísticas frescas.
SELECT format(
  'CREATE INDEX chunk_embedding_bge_m3_hnsw ON chunk_embedding USING hnsw '
  '(embedding vector_cosine_ops) WHERE embedding_model_id = %L', id)
FROM embedding_model WHERE name = '@cf/baai/bge-m3' \gexec
-- La medición usa la IA simulada (sin cuota ni red): sus vectores se buscan con el modelo
-- «fake/palabras-1024». Se renombra el modelo de estos vectores; el índice HNSW es por id,
-- así que se sigue usando.
UPDATE embedding_model SET provider = 'fake', name = 'palabras-1024'
WHERE name = '@cf/baai/bge-m3';
-- Y uno vacío para medir la ingesta con Cloudflare (medir_ingesta).
INSERT INTO embedding_model (id, provider, name, dimensions, is_active, is_candidate, created_at)
VALUES (gen_random_uuid(), 'cloudflare', '@cf/baai/bge-m3', 1024, true, false, now());
ANALYZE;
SELECT (SELECT count(*) FROM chunk) AS fragmentos, (SELECT count(*) FROM document) AS documentos;
