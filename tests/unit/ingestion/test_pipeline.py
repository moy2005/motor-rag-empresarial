"""Pipeline con piezas falsas: decide etapas, errores y reintentos sin base ni archivos."""

import io
from collections.abc import Iterator, Sequence, Set
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import BinaryIO
from uuid import NAMESPACE_OID, UUID, uuid4, uuid5

import pytest

from motor_rag.ai.api import (
    AINotConfiguredError,
    AIQuotaExceededError,
    AIResponseError,
    AIUnavailableError,
    EmbeddingModel,
    FakeEmbeddings,
)
from motor_rag.ingestion.application.pipeline import (
    Pipeline,
    recover_stalled,
    request_ingestion,
    retry_failed,
)
from motor_rag.ingestion.application.ports import PendingChunk
from motor_rag.ingestion.domain.chunking import Chunk, ChunkingProfile, Region
from motor_rag.ingestion.domain.jobs import (
    ERROR_DETAILS,
    LEASE,
    MAX_ATTEMPTS,
    Claim,
    ErrorCode,
    IngestionError,
    Stage,
)
from motor_rag.ingestion.domain.pages import ExtractedPage, ExtractionMethod
from motor_rag.library.api import FileKind, VersionFile

NOW = datetime(2026, 12, 15, 12, tzinfo=UTC)


@dataclass
class FakeJobs:
    version_id: UUID
    attempts: int = 0
    taken: bool = False
    stages: list[Stage] = field(default_factory=list)
    failed_with: ErrorCode | None = None
    released: bool = False
    stalled: list[UUID] = field(default_factory=list)
    progress_calls: list[tuple[int, int | None]] = field(default_factory=list)
    renewals: int = 0
    failed_by: dict[ErrorCode, list[UUID]] = field(default_factory=dict)

    def create(self, version_id: UUID, requested_by: UUID) -> UUID | None:
        return None if self.taken else uuid4()

    def claim(self, job_id: UUID, now: datetime, lease_until: datetime) -> Claim | None:
        assert lease_until == now + LEASE
        if self.taken:
            return None
        self.attempts += 1
        self.stages.append(Stage.VALIDATING)
        return Claim(job_id, self.version_id, self.attempts)

    def advance(self, job_id: UUID, stage: Stage, now: datetime, lease_until: datetime) -> None:
        self.stages.append(stage)

    def progress(
        self,
        job_id: UUID,
        done: int,
        total: int | None,
        now: datetime,
        lease_until: datetime,
    ) -> None:
        self.progress_calls.append((done, total))

    def renew(self, job_id: UUID, now: datetime, lease_until: datetime) -> None:
        self.renewals += 1

    def release(self, job_id: UUID, now: datetime) -> None:
        self.released = True

    def finish(self, job_id: UUID, now: datetime) -> None:
        self.stages.append(Stage.INDEXED)

    def fail(self, job_id: UUID, code: ErrorCode, now: datetime) -> None:
        self.failed_with = code
        self.stages.append(Stage.FAILED)

    def failed_versions(self, code: ErrorCode) -> list[UUID]:
        return self.failed_by.get(code, [])

    def requeue_stalled(self, now: datetime) -> list[UUID]:
        return self.stalled


@dataclass
class FakeVectors:
    chunks: "FakeChunks"
    saved: dict[UUID, list[float]] = field(default_factory=dict)
    # Vectores de textos idénticos ya calculados en otra versión.
    cache: dict[str, list[float]] = field(default_factory=dict)

    def missing(
        self,
        version_id: UUID,
        profile: ChunkingProfile,
        model: EmbeddingModel,
    ) -> list[PendingChunk]:
        pending = [
            PendingChunk(uuid5(NAMESPACE_OID, str(c.index)), c.content, c.content)
            for c in self.chunks.saved
        ]
        return [c for c in pending if c.id not in self.saved]

    def known(self, hashes: set[str], model: EmbeddingModel) -> dict[str, list[float]]:
        return {h: v for h, v in self.cache.items() if h in hashes}

    def save(self, model: EmbeddingModel, vectors: list[tuple[UUID, list[float]]]) -> None:
        self.saved.update(vectors)


