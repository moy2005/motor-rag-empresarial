"""Segunda barrera para el historial por etapa (ADR 0010 y 0015).

- `ingestion_stage_run` se ve si se ve su trabajo. Nadie lo escribe desde la web; el worker sí.
- La base lo borra en cascada con su trabajo, que a su vez se borra con su versión.
"""

from django.db import migrations

CASCADE = """
DO $$
DECLARE
  item record;
BEGIN
  FOR item IN
    SELECT c.conname FROM pg_constraint c
    WHERE c.contype = 'f' AND c.conrelid = 'ingestion_stage_run'::regclass
  LOOP
    EXECUTE format('ALTER TABLE ingestion_stage_run DROP CONSTRAINT %I', item.conname);
  END LOOP;
  ALTER TABLE ingestion_stage_run ADD CONSTRAINT ingestion_stage_run_job_fk FOREIGN KEY (job_id)
    REFERENCES ingestion_job (id) ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED;
END $$;
"""

POLICIES = """
ALTER TABLE ingestion_stage_run ENABLE ROW LEVEL SECURITY;
ALTER TABLE ingestion_stage_run FORCE ROW LEVEL SECURITY;
CREATE POLICY ingestion_stage_run_select ON ingestion_stage_run FOR SELECT
  USING (EXISTS (SELECT 1 FROM ingestion_job j WHERE j.id = job_id));
GRANT SELECT, INSERT, UPDATE ON ingestion_stage_run TO motor_worker;
"""

REVERSE = """
REVOKE ALL ON ingestion_stage_run FROM motor_worker;
DROP POLICY ingestion_stage_run_select ON ingestion_stage_run;
ALTER TABLE ingestion_stage_run NO FORCE ROW LEVEL SECURITY;
ALTER TABLE ingestion_stage_run DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [("ingestion", "0008_stage_runs")]

    operations = [
        migrations.RunSQL(CASCADE, migrations.RunSQL.noop),
        migrations.RunSQL(POLICIES, REVERSE),
    ]
