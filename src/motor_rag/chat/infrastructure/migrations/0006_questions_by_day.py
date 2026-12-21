"""Preguntas por día para el panel de uso, sin ver ninguna (ADR 0027).

Cada quien ve solo sus conversaciones (RLS, 0002), así que contar las de todos necesita una
función que omita RLS. Corre como `motor_search`, igual que la búsqueda (ADR 0019), y por eso
aplica su propia regla: solo responde si la persona de la transacción administra la
plataforma. Devuelve solo números por día de la cuota (UTC); nunca texto ni quién preguntó.
"""

from django.db import migrations

SQL = """
CREATE INDEX message_question_day ON message (created_at) WHERE role = 'person';

CREATE FUNCTION chat_questions_by_day(p_since timestamptz)
RETURNS TABLE (day date, questions bigint, people bigint)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
  SELECT (m.created_at AT TIME ZONE 'UTC')::date, count(*), count(DISTINCT c.user_id)
  FROM message m
  JOIN conversation c ON c.id = m.conversation_id
  WHERE m.role = 'person'
    AND m.created_at >= p_since
    AND EXISTS (
      SELECT 1 FROM identity_user u
      WHERE u.id = app_current_user() AND u.is_active AND u.platform_role = 'admin'
    )
  GROUP BY 1
  ORDER BY 1
$$;

-- Solo lo indispensable para contar; nada de escritura.
GRANT SELECT ON message, conversation TO motor_search;
-- Cambiar de dueño exige que el nuevo dueño pueda crear en el esquema; solo por este momento.
GRANT CREATE ON SCHEMA public TO motor_search;
ALTER FUNCTION chat_questions_by_day(timestamptz) OWNER TO motor_search;
REVOKE CREATE ON SCHEMA public FROM motor_search;
REVOKE ALL ON FUNCTION chat_questions_by_day(timestamptz) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION chat_questions_by_day(timestamptz) TO motor_app, motor_migrator;
"""

REVERSE = """
DROP FUNCTION chat_questions_by_day(timestamptz);
REVOKE SELECT ON message, conversation FROM motor_search;
DROP INDEX message_question_day;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("chat", "0005_feedback_security"),
        ("identity", "0001_initial"),
        ("ingestion", "0012_search_functions"),
    ]

    operations = [migrations.RunSQL(SQL, REVERSE)]
