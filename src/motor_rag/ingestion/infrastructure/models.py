from typing import ClassVar

from django.conf import settings
from django.db import models
from django.db.models import Q

from motor_rag.ingestion.domain.jobs import ErrorCode, Stage
from motor_rag.shared.domain.ids import uuid7

_OPEN = [Stage.QUEUED, Stage.VALIDATING, Stage.EXTRACTING, Stage.PUBLISHING]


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
                condition=Q(stage__in=[s.value for s in _OPEN]),
                name="ingestion_job_one_open_per_version",
            ),
        ]
        indexes: ClassVar[list[models.Index]] = [
            models.Index(
                "lease_until",
                condition=Q(stage__in=[s.value for s in _OPEN]),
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
