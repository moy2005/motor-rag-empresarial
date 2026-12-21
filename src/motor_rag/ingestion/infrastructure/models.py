from typing import ClassVar

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVector, SearchVectorField
from django.db import models
from django.db.models import Q

from motor_rag.ai.api import DIMENSIONS
from motor_rag.ingestion.domain.jobs import OPEN_STAGES, ErrorCode, RunStatus, Stage
from motor_rag.ingestion.infrastructure.vector import VectorField
from motor_rag.shared.domain.ids import uuid7

# Configuración propia de búsqueda de texto; la crea la migración 0010.
TEXT_SEARCH_CONFIG = "es_motor_rag"


class IngestionJob(models.Model):
    """Estado de la ingesta de una versión. Lo escribe solo el worker (ADR 0015).

    `on_delete=DO_NOTHING`: la base borra en cascada al eliminar la versión (migración 0002),
    porque Django no podría borrar filas que RLS le oculta.
    """

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    version = models.ForeignKey(
        "library.DocumentVersion", on_delete=models.DO_NOTHING, related_name="+"
    )
    stage = models.CharField(
        max_length=12, choices=[(s.value, s.value) for s in Stage], default=Stage.QUEUED.value
    )
    attempts = models.PositiveSmallIntegerField(default=0)
    error_code = models.CharField(
        max_length=24, blank=True, default="", choices=[(c.value, c.value) for c in ErrorCode]
    )
    pages_done = models.PositiveIntegerField(default=0)
    pages_total = models.PositiveIntegerField(null=True, blank=True)
    lease_until = models.DateTimeField(null=True, blank=True)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "ingestion_job"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(
                "version",
                condition=Q(stage__in=[s.value for s in OPEN_STAGES]),
                name="ingestion_job_one_open_per_version",
            ),
        ]
        indexes: ClassVar[list[models.Index]] = [
            models.Index(
                "lease_until",
                condition=Q(stage__in=[s.value for s in OPEN_STAGES]),
                name="ingestion_job_open_lease",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.stage} ({self.attempts})"


class Page(models.Model):
    """Texto de una página y sus cajas. Es contenido: RLS solo deja leerla a quien lee el
    documento."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    version = models.ForeignKey(
        "library.DocumentVersion", on_delete=models.DO_NOTHING, related_name="+"
    )
    page_number = models.PositiveIntegerField()
    text = models.TextField(blank=True)
    width = models.FloatField(null=True, blank=True)
    height = models.FloatField(null=True, blank=True)
    extraction_method = models.CharField(max_length=16)
    needs_ocr = models.BooleanField(default=False)
    # [[texto, x0, y0, x1, y1], ...] con coordenadas de 0 a 1 desde arriba a la izquierda.
    boxes = models.JSONField(default=list, blank=True)

    class Meta:
        db_table = "page"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint("version", "page_number", name="page_number_unique"),
            models.CheckConstraint(condition=Q(page_number__gte=1), name="page_number_positive"),
        ]

    def __str__(self) -> str:
        return f"p. {self.page_number}"


class ChunkingProfile(models.Model):
    """Parámetros con que se fragmentó. Cambiar de perfil genera fragmentos nuevos, no los pisa."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    strategy = models.CharField(max_length=32)
    max_tokens = models.PositiveIntegerField()
    overlap_tokens = models.PositiveIntegerField()
    tokenizer = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "chunking_profile"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(
                "strategy",
                "max_tokens",
                "overlap_tokens",
                "tokenizer",
                name="chunking_profile_unique",
            ),
            models.CheckConstraint(
                condition=Q(overlap_tokens__lt=models.F("max_tokens")),
                name="chunking_profile_overlap_below_max",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.strategy} {self.max_tokens}/{self.overlap_tokens}"


class Chunk(models.Model):
    """Fragmento de una versión. Es contenido: RLS como `page`. Se borra con su versión."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    version = models.ForeignKey(
        "library.DocumentVersion", on_delete=models.DO_NOTHING, related_name="+"
    )
    profile = models.ForeignKey(ChunkingProfile, on_delete=models.PROTECT, related_name="+")
    chunk_index = models.PositiveIntegerField()
    content = models.TextField()
    # Títulos de la sección, del más general al más particular.
    heading_path = models.JSONField(default=list, blank=True)
    token_count = models.PositiveIntegerField()
    # SHA-256 de `content`: reutiliza el vector de un texto idéntico y ahorra cuota.
    content_hash = models.CharField(max_length=64)
    # Para la búsqueda léxica: español sin acentos (ADR 0018). La calcula PostgreSQL, así
    # que no puede quedar desfasada del contenido.
    content_tsv = models.GeneratedField(
        expression=SearchVector("content", config=TEXT_SEARCH_CONFIG),
        output_field=SearchVectorField(),
        db_persist=True,
    )

    class Meta:
        db_table = "chunk"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint("version", "profile", "chunk_index", name="chunk_index_unique"),
        ]
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["content_hash"], name="chunk_content_hash"),
            GinIndex(fields=["content_tsv"], name="chunk_content_tsv"),
            # Códigos exactos como `INC-2041`, que el diccionario parte o cambia.
            GinIndex(fields=["content"], opclasses=["gin_trgm_ops"], name="chunk_content_trgm"),
        ]

    def __str__(self) -> str:
        return f"#{self.chunk_index}"


class ChunkRegion(models.Model):
    """Dónde está un fragmento: una zona por página, de 0 a 1 desde arriba a la izquierda."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    chunk = models.ForeignKey(Chunk, on_delete=models.DO_NOTHING, related_name="+")
    page = models.ForeignKey(Page, on_delete=models.DO_NOTHING, related_name="+")
    region_index = models.PositiveSmallIntegerField()
    x0 = models.FloatField()
    y0 = models.FloatField()
    x1 = models.FloatField()
    y1 = models.FloatField()

    class Meta:
        db_table = "chunk_region"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint("chunk", "region_index", name="chunk_region_index_unique"),
            models.CheckConstraint(
                condition=Q(x0__gte=0, y0__gte=0, x1__lte=1, y1__lte=1)
                & Q(x0__lte=models.F("x1"), y0__lte=models.F("y1")),
                name="chunk_region_inside_page",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.chunk_id}:{self.region_index}"


class EmbeddingModel(models.Model):
    """Modelo que produjo un vector. Vectores de modelos distintos no se comparan (ADR 0003)."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    provider = models.CharField(max_length=32)
    name = models.CharField(max_length=128)
    dimensions = models.PositiveSmallIntegerField()
    # El que usan la ingesta y la búsqueda; uno por proveedor (ADR 0032).
    is_active = models.BooleanField(default=False)
    # El que se prepara para reemplazarlo: la ingesta ya le saca vectores y el worker rellena
    # los que faltan. Uno por proveedor, nunca el activo.
    is_candidate = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "embedding_model"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint("provider", "name", name="embedding_model_unique"),
            models.UniqueConstraint(
                "provider", condition=Q(is_active=True), name="embedding_model_one_active_each"
            ),
            models.UniqueConstraint(
                "provider",
                condition=Q(is_candidate=True),
                name="embedding_model_one_candidate_each",
            ),
            models.CheckConstraint(
                condition=~Q(is_active=True, is_candidate=True),
                name="embedding_model_candidate_not_active",
            ),
            models.CheckConstraint(
                condition=Q(dimensions=DIMENSIONS), name="embedding_model_dimensions"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.provider}/{self.name}"


class ChunkEmbedding(models.Model):
    """Vector de un fragmento con un modelo. Es contenido: RLS como `chunk`, y la base lo borra
    con su fragmento."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    chunk = models.ForeignKey(Chunk, on_delete=models.DO_NOTHING, related_name="+")
    embedding_model = models.ForeignKey(EmbeddingModel, on_delete=models.PROTECT, related_name="+")
    embedding = VectorField(dimensions=DIMENSIONS)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "chunk_embedding"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint("chunk", "embedding_model", name="chunk_embedding_unique"),
        ]

    def __str__(self) -> str:
        return f"{self.chunk_id}:{self.embedding_model_id}"


class IngestionStageRun(models.Model):
    """Un intento de un trabajo en una etapa: cuánto tardó y cómo terminó. Lo escribe el worker;
    se ve si se ve su trabajo. La base lo borra con su trabajo."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    job = models.ForeignKey(IngestionJob, on_delete=models.DO_NOTHING, related_name="+")
    stage = models.CharField(max_length=12, choices=[(s.value, s.value) for s in Stage])
    attempt = models.PositiveSmallIntegerField()
    status = models.CharField(
        max_length=12,
        choices=[(s.value, s.value) for s in RunStatus],
        default=RunStatus.RUNNING.value,
    )
    error_code = models.CharField(
        max_length=24, blank=True, default="", choices=[(c.value, c.value) for c in ErrorCode]
    )
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "ingestion_stage_run"
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint("job", "stage", "attempt", name="ingestion_stage_run_unique"),
            models.CheckConstraint(
                condition=Q(finished_at__isnull=True) | Q(finished_at__gte=models.F("started_at")),
                name="ingestion_stage_run_times",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.job_id}:{self.stage}#{self.attempt}"
