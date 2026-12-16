"""Segunda barrera para fragmentos (ADR 0010 y 0015).

- `chunk` es contenido: solo lo lee quien puede leer el documento, igual que `page`.
- `chunk_region` se ve si se ve su fragmento.
- `chunking_profile` no es contenido: no lleva RLS.
- Nadie los escribe desde la web; el worker sí. La base los borra en cascada con su versión,
  su fragmento o su página.
"""

from django.db import migrations

CASCADES = (
    ("chunk", "version_id", "document_version"),
    ("chunk_region", "chunk_id", "chunk"),
    ("chunk_region", "page_id", "page"),
)

CASCADE = "\n".join(
    f"""
DO $$
DECLARE
  item record;
BEGIN
  FOR item IN
    SELECT c.conname FROM pg_constraint c
    JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey)
    WHERE c.contype = 'f' AND c.conrelid = '{table}'::regclass AND a.attname = '{column}'
  LOOP
    EXECUTE format('ALTER TABLE {table} DROP CONSTRAINT %I', item.conname);
  END LOOP;
  ALTER TABLE {table} ADD CONSTRAINT {table}_{column}_fk FOREIGN KEY ({column})
    REFERENCES {target} (id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED;
END $$;
"""
    for table, column, target in CASCADES
)

POLICIES = """
ALTER TABLE chunk ENABLE ROW LEVEL SECURITY;
ALTER TABLE chunk FORCE ROW LEVEL SECURITY;
CREATE POLICY chunk_select ON chunk FOR SELECT USING (
  EXISTS (
    SELECT 1 FROM document_version v JOIN document d ON d.id = v.document_id
    WHERE v.id = version_id
      AND library_document_readable(d.id, d.department_id, d.visibility, d.archived_at IS NOT NULL)
  )
);

ALTER TABLE chunk_region ENABLE ROW LEVEL SECURITY;
ALTER TABLE chunk_region FORCE ROW LEVEL SECURITY;
CREATE POLICY chunk_region_select ON chunk_region FOR SELECT
  USING (EXISTS (SELECT 1 FROM chunk c WHERE c.id = chunk_id));

GRANT SELECT, INSERT, DELETE ON chunk, chunk_region TO motor_worker;
GRANT SELECT, INSERT ON chunking_profile TO motor_worker;
"""

REVERSE = """
REVOKE ALL ON chunk, chunk_region, chunking_profile FROM motor_worker;
DROP POLICY chunk_region_select ON chunk_region;
ALTER TABLE chunk_region NO FORCE ROW LEVEL SECURITY;
ALTER TABLE chunk_region DISABLE ROW LEVEL SECURITY;
DROP POLICY chunk_select ON chunk;
ALTER TABLE chunk NO FORCE ROW LEVEL SECURITY;
ALTER TABLE chunk DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [("ingestion", "0003_chunks")]

    operations = [
        migrations.RunSQL(CASCADE, migrations.RunSQL.noop),
        migrations.RunSQL(POLICIES, REVERSE),
    ]
