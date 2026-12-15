"""La bitácora solo admite inserciones, aunque alguien se conecte como dueño de la tabla.

El trigger cubre UPDATE y DELETE para cualquier rol. Además, el rol de la aplicación
(`motor_app`, ADR 0010) pierde esos permisos; si el rol no existe, se omite ese paso.
TRUNCATE no se bloquea con trigger porque las pruebas lo usan para limpiar la base;
`motor_app` nunca tuvo ese permiso.
"""

from django.db import migrations

FORWARD = """
CREATE FUNCTION audit_event_reject_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'La bitácora solo admite inserciones.'
    USING ERRCODE = 'insufficient_privilege';
END;
$$;

CREATE TRIGGER audit_event_append_only
  BEFORE UPDATE OR DELETE ON audit_event
  FOR EACH ROW EXECUTE FUNCTION audit_event_reject_change();

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'motor_app') THEN
    REVOKE UPDATE, DELETE, TRUNCATE ON audit_event FROM motor_app;
  END IF;
END;
$$;
"""

BACKWARD = """
DROP TRIGGER IF EXISTS audit_event_append_only ON audit_event;
DROP FUNCTION IF EXISTS audit_event_reject_change();
"""


class Migration(migrations.Migration):
    dependencies = [("audit", "0001_initial")]

    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
