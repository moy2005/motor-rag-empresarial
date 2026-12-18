"""Departamentos que una persona administra, en un arreglo (ADR 0019).

Las políticas lo usan dentro de una subconsulta sin columnas de la fila: PostgreSQL la
calcula una vez por consulta, no una vez por fila como `access_can_manage_documents`.
La regla es la misma que esa función.
"""

from django.db import migrations

FUNCTION = """
CREATE FUNCTION access_user_managed_departments(p_user uuid) RETURNS uuid[]
LANGUAGE sql STABLE PARALLEL SAFE
SET search_path = public, pg_temp
AS $$
  SELECT coalesce(array_agg(m.department_id), '{}')
  FROM membership m
  JOIN department d ON d.id = m.department_id AND d.archived_at IS NULL
  JOIN identity_user u ON u.id = m.user_id AND u.is_active
  WHERE m.user_id = p_user
    AND m.role IN ('editor', 'manager')
$$;
"""

DROP = "DROP FUNCTION access_user_managed_departments(uuid);"


class Migration(migrations.Migration):
    dependencies = [("access", "0004_manage_access_function")]

    operations = [migrations.RunSQL(FUNCTION, DROP)]
