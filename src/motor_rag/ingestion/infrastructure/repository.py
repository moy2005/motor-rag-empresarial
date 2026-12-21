import hashlib
from collections.abc import Iterable
from datetime import datetime
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q

from motor_rag.ai.api import EmbeddingModel as AIModel
from motor_rag.ingestion.application.ports import PendingChunk
from motor_rag.ingestion.domain.chunking import Chunk as DomainChunk
from motor_rag.ingestion.domain.chunking import ChunkingProfile as DomainProfile
from motor_rag.ingestion.domain.chunking import Region
from motor_rag.ingestion.domain.jobs import (
    LOST_AFTER,
    OPEN_STAGES,
    Claim,
    ErrorCode,
    JobProgress,
    RunStatus,
    Stage,
    check_transition,
)
from motor_rag.ingestion.domain.pages import ExtractedPage
from motor_rag.ingestion.infrastructure.live import announce
from motor_rag.ingestion.infrastructure.models import (
    Chunk,
    ChunkEmbedding,
    ChunkingProfile,
    ChunkRegion,
    EmbeddingModel,
    IngestionJob,
    IngestionStageRun,
    Page,
)


class DjangoJobStore:
    def create(self, version_id: UUID, requested_by: UUID) -> UUID | None:
        try:
            with transaction.atomic():
                job = IngestionJob.objects.create(
                    version_id=version_id, requested_by_id=requested_by
                )
        except IntegrityError:
            return None
        return job.id

    def claim(self, job_id: UUID, now: datetime, lease_until: datetime) -> Claim | None:
        free = Q(stage=Stage.QUEUED) | Q(stage__in=OPEN_STAGES, lease_until__lt=now)
        job = (
            IngestionJob.objects.select_for_update(skip_locked=True).filter(free, id=job_id).first()
        )
        if job is None:
            return None
        if job.stage != Stage.QUEUED:
            check_transition(Stage(job.stage), Stage.QUEUED)
            _close_runs(job.id, RunStatus.INTERRUPTED, now)
        job.stage = check_transition(Stage.QUEUED, Stage.VALIDATING)
        job.attempts += 1
        job.lease_until = lease_until
        job.started_at = job.started_at or now
        job.save(update_fields=["stage", "attempts", "lease_until", "started_at", "updated_at"])
        _open_run(job.id, Stage.VALIDATING, job.attempts, now)
        announce([job.id])
        return Claim(job_id=job.id, version_id=job.version_id, attempts=job.attempts)

    def _move(self, job_id: UUID, stage: Stage, **fields: object) -> int:
        job = IngestionJob.objects.select_for_update().get(id=job_id)
        check_transition(Stage(job.stage), stage)
        IngestionJob.objects.filter(id=job_id).update(stage=stage.value, **fields)
        announce([job_id])
        return job.attempts

    def advance(self, job_id: UUID, stage: Stage, now: datetime, lease_until: datetime) -> None:
        attempt = self._move(job_id, stage, lease_until=lease_until, updated_at=now)
        _close_runs(job_id, RunStatus.DONE, now)
        _open_run(job_id, stage, attempt, now)

    def progress(
        self, job_id: UUID, done: int, total: int | None, now: datetime, lease_until: datetime
    ) -> None:
        IngestionJob.objects.filter(id=job_id).update(
            pages_done=done, pages_total=total, lease_until=lease_until, updated_at=now
        )
        announce([job_id])

    def renew(self, job_id: UUID, now: datetime, lease_until: datetime) -> None:
        IngestionJob.objects.filter(id=job_id, stage__in=OPEN_STAGES).update(
            lease_until=lease_until, updated_at=now
        )

    def release(self, job_id: UUID, now: datetime) -> None:
        IngestionJob.objects.filter(id=job_id, stage__in=OPEN_STAGES).update(
            stage=Stage.QUEUED.value, lease_until=None, updated_at=now
        )
        _close_runs(job_id, RunStatus.INTERRUPTED, now)
        announce([job_id])

    def finish(self, job_id: UUID, now: datetime) -> None:
        self._move(job_id, Stage.INDEXED, lease_until=None, finished_at=now, updated_at=now)
        _close_runs(job_id, RunStatus.DONE, now)

    def fail(self, job_id: UUID, code: ErrorCode, now: datetime) -> None:
        _close_runs(job_id, RunStatus.FAILED, now, code)
        self._move(
            job_id,
            Stage.FAILED,
            error_code=code.value,
            lease_until=None,
            finished_at=now,
            updated_at=now,
        )

    def failed_versions(self, code: ErrorCode) -> list[UUID]:
        later = IngestionJob.objects.filter(
            version_id=OuterRef("version_id"), created_at__gt=OuterRef("created_at")
        )
        return list(
            IngestionJob.objects.filter(stage=Stage.FAILED, error_code=code.value)
            .exclude(Exists(later))
            .order_by("created_at")
            .values_list("version_id", flat=True)
        )

    def requeue_stalled(self, now: datetime) -> list[UUID]:
        expired = Q(stage__in=OPEN_STAGES, lease_until__lt=now)
        lost = Q(stage=Stage.QUEUED, lease_until__isnull=True, updated_at__lt=now - LOST_AFTER)
        ids = list(
            IngestionJob.objects.select_for_update(skip_locked=True)
            .filter(expired | lost)
            .values_list("id", flat=True)
        )
        IngestionJob.objects.filter(id__in=ids).update(
            stage=Stage.QUEUED.value, lease_until=None, updated_at=now
        )
        IngestionStageRun.objects.filter(job_id__in=ids, status=RunStatus.RUNNING).update(
            status=RunStatus.INTERRUPTED.value, finished_at=now
        )
        announce(ids)
        return ids


