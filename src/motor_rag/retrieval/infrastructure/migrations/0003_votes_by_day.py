"""Votos de la búsqueda por día para el panel de calidad, sin ver ninguno (ADR 0028).

Como las funciones del chat: corre como `motor_search`, omite RLS para contar los de todos y
solo responde si la persona de la transacción administra la plataforma. Devuelve cifras por
día de la cuota (UTC); nunca las señales ni quién votó.
"""

from django.db import migrations

SQL = """
CREATE FUNCTION search_votes_by_day(p_since timestamptz)
RETURNS TABLE (day date, helpful boolean, votes bigint)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
  SELECT (f.created_at AT TIME ZONE 'UTC')::date, f.helpful, count(*)
  FROM search_feedback f
  WHERE f.created_at >= p_since
    AND EXISTS (
      SELECT 1 FROM identity_user u
      WHERE u.id = app_current_user() AND u.is_active AND u.platform_role = 'admin'
    )
  GROUP BY 1, 2
  ORDER BY 1, 2
$$;

GRANT SELECT ON search_feedback TO motor_search;
GRANT CREATE ON SCHEMA public TO motor_search;
ALTER FUNCTION search_votes_by_day(timestamptz) OWNER TO motor_search;
REVOKE CREATE ON SCHEMA public FROM motor_search;
REVOKE ALL ON FUNCTION search_votes_by_day(timestamptz) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION search_votes_by_day(timestamptz) TO motor_app, motor_migrator;
"""

REVERSE = """
DROP FUNCTION search_votes_by_day(timestamptz);
REVOKE SELECT ON search_feedback FROM motor_search;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("retrieval", "0002_security"),
        ("identity", "0001_initial"),
        ("ingestion", "0012_search_functions"),
    ]

    operations = [migrations.RunSQL(SQL, REVERSE)]
