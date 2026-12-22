"""Si hay un respaldo reciente. El script de infra/respaldos deja el resultado en un archivo
(ADR 0038)."""

from dataclasses import dataclass
from datetime import datetime, timedelta

# Uno al día, más un margen: la computadora puede encender más tarde.
STALE_AFTER = timedelta(hours=36)
FAILURES = {
    "space": "No hay espacio suficiente en el disco de los respaldos.",
    "database": "No se pudo copiar la base de datos.",
    "files": "No se pudieron copiar los documentos.",
    "verify": "La copia no pasó la revisión: hay un archivo dañado.",
    "rotate": "Se hizo, pero no se pudieron borrar los viejos.",
}


@dataclass(frozen=True, slots=True)
class BackupStatus:
    error: str  # código del paso que falló; vacío si el último intento salió bien
    last_backup: datetime | None
    size: int  # bytes del más reciente
    missing: int  # documentos que la base menciona y no estaban en el almacén
    copies: int

    @property
    def off(self) -> bool:
        return self.error == "key"

    @property
    def failure(self) -> str:
        if not self.error or self.off:
            return ""
        return FAILURES.get(self.error, "El último intento no terminó.")

    def stale(self, now: datetime) -> bool:
        return self.last_backup is None or now - self.last_backup > STALE_AFTER
