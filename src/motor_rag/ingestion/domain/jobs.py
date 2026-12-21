"""Trabajo de ingesta: estados, transiciones y errores con su explicación (PLAN, Ingesta)."""

from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from uuid import UUID

from motor_rag.shared.domain.errors import DomainError

# Intentos antes de rendirse. Un intento es una ejecución que tomó el trabajo.
MAX_ATTEMPTS = 3
# Plazo de un intento. Mayor que el límite de tiempo de la tarea: si vence, el worker murió.
LEASE = timedelta(minutes=20)
# Un trabajo en cola sin plazo y más viejo que esto perdió su mensaje.
LOST_AFTER = timedelta(minutes=5)


class Stage(StrEnum):
    QUEUED = "queued"
    VALIDATING = "validating"
    EXTRACTING = "extracting"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    PUBLISHING = "publishing"
    INDEXED = "indexed"
    FAILED = "failed"

    @property
    def is_terminal(self) -> bool:
        return self in {Stage.INDEXED, Stage.FAILED}


_RUNNING = {
    Stage.VALIDATING,
    Stage.EXTRACTING,
    Stage.CHUNKING,
    Stage.EMBEDDING,
    Stage.PUBLISHING,
}
# Un trabajo abierto: en cola o en curso. Solo uno por versión.
OPEN_STAGES = (Stage.QUEUED, *sorted(_RUNNING))

# Cualquier etapa en curso puede volver a la cola (reintento o recuperación) o fallar.
TRANSITIONS: dict[Stage, frozenset[Stage]] = {
    Stage.QUEUED: frozenset({Stage.VALIDATING, Stage.FAILED}),
    Stage.VALIDATING: frozenset({Stage.EXTRACTING, Stage.QUEUED, Stage.FAILED}),
    Stage.EXTRACTING: frozenset({Stage.CHUNKING, Stage.QUEUED, Stage.FAILED}),
    Stage.CHUNKING: frozenset({Stage.EMBEDDING, Stage.QUEUED, Stage.FAILED}),
    Stage.EMBEDDING: frozenset({Stage.PUBLISHING, Stage.QUEUED, Stage.FAILED}),
    Stage.PUBLISHING: frozenset({Stage.INDEXED, Stage.QUEUED, Stage.FAILED}),
    Stage.INDEXED: frozenset(),
    Stage.FAILED: frozenset({Stage.QUEUED}),
}


class InvalidTransitionError(Exception):
    def __init__(self, current: Stage, target: Stage) -> None:
        super().__init__(f"{current} -> {target}")


def check_transition(current: Stage, target: Stage) -> Stage:
    if target not in TRANSITIONS[current]:
        raise InvalidTransitionError(current, target)
    return target


def is_running(stage: Stage) -> bool:
    return stage in _RUNNING


class ErrorCode(StrEnum):
    FILE_MISSING = "file_missing"
    UNREADABLE_PDF = "unreadable_pdf"
    UNREADABLE_DOCX = "unreadable_docx"
    UNREADABLE_TEXT = "unreadable_text"
    TOO_MANY_ATTEMPTS = "too_many_attempts"
    VERSION_GONE = "version_gone"
    EXTRACTION_TIMEOUT = "extraction_timeout"
    FILE_TOO_LARGE = "file_too_large"
    AI_QUOTA = "ai_quota"
    AI_NOT_CONFIGURED = "ai_not_configured"
    AI_BAD_RESPONSE = "ai_bad_response"


# Causas que no dependen del archivo: pasan solas o con un arreglo de quien administra, y
# entonces vale la pena reintentar todas las versiones que fallaron por ellas (ADR 0029).
RETRYABLE: frozenset[ErrorCode] = frozenset(
    {
        ErrorCode.AI_QUOTA,
        ErrorCode.AI_NOT_CONFIGURED,
        ErrorCode.AI_BAD_RESPONSE,
        ErrorCode.TOO_MANY_ATTEMPTS,
    }
)

