"""Lee el resultado que deja el servicio de respaldos. Esta aplicación no ve los respaldos."""

import json
from datetime import datetime

from django.conf import settings

from motor_rag.insights.domain.backups import BackupStatus

UNREADABLE = BackupStatus("unreadable", None, 0, 0, 0)


def backup_status() -> BackupStatus | None:
    """None si esta instalación no tiene respaldos propios (en línea los hace Neon)."""
    if settings.BACKUP_STATUS_FILE is None:
        return None
    try:
        data = json.loads(settings.BACKUP_STATUS_FILE.read_text(encoding="utf-8"))
        last = data["last_backup"]
        return BackupStatus(
            error=str(data["error"]),
            last_backup=datetime.fromisoformat(last) if last else None,
            size=int(data["bytes"]),
            missing=int(data["missing"]),
            copies=int(data["copies"]),
        )
    except FileNotFoundError:
        return BackupStatus("", None, 0, 0, 0)
    except (OSError, ValueError, KeyError, TypeError):
        return UNREADABLE
