"""Segunda barrera en la ingesta (ADR 0010 y 0015).

- `page` es contenido: solo la lee quien puede leer el documento. Nadie la escribe desde la web.
- `ingestion_job`: lo ve quien ve el documento en la lista; lo crea quien sube la versión
  (editor o responsable). Solo el worker lo avanza.
- Al eliminar una versión, la base borra sus páginas y trabajos (`ON DELETE CASCADE`): Django
  no podría, porque RLS se los oculta.
"""

from django.db import migrations

CASCADE = """
DO $$
DECLARE
  item record;
BEGIN
  FOR item IN
    SELECT c.conname, t.relname
    FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid
    WHERE c.contype = 'f' AND t.relname IN ('page', 'ingestion_job')
      AND c.confrelid = 'document_version'::regclass
  LOOP
    EXECUTE format('ALTER TABLE %I DROP CONSTRAINT %I', item.relname, item.conname);
    EXECUTE format(
      'ALTER TABLE %I ADD CONSTRAINT %I FOREIGN KEY (version_id) '
      'REFERENCES document_version (id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED',
      item.relname, item.relname || '_version_fk'
    );
  END LOOP;
END $$;
"""

POLICIES = """
ALTER TABLE page ENABLE ROW LEVEL SECURITY;
ALTER TABLE page FORCE ROW LEVEL SECURITY;
CREATE POLICY page_select ON page FOR SELECT USING (
  EXISTS (
    SELECT 1 FROM document_version v JOIN document d ON d.id = v.document_id
    WHERE v.id = version_id
      AND library_document_readable(d.id, d.department_id, d.visibility, d.archived_at IS NOT NULL)
  )
);

ALTER TABLE ingestion_job ENABLE ROW LEVEL SECURITY;
ALTER TABLE ingestion_job FORCE ROW LEVEL SECURITY;
CREATE POLICY ingestion_job_select ON ingestion_job FOR SELECT
  USING (EXISTS (SELECT 1 FROM document_version v WHERE v.id = version_id));
CREATE POLICY ingestion_job_insert ON ingestion_job FOR INSERT WITH CHECK (
  requested_by_id = app_current_user()
  AND EXISTS (
    SELECT 1 FROM document_version v JOIN document d ON d.id = v.document_id
    WHERE v.id = version_id
      AND access_can_manage_documents(app_current_user(), d.department_id)
  )
);

GRANT SELECT, INSERT, UPDATE, DELETE ON page, ingestion_job TO motor_worker;
"""

REVERSE = """
REVOKE ALL ON page, ingestion_job FROM motor_worker;
DROP POLICY ingestion_job_insert ON ingestion_job;
DROP POLICY ingestion_job_select ON ingestion_job;
ALTER TABLE ingestion_job NO FORCE ROW LEVEL SECURITY;
ALTER TABLE ingestion_job DISABLE ROW LEVEL SECURITY;
DROP POLICY page_select ON page;
ALTER TABLE page NO FORCE ROW LEVEL SECURITY;
ALTER TABLE page DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [("ingestion", "0001_initial"), ("library", "0006_version_status")]

    operations = [
        migrations.RunSQL(CASCADE, migrations.RunSQL.noop),
        migrations.RunSQL(POLICIES, REVERSE),
    ]
