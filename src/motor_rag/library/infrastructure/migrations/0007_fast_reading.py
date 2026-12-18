"""Segunda barrera más rápida, con la misma regla (ADR 0019).

Antes, cada fila de documento llamaba a `library_document_readable`, que no se puede integrar
en la consulta (tiene subconsultas). Con 2,000 documentos eso tomaba 1.2 s por nivel, y la
búsqueda lo repetía en varios. Ahora la regla se escribe como expresión, y lo que depende solo
de la persona (si está activa, sus departamentos, los que administra) va en subconsultas sin
columnas de la fila: PostgreSQL las calcula una vez por consulta.

La regla vive aquí una sola vez (`READABLE`): la usan la política de `document` y la vista
`library_readable_document`, que usan las políticas de contenido (fragmentos y páginas).
La vista corre con los permisos de quien consulta (`security_invoker`): RLS sigue aplicando.
`library_document_readable` queda igual para lo demás; una prueba compara ambas.
"""

from django.db import migrations

USER = "app_current_user()"
DEPARTMENTS = f"(SELECT access_user_departments({USER}))::uuid[]"
MANAGED = f"(SELECT access_user_managed_departments({USER}))::uuid[]"


def readable(row: str) -> str:
    """La regla de `DocumentAccessPolicy.can_read` sobre la fila `row` de `document`."""
    return f"""(
    {row}.archived_at IS NULL
    AND (SELECT EXISTS (SELECT 1 FROM identity_user u WHERE u.id = {USER} AND u.is_active))
    AND (
      {row}.visibility = 'organization'
      OR ({row}.visibility = 'department' AND {row}.department_id = ANY ({DEPARTMENTS}))
      OR EXISTS (
        SELECT 1 FROM document_grant g
        WHERE g.document_id = {row}.id
          AND (g.expires_at IS NULL OR g.expires_at > now())
          AND (g.user_id = (SELECT {USER}) OR g.department_id = ANY ({DEPARTMENTS}))
      )
    )
  )"""


def manages(row: str) -> str:
    return f"{row}.department_id = ANY ({MANAGED})"


SQL = f"""
CREATE VIEW library_readable_document WITH (security_invoker = true) AS
  SELECT d.id, d.department_id FROM document d WHERE {readable("d")};
GRANT SELECT ON library_readable_document TO motor_app;

DROP POLICY document_select ON document;
CREATE POLICY document_select ON document FOR SELECT
  USING ({readable("document")} OR {manages("document")});

DROP POLICY document_version_write ON document_version;
CREATE POLICY document_version_write ON document_version FOR ALL
  USING (EXISTS (SELECT 1 FROM document d WHERE d.id = document_id AND {manages("d")}))
  WITH CHECK (EXISTS (SELECT 1 FROM document d WHERE d.id = document_id AND {manages("d")}));

DROP POLICY document_tag_write ON document_tag;
CREATE POLICY document_tag_write ON document_tag FOR ALL
  USING (EXISTS (SELECT 1 FROM document d WHERE d.id = document_id AND {manages("d")}))
  WITH CHECK (EXISTS (SELECT 1 FROM document d WHERE d.id = document_id AND {manages("d")}));
"""

REVERSE = """
DROP POLICY document_tag_write ON document_tag;
CREATE POLICY document_tag_write ON document_tag FOR ALL
  USING (EXISTS (SELECT 1 FROM document d WHERE d.id = document_id
                 AND access_can_manage_documents(app_current_user(), d.department_id)))
  WITH CHECK (EXISTS (SELECT 1 FROM document d WHERE d.id = document_id
                 AND access_can_manage_documents(app_current_user(), d.department_id)));

DROP POLICY document_version_write ON document_version;
CREATE POLICY document_version_write ON document_version FOR ALL
  USING (EXISTS (SELECT 1 FROM document d WHERE d.id = document_id
                 AND access_can_manage_documents(app_current_user(), d.department_id)))
  WITH CHECK (EXISTS (SELECT 1 FROM document d WHERE d.id = document_id
                 AND access_can_manage_documents(app_current_user(), d.department_id)));

DROP POLICY document_select ON document;
CREATE POLICY document_select ON document FOR SELECT USING (
  library_document_readable(id, department_id, visibility, archived_at IS NOT NULL)
  OR access_can_manage_documents(app_current_user(), department_id)
);

DROP VIEW library_readable_document;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("library", "0006_version_status"),
        ("access", "0005_managed_departments"),
    ]

    operations = [migrations.RunSQL(SQL, REVERSE)]
