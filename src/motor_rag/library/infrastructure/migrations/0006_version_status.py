"""Estado de cada versión y permisos del worker de ingesta (ADR 0015)."""

from django.conf import settings
from django.db import migrations, models

# Las versiones que ya existían se consideran listas. El dueño de la tabla deja de forzar RLS
# solo durante esta actualización.
BACKFILL = """
ALTER TABLE document_version NO FORCE ROW LEVEL SECURITY;
UPDATE document_version SET status = 'ready';
ALTER TABLE document_version FORCE ROW LEVEL SECURITY;
"""

# El worker lee lo necesario para procesar y solo cambia el estado de las versiones.
WORKER_GRANTS = """
GRANT SELECT ON document, document_version, file_blob TO motor_worker;
GRANT UPDATE (is_active, status, status_detail) ON document_version TO motor_worker;
"""

WORKER_REVOKE = """
REVOKE ALL ON document, document_version, file_blob FROM motor_worker;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("library", "0005_blob_use_count"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="documentversion",
            name="status",
            field=models.CharField(
                choices=[("processing", "processing"), ("ready", "ready"), ("failed", "failed")],
                default="processing",
                max_length=12,
            ),
        ),
        migrations.AddField(
            model_name="documentversion",
            name="status_detail",
            field=models.CharField(blank=True, default="", max_length=300),
        ),
        migrations.RunSQL(BACKFILL, migrations.RunSQL.noop),
        migrations.AddConstraint(
            model_name="documentversion",
            constraint=models.CheckConstraint(
                condition=models.Q(("is_active", False), ("status", "ready"), _connector="OR"),
                name="document_version_active_is_ready",
            ),
        ),
        migrations.RunSQL(WORKER_GRANTS, WORKER_REVOKE),
    ]
