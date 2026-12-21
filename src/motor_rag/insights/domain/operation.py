"""Panel de operación: trabajos, fallas y cola, sin ningún documento (ADR 0029)."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from motor_rag.ingestion.api import (
    RETRYABLE,
    STAGE_LABELS,
    ErrorCode,
    Failures,
    OpenJobs,
    QueueStatus,
    Stage,
)

# Qué pasó, en pocas palabras. El detalle para quien subió el archivo está en la ingesta.
CAUSE_LABELS: dict[ErrorCode, str] = {
    ErrorCode.AI_QUOTA: "Se agotó la cuota diaria de la IA",
    ErrorCode.AI_NOT_CONFIGURED: "La IA no está configurada o rechazó las credenciales",
    ErrorCode.AI_BAD_RESPONSE: "La IA respondió algo inesperado",
    ErrorCode.TOO_MANY_ATTEMPTS: "Falló varias veces seguidas",
    ErrorCode.EXTRACTION_TIMEOUT: "Tardó demasiado en leerse",
    ErrorCode.FILE_TOO_LARGE: "Archivo demasiado grande",
    ErrorCode.FILE_MISSING: "No se encontró el archivo guardado",
    ErrorCode.UNREADABLE_PDF: "PDF dañado",
    ErrorCode.UNREADABLE_DOCX: "Word dañado",
    ErrorCode.UNREADABLE_TEXT: "Texto que no está en UTF-8",
    ErrorCode.VERSION_GONE: "La versión se eliminó antes de terminar",
}
# Las etapas abiertas, en el orden en que avanza un trabajo.
OPEN_ORDER = (
    Stage.QUEUED,
    Stage.VALIDATING,
    Stage.EXTRACTING,
    Stage.CHUNKING,
    Stage.EMBEDDING,
    Stage.PUBLISHING,
)


@dataclass(frozen=True, slots=True)
class StageRow:
    label: str
    jobs: int
    stalled: int
    oldest: datetime | None


@dataclass(frozen=True, slots=True)
class CauseRow:
    code: ErrorCode
    label: str
    failed: int
    unresolved: int
    latest: datetime

    @property
    def retryable(self) -> bool:
        """Se ofrece reintentar solo lo que no depende del archivo y sigue pendiente."""
        return self.code in RETRYABLE and self.unresolved > 0


@dataclass(frozen=True, slots=True)
class OperationReport:
    stages: tuple[StageRow, ...]  # solo las etapas con trabajos
    causes: tuple[CauseRow, ...]
    queue: QueueStatus

    @property
    def open_jobs(self) -> int:
        return sum(s.jobs for s in self.stages)

    @property
    def stalled(self) -> int:
        return sum(s.stalled for s in self.stages)

    @property
    def oldest(self) -> datetime | None:
        return min((s.oldest for s in self.stages if s.oldest), default=None)

    @property
    def unresolved(self) -> int:
        return sum(c.unresolved for c in self.causes)

    @property
    def queue_waiting(self) -> int | None:
        return sum(self.queue.waiting.values()) if self.queue.waiting is not None else None


def build_operation(
    open_jobs: Iterable[OpenJobs], failures: Iterable[Failures], queue: QueueStatus
) -> OperationReport:
    by_stage = {row.stage: row for row in open_jobs}
    stages = tuple(
        StageRow(STAGE_LABELS[stage], row.jobs, row.stalled, row.oldest)
        for stage in OPEN_ORDER
        if (row := by_stage.get(stage)) is not None
    )
    causes = tuple(
        CauseRow(f.code, CAUSE_LABELS[f.code], f.failed, f.unresolved, f.latest) for f in failures
    )
    return OperationReport(stages, causes, queue)