class DjangoProgress:
    def open_for_document(self, document_id: UUID) -> list[JobProgress]:
        rows = (
            IngestionJob.objects.filter(version__document_id=document_id, stage__in=OPEN_STAGES)
            .order_by("-version__version_number")
            .values_list("version__version_number", "stage", "pages_done", "pages_total")
        )
        return [
            JobProgress(
                version_number=number, stage=Stage(stage), pages_done=done, pages_total=total
            )
            for number, stage, done, total in rows
        ]


def _open_run(job_id: UUID, stage: Stage, attempt: int, now: datetime) -> None:
    IngestionStageRun.objects.get_or_create(
        job_id=job_id, stage=stage.value, attempt=attempt, defaults={"started_at": now}
    )


def _close_runs(
    job_id: UUID, status: RunStatus, now: datetime, code: ErrorCode | None = None
) -> None:
    IngestionStageRun.objects.filter(job_id=job_id, status=RunStatus.RUNNING).update(
        status=status.value, finished_at=now, error_code=code.value if code else ""
    )


class DjangoPageStore:
    def replace(self, version_id: UUID, pages: Iterable[ExtractedPage]) -> int:
        Page.objects.filter(version_id=version_id).delete()
        rows = Page.objects.bulk_create(
            Page(
                version_id=version_id,
                page_number=page.number,
                text=page.text,
                width=page.width,
                height=page.height,
                extraction_method=page.method,
                needs_ocr=page.needs_ocr,
                boxes=[[b.text, b.x0, b.y0, b.x1, b.y1] for b in page.boxes],
            )
            for page in pages
        )
        return len(rows)


