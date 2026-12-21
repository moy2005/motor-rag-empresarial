from collections.abc import Callable, Iterable, Iterator, Sequence, Set
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import BinaryIO, Protocol
from uuid import UUID

from motor_rag.ai.api import EmbeddingModel
from motor_rag.ingestion.domain.chunking import Chunk, ChunkingProfile, Region
from motor_rag.ingestion.domain.jobs import Claim, ErrorCode, JobProgress, Stage
from motor_rag.ingestion.domain.pages import ExtractedPage
from motor_rag.library.api import FileKind, VersionFile

# Abre una transacción con el rol del worker (ADR 0015).
type WorkerTransaction = Callable[[], AbstractContextManager[None]]
type Clock = Callable[[], datetime]


class JobStore(Protocol):
    def create(self, version_id: UUID, requested_by: UUID) -> UUID | None:
        """Crea el trabajo en cola. None si la versión ya tiene uno abierto."""

    def claim(self, job_id: UUID, now: datetime, lease_until: datetime) -> Claim | None:
        """Toma el trabajo si nadie lo tiene: está en cola o su plazo venció.

        Suma un intento y lo pasa a validación. None si está tomado o terminado.
        """

    def advance(self, job_id: UUID, stage: Stage, now: datetime, lease_until: datetime) -> None: ...

    def progress(
        self, job_id: UUID, done: int, total: int | None, now: datetime, lease_until: datetime
    ) -> None:
        """Avance de la etapa y renovación del plazo."""

    def renew(self, job_id: UUID, now: datetime, lease_until: datetime) -> None:
        """Extiende el plazo del intento en curso, sin cambiar de etapa."""

    def release(self, job_id: UUID, now: datetime) -> None:
        """Error transitorio: vuelve a la cola para que el reintento lo pueda tomar."""

    def finish(self, job_id: UUID, now: datetime) -> None: ...

    def fail(self, job_id: UUID, code: ErrorCode, now: datetime) -> None: ...

    def failed_versions(self, code: ErrorCode) -> list[UUID]:
        """Versiones cuyo último trabajo falló por `code`."""
        ...

    def requeue_stalled(self, now: datetime) -> list[UUID]:
        """Devuelve a la cola los trabajos cuyo plazo venció o cuyo mensaje se perdió."""


class PageStore(Protocol):
    def replace(self, version_id: UUID, pages: Iterable[ExtractedPage]) -> int:
        """Reemplaza todas las páginas de la versión: repetir no duplica."""


class ChunkStore(Protocol):
    def replace(
        self,
        version_id: UUID,
        profile: ChunkingProfile,
        chunks: list[Chunk],
        regions: dict[int, list[Region]],
    ) -> int:
        """Reemplaza los fragmentos de la versión con ese perfil: repetir no duplica."""


@dataclass(frozen=True, slots=True)
class PendingChunk:
    id: UUID
    content: str
    content_hash: str


class VectorStore(Protocol):
    def missing(
        self, version_id: UUID, profile: ChunkingProfile, model: EmbeddingModel
    ) -> list[PendingChunk]:
        """Fragmentos de la versión que aún no tienen vector con ese modelo, en orden."""

    def known(self, hashes: set[str], model: EmbeddingModel) -> dict[str, list[float]]:
        """Vectores ya calculados para textos idénticos, de cualquier versión."""

    def save(self, model: EmbeddingModel, vectors: list[tuple[UUID, list[float]]]) -> None:
        """Guarda los vectores; uno que ya existe se conserva."""


class Versions(Protocol):
    """La biblioteca, vista desde la ingesta."""

    def file(self, version_id: UUID) -> VersionFile | None: ...
    def exists(self, storage_key: str) -> bool: ...
    def open(self, storage_key: str) -> BinaryIO: ...
    def failed(self, version_id: UUID, detail: str) -> None: ...
    def retryable(self, version_ids: Sequence[UUID]) -> list[UUID]:
        """Las que siguen fallidas y en un documento sin archivar."""
        ...

    def reopen(self, version_id: UUID) -> None:
        """La versión vuelve a «procesando» para otro intento."""
        ...

    def publish(self, version_id: UUID) -> bool: ...
    def current(self, kinds: Set[FileKind]) -> list[tuple[UUID, UUID]]:
        """Cada versión vigente de esos tipos y quién la subió."""
        ...


class Extractor(Protocol):
    def extract(self, source: BinaryIO, kind: FileKind) -> Iterator[ExtractedPage]:
        """Lanza `IngestionError` si el archivo no se puede leer."""


class ProgressReader(Protocol):
    def open_for_document(self, document_id: UUID) -> list[JobProgress]:
        """Trabajos abiertos de las versiones del documento, la más nueva primero. Con RLS:
        solo los que la persona ve."""
        ...


class Dispatcher(Protocol):
    def enqueue(self, job_id: UUID) -> None:
        """Manda el trabajo a ejecutarse cuando la transacción actual se confirme."""
