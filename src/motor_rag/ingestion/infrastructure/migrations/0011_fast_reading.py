"""Fragmentos y páginas se leen con la vista `library_readable_document` (ADR 0019).

Misma regla que antes; la vista la calcula una vez por consulta en lugar de una vez por
documento y por nivel de la cadena de políticas.
"""

from django.db import migrations

SQL = """
DROP POLICY chunk_select ON chunk;
CREATE POLICY chunk_select ON chunk FOR SELECT USING (
  EXISTS (
    SELECT 1 FROM document_version v
    JOIN library_readable_document r ON r.id = v.document_id
    WHERE v.id = version_id
  )
);

DROP POLICY page_select ON page;
CREATE POLICY page_select ON page FOR SELECT USING (
  EXISTS (
    SELECT 1 FROM document_version v
    JOIN library_readable_document r ON r.id = v.document_id
    WHERE v.id = version_id
  )
);
"""

REVERSE = """
DROP POLICY page_select ON page;
CREATE POLICY page_select ON page FOR SELECT USING (
  EXISTS (
    SELECT 1 FROM document_version v JOIN document d ON d.id = v.document_id
    WHERE v.id = version_id
      AND library_document_readable(d.id, d.department_id, d.visibility, d.archived_at IS NOT NULL)
  )
);

DROP POLICY chunk_select ON chunk;
CREATE POLICY chunk_select ON chunk FOR SELECT USING (
  EXISTS (
    SELECT 1 FROM document_version v JOIN document d ON d.id = v.document_id
    WHERE v.id = version_id
      AND library_document_readable(d.id, d.department_id, d.visibility, d.archived_at IS NOT NULL)
  )
);
"""


class Migration(migrations.Migration):
    dependencies = [
        ("ingestion", "0010_search"),
        ("library", "0007_fast_reading"),
    ]

    operations = [migrations.RunSQL(SQL, REVERSE)]
