"""Segunda barrera en el chat (ADR 0010).

- Una conversación, sus mensajes y sus citas solo los ve y escribe quien la empezó.
- Una cita solo puede apuntar a un fragmento que esa persona puede leer al guardarla:
  la condición consulta `chunk`, que tiene su propio RLS.
- Si la versión se borra, el fragmento desaparece y la cita queda sin él (`SET NULL`):
  la respuesta se oculta, pero no se pierde la conversación.
"""

from django.db import migrations

SQL = """
DO $$
DECLARE
  item record;
BEGIN
  FOR item IN
    SELECT c.conname FROM pg_constraint c
    JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey)
    WHERE c.contype = 'f' AND c.conrelid = 'citation'::regclass AND a.attname = 'chunk_id'
  LOOP
    EXECUTE format('ALTER TABLE citation DROP CONSTRAINT %I', item.conname);
  END LOOP;
  ALTER TABLE citation ADD CONSTRAINT citation_chunk_id_fk FOREIGN KEY (chunk_id)
    REFERENCES chunk (id) ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED;
END $$;

ALTER TABLE conversation ENABLE ROW LEVEL SECURITY;
ALTER TABLE conversation FORCE ROW LEVEL SECURITY;
CREATE POLICY conversation_owner ON conversation FOR ALL
  USING (user_id = (SELECT app_current_user()))
  WITH CHECK (user_id = (SELECT app_current_user()));

ALTER TABLE message ENABLE ROW LEVEL SECURITY;
ALTER TABLE message FORCE ROW LEVEL SECURITY;
CREATE POLICY message_owner ON message FOR ALL
  USING (EXISTS (SELECT 1 FROM conversation c WHERE c.id = conversation_id))
  WITH CHECK (EXISTS (SELECT 1 FROM conversation c WHERE c.id = conversation_id));

ALTER TABLE citation ENABLE ROW LEVEL SECURITY;
ALTER TABLE citation FORCE ROW LEVEL SECURITY;
CREATE POLICY citation_select ON citation FOR SELECT
  USING (EXISTS (SELECT 1 FROM message m WHERE m.id = message_id));
CREATE POLICY citation_insert ON citation FOR INSERT
  WITH CHECK (EXISTS (SELECT 1 FROM message m WHERE m.id = message_id)
              AND EXISTS (SELECT 1 FROM chunk c WHERE c.id = chunk_id));
CREATE POLICY citation_delete ON citation FOR DELETE
  USING (EXISTS (SELECT 1 FROM message m WHERE m.id = message_id));
"""

REVERSE = """
DROP POLICY citation_delete ON citation;
DROP POLICY citation_insert ON citation;
DROP POLICY citation_select ON citation;
ALTER TABLE citation NO FORCE ROW LEVEL SECURITY;
ALTER TABLE citation DISABLE ROW LEVEL SECURITY;
DROP POLICY message_owner ON message;
ALTER TABLE message NO FORCE ROW LEVEL SECURITY;
ALTER TABLE message DISABLE ROW LEVEL SECURITY;
DROP POLICY conversation_owner ON conversation;
ALTER TABLE conversation NO FORCE ROW LEVEL SECURITY;
ALTER TABLE conversation DISABLE ROW LEVEL SECURITY;
"""


class Migration(migrations.Migration):
    dependencies = [("chat", "0001_initial")]

    operations = [migrations.RunSQL(SQL, REVERSE)]
