"""Respuestas y opiniones por día para el panel de calidad, sin ver ninguna (ADR 0028).

Como `chat_questions_by_day` (0006): corren como `motor_search`, omiten RLS para contar las de
todos y solo responden si la persona de la transacción administra la plataforma. Devuelven
cifras por día de la cuota (UTC); nunca el texto, el comentario ni quién lo escribió.
"""

from django.db import migrations

ADMIN = """
    AND EXISTS (
      SELECT 1 FROM identity_user u
      WHERE u.id = app_current_user() AND u.is_active AND u.platform_role = 'admin'
    )"""

SQL = f"""
CREATE FUNCTION chat_answers_by_day(p_since timestamptz)
RETURNS TABLE (day date, mode text, status text, answers bigint)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
  SELECT (m.created_at AT TIME ZONE 'UTC')::date, m.mode::text, m.status::text, count(*)
  FROM message m
  WHERE m.role = 'assistant'
    AND m.created_at >= p_since{ADMIN}
  GROUP BY 1, 2, 3
  ORDER BY 1, 2, 3
$$;

-- El día es el de la respuesta: `feedback` no guarda cuándo se votó.
CREATE FUNCTION chat_votes_by_day(p_since timestamptz)
RETURNS TABLE (day date, mode text, helpful boolean, reason text, votes bigint,
               commented bigint)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
  SELECT (m.created_at AT TIME ZONE 'UTC')::date, m.mode::text, f.helpful, f.reason::text,
         count(*), count(*) FILTER (WHERE f.comment <> '')
  FROM feedback f
  JOIN message m ON m.id = f.message_id
  WHERE m.created_at >= p_since{ADMIN}
  GROUP BY 1, 2, 3, 4
  ORDER BY 1, 2, 3, 4
$$;

-- Solo lo indispensable para contar; nada de escritura.
GRANT SELECT ON feedback TO motor_search;
-- Cambiar de dueño exige que el nuevo dueño pueda crear en el esquema; solo por este momento.
GRANT CREATE ON SCHEMA public TO motor_search;
ALTER FUNCTION chat_answers_by_day(timestamptz) OWNER TO motor_search;
ALTER FUNCTION chat_votes_by_day(timestamptz) OWNER TO motor_search;
REVOKE CREATE ON SCHEMA public FROM motor_search;
REVOKE ALL ON FUNCTION chat_answers_by_day(timestamptz), chat_votes_by_day(timestamptz)
  FROM PUBLIC;
GRANT EXECUTE ON FUNCTION chat_answers_by_day(timestamptz), chat_votes_by_day(timestamptz)
  TO motor_app, motor_migrator;
"""

REVERSE = """
DROP FUNCTION chat_votes_by_day(timestamptz);
DROP FUNCTION chat_answers_by_day(timestamptz);
REVOKE SELECT ON feedback FROM motor_search;
"""


class Migration(migrations.Migration):
    dependencies = [("chat", "0006_questions_by_day")]

    operations = [migrations.RunSQL(SQL, REVERSE)]