class BrokenEmbeddings(FakeEmbeddings):
    """Falla en la llamada número `on_call` (desde 1)."""

    def __init__(self, error: Exception, on_call: int = 1) -> None:
        super().__init__()
        self.error = error
        self.on_call = on_call

    def embed(self, texts: list[str]) -> list[list[float]]:
        if len(self.calls) + 1 == self.on_call:
            self.calls.append(list(texts))
            raise self.error
        return super().embed(texts)


@dataclass
class FakePages:
    saved: list[ExtractedPage] = field(default_factory=list)

    def replace(self, version_id: UUID, pages: object) -> int:
        self.saved = list(pages)  # type: ignore[call-overload]
        return len(self.saved)


@dataclass
class FakeChunks:
    saved: list[Chunk] = field(default_factory=list)

    def replace(
        self,
        version_id: UUID,
        profile: ChunkingProfile,
        chunks: list[Chunk],
        regions: dict[int, list[Region]],
    ) -> int:
        self.saved = chunks
        return len(chunks)


class WordCounter:
    """Cuenta palabras: basta para probar el pipeline sin el tokenizador real."""

    def count(self, text: str) -> int:
        return len(text.split())

    def windows(self, text: str, size: int) -> list[str]:
        words = text.split()
        return [" ".join(words[i : i + size]) for i in range(0, len(words), size)]


@dataclass
class FakeVersions:
    file_: VersionFile | None
    present: bool = True
    failed_detail: str = ""
    published: bool = False
    still_failed: set[UUID] = field(default_factory=set)
    reopened: list[UUID] = field(default_factory=list)

    def file(self, version_id: UUID) -> VersionFile | None:
        return self.file_

    def exists(self, storage_key: str) -> bool:
        return self.present

    def open(self, storage_key: str) -> BinaryIO:
        return io.BytesIO(b"contenido")

    def failed(self, version_id: UUID, detail: str) -> None:
        self.failed_detail = detail

    def retryable(self, version_ids: Sequence[UUID]) -> list[UUID]:
        return [v for v in version_ids if v in self.still_failed]

    def reopen(self, version_id: UUID) -> None:
        self.reopened.append(version_id)

    def publish(self, version_id: UUID) -> bool:
        self.published = True
        return True

    def current(self, kinds: Set[FileKind]) -> list[tuple[UUID, UUID]]:
        return []


@dataclass
class FakeExtractor:
    pages: int = 2
    error: BaseException | None = None

    def extract(self, source: BinaryIO, kind: FileKind) -> Iterator[ExtractedPage]:
        for number in range(1, self.pages + 1):
            # Un título por página: cada una queda en su propio fragmento.
            text = f"{number}. Sección\nTexto de la sección {number}."
            yield ExtractedPage(number, text, ExtractionMethod.PDF_TEXT)
        if self.error:
            raise self.error


@contextmanager
def no_transaction() -> Iterator[None]:
    yield


def build(
    extractor: FakeExtractor | None = None,
    *,
    present: bool = True,
    gone: bool = False,
    embedder: FakeEmbeddings | None = None,
) -> tuple[Pipeline, FakeJobs, FakePages, FakeVersions]:
    version_id = uuid4()
    file = VersionFile(version_id, uuid4(), 1, "ab/abc", FileKind.PDF, 2)
    jobs = FakeJobs(version_id)
    pages = FakePages()
    chunks = FakeChunks()
    versions = FakeVersions(None if gone else file, present=present)
    pipeline = Pipeline(
        jobs=jobs,
        pages=pages,
        chunks=chunks,
        versions=versions,
        extractor=extractor or FakeExtractor(),
        counter=WordCounter(),
        profile=ChunkingProfile("test", 50, 10, "palabras"),
        vectors=FakeVectors(chunks),
        embedder=embedder or FakeEmbeddings(),
        worker=no_transaction,
        clock=lambda: NOW,
    )
    return pipeline, jobs, pages, versions


