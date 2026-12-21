"""El secreto de las apps de autenticación se guarda cifrado (fase 9)."""

from typing import Any

from django.db import migrations, models

from motor_rag.identity.infrastructure.secret_box import PREFIX, seal, unseal


def seal_all(apps: Any, _schema: Any) -> None:
    device = apps.get_model("identity", "TotpDevice")
    for row in device.objects.exclude(secret__startswith=PREFIX).only("id", "secret"):
        row.secret = seal(row.secret)
        row.save(update_fields=["secret"])


def unseal_all(apps: Any, _schema: Any) -> None:
    device = apps.get_model("identity", "TotpDevice")
    for row in device.objects.filter(secret__startswith=PREFIX).only("id", "secret"):
        row.secret = unseal(row.secret)
        row.save(update_fields=["secret"])


class Migration(migrations.Migration):
    dependencies = [("identity", "0002_sessions_invitations_second_factor")]

    operations = [
        migrations.AlterField(
            model_name="totpdevice", name="secret", field=models.CharField(max_length=255)
        ),
        migrations.RunPython(seal_all, unseal_all),
    ]
