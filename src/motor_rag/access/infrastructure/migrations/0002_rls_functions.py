"""Funciones de la segunda barrera (ADR 0010).

Las tablas de contenido (fase 4) activan RLS con políticas que llaman a `access_can_read`.
La regla es la misma que `DocumentAccessPolicy`; una prueba las compara en todas las
combinaciones. Sin persona fijada (`app.user_id`), `access_can_read` devuelve falso.
"""

from django.db import migrations

FUNCTIONS = """
CREATE FUNCTION app_current_user() RETURNS uuid
LANGUAGE sql STABLE PARALLEL SAFE
AS $$ SELECT nullif(current_setting('app.user_id', true), '')::uuid $$;

CREATE FUNCTION access_user_departments(p_user uuid) RETURNS uuid[]
LANGUAGE sql STABLE PARALLEL SAFE
SET search_path = public, pg_temp
AS $$
  SELECT coalesce(array_agg(m.department_id), '{}')
  FROM membership m
  JOIN department d ON d.id = m.department_id AND d.archived_at IS NULL
  JOIN identity_user u ON u.id = m.user_id AND u.is_active
  WHERE m.user_id = p_user
$$;

CREATE FUNCTION access_can_read(
  p_user uuid,
  p_department uuid,
  p_visibility text,
  p_archived boolean,
  p_grant_users uuid[],
  p_grant_departments uuid[]
) RETURNS boolean
LANGUAGE sql STABLE PARALLEL SAFE
SET search_path = public, pg_temp
AS $$
  SELECT p_user IS NOT NULL
    AND NOT p_archived
    AND EXISTS (SELECT 1 FROM identity_user u WHERE u.id = p_user AND u.is_active)
    AND (
      p_visibility = 'organization'
      OR (p_visibility = 'department' AND p_department = ANY (access_user_departments(p_user)))
      OR p_user = ANY (p_grant_users)
      OR p_grant_departments && access_user_departments(p_user)
    )
$$;
"""

DROP = """
DROP FUNCTION access_can_read(uuid, uuid, text, boolean, uuid[], uuid[]);
DROP FUNCTION access_user_departments(uuid);
DROP FUNCTION app_current_user();
"""


class Migration(migrations.Migration):
    dependencies = [("access", "0001_initial")]

    operations = [migrations.RunSQL(FUNCTIONS, DROP)]
