"""Ingesta de una versión: validar, extraer, fragmentar, vectorizar y publicar. Cada etapa se
puede repetir sin duplicar datos, así que un intento interrumpido se retoma desde el principio."""

from collections.abc import Set
from dataclasses import dataclass
from uuid import UUID

from motor_rag.ai.api import (
    AINotConfiguredError,
    AIQuotaExceededError,
    AIResponseError,
    EmbeddingProvider,
)
from motor_rag.ingestion.application.ports import (
    ChunkStore,
    Clock,
    Dispatcher,
    Extractor,
    JobStore,
    PageStore,
    VectorStore,
    Versions,
    WorkerTransaction,
)
from motor_rag.ingestion.domain.chunking import ChunkingProfile, TokenCounter, locate, split
from motor_rag.ingestion.domain.cleaning import clean
from motor_rag.ingestion.domain.jobs import (
    ERROR_DETAILS,
    LEASE,
    MAX_ATTEMPTS,
    RETRYABLE,
    ErrorCode,
    IngestionError,
    Stage,
)
from motor_rag.ingestion.domain.pages import ExtractedPage
from motor_rag.ingestion.domain.tables import with_tables
from motor_rag.library.api import FileKind

# Cada cuántas páginas se informa el avance y se renueva el plazo.
PROGRESS_EVERY = 10


def request_ingestion(
    version_id: UUID, requested_by: UUID, *, jobs: JobStore, dispatcher: Dispatcher
) -> UUID | None:
    """Corre en la transacción que creó la versión: si esa transacción falla, no hay trabajo."""
    job_id = jobs.create(version_id, requested_by)
    if job_id is not None:
        dispatcher.enqueue(job_id)
    return job_id


@dataclass(frozen=True, slots=True)
class Pipeline:
    jobs: JobStore
    pages: PageStore
    chunks: ChunkStore
    versions: Versions
    extractor: Extractor
    counter: TokenCounter
    profile: ChunkingProfile
    vectors: VectorStore
    embedder: EmbeddingProvider
    worker: WorkerTransaction
    clock: Clock

    def run(self, job_id: UUID) -> Stage | None:
        """None si otro intento tiene el trabajo o ya terminó."""
        now = self.clock()
        with self.worker():
            claim = self.jobs.claim(job_id, now, now + LEASE)
        if claim is None:
            return None
        if claim.attempts > MAX_ATTEMPTS:
            return self._fail(job_id, claim.version_id, IngestionError(ErrorCode.TOO_MANY_ATTEMPTS))
        try:
            return self._process(job_id, claim.version_id)
        except IngestionError as error:
            return self._fail(job_id, claim.version_id, error)
        except BaseException:
            # Transitorio o interrupción: el reintento o la recuperación lo retoman.
            with self.worker():
                self.jobs.release(job_id, self.clock())
            raise

    def _process(self, job_id: UUID, version_id: UUID) -> Stage:
        with self.worker():
            file = self.versions.file(version_id)
            if file is None:
                self.jobs.fail(job_id, ErrorCode.VERSION_GONE, self.clock())
                return Stage.FAILED
            if not self.versions.exists(file.storage_key):
                raise IngestionError(ErrorCode.FILE_MISSING)
            self._advance(job_id, Stage.EXTRACTING)

        pages: list[ExtractedPage] = []
        with self.versions.open(file.storage_key) as source:
            for page in self.extractor.extract(source, file.kind):
                pages.append(with_tables(page))
                if len(pages) % PROGRESS_EVERY == 0:
                    self._progress(job_id, len(pages), file.page_count)

        with self.worker():
            self._advance(job_id, Stage.CHUNKING)
            self.pages.replace(version_id, pages)
            self._progress(job_id, len(pages), len(pages))

        chunks = split(clean(pages), self.profile, self.counter)
        boxes = {page.number: page.boxes for page in pages}
        regions = {chunk.index: locate(chunk, lambda n: boxes.get(n, ())) for chunk in chunks}
        with self.worker():
            self.chunks.replace(version_id, self.profile, chunks, regions)
            self._advance(job_id, Stage.EMBEDDING)

        self._embed(job_id, version_id)
        with self.worker():
            self._advance(job_id, Stage.PUBLISHING)

        with self.worker():
            self.versions.publish(version_id)
            self.jobs.finish(job_id, self.clock())
        return Stage.INDEXED

    def _embed(self, job_id: UUID, version_id: UUID) -> None:
        """Solo los fragmentos sin vector; un texto ya vectorizado se reutiliza. Cada lote se
        guarda en su transacción: un intento interrumpido no repite los lotes terminados."""
        model = self.embedder.model
        with self.worker():
            pending = self.vectors.missing(version_id, self.profile, model)
            known = self.vectors.known({c.content_hash for c in pending}, model) if pending else {}
            reused = [(c.id, known[c.content_hash]) for c in pending if c.content_hash in known]
            if reused:
                self.vectors.save(model, reused)
        todo = [c for c in pending if c.content_hash not in known]
        size = self.embedder.batch_size
        for start in range(0, len(todo), size):
            batch = todo[start : start + size]
            computed = self._call_ai([c.content for c in batch])
            now = self.clock()
            with self.worker():
                self.vectors.save(model, [(c.id, v) for c, v in zip(batch, computed, strict=True)])
                self.jobs.renew(job_id, now, now + LEASE)

    def _call_ai(self, texts: list[str]) -> list[list[float]]:
        """`AIUnavailableError` sigue de largo: es transitoria y la tarea la reintenta."""
        try:
            return self.embedder.embed(texts)
        except AIQuotaExceededError:
            raise IngestionError(ErrorCode.AI_QUOTA) from None
        except AINotConfiguredError:
            raise IngestionError(ErrorCode.AI_NOT_CONFIGURED) from None
        except AIResponseError:
            raise IngestionError(ErrorCode.AI_BAD_RESPONSE) from None

    def _advance(self, job_id: UUID, stage: Stage) -> None:
        now = self.clock()
        self.jobs.advance(job_id, stage, now, now + LEASE)

    def _progress(self, job_id: UUID, done: int, total: int | None) -> None:
        now = self.clock()
        with self.worker():
            self.jobs.progress(job_id, done, total, now, now + LEASE)

    def _fail(self, job_id: UUID, version_id: UUID, error: IngestionError) -> Stage:
        with self.worker():
            self.jobs.fail(job_id, error.error_code, self.clock())
            self.versions.failed(version_id, ERROR_DETAILS[error.error_code])
        return Stage.FAILED


