"""Segunda barrera en las opiniones, los departamentos elegidos y las señales (ADR 0010 y 0025).

Todo cuelga de un mensaje: lo ve y lo escribe quien ve su conversación. Además, la base exige
que los departamentos vayan en una pregunta, y las opiniones y señales en una respuesta.
"""

from django.db import migrations

TABLES = (("message_department", "person"), ("retrieval_run", "assistant"), ("feedback", "assistant"))

SQL = "\n".join(
    f"""
ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
CREATE POLICY {table}_owner ON {table} FOR ALL
  USING (EXISTS (SELECT 1 FROM message m WHERE m.id = message_id))
  WITH CHECK (EXISTS (SELECT 1 FROM message m WHERE m.id = message_id AND m.role = '{role}'));
"""
    for table, role in TABLES
)

REVERSE = "\n".join(
    f"""
DROP POLICY {table}_owner ON {table};
ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY;
ALTER TABLE {table} DISABLE ROW LEVEL SECURITY;
"""
    for table, _ in reversed(TABLES)
)


class Migration(migrations.Migration):
    dependencies = [("chat", "0004_feedback_and_scope")]

    operations = [migrations.RunSQL(SQL, REVERSE)]
