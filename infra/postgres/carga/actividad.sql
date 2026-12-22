-- Un año de uso para medir las pantallas: se ejecuta después de generar.sql, como superusuario,
-- en motor_rag_carga. Nada de esto es real; las contraseñas no sirven para entrar.
--
--   carga-admin@carga.test   administra la plataforma
--   500 personas más, 10,000 conversaciones, 50,000 llamadas a la IA, 200,000 eventos en la
--   bitácora y un trabajo de ingesta por documento (1 de cada 20, fallido)
\set ON_ERROR_STOP on
BEGIN;

INSERT INTO identity_user (id, password, is_superuser, email, full_name, platform_role,
                           is_active, is_staff, date_joined)
SELECT gen_random_uuid(), '!', false, 'carga-admin@carga.test', 'Administración de carga',
       'admin', true, false, now()
UNION ALL
SELECT gen_random_uuid(), '!', false, 'persona-' || n || '@carga.test', 'Persona ' || n,
       'member', true, false, now()
FROM generate_series(1, 500) n;

INSERT INTO membership (id, role, created_at, department_id, user_id)
SELECT gen_random_uuid(), 'reader', now(), d.id, u.id
FROM identity_user u
JOIN department d ON d.slug = 'carga-' || (1 + split_part(split_part(u.email, '@', 1), '-', 2)::int % 20)
WHERE u.email LIKE 'persona-%';

CREATE TEMP TABLE carga_gente AS
SELECT row_number() OVER (ORDER BY email) - 1 AS n, id FROM identity_user;

INSERT INTO audit_event (created_at, actor_id, action, object_type, object_id, metadata, ip)
SELECT now() - random() * interval '365 days', g.id,
       (ARRAY['identity.login_succeeded', 'library.document_downloaded', 'identity.logout',
              'library.document_uploaded', 'access.member_added'])[1 + i % 5],
       'user', g.id::text, '{}', '10.0.0.1'
FROM generate_series(1, 200000) i
JOIN carga_gente g ON g.n = i % (SELECT count(*) FROM carga_gente);

INSERT INTO ai_call (id, created_at, user_id, purpose, model, reserved, neurons, input_tokens,
                     output_tokens)
SELECT gen_random_uuid(), now() - random() * interval '90 days', g.id,
       (ARRAY['search.query', 'chat.sentences', 'chat.answer'])[1 + i % 3],
       CASE WHEN i % 3 = 2 THEN '@cf/openai/gpt-oss-20b' ELSE '@cf/baai/bge-m3' END,
       30, 20 * random(), 900, 200
FROM generate_series(1, 50000) i
JOIN carga_gente g ON g.n = i % (SELECT count(*) FROM carga_gente);

-- Una de cada 20 es de carga-cinco: una persona que usa mucho el chat.
CREATE TEMP TABLE carga_charla AS
SELECT n, gen_random_uuid() AS id, gen_random_uuid() AS pregunta, gen_random_uuid() AS respuesta,
       now() - random() * interval '90 days' AS cuando,
       CASE WHEN n % 20 = 0 THEN (SELECT id FROM identity_user WHERE email = 'carga-cinco@carga.test')
            ELSE (SELECT g.id FROM carga_gente g WHERE g.n = c.n % 500) END AS persona
FROM generate_series(1, 10000) c(n);
INSERT INTO conversation (id, title, created_at, user_id)
SELECT id, '¿Cuántos días de vacaciones tocan? ' || n, cuando, persona FROM carga_charla;
INSERT INTO message (id, sequence, role, content, status, mode, created_at, conversation_id,
                     reply_to_id, search_text)
SELECT pregunta, 1, 'person', '¿Cuántos días de vacaciones tocan?', '', '', cuando, id, NULL, ''
FROM carga_charla
UNION ALL
SELECT respuesta, 2, 'assistant', '', CASE WHEN n % 10 = 0 THEN 'no_evidence' ELSE 'answered' END,
       'extractive', cuando, id, pregunta, ''
FROM carga_charla;
-- Cita un fragmento de un documento de toda la organización, que cualquiera puede leer.
CREATE TEMP TABLE carga_publico AS
SELECT row_number() OVER () - 1 AS n, c.id, c.token_count
FROM chunk c JOIN document_version v ON v.id = c.version_id JOIN document d ON d.id = v.document_id
WHERE d.visibility = 'organization' LIMIT 5000;
INSERT INTO citation (marker, start, "end", score, chunk_id, message_id)
SELECT 1, 0, 40, 0.8, p.id, c.respuesta
FROM carga_charla c JOIN carga_publico p ON p.n = c.n % 5000
WHERE c.n % 10 <> 0;
INSERT INTO feedback (message_id, helpful, reason, comment)
SELECT respuesta, n % 4 <> 0, CASE WHEN n % 4 = 0 THEN 'incomplete' ELSE '' END, ''
FROM carga_charla WHERE n % 3 = 0;

CREATE TEMP TABLE carga_trabajo AS
SELECT gen_random_uuid() AS id, v.id AS version_id, v.uploaded_by_id,
       now() - random() * interval '90 days' AS cuando, row_number() OVER () % 20 = 0 AS fallo
FROM document_version v;
INSERT INTO ingestion_job (id, stage, attempts, error_code, pages_done, pages_total, created_at,
                           updated_at, started_at, finished_at, requested_by_id, version_id)
SELECT id, CASE WHEN fallo THEN 'failed' ELSE 'indexed' END, 1,
       CASE WHEN fallo THEN 'ai_quota' ELSE '' END, 10, 10, cuando, cuando, cuando,
       cuando + interval '8 seconds', uploaded_by_id, version_id
FROM carga_trabajo;
INSERT INTO ingestion_stage_run (id, stage, attempt, status, error_code, started_at, finished_at,
                                 job_id)
SELECT gen_random_uuid(), s, 1, 'done', '', cuando, cuando + interval '2 seconds', id
FROM carga_trabajo, unnest(ARRAY['validating', 'extracting', 'chunking', 'embedding']) s;
COMMIT;
ANALYZE;
