"""Gasto diario del modelo de chat en PostgreSQL."""

from uuid import UUID

from django.db import connection, transaction
from django.db.models import F, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from motor_rag.ai.domain.chat import (
    ChatModel,
    DailyLimits,
    Purpose,
    Usage,
    check_limits,
    day_start,
)
from motor_rag.ai.infrastructure.models import AICall

# Candado para que dos personas no aparten a la vez las últimas neuronas del día.
_LOCK = 7_114_001


class DjangoCallLedger:
    def __init__(self, limits: DailyLimits) -> None:
        self._limits = limits

    def reserve(self, user_id: UUID, purpose: Purpose, model: ChatModel, neurons: float) -> UUID:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", [_LOCK])
            check_limits(
                self._limits,
                purpose=purpose,
                reserve=neurons,
                spent=self._spent(),
                answers=self._answers(user_id),
            )
            return AICall.objects.create(
                user_id=user_id, purpose=purpose, model=model.name, reserved=neurons
            ).id

    def settle(self, call_id: UUID, usage: Usage) -> None:
        AICall.objects.filter(id=call_id).update(
            neurons=usage.neurons,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
        )

    def record(self, user_id: UUID | None, purpose: Purpose, model: str, usage: Usage) -> None:
        AICall.objects.create(
            user_id=user_id,
            purpose=purpose,
            model=model,
            reserved=usage.neurons,
            neurons=usage.neurons,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
        )

    def answers_left(self, user_id: UUID) -> int:
        if self._spent() >= self._limits.neurons:
            return 0
        return max(0, self._limits.answers_per_person - self._answers(user_id))

    def _spent(self) -> float:
        # Todo lo de hoy, vectores incluidos: Cloudflare cobra todo de la misma cuota.
        today = AICall.objects.filter(created_at__gte=day_start(timezone.now()))
        total = today.aggregate(total=Sum(Coalesce(F("neurons"), F("reserved"))))["total"]
        return float(total or 0.0)

    def _answers(self, user_id: UUID) -> int:
        # Una llamada que falló sin gastar nada no cuenta contra la persona.
        return AICall.objects.filter(
            Q(neurons__isnull=True) | Q(neurons__gt=0),
            user_id=user_id,
            purpose=Purpose.ANSWER,
            created_at__gte=day_start(timezone.now()),
        ).count()
