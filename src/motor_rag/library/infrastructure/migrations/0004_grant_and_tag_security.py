"""Segunda barrera para accesos y etiquetas de documento.

- `document_grant`: cualquiera lo consulta (las reglas de lectura lo necesitan), pero solo
  el responsable del departamento lo cambia. Excepción: quien crea un documento restringido
  recibe su propio acceso al subirlo.
- `document_tag`: se ve si se ve el documento; lo cambian editores y responsables.
"""

from django.db import migrations

SQL = """
ALTER TABLE document_grant ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_grant FORCE ROW LEVEL SECURITY;
CREATE POLICY document_grant_select ON document_grant FOR SELECT USING (true);
CREATE POLICY document_grant_insert ON document_grant FOR INSERT WITH CHECK (
  EXISTS (SELECT 1 FROM document d WHERE d.id = document_id
          AND access_can_manage_access(app_current_user(), d.department_id))
  OR (user_id = app_current_user() AND granted_by_id = app_current_user()
      AND EXISTS (SELECT 1 FROM document d WHERE d.id = document_id
                  AND d.created_by_id = app_current_user()))
);
CREATE POLICY document_grant_update ON document_grant FOR UPDATE
  USING (EXISTS (SELECT 1 FROM document d WHERE d.id = document_id
                 AND access_can_manage_access(app_current_user(), d.department_id)))
  WITH CHECK (EXISTS (SELECT 1 FROM document d WHERE d.id = document_id
                 AND access_can_manage_access(app_current_user(), d.department_id)));
CREATE POLICY document_grant_delete ON document_grant FOR DELETE
  USING (EXISTS (SELECT 1 FROM document d WHERE d.id = document_id
                 AND access_can_manage_access(app_current_user(), d.department_id)));

ALTER TABLE document_tag ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_tag FORCE ROW LEVEL SECURITY;
CREATE POLICY document_tag_select ON document_tag FOR SELECT
  USING (EXISTS (SELECT 1 FROM document d WHERE d.id = document_id));
CREATE POLICY document_tag_write ON document_tag FOR ALL
  USING (EXISTS (SELECT 1 FROM document d WHERE d.id = document_id
                 AND access_can_manage_documents(app_current_user(), d.department_id)))
  WITH CHECK (EXISTS (SELECT 1 FROM document d WHERE d.id = document_id
                 AND access_can_manage_documents(app_current_user(), d.department_id)));
"""

REVERSE = """
DROP POLICY document_tag_write ON document_tag;
DROP POLICY document_tag_select ON document_tag;
ALTER TABLE document_tag NO FORCE ROW LEVEL SECURITY;
ALTER TABLE document_tag DISABLE ROW LEVEL SECURITY;
DROP POLICY document_grant_delete ON document_grant;
DROP POLICY document_grant_update ON document_grant;
DROP POLICY document_grant_insert ON document_grant;
DROP POLICY document_grant_select ON document_grant;
ALTER TABLE document_grant NO FORCE ROW LEVEL SECURITY;
ALTER TABLE document_grant DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [("library", "0003_tags"), ("access", "0004_manage_access_function")]

    operations = [migrations.RunSQL(SQL, REVERSE)]
