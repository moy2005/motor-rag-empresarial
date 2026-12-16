"""Quién administra los documentos de un departamento: la misma regla que
`DocumentAccessPolicy.can_edit_documents`. Las políticas de escritura de la biblioteca la usan."""

from django.db import migrations

FUNCTION = """
CREATE FUNCTION access_can_manage_documents(p_user uuid, p_department uuid) RETURNS boolean
LANGUAGE sql STABLE PARALLEL SAFE
SET search_path = public, pg_temp
AS $$
  SELECT EXISTS (
    SELECT 1
    FROM membership m
    JOIN department d ON d.id = m.department_id AND d.archived_at IS NULL
    JOIN identity_user u ON u.id = m.user_id AND u.is_active
    WHERE m.user_id = p_user
      AND m.department_id = p_department
      AND m.role IN ('editor', 'manager')
  )
$$;
"""

DROP = "DROP FUNCTION access_can_manage_documents(uuid, uuid);"


class Migration(migrations.Migration):
    dependencies = [("access", "0002_rls_functions")]

    operations = [migrations.RunSQL(FUNCTION, DROP)]
