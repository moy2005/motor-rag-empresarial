"""Segunda barrera en la biblioteca (ADR 0010).

- Ver un documento en la lista: si se puede leer o si la persona administra su departamento.
- Leer su contenido (archivo, páginas, fragmentos): solo `library_document_readable`.
- Crear, cambiar o borrar: solo quien administra el departamento.

`FORCE` aplica las reglas también al dueño de las tablas, que es quien corre las pruebas.
Los accesos (`document_grant`) no tienen RLS: no son contenido y las políticas los consultan.
"""

from django.db import migrations

SQL = """
CREATE FUNCTION library_document_readable(
  p_document uuid, p_department uuid, p_visibility text, p_archived boolean
) RETURNS boolean
LANGUAGE sql STABLE
SET search_path = public, pg_temp
AS $$
  SELECT access_can_read(
    app_current_user(), p_department, p_visibility, p_archived,
    ARRAY(SELECT g.user_id FROM document_grant g
          WHERE g.document_id = p_document AND g.user_id IS NOT NULL
            AND (g.expires_at IS NULL OR g.expires_at > now())),
    ARRAY(SELECT g.department_id FROM document_grant g
          WHERE g.document_id = p_document AND g.department_id IS NOT NULL
            AND (g.expires_at IS NULL OR g.expires_at > now()))
  )
$$;

ALTER TABLE document ENABLE ROW LEVEL SECURITY;
ALTER TABLE document FORCE ROW LEVEL SECURITY;
CREATE POLICY document_select ON document FOR SELECT USING (
  library_document_readable(id, department_id, visibility, archived_at IS NOT NULL)
  OR access_can_manage_documents(app_current_user(), department_id)
);
CREATE POLICY document_insert ON document FOR INSERT
  WITH CHECK (access_can_manage_documents(app_current_user(), department_id));
CREATE POLICY document_update ON document FOR UPDATE
  USING (access_can_manage_documents(app_current_user(), department_id))
  WITH CHECK (access_can_manage_documents(app_current_user(), department_id));
CREATE POLICY document_delete ON document FOR DELETE
  USING (access_can_manage_documents(app_current_user(), department_id));

ALTER TABLE document_version ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_version FORCE ROW LEVEL SECURITY;
CREATE POLICY document_version_select ON document_version FOR SELECT
  USING (EXISTS (SELECT 1 FROM document d WHERE d.id = document_id));
CREATE POLICY document_version_write ON document_version FOR ALL
  USING (EXISTS (SELECT 1 FROM document d WHERE d.id = document_id
                 AND access_can_manage_documents(app_current_user(), d.department_id)))
  WITH CHECK (EXISTS (SELECT 1 FROM document d WHERE d.id = document_id
                 AND access_can_manage_documents(app_current_user(), d.department_id)));
"""

REVERSE = """
DROP POLICY document_version_write ON document_version;
DROP POLICY document_version_select ON document_version;
ALTER TABLE document_version NO FORCE ROW LEVEL SECURITY;
ALTER TABLE document_version DISABLE ROW LEVEL SECURITY;
DROP POLICY document_delete ON document;
DROP POLICY document_update ON document;
DROP POLICY document_insert ON document;
DROP POLICY document_select ON document;
ALTER TABLE document NO FORCE ROW LEVEL SECURITY;
ALTER TABLE document DISABLE ROW LEVEL SECURITY;
DROP FUNCTION library_document_readable(uuid, uuid, text, boolean);
"""


class Migration(migrations.Migration):
    dependencies = [("library", "0001_initial"), ("access", "0003_manage_function")]

    operations = [migrations.RunSQL(SQL, REVERSE)]
