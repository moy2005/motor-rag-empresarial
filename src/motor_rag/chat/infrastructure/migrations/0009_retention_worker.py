"""La retención la hace el worker (ADR 0030): puede leer y borrar conversaciones, nada más.

`motor_worker` omite RLS (ADR 0015), así que ve las de todos; solo para encontrar las
vencidas y borrarlas. No puede crear ni cambiar ninguna.
"""

from django.db import migrations

TABLES = (
    "conversation, message, citation, generation_run, message_department, retrieval_run, feedback"
)

SQL = f"GRANT SELECT, DELETE ON {TABLES} TO motor_worker;"
REVERSE = f"REVOKE SELECT, DELETE ON {TABLES} FROM motor_worker;"


class Migration(migrations.Migration):
    dependencies = [
        ("chat", "0008_blocked_answers"),
        ("access", "0006_department_rules"),
    ]

    operations = [migrations.RunSQL(SQL, REVERSE)]