def test_happy_path_goes_through_every_stage() -> None:
    pipeline, jobs, pages, versions = build()
    assert pipeline.run(uuid4()) is Stage.INDEXED
    assert jobs.stages == [
        Stage.VALIDATING,
        Stage.EXTRACTING,
        Stage.CHUNKING,
        Stage.EMBEDDING,
        Stage.PUBLISHING,
        Stage.INDEXED,
    ]
    assert [p.number for p in pages.saved] == [1, 2]
    assert versions.published


def test_progress_is_reported_every_ten_pages() -> None:
    pipeline, jobs, _, _ = build(FakeExtractor(pages=25))
    pipeline.run(uuid4())
    assert jobs.progress_calls == [(10, 2), (20, 2), (25, 25)]


def test_unreadable_file_fails_with_its_reason() -> None:
    pipeline, jobs, pages, versions = build(
        FakeExtractor(error=IngestionError(ErrorCode.UNREADABLE_PDF))
    )
    assert pipeline.run(uuid4()) is Stage.FAILED
    assert jobs.failed_with is ErrorCode.UNREADABLE_PDF
    assert "dañado" in versions.failed_detail
    assert pages.saved == []
    assert not versions.published


def test_missing_file_fails() -> None:
    pipeline, jobs, _, versions = build(present=False)
    assert pipeline.run(uuid4()) is Stage.FAILED
    assert jobs.failed_with is ErrorCode.FILE_MISSING
    assert versions.failed_detail


def test_deleted_version_fails_quietly() -> None:
    pipeline, jobs, _, versions = build(gone=True)
    assert pipeline.run(uuid4()) is Stage.FAILED
    assert jobs.failed_with is ErrorCode.VERSION_GONE
    assert versions.failed_detail == ""


def test_transient_error_releases_the_job_and_propagates() -> None:
    pipeline, jobs, pages, _ = build(FakeExtractor(error=ConnectionError("red")))
    with pytest.raises(ConnectionError):
        pipeline.run(uuid4())
    assert jobs.released
    assert jobs.failed_with is None
    assert pages.saved == []


def test_gives_up_after_too_many_attempts() -> None:
    pipeline, jobs, _, versions = build()
    jobs.attempts = MAX_ATTEMPTS
    assert pipeline.run(uuid4()) is Stage.FAILED
    assert jobs.failed_with is ErrorCode.TOO_MANY_ATTEMPTS
    assert "varias veces" in versions.failed_detail


def test_a_taken_job_is_left_alone() -> None:
    pipeline, jobs, _, _ = build()
    jobs.taken = True
    assert pipeline.run(uuid4()) is None
    assert jobs.stages == []


class Recorder:
    def __init__(self) -> None:
        self.sent: list[UUID] = []

    def enqueue(self, job_id: UUID) -> None:
        self.sent.append(job_id)


def test_request_dispatches_only_new_jobs() -> None:
    _, jobs, _, _ = build()
    dispatcher = Recorder()
    assert request_ingestion(uuid4(), uuid4(), jobs=jobs, dispatcher=dispatcher)
    jobs.taken = True
    assert request_ingestion(uuid4(), uuid4(), jobs=jobs, dispatcher=dispatcher) is None
    assert len(dispatcher.sent) == 1


def test_recovery_sends_stalled_jobs_again() -> None:
    _, jobs, _, _ = build()
    jobs.stalled = [uuid4(), uuid4()]
    dispatcher = Recorder()
    found = recover_stalled(
        jobs=jobs, dispatcher=dispatcher, worker=no_transaction, clock=lambda: NOW
    )
    assert found == dispatcher.sent == jobs.stalled