def reprocess(
    kinds: Set[FileKind],
    *,
    jobs: JobStore,
    versions: Versions,
    dispatcher: Dispatcher,
    worker: WorkerTransaction,
) -> list[UUID]:
    """Pone en cola otra vez lo publicado. La versión sigue vigente mientras se procesa, y
    también si falla. Se salta la que ya tiene un trabajo abierto."""
    with worker():
        queued = [
            request_ingestion(version_id, uploader, jobs=jobs, dispatcher=dispatcher)
            for version_id, uploader in versions.current(kinds)
        ]
    return [job_id for job_id in queued if job_id is not None]


def retry_failed(
    code: ErrorCode,
    requested_by: UUID,
    *,
    jobs: JobStore,
    versions: Versions,
    dispatcher: Dispatcher,
    worker: WorkerTransaction,
) -> list[UUID]:
    """Vuelve a procesar las versiones que siguen fallidas por `code` (ADR 0029).

    Solo causas que no dependen del archivo: un PDF dañado fallaría igual. Devuelve los
    trabajos nuevos.
    """
    if code not in RETRYABLE:
        raise ValueError(code)
    with worker():
        queued = []
        for version_id in versions.retryable(jobs.failed_versions(code)):
            versions.reopen(version_id)
            queued.append(
                request_ingestion(version_id, requested_by, jobs=jobs, dispatcher=dispatcher)
            )
    return [job_id for job_id in queued if job_id is not None]


def recover_stalled(
    *, jobs: JobStore, dispatcher: Dispatcher, worker: WorkerTransaction, clock: Clock
) -> list[UUID]:
    """Tarea periódica: vuelve a mandar los trabajos detenidos. Devuelve cuáles."""
    with worker():
        stalled = jobs.requeue_stalled(clock())
        for job_id in stalled:
            dispatcher.enqueue(job_id)
    return stalled
