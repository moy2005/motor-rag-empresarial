"""Segunda barrera en los votos de la búsqueda (ADR 0010 y 0025): cada quien ve y escribe
solo los suyos."""

from django.db import migrations

SQL = """
ALTER TABLE search_feedback ENABLE ROW LEVEL SECURITY;
ALTER TABLE search_feedback FORCE ROW LEVEL SECURITY;
CREATE POLICY search_feedback_owner ON search_feedback FOR ALL
  USING (user_id = (SELECT app_current_user()))
  WITH CHECK (user_id = (SELECT app_current_user()));
"""

REVERSE = """
DROP POLICY search_feedback_owner ON search_feedback;
ALTER TABLE search_feedback NO FORCE ROW LEVEL SECURITY;
ALTER TABLE search_feedback DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [("retrieval", "0001_initial"), ("access", "0002_rls_functions")]

    operations = [migrations.RunSQL(SQL, REVERSE)]