def test_retry_reopens_only_versions_that_are_still_failed() -> None:
    _, jobs, _, versions = build()
    pending, archived = uuid4(), uuid4()
    jobs.failed_by = {ErrorCode.AI_QUOTA: [pending, archived]}
    versions.still_failed = {pending}
    dispatcher = Recorder()
    queued = retry_failed(
        ErrorCode.AI_QUOTA,
        uuid4(),
        jobs=jobs,
        versions=versions,
        dispatcher=dispatcher,
        worker=no_transaction,
    )
    assert versions.reopened == [pending]
    assert queued == dispatcher.sent
    assert len(queued) == 1


def test_retry_refuses_causes_in_the_file() -> None:
    _, jobs, _, versions = build()
    with pytest.raises(ValueError, match="unreadable_pdf"):
        retry_failed(
            ErrorCode.UNREADABLE_PDF,
            uuid4(),
            jobs=jobs,
            versions=versions,
            dispatcher=Recorder(),
            worker=no_transaction,
        )


# ---- Vectores ------------------------------------------------------------------------------


def vectors_of(pipeline: Pipeline) -> "FakeVectors":
    assert isinstance(pipeline.vectors, FakeVectors)
    return pipeline.vectors


def test_every_chunk_gets_a_vector() -> None:
    pipeline, *_ = build()
    pipeline.run(uuid4())
    store = vectors_of(pipeline)
    assert len(store.saved) == len(store.chunks.saved) > 0


def test_identical_text_reuses_its_vector() -> None:
    embedder = FakeEmbeddings()
    pipeline, *_ = build(embedder=embedder)
    store = vectors_of(pipeline)
    store.cache = {"Texto de la sección 1.": [1.0]}
    assert pipeline.run(uuid4()) is Stage.INDEXED
    # Dos fragmentos: el primero se reutiliza y solo el segundo va a la IA.
    assert embedder.calls == [["Texto de la sección 2."]]
    first = store.saved[uuid5(NAMESPACE_OID, "0")]
    assert first == [1.0]
    assert len(store.saved) == 2


def test_vectors_go_in_batches_and_renew_the_lease() -> None:
    embedder = FakeEmbeddings()
    embedder.batch_size = 1
    pipeline, jobs, *_ = build(embedder=embedder)
    pipeline.run(uuid4())
    chunks = len(vectors_of(pipeline).chunks.saved)
    assert len(embedder.calls) == chunks
    assert all(len(call) == 1 for call in embedder.calls)
    assert jobs.renewals == chunks


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (AIQuotaExceededError("cuota"), ErrorCode.AI_QUOTA),
        (AINotConfiguredError("sin token"), ErrorCode.AI_NOT_CONFIGURED),
        (AIResponseError("raro"), ErrorCode.AI_BAD_RESPONSE),
    ],
)
def test_permanent_ai_errors_fail_with_their_reason(error: Exception, code: ErrorCode) -> None:
    pipeline, jobs, _, versions = build(embedder=BrokenEmbeddings(error))
    assert pipeline.run(uuid4()) is Stage.FAILED
    assert jobs.failed_with == code
    assert versions.failed_detail == ERROR_DETAILS[code]


def test_unavailable_ai_is_retried_and_keeps_finished_batches() -> None:
    embedder = BrokenEmbeddings(AIUnavailableError("503"), on_call=2)
    embedder.batch_size = 1
    pipeline, jobs, *_ = build(embedder=embedder)
    with pytest.raises(AIUnavailableError):
        pipeline.run(uuid4())
    assert jobs.released
    store = vectors_of(pipeline)
    assert len(store.saved) == 1
    embedder.on_call = 0
    assert pipeline.run(uuid4()) is Stage.INDEXED
    assert len(store.saved) == len(store.chunks.saved)
    # El segundo intento no volvió a pedir el primer lote.
    assert embedder.calls.count(embedder.calls[0]) == 1
