from typing import ClassVar

from django.db import models
from django.db.models import Q
from django.utils import timezone

from motor_rag.ai.domain.chat import WITHOUT_PERSON, Purpose
from motor_rag.shared.domain.ids import uuid7

_UNATTENDED = sorted(p.value for p in WITHOUT_PERSON)


class AICall(models.Model):
    """Una llamada a un modelo de Cloudflare: quién, para qué y cuánto gastó. Sin contenido.

    `user_id` no es llave foránea, como en la bitácora: el gasto del día no cambia si la
    persona se da de baja, y `ai` no depende de `identity`. Vacío solo en la ingesta y la
    evaluación, que no tienen a nadie detrás (ADR 0027).
    """

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    created_at = models.DateTimeField(default=timezone.now)
    user_id = models.UUIDField(null=True)
    purpose = models.CharField(max_length=20, choices=[(p.value, p.value) for p in Purpose])
    model = models.CharField(max_length=80)
    # Lo apartado al empezar cuenta como gasto hasta saber el real.
    reserved = models.FloatField()
    neurons = models.FloatField(null=True)
    input_tokens = models.PositiveIntegerField(null=True)
    output_tokens = models.PositiveIntegerField(null=True)

    class Meta:
        db_table = "ai_call"
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["created_at"], name="ai_call_day"),
            models.Index(fields=["user_id", "created_at"], name="ai_call_person_day"),
        ]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=Q(purpose__in=[p.value for p in Purpose]), name="ai_call_purpose_valid"
            ),
            models.CheckConstraint(
                condition=Q(reserved__gte=0) & (Q(neurons__isnull=True) | Q(neurons__gte=0)),
                name="ai_call_spend_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(neurons__isnull=True, input_tokens__isnull=True, output_tokens__isnull=True)
                    | Q(
                        neurons__isnull=False,
                        input_tokens__isnull=False,
                        output_tokens__isnull=False,
                    )
                ),
                name="ai_call_settled_whole",
            ),
            models.CheckConstraint(
                condition=Q(user_id__isnull=False) | Q(purpose__in=_UNATTENDED),
                name="ai_call_person_unless_unattended",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.purpose}"
