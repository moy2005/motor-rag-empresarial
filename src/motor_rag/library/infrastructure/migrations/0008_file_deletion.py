"""Archivos por borrar del almacén (ADR 0040). El worker termina lo que quedó pendiente."""

from django.db import migrations, models

GRANT = "GRANT SELECT, DELETE ON file_deletion TO motor_worker;"
REVOKE = "REVOKE ALL ON file_deletion FROM motor_worker;"


class Migration(migrations.Migration):
    dependencies = [("library", "0007_fast_reading")]

    operations = [
        migrations.CreateModel(
            name="FileDeletion",
            fields=[
                (
                    "storage_key",
                    models.CharField(max_length=200, primary_key=True, serialize=False),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"db_table": "file_deletion"},
        ),
        migrations.RunSQL(GRANT, REVOKE),
    ]
