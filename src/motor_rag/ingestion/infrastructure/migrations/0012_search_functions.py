"""Búsqueda por palabras y por código que sí usa sus índices (ADR 0019).

Con RLS, PostgreSQL no usa un índice cuyo operador no es «leakproof» (`@@` y `~*` no lo son):
revisaba uno por uno cada fragmento legible, 0.5 a 1 s con 100,000 fragmentos. Estas funciones
corren como `motor_search`, un rol sin inicio de sesión que omite RLS. Por eso cada una aplica
la regla de lectura de forma explícita, con la vista `library_readable_document` y la persona
de la transacción (`app_current_user()`, la misma que usa RLS). Sin persona no devuelven nada.
Solo devuelven ids y una puntuación, nunca texto; la aplicación vuelve a filtrar el resultado
con su propia regla (primera barrera).

Palabras: si la pregunta tiene dos o más, primero se buscan fragmentos con al menos dos de
ellas (entre las primeras diez). Si no alcanzan para `p_limit`, el resultado es el de antes:
cualquier palabra (OR). Así una pregunta larga con palabras comunes no ordena miles de
fragmentos, y en una biblioteca pequeña el resultado no cambia.
"""

from django.db import migrations

SQL = r"""
CREATE FUNCTION search_lexical(p_text text, p_departments uuid[], p_limit int)
RETURNS TABLE (chunk_id uuid, version_id uuid, document_id uuid, strength real)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = public, pg_temp
SET jit = off
AS $$
DECLARE
  -- Cada término ya viene entre comillas, como lo escribe plainto_tsquery.
  terms text[];
  any_term tsquery;
  two_terms tsquery;
BEGIN
  SELECT array_agg(t ORDER BY n) INTO terms FROM (
    SELECT t, min(n) AS n
    FROM unnest(string_to_array(plainto_tsquery('es_motor_rag', p_text)::text, ' & '))
         WITH ORDINALITY AS u(t, n)
    WHERE t <> ''
    GROUP BY t
  ) s;
  IF terms IS NULL THEN
    RETURN;
  END IF;
  any_term := array_to_string(terms, ' | ')::tsquery;
  IF cardinality(terms) >= 2 THEN
    SELECT string_agg('(' || a || ' & ' || b || ')', ' | ')::tsquery INTO two_terms
    FROM unnest(terms[1:10]) WITH ORDINALITY AS x(a, i)
    JOIN unnest(terms[1:10]) WITH ORDINALITY AS y(b, j) ON i < j;
  END IF;

  RETURN QUERY
  WITH readable AS MATERIALIZED (
    SELECT v.id, v.document_id
    FROM document_version v
    JOIN library_readable_document r ON r.id = v.document_id
    WHERE v.is_active
      AND (p_departments IS NULL OR r.department_id = ANY (p_departments))
  ),
  with_two AS MATERIALIZED (
    SELECT c.id, c.version_id, ok.document_id, ts_rank_cd(c.content_tsv, any_term) AS rank
    FROM chunk c JOIN readable ok ON ok.id = c.version_id
    WHERE two_terms IS NOT NULL AND c.content_tsv @@ two_terms
    ORDER BY rank DESC, c.id
    LIMIT p_limit
  ),
  enough AS (SELECT count(*) >= p_limit AS yes FROM with_two)
  SELECT w.id, w.version_id, w.document_id, w.rank FROM with_two w
  WHERE (SELECT yes FROM enough)
  UNION ALL
  SELECT a.* FROM (
    SELECT c.id, c.version_id, ok.document_id, ts_rank_cd(c.content_tsv, any_term) AS rank
    FROM chunk c JOIN readable ok ON ok.id = c.version_id
    WHERE c.content_tsv @@ any_term
    ORDER BY rank DESC, c.id
    LIMIT p_limit
  ) a
  WHERE NOT (SELECT yes FROM enough);
END
$$;

CREATE FUNCTION search_codes(p_patterns text[], p_departments uuid[], p_limit int)
RETURNS TABLE (chunk_id uuid, version_id uuid, document_id uuid, strength real)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp
SET jit = off
AS $$
  SELECT c.id, c.version_id, v.document_id, hits.n
  FROM chunk c
  JOIN document_version v ON v.id = c.version_id AND v.is_active
  JOIN library_readable_document r ON r.id = v.document_id
  CROSS JOIN LATERAL (
    SELECT count(*)::real AS n FROM unnest(p_patterns) p WHERE c.content ~* p
  ) hits
  WHERE c.content ~* ANY (p_patterns)
    AND (p_departments IS NULL OR r.department_id = ANY (p_departments))
  ORDER BY hits.n DESC, c.id
  LIMIT p_limit
$$;

-- Solo lo indispensable para la regla de lectura y la búsqueda; nada de escritura.
GRANT SELECT ON chunk, document_version, document, document_grant, identity_user,
  membership, department, library_readable_document TO motor_search;
-- Cambiar de dueño exige que el nuevo dueño pueda crear en el esquema; solo por este momento.
GRANT CREATE ON SCHEMA public TO motor_search;
ALTER FUNCTION search_lexical(text, uuid[], int) OWNER TO motor_search;
ALTER FUNCTION search_codes(text[], uuid[], int) OWNER TO motor_search;
REVOKE CREATE ON SCHEMA public FROM motor_search;
REVOKE ALL ON FUNCTION search_lexical(text, uuid[], int), search_codes(text[], uuid[], int)
  FROM PUBLIC;
GRANT EXECUTE ON FUNCTION search_lexical(text, uuid[], int), search_codes(text[], uuid[], int)
  TO motor_app, motor_migrator;
"""

REVERSE = """
DROP FUNCTION search_codes(text[], uuid[], int);
DROP FUNCTION search_lexical(text, uuid[], int);
REVOKE SELECT ON chunk, document_version, document, document_grant, identity_user,
  membership, department, library_readable_document FROM motor_search;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("ingestion", "0011_fast_reading"),
        ("access", "0005_managed_departments"),
        ("identity", "0001_initial"),
    ]

    operations = [migrations.RunSQL(SQL, REVERSE)]