# Lo que ve quien subió el archivo: qué pasó y qué hacer. Nunca contenido del archivo.
ERROR_DETAILS: dict[ErrorCode, str] = {
    ErrorCode.FILE_MISSING: "No se encontró el archivo guardado. Vuelve a subir esta versión.",
    ErrorCode.UNREADABLE_PDF: (
        "El PDF está dañado y no se pudo leer. Ábrelo, guárdalo de nuevo como PDF "
        "y vuelve a subirlo."
    ),
    ErrorCode.UNREADABLE_DOCX: (
        "El archivo de Word está dañado y no se pudo leer. Ábrelo en Word, guárdalo de nuevo "
        "y vuelve a subirlo."
    ),
    ErrorCode.UNREADABLE_TEXT: (
        "El texto no está en UTF-8. Guárdalo de nuevo con esa codificación y vuelve a subirlo."
    ),
    ErrorCode.TOO_MANY_ATTEMPTS: (
        "Se intentó procesar varias veces sin éxito. Vuelve a subir esta versión más tarde; "
        "si se repite, avisa a soporte."
    ),
    ErrorCode.VERSION_GONE: "La versión se eliminó antes de terminar de procesarse.",
    ErrorCode.EXTRACTION_TIMEOUT: (
        "El archivo tardó demasiado en leerse. Si es muy grande o tiene muchas imágenes, "
        "divídelo en partes y súbelas por separado."
    ),
    ErrorCode.FILE_TOO_LARGE: (
        "El archivo es demasiado grande para leerlo. Divídelo en partes y súbelas por separado."
    ),
    ErrorCode.AI_QUOTA: (
        "Se agotó la cuota diaria de la IA. Se renueva a las 00:00 UTC; vuelve a subir esta "
        "versión después."
    ),
    ErrorCode.AI_NOT_CONFIGURED: (
        "La IA no está configurada o rechazó las credenciales. Avisa a quien administra Docta."
    ),
    ErrorCode.AI_BAD_RESPONSE: (
        "La IA devolvió una respuesta inesperada. Vuelve a subir esta versión más tarde; "
        "si se repite, avisa a soporte."
    ),
}


class IngestionError(DomainError):
    """Error permanente: repetir no ayuda. Los transitorios (red, base) son otras excepciones."""

    code = "ingestion_error"
    status = 422

    def __init__(self, error_code: ErrorCode) -> None:
        self.error_code = error_code
        super().__init__(ERROR_DETAILS[error_code])


@dataclass(frozen=True, slots=True)
class Claim:
    """Un intento que tomó el trabajo."""

    job_id: UUID
    version_id: UUID
    attempts: int


class RunStatus(StrEnum):
    """Resultado de un intento en una etapa (`ingestion_stage_run`)."""

    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    # El worker murió, perdió su plazo o hubo un error transitorio: se retoma en otro intento.
    INTERRUPTED = "interrupted"


# Lo que ve la persona mientras espera.
STAGE_LABELS: dict[Stage, str] = {
    Stage.QUEUED: "En cola",
    Stage.VALIDATING: "Revisando el archivo",
    Stage.EXTRACTING: "Leyendo el texto",
    Stage.CHUNKING: "Dividiendo en fragmentos",
    Stage.EMBEDDING: "Preparando la búsqueda",
    Stage.PUBLISHING: "Publicando",
    Stage.INDEXED: "Listo",
    Stage.FAILED: "No se pudo procesar",
}

# Etapas que la persona ve como pasos, en orden.
STEPS: tuple[Stage, ...] = (
    Stage.VALIDATING,
    Stage.EXTRACTING,
    Stage.CHUNKING,
    Stage.EMBEDDING,
    Stage.PUBLISHING,
)


@dataclass(frozen=True, slots=True)
class JobProgress:
    """Avance de una versión que se está procesando. No lleva contenido del documento."""

    version_number: int
    stage: Stage
    pages_done: int
    pages_total: int | None

    @property
    def label(self) -> str:
        return STAGE_LABELS[self.stage]

    @property
    def step(self) -> int:
        """0 en cola; luego 1 a `len(STEPS)`."""
        return STEPS.index(self.stage) + 1 if self.stage in STEPS else 0

    @property
    def steps(self) -> int:
        return len(STEPS)

    @property
    def shows_pages(self) -> bool:
        return self.stage is Stage.EXTRACTING and bool(self.pages_total)