class DjangoChunkStore:
    def replace(
        self,
        version_id: UUID,
        profile: DomainProfile,
        chunks: list[DomainChunk],
        regions: dict[int, list[Region]],
    ) -> int:
        """Reemplaza los fragmentos de ese perfil; la base borra sus regiones y vectores en
        cascada. Si no cambiaron, conservan su id y sus vectores; sus regiones sí se escriben
        otra vez, porque se borraron con las páginas anteriores."""
        row, _ = ChunkingProfile.objects.get_or_create(
            strategy=profile.strategy,
            max_tokens=profile.max_tokens,
            overlap_tokens=profile.overlap_tokens,
            tokenizer=profile.tokenizer,
        )
        current = Chunk.objects.filter(version_id=version_id, profile=row)
        stored = list(current.order_by("chunk_index"))
        if stored and [(c.content, c.heading_path) for c in stored] == [
            (c.content, list(c.heading_path)) for c in chunks
        ]:
            ChunkRegion.objects.filter(chunk__in=stored).delete()
            self._save_regions(version_id, stored, chunks, regions)
            return len(stored)
        current.delete()
        saved = Chunk.objects.bulk_create(
            Chunk(
                version_id=version_id,
                profile=row,
                chunk_index=chunk.index,
                content=chunk.content,
                heading_path=list(chunk.heading_path),
                token_count=chunk.token_count,
                content_hash=content_hash(chunk.content),
            )
            for chunk in chunks
        )
        self._save_regions(version_id, saved, chunks, regions)
        return len(saved)

    @staticmethod
    def _save_regions(
        version_id: UUID,
        saved: list[Chunk],
        chunks: list[DomainChunk],
        regions: dict[int, list[Region]],
    ) -> None:
        page_ids = dict(Page.objects.filter(version_id=version_id).values_list("page_number", "id"))
        ChunkRegion.objects.bulk_create(
            ChunkRegion(
                chunk=stored,
                page_id=page_ids[region.page],
                region_index=position,
                x0=region.x0,
                y0=region.y0,
                x1=region.x1,
                y1=region.y1,
            )
            for stored, chunk in zip(saved, chunks, strict=True)
            for position, region in enumerate(regions.get(chunk.index, []))
            if region.page in page_ids
        )


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class DjangoVectorStore:
    def missing(
        self, version_id: UUID, profile: DomainProfile, model: AIModel
    ) -> list[PendingChunk]:
        done = ChunkEmbedding.objects.filter(
            chunk_id=OuterRef("pk"), embedding_model=_model_row(model)
        )
        rows = (
            Chunk.objects.filter(
                version_id=version_id,
                profile__strategy=profile.strategy,
                profile__max_tokens=profile.max_tokens,
                profile__overlap_tokens=profile.overlap_tokens,
                profile__tokenizer=profile.tokenizer,
            )
            .exclude(Exists(done))
            .order_by("chunk_index")
            .values_list("id", "content", "content_hash")
        )
        return [PendingChunk(*row) for row in rows]

    def missing_in_force(self, model: AIModel, limit: int) -> list[PendingChunk]:
        """De cualquier versión vigente, sin importar el perfil: la búsqueda tampoco lo mira."""
        done = ChunkEmbedding.objects.filter(
            chunk_id=OuterRef("pk"), embedding_model=_model_row(model)
        )
        rows = (
            Chunk.objects.filter(version__is_active=True)
            .exclude(Exists(done))
            .order_by("id")
            .values_list("id", "content", "content_hash")[:limit]
        )
        return [PendingChunk(*row) for row in rows]

    def known(self, hashes: set[str], model: AIModel) -> dict[str, list[float]]:
        rows = ChunkEmbedding.objects.filter(
            embedding_model=_model_row(model), chunk__content_hash__in=hashes
        ).values_list("chunk__content_hash", "embedding")
        return dict(rows)

    def save(self, model: AIModel, vectors: list[tuple[UUID, list[float]]]) -> None:
        row = _model_row(model)
        ChunkEmbedding.objects.bulk_create(
            (
                ChunkEmbedding(chunk_id=chunk_id, embedding_model=row, embedding=vector)
                for chunk_id, vector in vectors
            ),
            ignore_conflicts=True,
        )


def _model_row(model: AIModel) -> EmbeddingModel:
    row, _ = EmbeddingModel.objects.get_or_create(
        provider=model.provider, name=model.name, defaults={"dimensions": model.dimensions}
    )
    return row
